"""Read provider retry timing without exposing error bodies or credentials."""
import json
import math
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime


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
            return float(default)
    return seconds if math.isfinite(seconds) and seconds >= 0 else float(default)


def rate_limit_delay(error):
    """Gemini often sends google.rpc.RetryInfo instead of Retry-After."""
    delays = []
    if error.headers and error.headers.get("Retry-After"):
        delays.append(retry_delay(error.headers))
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
    return max(1, max(delays, default=120))
