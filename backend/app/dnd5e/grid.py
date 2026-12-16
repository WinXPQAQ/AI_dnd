"""Sparse 5-ft cells. Distance, movement cost, and lines of effect are distinct."""

from __future__ import annotations

from fractions import Fraction
from heapq import heappop, heappush

Position = tuple[int, int]
CELL_FEET = 5
_LIGHT_LEVELS = ("dark", "dim", "bright")
COMPASS_DIRECTIONS = {
    "n": (0, 1), "ne": (1, 1), "e": (1, 0), "se": (1, -1),
    "s": (0, -1), "sw": (-1, -1), "w": (-1, 0), "nw": (-1, 1),
}


def compass_direction(origin, target):
    dx, dy = (b - a for a, b in zip(position(origin), position(target)))
    if dx == dy == 0:
        return None
    if dx * dx + 2 * abs(dx * dy) < dy * dy:
        return "n" if dy > 0 else "s"
    if dy * dy + 2 * abs(dx * dy) < dx * dx:
        return "e" if dx > 0 else "w"
    return ("n" if dy > 0 else "s") + ("e" if dx > 0 else "w")


def line_direction(origin, target):
    dx, dy = (b - a for a, b in zip(position(origin), position(target)))
    if not (dx or dy) or dx and dy and abs(dx) != abs(dy):
        return None
    return compass_direction(origin, target)


def position(value) -> Position:
    if not isinstance(value, (tuple, list)) or len(value) != 2 or any(type(n) is not int for n in value):
        raise ValueError("a grid cell must contain two integer coordinates")
    return tuple(value)


def distance_ft(origin, target) -> int:
    origin, target = position(origin), position(target)
    return CELL_FEET * max(abs(origin[0] - target[0]), abs(origin[1] - target[1]))


def _edge(a, b):
    return tuple(sorted((a, b)))


class TacticalGrid:
    """Unknown cells are blocked. Wall edges and sight obscuration are independent."""

    def __init__(self, data, *, objects=None, tiny=False):
        self.tiny = tiny
        self.lighting_enabled = (data.get("lighting") or {}).get("enabled") is True
        self._ambient = {}
        self._emitters = None
        self._light_rays = {}
        self._illumination = {}
        self._light_signature = None
        self.cells = {position(p) for p in data.get("cells", ())}
        self.walls = {_edge(position(a), position(b)) for a, b in data.get("walls", ())}
        self.difficult = {position(p) for p in data.get("difficult", ())}
        self.lightly_obscured = set()
        self.obscured = {position(p) for p in data.get("obscured", ())}
        self.fog_cloud_cells = set()
        self.cover = {position(row["pos"]): row["bonus"] for row in data.get("cover", ())}
        self.cover_edges = {_edge(*map(position, row["cells"])): row["bonus"]
                            for row in data.get("cover_edges", ())}
        self.hazards = {position(row["pos"]): row["kind"] for row in data.get("hazards", ())}
        self.movement_blocked = set()
        self.sight_blocked = set()
        self.total_cover = set()
        for edge in data.get("edges", ()):
            cells = {position(p) for p in edge["cells"]}
            override = (objects or {}).get(edge["id"], {})
            closed = override.get("closed", edge.get("closed", False))
            if not (tiny and edge.get("allows_tiny_hand")) and (
                edge.get("blocks_movement") or closed and edge.get("blocks_movement_when_closed")
            ):
                self.movement_blocked.update(cells)
            if edge.get("blocks_sight") or closed and edge.get("blocks_sight_when_closed"):
                self.sight_blocked.update(cells)
            if edge.get("total_cover") or closed and edge.get("total_cover_when_closed"):
                self.total_cover.update(cells)

    def configure_lighting(self, config, zones, emitters):
        """Ambient light depends on geometry; emitter positions and lifetimes belong to the draft."""
        self._ambient = dict.fromkeys(self.cells, _LIGHT_LEVELS.index(config.get("default_light", "dark")))
        authored = {}
        for zone, light in config.get("zone_light", {}).items():
            bounds = zones.get(zone, {}).get("bounds")
            if bounds:
                (left, bottom), (right, top) = bounds
                level = _LIGHT_LEVELS.index(light)
                for x, y in self.cells:
                    if left <= x <= right and bottom <= y <= top:
                        authored[x, y] = max(authored.get((x, y), 0), level)
        self._ambient.update(authored)
        for floor in config.get("min_light_cells", ()):
            cell = position(floor["pos"])
            if cell in self.cells:
                self._ambient[cell] = max(self._ambient[cell], _LIGHT_LEVELS.index(floor["light"]))
        self._emitters = emitters

    def light_at(self, cell):
        if not self.lighting_enabled or self._emitters is None:
            return "bright"
        sources = tuple(self._emitters())
        if sources != self._light_signature:
            self._illumination = self._ambient.copy()
            self._light_signature = sources
            for source, bright, radius, circular in sources:
                if source not in self.cells:
                    continue
                for dest in self.cells:
                    distance = distance_ft(source, dest)
                    if distance > radius or circular and sum(
                        ((a - b) * CELL_FEET) ** 2 for a, b in zip(source, dest)
                    ) > radius ** 2:
                        continue
                    pair = _edge(source, dest)
                    if pair not in self._light_rays:
                        self._light_rays[pair] = self.has_clear_path(source, dest)
                    if self._light_rays[pair]:
                        level = 2 if bright and distance <= bright else 1
                        self._illumination[dest] = max(self._illumination[dest], level)
        return _LIGHT_LEVELS[self._illumination.get(position(cell), 0)]

    def effective_light(self, origin, target, darkvision_ft=0):
        level = self.light_at(target)
        if level != "bright" and darkvision_ft > 0 and distance_ft(origin, target) <= darkvision_ft:
            return _LIGHT_LEVELS[_LIGHT_LEVELS.index(level) + 1]
        return level

    def _open(self, a, b):
        return a in self.cells and b in self.cells and _edge(a, b) not in self.walls

    def _cross(self, a, b, blocked=()):
        if a[0] == b[0] or a[1] == b[1]:
            return self._open(a, b)
        # At a corner, require at least one unobstructed side of the diagonal.
        sides = ((a[0], b[1]), (b[0], a[1]))
        return any(side not in blocked and self._open(a, side) and self._open(side, b) for side in sides)

    def step_cost_ft(self, origin, target):
        a, b = position(origin), position(target)
        if (distance_ft(a, b) != CELL_FEET or b in self.movement_blocked or not self._cross(a, b)
                or a[0] != b[0] and a[1] != b[1] and all(
                    p in self.movement_blocked or not (self._open(a, p) and self._open(p, b))
                    for p in ((a[0], b[1]), (b[0], a[1]))
                )):
            return None
        return CELL_FEET * (2 if b in self.difficult and not self.tiny else 1)

    def shove_destinations(self, origin, target, *, occupied=()):
        """Legal one-cell pushes, in the order used for an unspecified destination."""
        origin, target = position(origin), position(target)
        vx, vy = target[0] - origin[0], target[1] - origin[1]
        direct = target[0] + (vx > 0) - (vx < 0), target[1] + (vy > 0) - (vy < 0)
        reach = distance_ft(origin, target)
        candidates = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                dot = dx * vx + dy * vy
                cell = target[0] + dx, target[1] + dy
                if (dot > 0 and cell not in occupied and distance_ft(origin, cell) > reach
                        and self.step_cost_ft(target, cell) is not None):
                    candidates.append((cell != direct, -dot, cell))
        return tuple(cell for _, _, cell in sorted(candidates))

    def repelling_path(self, origin, target, feet):
        """Extend the line through the two cell centers on the 5-ft grid."""
        origin, target = position(origin), position(target)
        vx, vy = (b - a for a, b in zip(origin, target))
        span = max(abs(vx), abs(vy))
        if span == 0:
            return []
        return [
            [coordinate + (-1 if delta < 0 else 1) * ((2 * abs(delta) * step + span) // (2 * span))
             for coordinate, delta in zip(target, (vx, vy))]
            for step in range(1, feet // CELL_FEET + 1)
        ]

    def _ray(self, origin, target, *, sight=False):
        origin, target = position(origin), position(target)
        if origin not in self.cells or target not in self.cells:
            return None
        blocked = self.total_cover | self.obscured | self.sight_blocked if sight else self.total_cover
        p = origin
        cells = [p]
        dx, dy = target[0] - p[0], target[1] - p[1]
        steps = (1 if dx > 0 else -1, 1 if dy > 0 else -1)
        crossed = [0, 0]
        spans = (abs(dx), abs(dy))
        while p != target:
            times = [Fraction(2 * crossed[i] + 1, 2 * spans[i]) if crossed[i] < spans[i] else 2
                     for i in range(2)]
            first = min(times)
            nxt = tuple(p[i] + steps[i] if times[i] == first else p[i] for i in range(2))
            if not self._cross(p, nxt, blocked):
                return None
            for i in range(2):
                crossed[i] += times[i] == first
            cells.append(nxt)
            p = nxt
        return cells

    def has_clear_path(self, origin, target) -> bool:
        cells = self._ray(origin, target)
        return cells is not None and not self.total_cover.intersection(cells)

    def circle_cells(self, center, radius_ft):
        x, y = position(center)
        radius = radius_ft / CELL_FEET
        return sorted(cell for cell in self.cells if (cell[0] - x) ** 2 + (cell[1] - y) ** 2 <= radius ** 2
                      and self.has_clear_path(center, cell))

    def square_cover(self, anchor, side_ft):
        """Map cells in a southwest-anchored square to their cover bonuses."""
        x, y = position(anchor)
        count = side_ft // CELL_FEET
        covered = {}
        for dx in range(count):
            for dy in range(count):
                cell = (x + dx, y + dy)
                if (cover := self.cover_bonus(anchor, cell)) is not None:
                    covered[cell] = cover
        return covered

    def forward_cube_cells(self, origin, direction):
        """The nine floor cells of a 15-foot cube starting on a cardinal face."""
        x, y = position(origin)
        dx, dy = COMPASS_DIRECTIONS[direction]
        candidates = ((x + dx * depth - dy * side, y + dy * depth + dx * side)
                      for depth in (1, 2, 3) for side in (-1, 0, 1))
        return [cell for cell in candidates if self.has_clear_path(origin, cell)]

    def center_path(self, origin, target):
        """Centers swept along a ray, or None when it crosses total cover."""
        ray = self._ray(origin, target)
        return ray if ray is not None and not self.total_cover.intersection(ray) else None

    def line_cover(self, origin, direction, length_ft=100):
        x, y = position(origin)
        dx, dy = COMPASS_DIRECTIONS[direction]
        cells = {}
        for step in range(1, length_ft // CELL_FEET + 1):
            cell = (x + step * dx, y + step * dy)
            cover = self.cover_bonus(origin, cell)
            if cover is None:
                break
            cells[cell] = cover
        return cells

    silence_cells = frozenset()

    def sound_path(self, origin, target):
        ray = self.center_path(origin, target)
        return ray is not None and not self.silence_cells.intersection((position(origin), *ray))

    def cone_cover(self, origin, direction, length_ft):
        """Map covered cell centers to their Dexterity-save cover bonuses."""
        origin = position(origin)
        vx, vy = COMPASS_DIRECTIONS[direction]
        length = length_ft // CELL_FEET
        max_depth_sq = length * length * (vx * vx + vy * vy)
        footprint = {}
        for dx in range(-length, length + 1):
            for dy in range(-length, length + 1):
                depth = dx * vx + dy * vy
                lateral = abs(dx * vy - dy * vx)
                if 0 < depth and depth * depth <= max_depth_sq and 2 * lateral <= depth:
                    cell = (origin[0] + dx, origin[1] + dy)
                    if (cover := self.cover_bonus(origin, cell)) is not None:
                        footprint[cell] = cover
        return footprint

    def has_clear_path_to_surface(self, origin, target) -> bool:
        cells = self._ray(origin, target)
        return cells is not None and not self.total_cover.intersection(cells[:-1])

    def can_see(self, origin, target, *, darkvision_ft=0) -> bool:
        cells = self._ray(origin, target, sight=True)
        return (cells is not None and not (self.obscured | self.sight_blocked | self.total_cover).intersection(cells)
                and self.effective_light(origin, target, darkvision_ft) != "dark")

    def can_see_surface(self, origin, target, *, darkvision_ft=0) -> bool:
        cells = self._ray(origin, target, sight=True)
        return (cells is not None and cells[-1] not in self.fog_cloud_cells
                and not (self.obscured | self.sight_blocked | self.total_cover).intersection(cells[:-1])
                and self.effective_light(origin, target, darkvision_ft) != "dark")

    def visible_fog_front(self, origin):
        """Return only the exposed fog surfaces, separate from entity visibility."""
        solid = self.sight_blocked | self.total_cover
        opaque = solid | self.obscured
        return {cell for cell in self.obscured - solid
                if (ray := self._ray(origin, cell, sight=True)) is not None
                and not opaque.intersection(ray[:-1])}

    def cover_bonus(self, origin, target):
        cells = self._ray(origin, target)
        if cells is None or self.total_cover.intersection(cells):
            return None  # total cover
        cell_cover = max((self.cover.get(p, 0) for p in cells[1:]), default=0)
        if not self.cover_edges:
            return cell_cover
        return max(cell_cover, max((self._crossing_cover(a, b) for a, b in zip(cells, cells[1:])), default=0))

    def _crossing_cover(self, a, b):
        if a[0] == b[0] or a[1] == b[1]:
            return self.cover_edges.get(_edge(a, b), 0)
        # At an exact corner either open side is a valid line.
        sides = ((a[0], b[1]), (b[0], a[1]))
        return min(max(self.cover_edges.get(_edge(a, side), 0), self.cover_edges.get(_edge(side, b), 0))
                   for side in sides if side not in self.total_cover and self._open(a, side) and self._open(side, b))

    def path(self, origin, target, *, occupied=(), radius_center=None, radius_ft=None,
             extra_ft=0, first_blocked=None, pass_through=(), allowed=None):
        origin, target = position(origin), position(target)
        best, previous = self.walk_costs(
            origin, target=target, occupied=occupied, radius_center=radius_center,
            radius_ft=radius_ft, extra_ft=extra_ft, first_blocked=first_blocked, pass_through=pass_through, allowed=allowed,
        )
        if target not in best:
            return None
        result = []
        while target != origin:
            result.append(target)
            target = previous[target]
        return list(reversed(result))

    def walk_costs(self, origin, *, target=None, occupied=(), radius_center=None, radius_ft=None,
                   extra_ft=0, first_blocked=None, allowed=None, terminal=(),
                   max_cost=None, flying=False, pass_through=()):
        occupied = {position(p) for p in occupied}
        pass_through = {position(p) for p in pass_through}
        if origin not in self.cells or target in occupied or target in pass_through:
            return {}, {}
        best = {origin: 0}
        previous = {}
        queue = [(0, origin)]
        while queue:
            cost, cell = heappop(queue)
            if cell == target:
                break
            if cost != best[cell] or cell in terminal and cell != origin:
                continue
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nxt = cell[0] + dx, cell[1] + dy
                    step = self.step_cost_ft(cell, nxt)
                    if (step is None or nxt in occupied or cell == origin and nxt == first_blocked
                            or allowed is not None and nxt not in allowed
                            or radius_center is not None and distance_ft(radius_center, nxt) > radius_ft):
                        continue
                    next_cost = cost + (5 if flying else step) + extra_ft
                    if ((max_cost is None or next_cost <= max_cost)
                            and (nxt not in best or next_cost < best[nxt])):
                        best[nxt] = next_cost
                        previous[nxt] = cell
                        heappush(queue, (next_cost, nxt))
        return best, previous
