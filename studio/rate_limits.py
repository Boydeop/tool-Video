"""Read provider retry timing without exposing error bodies or credentials."""
import json
import math
import os
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime


def default_cooldown(provider=None):
    """Fallback only; explicit server retry timing always takes precedence."""
    names = ([provider.upper() + '_RATE_LIMIT_COOLDOWN_SECONDS'] if provider else [])
    names.append('RATE_LIMIT_COOLDOWN_SECONDS')
    for name in names:
        try:
            value = float(os.getenv(name, ''))
        except ValueError:
            continue
        if math.isfinite(value) and 1 <= value <= 86400:
            return value
    return 120.0


def retry_delay(headers, default=120):
    value = headers.get("Retry-After", "") if headers else ""
    try:
        seconds = float(value)
    except (ValueError, TypeError):
        try:
            point = parsedate_to_datetime(value)
            if point.tzinfo is None:
                point = point.replace(tzinfo=timezone.utc)
            seconds = (point - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return default
    return seconds if math.isfinite(seconds) and seconds >= 0 else default


def rate_limit_delay(error, provider=None):
    """Gemini often sends google.rpc.RetryInfo instead of Retry-After."""
    delays = []
    if error.headers and error.headers.get("Retry-After"):
        delay = retry_delay(error.headers, default=None)
        if delay is not None:
            delays.append(delay)
    try:
        raw = error.read(65537)
        if raw and len(raw) <= 65536:
            data = json.loads(raw)
            for detail in data.get("error", {}).get("details", []):
                if not isinstance(detail, dict) or not str(detail.get("@type", "")).endswith("google.rpc.RetryInfo"):
                    continue
                match = re.fullmatch(r"(\d+(?:\.\d+)?)s", str(detail.get("retryDelay", "")))
                if match and math.isfinite(float(match[1])):
                    delays.append(float(match[1]))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    finally:
        error.close()
    return max(1, max(delays, default=default_cooldown(provider)))
