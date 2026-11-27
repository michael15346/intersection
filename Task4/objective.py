"""Целевая функция для подбора плана светофора (J — минимизируем).

План = (cycle, ns_green): длина цикла и зелёный N/S, с. Зелёный E/W считается так же,
как в batch_runs.make_config:  ew_green = cycle - 2*CLEARANCE - ns_green.

    J(план) = среднее по seed от  w_delay*D + w_tail*P95 + w_conflict*K + w_overflow*U

  D    средняя задержка на машину, с = накопленная задержка на [W, T] (машино-секунды
       ожидания, Задание 2.1) / число машин, родившихся в [W, T]. Считает и стоящих в
       очереди, и ещё не въехавших (pending), и не успевших уехать к T, поэтому затор
       нельзя «спрятать» за горизонтом.
  P95  95-й процентиль задержки, с, по правилу отбора из Задания 2.3 (born в [W, T-300]).
  K    конфликты на одну машину. sim.conflicts идёт с t=0, поэтому берём разность между
       T и W — иначе в показатель попадёт разогрев. От (cycle, ns_green) K почти не
       зависит (≈0.2 на машину: в основном левые повороты против встречного потока в
       одной фазе), поэтому слагаемое начинает работать, когда в план добавляют
       LANE_SIGNALS / EXTRA_SECTIONS.
  U    доля машин из выборки P95, которые к моменту T так и не уехали (0…1). У здорового
       плана U = 0. P95 и «задержка завершивших» не видят застрявших машин — U закрывает
       эту дыру.

Все слагаемые приведены к «секундам на машину», поэтому веса читаются как цены (см. Weights).

Протокол (общие случайные потоки, CRN). Потоки прибытий и поворотов не зависят от плана
(derive_stream), поэтому на одних и тех же seed планы сравниваются парно, и разность J
намного менее шумная, чем сам J. План ищем по TRAIN_SEEDS, а найденный проверяем на
VALID_SEEDS через compare() — иначе оптимизатор подгоняется под конкретные потоки.

Использование:
    from objective import objective, evaluate, compare, Plan
    objective((42, 18))                               # J плана 42/18 (подходит для своего поиска)
    evaluate((42, 18)).mean_ci95["max_queue"]         # полуширина 95% ДИ любого показателя из .mean

Только стандартная библиотека.
Кэш прогонов живёт в процессе: после правки scenario.py перезапустите интерпретатор.
"""
from __future__ import annotations

import statistics
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from typing import Iterable, Iterator

import scenario
from batch_runs import DT, ci95, make_config
from simulation import Simulation

MIN_GREEN = 6                 # как в make_config
CYCLE_BOUNDS = (24, 180)      # как в batch_runs.py
INFEASIBLE = 1e4              # штраф за недопустимый план (+1e3 за каждую секунду нарушения)

DEMAND_SCALE = 1.10           # как в test_task1 / test_task2
SECONDS, WARMUP, P95_WINDOW = 1800, 300, 300.0
TRAIN_SEEDS = tuple(range(1, 20))
VALID_SEEDS = tuple(range(100, 120))


def getNSPartPlan(cycle : int, ns_part : float):
    return Plan(cycle, round((cycle  - 2 * scenario.CLEARANCE) * ns_part))
    # От светофора ожидаемо получать только целые таймеры, даже если оптимум посередине


@dataclass(frozen=True)
class Plan:
    cycle: int
    ns_green: int

    @property
    def ew_green(self) -> int:
        return self.cycle - 2 * scenario.CLEARANCE - self.ns_green

    def violation(self) -> int:
        """На сколько секунд план нарушает ограничения (0 — план допустим)."""
        lo, hi = CYCLE_BOUNDS
        return (max(0, MIN_GREEN - self.ns_green) + max(0, MIN_GREEN - self.ew_green)
                + max(0, lo - self.cycle) + max(0, self.cycle - hi))

    def __str__(self) -> str:
        return f"{self.cycle}/{self.ns_green}/{self.ew_green}"   # цикл / зелёный N-S / зелёный E-W


@dataclass(frozen=True)
class Weights:
    """Цены слагаемых J, все в «секундах на машину».

    Подобраны так, чтобы на базовом плане 42/18 (спрос ×1.10) три основных слагаемых
    давали сопоставимый вклад: D ≈ 7.8, tail·P95 ≈ 5.6, conflict·K ≈ 6.4.
    """
    delay: float = 1.0          # за секунду средней задержки D
    tail: float = 0.25          # за секунду хвоста P95 (больше → план уравнивает дороги)
    conflict: float = 30.0      # цена одного конфликта, с задержки (умножается на K)
    overflow: float = 1000.0    # за долю застрявших машин U: 1% → 10 с


def as_plan(x) -> Plan:
    """Plan или пара (cycle, ns_green); дробные значения округляются до целых секунд."""
    if isinstance(x, Plan):
        return x
    cycle, ns_green = x
    return Plan(int(round(cycle)), int(round(ns_green)))


def feasible_plans(cycles: Iterable[int], ns_step: int = 2) -> Iterator[Plan]:
    """Все допустимые планы для заданных длин цикла; ns_green меняется с шагом ns_step."""
    for cycle in cycles:
        top = cycle - 2 * scenario.CLEARANCE - MIN_GREEN
        for ns_green in range(MIN_GREEN, top + 1, ns_step):
            plan = Plan(cycle, ns_green)
            if not plan.violation():
                yield plan


def run_plan(seed, cycle, ns_green, seconds=SECONDS, warmup=WARMUP,
             demand_scale=DEMAND_SCALE, p95_window=P95_WINDOW) -> dict:
    """Один прогон (один seed) → показатели на [warmup, seconds], без весов."""
    cfg = make_config(seed, ns_green=ns_green, cycle=cycle, demand_scale=demand_scale)
    sim = Simulation(cfg, cfg.INITIAL_CONNECTIONS)
    n_warm, n_all = round(warmup / DT), round(seconds / DT)
    for _ in range(n_warm):
        sim.step(DT)
    conflicts_at_warmup = sim.conflicts
    for _ in range(n_all - n_warm):
        sim.step(DT)

    m = sim.detailed_metrics(warmup=warmup, end=seconds, p95_window=p95_window)
    born = [b for b, _, _ in sim.demand_events]
    n_window = sum(warmup <= b <= seconds for b in born)               # машины на [W, T]
    n_sample = sum(warmup <= b <= seconds - p95_window for b in born)  # выборка для P95
    out = {
        "delay": m["cumulative_delay"] / n_window,
        "p95": m["p95_delay"],
        "conflicts_per_veh": (sim.conflicts - conflicts_at_warmup) / n_window,
        "unfinished": max(0.0, 1.0 - m["p95_sample_size"] / n_sample),
        # ниже — только для отчёта, в J не входят
        "n_window": n_window,
        "max_queue": max(m["max_queue_by_side"].values()),
        "max_queue_n": m["max_queue_by_side"]['N'],
        "max_queue_s": m["max_queue_by_side"]['S'],
        "max_queue_e": m["max_queue_by_side"]['E'],
        "max_queue_w": m["max_queue_by_side"]['W'],
    }
    for side, value in m["avg_delay_by_side"].items():
        out[f"delay_{side}"] = value
    return out


def score(c: dict, w: Weights) -> float:
    """J одного прогона по его показателям."""
    return (w.delay * c["delay"] + w.tail * c["p95"]
            + w.conflict * c["conflicts_per_veh"] + w.overflow * c["unfinished"])


def _check_protocol(seconds, warmup, p95_window):
    if not getattr(scenario, "COLLECT_STATS", False) or not getattr(scenario, "COUNT_CONFLICTS", False):
        raise ValueError("В scenario.py нужны COLLECT_STATS = True и COUNT_CONFLICTS = True")
    if not (60 <= seconds <= 3600) or not (0 <= warmup < seconds):
        raise ValueError("Нужно 60 <= seconds <= 3600 и 0 <= warmup < seconds")
    if seconds - p95_window - warmup < 200:
        raise ValueError("Окно [warmup, seconds - p95_window] короче 200 с: выборка для P95 "
                         "получится пустой или слишком малой")


@dataclass(frozen=True)
class Result:
    plan: Plan
    J: float                      # среднее J по seed
    J_ci95: float                 # полуширина 95% ДИ для среднего J по seed
    per_seed: tuple[float, ...]   # J каждого seed в порядке seeds — для парных сравнений
    mean: dict                    # средние показатели: delay, p95, conflicts_per_veh, unfinished, ...
    # полуширина 95% ДИ среднего по seed для каждого показателя из mean (те же ключи),
    # в т.ч. max_queue, max_queue_n/s/e/w и conflicts_per_veh; у недопустимого плана — {}
    mean_ci95: dict = field(default_factory=dict)


_CACHE: dict = {}


def _job(key):
    return run_plan(*key)


def evaluate_many(plans, *, seeds=TRAIN_SEEDS, seconds=SECONDS, warmup=WARMUP,
                  demand_scale=DEMAND_SCALE, weights=Weights(), p95_window=P95_WINDOW,
                  workers=1) -> list[Result]:
    """Считает J для набора планов; прогоны (план × seed) идут параллельно и кэшируются.

    Кэшируются показатели, а не J, поэтому смена весов не требует новых прогонов.
    """
    _check_protocol(seconds, warmup, p95_window)
    plans = [as_plan(p) for p in plans]

    def key(plan_, seed):
        return seed, plan_.cycle, plan_.ns_green, seconds, warmup, demand_scale, p95_window

    todo = list(dict.fromkeys(key(p, s) for p in plans for s in seeds if key(p, s) not in _CACHE))
    if todo:
        if workers > 1 and len(todo) > 1:
            with ProcessPoolExecutor(max_workers=min(workers, len(todo))) as pool:
                done = list(pool.map(_job, todo))
        else:
            done = [_job(k) for k in todo]
        _CACHE.update(zip(todo, done))

    results = []
    for plan in plans:
        runs = [_CACHE[key(plan, s)] for s in seeds]
        per_seed = tuple(score(r, weights) for r in runs)
        mean_j, _, half = ci95(list(per_seed))
        mean = {k: statistics.fmean(r[k] for r in runs) for k in runs[0]}
        # тот же t-интервал по seed, что и у J, но для каждого показателя (max_queue*, conflicts_per_veh, ...)
        mean_ci95 = {k: ci95([r[k] for r in runs])[2] for k in runs[0]}
        results.append(Result(plan, mean_j, half, per_seed, mean, mean_ci95))
    return results


def evaluate(plan, **kw) -> Result:
    """J и разбор по слагаемым для одного плана (параметры — как у evaluate_many)."""
    return evaluate_many([plan], **kw)[0]


def objective(x, **kw) -> Result:
    """Скалярная целевая функция для поиска: x = (cycle, ns_green) → J.

    Недопустимый план возвращает большой штраф, а не исключение, чтобы оптимизатор
    не падал на границе области. Параметры kw — как у evaluate_many.
    """
    plan = as_plan(x)
    if plan.violation():
        return Result(plan, INFEASIBLE + 1e3 * plan.violation(), (INFEASIBLE + 1e3 * plan.violation()) / 10, (), {})
    return evaluate(plan, **kw)