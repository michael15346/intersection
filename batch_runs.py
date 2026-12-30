"""Многократные прогоны основной модели. Только стандартная библиотека Python."""

import argparse
import csv
import math
import statistics
from pathlib import Path
from types import SimpleNamespace

import scenario
from simulation import Simulation

DT = 0.05

# Таблица коэффициентов Стьюдента t(0.975, df) для 95% ДИ
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447,
       7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179,
       13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101,
       19: 2.093, 20: 2.086, 25: 2.060, 30: 2.042, 40: 2.021, 60: 2.000,
       120: 1.980}

def t95(df: int) -> float:
    """Коэффициент Стьюдента для 95% ДИ; df ограничен снизу единицей."""
    df = int(round(df))
    if df <= 1:
        return T95[1]
    if df in T95:
        return T95[df]
    keys = sorted(T95)
    if df > keys[-1]:
        return 1.960
    lo = max(k for k in keys if k < df)
    hi = min(k for k in keys if k > df)
    return T95[lo] + (T95[hi] - T95[lo]) * (df - lo) / (hi - lo)

def ci95(values):
    """Возвращает (среднее, станд. отклонение, полуширина 95% ДИ)."""
    n = len(values)
    if n == 0:
        return float("nan"), 0.0, 0.0
    if n == 1:
        return values[0], 0.0, 0.0
    m = statistics.mean(values)
    s = statistics.stdev(values)
    return m, s, t95(n - 1) * s / math.sqrt(n)

def required_n(s, h_target, n_cap=10_000_000):
    """Наименьшее n, при котором полуширина 95% ДИ t_{n-1}·s/√n ≤ h_target."""
    if s <= 0 or h_target <= 0:
        return 2
    lo, hi = 2, n_cap
    while lo < hi:
        mid = (lo + hi) // 2
        if t95(mid - 1) * s / math.sqrt(mid) <= h_target:
            hi = mid
        else:
            lo = mid + 1
    return lo

def make_config(seed, ns_green=None, cycle=None, demand_scale=1.0):
    config = SimpleNamespace(
        **{name: value for name, value in vars(scenario).items() if not name.startswith("__")}
    )
    config.SEED = seed
    config.CYCLE = scenario.CYCLE if cycle is None else cycle
    config.NS_GREEN = scenario.NS_GREEN if ns_green is None else ns_green
    config.EW_GREEN = config.CYCLE - 2 * config.CLEARANCE - config.NS_GREEN
    if config.NS_GREEN < 6 or config.EW_GREEN < 6:
        raise ValueError("Для обоих направлений требуется не менее 6 с зелёного")
    if not (0.5 <= demand_scale <= 1.5):
        raise ValueError("demand_scale должен быть от 0.5 до 1.5")
    config.ARRIVALS = {
        side: (lambda rng, generate=generate: generate(rng) / demand_scale)
        for side, generate in scenario.ARRIVALS.items()
    }
    config.green = lambda side, lane, turn, t: scenario.signal_for(config, side, lane, turn, t)
    return config

def run_one(seed, seconds, warmup, ns_green=None, cycle=None, demand_scale=1.0):
    config = make_config(seed, ns_green, cycle, demand_scale)
    sim = Simulation(config, config.INITIAL_CONNECTIONS)
    if not 0 <= warmup < seconds:
        raise ValueError("Требуется 0 <= W < T")
    for _ in range(round(warmup / DT)):
        sim.step(DT)
    before = sim.metrics()
    for _ in range(round((seconds - warmup) / DT)):
        sim.step(DT)

    m = sim.detailed_metrics(warmup=warmup, end=seconds)
    start = before["generated"] - before["completed"]
    observed = seconds - warmup
    cohort = [d for born, _, d in sim.finished_cars if warmup <= born <= seconds]

    row = {
        "seed": seed,
        "seconds": seconds,
        "warmup": warmup,
        "cycle": config.CYCLE,
        "clearance": config.CLEARANCE,
        "ns_green": config.NS_GREEN,
        "ew_green": config.EW_GREEN,
        "demand_scale": demand_scale,
        "generated": m["generated"],
        "completed": m["completed"],
        "initial_stock": start,
        "delay_all_sec": m["cumulative_delay"] / max(1,m["generated"]),
        "remaining": start + m["generated"] - m["completed"],
        "cumulative_delay": m["cumulative_delay"],
        "delay_completed_sec": statistics.fmean(cohort) if cohort else 0.0,
        "p95_delay": m["p95_delay"],
        "conflicts": sim.conflicts - before["conflicts"],
        "flow_completed_per_hour": m["completed"] * 3600 / observed,
    }
    for side in "NESW":
        row[f"avg_queue_{side}"] = m["avg_queue_by_side"][side]
        row[f"max_queue_{side}"] = m["max_queue_by_side"][side]

        row[f"avg_delay_{side}"] = m["avg_delay_by_side"][side]
    row["mean_queue_after_warmup"] = m["cumulative_delay"] / observed
    row["max_queue_after_warmup"] = m["max_queue"]
    return row

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seconds", type=int, default=3600)
    p.add_argument("--warmup", type=int, default=300)
    p.add_argument("--seeds", type=int, nargs="+", default=[7, 17, 27])
    p.add_argument("--ns-green", type=int, default=None)
    p.add_argument("--cycle", type=int, default=None)
    p.add_argument("--demand-scale", type=float, default=1.0)
    p.add_argument("--out", type=Path, default=Path("results/runs.csv"))
    p.add_argument("--summary-out", type=Path, default=Path("results/summary.csv"))
    a = p.parse_args()
    if not (60 <= a.seconds <= 3600) or not (0 <= a.warmup < a.seconds):
        p.error("Требуется 60 <= seconds <= 3600 и 0 <= warmup < seconds")
    if not getattr(scenario, "COLLECT_STATS", False):
        p.error("Для сравнения нужна COLLECT_STATS = True")
    if not getattr(scenario, "COUNT_CONFLICTS", False):
        p.error("Для сравнения нужна COUNT_CONFLICTS = True")
    if a.cycle is not None and not (24 <= a.cycle <= 180):
        p.error("Требуется 24 <= cycle <= 180")
    if not (0.5 <= a.demand_scale <= 1.5):
        p.error("Требуется 0.5 <= demand-scale <= 1.5")
    try:
        rows = [run_one(seed, a.seconds, a.warmup, a.ns_green,
                        a.cycle, a.demand_scale) for seed in a.seeds]
    except ValueError as exc:
        p.error(str(exc))

    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    skip = {"seed", "seconds", "warmup", "cycle", "clearance", "ns_green",
            "ew_green", "demand_scale"}
    summary = []
    for col in rows[0]:
        if col in skip or not isinstance(rows[0][col], (int, float)):
            continue
        vals = [r[col] for r in rows]
        mean, std, half = ci95(vals)
        summary.append({"metric": col, "n": len(vals),
                        "mean": round(mean, 3), "std": round(std, 3),
                        "ci95_halfwidth": round(half, 3)})
    a.summary_out.parent.mkdir(parents=True, exist_ok=True)
    with a.summary_out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)

    print(f"Сохранено: {a.out} и {a.summary_out}")
    print("seed | cumulative_delay | mean queue | delay, s | conflicts")
    for r in rows:
        print(f"{r['seed']:4d} | {r['cumulative_delay']:16.1f} | "
              f"{r['mean_queue_after_warmup']:10.2f} | {r['delay_completed_sec']:8.2f} | {r['conflicts']:9d}")

if __name__ == "__main__":
    main()
