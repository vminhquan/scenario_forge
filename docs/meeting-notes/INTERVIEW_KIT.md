# RAV03 — Interview kit (ADAS simulation engineer, 30 phút)

**Mục đích:** học quy trình thật của kỹ sư mô phỏng ADAS để kiểm tra giả định về Scenario Forge. Đây là script draft để Minh/team review; **chưa gửi, chưa đặt lịch, chưa ghi nhận interview nào**.

## Nguyên tắc

- Hỏi về công việc và quyết định đã xảy ra, không dẫn người tham gia tới kết luận “cần RAV03”.
- Không trình diễn claim “AI tự sinh đúng”, “x10” hoặc “dẫn đầu” trước khi có bằng chứng.
- Xin phép ghi chú/ghi âm riêng; không yêu cầu tên khách hàng, IP, raw log, credential, bản đồ mật hoặc dữ liệu có thể nhận diện.
- Tách `OBSERVED` (lời kể/artefact được cho phép), `INFERRED` (suy luận), `HYPOTHESIS` (giả định cần kiểm tra).
- Khi nhắc CARLA, hỏi simulator semantics cụ thể. Không mặc định weather visual làm thay đổi friction/physics; cần tham số và run evidence riêng.

## Run of show (30 phút)

| Phút | Mục tiêu | Cách làm |
|---:|---|---|
| 0–3 | Consent và bối cảnh | Đọc intro dưới đây; xác nhận vai trò, phạm vi có thể chia sẻ |
| 3–8 | Workflow hiện tại | Hỏi nhiệm vụ gần nhất và đầu vào/đầu ra, không giới thiệu solution |
| 8–14 | Corner case/failure | Dựng lại một case thật: phát hiện, tái hiện, phân loại, quyết định |
| 14–20 | Tìm kiếm và review | Hỏi cách truy vấn boundary/regression, ai duyệt, record ở đâu |
| 20–25 | Dữ liệu/quyền/pilot | Hỏi loại fixture tối thiểu, môi trường, rào cản access và tiêu chí pilot |
| 25–28 | Concept-neutral reaction | Chỉ sau khi hiểu workflow, mô tả một flow trung tính; hỏi điều gì hữu ích/không phù hợp |
| 28–30 | Ưu tiên và close | Xin xếp hạng pain/risk, người cần hỏi tiếp, quyền follow-up |

## First-contact draft — email/message, chưa gửi

**Subject:** Xin 30 phút trao đổi về workflow mô phỏng ADAS (không cần dữ liệu mật)

> Chào anh/chị [TÊN],
>
> Em là Minh, đang cùng một nhóm nhỏ tìm hiểu cách kỹ sư mô phỏng ADAS tạo, chạy, review và lưu scenario/corner case. Nhóm em không muốn giả định trước công cụ hay kết luận của anh/chị; mục tiêu là hiểu workflow hiện tại và các rào cản khi tái hiện/regression.
>
> Anh/chị có sẵn lòng cho một cuộc trao đổi khoảng 30 phút vào [2–3 KHUNG GIỜ] không? Anh/chị không cần chia sẻ tên khách hàng, raw log, bản đồ mật, credential hay dữ liệu nhận diện; em chỉ ghi chú trong phạm vi anh/chị cho phép. Có thể bỏ qua bất kỳ câu hỏi nào. Nếu không phù hợp, anh/chị chỉ cần trả lời “không tiện” và nhóm em sẽ không follow-up thêm.
>
> Nếu đồng ý, em sẽ gửi agenda ngắn và xác nhận phạm vi consent trước cuộc gọi. Cảm ơn anh/chị.
>
> — Minh / RAV03 Scenario Forge
> [EMAIL/CONTACT] | [LINK LỊCH NẾU ĐƯỢC DUYỆT]

Không gửi bản nháp này, không tự lấy contact từ nguồn riêng và không đính kèm prompt pack/dataset trước khi Minh/team duyệt người nhận, mục đích và retention.

## Intro script (draft — đọc để user duyệt)

> Cảm ơn anh/chị đã dành khoảng 30 phút. Nhóm em đang tìm hiểu cách các đội mô phỏng ADAS tạo, chạy, kiểm tra và lưu scenario, đặc biệt khi xử lý corner case hoặc regression. Hôm nay em muốn hiểu quy trình hiện tại và những điều khó đo/khó chia sẻ; không có câu trả lời đúng và em không đánh giá đội hay công cụ của anh/chị. Anh/chị có thể bỏ qua câu hỏi hoặc dừng bất kỳ lúc nào. Em chỉ ghi chú những gì anh/chị cho phép, không cần nêu dữ liệu mật, tên khách hàng hay credential. Anh/chị đồng ý tiếp tục theo phạm vi này không?

## Bộ câu hỏi cho 30 phút

### 5 câu thiết yếu (hỏi trước)

Nếu chỉ có ít thời gian, hỏi đúng năm câu này và ghi evidence ở mức người tham gia cho phép:

E1. Trong một workflow scenario gần đây, anh/chị đi qua những bước nào từ mục tiêu kiểm thử đến kết luận, và output được ai dùng tiếp?
E2. Lần gần nhất có kết quả không như kỳ vọng là gì; anh/chị phát hiện, tái hiện và ghi lại bằng chứng ra sao?
E3. Khi cần tìm case tương tự, ở biên hoặc đã từng fail, anh/chị tìm bằng cách nào và biết đã tìm đủ bằng cách nào?
E4. Một người mới muốn tái hiện case tối thiểu cần artefact nào, và artefact nào không thể rời môi trường hiện tại?
E5. Nếu chỉ thay đổi một bước trong workflow, anh/chị sẽ ưu tiên bước nào; dấu hiệu nào chứng minh thay đổi có ích?

### Ngân hàng 22 câu hỏi bổ sung (chọn theo thời gian, không hỏi hết)

### A. Bối cảnh công việc (3–8 phút)

1. Trong một tuần điển hình, anh/chị tham gia những bước nào từ lúc nhận mục tiêu kiểm thử đến lúc có kết luận?
2. Gần đây anh/chị đã làm một scenario hoặc test run nào? Có thể kể lại theo trình tự, ở mức không lộ thông tin mật?
3. Đầu vào nào thường đã rõ, và phần nào thường phải hỏi lại hoặc tự suy luận?
4. Đầu ra nào khiến anh/chị tin rằng run đó đủ để ra quyết định? Ai là người dùng output tiếp theo?

**Probe trung tính:** “Điều gì xảy ra tiếp theo?”, “Có ví dụ khác không?”, “Anh/chị kiểm tra điều đó bằng cách nào?”

### B. Corner case và failure (8–14 phút)

5. Anh/chị thường phát hiện một case đáng điều tra từ tín hiệu nào?
6. Hãy kể lần gần nhất một kết quả không như kỳ vọng. Điều gì được quan sát, tái hiện và ghi lại?
7. Anh/chị phân biệt một lỗi của SUT, scenario, simulator, dữ liệu hay pipeline bằng cách nào?
8. Khi một case đã từng xảy ra, anh/chị làm gì để biết nó đã được sửa hoặc không tái diễn?

**Probe:** “Bước nào tốn công nhất?”, “Bằng chứng nào bị thiếu khi handoff?”, “Ai quyết định mức nghiêm trọng?”

### C. Tìm kiếm, review, library (14–20 phút)

9. Khi cần tìm các case tương tự hoặc ở biên, anh/chị dùng từ khóa, metadata, replay hay cách khác?
10. Một scenario được review/approve/reject qua những vai trò và tiêu chí nào?
11. Sau khi review, quyết định và phiên bản scenario được lưu ở đâu? Người khác có thể truy vết input → run → kết luận không?
12. Có loại case nào khó tìm lại dù đội biết từng gặp? Vì sao?

**Nếu họ tự nhắc AI/generative tool:** “Trong phần đó, anh/chị muốn hệ thống làm gì và vẫn muốn con người quyết định điều gì?”

### D. Dữ liệu, access, pilot (20–25 phút)

13. Nếu một người mới cần tái hiện một case, họ tối thiểu cần những artefact nào?
14. Artefact nào có thể chia sẻ dưới dạng synthetic/ẩn danh, và artefact nào không thể rời môi trường hiện tại?
15. Những yêu cầu về quyền truy cập, retention, audit hoặc an toàn nào phải có trước khi thử công cụ mới?
16. Một pilot nhỏ được xem là hữu ích dựa trên thay đổi nào trong công việc, và dấu hiệu nào khiến anh/chị dừng pilot?

### E. Concept-neutral (25–28 phút)

> Giả sử có một giao diện nhận mô tả bằng ngôn ngữ tự nhiên, tạo ra vài candidate scenario để người có chuyên môn sửa và duyệt, sau đó chạy trên simulator/SUT được phép và lưu lại provenance. Đây chỉ là mô tả để thảo luận, không phải tính năng đã có.

17. Phần nào của flow này khớp hoặc không khớp với cách anh/chị làm hiện nay?
18. Anh/chị cần nhìn thấy evidence nào trước khi tin candidate đủ để review?
19. Ở bước nào flow này có thể tạo thêm rủi ro hoặc công việc?

### F. Close (28–30 phút)

20. Nếu chỉ cải thiện một bước trong workflow hiện tại, anh/chị sẽ chọn bước nào và vì sao?
21. Nhóm em đang bỏ sót góc nhìn hoặc vai trò nào?
22. Có tài liệu công khai, fixture synthetic hoặc người phù hợp nào anh/chị khuyên nên tham khảo không?

## Data-request script — chỉ gửi sau khi user/team duyệt

**Không yêu cầu raw production data.** Chỉ xin sample tối thiểu, có chủ sở hữu và điều kiện sử dụng rõ ràng.

> Nhóm em muốn kiểm tra workflow ở mức an toàn, không cần dữ liệu mật. Nếu phù hợp với chính sách của anh/chị, anh/chị có thể cho biết liệu có một fixture synthetic hoặc sample đã ẩn danh gồm: scenario specification, map/route identifier giả, actor/environment metadata tối thiểu, SUT/simulator version, expected outcome, observed outcome và run timestamp hay không? Nhóm chỉ dùng trong phạm vi pilot đã được duyệt, không upload ra ngoài môi trường cho phép, không yêu cầu credential/PII. Nếu không thể chia sẻ file, một schema mẫu hoặc ảnh chụp đã che thông tin cũng đủ để chúng em thiết kế data contract. Ai là data owner và điều kiện xoá/retention là gì?

### Data-request checklist

| Nhóm | Cần xác nhận | Không tự suy ra |
|---|---|---|
| Provenance | owner, version, source, allowed purpose | quyền dùng thương mại |
| Scenario | actors, map/route alias, conditions, expected outcome | map thật hoặc IP |
| Run | simulator/SUT version, seed/config, timestamp, result | reproducibility nếu thiếu config |
| Failure | label/taxonomy, severity, replay link | root cause đã xác nhận |
| Privacy/security | PII, client name, credential, retention/deletion | “đã anonymize” nếu chưa có xác nhận |

## Pilot script — draft để review, chưa gửi

> Nếu một pilot 1–2 tuần chỉ dùng một map, một SUT và một scenario family, anh/chị muốn quan sát thay đổi nào để quyết định tiếp tục? Nhóm có thể bắt đầu bằng fixture synthetic và review thủ công; người có chuyên môn vẫn duyệt candidate trước run. Mình nên đo thời gian từ mô tả đến candidate, tỷ lệ candidate đủ điều kiện review, lỗi/false positive được phát hiện, khả năng truy vết và effort review như thế nào? Ai được quyền dừng pilot nếu có rủi ro dữ liệu hoặc simulator? Kết quả nào sẽ khiến anh/chị không tiếp tục?

**Không cam kết** mức giảm thời gian, độ chính xác hay ROI trước khi có baseline và phương pháp đo.

## Phiếu ghi chú sau interview

```text
Interview ID: [ẩn danh]
Ngày / vai trò: [yyyy-mm-dd / ADAS simulation engineer hoặc mô tả khác]
Consent phạm vi: [ghi chú / audio / artefact]

OBSERVED — lời kể/artefact được phép:
-

INFERRED — suy luận của nhóm, cần kiểm tra:
-

HYPOTHESIS — giả định được cập nhật:
-

Pain/workaround có bằng chứng:
-
Scenario family/map/SUT được nhắc tới (alias, không ghi bí mật):
-
Data/access constraint:
-
Pilot signal + baseline cần đo:
-
Follow-up được đồng ý:
-
```

## Decision rule sau phỏng vấn

- Nếu có nhiều lời kể độc lập và artefact hợp lệ cho cùng một bottleneck: cập nhật **problem evidence**, chưa tự động cập nhật feature.
- Nếu nhu cầu chỉ là một giả định hoặc người tham gia không thể chia sẻ evidence: giữ `UNKNOWN`, dùng fixture synthetic và thiết kế câu hỏi tiếp theo.
- Nếu SUT/map/data access chưa khả thi: giảm scope MVP, không tuyên bố “executable end-to-end”.
- Chỉ đưa vào PRD sau khi Minh/team review note đã ẩn danh và gắn owner/evidence.
