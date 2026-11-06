# RAV-03 — kiểm chứng nguồn dữ liệu và kế hoạch thu thập

**Ngày kiểm tra URL: 17/09/2026 (ICT).** Phạm vi là RAV-03: dự án sinh viên 6
tuần, mô phỏng CARLA các tương tác xe máy ở Hà Nội/TP.HCM. Đây là báo cáo
*metadata và đường truy cập*; nhóm chưa tải dữ liệu lớn, chưa có dữ liệu video,
ảnh hay nhãn nào trong workspace, và không được suy diễn điều ngược lại.

## Kết luận vận hành

Không lấy dữ liệu camera công an/ITS làm tiền đề tiến độ. Đường hợp lý nhất là
time-box xác minh một nguồn Việt Nam (PHENIKAA trước, UIT-ADrone bổ trợ) trong
tuần 1, đồng thời chuẩn bị một baseline synthetic CARLA có gắn nhãn rõ là giả
lập. Chỉ hiệu chỉnh định lượng khi đã mở được một tập con hợp lệ và kiểm tra
schema thực tế; nếu không, demo phải gọi các tham số là **giả định/stress test**,
không phải “hành vi điển hình ở Việt Nam”.

## Nhật ký nguồn và trạng thái truy cập

| Nguồn | Bằng chứng đã kiểm tra | Truy cập / điều khoản | Modalities, kích thước công bố và phù hợp | Trạng thái thực tế 17/09 |
|---|---|---|---|---|
| **PHENIKAA Open Dataset** (Việt Nam) | [devkit chính thức](https://github.com/phenikaa-dataset/phenikaa-devkit) công bố 1.500 sequence × 20 s, chọn từ >200 h lái xe ở giao thông Việt Nam; 10 camera (4 blind-spot, 6 long-range), 5 LiDAR, 36M 3D boxes và lớp Rider. | README ghi [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/); link full data là Google Drive. Khi mở link trong phiên kiểm tra này, Drive chuyển tới đăng nhập Google. Không thấy manifest, dung lượng tổng, hay form/access request công khai trong README. | Ảnh đa camera + LiDAR + annotations; devkit có tutorial load annotations, calibration, chiếu 3D box. Rất mạnh cho mật độ xe máy, điểm mù và che khuất. Tuy nhiên metadata công khai mô tả **3D perception**, không xác nhận track ID xuyên frame, ego pose hay quỹ đạo xe máy; chưa được gọi là trajectory dataset. | Devkit/metadata: **đã truy cập**. Full data, điều khoản hiển thị tại Drive và schema/size thật: **chưa xác minh**. Không tải. Đây là ứng viên A, không phải dependency đã có. |
| **UIT-ADrone** (TP.HCM) | [trang nhóm UIT](https://uit-together.github.io/datasets/UIT-ADrone/) công bố 51 video, 206.194 frame, khoảng 6,5 h; drone DJI Mavic Mini 2, 30 fps, 920×1080, cao 50–70 m; ba vòng xoay TP.HCM/VNU. Trang nêu đông xe máy, occlusion và 10 dạng bất thường. | Có link Google Drive công khai từ trang nhưng không có license/terms trên trang. Trong phiên kiểm tra, Drive chỉ trả trang mobile/input, không liệt kê tệp hay dung lượng để xác nhận tải được. Phải hỏi tác giả và lưu chấp thuận bằng văn bản trước khi dùng/đưa demo. | Video từ góc trên cao; COCO `train.json`/`test.json`, box detection và nhãn bất thường theo frame `.npy`. Có thể đo tỷ lệ che khuất/cảnh vòng xoay và đặt taxonomy tình huống. Không có công bố về camera calibration, homography hay ID track liên tục; không dùng để suy ra tốc độ/metre gap cho CARLA nếu chưa kiểm tra tệp thật. | Metadata: **đã truy cập**. License, file list/size, quyền tải và schema thực: **chưa xác minh**. Không tải. Ứng viên B chỉ cho qualitative validation/tình huống. |
| **IDD / IDD Temporal / I2WDD** (Ấn Độ) | [INSAAN/IIIT](https://insaan.iiit.ac.in/) liệt kê IDD 117k (72 GB), I2WDD 19,4 GB và IDD Temporal 7 phần (tổng xấp xỉ 109 GB); [IDD portal](https://idd.insaan.iiit.ac.in/accounts/login/) yêu cầu tài khoản và nói license hiển thị trước khi tải. | [Research Use License](https://india-data.org/licenses/idd-crs-license) cho phép nghiên cứu/giảng dạy/phi thương mại, cấm phân phối dataset/phiên bản sửa đổi, nhận diện người/xe và dùng thương mại. Chỉ quyết định sau khi tài khoản thấy license của đúng gói. | Bối cảnh giao thông “unstructured” và xe hai bánh là gần Việt Nam hơn Mỹ. IDD Temporal là lựa chọn có chuỗi khung hình, nhưng metadata đã thấy không đủ để khẳng định motorcycle track/camera intrinsics. I2WDD đáng hỏi chính thức, song mục đích/modalities cụ thể chưa được xác minh ở trang public. | Có catalog + license: **đã kiểm tra**; tài khoản/tải, từng manifest và nhãn phù hợp: **chưa**. Không tải. Fallback regional có độ trễ đăng ký và >6 tuần nếu lấy full set. |
| **BDD100K MOT** (dashcam Hoa Kỳ) | [repo/dataset chính thức](https://github.com/bdd100k/bdd100k) công bố 100K video dashcam × 40 s, >1.000 h, GPS/IMU; hỗ trợ tracking. Tài liệu MOT ghi 1.400/200/400 sequence train/val/test, khoảng 40 s ở 5 fps (~200 frame), ID object dùng xuyên frame và có che khuất/tái xuất hiện. | [User portal](https://bdd-data.berkeley.edu/) là đường tải chính thức; [license dữ liệu](https://github.com/bdd100k/bdd100k/blob/master/doc/source/license.rst) cho educational/research/not-for-profit không phí; thương mại bị giới hạn cho thành viên/affiliate BDD-BAIR hoặc cần liên hệ Berkeley. | Đây là lựa chọn tốt để kiểm tra pipeline trích trajectory 2D, cut-in và occlusion từ dashcam; không đại diện về hạ tầng, luồng hay tỷ trọng xe máy Việt Nam. GPS/IMU là ego trajectory, không tự biến pixel thành vị trí metric của xe máy. | Metadata/license/portal: **đã kiểm tra**; đăng nhập/manifest tải và subset thực: **chưa**. Không tải. Fallback kỹ thuật, không phải hiệu chỉnh Việt Nam. |
| **AI City Challenge** (camera giao thông, chủ yếu Mỹ/không phải VN) | [trang access chính thức](https://www.aicitychallenge.org/ai-city-challenge-dataset-access/) nói một số gói 2021–2025 còn tải được không cần form; chỉ các gói liệt kê còn available. Bài [CityFlow](https://openaccess.thecvf.com/content/CVPR2022W/AICity/papers/Naphade_The_6th_AI_City_Challenge_CVPRW_2022_paper.pdf) mô tả traffic-camera nhiều giao lộ, homography ground-plane và đã che biển số/mặt. | Đừng suy rộng “quick access” cho mọi track: [2025 Track 2](https://www.aicitychallenge.org/2025-track2/) lại yêu cầu form và approval qua email. Xác minh đúng track/license trước khi tải. | Dùng được làm mẫu camera cố định, occlusion/multi-view và quy trình homography, không phải nguồn xe máy VN. Không phải đường thay thế cho số liệu hành vi. | Chỉ access policy/metadata: **đã kiểm tra**; gói cụ thể, size, license và download: **chưa**. Không tải. |

### Diễn giải PHENIKAA đúng phạm vi

PHENIKAA là nguồn Việt Nam đáng ưu tiên vì có sensor coverage blind-spot và lớp
Rider, nhưng bằng chứng hiện có chỉ bảo đảm đây là nguồn **perception 3D**. Để
trích scenario động phải kiểm tra tệp thực tế của ít nhất một sequence: timestamp
đều, ID đối tượng giữ qua frame, pose/velocity hoặc calibration + ego pose, nhãn
phân biệt motorcycle/rider và đơn vị tọa độ. Nếu thiếu ID/pose, chỉ dùng box để
đo mật độ, kích thước/visibility và làm qualitative audit; không suy ra cut-in
rate, headway hay tốc độ thế giới thực. Không có bằng chứng public về thành phố
Hà Nội hay TP.HCM của các sequence, nên không gán địa danh này cho PHENIKAA.

## Quy trình acquisition tối thiểu, có kiểm soát

1. Tạo `data_register` nội bộ (URL, ngày, owner, license đã đọc, quyền sử dụng,
   cấm phân phối, subset, checksum) **trước** khi tải. Không commit video/ảnh,
   nhãn gốc, token, hoặc screenshot chứa dữ liệu nhận diện.
2. Ngày 1–2: một thành viên được phép dùng account của mình mở link PHENIKAA và
   UIT; lưu HTML/license/file-list hoặc phản hồi tác giả ngoài repo public hoặc
   ở một đường dẫn private đã xác minh là gitignored; chỉ đưa metadata đã scrub
   vào Git. Gửi câu hỏi ngắn cho UIT:
   “quyền dùng học thuật nội bộ, redisplay trong demo kín, có track ID/calibration
   không?” Không giả định im lặng là đồng ý.
3. Chỉ khi license cho phép: tải **một** sample/sequence nhỏ đã định danh (không
   bulk). Verify hash nếu publisher có; kiểm tra file mở được, timestamp,
   frame-count, IDs, class map và calibration. Ghi “downloaded/verified” chỉ sau
   check này. Với IDD/BDD/AICity, ưu tiên annotation hoặc 5–10 clip hợp lệ, không
   tải full 19–109+ GB cho sprint.
4. Không dùng video CCTV/camera công an, feed giao thông, re-upload YouTube hay
   dữ liệu cá nhân làm đường tắt. Camera cơ quan chỉ là option khi có **văn bản
   của cơ quan sở hữu** nêu mục đích, tập dữ liệu/phạm vi, retention, người truy
   cập, xử lý mặt/biển số, cách demo và cấm/cho phép chia sẻ. Chưa có văn bản =
   không có quyền truy cập trong kế hoạch, không đưa vào milestone.

## Hiệu chỉnh CARLA: phạm vi, chống selection bias

Sau khi một nguồn qua gate, trích **feature distribution**, không sao chép clip:

| Tham số CARLA | Đo từ đâu khi evidence đủ | Không được kết luận |
|---|---|---|
| Mật độ xe máy theo bối cảnh | count Rider/motorcycle theo frame/ROI; báo median, IQR, số frame/sequence và nguồn | “mật độ Hà Nội/TP.HCM nói chung” từ selection 1 nguồn hoặc 1 vòng xoay |
| Cut-in | chỉ từ track ID + frame time; định nghĩa trước: xe máy chuyển vào corridor/lane ego trong cửa sổ T, báo số event/denominator | tỷ lệ cut-in từ box rời hoặc video không có track |
| Che khuất | `visible/total track frames` hoặc nhãn occlusion nếu schema có; chia theo dense/intersection/roundabout | xác suất sensor CARLA nếu chưa map cấu hình camera khác nhau |
| Gap/tốc độ/lateral offset | chỉ tính mét với tọa độ 3D/ground-plane đã kiểm; giữ camera/scene riêng | đổi pixel, độ cao drone hay GPS ego thành khoảng cách xe máy mà không có calibration/pose |

Chia mẫu theo nguồn, góc camera, loại đường, ngày/đêm; không random frame rồi báo
như sample độc lập. Báo `n` sequence/clip và CI bootstrap theo **sequence**. Các
clip “abnormal”, vòng xoay và scene được curator chọn phải gắn cờ selection bias:
dùng để stress-test, không fit distribution toàn thành phố. Khoá trước 3 preset
CARLA (thưa/vừa/dày) và giữ seed; toàn bộ tham số ghi `observed`, `inferred` hoặc
`assumed` cùng nguồn/phiên bản.

## Acceptance gates và fallback theo mốc 6 tuần

| Mốc | Gate đạt | Nếu không đạt |
|---|---|---|
| Cuối ngày 2 | Có một nguồn VN có license hiển thị, quyền demo phù hợp, file-list và một sample định danh tải được. | Không chờ dữ liệu công an; dùng synthetic plan, tiếp tục hỏi publisher song song nhưng không chặn build. |
| Cuối tuần 1 | Sample mở được; class xe máy/rider, timestamp và (nếu muốn trajectory) track ID + frame continuity được chứng minh bằng script/audit. | Nếu thiếu track/calibration: hạ mục tiêu dữ liệu thật xuống density/occlusion qualitative; không calibrate metric/cut-in rate. |
| Cuối tuần 2 | Ít nhất 20 sequence/clip hợp lệ hoặc mọi sequence của subset nhỏ; báo manifest, exclusions, n events/denominator; một bảng distribution/review manual đạt. | Freeze 3 preset synthetic: motorcycle density/gap/cut-in/occlusion là **assumed stress levels**, review thủ công ≥10 run/preset; không nêu là calibrated-to-Vietnam. |
| Tuần 3–5 | Đo consistency khi chạy lại cùng seed/settings (có tolerance); dùng ≥10 seed khác để đo variation; log scenario params, collision/near-miss/visibility. | Giữ một cut-in làm core; chỉ thêm biến thể occlusion/density khi khả thi, nếu không giữ background cố định thay vì mở rộng scene/dataset. |
| Tuần 6 | Demo hiển thị provenance, license status, bias/limitations, parameter card và kết quả theo seed. | Nếu không có source nào qua gate: demo chỉ synthetic safety stress-test; loại mọi claim “validated by real Hanoi/HCMC data”. |

## Checklist trước khi tuyên bố “data-backed”

- [ ] License của **đúng dataset/subset** đã đọc, mục đích dự án và demo phù hợp.
- [ ] Có bằng chứng tải/manifest/checksum; không chỉ một URL hay repo devkit.
- [ ] Schema kiểm tra lại xác nhận motorcycle/rider và yêu cầu track/calibration
  theo loại claim.
- [ ] Feature card nêu nguồn, version/date, `n` sequence (không chỉ frame), cách
  loại mẫu, denominator, missing data và giới hạn địa lý.
- [ ] Không có raw data/private video trong Git, slide public hoặc artifact demo
  ngoài phạm vi license.

## Nguồn chính đã dùng

- PHENIKAA: [devkit và license/link tải](https://github.com/phenikaa-dataset/phenikaa-devkit), [Phenikaa-X Perception Data Platform](https://phenikaa-x.com/perception-data/).
- UIT: [UIT-ADrone dataset page](https://uit-together.github.io/datasets/UIT-ADrone/).
- Ấn Độ: [INSAAN catalog](https://insaan.iiit.ac.in/), [IDD portal](https://idd.insaan.iiit.ac.in/accounts/login/), [IDD research-use license](https://india-data.org/licenses/idd-crs-license).
- Dashcam: [BDD100K official repo](https://github.com/bdd100k/bdd100k), [data license](https://github.com/bdd100k/bdd100k/blob/master/doc/source/license.rst), [MOT format/documentation](https://github.com/JonathonLuiten/TrackEval/blob/master/docs/BDD100k-format.txt).
- Camera giao thông: [AI City access policy](https://www.aicitychallenge.org/ai-city-challenge-dataset-access/), [2025 Track 2 access condition](https://www.aicitychallenge.org/2025-track2/).
