"""Distance along a route to a mark on it (the gate of a run from standstill).

A straight line along the gate's heading measures wrongly on a bend or through a junction: a vehicle coming round a
corner looks much closer to the gate than it is. The route (the waypoints ScenarioRunner hands a controller, or
sf_ads's route) follows the lane, so distances along it are what the vehicle still has to drive.

Plain Python: ScenarioRunner's controllers (scenario_forge_ads_gate.py, scenario_forge_vehicle_control.py) and the
Bridge's verdict use it alike.
"""

import math

# Segments searched ahead of the last one found: a route that passes near itself (a loop) never jumps ahead.
WINDOW = 20


class Ruler:

    def __init__(self, points, mark):
        """points: [(x, y), ...] (at least two); mark: (x, y) on or near the route."""
        self._points = [(float(x), float(y)) for x, y in points]
        self._lengths = [0.0]
        # No zip(strict=): ScenarioRunner's Python may be older than 3.10.
        for index in range(1, len(self._points)):
            (ax, ay), (bx, by) = self._points[index - 1], self._points[index]
            self._lengths.append(self._lengths[-1] + math.hypot(bx - ax, by - ay))
        self._mark, _ = self._project(mark[0], mark[1], 0, len(self._points) - 1)
        self._segment = 0

    def to_mark(self, x, y):
        """How far along the route the mark still is from (x, y); negative once past it."""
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
            # Before the route's start and past its end the line goes on; in between, the nearest point of the segment.
            share = max(share, 0.0) if index > 0 else share
            share = min(share, 1.0) if index < len(self._points) - 2 else share
            gap = math.hypot(ax + share * dx - x, ay + share * dy - y)
            if best is None or gap < best[0]:
                best = (gap, self._lengths[index] + share * math.sqrt(span), index)
        return best[1], best[2]
