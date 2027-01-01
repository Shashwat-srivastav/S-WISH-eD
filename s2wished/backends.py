"""Model backends: the local LLM Chess Arena proxy, or an OpenAI-compatible endpoint.

Neither backend starts or stops a server. API keys are never printed or logged.
"""
import json
import os
import time
import urllib.error
import urllib.request

RETRY_STATUSES = (429, 500, 502, 503, 504, 529)
MAX_WAITS = 6
MAX_WAIT_SECONDS = 60.0
GIVE_UP_WAIT_SECONDS = 900.0
MAX_OUTPUT_TOKENS = 2048


class FatalBackendError(Exception):
    """Continuing is pointless (server down, bad key, spend limit, bad request)."""


class ModelUnavailable(Exception):
    """This call failed; the item can be retried on a later run."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def http_json(method, url, headers=None, body=None, timeout=180):
    """Return (status, parsed JSON or None, response headers)."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}))
    if data is not None:
        request.add_header("content-type", "application/json")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            status, raw, got = response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        status, raw, got = error.code, error.read(), error.headers
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        parsed = None
    return status, parsed, got


def _wait_seconds(retry_after_ms, waits):
    if retry_after_ms is not None and retry_after_ms / 1000 > GIVE_UP_WAIT_SECONDS:
        raise FatalBackendError("provider asks for a very long wait; re-run later to resume")
    seconds = retry_after_ms / 1000 if retry_after_ms is not None else 5.0 * 2 ** waits
    return min(MAX_WAIT_SECONDS, seconds) + 0.5


class ArenaBackend:
    """Talks to the arena server's /api/session and /api/model routes."""

    def __init__(self, server="http://127.0.0.1:8788", transport=http_json, sleep=time.sleep):
        self.server = server.rstrip("/")
        self.transport, self.sleep, self.token = transport, sleep, None

    def _call(self, method, route, headers=None, body=None):
        try:
            return self.transport(method, self.server + route, headers, body)
        except TimeoutError:
            raise ModelUnavailable("request timed out") from None
        except (urllib.error.URLError, OSError) as error:
            raise FatalBackendError(f"cannot reach the arena server at {self.server}: {error}") from None

    def _session(self):
        status, body, _ = self._call("GET", "/api/session")
        if status != 200 or not body or "token" not in body:
            raise FatalBackendError(f"GET /api/session failed with status {status}")
        self.token = body["token"]

    def complete(self, model_spec, system, user, meta):
        provider, _, model = model_spec.partition("/")
        if not model:
            raise FatalBackendError("arena models are written provider/model")
        # The arena route takes "user" and "maxOutputTokens".
        payload = {"provider": provider, "model": model, "system": system, "user": user,
                   "maxOutputTokens": MAX_OUTPUT_TOKENS, "params": {"temperature": 0},
                   "runId": meta.get("runId"), "meta": meta}
        waits, refreshed = 0, False
        while True:
            if self.token is None:
                self._session()
            started = time.monotonic()
            status, body, _ = self._call("POST", "/api/model", {"x-arena-token": self.token}, payload)
            if status == 200 and body and isinstance(body.get("text"), str):
                return {"text": body["text"], "model_reported": body.get("modelId") or model,
                        "latency_ms": int((time.monotonic() - started) * 1000),
                        "params_dropped": body.get("paramsDropped"),
                        "finish_reason": body.get("finishReason")}
            error = (body or {}).get("error") or {}
            name = error.get("name", "Error")
            if status == 401 and name == "AuthError" and not refreshed:
                self.token, refreshed = None, True
                continue
            upstream = error.get("providerStatus") or status
            message = f"{name} {upstream}: {error.get('message', '')}"
            if upstream in RETRY_STATUSES and name not in ("SpendLimitError", "KeyNotConfigured"):
                if waits >= MAX_WAITS:
                    raise ModelUnavailable(message)
                self.sleep(_wait_seconds(error.get("retryAfterMs"), waits))
                waits += 1
                continue
            if name == "ProviderError":
                raise ModelUnavailable(message)
            raise FatalBackendError(message)


class OpenAICompatibleBackend:
    """POST {base_url}/chat/completions with a key read from a named environment variable."""

    def __init__(self, base_url, key_env, transport=http_json, sleep=time.sleep):
        key = os.environ.get(key_env or "")
        if not key:
            raise FatalBackendError(f"environment variable {key_env!r} is not set")
        self._key = key
        self.base_url = base_url.rstrip("/")
        self.transport, self.sleep = transport, sleep

    def _redact(self, text):
        return str(text).replace(self._key, "[redacted]")

    def complete(self, model_spec, system, user, meta):
        payload = {"model": model_spec, "temperature": 0, "max_tokens": MAX_OUTPUT_TOKENS,
                   "messages": [{"role": "system", "content": system},
                                {"role": "user", "content": user}]}
        waits = 0
        while True:
            started = time.monotonic()
            try:
                status, body, headers = self.transport(
                    "POST", self.base_url + "/chat/completions",
                    {"authorization": "Bearer " + self._key}, payload)
            except TimeoutError:
                raise ModelUnavailable("request timed out") from None
            except (urllib.error.URLError, OSError) as error:
                raise FatalBackendError(self._redact(f"cannot reach {self.base_url}: {error}")) from None
            if status == 200 and body:
                try:
                    text = body["choices"][0]["message"]["content"] or ""
                except (KeyError, IndexError, TypeError):
                    raise ModelUnavailable("response has no message content") from None
                return {"text": text, "model_reported": body.get("model") or model_spec,
                        "latency_ms": int((time.monotonic() - started) * 1000),
                        "params_dropped": None,
                        "finish_reason": body["choices"][0].get("finish_reason")}
            message = self._redact(f"HTTP {status}: {json.dumps((body or {}).get('error'))[:300]}")
            if status in RETRY_STATUSES:
                if waits >= MAX_WAITS:
                    raise ModelUnavailable(message)
                retry_after = headers.get("retry-after") if headers is not None else None
                try:
                    retry_ms = float(retry_after) * 1000
                except (TypeError, ValueError):
                    retry_ms = None
                self.sleep(_wait_seconds(retry_ms, waits))
                waits += 1
                continue
            raise FatalBackendError(message)
