"""Các lệnh gọi HTTP tới backend Scenario Forge: pair, gửi catalog, gửi trace của run."""
from __future__ import annotations

import gzip
import json
import time
from collections.abc import Callable

import httpx

from scenario_forge_bridge import __version__
from scenario_forge_bridge.carla_probe import CarlaProbe


class BridgeApiError(Exception):
    def __init__(self, message: str, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict) and error.get("message"):
        return str(error["message"])
    detail = body.get("detail") if isinstance(body, dict) else None
    return str(detail or f"HTTP {response.status_code}")


def _error_code(response: httpx.Response) -> str | None:
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        return None
    return str(error["code"]) if isinstance(error, dict) and error.get("code") else None


def _headers(token: str | None) -> dict[str, str]:
    headers = {"User-Agent": f"scenario-forge-bridge/{__version__}"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def pair(server: str, code: str, *, token: str | None, name: str, hostname: str, os: str, carla: CarlaProbe) -> dict:
    """Dùng mã OTP 6 số. Trả về {bridge_uid, device_token | None, connection{...}}."""
    payload = {"code": code, "name": name, "hostname": hostname, "os": os, "bridge_version": __version__, "carla": carla.payload()}
    try:
        response = httpx.post(f"{server.rstrip('/')}/bridge/pair", json=payload, headers=_headers(token), timeout=15)
    except httpx.HTTPError as exc:
        raise BridgeApiError(f"Không kết nối được tới máy chủ {server}: {exc}") from exc
    if response.status_code != 200:
        raise BridgeApiError(_error_message(response), response.status_code, _error_code(response))
    return response.json()


def unpair(server: str, token: str, connection_uid: str) -> None:
    try:
        response = httpx.delete(f"{server.rstrip('/')}/bridge/connections/{connection_uid}", headers=_headers(token), timeout=15)
    except httpx.HTTPError as exc:
        raise BridgeApiError(f"Không kết nối được tới máy chủ {server}: {exc}") from exc
    if response.status_code not in (204, 404):
        raise BridgeApiError(_error_message(response), response.status_code)


RETRY_DELAYS_S = (2, 5, 15)
# Render và proxy trả các mã này khi instance đang khởi động lại hoặc deploy: nên thử lại.
RETRY_STATUS = {500, 502, 503, 504}


def upload_catalog(
    server: str,
    token: str,
    connection_uid: str | None,
    catalog: dict,
    request_id: str | None = None,
    *,
    on_retry: Callable[[int, float, str], None] | None = None,
) -> dict:
    """Gửi catalog.v1 (gzip) của một map tới project của `connection_uid`. Trả về {snapshot_id, map_name, created}.

    `connection_uid` là None (bridge shared, `sync --shared`): bỏ trường này, backend lưu một snapshot DEFAULT.

    Lỗi mạng và 5xx được thử lại. Backend gộp snapshot trùng theo hash nội dung, nên gửi lặp không gây hại.
    """
    payload = {"request_id": request_id, "catalog": catalog}
    if connection_uid is not None:
        payload = {"connection_uid": connection_uid, **payload}
    body = json.dumps(payload, separators=(",", ":")).encode()
    compressed = gzip.compress(body, compresslevel=6)
    use_gzip = True
    attempt = 0
    while True:
        attempt += 1
        headers = {**_headers(token), "Content-Type": "application/json"}
        if use_gzip:
            headers["Content-Encoding"] = "gzip"
        problem: str
        try:
            # Map lớn vẫn có thể vài MB: cho đủ thời gian khi đường lên chậm.
            response = httpx.post(f"{server.rstrip('/')}/bridge/catalog", content=compressed if use_gzip else body, headers=headers, timeout=180)
        except httpx.TransportError as exc:
            problem = str(exc) or exc.__class__.__name__
        else:
            if response.status_code in (200, 201):
                return response.json()
            message = _error_message(response)
            # Backend cũ hơn bản hỗ trợ gzip không đọc được body: gửi lại một lần không nén.
            if use_gzip and response.status_code == 422 and "invalid catalog upload" in message.lower():
                use_gzip = False
                attempt -= 1
                continue
            if response.status_code not in RETRY_STATUS:
                raise BridgeApiError(message, response.status_code)
            problem = f"HTTP {response.status_code}: {message}"
        if attempt > len(RETRY_DELAYS_S):
            raise BridgeApiError(f"Không gửi được dữ liệu map lên máy chủ sau {attempt} lần: {problem}")
        delay = RETRY_DELAYS_S[attempt - 1]
        if on_retry:
            on_retry(attempt + 1, delay, problem)
        time.sleep(delay)


# POST /bridge/runs/{run_id}/cases/{test_case_id}/trace trả 409 RESULT_NOT_READY cho tới khi backend lưu xong
# job.completed vừa gửi trước đó. Thử lại TRACE_RETRIES lần, cách nhau TRACE_RETRY_DELAY_S
# (docs/07-bridge-va-chay-kich-ban.md).
TRACE_RETRIES = 5
TRACE_RETRY_DELAY_S = 3


def upload_trace(
    server: str,
    token: str,
    run_id: int,
    test_case_id: int,
    compressed: bytes,
    *,
    on_retry: Callable[[int, float, str], None] | None = None,
) -> dict:
    """Gửi trace.v1 của một test case (JSON đã nén gzip). Trả về {"stored": true}. Gửi lặp vẫn cho cùng kết quả.

    409 (kết quả chưa lưu), 5xx và lỗi mạng được thử lại. Lỗi khác ném BridgeApiError ngay.
    """
    url = f"{server.rstrip('/')}/bridge/runs/{run_id}/cases/{test_case_id}/trace"
    headers = {**_headers(token), "Content-Type": "application/json", "Content-Encoding": "gzip"}
    attempt = 0
    while True:
        attempt += 1
        problem: str
        try:
            response = httpx.post(url, content=compressed, headers=headers, timeout=120)
        except httpx.TransportError as exc:
            problem = str(exc) or exc.__class__.__name__
        else:
            if response.status_code in (200, 201):
                return response.json()
            message = _error_message(response)
            if response.status_code != 409 and response.status_code not in RETRY_STATUS:
                raise BridgeApiError(message, response.status_code)
            problem = f"HTTP {response.status_code}: {message}"
        if attempt > TRACE_RETRIES:
            raise BridgeApiError(f"Không gửi được trace sau {attempt} lần: {problem}")
        if on_retry:
            on_retry(attempt + 1, TRACE_RETRY_DELAY_S, problem)
        time.sleep(TRACE_RETRY_DELAY_S)
