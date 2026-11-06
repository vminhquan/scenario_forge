# Scenario Forge P-065 — nghiên cứu đề tài và hướng triển khai

Ngày rà soát: 26/09/2026. Phạm vi: sinh, kiểm tra, chạy và sử dụng lại tình huống nguy hiểm cho ADAS trong CARLA, đặc biệt là tương tác ô tô–xe máy. Tài liệu này đối chiếu code hiện có với nguồn gốc của từng hệ thống; tuyên bố của nhà cung cấp là mô tả sản phẩm, không phải bằng chứng hiệu quả độc lập.

## 1. Kết luận điều hành

**Bài toán thực tế** là biến một giả thuyết an toàn thành nhiều phép thử hợp lệ, chạy được, có thể tái hiện và cung cấp thông tin để kỹ sư sửa hệ thống. Việc tạo nhiều XML hoặc một video va chạm chưa đủ: cần biết cấu hình nào, SUT nào, seed nào, kết quả nào và case sát bên có PASS hay không.

**Tình trạng P-065:** repo đã có backend sinh `ScenarioIR`, RAG/LangGraph, validator/SMT, resolver Python cho CARLA, exporter `.xosc`, HITL SQLite, telemetry và hàm biến đổi quỹ đạo. Chưa có vòng lặp chiến dịch kết nối kết quả chạy vào chọn/mutate case kế tiếp, chưa có oracle SUT và manifest bất biến cho từng lượt, UI prototype chưa nối backend, và lần rà soát này chưa xác nhận chạy thật CARLA 0.9.15 hay `.xosc` bằng ScenarioRunner. `docs/RAV03_RESEARCH_REPORT.md` cũ mô tả repo chỉ có UI và không có schema/backend; nhận định đó không còn phản ánh code hiện tại.

**Khuyến nghị:** giữ MVP đã được chốt là “tạo → kiểm tra → review → xuất → chạy một case thật”; song song thiết kế hợp đồng dữ liệu để sau đó thêm **vòng lặp tìm lỗi có ngân sách**. Bản mở rộng đầu tiên chỉ cần một family motorcycle cut-in, một map, một SUT baseline, một trục tìm kiếm (khoảng cách ban đầu), lưu mọi lượt chạy và trả về cặp PASS/FAIL lân cận. Đây là đề xuất mở rộng phạm vi; [scope được chốt ngày 23/09](../product/SCOPE_BASELINE.md) hiện xếp campaign/mutation/closed-loop ra ngoài MVP.

## 2. Những bên khác đã làm gì

| Hệ thống | Năng lực được nguồn gốc xác nhận | Bài học cho P-065 | Khả năng áp dụng trực tiếp |
|---|---|---|---|
| [CARLA + ScenarioRunner](https://github.com/carla-simulator/scenario_runner) | Chạy scenario Python và OpenSCENARIO; nhánh 0.9.15 khớp CARLA 0.9.15. [Ma trận hỗ trợ](https://github.com/carla-simulator/scenario_runner/blob/master/Docs/openscenario_support.md) cho thấy OpenSCENARIO 1.0 mới được hỗ trợ một phần. | Chỉ công bố các action/condition `.xosc` đã thử với runner được ghim phiên bản. | **Cao**, cần integration test thật. |
| [Scenic](https://github.com/berkeleylearnverify/scenic) | DSL xác suất và ràng buộc để lấy mẫu nhiều cảnh từ một mô tả; [giao diện CARLA](https://github.com/BerkeleyLearnVerify/Scenic/blob/main/docs/simulators.rst) có hướng dẫn hỗ trợ. | Cách biểu diễn logical scenario và không gian biến thể; không nhất thiết thay `ScenarioIR` hiện có. | **Trung bình**; thêm runtime DSL là quyết định kiến trúc riêng. |
| [Chat2Scenic](https://github.com/TUM-AVS/Chat2scenic) | Hội thoại xác nhận ý định, RAG quy định + mã Scenic, sinh thành phần theo thứ tự; repo báo cáo kết quả trên benchmark 123 scenario. | Giữ bước hỏi lại/duyệt cấu trúc và provenance của tri thức trước khi biên dịch. | **Cao ở mức ý tưởng**; code/benchmark dùng giấy phép CC BY-NC 4.0, cần rà giấy phép nếu sao chép. |
| [ScenGE](https://github.com/JoFrc/ScenGE) | LLM/RAG sinh meta-scenario; Monte Carlo chọn cảnh đe dọa theo route; ghi quỹ đạo; attention + PGD chọn/tinh chỉnh đoạn; replay với SAC/PPO/TD3. | Vòng **chạy → xếp hạng → lưu → biến đổi → chạy lại** là phần P-065 thiếu. | **Trung bình ở mức thuật toán**; repo dùng Linux/CARLA 0.9.13/SafeBench, không thể giả định chạy thẳng trên Windows/CARLA 0.9.15. |
| [SafeBench](https://github.com/trust-ai/SafeBench) | Benchmark CARLA phân biệt train agent, train scenario và eval; lấy mẫu nhiều scene rồi giữ scene gây hại hơn. | Tách rõ SUT, adversary, protocol đánh giá và benchmark. | **Trung bình**; phụ thuộc môi trường CARLA 0.9.13/Linux trong hướng dẫn. |
| [DriveFuzz](https://github.com/dk-kling/drivefuzz), [ScenarioFuzz](https://github.com/AtongWang/ScenarioFuzz), [Drivora](https://github.com/MingfeiCheng/Drivora) | Mutation/fuzzing dựa trên phản hồi, lưu seed/kết quả; ScenarioFuzz có corpus từ topology và mô hình đánh giá; Drivora tích hợp nhiều SUT/fuzzer. | Không gian tìm kiếm và feedback phải có oracle, lưu nguồn gốc, so sánh công bằng theo ngân sách. | **Ý tưởng cao, port code thấp**; stack của DriveFuzz/ScenarioFuzz cũ hoặc nặng hơn máy/stack hiện tại. |
| [Foretellix Foretify](https://www.foretellix.com/foretify-generate/), [MathWorks RoadRunner](https://www.mathworks.com/help/roadrunner-scenario/) | Sản phẩm thương mại đã có authoring, biến thể theo ràng buộc, coverage, replay và export OpenSCENARIO ở mức độ khác nhau. | “NL → scenario” hay “có `.xosc`” không đủ khác biệt; sản phẩm cần bằng chứng chạy, kiểm duyệt và tìm lại lỗi. | **Không nên sao chép độ rộng nền tảng**; tập trung một luồng CARLA dễ kiểm chứng. |

**Diễn giải:** Chat2Scenic giải quyết chất lượng chuyển yêu cầu thành scenario. ScenGE/DriveFuzz giải quyết chọn phép thử tiếp theo dựa trên phản hồi. Nền tảng thương mại giải quyết quản trị chiến dịch và độ phủ. P-065 nên nối ba ý này trên phạm vi hẹp; không cần port toàn bộ Scenic/SafeBench hoặc huấn luyện RL trong giai đoạn đầu.

## 3. Code P-065 hiện có và khoảng trống

| Khối | Đã có trong repo | Chưa được chứng minh hoặc chưa nối |
|---|---|---|
| Soạn scenario | `src/models/scenario_schemas.py`, `src/agents/graph.py`, `src/services/rag.py` | Chưa có contract versioned cho ODD/catalog và tập biến thể đã khóa; chưa có benchmark cố định đo chất lượng hiểu yêu cầu. |
| Kiểm tra và review | `suite_validator.py`, `smt_synthesizer.py`, `hitl.py` | HITL có stage/audit SQLite nhưng chưa thể hiện revision bất biến + Creator/Reviewer RBAC theo PRD. |
| Biên dịch/chạy | `resolver.py`, `xosc_adapter.py`, `batch_generator.py` | Có đường sinh Python/`.xosc` và runner batch; chưa có bằng chứng trong lượt rà soát này rằng file `.xosc` hoàn tất trên ScenarioRunner 0.9.15. Đường CARLA trong handbook không tồn tại ở `C:\CARLA\WindowsNoEditor\CarlaUE4.exe` trên máy đang xét. |
| Quan sát/đánh giá | `telemetry.py`, `threat_scoring.py`, `trajectory.py` | Có TTC/DRAC/PET, critical segments, ThreatScore và perturbation primitives; chưa có oracle PASS/FAIL/INVALID/INFRA_ERROR ổn định trên một SUT đã ghim hoặc replay quỹ đạo biến đổi trong campaign. |
| Lưu và tái dùng | HITL library và `ScenarioRAG.record_execution_result()` | Hàm ghi execution history chưa được gọi từ live replay/batch (chỉ thấy seeding baseline); chưa có `campaign_id`, `run_id`, `parent_case_id`, manifest môi trường, cache theo cấu hình, và thuật toán chọn lượt sau. |
| Giao diện | `ui-prototype/README.md`, `src/api/routes.py` | UI là demo `localStorage`, chưa gọi API/CARLA. API có route nhưng chưa chứng minh luồng đầu cuối từ màn hình đến run và report. |

Điều kiện vận hành hiện tại cũng cần xử lý: `conda` không có trên PATH, `.venv` hiện có không hoạt động ổn định, và runtime Python đi kèm Codex thiếu `fastapi`/`z3`. Vì vậy không coi việc có file Python và unit test lịch sử là bằng chứng một chiến dịch CARLA đang chạy trên máy này.

## 4. Cái gì triển khai được, theo thứ tự

### A. Hoàn thành MVP đã chốt — ưu tiên bắt buộc

1. **Ghim môi trường:** xác nhận đường cài CARLA 0.9.15, Python API tương ứng, ScenarioRunner nhánh 0.9.15, map/blueprint, Windows `-dx11`, fixed timestep và seed. Một known-good run phải trả artifact thực.
2. **Chuẩn hóa hợp đồng:** `ScenarioIR` + `catalog_snapshot_id`, `odd_version`, `runner_profile`, `sut_id`, `oracle_version`, các dải/đơn vị/giá trị khóa. Cùng một object đi qua generate, validate, preview và export.
3. **Chạy kiểm chứng `.xosc`:** lập danh sách action/condition thật sự dùng trong một family, đối chiếu [support matrix](https://github.com/carla-simulator/scenario_runner/blob/master/Docs/openscenario_support.md), rồi đo tỷ lệ hoàn tất trên runner; XML parse thành công không tính là chạy thành công.
4. **Đưa UI qua API:** nối màn tạo/kiểm tra/duyệt/thư viện với backend; yêu cầu đăng nhập/role tối thiểu, mỗi quyết định gắn một revision bất biến. Không hiển thị số liệu demo như telemetry thật.
5. **Artifact từng run:** luôn lưu IR, `.xosc`, script, telemetry, verdict, stderr, map/SUT/CARLA/runner version, seed, cấu hình fixed-step và hash. Tách `INVALID` khỏi `INFRA_ERROR`.

### B. Vòng lặp tìm lỗi kiểu ScenGE — phần mở rộng có thể làm với code hiện có

1. **Campaign store:** bảng `campaign`, `candidate`, `run`, `artifact`, `parent_child` trong SQLite; khóa duy nhất cho cấu hình và môi trường để không chạy trùng. Mỗi candidate giữ lineage và lý do sinh.
2. **Oracle rõ nghĩa:** một SUT baseline (ví dụ CARLA Behavior Agent được ghi phiên bản, không gọi là AEB sản xuất), luật PASS/FAIL dựa trên va chạm và/hoặc robustness liên tục từ TTC/khoảng cách/DRAC; lưu cả raw metrics.
3. **Bộ chọn có ngân sách:** bắt đầu bằng constrained grid/random trên 1–2 tham số; dùng ThreatScore/critical segment để ưu tiên candidate, nhưng chỉ kết luận từ kết quả simulation. So sánh với random ở cùng số lần chạy.
4. **Tìm cặp biên cục bộ:** quét thô khoảng cách xe máy–ego để phát hiện đảo PASS/FAIL; nếu quan hệ phù hợp mới thu hẹp bằng bisection. Replay hai hàng xóm, lặp seed gần biên nếu kết quả bất định. Không tuyên bố tìm “biên an toàn” toàn cục.
5. **Đóng vòng:** sau mỗi run, lưu manifest và telemetry, gọi `record_execution_result`, cập nhật xếp hạng/coverage, tạo candidate con hợp lệ, cho reviewer đưa case giá trị vào regression suite. Đây là khối nối còn thiếu.

### C. Để sau khi có baseline đo được

- PGD/attention trên quỹ đạo như ScenGE: đòi hỏi replay actor trajectory có kiểm soát và mục tiêu khả vi hoặc surrogate; các hàm perturbation hiện tại chưa đủ.
- Bayesian optimization, evolutionary search, RL adversary, nhiều ego policies/multi-map: chỉ thêm khi random/grid baseline, oracle và reproducibility ổn định.
- “Vietnam traffic prior”: [PHENIKAA](https://github.com/phenikaa-dataset/phenikaa-devkit) là nguồn perception Việt Nam đáng xem nhưng trang chính thức chưa chứng minh có quỹ đạo tương tác map-aligned phù hợp để hiệu chỉnh cut-in. [pNEUMA](https://open-traffic.epfl.ch/) và [SinD](https://github.com/SOTIF-AVLab/SinD) có trajectory xe máy nhưng không phải dữ liệu Việt Nam; dùng để thử phương pháp, ghi rõ provenance, không gắn nhãn phân phối Việt Nam.

## 5. Kiến trúc đích của vòng lặp

```text
Người dùng/ODD → Draft ScenarioIR → Validator + human review
    → Candidate sampler (budget + constraints + dedup)
    → CARLA worker → telemetry + oracle + immutable RunManifest
    → Campaign store / ranked failure corpus
    → selector: promising fail / near miss / coverage gap
    → mutation trong ODD → candidate mới → chạy tiếp
    → replay xác nhận → reviewer → regression library + .xosc/report
```

API/UI nên tách khỏi CARLA worker để một lần crash hoặc timeout không làm hỏng trạng thái campaign. Tác vụ tìm kiếm phải có `max_runs`, timeout, seed policy và khả năng resume. Cần pin một SUT để FAIL có nghĩa; nếu chỉ điều khiển ego bằng autopilot thay đổi không kiểm soát, kết quả không đủ làm bằng chứng so sánh.

## 6. Chỉ số và cổng quyết định

| Cổng | Điều kiện tối thiểu trước khi đi tiếp |
|---|---|
| G0 — đường chạy thật | Một case thủ công hoàn tất trên CARLA/ScenarioRunner đã ghim; có exit status, telemetry và artifact. |
| G1 — độ tin cậy | Cùng cấu hình + seed replay nhiều lần; phân loại rõ PASS/FAIL/INVALID/INFRA_ERROR; giải thích chênh lệch nếu không tất định. |
| G2 — vòng lặp | Campaign chạy đến ngân sách, lưu mọi candidate/run, resume được, không mất log khi CARLA lỗi. |
| G3 — hiệu quả tìm lỗi | Trên fixture cố định, cùng ngân sách, bộ chọn tìm failure/bracket tốt hơn random baseline; báo cả mẫu số và số run. |
| G4 — giá trị người dùng | Một kỹ sư ADAS đánh giá case, lý do duyệt và report có hữu ích hơn quy trình thủ công hay không. |

Chỉ số nên báo: tỷ lệ cấu hình hợp lệ, tỷ lệ chạy hoàn tất, tỷ lệ replay nhất quán, số run/phút GPU cho một failure được xác nhận, số case trùng, độ rộng bracket cục bộ, tỷ lệ `.xosc` chạy hoàn tất và thời gian review. [ISO 21448](https://www.iso.org/standard/77490.html) là bối cảnh SOTIF cho V&V; kết quả prototype không phải chứng nhận an toàn.

## 7. Rủi ro và quyết định sản phẩm

- **Phạm vi:** scope 23/09 đặt closed-loop ngoài MVP. Muốn đưa săn lỗi vào bản demo chính thức cần cập nhật Brief/PRD và ngân sách mô phỏng; không nên gọi đó là tính năng MVP đã chốt.
- **Tương thích:** ScenGE công bố stack Linux/CARLA 0.9.13, P-065 nhắm Windows/CARLA 0.9.15. Mượn phương pháp, tránh port nguyên repo trước khi đường chạy P-065 ổn định.
- **Tiêu chuẩn:** [ASAM OpenSCENARIO](https://simulation.pages.asam.net/openscenario/openscenario-antora-gen/ASAM_OpenSCENARIO_XML/current_xml_v1.x/09_reuse_mechanisms/09_03_parameter_distribution.html) hỗ trợ không gian tham số; CARLA ScenarioRunner chỉ chạy một tập con, vì vậy phải công bố tập con đã thử.
- **Giấy phép:** Chat2Scenic ghi CC BY-NC 4.0, ScenGE ghi MIT trong repo. Tham khảo ý tưởng được; sao chép code hoặc benchmark cần rà điều kiện giấy phép cụ thể.
- **Chứng cứ:** một va chạm có thể là do spawn không hợp lệ, lỗi hạ tầng hoặc controller baseline, không mặc nhiên là lỗi ADS. Manifest, oracle và replay là điều kiện để gọi một case là failure có giá trị.

## 8. Việc nên làm ngay

1. Chốt bằng văn bản **family đầu tiên, map, SUT baseline, oracle, seed, fixed timestep, phiên bản CARLA/ScenarioRunner**.
2. Sửa môi trường Python và chạy một case `.py` cùng một case `.xosc` trên CARLA thật; lưu bằng chứng, không suy đoán từ unit test.
3. Thêm `RunManifest` và outcome bốn trạng thái vào backend, nối `HITLLifecycleManager.replay()` với execution history.
4. Dựng campaign runner 1 chiều bằng runner giả lập để test tìm cặp PASS/FAIL; sau đó thay adapter CARLA.
5. Đo kết quả với random baseline cùng ngân sách trước khi thêm PGD, BO hay RL.

Các ước tính hiệu quả, độ an toàn và tính thương mại vẫn là giả thuyết cho đến khi có run thật và người dùng mục tiêu xác nhận.
