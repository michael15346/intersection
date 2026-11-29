<<<<<<< HEAD
"""
Тест для Задания 1, пункт 4: Сравнение дисперсии при общих и независимых потоках.
Проверяет, что разделение генераторов случайных чисел позволяет корректно 
применять метод парного сравнения (Common Random Numbers).
"""

import random
import statistics
import scenario
from batch_runs import make_config
from simulation import Simulation

# Параметры эксперимента
SEEDS = list(range(1, 21))  # 20 различных seed для 20 пар прогонов
SECONDS = 1800              # Горизонт моделирования (1800 с, как в задании)
DEMAND_SCALE = 1.10         # Множитель спроса для Команды 4

# Сравниваемые планы светофора
NS_GREEN_A = 14
NS_GREEN_B = 22

def run_simulation(seed: int, ns_green: int, demand_scale: float, seconds: int) -> float:
    """Запускает один прогон и возвращает среднюю задержку (delay)."""
    cfg = make_config(seed, ns_green=ns_green, demand_scale=demand_scale)
    sim = Simulation(cfg, cfg.INITIAL_CONNECTIONS)
    
    # Симуляция
    steps = int(seconds / 0.05)
    for _ in range(steps):
        sim.step(0.05)
        
    # Возвращаем среднюю задержку завершивших поездку автомобилей
    # (можно заменить на sim.metrics()['queue'] или другой показатель при необходимости)
    return sim.metrics()['delay']

def main():
    print(f"Запуск 20 пар прогонов (горизонт {SECONDS} с, спрос x{DEMAND_SCALE})...")
    print(f"План А: ns_green={NS_GREEN_A}, План Б: ns_green={NS_GREEN_B}\n")
    
    diff_paired = []
    diff_independent = []
    
    for i, seed in enumerate(SEEDS):
        # 1. Парный прогон (общие потоки, одинаковый SEED)
        delay_a_paired = run_simulation(seed, NS_GREEN_A, DEMAND_SCALE, SECONDS)
        delay_b_paired = run_simulation(seed, NS_GREEN_B, DEMAND_SCALE, SECONDS)
        diff_paired.append(delay_b_paired - delay_a_paired)
        
        # 2. Независимый прогон (разные SEED, сдвинутые на 10000, чтобы потоки не пересекались)
        seed_indep_b = seed + 10000
        delay_a_indep = run_simulation(seed, NS_GREEN_A, DEMAND_SCALE, SECONDS)
        delay_b_indep = run_simulation(seed_indep_b, NS_GREEN_B, DEMAND_SCALE, SECONDS)
        diff_independent.append(delay_b_indep - delay_a_indep)
        
        if (i + 1) % 5 == 0:
            print(f"  Выполнено пар: {i + 1}/20")

    # Расчёт статистик
    mean_paired = statistics.mean(diff_paired)
    std_paired = statistics.stdev(diff_paired)
    
    mean_indep = statistics.mean(diff_independent)
    std_indep = statistics.stdev(diff_independent)

    print("\n" + "="*60)
    print("РЕЗУЛЬТАТЫ СРАВНЕНИЯ ДИСПЕРСИИ (Задание 1.4)")
    print("="*60)
    print(f"Средняя разность задержки (План Б - План А) при общих потоках:   {mean_paired:7.2f} с")
    print(f"Средняя разность задержки (План Б - План А) при независимых:     {mean_indep:7.2f} с")
    print("-" * 60)
    print(f"Стандартное отклонение разности при ОБЩИХ потоках (CRN):         {std_paired:7.2f} с")
    print(f"Стандартное отклонение разности при НЕЗАВИСИМЫХ потоках:         {std_indep:7.2f} с")
    print("="*60)
    
    if std_paired < std_indep:
        reduction = ((std_indep - std_paired) / std_indep) * 100
        print(f"\n✅ УСПЕХ: Использование общих потоков снизило разброс (стандартное отклонение) на {reduction:.1f}%.")
        print("Это подтверждает корректность разделения генераторов случайных чисел.")
    else:
        print("\n⚠️ ВНИМАНИЕ: Разброс не снизился. Возможно, горизонт моделирования слишком мал для установившегося режима, или планы слишком радикально разные.")

if __name__ == "__main__":
=======
"""
Тест для Задания 1, пункт 4: Сравнение дисперсии при общих и независимых потоках.
Проверяет, что разделение генераторов случайных чисел позволяет корректно 
применять метод парного сравнения (Common Random Numbers).
"""

import random
import statistics
import scenario
from batch_runs import make_config
from simulation import Simulation

# Параметры эксперимента
SEEDS = list(range(1, 21))  # 20 различных seed для 20 пар прогонов
SECONDS = 1800              # Горизонт моделирования (1800 с, как в задании)
DEMAND_SCALE = 1.10         # Множитель спроса для Команды 4

# Сравниваемые планы светофора
NS_GREEN_A = 14
NS_GREEN_B = 22

def run_simulation(seed: int, ns_green: int, demand_scale: float, seconds: int) -> float:
    """Запускает один прогон и возвращает среднюю задержку (delay)."""
    cfg = make_config(seed, ns_green=ns_green, demand_scale=demand_scale)
    sim = Simulation(cfg, cfg.INITIAL_CONNECTIONS)
    
    # Симуляция
    steps = int(seconds / 0.05)
    for _ in range(steps):
        sim.step(0.05)
        
    # Возвращаем среднюю задержку завершивших поездку автомобилей
    # (можно заменить на sim.metrics()['queue'] или другой показатель при необходимости)
    return sim.metrics()['delay']

def main():
    print(f"Запуск 20 пар прогонов (горизонт {SECONDS} с, спрос x{DEMAND_SCALE})...")
    print(f"План А: ns_green={NS_GREEN_A}, План Б: ns_green={NS_GREEN_B}\n")
    
    diff_paired = []
    diff_independent = []
    
    for i, seed in enumerate(SEEDS):
        # 1. Парный прогон (общие потоки, одинаковый SEED)
        delay_a_paired = run_simulation(seed, NS_GREEN_A, DEMAND_SCALE, SECONDS)
        delay_b_paired = run_simulation(seed, NS_GREEN_B, DEMAND_SCALE, SECONDS)
        diff_paired.append(delay_b_paired - delay_a_paired)
        
        # 2. Независимый прогон (разные SEED, сдвинутые на 10000, чтобы потоки не пересекались)
        seed_indep_b = seed + 10000
        delay_a_indep = run_simulation(seed, NS_GREEN_A, DEMAND_SCALE, SECONDS)
        delay_b_indep = run_simulation(seed_indep_b, NS_GREEN_B, DEMAND_SCALE, SECONDS)
        diff_independent.append(delay_b_indep - delay_a_indep)
        
        if (i + 1) % 5 == 0:
            print(f"  Выполнено пар: {i + 1}/20")

    # Расчёт статистик
    mean_paired = statistics.mean(diff_paired)
    std_paired = statistics.stdev(diff_paired)
    
    mean_indep = statistics.mean(diff_independent)
    std_indep = statistics.stdev(diff_independent)

    print("\n" + "="*60)
    print("РЕЗУЛЬТАТЫ СРАВНЕНИЯ ДИСПЕРСИИ (Задание 1.4)")
    print("="*60)
    print(f"Средняя разность задержки (План Б - План А) при общих потоках:   {mean_paired:7.2f} с")
    print(f"Средняя разность задержки (План Б - План А) при независимых:     {mean_indep:7.2f} с")
    print("-" * 60)
    print(f"Стандартное отклонение разности при ОБЩИХ потоках (CRN):         {std_paired:7.2f} с")
    print(f"Стандартное отклонение разности при НЕЗАВИСИМЫХ потоках:         {std_indep:7.2f} с")
    print("="*60)
    
    if std_paired < std_indep:
        reduction = ((std_indep - std_paired) / std_indep) * 100
        print(f"\n✅ УСПЕХ: Использование общих потоков снизило разброс (стандартное отклонение) на {reduction:.1f}%.")
        print("Это подтверждает корректность разделения генераторов случайных чисел.")
    else:
        print("\n⚠️ ВНИМАНИЕ: Разброс не снизился. Возможно, горизонт моделирования слишком мал для установившегося режима, или планы слишком радикально разные.")

if __name__ == "__main__":
>>>>>>> 449c5a3 (local snapshot)
    main()