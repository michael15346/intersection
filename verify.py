"""Быстрый аудит уже сохранённых серий, только стандартная библиотека."""
from math import isclose
from statistics import mean
from collections import defaultdict
from experiments import read, rank, BASE, TRAIN_SEEDS, VALID_SEEDS, GRID, fast_search, ci95
from Task6.task6 import SEEDS, POLICIES, T, recovery


def check(value, message):
    if not value:
        raise ValueError(message)


def close(a,b,field):
    check(isclose(float(a),float(b),abs_tol=1e-6), f'{field}: {a} != {b}')


def plan(r):
    return int(r['cycle']),int(r['ns'])


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--rerun',action='store_true', help='Повторить один прогон задания 4 и одну пару задания 6')
    args = parser.parse_args()
    journals = [read(f'journal_{n}.csv') for n in (14,22)]
    check(journals[0] and journals[0]==journals[1],'Журналы различаются')
    pairs=read('pairs.csv')
    check([int(r['seed']) for r in pairs]==list(range(1,21)),'Нужны 20 пар')
    for r in pairs:
        close(r['paired'],float(r['B'])-float(r['A']),'Общие потоки')
        close(r['independent'],float(r['B_other'])-float(r['A']),'Независимые потоки')
    pilot=read('pilot.csv')
    check(len(pilot)==10,'Пилот')
    check(ci95([float(r['D']) for r in read('precision.csv')])[2]<=1,'Точность D')
    print('1–3. Журналы, пары и проверка точности прошли.')
    grid=read('grid.csv')
    val=read('validation.csv')
    best=rank(grid)[:3]
    check(not set(TRAIN_SEEDS)&set(VALID_SEEDS),'Пересечение SEED')
    for rows,plans,seeds in [(grid,GRID,TRAIN_SEEDS),(val,[BASE]+best,VALID_SEEDS)]:
        check(sorted((plan(r),int(r['seed'])) for r in rows)==
              sorted((p,s) for p in plans for s in seeds),'Неполная серия')
        for r in rows:
            c,n=plan(r)
            check(c==n+int(r['ew'])+6 and min(n,int(r['ew']))>=6,'Фазы')
            close(r['J'],float(r['D'])+float(r['P95'])/4+30*float(r['K'])+1000*float(r['U']),'J')
    for r in read('validation_summary.csv'):
        for k in ('J','D','K','max_queue_N','max_queue_S','max_queue_E','max_queue_W'):
            m,_,h=ci95([float(v[k]) for v in val if plan(r)==plan(v)])
            close(m,r[k],k)
            close(h,r[k+'_ci95'],k)
    quick=fast_search(lambda p:mean(float(r['J']) for r in grid if plan(r)==p))
    check(len(quick)<len(GRID),'Число оценок')
    check(quick==[(plan(r),float(r['J'])) for r in read('fast.csv')],'Быстрый поиск')
    print('4. Сетка и проверка четырёх планов прошли. Выбор (цикл, NS):',best[0])
    four=read('task5/task5_paired_runs.csv')
    for s in VALID_SEEDS:
        sub=[r for r in four if int(r['seed'])==s and r['scenario'].endswith('_valid')]
        check(len(sub)==2 and float(sub[0]['n_window'])==float(sub[1]['n_window']),'Спрос в задании 5')
    print('5. Парные прогоны проверены.')
    runs=read('task6/runs.csv')
    raw=read('task6/by_seed.csv')
    data=defaultdict(list)
    for r in raw:
        seq=data[(int(r['seed']),r['policy'])]
        check(len(seq)+1==int(r['second']),'Время ряда')
        seq.append(tuple(int(r[k]) for k in 'NESW'))
    check(len(runs)==len(SEEDS)*2 and len(raw)==len(runs)*T,'Размер пикового опыта')
    for seed in SEEDS:
        pair=[r for r in runs if int(r['seed'])==seed]
        check(len(pair)==2 and pair[0]['south_peak']==pair[1]['south_peak'],'Пик S')
        for r in pair:
            policy=r['policy']
            if policy=='fixed':
                check(plan(r)==best[0],'Неверный план в задании 6')
            seq=data[(seed,policy)]
            check(len(seq)==T,'Длина ряда')
            rec=recovery([sum(q) for q in seq])
            check(r['recovery']==('' if rec is None else str(rec)),'Восстановление')
    for r in read('task6/queues.csv'):
        for j,k in enumerate('NESW'):
            close(r[k],mean(data[(s,r['policy'])][int(r['second'])-1][j] for s in SEEDS),k)
    for r in read('task6/summary.csv'):
        for k in ('cumulative_delay','max_queue','recovery'):
            vals=[float(a[k]) for a in runs if a['policy']==r['policy'] and a[k]!='']
            if vals:
                close(r[k],mean(vals),k)
    print('6. Пик, пары, графики очередей и восстановление проверены.')
    extra=read('bonuses/bonus_validation_runs.csv')
    for code in ('B1','B3'):
        rows=[r for r in extra if r['bonus']==code and r['modified']=='1']
        check(sorted((r['plan'],int(r['seed'])) for r in rows)==
              sorted((f'{c}/{n}',s) for c,n in [BASE]+best for s in VALID_SEEDS),'Бонус '+code)
    if args.rerun:
        from experiments import run
        from Task6.task6 import pair
        plan4 = best[0]
        seed = VALID_SEEDS[0]
        control = run((*plan4,seed))
        stored = next(r for r in val if plan(r)==plan4 and int(r['seed'])==seed)
        for field in ('D','J','P95','K','U','max_queue','n_window'):
            close(control[field],stored[field],field)
        for row,sequence in pair((SEEDS[0],plan4)):
            key = row['seed'],row['policy']
            saved = next(r for r in runs if (int(r['seed']),r['policy'])==key)
            for k in ('cumulative_delay','max_queue','south_peak'):
                close(saved[k],row[k],k)
            check([tuple(q[s] for s in 'NESW') for q in sequence]==data[key],'Изменился ряд очереди')
        print('Контрольные прогоны совпали с CSV.')
    print('Бонусы Б1 и Б3. Проверка завершена успешно.')


if __name__=='__main__':
    main()
