---
title: "RAG Pattern"
description: "Tìm test case từ mô tả tự nhiên trong Scenario Forge"
weight: 1
---

# RAG Pattern

Trong Scenario Forge, phần "retrieval" của RAG được dùng để **tìm test case** đã duyệt từ một câu mô tả, ví dụ "các case xe máy tạt đầu trời mưa bị va chạm". Module nằm ở `backend/app/modules/search/`; thiết kế chi tiết ở [docs/13](../../13-rag-search-filter.md). Chỉ có phần retrieval, không có bước LLM sinh câu trả lời. Agent không dùng RAG.

Có hai đường tìm:

- `GET /test-cases?q=…&semantic=true`: màn Test Suite đang dùng. Filter SQL, rồi xếp hạng `0.75·semantic + 0.25·keyword` khi có embedding, chỉ `keyword` khi không.
- `POST /rag-search`: bộ lọc suy ra từ câu mô tả, mô tả dưới đây. Đã có trong client `frontend/src/lib/api.ts` nhưng chưa màn hình nào gọi.

## Luồng của `/rag-search`

```mermaid
flowchart LR
    Q[Câu mô tả] --> N[Chuẩn hoá<br/>bỏ dấu, chữ thường]
    N --> F[Suy ra bộ lọc<br/>map, tác nhân, môi trường,<br/>mức nguy hiểm, va chạm]
    F --> D[(Postgres:<br/>test case + kết quả chạy)]
    D --> S[Chấm điểm<br/>trùng từ + điểm cộng bộ lọc]
    S --> R[Kết quả xếp hạng]
```

1. **Chuẩn hoá:** bỏ dấu tiếng Việt (`đ` thành `d`), chữ thường, tách từ.
2. **Suy ra bộ lọc:** nhận cụm từ nguyên vẹn, ví dụ "xe máy" thành `motorcycle`, "mưa to" thành `heavy_rain`, "va chạm" thành chỉ lấy case có va chạm. So khớp theo cả cụm từ, vì so khớp chuỗi con từng biến "đảm bảo" thành "đâm".
3. **Lọc:** metadata của test case (map, tác nhân, môi trường, mức nguy hiểm, trạng thái, tag) và kết quả chạy gần nhất (PASS/FAIL, có va chạm).
4. **Chấm điểm:** `0.2 + 0.6 ×` tỷ lệ từ của câu hỏi xuất hiện trong nội dung test case, cộng điểm nhỏ cho mỗi bộ lọc khớp, tối đa `0.99`.

## Embedding

Bảng `test_case_search_documents` có cột `vector(768)` với chỉ mục HNSW (cosine), chỉ đánh chỉ mục các dòng đã có embedding (`READY`). Vòng `embedding_loop` trong tiến trình API chỉ embed test case `APPROVED`.

Embedding chỉ chạy khi `EMBEDDING_PROVIDER=openai` (mặc định trong code là `disabled`; `.env.example` đặt `openai`) và key OpenAI hệ thống đang bật (`SYSTEM_LLM_ENABLED`); key cá nhân không dùng cho embedding. Không có thì `GET /test-cases` xếp theo keyword (`retrieval_mode = keyword`). `/rag-search` luôn chạy bằng bộ lọc cộng chấm điểm, không dùng vector.

## Vì sao bắt đầu bằng bộ lọc

Phần lớn câu tìm kiếm của người kiểm thử nói về thuộc tính rõ ràng (loại tác nhân, thời tiết, có va chạm hay không). Bộ lọc cho kết quả chính xác, giải thích được, không tốn chi phí gọi model; embedding chỉ cần cho những câu mô tả mơ hồ hơn.
