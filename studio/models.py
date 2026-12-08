"""Select and verify provider models against the user's own API key.

This module never exposes credentials to the browser. Model discovery uses
official fixed-host APIs and persists only the chosen model identifier.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

from .keys import get_keys, rate_limited, key_retry_after, mark_key_used
from .rate_limits import rate_limit_delay
# KRDict accepts an API key, but is a dictionary, never a text-generation model.
MODEL_PROVIDERS = ("gemini", "groq", "openrouter")

DEFAULTS = {
    "gemini": "gemini-3.5-flash-lite",
    "groq": "llama-3.1-8b-instant",
    "openrouter": "openrouter/free",
}
SETTINGS_LOCK = threading.RLock()
MAX_RESPONSE_BYTES = 2_000_000

class ModelError(RuntimeError):
    def __init__(self, message, *, status_code=None, retry_after=0):
        self.status_code = status_code
        self.retry_after = retry_after
        super().__init__(message)

def _settings_path():
    path = os.getenv("THSE_MODELS_FILE", "").strip()
    if path:
        return Path(path).resolve()
    keys = os.getenv("THSE_KEYS_FILE", "").strip()
    if keys:
        return Path(keys).resolve().with_name("models.local.json")
    return Path("data/models.local.json").resolve()

def validate_provider(provider):
    if provider not in MODEL_PROVIDERS:
        raise ValueError("Nhà cung cấp không được hỗ trợ.")
    return provider

def validate_model(provider, model):
    validate_provider(provider)
    if not isinstance(model, str):
        raise ValueError("Model ID không hợp lệ.")
    model = model.strip()
    pattern = r"[A-Za-z0-9_.-]{1,128}" if provider == "gemini" else r"[A-Za-z0-9_.:/+-]{1,128}"
    if not re.fullmatch(pattern, model) or ".." in model:
        raise ValueError("Model ID không hợp lệ; vui lòng chọn từ danh sách API.")
    return model

def _read_settings():
    path = _settings_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def get_model(provider):
    validate_provider(provider)
    saved = _read_settings().get(provider)
    if saved:
        try:
            return validate_model(provider, saved)
        except ValueError:
            pass
    env = os.getenv(provider.upper() + "_MODEL", "").strip()
    return validate_model(provider, env or DEFAULTS[provider])

def selected_models():
    return {provider: get_model(provider) for provider in MODEL_PROVIDERS}

def set_model(provider, model):
    model = validate_model(provider, model)
    with SETTINGS_LOCK:
        data = _read_settings()
        data[provider] = model
        path = _settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                            encoding="utf-8")
            if os.name != "nt":
                os.chmod(temp, 0o600)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return {"provider": provider, "model": model}

def _get_json(provider, url, key):
    headers = {"Accept": "application/json", "User-Agent": "TiengHanSoEasyStudio/0.3.1"}
    if provider == "gemini":
        headers["x-goog-api-key"] = key
    else:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, headers=headers)
    return _read_json(provider, req)

def _read_json(provider, req):
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise ModelError("Danh sách model quá lớn.")
        data=json.loads(body)
        if not isinstance(data,dict):raise ValueError("Expected provider object")
        return data
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            delay = rate_limit_delay(exc, provider)
            key = req.get_header('X-goog-api-key') if provider == 'gemini' else req.get_header('Authorization', '').removeprefix('Bearer ')
            rate_limited(provider, delay, key=key or None)
            raise ModelError("HTTP 429: key đang tạm nghỉ sau giới hạn yêu cầu.",
                             status_code=429, retry_after=delay) from None
        if exc.code in (401, 403):
            raise ModelError(f"HTTP {exc.code}: key không có quyền với dịch vụ này.") from exc
        if exc.code == 404:
            raise ModelError("HTTP 404: model hoặc API endpoint không tồn tại cho key này.") from exc
        raise ModelError(f"HTTP {exc.code}: kiểm tra dịch vụ và model được chọn.") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ModelError("Không kết nối được với nhà cung cấp model.") from exc
    except (ValueError, UnicodeError) as exc:
        raise ModelError("Nhà cung cấp trả phản hồi không hợp lệ.") from exc

def _list_with_key(provider, key):
    if provider == "gemini":
        # Gemini returns the models available to THIS key/project.
        models, token = [], None
        for _ in range(8):
            query = "pageSize=100" + ("&pageToken=" + urllib.parse.quote(token, safe="") if token else "")
            response = _get_json(provider,
                "https://generativelanguage.googleapis.com/v1beta/models?" + query, key)
            models.extend(response.get("models", []))
            token = response.get("nextPageToken")
            if not token:
                break
        rows = []
        for item in models:
            methods = item.get("supportedGenerationMethods", [])
            if "generateContent" not in methods:
                continue
            name = str(item.get("name", "")).removeprefix("models/")
            try:
                name = validate_model(provider, name)
            except ValueError:
                continue
            # Exclude image/live/TTS-specific variants from the text quiz selector.
            low = name.lower()
            if any(s in low for s in ("image", "tts", "native-audio", "embedding", "aqa")):
                continue
            rows.append({"id": name, "label": str(item.get("displayName") or name)[:160],
                         "free": None})
        return rows
    if provider == "groq":
        response = _get_json(provider, "https://api.groq.com/openai/v1/models", key)
        rows = []
        for item in response.get("data", []):
            name = str(item.get("id", ""))
            try:
                name = validate_model(provider, name)
            except ValueError:
                continue
            if item.get("active") is False:
                continue
            low = name.lower()
            if any(x in low for x in ("whisper", "guard", "tts", "transcribe", "embed", "playai")):
                continue
            rows.append({"id": name, "label": name, "free": None})
        return rows
    response = _get_json(provider, "https://openrouter.ai/api/v1/models", key)
    rows = []
    for item in response.get("data", []):
        name = str(item.get("id", ""))
        try:
            name = validate_model(provider, name)
        except ValueError:
            continue
        arch = item.get("architecture") or {}
        if "text" not in (arch.get("input_modalities") or ["text"]):
            continue
        if "text" not in (arch.get("output_modalities") or ["text"]):
            continue
        pricing = item.get("pricing") or {}
        is_free = (str(pricing.get("prompt", "-")) in ("0", "0.0")
                   and str(pricing.get("completion", "-")) in ("0", "0.0"))
        rows.append({"id": name, "label": str(item.get("name") or name)[:160],
                     "free": bool(is_free)})
    return rows

def list_models(provider):
    """List models using a ready credential; skip individually limited keys.

    401/403 may try the next user-owned key because the first could be invalid.
    Model availability is per project; another key may still have less access.
    """
    validate_provider(provider)
    keys = get_keys(provider)
    if not keys:
        raise ModelError("Chưa nhập API key cho " + provider + ".")
    errors = []
    for index, key in enumerate(keys):
        if key_retry_after(provider, key) > 0:
            continue
        try:
            mark_key_used(provider, key)
            rows = _list_with_key(provider, key)
            unique = {row["id"]: row for row in rows}
            results = list(unique.values())
            results.sort(key=lambda row: (row["free"] is not True, row["id"].casefold()))
            if not results:
                raise ModelError("API không trả model phù hợp để tạo văn bản.")
            return {"provider": provider, "models": results, "count": len(results),
                    "key_position": index + 1, "selected": get_model(provider)}
        except ModelError as exc:
            errors.append(exc)
            if not any(f"HTTP {code}" in str(exc) for code in (401, 403, 429)):
                break
    if not errors:
        delay = min(key_retry_after(provider, key) for key in keys)
        raise ModelError("Tất cả key đang tạm nghỉ; chờ rồi tải lại danh sách model.", retry_after=delay)
    raise errors[-1]

def test_model(provider, model, key_position=1):
    """Send a tiny real generation request; costs tokens and may be rate-limited."""
    model = validate_model(provider, model)
    keys = get_keys(provider)
    if not keys:
        raise ModelError("Chưa có API key để kiểm tra model.")
    # User can explicitly choose which owned key to test (1-based).
    try:
        position = int(key_position)
    except (ValueError, TypeError) as exc:
        raise ValueError("Số thứ tự API key không hợp lệ.") from exc
    if not 1 <= position <= len(keys):
        raise ValueError("API key được chọn không tồn tại trong pool.")
    key = keys[position - 1]
    delay = key_retry_after(provider, key)
    if delay > 0:
        raise ModelError("Key đã chọn đang tạm nghỉ sau giới hạn yêu cầu; vui lòng thử lại sau.",
                         status_code=429, retry_after=delay)
    if provider == "gemini":
        url = "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent"
        payload = {"contents": [{"parts": [{"text": "Trả lời một chữ: OK"}]}],
                   "generationConfig": {"maxOutputTokens": 64}}
        headers = {"x-goog-api-key": key}
    else:
        url = ("https://api.groq.com/openai/v1/chat/completions" if provider == "groq"
               else "https://openrouter.ai/api/v1/chat/completions")
        payload = {"model": model, "max_tokens": 64,
                   "messages": [{"role": "user", "content": "Reply OK."}]}
        headers = {"Authorization": "Bearer " + key}
    req = urllib.request.Request(url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST")
    response = _read_json(provider, req)
    if provider == "gemini":
        good = bool(response.get("candidates"))
    else:
        good = bool(response.get("choices"))
    if not good:
        raise ModelError("Model phản hồi nhưng không tạo nội dung. Hãy chọn model khác.")
    return {"provider": provider, "model": model, "status": "ok",
            "key_position": position,
            "message": "Model đã trả phản hồi thành công với key được chọn. "
                       "Các key còn lại có thể có quyền truy cập khác."}
