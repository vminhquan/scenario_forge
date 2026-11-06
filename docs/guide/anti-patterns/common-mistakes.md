---
title: "Lỗi thường gặp"
description: "Những sai lầm Scenario Forge đã gặp và cách tránh"
weight: 1
---

# Lỗi thường gặp

Mỗi mục dưới đây là một lỗi đã xảy ra thật trong dự án.

## 1. Giao cho LLM việc code kiểm tra được

**Triệu chứng:** LLM chọn sai tham số thao tác cả 3 lần; LLM chặn yêu cầu vì đoán CARLA không có preset thời tiết.

**Cách tránh:** việc gì là phép tính hoặc tra cứu dữ liệu thì để code làm (kiểm tra động học, sửa tham số, kiểm tra preset). LLM chỉ làm phần ngôn ngữ, và đầu ra của nó luôn đi qua kiểm tra.

## 2. Coi thiếu thông tin là lỗi

**Triệu chứng:** prompt ngắn như "tạt đầu" bị chặn với lý do "không có thông tin về tốc độ, thời tiết".

**Cách tránh:** phần prompt không nói thì lấy mẫu để phủ các trường hợp. Chỉ chặn khi người dùng yêu cầu rõ điều ngoài miền hỗ trợ, và bắt buộc trích dẫn nguyên văn để code kiểm chứng.

## 3. Gộp các yêu cầu mâu thuẫn

**Triệu chứng:** form chọn "trời quang", prompt nói "mưa tầm tã"; hệ thống gộp thành "mưa + nắng" nên không preset nào khớp và mọi map đều lỗi.

**Cách tránh:** đặt thứ tự ưu tiên rõ ràng (prompt nói rõ thì ưu tiên prompt), không gộp các nguồn ràng buộc một cách máy móc.

## 4. Đưa giá trị thay đổi theo mỗi lần chạy vào hash

**Triệu chứng:** mỗi lần đồng bộ lại cùng một map lại tạo snapshot mới, vì ID actor của đèn giao thông do CARLA cấp lại mỗi lần mở map.

**Cách tránh:** hash chỉ tính trên nội dung ổn định; loại các ID runtime.

## 5. Đánh dấu cả map là "không phù hợp" vì lỗi của một biến thể

**Triệu chứng:** một biến thể lỗi thời tiết làm cả 12 map bị loại khỏi phiên, nên 9 biến thể còn lại cũng lỗi.

**Cách tránh:** chỉ đánh dấu map khi lỗi thật sự thuộc về map (không có vị trí tạt đầu, không có vị trí theo yêu cầu); lỗi phụ thuộc lựa chọn của biến thể thì chỉ áp cho biến thể đó.

## 6. Ghi dữ liệu lớn trong một lệnh trên Postgres gói free

**Triệu chứng:** đồng bộ Town04 làm Postgres khởi động lại; Backend báo `Connection refused`, rồi `Name or service not known`.

**Cách tránh:** nén dữ liệu lớn, tách bảng, lưu một lần theo hash; mỗi lệnh ghi giữ ở mức dưới 1 MB.

## 7. Tin vào dạng dữ liệu của dịch vụ khác

**Triệu chứng:** trang chi tiết test case sập (`e.actors is not iterable`) vì đọc dữ liệu theo dạng của agent cũ.

**Cách tránh:** kiểm tra dạng dữ liệu trước khi dùng, và có error boundary hiển thị nội dung lỗi thay vì trang lỗi chung chung.

## 8. Giả định cách công cụ ngoài đọc file của mình

**Triệu chứng:** XOSC hợp lệ với XSD nhưng ScenarioRunner báo "no criteria", camera không thấy xe, kịch bản dừng sau 0.6 giây.

**Cách tránh:** đọc mã nguồn của công cụ để biết nó thật sự hiểu file thế nào (xe ego nhận qua `type="ego_vehicle"`, tên actor lấy từ tên `ScenarioObject`, Act dừng khi các maneuver xong), rồi viết test cho từng điểm.
