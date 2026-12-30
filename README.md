# Перекрёсток, команда 4

Патч подходит к исходному архиву intersection-main.zip. Распакуйте его содержимое в копию каталога intersection-main рядом с scenario.py, разрешив замену совпадающих файлов. Команды выполняйте из этого каталога. Подойдёт Python 3.10 или новее. В Windows вместо python можно использовать py -3, в Linux и macOS при необходимости python3.

Единственная рабочая версия модели находится в корне. Старые блокноты, Issues.md, README1–5, READMEBONUS, копии simulation.py и batch_runs.py внутри подпапок относятся к предыдущей версии. Не копируйте их поверх корневых файлов. Актуальные данные находятся только в results/revised, текст в final_report.md и final_report.pdf.

## Быстрая проверка без установки дополнительных библиотек

```bash
python verify.py
python -m unittest discover -v
```

Первая команда проверяет сохранённые данные, включая наборы SEED, расчёт J, таблицу проверки планов, очереди за 3 600 с, восстановление после пика и наличие бонусных серий. Вторая запускает тесты модели, включая два прогона по 1 800 с. Ожидаются сообщение об успешной проверке и OK. Для короткой проверки только метрик и контроллера используйте python -m unittest -v Task2.test_task2 Task6.test_task6.

Для независимой сверки с симулятором выполните `python verify.py --rerun`. Команда заново рассчитает план на SEED 100 и оба пиковых режима на SEED 200, затем сравнит показатели и все секундные очереди с CSV.

Пример проверки собственного пакетного запуска без изменения отчётных CSV

```bash
python batch_runs.py --seconds 1800 --warmup 717 --seeds 7 17 --cycle 42 --ns-green 18 --demand-scale 1.10 --out results/check/runs.csv --summary-out results/check/summary.csv
```

Столбцы generated и completed отражают события в (W,T]. initial_stock включает все машины в системе к W, remaining равен initial_stock + generated − completed. Показатель delay_all_sec делит накопленное ожидание на число новых прибытий. delay_completed_sec учитывает потери времени у завершивших поездку машин, родившихся в окне наблюдения. Для P95 исключены прибытия за последние 300 с. При пустой выборке код возвращает 0, поэтому короткие тестовые запуски для этого показателя не подходят.

## Только задание 6

```bash
python -m pip install -r requirements.txt
python -m Task6.task6 --workers 4
```

Команда берёт победителя из готового results/revised/grid.csv. Затем выполняет пять пар прогонов по 3 600 с. Сверяет журналы внутри каждой пары до записи результатов. Откройте results/revised/task6/queues.png и summary.csv. Для перерисовки без симуляции используйте python -m Task6.task6 --plot-only.

## Полный пересчёт

Сохраните отдельную копию готовых CSV перед повторным запуском, если хотите сравнить результаты. Каждая стадия обновляет свои файлы. Для экономии памяти уменьшите --workers до 1. Полная серия из нескольких сотен прогонов занимает существенно больше времени, чем тесты.

```bash
python -m pip install -r requirements.txt
python -m Task1.test_task1
python -m Task3.pilot
python experiments.py --workers 4
python -m Task5.task5_experiment --workers 4
python -m Task6.task6 --workers 4
python -m Bonus_Task.bonus_validation --workers 4
python verify.py
python report.py
```

| Этап | Файлы внутри results/revised |
| --- | --- |
| 1. Парные разности и спрос | pairs.csv, journal_14.csv, journal_22.csv |
| 2–3. Показатели, прогрев и требуемое n | pilot.csv, warmup.csv, precision.csv |
| 4. Сетка, ускоренный поиск и проверка | grid.csv, fast.csv, validation.csv, validation_summary.csv |
| 5. Раздельные фазы | task5/task5_train_search.csv, task5/task5_paired_runs.csv, task5/task5_summary.csv |
| 6. Пик | task6/by_seed.csv, queues.csv, runs.csv, summary.csv и queues.png в той же папке |
| Бонусы | bonuses/bonus_validation_runs.csv, bonus_paired_differences.csv и bonus_summary.csv |
| Сборка отчёта | warmup.png, grid.png, task6/queues.png. В корне обновятся final_report.md и final_report.pdf, в Task6 — README6.md |

Точка сетки определяется циклом и целым временем NS. Шаг доли NS до округления равен 0,05. Ускоренный поиск получает данные по запросу только для грубой сетки и её локального уточнения. В общей серии повторные вычисления заменяются чтением ровно тех же точек из grid.csv. Самостоятельный запуск с нуля — python experiments.py --mode fast. Для новой проверки трёх лидеров без повторения сетки — python experiments.py --mode validate --workers 4. Для сборки сводок из готовых CSV — python experiments.py --mode summary.

Включены две бонусные проверки по лимиту методички, Б1 и Б3. Исходная функция ограниченного разгона Б2 доступна отдельно. Для неё используйте python -m Bonus_Task.bonus_validation --bonus B2 --out-dir results/optional_B2 --workers 4. Эти результаты не входят в новый отчёт.

Распределение ролей в team.csv предложено по порядку списка. Сверьте таблицу с фактическим вкладом группы. После редактирования team.csv выполните python report.py. Ручные правки итоговых файлов при пересборке заменятся.
