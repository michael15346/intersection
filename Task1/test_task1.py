"""Проверка входного спроса и 20 пар. Запуск: python -m Task1.test_task1."""
import unittest
from concurrent.futures import ProcessPoolExecutor
from statistics import stdev, mean
from batch_runs import DT, make_config
from simulation import Simulation
from experiments import WARMUP, SECONDS, OUT, save


def simulate(seed, ns):
    cfg = make_config(seed, ns, 42, 1.1)
    sim = Simulation(cfg, cfg.INITIAL_CONNECTIONS)
    for _ in range(round(SECONDS/DT)):
        sim.step(DT)
    return sim


class DemandTest(unittest.TestCase):
    def test_same_input(self):
        a = simulate(7,14)
        b = simulate(7,22)
        self.assertTrue(a.demand_events)
        self.assertEqual(a.demand_events, b.demand_events)


def sample(job):
    seed, ns = job
    s = simulate(seed,ns)
    m = s.detailed_metrics(WARMUP,SECONDS)
    if seed == 7:
        s.save_demand_csv(OUT/f'journal_{ns}.csv')
    return m['cumulative_delay']/m['generated']


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    jobs = [(i,ns) for seed in range(1,21)
            for i,ns in [(seed,14),(seed,22),(seed+10000,22)]]
    with ProcessPoolExecutor(4) as pool:
        values = list(pool.map(sample,jobs))
    rows = []
    for i in range(20):
        a,b,c = values[i*3:i*3+3]
        rows.append(dict(seed=i+1,A=a,B=b,B_other=c,paired=b-a,independent=c-a))
    save('pairs.csv',rows)
    for key in ('paired','independent'):
        data = [r[key] for r in rows]
        print(key,mean(data),stdev(data))


if __name__ == '__main__':
    main()
