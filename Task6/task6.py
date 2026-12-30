"""Пик на южном въезде. Запуск из корня: python -m Task6.task6."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from statistics import mean
from itertools import accumulate


from batch_runs import DT, ci95, make_config
from simulation import Simulation, STOP, SIDES
from experiments import WARMUP, OUT, read, rank, save

START, END, T = 1200, 2100, 3600
SEEDS = tuple(range(200, 205))
POLICIES = ('fixed', 'adaptive')


class Adaptive:
    """Детектор видит автомобили на последних 90 ед. открытой оси."""
    def __init__(self, minimum=8, maximum=24, clearance=3):
        if not 0 < minimum <= maximum or clearance <= 0:
            raise ValueError("Некорректные длительности")
        self.minimum, self.maximum = minimum, maximum
        self.clearance = clearance
        self.axis = 'NS'
        self.since = 0.
        self.red = False

    def update(self, t, cars):
        elapsed = round(t - self.since, 8)
        if self.red:
            if elapsed >= self.clearance:
                self.axis = 'EW' if self.axis == 'NS' else 'NS'
                self.red, self.since = False, t
        elif elapsed >= self.minimum:
            demand = any(c.stage == 'approach' and c.side in self.axis
                         and STOP-90 <= c.s <= STOP for c in cars)
            if not demand or elapsed >= self.maximum:
                self.red, self.since = True, t

    def green(self, side, lane, turn, t):
        return not self.red and side in self.axis


def moving(values, width):
    prefix = list(accumulate(values, initial=0))
    return [(prefix[i]-prefix[max(0,i-width)])/min(i,width)
            for i in range(1, len(values)+1)]


def recovery(total):
    """Секунды до начала устойчивого возврата. None означает правое цензурирование."""
    threshold = 1.1 * mean(total[START-300:START])
    smooth = moving(total, 120)
    for t in range(END, len(total)-59+1):
        if max(smooth[t-1:t+59]) <= threshold:
            return t-END
    return None


def simulate(seed, plan, policy):
    cycle, ns = plan
    cfg = make_config(seed, ns, cycle, 1.10)
    cfg.PEAK = ('S', START, END, 1.5)
    if policy == 'adaptive':
        cfg.CONTROLLER = Adaptive(clearance=cfg.CLEARANCE)
        cfg.green = cfg.CONTROLLER.green
    sim = Simulation(cfg, cfg.INITIAL_CONNECTIONS)
    for _ in range(round(T/DT)):
        sim.step(DT)
    m = sim.detailed_metrics(WARMUP,T)
    queues = [q for t,q in sim.queue_samples]
    if len(queues) != T:
        raise RuntimeError("Неполный временной ряд")
    delay = m['cumulative_delay']
    row = dict(seed=seed, policy=policy, cycle=cycle if policy=='fixed' else '',
               ns=ns if policy=='fixed' else '', cumulative_delay=delay,
               max_queue=m['max_queue'], recovery=recovery([sum(q.values()) for q in queues]),
               south_peak=sum(s=='S' and START<=t<END for t,s,_ in sim.demand_events))
    return row, queues, sim.demand_events


def pair(job):
    seed, plan = job
    a, b = [simulate(seed, plan, p) for p in POLICIES]
    if a[2] != b[2]:
        raise RuntimeError(f"Потоки расходятся при SEED={seed}")
    return [a[:2],b[:2]]


def graph(rows):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2,2,figsize=(12,6.4),sharex=True,sharey=False)
    for ax, side, title in zip(axes.flat, SIDES, ['Север','Восток','Юг','Запад']):
        ax.axvspan(START, END, color='#F5BA49', alpha=.24, label='Пик на юге')
        for policy, label, color in zip(POLICIES,['Фиксированный','Адаптивный'],['#184861','#008367']):
            series = [float(r[side]) for r in rows if r['policy']==policy]
            ax.plot(range(1,T+1), moving(series,60), color=color,label=label,lw=1.6)
        ax.set_title(title)
        ax.set_xticks(range(0,T+1,600))
        ax.set_xlim(0,T)
        ax.set_ylim(0,max(4.5,ax.get_ylim()[1]))
        ax.grid(alpha=.17)
    fig.legend(*axes[0,0].get_legend_handles_labels(),loc='upper center',ncol=3,frameon=False)
    fig.supylabel('Средняя очередь, машин (окно 60 с)')
    fig.supxlabel('Время, с')
    fig.tight_layout(rect=(0,0,1,.94))
    fig.savefig(OUT/'task6/queues.png',dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--plot-only',action='store_true')
    args = parser.parse_args()
    if args.plot_only:
        graph(read('task6/queues.csv'))
        return
    plan = rank(read('grid.csv'))[0]
    with ProcessPoolExecutor(args.workers) as pool:
        pairs = list(pool.map(pair, [(s,plan) for s in SEEDS]))
    runs = [row for group in pairs for row, _ in group]
    save('task6/runs.csv',runs)
    save('task6/by_seed.csv',[
        dict(seed=row['seed'],policy=row['policy'],second=t,**q)
        for group in pairs for row,queues in group for t,q in enumerate(queues,1)
    ])
    summary, series = [], []
    for i,policy in enumerate(POLICIES):
        rows = [p[i][0] for p in pairs]
        summary_row = dict(policy=policy, n=len(rows))
        for key in ('cumulative_delay','max_queue','recovery'):
            vals = [r[key] for r in rows if r[key] is not None]
            summary_row[key] = mean(vals) if vals else None
            summary_row[key+'_ci95'] = ci95(vals)[2] if len(vals)>1 else None
        summary_row['recovered'] = sum(r['recovery'] is not None for r in rows)
        summary.append(summary_row)
        for t in range(T):
            series.append(dict(policy=policy,second=t+1,**{
                s:mean(p[i][1][t][s] for p in pairs) for s in SIDES}))
    save('task6/summary.csv', summary)
    save('task6/queues.csv', series)
    graph(series)
    print(summary)


if __name__ == '__main__':
    main()
