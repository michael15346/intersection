"""Модель без веб-зависимостей: геометрия, очереди, движение, метрики."""
from collections import deque
from dataclasses import dataclass
import math
import random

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
        self.colliding = set()
        self.history = deque(maxlen=900)
        self.next_sample = 0.0

        # ИЗМЕНЕНО (Задание 2.1): накопленная задержка за весь прогон, машино-секунды.
        # Ожидание = скорость < 1 в схеме ИЛИ машина ещё в pending (не въехала).
        self.cumulative_delay = 0.0
        # ИЗМЕНЕНО (Задание 2.1): то же в разбивке по четырём въездам.
        self.cumulative_delay_by_side = {s: 0.0 for s in SIDES}

        # ИЗМЕНЕНО (Задание 2.2): сэмплы очередей по въездам с шагом 1 модельная секунда.
        # Хранят (t, {side: длина_очереди}); по ним постфактум ТОЧНО считаются
        # накопленная задержка, средняя и максимальная очередь на любом [W, T].
        self.queue_samples = []

        # ИЗМЕНЕНО (Задание 2.2/2.3): кортежи (born, side, delay) завершивших поездку.
        # Нужны для средней задержки по въездам и 95-го процентиля с правилом отбора.
        self.finished_cars = []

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
        self.arrival_times[side].append(last_time + interval)

    def interval(self, side):
        value = float(self.config.ARRIVALS[side](self.streams[f"arrival_{side}"]))
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"Интервал {side} должен быть конечным и > 0")
        return max(0.05, value)

    def set_connections(self, connections):
        self.connections = validate_connections(connections)
        self.routes = {tuple(c): Route(c) for c in self.connections}

    def green(self, side, lane, turn):
        signal = getattr(self.config, "green", None)
        return True if signal is None else bool(signal(side, lane, turn, self.time))

    def available(self, car, lane=None):
        return [r for key, r in self.routes.items() if key[0] == car.side
                and key[2] == destination(car.side, car.turn)
                and (lane is None or key[1] == lane)]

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

    def step(self, dt=0.05):
        self.time += dt
        cfg = self.config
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
            if self.pending[side] and not any(c.side == side and c.stage == "approach" and c.lane == 1 and c.s < cfg.MIN_GAP for c in self.cars):
                car = self.pending[side].popleft()
                if getattr(cfg, "COLLECT_STATS", False):
                    car.delay = self.time - car.born
                self.cars.append(car)

        for car in sorted(self.cars, key=lambda c: c.s, reverse=True):
            old_s = car.s
            limit = math.inf
            if car.stage == "approach":
                if not car.chosen and car.s >= CHANGE:
                    candidates = sorted({r.key[1] for r in self.available(car)})
                    if candidates:
                        queues = {lane: sum(c.side == car.side and c.stage == "approach" and c.lane == lane and c.s >= car.s for c in self.cars if c is not car) for lane in range(3)}
                        lane = cfg.choose_lane(car.side, car.turn, candidates, queues, self.streams["lane"]) if hasattr(cfg, "choose_lane") else candidates[0]
                        if lane not in candidates:
                            raise ValueError("choose_lane вернул недопустимую полосу")
                        if not any(c is not car and c.stage == "approach" and c.side == car.side and c.lane == lane and abs(c.s-car.s) < cfg.MIN_GAP for c in self.cars):
                            car.lane, car.chosen = lane, True
                    if not car.chosen:
                        limit = CHANGE
                if not car.chosen:
                    limit = min(limit, CHANGE)
                routes = self.available(car, car.lane) if car.chosen else []
                allowed = bool(routes) and self.green(car.side, car.lane, car.turn)
                limit = min(limit, STOP)
                for other in self.cars:
                    if other is not car and other.stage == "approach" and other.side == car.side and other.lane == car.lane and other.s > car.s:
                        limit = min(limit, other.s - cfg.MIN_GAP)
                car.s = max(car.s, min(car.s + cfg.SPEED*dt, limit))
                if car.s >= STOP and allowed:
                    free = [r for r in routes if not any(o.stage == "crossing" and o.route.key == r.key and o.s < cfg.MIN_GAP for o in self.cars)]
                    if free:
                        car.route = self.streams["route"].choice(free)
                        car.stage, car.s = "crossing", 0.0
                        old_s = -max(0, STOP-old_s)
            elif car.stage == "crossing":
                limit = car.route.length
                for other in self.cars:
                    if other is car:
                        continue
                    if other.stage == "crossing" and other.route.key == car.route.key and other.s > car.s:
                        limit = min(limit, other.s-cfg.MIN_GAP)
                    if other.stage == "exit" and other.route.key[2:] == car.route.key[2:]:
                        limit = min(limit, car.route.length+other.s-cfg.MIN_GAP)
                car.s = max(car.s, min(car.s+cfg.SPEED*dt, limit))
                if car.s >= car.route.length:
                    old_s -= car.route.length
                    car.stage, car.s = "exit", 0.0
            else:
                for other in self.cars:
                    if other is not car and other.stage == "exit" and other.route.key[2:] == car.route.key[2:] and other.s > car.s:
                        limit = min(limit, other.s-cfg.MIN_GAP)
                car.s = max(car.s, min(car.s+cfg.SPEED*dt, limit))
            car.speed = max(0, (car.s-old_s)/dt)
            if getattr(cfg, "COLLECT_STATS", False):
                car.delay += dt * max(0, 1-car.speed/cfg.SPEED)

        # ИЗМЕНЕНО (Задание 2.1): накопление ожидания на каждом шаге dt.
        # Ждущими считаем машины в схеме со скоростью < 1 и все машины в pending.
        waiting_cars = sum(1 for car in self.cars if car.speed < 1.0)
        pending_cars = sum(len(q) for q in self.pending.values())
        self.cumulative_delay += (waiting_cars + pending_cars) * dt
        # ИЗМЕНЕНО (Задание 2.1): то же посекундно в разбивке по въездам.
        for side in SIDES:
            waiting = sum(1 for car in self.cars if car.side == side and car.speed < 1.0)
            pending = len(self.pending[side])
            self.cumulative_delay_by_side[side] += (waiting + pending) * dt

        for car in self.cars[:]:
            if car.stage == "exit" and car.s >= EXIT_LENGTH:
                self.completed += 1
                if getattr(cfg, "COLLECT_STATS", False):
                    self.total_delay += car.delay
                    self.total_travel += self.time-car.born
                    # ИЗМЕНЕНО (Задание 2.2/2.3): фиксируем born, side, delay уехавшей машины.
                    self.finished_cars.append((car.born, car.side, car.delay))
                self.cars.remove(car)
        crossing = [(c, self.position(c)[0]) for c in self.cars if c.stage == "crossing"] if getattr(cfg, "COUNT_CONFLICTS", False) else []
        pairs = set()
        for i, (a, p) in enumerate(crossing):
            for b, q in crossing[i+1:]:
                if math.dist(p, q) < 15:
                    pairs.add(tuple(sorted((a.id, b.id))))
        self.conflicts += len(pairs-self.contact_pairs)
        self.contact_pairs = pairs
        self.colliding = {i for pair in pairs for i in pair}
        if getattr(cfg, "COLLECT_STATS", False) and self.time >= self.next_sample:
            self.history.append({"t": round(self.time, 1), **self.metrics()})
            # ИЗМЕНЕНО (Задание 2.2): раз в секунду снимаем сэмпл очередей по въездам.
            # Именно из этих сэмплов detailed_metrics() точно считает показатели на [W, T].
            self.queue_samples.append((round(self.time, 1),
                                       {s: (sum(1 for c in self.cars if c.side == s and c.speed < 1.0)
                                            + len(self.pending[s])) for s in SIDES}))
            self.next_sample = self.time + 1

    def metrics(self):
        pending = sum(map(len, self.pending.values()))
        return {"active": len(self.cars), "pending": pending,
                "queue": pending + sum(c.speed < 1 for c in self.cars),
                "generated": self.generated, "completed": self.completed,
                "conflicts": self.conflicts,
                "delay": round(self.total_delay / self.completed, 2) if self.completed else 0,
                "travel": round(self.total_travel / self.completed, 2) if self.completed else 0,
                "flow": round(self.completed * 3600 / self.time, 1) if self.time else 0}

    # ИЗМЕНЕНО (Задание 2): новый метод итоговых показателей на интервале [W, T].
    # В версии Задания 1 его не было. Правила:
    #   - накопленная задержка и очереди считаются по queue_samples на [W, T];
    #   - средняя задержка по въезду — по машинам с born в [W, T];
    #   - 95-й процентиль — по машинам с born в [W, T - p95_window].
    def detailed_metrics(self, warmup=0.0, end=None, p95_window=300.0):
        """Показатели качества на интервале наблюдения [warmup, end]."""
        if end is None:
            end = self.time
        duration = max(0.0, end - warmup)
        rows = [(t, q) for (t, q) in self.queue_samples if warmup <= t <= end]

        cum_by_side = {s: float(sum(q[s] for _, q in rows)) for s in SIDES}
        cum_total = sum(cum_by_side.values())
        avg_queue_by_side = {s: (cum_by_side[s] / duration if duration > 0 else 0.0) for s in SIDES}
        max_queue_by_side = {s: max((q[s] for _, q in rows), default=0) for s in SIDES}

        delays_by_side = {s: [] for s in SIDES}
        for born, side, delay in self.finished_cars:
            if warmup <= born <= end:
                delays_by_side[side].append(delay)
        avg_delay_by_side = {s: (sum(v) / len(v) if v else 0.0) for s, v in delays_by_side.items()}

        p95_end = end - p95_window
        sample = sorted(d for (born, side, d) in self.finished_cars if warmup <= born <= p95_end)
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
            "completed": self.completed,
            "generated": self.generated,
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
