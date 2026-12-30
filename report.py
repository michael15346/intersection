"""Собирает отчёт из CSV пересчитанных серий, без повторного моделирования."""
from statistics import mean, stdev
from pathlib import Path
import csv
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, font_manager
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Table, TableStyle, Paragraph
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from xml.sax.saxutils import escape
from experiments import OUT, read, rank, BASE, ci95, WARMUP, GRID
from Task4.webster import webster_plan_cycle
from Task6.task6 import moving, graph

for name,weight in [('Body','normal'),('Strong','bold')]:
    path=font_manager.findfont(font_manager.FontProperties(family='DejaVu Sans',weight=weight))
    pdfmetrics.registerFont(TTFont(name,path))

def num(x,d=2):
    return f'{float(x):,.{d}f}'.replace(',',' ').replace('.',',')

def values(rows,key):
    return [float(r[key]) for r in rows]

def interval(rows,key,d=2):
    m,_,h=ci95(values(rows,key))
    return num(m,d)+' ± '+num(h,d)

def plan(r):
    return '/'.join(str(r[k]) for k in ['cycle','ns','ew'])

def figures():
    pilot=read('warmup.csv')
    q=values(pilot,'queue')
    fig,ax=plt.subplots(figsize=(9,3.6))
    ax.plot(range(1,len(q)+1),q,lw=.6,color='#9DBBCC',label='Среднее по 10 прогонам')
    ax.plot(range(1,len(q)+1),values(pilot,'mean300'),lw=2,color='#006E66',label='Окно 300 с')
    ax.axvline(WARMUP,color='#B54714',ls='--',label='Прогрев 717 с')
    ax.set(xlim=(0,len(q)),xlabel='Время, с',ylabel='Очередь, машин')
    ax.legend(ncol=3,fontsize=9,loc='lower right')
    fig.tight_layout()
    fig.savefig(OUT/'warmup.png',dpi=155)
    plt.close(fig)
    data=read('grid.csv')
    scores={(c,n):mean(float(r['J']) for r in data if (int(r['cycle']),int(r['ns']))==(c,n)) for c,n in GRID}
    fig,ax=plt.subplots(figsize=(9,4.3))
    matrix=[[scores[GRID[9*i+j]] for i in range(10)] for j in range(9)]
    img=ax.imshow(matrix,cmap='viridis',origin='lower',aspect='auto')
    ax.set_xticks(range(10),range(30,121,10))
    ax.set_yticks(range(9),range(30,71,5))
    ax.set(xlabel='Цикл, с',ylabel='Доля зелёного для NS, %')
    for j,row in enumerate(matrix):
        for i,v in enumerate(row):
            ax.text(i,j,num(v,1),ha='center',va='center',color='white' if img.norm(v)<.57 else '#102C3A',fontsize=8)
    fig.colorbar(img,ax=ax,label='Среднее J')
    fig.tight_layout()
    fig.savefig(OUT/'grid.png',dpi=155)
    plt.close(fig)
    graph(read('task6/queues.csv'))

class Report:
    def __init__(self):
        self.pdf=Canvas('final_report.pdf',pagesize=A4)
        self.pdf.setTitle('Перекрёсток. Команда 4')
        self.md=[]
        self.page=0
        self.w=505
    def title(self,text):
        if self.page:
            self.pdf.showPage()
        self.page+=1
        self.pdf.setFillColor(colors.HexColor('#006E66'))
        self.pdf.setFont('Strong',10)
        self.pdf.drawString(45,801,'МАТЕМАТИЧЕСКОЕ МОДЕЛИРОВАНИЕ     /     КОМАНДА 4')
        self.pdf.setFont('Body',9)
        self.pdf.drawString(45,26,'Лабораторная работа № 1. Перекрёсток')
        self.pdf.drawRightString(550,26,str(self.page))
        self.y=776
        self.md.append('# '+text)
        self.block(text,19,True,after=15)
    def block(self,text,size=10.4,strong=False,after=10):
        st=ParagraphStyle('body',fontName='Strong' if strong else 'Body',fontSize=size,
                          leading=size*1.39,textColor=colors.HexColor('#102F44' if strong else '#203A48'))
        obj=Paragraph(escape(text),st)
        self.place(obj,after)
    def place(self,obj,after=12):
        w,h=obj.wrap(self.w,800)
        self.y-=h
        if self.y<42: raise ValueError((self.page,self.y))
        obj.drawOn(self.pdf,45,self.y)
        self.y-=after
    def p(self,text):
        self.md.append(text)
        self.block(text)
    def h(self,text):
        self.md.append('## '+text)
        self.block(text,13,True,6)
    def table(self,rows,widths=None):
        rows=[[str(v) for v in row] for row in rows]
        lines=['| '+' | '.join(r)+' |' for r in rows]
        lines.insert(1,'| '+' | '.join(['---']*len(rows[0]))+' |')
        self.md.append('\n'.join(lines))
        cells=[]
        for i,row in enumerate(rows):
            st=ParagraphStyle('cell',fontName='Body' if i else 'Strong',fontSize=9.1,leading=12,
                              textColor=colors.HexColor('#103447') if i else colors.white)
            cells.append([Paragraph(escape(v),st) for v in row])
        widths=widths or [self.w/len(rows[0])]*len(rows[0])
        table=Table(cells,colWidths=widths)
        table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#12374A')),
            ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.HexColor('#E4F3F0'),colors.HexColor('#F3F7FA')]),
            ('VALIGN',(0,0),(-1,-1),'MIDDLE'),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]))
        self.place(table,15)
    def image(self,path):
        path=OUT/path
        self.md.append(f'![{path.stem}]({path.as_posix()})')
        im=ImageReader(str(path))
        w,h=im.getSize()
        height=self.w*h/w
        self.y-=height
        if self.y<42: raise ValueError(self.page)
        self.pdf.drawImage(im,45,self.y,self.w,height)
        self.y-=12
    def finish(self):
        self.pdf.save()
        Path('final_report.md').write_text('\n\n'.join(self.md)+'\n',encoding='utf-8')


def main():
    figures()
    report=Report()
    title,p,h,table,image=report.title,report.p,report.h,report.table,report.image
    pairs=read('pairs.csv')
    pilot=read('pilot.csv')
    grid=read('grid.csv')
    fast=read('fast.csv')
    validation=read('validation.csv')
    summary=read('validation_summary.csv')
    base,sel=summary[:2]
    winner=rank(grid)[0]
    phase=read('task5/task5_train_search.csv')
    g=int(min(phase,key=lambda r:float(r['J_mean']))['green_per_phase'])
    four=read('task5/task5_paired_runs.csv')
    two_v,four_v=([r for r in four if r['scenario']==which+'_phase_valid'] for which in ('two','four'))
    peak=read('task6/summary.csv')
    bonus=read('bonuses/bonus_summary.csv')
    def estimate(r,k,d=2):
        return num(r[k],d)+' ± '+num(r[k+'_ci95'],d)
    def delta(a,b,key):
        return 100*(float(b[key])/float(a[key])-1)
    change=delta(base,sel,'D')
    peak_change=delta(*peak,'cumulative_delay')
    title('1. Перекрёсток. Сводка результатов')
    p('Цель работы — сравнить настройки светофора на одинаковых потоках машин. Для выбора использовали взвешенный критерий J. Три лучших плана сравнили с исходным на независимой серии.')
    table([['Параметр','Результат'],
           ['Вариант','Команда 4. Спрос ×1,10. Пиковый въезд S (юг).'],
           ['Методика','Шаг 0,05 с. Прогрев 717 с. Горизонт 1 800 с, при пике 3 600 с. Подбор на SEED 1 и 2, проверка на 100–104, пик на 200–204.'],
           ['Базовый план',f"42/18/18 с. Ожидание {estimate(base,'cumulative_delay',0)} маш·с. Средний максимум на одном въезде {estimate(base,'max_queue')} машин."],
           ['Выбор по сетке',f"{plan(sel)} с. Ожидание {estimate(sel,'cumulative_delay',0)} маш·с. Средний максимум на одном въезде {estimate(sel,'max_queue')} машин."],
           ['Уэбстер',f"Расчёт даёт 21 с, выбранный цикл длится {winner[0]} с."],
           ['Четыре фазы',f"По {g} с зелёного. Задержка на машину {interval(four_v,'D')} с против {interval(two_v,'D')} с при двух фазах."],
           ['Пик',f"Изменение накопленной задержки при адаптивном управлении относительно фиксированного составляет {num(peak_change,1)}%."],
           ['Бонусы','Уступка встречному потоку и временной критерий конфликта.']], [137,368])
    h('Результат парного сравнения')
    p(f"Для выбранного по сетке плана среднее ожидание на машину изменилось на {num(change,1)}% относительно базового. Критерий J составил {estimate(sel,'J')} против {estimate(base,'J')}.")
    p('Планы записаны в порядке «цикл / зелёный NS / зелёный EW». После каждой фазы все направления получают красный на 3 с. Знак ± обозначает полуширину 95%-го доверительного интервала для среднего по прогонам.')
    title('2. Общие случайные потоки')
    p('Для интервалов прибытия на N, E, S, W задали генераторы 1–4, для манёвра, полосы и маршрута 5–7. Начальное состояние каждого генератора равно 1000 × SEED + номер потока. Изменение сигнала не влияет на генерацию спроса.')
    journal=read('journal_14.csv')
    assert journal==read('journal_22.csv')
    h('Первые пять прибытий при SEED 7')
    turns={'left':'налево','right':'направо','straight':'прямо'}
    table([['Время, с','Въезд','Манёвр']]+[[num(r['born'],3),r['side'],turns[r['turn']]] for r in journal[:5]])
    p(f"У планов с зелёным NS 14 и 22 с при цикле 42 с совпали все {len(journal)} событий за 1 800 с. Тест сравнивает полные списки в порядке генерации до округления времени для CSV.")
    h('Сравнение на 20 парах')
    p('Из задержки на машину при 22 с вычли задержку при 14 с. Для общих потоков обоим планам назначили SEED от 1 до 20. Для независимых потоков к SEED второго плана прибавили 10 000.')
    table([['Потоки','Средняя разность, с','Станд. отклонение, с']]+[[name,num(mean(values(pairs,k)),3),num(stdev(values(pairs,k)),3)] for name,k in [('Общие','paired'),('Независимые','independent')]])
    p('Дисперсия разности равна сумме дисперсий за вычетом удвоенной ковариации. Когда плотный поток увеличивает задержку у обоих планов, положительная ковариация снижает разброс. При нулевой или отрицательной связи этот эффект может исчезнуть.')
    title('3. Показатели ожидания')
    p('Машина ожидает, если ещё не въехала в схему или её скорость ниже 1 условной единицы в секунду. На каждом шаге учитываем все такие машины, включая оставшиеся в системе к концу опыта.')
    h('Расчёт по шагам')
    p('Накопленное ожидание A = Σ Q(t) × Δt, где Q(t) — число ожидающих на четырёх въездах в конце шага. Средняя очередь равна A / (T − W), максимальная равна наибольшему Q(t). Для отдельного въезда берём только его очередь.')
    p('D = A / N, где N — число прибытий после прогрева до T. Сюда входит ожидание машин, уже находившихся на схеме в момент W. Для средней задержки по въезду используем индивидуальную потерю времени завершивших поездку из числа прибывших в [W, T]. Она включает ожидание вне схемы и потерю скорости относительно свободного движения.')
    p('Для P95 берём завершившие поездку автомобили с моментом появления в [W, T − 300]. В отсортированном списке из m значений выбираем элемент с номером ⌈0,95m⌉, считая с единицы.')
    h('Базовый план, средние по 10 прогонам')
    table([['Въезд','Очередь, машин','Максимум, машин','Потеря времени, с']]+[[s]+[num(mean(values(pilot,k+s))) for k in ['avg_queue_','max_queue_','avg_delay_']] for s in 'NESW'],[65,135,147,158])
    p(f"Среднее P95 равно {interval(pilot,'P95')} с. Средний максимум общей очереди составляет {interval(pilot,'max_total')} машин.")
    h('Ручная проверка')
    p('Машина с севера ждёт два шага, машина с востока только второй шаг. Получаем 1 × 0,05 + 2 × 0,05 = 0,15 маш·с. При исключении первого шага остаётся 0,10 маш·с. Оба значения совпали с расчётом. Отдельный тест сверяет сумму четырёх интегралов с общим счётчиком симулятора.')
    title('4. Прогрев и точность оценок')
    p('Сохранили заранее выбранную по часовому пилоту границу W = 717 с. В исходном опыте команда отсекала период до устойчивого входа 300-секундной скользящей средней в коридор ±10% от среднего за вторую половину прогона. Ниже проверяем эту границу на новой серии SEED 1–10.')
    image('warmup.png')
    q=values(read('warmup.csv'),'queue')
    drift=100*(mean(q[1350:])/mean(q[900:1350])-1)
    smooth=values(read('warmup.csv'),'mean300')
    center=mean(smooth[900:])
    dev=100*max(abs(v/center-1) for v in smooth[WARMUP-1:])
    p(f'После прогрева сглаженная очередь отклонялась от ориентира {num(center)} машин максимум на {num(dev,1)}%. Между третьей и четвёртой четвертями средняя очередь изменилась на {num(drift,1)}%. Выбранная граница даёт запас по критерию 10%. Для остальных режимов стационарность отдельно не предполагаем.')
    h('Интервалы по десяти прогонам')
    rows=[['Показатель','Среднее','Станд. откл.','95%-й интервал']]
    for name,k in [('Ожидание A, маш·с','cumulative_delay'),('D базового плана, с','D'),('D(22 с) − D(18 с), с','delta_D_22_18')]:
        m,sd,hw=ci95(values(pilot,k))
        rows.append([name,num(m),num(sd),f'[{num(m-hw)}; {num(m+hw)}]'])
    table(rows,[155,98,94,158])
    p('Для среднего использовали интервал x̄ ± t × s / √n. При n = 10 множитель Стьюдента равен 2,262. Для разности считали одно наблюдение на пару с одинаковым SEED.')
    precision=read('precision.csv')
    n=len(precision)
    ph=ci95(values(precision,'D'))[2]
    p(f"По пилотному s = {num(stdev(values(pilot,'D')),3)} с минимальное n, при котором t × s / √n ≤ 1 с, равно {n}. На независимых SEED 1000–{999+n} фактическая полуширина равна {num(ph,3)} с. "+('Точность достигнута.' if ph<=1 else 'Этой серии недостаточно для целевой точности.'))
    title('5. Поиск двухфазного плана')
    h('Критерий до выбора плана')
    p('Минимизируем среднее J = D + 0,25 × P95 + 30 × K + 1 000 × U. K — число новых сближений ближе 15 единиц на одно прибытие после прогрева. U — доля не завершивших поездку к T среди прибывших в [W, T − 300]. Штраф за 1% незавершённых поездок равен 10 единицам J.')
    p('Цикл меняется от 30 до 120 с с шагом 10 с, доля NS от 30 до 70% с шагом 5 п. п. Обе зелёные фазы длятся не менее 6 с. Из цикла вычитаем 6 с на два интервала общего красного. Длительность NS округляем до целой секунды, остаток получает EW. При равном J выбираем меньший цикл, затем меньший NS.')
    image('grid.png')
    quick=min(fast,key=lambda r:float(r['J']))
    j=mean(float(r['J']) for r in grid if (int(r['cycle']),int(r['ns']))==winner)
    table([['Поиск','Настроек','Прогонов','Цикл / NS, с','Среднее J'],
           ['Полная сетка',90,180,f'{winner[0]}/{winner[1]}',num(j)],
           ['С уточнением',len(fast),2*len(fast),quick['cycle']+'/'+quick['ns'],num(quick['J'])]],[130,90,85,110,90])
    p('Ускоренный поиск начинает с циклов 30, 60, 90 и 120 с и долей от 30 до 70% с шагом 10 п. п. Затем проверяет ближайшие две позиции сетки по циклу и одну по доле в обе стороны. Для сравнения использованы совпадающие прогоны полной сетки. Число прогонов показывает стоимость самостоятельного запуска.')
    p('На каждую точку отвели два потока для первичного отбора. Малый объём этой серии ограничивает точность ранжирования близких вариантов.')
    title('5.1. Отложенная проверка')
    p('Сначала зафиксировали трёх лидеров по SEED 1 и 2. Затем проверили их вместе с исходным планом на пяти общих новых потоках 100–104. Каждая строка показывает среднее и полуширину 95%-го интервала при t = 2,776.')
    table([['План, с','J','D, с','K на машину','A, маш·с']]+[[plan(r),estimate(r,'J'),estimate(r,'D'),estimate(r,'K',3),estimate(r,'cumulative_delay',0)] for r in summary],[81,91,85,118,130])
    h('Максимум очереди на каждом въезде, машин')
    table([['План, с','Север','Восток','Юг','Запад']]+[[plan(r)]+[estimate(r,'max_queue_'+s,1) for s in 'NESW'] for r in summary])
    def vector(r):
        return {int(z['seed']):float(z['J']) for z in validation if plan(z)==plan(r)}
    a,b=vector(base),vector(sel)
    m,sd,hw=ci95([b[i]-a[i] for i in a])
    p(f"Для {plan(sel)} с парная разность J относительно базового плана составляет {num(m)} ± {num(hw)}. На проверке минимальное среднее J получил план {plan(min(summary,key=lambda r:float(r['J'])))} с. Для последующих опытов сохранили выбор по обучающей выборке.")
    gap = sorted([mean(float(v["J"]) for v in grid if (int(v['cycle']),int(v['ns'])) == pl) for pl in rank(grid)[:2]])
    other = vector(summary[2])
    md,_,hd = ci95([b[i]-other[i] for i in b])
    p(f"Лидеров сетки разделяло всего {num(gap[1]-gap[0],4)} по J. На проверке разность первого и второго планов по J равна {num(md,3)} ± {num(hd,3)}. "+('Интервал включает ноль, поэтому уверенно выбрать между ними по этим пяти парам нельзя.' if abs(md)<=hd else 'Интервал не содержит нуля.'))
    h('Расчёт цикла по Уэбстеру')
    _,L,Y,sat,raw=webster_plan_cycle(details=True)
    p(f'Два интервала общего красного дают L = {num(L,0)} с. Из зазора 27, скорости 42 и шага 0,05 с оценили интервал насыщения как (⌈27 / (42 × 0,05)⌉ + 1) × 0,05 = 0,70 с. Поток насыщения одной полосы равен {num(sat,3)} машины в секунду.')
    p(f'Для каждой фазы взяли наибольшее отношение спроса на полосу к потоку насыщения. Сумма Y = {num(Y,4)}. Тогда C₀ = (1,5 × L + 5) / (1 − Y) = {num(raw)} с. Эта оценка ниже границы сетки 30 с. Формула не учитывает штраф за сближения и незавершённые поездки, а также взаимодействия при перестроении.')
    title('6. Четыре последовательные фазы')
    p('Каждый въезд по очереди получает зелёный для всех манёвров. Встречные потоки разделены во времени. После каждого зелёного все сигналы красные в течение 3 с. Для каждой настройки тест проверяет 4 000 моментов цикла и допускает не более одного открытого въезда.')
    h('Подбор по тому же критерию J')
    table([['Зелёный, с','Цикл, с','Среднее J','Среднее D, с']]+[[r['green_per_phase'],r['cycle'],num(r['J_mean']),num(r['D_mean'])] for r in phase])
    h('Интервалы выбранного цикла, с')
    table([['Въезд','Зелёный','Общий красный']]+[[s,f'{i*(g+3)}–{i*(g+3)+g}',f'{i*(g+3)+g}–{(i+1)*(g+3)}'] for i,s in enumerate(['Север','Восток','Юг','Запад'])])
    h('Проверка на одинаковых потоках')
    table([['Показатель','Две фазы','Четыре фазы']]+[[label,interval(two_v,k,d),interval(four_v,k,d)] for label,k,d in [('D, с','D',2),('Максимум на въезде, машин','max_queue',1),('Сближения на машину','K',3),('Критерий J','J',2)]],[215,145,145])
    p('Порядок сигналов исключает одновременное разрешение пересекающихся направлений. В методичке правила применения светофоров отнесены к ГОСТ Р 52289-2019. Модель не проверяет все требования стандарта.')
    p('Последовательное открытие въездов сократило число сближений, но увеличило время ожидания. По критерию J предпочтительна двухфазная схема. Проверка сигналов в модели не заменяет проектную проверку дорожного объекта.')
    title('7. Пик и адаптивное управление')
    p(f'Для пяти пар с SEED 200–204 увеличили интенсивность на южном въезде в 1,5 раза с 1 200 до 2 100 с. Горизонт 3 600 с оставляет 25 минут на восстановление. В каждой паре модель сверяет все прибытия и манёвры. Фиксированный план {plan(sel)} с выбрали до этого опыта.')
    image('task6/queues.png')
    p('Адаптивный контроллер чередует NS и EW. После 8 с зелёного он проверяет наличие машин на последних 90 единицах подхода к стоп-линии открытой оси. Пока есть спрос, зелёный продолжается до 24 с. Между направлениями горит общий красный 3 с.')
    table([['Режим','Ожидание, маш·с','Макс. очередь, машин','Возврат, с','Вернулись']]+[[label,estimate(r,'cumulative_delay',0),estimate(r,'max_queue',1),num(r['recovery'],1) if r['recovery'] else 'нет',r['recovered']+'/5'] for label,r in zip(['Фиксированный','Адаптивный'],peak)],[100,118,109,83,95])
    p('Максимум общей очереди измеряем по шагам после прогрева. Время возврата отсчитываем от конца пика до начала 60 с подряд, когда средняя суммарная очередь за последние 120 с не превышает 110% среднего за 300 с до пика. Среднее время указано только для восстановившихся прогонов.')
    trials = read('task6/runs.csv')
    def paired_peak(k):
        diffs = [float(b[k])-float(a[k]) for a,b in zip(trials[::2],trials[1::2]) if a[k] and b[k]]
        m,_,h = ci95(diffs)
        return f'{num(m,0)} ± {num(h,0)}'
    p(f"При адаптации ожидание изменилось на {num(peak_change,1)}% ({paired_peak('cumulative_delay')} маш·с). Средний максимум вырос на {num(delta(*peak,'max_queue'),1)}%. Для максимума и времени возврата ({paired_peak('recovery')} с) интервалы парной разности включают ноль. Шкала южного въезда расширена.")
    title('8. Проверка расширений модели')
    p('Для каждого расширения отдельно повторили проверку базового плана и трёх лидеров на тех же SEED 100–104. Во всех столбцах приведены средние значения J. Сопоставляем планы внутри каждого сценария.')
    def score(r,k):
        return float(next(x['J'] for x in bonus if x['plan']==r['cycle']+'/'+r['ns'] and x['bonus']==k and x['modified']=='1'))
    table([['План, с','Исходный J','Уступка слева','Конфликт по времени']]+[[plan(r),num(r['J']),num(score(r,'B1')),num(score(r,'B3'))] for r in summary],[90,112,135,168])
    h('Б1. Уступка при левом повороте')
    p('Левоповоротная машина учитывает прямой и правоповоротный встречный транспорт у общей точки маршрутов с временным запасом 1 с. Ожидание при таком правиле может блокировать другие манёвры на подходе.')
    h('Б3. Сравнение времени проезда общей точки')
    p('Сближением считаем разницу расчётного времени прохода общей точки не более 1 с. Меняется только счётчик. Проверка подтверждает совпадение D, P95 и U для соответствующих прогонов.')
    p('Минимум среднего J в исходной модели получил план '+plan(min(summary,key=lambda x:float(x['J'])))+' с, при уступке '+plan(min(summary,key=lambda x:score(x,'B1')))+' с, при временном критерии '+plan(min(summary,key=lambda x:score(x,'B3')))+' с.')
    title('9. Выводы и ограничения')
    p(f"При спросе ×1,10 на первичной сетке выбрали план {plan(sel)} с. На независимой серии D составила {estimate(sel,'D')} с против {estimate(base,'D')} с у исходного плана. Сравнение охватывает конкретные настройки с общей геометрией и фиксированным шагом.")
    p('Две обучающие реализации на точку не позволяют гарантировать глобальный минимум. Для более точного выбора стоит расширить серию у близких кандидатов. Максимальная очередь по отдельным въездам и максимум суммы очередей могут приходиться на разные моменты.')
    p('В базовой физике машины мгновенно меняют скорость, а модель упрощает смену полос и взаимодействие встречных машин. Число сближений нельзя интерпретировать как число аварий или переносить на реальный перекрёсток.')
    h('10. Распределение работы')
    with open('team.csv',encoding='utf-8-sig') as f:
        team=list(csv.reader(f))
    table(team,[132,120,253])
    p('Таблица отражает предложенное распределение задач между шестью участниками.')
    h('Материалы')
    p('Методические указания «Перекрёсток», разделы 3–7 и 9–12. Для расчёта по Уэбстеру использована формула раздела 6.4. Команды воспроизведения таблиц и графиков приведены в README.md.')
    report.finish()
    section=Path('final_report.md').read_text(encoding='utf-8').split('# 7. ')[1].split('# 8. ')[0]
    Path('Task6/README6.md').write_text('# Задание 6. '+section.replace('](results/','](../results/')+
        '\n## Запуск из корня проекта\n\n`python -m Task6.task6 --workers 4`\n\n'
        'В results/revised/task6 находятся by_seed.csv (ряды по прогонам), queues.csv (средние), '
        'runs.csv (показатели), summary.csv (сводка) и queues.png (график).\n',encoding='utf-8')

if __name__=='__main__':
    main()
