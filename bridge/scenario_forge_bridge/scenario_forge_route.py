"""Khoảng cách dọc một route tới một mốc trên route đó (gate của lần chạy xuất phát từ đứng yên).

Đo theo đường thẳng dọc hướng của gate sẽ sai ở khúc cua hoặc khi qua junction: xe đang ôm cua trông gần gate hơn
nhiều so với thực tế. Route (các waypoint ScenarioRunner giao cho controller, hoặc route của sf_ads) đi theo làn, nên
khoảng cách dọc route chính là quãng xe còn phải chạy.

Python thuần: các controller của ScenarioRunner (scenario_forge_ads_gate.py, scenario_forge_vehicle_control.py) và
phần verdict của Bridge đều dùng chung.
"""

import math

# Số đoạn tìm phía trước đoạn tìm thấy gần nhất: route đi gần chính nó (vòng lặp) không bao giờ bị nhảy cóc.
WINDOW = 20


class Ruler:

    def __init__(self, points, mark):
        """points: [(x, y), ...] (ít nhất hai điểm); mark: (x, y) nằm trên hoặc gần route."""
        self._points = [(float(x), float(y)) for x, y in points]
        self._lengths = [0.0]
        # Không dùng zip(strict=): Python của ScenarioRunner có thể cũ hơn 3.10.
        for index in range(1, len(self._points)):
            (ax, ay), (bx, by) = self._points[index - 1], self._points[index]
            self._lengths.append(self._lengths[-1] + math.hypot(bx - ax, by - ay))
        self._mark, _ = self._project(mark[0], mark[1], 0, len(self._points) - 1)
        self._segment = 0

    def to_mark(self, x, y):
        """Mốc còn cách (x, y) bao xa dọc route; âm khi đã qua."""
        here, self._segment = self._project(x, y, self._segment, self._segment + WINDOW)
        return self._mark - here

    def _project(self, x, y, first, last):
        last = min(last, len(self._points) - 2)
        best = None
        for index in range(first, last + 1):
            (ax, ay), (bx, by) = self._points[index], self._points[index + 1]
            dx, dy = bx - ax, by - ay
            span = dx * dx + dy * dy
            share = ((x - ax) * dx + (y - ay) * dy) / span if span > 0 else 0.0
            # Trước điểm đầu và sau điểm cuối của route thì đường kéo dài tiếp; ở giữa thì lấy điểm gần nhất trên đoạn.
            share = max(share, 0.0) if index > 0 else share
            share = min(share, 1.0) if index < len(self._points) - 2 else share
            gap = math.hypot(ax + share * dx - x, ay + share * dy - y)
            if best is None or gap < best[0]:
                best = (gap, self._lengths[index] + share * math.sqrt(span), index)
        return best[1], best[2]
