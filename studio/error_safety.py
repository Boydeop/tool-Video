"""Redact credentials in diagnostic text; do not alter lesson/media content."""
import re
from urllib.parse import unquote, urlsplit, urlunsplit

from .secret_registry import (
    CREDENTIAL_FIELDS, is_known_fragment, known_pattern,
    register_secrets, register_private_text,
)

REDACTED = '[REDACTED]'
_DIAGNOSTIC_FIELDS = {
    'error', 'errors', 'reason', 'phase', 'message', 'issues', 'repair_issues',
    'generation_errors', 'seo_error',
}
_URL = re.compile(r'''https?://[^\s<>"']+''', re.I)
_BEARER = re.compile(r'\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=\-]+', re.I)
_ASSIGNMENT = re.compile(
    r'''(?P<prefix>(?P<quote>["']?)(?P<label>\b(?:api[_-]?keys?|x-goog-api-key|'''
    r'''access[_-]?token|refresh[_-]?token|client[_-]?secret|app[_-]?secret|'''
    r'''password|authorization|token|key))["']?\s*(?P<separator>[:=])\s*)'''
    r'''(?P<value>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;&}\]\[)(<>"']+)''', re.I,
)
_OPAQUE_VALUE = re.compile(r'[A-Za-z0-9._~+/=%-]{8,}\Z')
_TOKEN = re.compile(r'[A-Za-z0-9_./~+%=-]{4,}')
_ISSUED_KEY = re.compile(
    r'\b(?:AIza[A-Za-z0-9_\-]{20,}|gsk_[A-Za-z0-9_\-]{12,}|'
    r'sk-(?:or-v1-|proj-)?[A-Za-z0-9_\-]{12,}|EAA[A-Za-z0-9]{15,}|'
    r'ya29\.[A-Za-z0-9._\-]{10,}|1//[A-Za-z0-9_\-]{10,})'
)


def _safe_url(match):
    try:
        parts = urlsplit(match.group())
        host = parts.netloc.rsplit('@', 1)[-1]
        return urlunsplit((parts.scheme, host, parts.path,
                           REDACTED if parts.query else '', REDACTED if parts.fragment else ''))
    except ValueError:
        return '[REDACTED URL]'


def _safe_assignment(match):
    # A plain "key: từ khóa" is prose. Explicit JSON fields, key=value and
    # strongly named credential fields remain unconditional redactions.
    if (match['label'].lower() == 'key' and not match['quote']
            and match['separator'] == ':'
            and not _OPAQUE_VALUE.fullmatch(match['value'].strip('"\''))):
        return match.group()
    return match['prefix'] + REDACTED


def _mask_known(text, known):
    def encoded_or_clipped(match):
        value = match.group()
        decoded = value
        # Recognize mixed percent encoding without rewriting unrelated text.
        for _ in range(2):
            if '%' not in decoded:
                break
            decoded = unquote(decoded)
            if known.search(decoded):
                return REDACTED
        if len(value) >= 12:
            fragment = re.sub(r'%(?:[0-9a-fA-F])?$', '', value.rstrip('.'))
            if '%' in fragment:
                for _ in range(2):
                    fragment = unquote(fragment)
            if is_known_fragment(fragment):
                tail = text[match.end():]
                if value.endswith('...') or tail.startswith('…') or not tail.strip(' \t\r\n\'"})]'):
                    return REDACTED
        return value

    text = _TOKEN.sub(encoded_or_clipped, text)
    return known.sub(lambda _: REDACTED, text)


def safe_error(value, limit=None):
    """Sanitize before truncation so our own clipping never exposes a key."""
    text = '' if value is None else str(value)
    if not text:
        return text
    text = _URL.sub(_safe_url, text)
    text = _BEARER.sub(lambda match: match[1] + ' ' + REDACTED, text)
    text = _ASSIGNMENT.sub(_safe_assignment, text)
    text = _ISSUED_KEY.sub(REDACTED, text)
    known = known_pattern()
    if known is not None:
        # Structured fields must be masked before short known literals such
        # as "token" can obscure their labels. Preserve existing markers.
        text = REDACTED.join(_mask_known(part, known) for part in text.split(REDACTED))
    return text if limit is None else text[:limit]


def sanitize_diagnostics(value, diagnostic=False):
    """Filter nested diagnostics, copying only branches whose content changes."""
    text_cache = {}

    def visit(item, active):
        if isinstance(item, dict):
            result = item
            for key, child in item.items():
                child_active = active or key in _DIAGNOSTIC_FIELDS
                if active and str(key).lower().replace('-', '_') in CREDENTIAL_FIELDS:
                    clean = REDACTED
                elif child_active or isinstance(child, (dict, list)):
                    clean = visit(child, child_active)
                else:
                    continue
                if clean is not child:
                    if result is item:
                        result = dict(item)
                    result[key] = clean
            return result
        if isinstance(item, list):
            result = item
            for index, child in enumerate(item):
                if not active and not isinstance(child, (dict, list)):
                    continue
                clean = visit(child, active)
                if clean is not child:
                    if result is item:
                        result = list(item)
                    result[index] = clean
            return result
        if active and isinstance(item, str):
            if item not in text_cache:
                text_cache[item] = safe_error(item)
            clean = text_cache[item]
            return item if clean == item else clean
        return item

    return visit(value, diagnostic)
