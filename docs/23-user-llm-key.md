# 23 — API key và model OpenAI của người dùng (Cài đặt AI)

Mỗi người dùng có thể lưu **API key OpenAI và model của riêng mình**. Người dùng trả tiền cho phần họ dùng.

| Chế độ hệ thống (`OPENAI_ENABLED` của GitHub Actions → `SYSTEM_LLM_ENABLED` trong `.env`) | Có key cá nhân | Không có key cá nhân |
|---|---|---|
| `true` | Key + model cá nhân | Key + model của hệ thống (`OPENAI_API_KEY`, `AGENT2_MODEL_NAME`) |
| `false` | Key + model cá nhân | Không sinh được: `409 LLM_KEY_REQUIRED` |

Tìm kiếm test case: bật key hệ thống → RAG (embedding của hệ thống); tắt → tìm theo từ khoá. Key cá nhân không dùng cho embedding.

## Lưu trữ

Bảng `user_llm_credentials` (một dòng mỗi user): key mã hoá Fernet (`LLM_KEY_ENCRYPTION_SECRET`, mặc định suy ra từ `JWT_SECRET` bằng HKDF), `key_hint` (`sk-…a1b2`), `model`, `validated_at`. Key không bao giờ được trả về client, ghi log hay audit.

## API (không theo project, cần đăng nhập) — prefix `/api/v1`

`GET /me/llm`

```json
{
  "system_key": false,
  "required": true,
  "configured": true,
  "key_hint": "sk-…a1b2",
  "model": "gpt-4.1-mini",
  "validated_at": "2026-10-15T05:00:00Z",
  "source": "user",
  "effective_model": "gpt-4.1-mini",
  "suggested_models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1", "gpt-4.1-nano"]
}
```

- `required`: `!system_key` — người dùng bắt buộc phải có key.
- `source`: nguồn key sẽ dùng khi sinh: `"user"`, `"system"` hoặc `null` (không sinh được).
- `effective_model`: model sẽ dùng (`null` khi `source` null).

`PUT /me/llm` body `{"api_key"?: string, "model": string}`

- `api_key` bỏ trống = giữ key đã lưu, chỉ đổi model (409 `LLM_KEY_REQUIRED` nếu chưa có key nào).
- Backend gọi `GET https://api.openai.com/v1/models` bằng key để kiểm tra. Key sai → 422 `LLM_KEY_INVALID`; OpenAI không trả lời → 503 `LLM_UNAVAILABLE`. Giới hạn 5 lần/phút/user → 429 `RATE_LIMITED`.
- Model là chuỗi tự do (1–100 ký tự). Nếu key đọc được danh sách model mà model không có trong đó → 422 `LLM_MODEL_UNAVAILABLE`.
- Trả về giống `GET` + `"available_models": [...]` (model chat mà key dùng được, đã lọc, sắp xếp; gợi ý cho ô nhập).

`DELETE /me/llm` → giống `GET` (đã xoá key).

`GET /me/llm/models` → `{"models": [...]}` model chat key đã lưu dùng được (gọi OpenAI). 409 `LLM_KEY_REQUIRED` khi chưa lưu key.

## Lỗi khi sinh kịch bản (Builder, sinh lẻ)

| Mã | HTTP | Ý nghĩa |
|---|---|---|
| `LLM_KEY_REQUIRED` | 409 | Hệ thống tắt key và người dùng chưa lưu key → mở Cài đặt AI |
| `AGENT_UNAVAILABLE` (message chứa "API key của bạn") | 503 | Key cá nhân hết credit / sai |
| `LLM_MODEL_UNSUPPORTED` | 422/503 | Model không tồn tại hoặc không hỗ trợ tool calling |

Builder: phiên được tạo nhưng mọi biến thể thất bại với `LLM_KEY_REQUIRED` nếu thiếu key; frontend nên chặn trước khi gửi.

## Agent

`GenerationRequest.llm = {api_key, model}` (tuỳ chọn). Có thì agent dùng key/model đó (`user_key=True`, thông báo lỗi nói "API key của bạn"), không thì dùng env.
