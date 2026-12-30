import unittest
from simulation import Simulation, STOP, Car
from batch_runs import make_config
from Task6.task6 import Adaptive, recovery


class PeakTest(unittest.TestCase):
    def test_intensity_boundaries(self):
        cfg = make_config(7)
        cfg.ARRIVALS = {s: lambda rng: 4 for s in 'NESW'}
        cfg.PEAK = ('S',2,6,1.5)
        sim = Simulation(cfg)
        for _ in range(220):
            sim.step()
        self.assertEqual(sim.arrival_times['N'][:2], [4,8])
        self.assertAlmostEqual(sim.arrival_times['S'][0],2+2/1.5)
        self.assertAlmostEqual(sim.arrival_times['S'][1],6)
        self.assertAlmostEqual(sim.arrival_times['S'][2],10)

    def test_min_max_and_red(self):
        a = Adaptive()
        cars = [Car(1,'S','straight',0,s=STOP)]
        for i in range(660):
            t = i/20
            a.update(t,cars)
            opened = ''.join(s for s in 'NESW' if a.green(s,1,'straight',t))
            self.assertEqual(opened,'NS' if t<24 else '' if t<27 else 'EW')
        a.update(35, [])
        self.assertTrue(a.red)

    def test_recovery(self):
        self.assertEqual(recovery([3]*3600),0)
        self.assertIsNone(recovery([1]*1200+[10]*2400))
