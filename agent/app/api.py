import json
from functools import lru_cache

from app import logs
from app.bridges import BridgeRegistry, CarlaCheck, verify_bridge_token
from app.config import Settings, get_settings
from app.contracts import BuilderRunRequest, GenerationRequest, GenerationResponse
from app.llm.client import SERVICE_CODES, LLMCallError, from_settings
from app.llm.tools import CatalogApi
from app.service import generate, run_builder
from fastapi import FastAPI, Header, HTTPException, WebSocket
from fastapi.responses import StreamingResponse

app = FastAPI(title="Scenario Forge Agent 2")
logs.setup(get_settings().log_level, get_settings().log_max_chars)
# Các Bridge đang kết nối để kiểm tra trên CARLA (app.bridges); một worker uvicorn giữ tất cả.
BRIDGES = BridgeRegistry()


@lru_cache
def _catalog_api(backend_url: str, api_key: str | None) -> CatalogApi:
    # Một HTTP client có pool cho cả process, không tạo mới cho mỗi request.
    return CatalogApi(backend_url, api_key)


def _carla_check(settings: Settings) -> CarlaCheck | None:
    if settings.carla_validation == "off":
        return None
    return CarlaCheck(BRIDGES, settings.carla_validation, settings.carla_validation_timeout_s)


@app.websocket("/v1/bridge/ws")
async def bridge_socket(websocket: WebSocket) -> None:
    """Kênh riêng của một Bridge cho validate.request. Xác thực: `Authorization: Bearer <token từ bridge.welcome>`."""
    settings = get_settings()
    secret = settings.bridge_agent_secret.get_secret_value() if settings.bridge_agent_secret else ""
    header = websocket.headers.get("authorization") or ""
    token = header[7:].strip() if header.lower().startswith("bearer ") else None
    bridge_uid = verify_bridge_token(secret, token)
    if bridge_uid is None:
        await websocket.close(code=1008, reason="invalid bridge token")
        return
    await websocket.accept()
    await BRIDGES.serve(bridge_uid, websocket)


@app.get("/health")
def health() -> dict[str, str]:
    settings = get_settings()
    return {"status": "ok", "model": settings.model_name}


def _ready(settings: Settings, x_api_key: str | None, override) -> None:
    """Từ chối trước khi làm gì: sai Agent key, không có LLM key dùng được, không có Backend để lưu qua."""
    expected = settings.agent_api_key.get_secret_value() if settings.agent_api_key else None
    if expected and x_api_key != expected:
        raise HTTPException(status_code=401, detail="Invalid Agent API key")
    try:
        from_settings(settings, override)
    except LLMCallError as exc:
        raise HTTPException(status_code=503, detail={"code": exc.code, "message": str(exc)}) from exc
    if not settings.backend_url:
        # Node save chỉ lưu XOSC thông qua Backend.
        raise HTTPException(status_code=503, detail={"code": "BACKEND_NOT_CONFIGURED", "message": "Thiếu BACKEND_URL cho agent."})


@app.post("/v1/builder/run")
def builder_run(body: BuilderRunRequest, x_api_key: str | None = Header(default=None)) -> StreamingResponse:
    """Một phiên Builder dưới dạng event NDJSON.

    Gồm plan | rejected | failed, case_done / case_failed cho từng case, heartbeat, done."""
    settings = get_settings()
    _ready(settings, x_api_key, body.llm)
    key = settings.agent_api_key.get_secret_value() if settings.agent_api_key else None
    events = run_builder(body, lambda: from_settings(settings, body.llm), _catalog_api(settings.backend_url, key),
                         _carla_check(settings))

    def lines():
        try:
            for event in events:
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except LLMCallError as exc:
            yield json.dumps({"event": "failed", "code": exc.code, "message": str(exc)}, ensure_ascii=False) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@app.post("/v1/scenarios/generate", response_model=GenerationResponse)
def generate_scenarios(body: GenerationRequest, x_api_key: str | None = Header(default=None)) -> GenerationResponse:
    settings = get_settings()
    _ready(settings, x_api_key, body.llm)
    llm = from_settings(settings, body.llm)
    key = settings.agent_api_key.get_secret_value() if settings.agent_api_key else None
    result = generate(body, llm, _catalog_api(settings.backend_url, key), _carla_check(settings))
    if result.status in {"failed", "needs_clarification"}:
        first = result.map_failures[0] if result.map_failures else None
        # Dịch vụ LLM lỗi (hết credit, rate limit...): trả 503 để Backend báo lỗi ở Agent, không phải ở prompt.
        raise HTTPException(status_code=503 if first and first.code in SERVICE_CODES else 422, detail={
            "code": first.code if first else "NEEDS_CLARIFICATION",
            "message": first.message if first else "Cần làm rõ prompt.",
            "details": {"map_failures": [item.model_dump() for item in result.map_failures],
                        "clarification_questions": result.clarification_questions,
                        "usage": result.usage},
        })
    return result
