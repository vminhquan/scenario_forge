---
title: "Testing Guide"
description: "Test tự động và đánh giá trên dữ liệu thật của Scenario Forge"
weight: 5
---

Phần này mô tả cách Scenario Forge được kiểm thử: pytest cho Backend, Agent và Bridge với bản giả của CARLA, OpenAI, Backend và Bridge; kiểm tra XOSC bằng XSD; và đánh giá trên snapshot thật cùng model thật. Bản đầy đủ, kể cả cách ScenarioRunner quyết định PASS/FAIL, nằm ở [Chương 8](../chapter-08.md).

## Trang trong mục này

- [Writing Tests](writing-tests.md) — Cấu trúc test, bản giả cho từng thành phần ngoài, những gì phải kiểm tra
