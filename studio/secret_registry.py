"""In-memory secrets registered by credential clients; no credential-file reads."""
import json
import os
import re
import threading
from urllib.parse import quote, quote_plus

CREDENTIAL_FIELDS = {
    'key', 'api_key', 'api_keys', 'token', 'access_token', 'refresh_token',
    'client_secret', 'app_secret', 'password', 'authorization',
}
_SENSITIVE_FIELDS = CREDENTIAL_FIELDS | {'gemini', 'groq', 'openrouter', 'krdict'}
_ENV_NAMES = tuple(
    provider + suffix
    for provider in ('GEMINI', 'GROQ', 'OPENROUTER', 'KRDICT')
    for suffix in ('_API_KEY', '_API_KEYS')
) + ('FB_PAGE_ACCESS_TOKEN', 'META_APP_SECRET')


class SecretRegistry:
    def __init__(self):
        self.lock = threading.RLock()
        self.variants = set()
        self.prefixes = {}
        self.pattern = None
        self.environment_loaded = False

    def register(self, values):
        if isinstance(values, str):
            values = [values]
        with self.lock:
            for value in values:
                if not isinstance(value, str) or not 4 <= len(value) <= 8192:
                    continue
                variants = {value, quote(value, safe=''), quote_plus(value), json.dumps(value)[1:-1]}
                if not variants.issubset(self.variants):
                    self.variants.update(variants)
                    self.pattern = None
                if len(value) > 12:
                    self.prefixes.setdefault(value[:12], set()).add(value)

    def refresh_environment(self):
        with self.lock:
            for name in _ENV_NAMES:
                value = os.getenv(name, '')
                values = re.split(r'[,;\r\n]+', value) if name.endswith('_API_KEYS') else [value]
                self.register(item.strip().strip('"\'') for item in values)
            self.environment_loaded = True

    def known_pattern(self):
        with self.lock:
            if not self.environment_loaded:
                self.refresh_environment()
            if self.pattern is None and self.variants:
                self.pattern = re.compile('|'.join(
                    re.escape(value) for value in sorted(self.variants, key=lambda value: (-len(value), value))
                ))
            return self.pattern

    def is_fragment(self, value):
        # Only long prefixes of an actual registered secret qualify.
        with self.lock:
            return len(value) >= 12 and any(
                len(value) < len(secret) and secret.startswith(value)
                for secret in self.prefixes.get(value[:12], ())
            )


_REGISTRY = SecretRegistry()


def register_secrets(values):
    """Remember credentials already read or written by the application."""
    _REGISTRY.register(values)


def refresh_environment_secrets():
    """Refresh at service startup or after an explicit in-process env change."""
    _REGISTRY.refresh_environment()


def known_pattern():
    return _REGISTRY.known_pattern()


def is_known_fragment(value):
    return _REGISTRY.is_fragment(value)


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
