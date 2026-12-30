"""Task 5: four one-at-a-time phases, CRN optimization and held-out validation."""
from __future__ import annotations
import argparse, csv, math, statistics, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import scenario
from batch_runs import DT, ci95, make_config
from simulation import Simulation

from Task4.objective import TRAIN_SEEDS, VALID_SEEDS, SECONDS, WARMUP, P95_WINDOW, DEMAND_SCALE
CLEARANCE = scenario.CLEARANCE


def four_phase_green(green_seconds):
    """Безопасная последовательность N -> E -> S -> W с all-red между фазами."""
    cycle = 4 * (green_seconds + CLEARANCE)
    def green(side, lane, turn, t):
        phase = (t % cycle) / (green_seconds + CLEARANCE)
        active = min(3, int(phase))
        local = (t % cycle) - active * (green_seconds + CLEARANCE)
        return side == "NESW"[active] and local < green_seconds
    return green, cycle


def assert_four_phase_safety(green_seconds):
    green, cycle = four_phase_green(green_seconds)
    for i in range(4000):
        t = cycle * i / 4000
        opened = [s for s in "NESW" if green(s, 1, "straight", t)]
        assert len(opened) <= 1, (t, opened)
    return True


def make_four_phase_config(seed, green_seconds, demand_scale=DEMAND_SCALE, bonus=None):
    cfg = make_config(seed, ns_green=14, cycle=30, demand_scale=demand_scale)
    signal, cycle = four_phase_green(green_seconds)
    cfg.CYCLE = cycle
    cfg.NS_GREEN = green_seconds
    cfg.EW_GREEN = green_seconds
    cfg.green = signal
    cfg.PHASE_MODE = "four_one_by_one"
    if bonus:
        cfg.PROTECTED_LEFT_YIELD = bonus == "B1"
        cfg.ACCELERATION_MODE = bonus == "B2"
        cfg.TEMPORAL_CONFLICTS = bonus == "B3"
        cfg.MAX_ACCELERATION = 3.0
        cfg.CONFLICT_TIME_WINDOW = 1.0
    return cfg


def metric_run(seed, config, seconds=SECONDS, warmup=WARMUP, p95_window=P95_WINDOW):
    sim = Simulation(config, config.INITIAL_CONNECTIONS)
    for _ in range(round(warmup / DT)):
        sim.step(DT)
    conflicts_warm = sim.conflicts
    temporal_warm = sim.temporal_conflicts
    for _ in range(round((seconds-warmup) / DT)):
        sim.step(DT)
    m = sim.detailed_metrics(warmup=warmup, end=seconds, p95_window=p95_window)
    born = [b for b, _, _ in sim.demand_events]
    n_window = sum(warmup <= b <= seconds for b in born)
    n_sample = sum(warmup <= b <= seconds-p95_window for b in born)
    completed_sample = m["p95_sample_size"]
    delay = m["cumulative_delay"] / max(1, n_window)
    p95 = m["p95_delay"]
    k = (sim.conflicts-conflicts_warm) / max(1, n_window)
    k_temporal = (sim.temporal_conflicts-temporal_warm) / max(1, n_window)
    unfinished = max(0.0, 1.0-completed_sample/max(1,n_sample))
    j = delay + p95/4 + 30*k + 1000*unfinished
    j_temporal = delay + p95/4 + 30*k_temporal + 1000*unfinished
    return {"seed":seed,"D":delay,"P95":p95,"K":k,"K_temporal":k_temporal,
            "U":unfinished,"J":j,"J_temporal":j_temporal,
            "n_window":n_window,"n_p95_sample":n_sample,
            "max_queue":max(m["max_queue_by_side"].values()),
            **{f"max_queue_{s}":m["max_queue_by_side"][s] for s in "NESW"}}


def _four_job(args):
    g, seed = args
    return metric_run(seed, make_four_phase_config(seed,g))


def _two_job(args):
    (cycle,ns),seed=args
    return metric_run(seed,make_config(seed,ns_green=ns,cycle=cycle,demand_scale=DEMAND_SCALE))


def _map_jobs(fn, jobs, workers):
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(fn,jobs))
    return [fn(job) for job in jobs]


def evaluate_four(g, seeds, workers=1):
    return _map_jobs(_four_job,[(g,seed) for seed in seeds],workers)


def evaluate_two(plan, seeds, workers=1):
    return _map_jobs(_two_job,[(plan,seed) for seed in seeds],workers)


def stats(rows, prefix):
    out={}
    for key in ("D","P95","K","U","J","max_queue"):
        vals=[r[key] for r in rows]
        mean,std,half=ci95(vals)
        out[f"{prefix}_{key}_mean"]=mean
        out[f"{prefix}_{key}_std"]=std
        out[f"{prefix}_{key}_ci95"]=half
    return out


def write_csv(path, rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out-dir",default=str(ROOT / "results" / "revised" / "task5"))
    p.add_argument("--quick",action="store_true",help="smoke run: first training seed and two validation seeds")
    p.add_argument("--workers",type=int,default=1)
    a=p.parse_args()
    if a.workers < 1:
        p.error("--workers должен быть не меньше 1")
    out=Path(a.out_dir); out.mkdir(parents=True,exist_ok=True)
    train=TRAIN_SEEDS[:1] if a.quick else TRAIN_SEEDS
    valid=VALID_SEEDS[:2] if a.quick else VALID_SEEDS
    for g in range(6,13,2): assert_four_phase_safety(g)
    print("Проверка безопасности четырёх фаз: пройдена")
    from experiments import read, rank
    training = read("grid.csv")
    plan = rank(training)[0]
    description = f"{plan[0]}/{plan[1]}"
    search=[]
    jobs = [(g,seed) for g in range(6,13,2) for seed in train]
    search_runs = {g:[] for g,_ in jobs}
    for (g,seed),row in zip(jobs,_map_jobs(_four_job,jobs,a.workers)):
        search_runs[g].append(row)
    for g in range(6,13,2):
        rows=search_runs[g]
        m,sd,ci=ci95([r["J"] for r in rows])
        search.append({"green_per_phase":g,"cycle":4*(g+CLEARANCE),"J_mean":m,"J_std":sd,"J_ci95":ci,
                       "D_mean":statistics.fmean(r["D"] for r in rows),
                       "P95_mean":statistics.fmean(r["P95"] for r in rows),
                       "K_mean":statistics.fmean(r["K"] for r in rows),
                       "U_mean":statistics.fmean(r["U"] for r in rows)})
        print(f"green={g:2d}: J={m:.3f} ± {ci:.3f}")
    best=min(search,key=lambda r:r["J_mean"])
    write_csv(out/"task5_train_search.csv",search)
    def reuse(data, seeds):
        found = [{k:float(r[k]) if k != 'seed' else int(r[k]) for k in best_train[0]}
                 for r in data if (int(r['cycle']),int(r['ns']))==plan and int(r['seed']) in seeds]
        assert [r['seed'] for r in found] == list(seeds)
        return found
    best_train=search_runs[best["green_per_phase"]]
    base_train=reuse(training,train)
    base_valid=reuse(read('validation.csv'),valid)
    best_valid=evaluate_four(best["green_per_phase"],valid,a.workers)
    rows=[]
    for phase,vals in (("two_phase_train",base_train),("four_phase_train",best_train),
                       ("two_phase_valid",base_valid),("four_phase_valid",best_valid)):
        for r in vals: rows.append({"scenario":phase,**r})
    write_csv(out/"task5_paired_runs.csv",rows)
    paired=[]
    for split, base_rows, four_rows in (("train",base_train,best_train),("valid",base_valid,best_valid)):
        base_by_seed={r["seed"]:r for r in base_rows}
        four_by_seed={r["seed"]:r for r in four_rows}
        for seed in sorted(base_by_seed):
            b=base_by_seed[seed]; f=four_by_seed[seed]
            paired.append({"split":split,"seed":seed,
                           "delta_D_four_minus_two":f["D"]-b["D"],
                           "delta_P95_four_minus_two":f["P95"]-b["P95"],
                           "delta_K_four_minus_two":f["K"]-b["K"],
                           "delta_U_four_minus_two":f["U"]-b["U"],
                           "delta_J_four_minus_two":f["J"]-b["J"]})
    write_csv(out/"task5_paired_differences.csv",paired)
    summary=[]
    for name,vals in ((f"2-phase {description} TRAIN",base_train),(f"4-phase g={best['green_per_phase']} TRAIN",best_train),
                      (f"2-phase {description} VALID",base_valid),(f"4-phase g={best['green_per_phase']} VALID",best_valid)):
        summary.append({"scenario":name,**stats(vals,"x")})
    write_csv(out/"task5_summary.csv",summary)
    print(f"Лучший 4-фазный план TRAIN: g={best['green_per_phase']}; J={best['J_mean']:.3f} ± {best['J_ci95']:.3f}")
    print("Отложенная проверка:")
    for name,vals in (("2-phase",base_valid),("4-phase",best_valid)):
        m,sd,ci=ci95([r["J"] for r in vals]);print(f"  {name}: J={m:.3f} ± {ci:.3f}")
    try:
        import matplotlib.pyplot as plt
        xs=[r["green_per_phase"] for r in search]; ys=[r["J_mean"] for r in search]; es=[r["J_ci95"] for r in search]
        plt.figure(figsize=(9,5));plt.errorbar(xs,ys,yerr=es,marker="o",capsize=3)
        plt.xlabel("Зелёный одной фазы, с");plt.ylabel("Целевая функция J")
        plt.title("Task 5: подбор длительности четырёх последовательных фаз")
        plt.grid(alpha=.25);plt.tight_layout();plt.savefig(out/"task5_search.png",dpi=180);plt.close()
        labels=["2 фазы TRAIN","4 фазы TRAIN","2 фазы VALID","4 фазы VALID"]
        vals=[base_train,best_train,base_valid,best_valid]
        means=[statistics.fmean(r["J"] for r in v) for v in vals]
        errs=[ci95([r["J"] for r in v])[2] for v in vals]
        plt.figure(figsize=(8,5));plt.bar(labels,means,yerr=errs,capsize=4)
        plt.ylabel("J (меньше — лучше)");plt.title("Сравнение двух- и четырёхфазной схемы")
        plt.xticks(rotation=12);plt.grid(axis="y",alpha=.25);plt.tight_layout();plt.savefig(out/"task5_comparison.png",dpi=180);plt.close()
    except ImportError:
        print("matplotlib не установлен: CSV сохранены, графики пропущены")
    print(f"Результаты: {out.resolve()}")

if __name__=="__main__": main()
