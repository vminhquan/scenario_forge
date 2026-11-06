from __future__ import annotations

import re
import unicodedata


def normalize(value: str) -> str:
    """Lowercase, strip Vietnamese diacritics ("mưa" -> "mua", "đ" -> "d") and collapse punctuation to spaces."""
    decomposed = unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
    without_marks = "".join(char for char in decomposed if unicodedata.category(char) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", without_marks).strip()
