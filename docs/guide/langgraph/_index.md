---
title: "LangGraph Agent"
description: "Planner và workflow LangGraph sinh kịch bản của Scenario Forge"
weight: 3
---

Phần này mô tả agent sinh kịch bản của Scenario Forge (`agent/`): một planner LLM đánh giá mô tả và lập khung các case, rồi một workflow LangGraph có kiểm soát dựng từng case. LLM đọc map qua tool và nộp kịch bản; việc kiểm tra bằng mô phỏng, tự chỉnh số, sinh OpenSCENARIO và chạy thử trên CARLA do code tất định làm. Bản đầy đủ nằm ở [Chương 4](../chapter-04.md).

## Trang trong mục này

- [State](state.md) — State nhỏ, dữ liệu lớn đi qua runtime context
- [Nodes & Edges](nodes-and-edges.md) — 4 node, cạnh điều kiện, vòng sửa lỗi có giới hạn
- [Tools](tools.md) — Tool đọc lane graph và tool nộp kịch bản
