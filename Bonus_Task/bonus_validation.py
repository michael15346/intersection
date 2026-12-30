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

from experiments import BASE, rank, read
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
    p.add_argument("--out-dir",default=str(ROOT / "results" / "revised" / "bonuses"))
    p.add_argument("--workers",type=int,default=1)
    p.add_argument("--quick",action="store_true",help="3 validation seeds for a smoke test")
    p.add_argument("--all-task4-candidates",action="store_true",help="all four validation plans are included by default")
    p.add_argument("--bonus",choices=BONUSES,action="append",help="run selected bonus only; repeatable")
    a=p.parse_args()
    if a.workers < 1:
        p.error("--workers должен быть не меньше 1")
    out=Path(a.out_dir);out.mkdir(parents=True,exist_ok=True)
    seeds=VALID_SEEDS[:3] if a.quick else VALID_SEEDS
    candidates = [BASE]+rank(read('grid.csv'))[:3]
    plans = {f"{c}/{ns}":(c,ns) for c,ns in candidates}
    selected_bonuses = list(dict.fromkeys(a.bonus or ['B1','B3']))
    jobs = [(b,label,plan,seed,True) for b in selected_bonuses
            for label,plan in plans.items() for seed in seeds]
    baseline = {(int(r['cycle']),int(r['ns']),int(r['seed'])):r for r in read('validation.csv')}
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        changes = list(pool.map(_job,jobs))
    rows = []
    for mod in changes:
        plan = plans[mod['plan']]
        source = baseline[(*plan,mod['seed'])]
        base = {k:float(source[k]) if k in source and k!='seed' else v for k,v in mod.items()}
        base['modified'] = 0
        # Б3 меняет только счётчик, поэтому траектории совпадают.
        if mod['bonus']=='B3':
            assert all(abs(base[k]-mod[k])<1e-8 for k in ('D','P95','U'))
            base['K_temporal'],base['J_temporal'] = mod['K_temporal'],mod['J_temporal']
        rows.extend([base,mod])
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
