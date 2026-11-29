"""Интеграционные тесты Task 5 и бонусов Б1–Б3."""
import unittest
from batch_runs import make_config
from simulation import Car, Route, Simulation, route_intersections

class IntegrationTests(unittest.TestCase):
    def test_four_phase_signal_never_opens_two_approaches(self):
        from Task5.task5_experiment import four_phase_green, assert_four_phase_safety
        assert_four_phase_safety(8)
        green, _ = four_phase_green(8)
        for t in [i*0.05 for i in range(5000)]:
            self.assertLessEqual(sum(green(s,1,"straight",t) for s in "NESW"),1)

    def test_two_and_four_phase_use_identical_demand_streams(self):
        from Task5.task5_experiment import make_four_phase_config
        cfg_two=make_config(77,ns_green=14,cycle=30,demand_scale=1.10)
        cfg_four=make_four_phase_config(77,8)
        two=Simulation(cfg_two,cfg_two.INITIAL_CONNECTIONS)
        four=Simulation(cfg_four,cfg_four.INITIAL_CONNECTIONS)
        for _ in range(round(300/0.05)):
            two.step(0.05);four.step(0.05)
        self.assertEqual(two.demand_events,four.demand_events)

    def test_b1_yield_is_applied_inside_step(self):
        cfg=make_config(11,ns_green=14,cycle=30,demand_scale=1.10)
        cfg.PROTECTED_LEFT_YIELD=True
        cfg.green=lambda side,lane,turn,t: True
        sim=Simulation(cfg,cfg.INITIAL_CONNECTIONS)
        left=Car(1,"N","left",0,lane=0,chosen=True,stage="approach",s=364.0,speed=42.0,
                 route=sim.routes[("N",0,"E",0)])
        opposing=Car(2,"S","straight",0,lane=1,chosen=True,stage="crossing",s=0,speed=42.0,
                     route=sim.routes[("S",1,"N",1)])
        sim.cars=[left,opposing]
        sim.step(0.05)
        self.assertEqual(left.stage,"approach")
        self.assertEqual(left.s,364.0)

    def test_b2_acceleration_is_applied_inside_step(self):
        cfg=make_config(12,ns_green=14,cycle=30,demand_scale=1.10)
        cfg.ACCELERATION_MODE=True;cfg.MAX_ACCELERATION=3.0
        cfg.green=lambda side,lane,turn,t: True
        sim=Simulation(cfg,cfg.INITIAL_CONNECTIONS)
        car=Car(1,"N","straight",0,lane=1,chosen=True,stage="approach",s=0,speed=0)
        sim.cars=[car]
        sim.step(0.05)
        self.assertGreater(car.s,0)
        self.assertLess(car.speed,1.0)
        self.assertAlmostEqual(car.speed,0.15,places=6)

    def test_b3_temporal_conflict_counter_runs_inside_step(self):
        def make_pair(temporal):
            cfg=make_config(13,ns_green=14,cycle=30,demand_scale=1.10)
            cfg.TEMPORAL_CONFLICTS=temporal;cfg.AUDIT_TEMPORAL_CONFLICTS=True
            cfg.CONFLICT_TIME_WINDOW=1.0
            sim=Simulation(cfg,cfg.INITIAL_CONNECTIONS)
            ra=sim.routes[("N",0,"E",0)];rb=sim.routes[("S",1,"N",1)]
            da,db,_=route_intersections(ra,rb)[0]
            # Both vehicles will pass the common point in 20/42 seconds,
            # while their current centres are farther apart than 15 units.
            a=Car(1,"N","left",0,stage="crossing",s=da-20,speed=42,route=ra)
            b=Car(2,"S","straight",0,stage="crossing",s=db-20,speed=42,route=rb)
            sim.cars=[a,b]
            sim.step(0.05)
            return sim
        legacy=make_pair(False)
        temporal=make_pair(True)
        self.assertEqual(legacy.conflicts,0)
        self.assertGreaterEqual(legacy.temporal_conflicts,1)
        self.assertEqual(temporal.conflicts,temporal.temporal_conflicts)
        self.assertGreaterEqual(temporal.conflicts,1)

    def test_temporal_metric_uses_common_geometric_point(self):
        ra=Route(["N",0,"E",0]);rb=Route(["S",1,"N",1])
        intersections=route_intersections(ra,rb)
        self.assertTrue(intersections)
        da,db,_=intersections[0]
        self.assertAlmostEqual(da/42.0,db/24.05,delta=0.1)

if __name__=="__main__": unittest.main(verbosity=2)
