"""Redact credentials in diagnostic text; do not alter lesson/media content."""
import json
import os
import re
import threading
from urllib.parse import quote, quote_plus, urlsplit, urlunsplit

REDACTED = '[REDACTED]'
_LOCK = threading.RLock()
_SECRETS = set()
_PATTERN = None
_CREDENTIAL_FIELDS = {
    'key', 'api_key', 'api_keys', 'token', 'access_token', 'refresh_token',
    'client_secret', 'app_secret', 'password', 'authorization',
}
_SENSITIVE_FIELDS = _CREDENTIAL_FIELDS | {'gemini', 'groq', 'openrouter', 'krdict'}
_ENV_NAMES = tuple(
    provider + suffix
    for provider in ('GEMINI', 'GROQ', 'OPENROUTER', 'KRDICT')
    for suffix in ('_API_KEY', '_API_KEYS')
) + ('FB_PAGE_ACCESS_TOKEN', 'META_APP_SECRET')
_DIAGNOSTIC_FIELDS = {
    'error', 'errors', 'reason', 'phase', 'message', 'issues', 'repair_issues',
    'generation_errors', 'seo_error',
}
_URL = re.compile(r'''https?://[^\s<>"']+''', re.I)
_BEARER = re.compile(r'\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=\-]+', re.I)
_ASSIGNMENT = re.compile(
    r'''(\b(?:api[_-]?keys?|x-goog-api-key|access[_-]?token|refresh[_-]?token|'''
    r'''client[_-]?secret|app[_-]?secret|password|authorization|token|key)["']?\s*[:=]\s*)'''
    r'''(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;&}\]\[)(<>"']+)''', re.I,
)
_ISSUED_KEY = re.compile(
    r'\b(?:AIza[A-Za-z0-9_\-]{20,}|gsk_[A-Za-z0-9_\-]{12,}|'
    r'sk-(?:or-v1-|proj-)?[A-Za-z0-9_\-]{12,}|EAA[A-Za-z0-9]{15,}|'
    r'ya29\.[A-Za-z0-9._\-]{10,}|1//[A-Za-z0-9_\-]{10,})'
)


def register_secrets(values):
    """Remember values already read by credential clients, without new I/O."""
    global _PATTERN
    if isinstance(values, str):
        values = [values]
    variants = set()
    for value in values:
        if isinstance(value, str) and 4 <= len(value) <= 8192:
            variants.update((value, quote(value, safe=''), quote_plus(value), json.dumps(value)[1:-1]))
    with _LOCK:
        if not variants.issubset(_SECRETS):
            _SECRETS.update(variants)
            _PATTERN = None


def register_private_text(text):
    """Accept protected tokens or the private JSON payload of OAuth/key stores."""
    try:
        payload = json.loads(text)
    except (TypeError, ValueError):
        register_secrets([text])
        return
    if not isinstance(payload, (dict, list)):
        register_secrets([text])
        return

    def visit(value, sensitive=False):
        if isinstance(value, dict):
            for key, item in value.items():
                visit(item, sensitive or str(key).lower().replace('-', '_') in _SENSITIVE_FIELDS)
        elif isinstance(value, list):
            for item in value:
                visit(item, sensitive)
        elif sensitive and isinstance(value, str):
            register_secrets([value])

    visit(payload)


def _known_pattern():
    global _PATTERN
    for name in _ENV_NAMES:
        value = os.getenv(name, '')
        values = re.split(r'[,;\r\n]+', value) if name.endswith('_API_KEYS') else [value]
        register_secrets(item.strip().strip('"\'') for item in values)
    with _LOCK:
        if _PATTERN is None and _SECRETS:
            _PATTERN = re.compile('|'.join(re.escape(value) for value in sorted(_SECRETS, key=len, reverse=True)))
        return _PATTERN


def _safe_url(match):
    try:
        parts = urlsplit(match.group())
        host = parts.netloc.rsplit('@', 1)[-1]
        return urlunsplit((parts.scheme, host, parts.path,
                           REDACTED if parts.query else '', REDACTED if parts.fragment else ''))
    except ValueError:
        return '[REDACTED URL]'


def safe_error(value, limit=None):
    """Sanitize before truncation so a clipped credential cannot bypass masking."""
    text = '' if value is None else str(value)
    if not text:
        return text
    text = _URL.sub(_safe_url, text)
    text = _BEARER.sub(lambda match: match[1] + ' ' + REDACTED, text)
    text = _ASSIGNMENT.sub(lambda match: match[1] + REDACTED, text)
    text = _ISSUED_KEY.sub(REDACTED, text)
    known = _known_pattern()
    if known is not None:
        # Mask structured fields first: a short configured key such as "token"
        # must not obscure the access_token label before its value is removed.
        text = REDACTED.join(known.sub(lambda _: REDACTED, part) for part in text.split(REDACTED))
    return text if limit is None else text[:limit]


def sanitize_diagnostics(value, diagnostic=False):
    """Filter diagnostic fields recursively; captions, clues and IDs are intact."""
    if isinstance(value, dict):
        return {
            key: (REDACTED if diagnostic and str(key).lower().replace('-', '_') in _CREDENTIAL_FIELDS
                  else sanitize_diagnostics(item, diagnostic or key in _DIAGNOSTIC_FIELDS))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize_diagnostics(item, diagnostic) for item in value]
    if diagnostic and isinstance(value, str):
        return safe_error(value)
    return value
