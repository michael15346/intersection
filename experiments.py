"""Общий протокол команды 4. Запуск из корня проекта."""
import csv
import sys
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from statistics import mean, stdev
from batch_runs import make_config, DT, ci95
from simulation import Simulation
from Task4.objective import TRAIN_SEEDS, VALID_SEEDS, WARMUP, SECONDS, getNSPartPlan
from Task5.task5_experiment import metric_run, make_four_phase_config

OUT = Path('results/revised')
BASE = (42, 18)
GRID = [(c, getNSPartPlan(c, i/100).ns_green) for c in range(30,121,10) for i in range(30,71,5)]

def save(name, rows):
    target = OUT / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)

def run(job):
    c, ns, seed = job
    cfg = make_config(seed, ns, c, 1.10)
    row = metric_run(seed, cfg)
    return dict(cycle=c, ns=ns, ew=c-6-ns, **row)

def series(pool, plans, seeds, name):
    jobs = [(c,n,s) for c,n in plans for s in seeds]
    rows = []
    for i,row in enumerate(pool.map(run,jobs),1):
        rows.append(row)
        if i%10 == 0:
            print(name,i,len(jobs),flush=True)
    save(name+'.csv', rows)
    return rows

def rank(rows):
    groups = {}
    for r in rows:
        groups.setdefault((int(r['cycle']),int(r['ns'])), []).append(float(r['J']))
    return sorted(groups,key=lambda p:(mean(groups[p]),*p))

def read(name):
    with (OUT/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def grid(pool):
    rows = series(pool, GRID, TRAIN_SEEDS, 'grid')
    print(rank(rows)[:3],flush=True)
    series(pool, [BASE]+rank(rows)[:3], VALID_SEEDS, 'validation')

def fast_search(evaluate):
    """Сначала грубая сетка, затем окрестность лучшей точки."""
    index = {(i,j): GRID[9*i+j] for i in range(10) for j in range(9)}
    rough = [(i,j) for i in (0,3,6,9) for j in (0,2,4,6,8)]
    scores = {ij:evaluate(index[ij]) for ij in rough}
    i,j = min(scores, key=lambda x:(scores[x],x))
    for ij in index:
        if abs(i-ij[0])<=2 and abs(j-ij[1])<=1 and ij not in scores:
            scores[ij] = evaluate(index[ij])
    return [(index[k],v) for k,v in scores.items()]


def summaries():
    training, val = read('grid.csv'),read('validation.csv')
    groups = {}
    for r in training:
        groups.setdefault((int(r['cycle']),int(r['ns'])),[]).append(float(r['J']))
    fast = fast_search(lambda p:mean(groups[p]))
    save('fast.csv',[dict(cycle=c,ns=n,J=v) for (c,n),v in fast])
    stats = []
    for c,n in [BASE]+rank(training)[:3]:
        rows = [r for r in val if int(r['cycle'])==c and int(r['ns'])==n]
        assert sorted(int(r['seed']) for r in rows)==list(VALID_SEEDS)
        for r in rows:
            r['cumulative_delay'] = float(r['D'])*int(r['n_window'])
        record = dict(cycle=c,ns=n,ew=c-6-n)
        for k in ('J','D','P95','K','U','cumulative_delay','max_queue',
                  'max_queue_N','max_queue_E','max_queue_S','max_queue_W'):
            m,sd,h = ci95([float(r[k]) for r in rows])
            record[k],record[k+'_ci95'] = m,h
        stats.append(record)
    save('validation_summary.csv',stats)

def quick_value(plan):
    return mean(run((*plan,seed))['J'] for seed in TRAIN_SEEDS)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--mode',choices=['all','summary','fast','validate'],default='all')
    args = parser.parse_args()
    if args.mode == 'fast':
        points = fast_search(quick_value)
        print('План и J:', min(points,key=lambda x:x[1]), 'Прогонов:',len(points)*len(TRAIN_SEEDS))
    else:
        if args.mode != 'summary':
            with ProcessPoolExecutor(args.workers) as pool:
                if args.mode == 'all':
                    grid(pool)
                else:
                    series(pool,[BASE]+rank(read('grid.csv'))[:3],VALID_SEEDS,'validation')
        summaries()
