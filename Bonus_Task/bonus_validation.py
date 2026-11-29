"""Бонусы Б1–Б3: отложенная парная проверка на общих seed."""
import argparse, csv, statistics, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from Task5.task5_experiment import (VALID_SEEDS, SECONDS, WARMUP, P95_WINDOW, metric_run,
                              stats, write_csv)
from batch_runs import make_config

PLANS = {"best_grid_30_14":(30,14), "base_42_18":(42,18)}
BONUSES = ("B1","B2","B3")

def _run(args):
    bonus, label, plan, seed, modified = args
    cycle, ns = plan
    cfg=make_config(seed,ns_green=ns,cycle=cycle,demand_scale=1.10)
    if bonus == "B1": cfg.PROTECTED_LEFT_YIELD=modified
    elif bonus == "B2":
        cfg.ACCELERATION_MODE=modified;cfg.MAX_ACCELERATION=3.0
    elif bonus == "B3":
        cfg.TEMPORAL_CONFLICTS=modified
        # Audit both definitions in the baseline run so B3 can be compared
        # under the same temporal K as well as against the original legacy K.
        cfg.AUDIT_TEMPORAL_CONFLICTS=True
        cfg.CONFLICT_TIME_WINDOW=1.0
    row=metric_run(seed,cfg)
    return {"bonus":bonus,"plan":label,"modified":int(modified),**row}

def _job(args):
    row=_run(args)
    return row

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out-dir",default=str(ROOT / "results" / "bonuses"))
    p.add_argument("--workers",type=int,default=1)
    p.add_argument("--quick",action="store_true",help="3 validation seeds for a smoke test")
    p.add_argument("--all-task4-candidates",action="store_true",help="include all plans listed in README4")
    p.add_argument("--bonus",choices=BONUSES,action="append",help="run selected bonus only; repeatable")
    a=p.parse_args()
    if a.workers < 1:
        p.error("--workers должен быть не меньше 1")
    out=Path(a.out_dir);out.mkdir(parents=True,exist_ok=True)
    seeds=VALID_SEEDS[:3] if a.quick else VALID_SEEDS
    plans=dict(PLANS)
    if a.all_task4_candidates:
        plans.update({"optuna_24_6":(24,6),"optuna_58_30":(58,30),
                      "optuna_51_26":(51,26),"optuna_51_31":(51,31)})
    selected_bonuses=a.bonus or list(BONUSES)
    jobs=[(b,label,plan,seed,modified) for b in selected_bonuses for label,plan in plans.items()
          for seed in seeds for modified in (False,True)]
    if a.workers>1:
        with ProcessPoolExecutor(max_workers=a.workers) as pool: rows=list(pool.map(_job,jobs))
    else: rows=[_job(x) for x in jobs]
    # Add paired differences; ordering is deterministic: baseline then modified per seed.
    lookup={(r["bonus"],r["plan"],r["seed"],r["modified"]):r for r in rows}
    paired=[]
    for b in selected_bonuses:
        for label in plans:
            for seed in seeds:
                base=lookup[(b,label,seed,0)]; mod=lookup[(b,label,seed,1)]
                common={k:mod[k]-base[k] for k in ("D","P95","U","J")}
                paired.append({"bonus":b,"plan":label,"seed":seed,
                               "delta_D":common["D"],"delta_P95":common["P95"],
                               "delta_K":mod["K"]-base["K"],
                               "delta_K_temporal":mod["K_temporal"]-base["K_temporal"],
                               "delta_U":common["U"],"delta_J":common["J"],
                               "delta_J_temporal":mod["J_temporal"]-base["J_temporal"]})
    write_csv(out/"bonus_validation_runs.csv",rows)
    write_csv(out/"bonus_paired_differences.csv",paired)
    summary=[]
    for b in selected_bonuses:
        for label in plans:
            for modified in (0,1):
                subset=[r for r in rows if r["bonus"]==b and r["plan"]==label and r["modified"]==modified]
                summary.append({"bonus":b,"plan":label,"modified":modified,
                                **{k:statistics.fmean(r[k] for r in subset) for k in
                                   ("D","P95","K","K_temporal","U","J","J_temporal","max_queue")}})
    write_csv(out/"bonus_summary.csv",summary)
    print(f"Сохранено в {out.resolve()}; прогонов: {len(rows)}")
    for b in selected_bonuses:
        for label in plans:
            base=[r["J"] for r in rows if r["bonus"]==b and r["plan"]==label and r["modified"]==0]
            mod=[r["J"] for r in rows if r["bonus"]==b and r["plan"]==label and r["modified"]==1]
            print(f"{b} {label}: J исходная={statistics.fmean(base):.3f}; изменённая={statistics.fmean(mod):.3f}")
            if b == "B3":
                base_t=[r["J_temporal"] for r in rows if r["bonus"]==b and r["plan"]==label and r["modified"]==0]
                mod_t=[r["J_temporal"] for r in rows if r["bonus"]==b and r["plan"]==label and r["modified"]==1]
                print(f"  Сопоставимый J с временным K: исходная={statistics.fmean(base_t):.3f}; изменённая={statistics.fmean(mod_t):.3f}")

if __name__=="__main__": main()
