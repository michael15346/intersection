"""Модель без веб-зависимостей: геометрия, очереди, движение, метрики."""
from collections import deque
from dataclasses import dataclass
import math
import random
from bisect import bisect_left, insort

SIDES = "NESW"
TURNS = ("left", "straight", "right")
STOP = 364.0
CHANGE = 150.0
EXIT_LENGTH = 364.0

STREAM_TURN = 5
STREAM_LANE = 6
STREAM_ROUTE = 7


def derive_stream(master_seed: int, stream_id: int) -> random.Random:
    """Выводит seed дочернего потока по фиксированному правилу."""
    return random.Random(master_seed * 1000 + stream_id)


def rotate(x, y, side):
    for _ in range(SIDES.index(side)):
        x, y = -y, x
    return [500 + x, 500 + y]


def node(side, lane, incoming=True):
    return rotate((-1 if incoming else 1) * (16 + 32 * lane), -96, side)


def destination(side, turn):
    return SIDES[(SIDES.index(side) + {"left": 1, "straight": 2, "right": 3}[turn]) % 4]


def turn_for(source, target):
    return {1: "left", 2: "straight", 3: "right"}.get(
        (SIDES.index(target) - SIDES.index(source)) % 4
    )


def default_connections():
    return [[s, lane, destination(s, turn), lane] for s in SIDES
            for lane, turn in enumerate(TURNS)]


def validate_connections(connections):
    if not isinstance(connections, list) or len(connections) > 108:
        raise ValueError("Ожидается список, не более 108 связей")
    result = []
    for item in connections:
        if not isinstance(item, list) or len(item) != 4:
            raise ValueError("Связь: [сторона, полоса, сторона, полоса]")
        a, i, b, j = item
        if a not in SIDES or b not in SIDES or a == b or type(i) is not int or type(j) is not int or i not in range(3) or j not in range(3):
            raise ValueError("Недопустимые вершины графа")
        if item not in result:
            result.append(item)
    return result


class Route:
    def __init__(self, connection):
        self.key = tuple(connection)
        a, i, b, j = connection
        p, q = node(a, i), node(b, j, False)
        inward = rotate(0, 1, a)
        outward = rotate(0, -1, b)
        control = min(135, math.dist(p, q) * 0.6)
        c = [p[k] + (inward[k] - 500) * control for k in range(2)]
        d = [q[k] - (outward[k] - 500) * control for k in range(2)]
        self.points, self.lengths = [], [0.0]
        for n in range(81):
            u, v = n / 80, 1 - n / 80
            point = [v**3*p[k] + 3*v*v*u*c[k] + 3*v*u*u*d[k] + u**3*q[k] for k in range(2)]
            if self.points:
                self.lengths.append(self.lengths[-1] + math.dist(point, self.points[-1]))
            self.points.append(point)
        self.length = self.lengths[-1]

    def position(self, distance):
        import bisect
        index = min(79, max(0, bisect.bisect_right(self.lengths, distance) - 1))
        a, b = self.points[index:index+2]
        portion = max(0, min(1, (distance-self.lengths[index]) / (self.lengths[index+1]-self.lengths[index])))
        return [a[k] + (b[k]-a[k])*portion for k in range(2)], math.atan2(b[1]-a[1], b[0]-a[0])


@dataclass
class Car:
    id: int
    side: str
    turn: str
    born: float
    lane: int = 1
    chosen: bool = False
    stage: str = "approach"
    s: float = 0.0
    speed: float = 0.0
    delay: float = 0.0
    route: Route | None = None


def _segment_intersection(a, b, c, d, eps=1e-8):
    """Возвращает (u, v, point) для пересечения отрезков либо None."""
    rx, ry = b[0]-a[0], b[1]-a[1]
    sx, sy = d[0]-c[0], d[1]-c[1]
    den = rx*sy-ry*sx
    if abs(den) < eps:
        return None
    qx, qy = c[0]-a[0], c[1]-a[1]
    u = (qx*sy-qy*sx)/den
    v = (qx*ry-qy*rx)/den
    if -eps <= u <= 1+eps and -eps <= v <= 1+eps:
        return max(0.0, min(1.0, u)), max(0.0, min(1.0, v)), [a[0]+u*rx, a[1]+u*ry]
    return None


def route_intersections(route_a, route_b):
    """Общие точки двух полилиний: (distance_a, distance_b, xy)."""
    found=[]
    for i, (a0,a1) in enumerate(zip(route_a.points, route_a.points[1:])):
        la=route_a.lengths[i+1]-route_a.lengths[i]
        for j, (b0,b1) in enumerate(zip(route_b.points, route_b.points[1:])):
            hit=_segment_intersection(a0,a1,b0,b1)
            if hit is None:
                continue
            u,v,pt=hit
            da=route_a.lengths[i]+u*la
            db=route_b.lengths[j]+v*(route_b.lengths[j+1]-route_b.lengths[j])
            if not any(math.dist(pt, old[2]) < 1.0 for old in found):
                found.append((da,db,pt))
    return found


class Simulation:
    def __init__(self, config, connections=None):
        if not math.isfinite(config.SPEED) or config.SPEED <= 0:
            raise ValueError("SPEED должен быть положительным")
        if not math.isfinite(config.MIN_GAP) or config.MIN_GAP < 20:
            raise ValueError("MIN_GAP должен быть не меньше 20")
        self.config = config

        self.streams = {
            "arrival_N": derive_stream(config.SEED, 1),
            "arrival_E": derive_stream(config.SEED, 2),
            "arrival_S": derive_stream(config.SEED, 3),
            "arrival_W": derive_stream(config.SEED, 4),
            "turn":      derive_stream(config.SEED, STREAM_TURN),
            "lane":      derive_stream(config.SEED, STREAM_LANE),
            "route":     derive_stream(config.SEED, STREAM_ROUTE),
        }

        self.time = 0.0
        self.cars = []
        self.pending = {s: deque() for s in SIDES}

        self.arrival_times = {s: [] for s in SIDES}
        self.arrival_idx = {s: 0 for s in SIDES}
        for side in SIDES:
            self._ensure_arrival(side)

        self.demand_events = []

        self.generated = self.completed = self.conflicts = 0
        self.total_delay = self.total_travel = 0.0
        self.contact_pairs = set()
        self.temporal_contact_pairs = set()
        self.temporal_conflicts = 0
        self.colliding = set()
        self.history = deque(maxlen=900)
        self.next_sample = 1.0

        # ИЗМЕНЕНО (Задание 2.1): накопленная задержка за весь прогон, машино-секунды.
        # Ожидание = скорость < 1 в схеме ИЛИ машина ещё в pending (не въехала).
        self.cumulative_delay = 0.0
        # ИЗМЕНЕНО (Задание 2.1): то же в разбивке по четырём въездам.
        self.cumulative_delay_by_side = {s: 0.0 for s in SIDES}

        # Секундные точки нужны только для графика. Для интеграла сохраняем каждый шаг.
        self.queue_steps = []
        self.finish_times = []
        self.queue_samples = []

        # ИЗМЕНЕНО (Задание 2.2/2.3): кортежи (born, side, delay) завершивших поездку.
        # Нужны для средней задержки по въездам и 95-го процентиля с правилом отбора.
        self.finished_cars = []

        self._intersection_cache = {}
        self.set_connections(getattr(config, "INITIAL_CONNECTIONS", default_connections()) if connections is None else connections)
        self.signals()

    def _ensure_arrival(self, side):
        idx = self.arrival_idx[side]
        if idx < len(self.arrival_times[side]):
            return
        stream = self.streams[f"arrival_{side}"]
        interval = float(self.config.ARRIVALS[side](stream))
        if not math.isfinite(interval) or interval <= 0:
            raise ValueError(f"Интервал {side} должен быть конечным и > 0")
        interval = max(0.05, interval)
        last_time = self.arrival_times[side][-1] if self.arrival_times[side] else 0.0
        # Интегрируем интенсивность через обе границы пика.
        peak = getattr(self.config, "PEAK", None)
        if peak and side == peak[0]:
            _, start, end, factor = peak
            if not (0 <= start < end and factor > 0):
                raise ValueError("Некорректный интервал пика")
            before = max(0., start - last_time)
            inside = max(0., end - max(start, last_time))
            interval -= min(max(interval - before, 0.), inside * factor) * (1 - 1 / factor)
        self.arrival_times[side].append(last_time + interval)

    def interval(self, side):
        value = float(self.config.ARRIVALS[side](self.streams[f"arrival_{side}"]))
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"Интервал {side} должен быть конечным и > 0")
        return max(0.05, value)

    def set_connections(self, connections):
        self.connections = validate_connections(connections)
        self.routes = {tuple(c): Route(c) for c in self.connections}
        # Порядок маршрутов совпадает с прежним обходом словаря.
        self.route_index = {}
        for key, route in self.routes.items():
            for lane in (None,key[1]):
                self.route_index.setdefault((key[0],key[2],lane), []).append(route)
        self.targets = {(s,t):destination(s,t) for s in SIDES for t in TURNS}

    def green(self, side, lane, turn):
        signal = getattr(self.config, "green", None)
        return True if signal is None else bool(signal(side, lane, turn, self.time))

    def available(self, car, lane=None):
        return self.route_index.get((car.side,self.targets[car.side,car.turn],lane), [])

    def position(self, car):
        if car.stage == "crossing":
            return car.route.position(car.s)
        if car.stage == "exit":
            side, lane = car.route.key[2:]
            p = rotate(16 + lane * 32, -96-car.s, side)
            v = rotate(0, -1, side)
        else:
            p = rotate(-16-car.lane*32, -460+car.s, car.side)
            v = rotate(0, 1, car.side)
        return p, math.atan2(v[1]-500, v[0]-500)

    def _shared_points(self, route_a, route_b):
        key = (route_a.key, route_b.key)
        reverse = (route_b.key, route_a.key)
        if key in self._intersection_cache:
            return self._intersection_cache[key]
        if reverse in self._intersection_cache:
            return [(b, a, p) for a, b, p in self._intersection_cache[reverse]]
        value = route_intersections(route_a, route_b)
        self._intersection_cache[key] = value
        return value

    def _route_for(self, car):
        routes = self.available(car)
        return routes[0] if routes else None

    def _distance_to_route_point(self, car, route_distance):
        if car.stage == "approach":
            return max(0.0, STOP-car.s) + route_distance
        if car.stage == "crossing":
            # Signed distance: negative means the vehicle has already passed
            # the common point, which is essential for temporal conflicts.
            return route_distance-car.s
        return math.inf

    def _eta_to_route_point(self, car, route_distance):
        distance = self._distance_to_route_point(car, route_distance)
        if not math.isfinite(distance):
            return math.inf
        if not getattr(self.config, "ACCELERATION_MODE", False):
            # В базовой модели автомобиль после снятия ограничения движется
            # с постоянной SPEED, даже если сейчас стоит у стоп-линии.
            return distance / self.config.SPEED
        speed = max(car.speed, 1.0)
        if distance < 0:
            return distance / speed
        accel = max(0.1, getattr(self.config, "MAX_ACCELERATION", 3.0))
        v0 = max(0.0, car.speed)
        vmax = self.config.SPEED
        t_to_vmax = max(0.0, (vmax-v0)/accel)
        d_to_vmax = v0*t_to_vmax + 0.5*accel*t_to_vmax*t_to_vmax
        if distance <= d_to_vmax:
            return (-v0 + math.sqrt(v0*v0 + 2*accel*distance))/accel if distance else 0.0
        return t_to_vmax + (distance-d_to_vmax)/vmax

    def _left_turn_must_yield(self, car):
        """Б1: левый поворот уступает встречному прямому/правому потоку."""
        if car.turn != "left" or car.s < STOP-120.0:
            return False
        opposing = SIDES[(SIDES.index(car.side)+2) % 4]
        own_route = self._route_for(car)
        if own_route is None:
            return False
        for other in self.cars:
            if other is car or other.side != opposing or other.turn not in ("straight", "right"):
                continue
            if other.stage == "exit":
                continue
            if other.stage == "approach" and other.s < STOP-120.0:
                continue
            other_route = self._route_for(other)
            if other_route is None:
                continue
            if other.stage == "approach" and not self.green(other.side, other_route.key[1], other.turn):
                continue
            for da, db, _ in self._shared_points(own_route, other_route):
                eta_own = self._eta_to_route_point(car, da)
                eta_other = self._eta_to_route_point(other, db)
                # Уступаем, если встречный автомобиль достигнет общей точки раньше
                # или практически одновременно (запас 1.0 с).
                if -1.0 <= eta_other <= eta_own + 1.0:
                    return True
        return False

    def _advance(self, car, limit, dt):
        """Перемещает машину с постоянной скоростью либо с ограниченным разгоном (Б2)."""
        gap = max(0.0, limit-car.s)
        if getattr(self.config, "ACCELERATION_MODE", False):
            accel = max(0.1, float(getattr(self.config, "MAX_ACCELERATION", 3.0)))
            vmax = self.config.SPEED
            v0 = max(0.0, min(car.speed, vmax))
            v1 = min(vmax, v0 + accel*dt)
            distance = v0*dt + 0.5*accel*dt*dt
            if distance >= gap:
                distance = gap
                v1 = 0.0 if gap <= 1e-9 else min(v1, math.sqrt(max(0.0, v0*v0+2*accel*gap)))
            car.s += distance
            car.speed = v1 if distance > 0 else 0.0
        else:
            distance = min(self.config.SPEED*dt, gap)
            car.s += distance
            car.speed = distance/dt if dt else 0.0

    def step(self, dt=0.05):
        self.time = round(self.time + dt, 10)
        controller = getattr(self.config, "CONTROLLER", None)
        if controller is not None:
            controller.update(self.time, self.cars)
        cfg = self.config
        entry_blocked = {side: False for side in SIDES}
        for existing in self.cars:
            if existing.stage == "approach" and existing.lane == 1 and existing.s < cfg.MIN_GAP:
                entry_blocked[existing.side] = True
        for side in SIDES:
            while True:
                self._ensure_arrival(side)
                idx = self.arrival_idx[side]
                if idx >= len(self.arrival_times[side]):
                    break
                next_born = self.arrival_times[side][idx]
                if next_born > self.time:
                    break
                born = next_born
                self.arrival_idx[side] += 1
                turn = cfg.desired_turn(side, self.streams["turn"]) if hasattr(cfg, "desired_turn") else "straight"
                if turn not in TURNS:
                    raise ValueError("desired_turn должен вернуть left, straight или right")
                self.generated += 1
                self.pending[side].append(Car(self.generated, side, turn, born))
                self.demand_events.append((born, side, turn))
            if self.pending[side] and not entry_blocked[side]:
                car = self.pending[side].popleft()
                entry_blocked[side] = True
                if getattr(cfg, "COLLECT_STATS", False):
                    car.delay = self.time - car.born
                self.cars.append(car)

        ordered_cars = sorted(self.cars, key=lambda c: c.s, reverse=True)
        # Индексы ближайших уже обработанных автомобилей. Поскольку обработка
        # идёт по убыванию s, последний элемент группы — ближайший впереди.
        front_approach = {}
        front_crossing = {}
        front_exit = {}
        lane_positions = {}
        exit_positions = {}
        for existing in self.cars:
            if existing.stage == "approach":
                lane_positions.setdefault((existing.side,existing.lane),[]).append((existing.s,existing.id))
            elif existing.stage == "exit":
                exit_positions.setdefault(existing.route.key[2:],[]).append((existing.s,existing.id))
        for values in lane_positions.values():
            values.sort()
        for values in exit_positions.values():
            values.sort()
        crossing_entry_busy = {}
        for existing in self.cars:
            if existing.stage == "crossing" and existing.s < cfg.MIN_GAP:
                crossing_entry_busy.setdefault(existing.route.key,set()).add(existing.id)
        for car in ordered_cars:
            old_s = car.s
            old_stage = car.stage
            old_lane = car.lane
            limit = math.inf
            if car.stage == "approach":
                if not car.chosen and car.s >= CHANGE:
                    candidates = sorted({r.key[1] for r in self.available(car)})
                    if candidates:
                        queues = {}
                        for lane in range(3):
                            values = lane_positions.get((car.side,lane),[])
                            idx = bisect_left(values,(car.s,-1))
                            queues[lane] = max(0,len(values)-idx-(1 if lane == car.lane else 0))
                        lane = cfg.choose_lane(car.side, car.turn, candidates, queues, self.streams["lane"]) if hasattr(cfg, "choose_lane") else candidates[0]
                        if lane not in candidates:
                            raise ValueError("choose_lane вернул недопустимую полосу")
                        values = lane_positions.get((car.side,lane),[])
                        idx = bisect_left(values,(car.s-cfg.MIN_GAP+1e-9,-1))
                        blocked = False
                        while idx < len(values) and values[idx][0] < car.s+cfg.MIN_GAP:
                            if values[idx][1] != car.id:
                                blocked = True; break
                            idx += 1
                        if not blocked:
                            car.lane, car.chosen = lane, True
                    if not car.chosen:
                        limit = CHANGE
                if not car.chosen:
                    limit = min(limit, CHANGE)
                routes = self.available(car, car.lane) if car.chosen else []
                allowed = bool(routes) and self.green(car.side, car.lane, car.turn)
                if allowed and getattr(cfg, "PROTECTED_LEFT_YIELD", False) and self._left_turn_must_yield(car):
                    allowed = False
                limit = min(limit, STOP)
                other = front_approach.get((car.side, car.lane))
                if other is not None and other.s > car.s:
                    limit = min(limit, other.s-cfg.MIN_GAP)
                self._advance(car, limit, dt)
                if car.s >= STOP and allowed:
                    free = [r for r in routes if not crossing_entry_busy.get(r.key)]
                    if free:
                        car.route = self.streams["route"].choice(free)
                        car.stage, car.s = "crossing", 0.0
                        crossing_entry_busy.setdefault(car.route.key,set()).add(car.id)
                        old_s = -max(0, STOP-old_s)
            elif car.stage == "crossing":
                limit = car.route.length
                other = front_crossing.get(car.route.key)
                if other is not None and other.s > car.s:
                    limit = min(limit, other.s-cfg.MIN_GAP)
                exits = exit_positions.get(car.route.key[2:],[])
                if exits:
                    limit = min(limit, car.route.length+exits[0][0]-cfg.MIN_GAP)
                self._advance(car, limit, dt)
                if car.s >= car.route.length:
                    old_s -= car.route.length
                    crossing_entry_busy.get(car.route.key,set()).discard(car.id)
                    car.stage, car.s = "exit", 0.0
                elif car.s >= cfg.MIN_GAP:
                    crossing_entry_busy.get(car.route.key,set()).discard(car.id)
            else:
                other = front_exit.get(car.route.key[2:])
                if other is not None and other.s > car.s:
                    limit = min(limit, other.s-cfg.MIN_GAP)
                self._advance(car, limit, dt)
            if not getattr(cfg, "ACCELERATION_MODE", False):
                car.speed = max(0, (car.s-old_s)/dt)
            if getattr(cfg, "COLLECT_STATS", False):
                car.delay += dt * max(0, 1-car.speed/cfg.SPEED)
            # Поддерживаем индексы текущих координат: это сохраняет исходную
            # семантику выбора полосы и ограничений, но убирает повторный полный
            # просмотр всех машин для каждого автомобиля.
            if old_stage == "approach":
                old_values = lane_positions.get((car.side,old_lane),[])
                old_item = (old_s,car.id)
                old_idx = bisect_left(old_values,old_item)
                if old_idx < len(old_values) and old_values[old_idx] == old_item:
                    old_values.pop(old_idx)
            elif old_stage == "exit":
                old_values = exit_positions.get(car.route.key[2:],[])
                old_item = (old_s,car.id)
                old_idx = bisect_left(old_values,old_item)
                if old_idx < len(old_values) and old_values[old_idx] == old_item:
                    old_values.pop(old_idx)
            if car.stage == "approach":
                insort(lane_positions.setdefault((car.side,car.lane),[]),(car.s,car.id))
                front_approach[(car.side,car.lane)] = car
            elif car.stage == "crossing":
                front_crossing[car.route.key] = car
            elif car.stage == "exit":
                insort(exit_positions.setdefault(car.route.key[2:],[]),(car.s,car.id))
                front_exit[car.route.key[2:]] = car

        # ИЗМЕНЕНО (Задание 2.1): накопление ожидания на каждом шаге dt.
        # Ждущими считаем машины в схеме со скоростью < 1 и все машины в pending.
        q = {side: len(self.pending[side]) for side in SIDES}
        for car in self.cars:
            if car.speed < 1:
                q[car.side] += 1
        self.cumulative_delay += sum(q.values()) * dt
        for side in SIDES:
            self.cumulative_delay_by_side[side] += q[side] * dt
        if getattr(cfg, "COLLECT_STATS", False):
            self.queue_steps.append((self.time, dt, q))

        for car in self.cars[:]:
            if car.stage == "exit" and car.s >= EXIT_LENGTH:
                self.completed += 1
                if getattr(cfg, "COLLECT_STATS", False):
                    self.total_delay += car.delay
                    self.total_travel += self.time-car.born
                    # ИЗМЕНЕНО (Задание 2.2/2.3): фиксируем born, side, delay уехавшей машины.
                    self.finish_times.append(self.time)
                    self.finished_cars.append((car.born, car.side, car.delay))
                self.cars.remove(car)
        crossing = [c for c in self.cars if c.stage == "crossing"] if getattr(cfg, "COUNT_CONFLICTS", False) else []
        legacy_pairs, temporal_pairs = set(), set()
        if crossing:
            positions = [(c, self.position(c)[0]) for c in crossing]
            if not getattr(cfg, "TEMPORAL_CONFLICTS", False) or getattr(cfg, "AUDIT_TEMPORAL_CONFLICTS", False):
                for i, (a, p) in enumerate(positions):
                    for b, point_b in positions[i+1:]:
                        if math.dist(p, point_b) < 15:
                            legacy_pairs.add(tuple(sorted((a.id, b.id))))
            if getattr(cfg, "TEMPORAL_CONFLICTS", False) or getattr(cfg, "AUDIT_TEMPORAL_CONFLICTS", False):
                for i, a in enumerate(crossing):
                    for b in crossing[i+1:]:
                        for da, db, _ in self._shared_points(a.route, b.route):
                            eta_a = self._eta_to_route_point(a, da)
                            eta_b = self._eta_to_route_point(b, db)
                            if abs(eta_a-eta_b) <= getattr(cfg, "CONFLICT_TIME_WINDOW", 1.0):
                                temporal_pairs.add(tuple(sorted((a.id, b.id))))
                                break
        self.temporal_conflicts += len(temporal_pairs-self.temporal_contact_pairs)
        self.temporal_contact_pairs = temporal_pairs
        selected_pairs = temporal_pairs if getattr(cfg, "TEMPORAL_CONFLICTS", False) else legacy_pairs
        self.conflicts += len(selected_pairs-self.contact_pairs)
        self.contact_pairs = selected_pairs
        self.colliding = {i for pair in selected_pairs for i in pair}
        if getattr(cfg, "COLLECT_STATS", False) and self.time >= self.next_sample:
            self.history.append({"t": round(self.time, 1), **self.metrics()})
            # ИЗМЕНЕНО (Задание 2.2): раз в секунду снимаем сэмпл очередей по въездам.
            # Эти точки нужны для графика. Интеграл использует queue_steps.
            self.queue_samples.append((round(self.time, 1), self.queue_steps[-1][2]))
            self.next_sample += 1

    def metrics(self):
        pending = sum(map(len, self.pending.values()))
        return {"active": len(self.cars), "pending": pending,
                "queue": pending + sum(c.speed < 1 for c in self.cars),
                "generated": self.generated, "completed": self.completed,
                "conflicts": self.conflicts,
                "delay": round(self.total_delay / self.completed, 2) if self.completed else 0,
                "travel": round(self.total_travel / self.completed, 2) if self.completed else 0,
                "flow": round(self.completed * 3600 / self.time, 1) if self.time else 0}

    def detailed_metrics(self, warmup=0.0, end=None, p95_window=300.0):
        """Очередь в конце шага представляет интервал (t-dt,t]."""
        end = self.time if end is None else end
        if not 0 <= warmup < end <= self.time + 1e-7:
            raise ValueError("Требуется 0 <= W < T <= время симуляции")
        duration = end - warmup
        cum_by_side = dict.fromkeys(SIDES, 0.)
        max_queue_by_side = dict.fromkeys(SIDES, 0)
        max_total = 0
        for t, dt, q in self.queue_steps:
            weight = min(t, end) - max(t - dt, warmup)
            if weight < 1e-9:
                continue
            max_total = max(max_total, sum(q.values()))
            for side in SIDES:
                cum_by_side[side] += weight * q[side]
                max_queue_by_side[side] = max(max_queue_by_side[side], q[side])
        cum_total = sum(cum_by_side.values())
        avg_queue_by_side = {s: cum_by_side[s] / duration for s in SIDES}
        finished = [car for car, t in zip(self.finished_cars, self.finish_times) if t <= end]
        delays_by_side = {s: [] for s in SIDES}
        for born, side, delay in finished:
            if warmup <= born <= end:
                delays_by_side[side].append(delay)
        avg_delay_by_side = {s: (sum(v) / len(v) if v else 0.0) for s, v in delays_by_side.items()}

        p95_end = end - p95_window
        sample = sorted(d for (born, side, d) in finished if warmup <= born <= p95_end)
        p95 = 0.0
        if sample:
            idx = max(0, min(int(math.ceil(0.95 * len(sample))) - 1, len(sample) - 1))
            p95 = sample[idx]

        return {
            "cumulative_delay": round(cum_total, 2),
            "cumulative_delay_by_side": {s: round(cum_by_side[s], 2) for s in SIDES},
            "avg_queue_by_side": {s: round(avg_queue_by_side[s], 2) for s in SIDES},
            "max_queue_by_side": {s: max_queue_by_side[s] for s in SIDES},
            "avg_delay_by_side": {s: round(avg_delay_by_side[s], 2) for s in SIDES},
            "p95_delay": round(p95, 2),
            "p95_sample_size": len(sample),
            "max_queue": max_total,
            "completed": sum(warmup < t <= end for t in self.finish_times),
            "generated": sum(warmup < t <= end for t, _, _ in self.demand_events),
        }

    def signals(self):
        return {s: [[self.green(s, lane, turn) for turn in TURNS] for lane in range(3)] for s in SIDES}

    def snapshot(self):
        cars = []
        for car in self.cars:
            p, angle = self.position(car)
            cars.append({"id": car.id, "x": p[0], "y": p[1], "angle": angle,
                         "side": car.side, "turn": car.turn, "speed": round(car.speed, 1),
                         "conflict": car.id in self.colliding})
        return {"time": round(self.time, 2), "cars": cars, "metrics": self.metrics(),
                "features": {"signals": hasattr(self.config, "green"),
                             "conflicts": getattr(self.config, "COUNT_CONFLICTS", False),
                             "stats": getattr(self.config, "COLLECT_STATS", False)},
                "signals": self.signals(), "history": list(self.history),
                "pending": {s: len(q) for s, q in self.pending.items()},
                "connections": self.connections,
                "routes": [{"key": list(r.key), "points": r.points} for r in self.routes.values()]}

    def save_demand_csv(self, path):
        """Сохраняет журнал входного спроса в CSV (Задание 1.2)."""
        import csv
        with open(path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['born', 'side', 'turn'])
            for born, side, turn in self.demand_events:
                writer.writerow([round(born, 3), side, turn])
