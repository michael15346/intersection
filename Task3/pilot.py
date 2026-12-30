"""Пилотная серия, доверительные интервалы, проверка точности."""
from concurrent.futures import ProcessPoolExecutor
from statistics import mean, stdev
from experiments import DT, SECONDS, WARMUP, OUT, read, save, Simulation, make_config, ci95
from batch_runs import required_n
from Task6.task6 import moving


def pilot(seed):
    cfg = make_config(seed,18,42,1.1)
    sim = Simulation(cfg,cfg.INITIAL_CONNECTIONS)
    for _ in range(round(SECONDS/DT)):
        sim.step(DT)
    m = sim.detailed_metrics(WARMUP,SECONDS)
    d = m['cumulative_delay']
    row = dict(seed=seed, cumulative_delay=d, D=d/m['generated'],P95=m['p95_delay'],
               max_total=m['max_queue'])
    for s in 'NESW':
        for k in ['avg_queue','max_queue','avg_delay']:
            row[f'{k}_{s}'] = m[k+'_by_side'][s]
    return row,[sum(q.values()) for t,q in sim.queue_samples]


def main():
    pairs = read('pairs.csv')
    paired = {int(r['seed']):float(r['B']) for r in pairs}
    with ProcessPoolExecutor(4) as pool:
        results = list(pool.map(pilot,range(1,11)))
        rows = [r for r,q in results]
        n = required_n(stdev(r['D'] for r in rows),1.)
        check = [r for r,q in pool.map(pilot,range(1000,1000+n))]
    for r in rows:
        r['delta_D_22_18'] = paired[r['seed']]-r['D']
    save('pilot.csv',rows)
    save('precision.csv',check)
    q = [mean(x) for x in zip(*(v for _,v in results))]
    avg = moving(q,300)
    save('warmup.csv',[dict(t=i+1,queue=v,mean300=avg[i]) for i,v in enumerate(q)])
    print('D',ci95([r['D'] for r in rows]),'n',n,'check',ci95([r['D'] for r in check]))


if __name__ == '__main__':
    main()
