"""Log dễ đọc cho một lượt sinh scenario: mọi lượt LLM, lệnh gọi tool, bước kiểm tra và bước lưu, có tiền tố là session id.

Uvicorn chỉ cấu hình logger của chính nó, nên logger "agent" có stream handler riêng ở đây.
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

logger = logging.getLogger("agent")
# Độ dài tối đa của văn bản ghi log cho một giá trị (kết quả tool, tham số...); 0 thì ghi tất cả.
_max_chars = 4000


def setup(level: str = "INFO", max_chars: int = 4000) -> None:
    global _max_chars
    _max_chars = max_chars
    if not any(getattr(handler, "_agent", False) for handler in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
        handler._agent = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
    logger.setLevel(level.upper())
    logger.propagate = False


def short(value: Any) -> str:
    """Văn bản JSON của `value` (chuỗi được parse trước), cắt theo độ dài đã cấu hình."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    if _max_chars and len(text) > _max_chars:
        return f"{text[:_max_chars]}… (+{len(text) - _max_chars} ký tự)"
    return text


def log(session_id: str, message: str, *args: Any, level: int = logging.INFO) -> None:
    logger.log(level, f"[{session_id}] {message}", *args)
