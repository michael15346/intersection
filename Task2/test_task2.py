import unittest
from batch_runs import make_config, run_one
from simulation import Simulation


class MetricsTest(unittest.TestCase):
    def test_hand_calculation(self):
        sim = Simulation(make_config(7))
        # Первые 0.05 с ждёт N, затем 0.05 с ждут N и E.
        sim.time = .10
        sim.queue_steps = [(.05,.05,dict(N=1,E=0,S=0,W=0)),
                           (.10,.05,dict(N=1,E=1,S=0,W=0))]
        m = sim.detailed_metrics(0,.1)
        self.assertAlmostEqual(m['cumulative_delay'],.15)
        self.assertAlmostEqual(m['avg_queue_by_side']['E'],.5)
        self.assertAlmostEqual(sim.detailed_metrics(.05,.1)['cumulative_delay'],.1)
        self.assertEqual(m['max_queue'],2)

    def test_step_counter(self):
        sim = Simulation(make_config(7,demand_scale=1.1))
        for _ in range(400):
            sim.step()
        before = sim.cumulative_delay
        for _ in range(800):
            sim.step()
        m = sim.detailed_metrics(20,60)
        self.assertGreater(m['cumulative_delay'],0)
        self.assertEqual(len(sim.queue_samples),60)
        for (t,q), snapshot in zip(sim.queue_samples,sim.history):
            self.assertEqual(sum(q.values()),snapshot["queue"])
        self.assertAlmostEqual(m['cumulative_delay'],sim.cumulative_delay-before)
        self.assertAlmostEqual(sum(m['cumulative_delay_by_side'].values()),m['cumulative_delay'])
        self.assertEqual(m['completed'],sum(20<t<=60 for t in sim.finish_times))

    def test_window(self):
        row = run_one(7,120,60,demand_scale=1.1)
        self.assertEqual(row['remaining'],row['initial_stock']+row['generated']-row['completed'])
        self.assertEqual(row['flow_completed_per_hour'],60*row['completed'])
        sim = Simulation(make_config(7,demand_scale=1.1))
        for _ in range(1200):
            sim.step()
        c,g = sim.conflicts,sim.generated
        for _ in range(1200):
            sim.step()
        self.assertEqual(row['conflicts'],sim.conflicts-c)
        self.assertEqual(row['generated'],sim.generated-g)


if __name__ == '__main__':
    unittest.main()
