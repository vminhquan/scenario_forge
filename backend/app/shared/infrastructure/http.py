from urllib.parse import quote


def content_disposition(filename: str) -> str:
    """Tạo header attachment an toàn với tên file có ký tự ngoài ASCII hoặc dấu nháy (RFC 6266)."""
    fallback = filename.encode("ascii", "ignore").decode().replace('"', "").replace("\\", "").strip()
    return f"attachment; filename=\"{fallback or 'download'}\"; filename*=UTF-8''{quote(filename, safe='')}"
