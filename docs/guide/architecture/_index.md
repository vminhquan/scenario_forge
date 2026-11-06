---
title: "System Architecture"
description: "Kiến trúc của Scenario Forge: Frontend, Backend, Agent, Bridge và CARLA"
weight: 2
---

Phần này tóm tắt kiến trúc của Scenario Forge: bốn thành phần (Frontend, Backend, Agent, Bridge), cách chúng giao tiếp, dữ liệu trung tâm là catalog snapshot của CARLA, hai chế độ runtime `SHARED` / `OWN`, và ranh giới giữa phần do LLM làm với phần do code tất định làm. Bản đầy đủ nằm ở [Chương 3](../chapter-03.md).

## Trang trong mục này

- [System Design](system-design.md) — Sơ đồ thành phần, luồng đồng bộ, sinh và chạy test case
