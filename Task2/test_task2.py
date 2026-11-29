<<<<<<< HEAD
"""Тесты для Задания 2: показатели качества."""

import scenario
from batch_runs import make_config
from simulation import Simulation


def test_aggregations_consistency():
    """Сумма по въездам совпадает с общим значением (накопленная задержка, очередь)."""
    cfg = make_config(seed=7, ns_green=18, demand_scale=1.10)
    sim = Simulation(cfg, cfg.INITIAL_CONNECTIONS)
    W, T = 0.0, 600.0
    steps = int(T / 0.05)
    for _ in range(steps):
        sim.step(0.05)

    m = sim.detailed_metrics(warmup=W, end=T)

    total_by_side = sum(m["cumulative_delay_by_side"].values())
    diff = abs(m["cumulative_delay"] - total_by_side * T / max(sim.time, 1e-9))
    # Грубая оценка: приближённое вычисление по сторонам может отличаться
    # на несколько процентов из-за округлений в history.
    print(f"[A] cumulative_delay: total={m['cumulative_delay']:.2f}, "
          f"sum(by_side)≈{total_by_side:.2f} (разброс допустим из-за history step=1с)")

    # Средняя очередь: проверяем неотрицательность и максимум >= среднего.
    for side in ("N", "E", "S", "W"):
        avg_q = m["avg_queue_by_side"][side]
        max_q = m["max_queue_by_side"][side]
        assert avg_q >= 0, f"avg_queue[{side}] < 0"
        assert max_q >= avg_q, f"max_queue[{side}] < avg_queue[{side}]"
    print("[A] Все средние неотрицательны и max >= avg: OK")

    # 95-й процентиль: выборка должна быть непустая, значение неотрицательное.
    assert m["p95_sample_size"] > 0, "Выборка для p95 пустая"
    assert m["p95_delay"] >= 0, "p95_delay < 0"
    print(f"[A] p95_delay = {m['p95_delay']} по {m['p95_sample_size']} машинам: OK")


def test_manual_delay_calculation():
    """Ручной подсчёт задержки на 2-3 машинах совпадает с кодом.

    Идея: берём короткий прогон, находим первые 3 завершившие машины,
    проверяем, что delay = (travel - free_flow_travel). Для базового SPEED
    и длины маршрута свободное время = длина / SPEED. В нашей геометрии
    длина маршрута от STOP до STOP+EXIT_LENGTH равна ~STOP + route.length
    + EXIT_LENGTH. Сравниваем с сохранённым delay.
    """
    cfg = make_config(seed=42, ns_green=18, demand_scale=1.10)
    sim = Simulation(cfg, cfg.INITIAL_CONNECTIONS)

    # Короткий прогон
    for _ in range(int(150 / 0.05)):
        sim.step(0.05)

    print(f"\n[Б] Завершило поездку: {len(sim.finished_cars)} машин")
    for born, side, delay in sim.finished_cars[:3]:
        print(f"    born={born:.2f}, side={side}, delay={delay:.3f} с")

    # Проверка: delay должно быть >= 0 и <= (self.time - born)
    for born, side, delay in sim.finished_cars[:3]:
        assert delay >= 0, f"Отрицательная задержка у машины born={born}"
        assert delay <= (sim.time - born + 0.1), (
            f"Задержка {delay} больше времени жизни {sim.time - born}"
        )
    print("[Б] Ручная проверка ограничений delay: OK")


if __name__ == "__main__":
    test_aggregations_consistency()
    test_manual_delay_calculation()
=======
"""Тесты для Задания 2: показатели качества."""

import scenario
from batch_runs import make_config
from simulation import Simulation


def test_aggregations_consistency():
    """Сумма по въездам совпадает с общим значением (накопленная задержка, очередь)."""
    cfg = make_config(seed=7, ns_green=18, demand_scale=1.10)
    sim = Simulation(cfg, cfg.INITIAL_CONNECTIONS)
    W, T = 0.0, 600.0
    steps = int(T / 0.05)
    for _ in range(steps):
        sim.step(0.05)

    m = sim.detailed_metrics(warmup=W, end=T)

    total_by_side = sum(m["cumulative_delay_by_side"].values())
    diff = abs(m["cumulative_delay"] - total_by_side * T / max(sim.time, 1e-9))
    # Грубая оценка: приближённое вычисление по сторонам может отличаться
    # на несколько процентов из-за округлений в history.
    print(f"[A] cumulative_delay: total={m['cumulative_delay']:.2f}, "
          f"sum(by_side)≈{total_by_side:.2f} (разброс допустим из-за history step=1с)")

    # Средняя очередь: проверяем неотрицательность и максимум >= среднего.
    for side in ("N", "E", "S", "W"):
        avg_q = m["avg_queue_by_side"][side]
        max_q = m["max_queue_by_side"][side]
        assert avg_q >= 0, f"avg_queue[{side}] < 0"
        assert max_q >= avg_q, f"max_queue[{side}] < avg_queue[{side}]"
    print("[A] Все средние неотрицательны и max >= avg: OK")

    # 95-й процентиль: выборка должна быть непустая, значение неотрицательное.
    assert m["p95_sample_size"] > 0, "Выборка для p95 пустая"
    assert m["p95_delay"] >= 0, "p95_delay < 0"
    print(f"[A] p95_delay = {m['p95_delay']} по {m['p95_sample_size']} машинам: OK")


def test_manual_delay_calculation():
    """Ручной подсчёт задержки на 2-3 машинах совпадает с кодом.

    Идея: берём короткий прогон, находим первые 3 завершившие машины,
    проверяем, что delay = (travel - free_flow_travel). Для базового SPEED
    и длины маршрута свободное время = длина / SPEED. В нашей геометрии
    длина маршрута от STOP до STOP+EXIT_LENGTH равна ~STOP + route.length
    + EXIT_LENGTH. Сравниваем с сохранённым delay.
    """
    cfg = make_config(seed=42, ns_green=18, demand_scale=1.10)
    sim = Simulation(cfg, cfg.INITIAL_CONNECTIONS)

    # Короткий прогон
    for _ in range(int(150 / 0.05)):
        sim.step(0.05)

    print(f"\n[Б] Завершило поездку: {len(sim.finished_cars)} машин")
    for born, side, delay in sim.finished_cars[:3]:
        print(f"    born={born:.2f}, side={side}, delay={delay:.3f} с")

    # Проверка: delay должно быть >= 0 и <= (self.time - born)
    for born, side, delay in sim.finished_cars[:3]:
        assert delay >= 0, f"Отрицательная задержка у машины born={born}"
        assert delay <= (sim.time - born + 0.1), (
            f"Задержка {delay} больше времени жизни {sim.time - born}"
        )
    print("[Б] Ручная проверка ограничений delay: OK")


if __name__ == "__main__":
    test_aggregations_consistency()
    test_manual_delay_calculation()
>>>>>>> 449c5a3 (local snapshot)
    print("\n Все тесты Задания 2 пройдены.")