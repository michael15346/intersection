"""Webster's optimal traffic signal timing model"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

import scenario
from batch_runs import DT
from Task4.objective import (
    CYCLE_BOUNDS,
    DEMAND_SCALE,
    MIN_GREEN,
)
from simulation import SIDES, TURNS, destination, validate_connections


@dataclass(frozen=True)
class DemandModel:
    demand_scale: float
    side_rates: dict[str, float]               # veh/s arriving per side
    turn_probs: dict[str, dict[str, float]]    # P(turn | side)
    lane_rates: dict[tuple[str, int], float]   # veh/s per (side, lane)
    lane_turns: dict[tuple[str, int], tuple[str, ...]]


@dataclass(frozen=True)
class TrafficDynamics:
    saturation_flow: float          # veh/s per lane
    discharge_headway: float        # s/veh per lane
    lost_time: float                # L: total lost time per cycle, s
    clearance_per_phase: float      # intergreen/all-red per phase, s
    startup_lost_per_phase: float   # modeled start-up lost time per phase, s

def estimate_demand(
    demand_scale: float = DEMAND_SCALE,
    connections=None,
    n_samples: int = 50_000,
    sample_seed: int = 12345,
) -> DemandModel:
    """Estimate arrival rates, turn probabilities, and per-lane flows from scenario.py."""
    if demand_scale <= 0:
        raise ValueError("demand_scale must be positive")

    conns = validate_connections(
        scenario.INITIAL_CONNECTIONS if connections is None else connections
    )
    rng = random.Random(sample_seed)

    side_rates: dict[str, float] = {}
    turn_probs: dict[str, dict[str, float]] = {}
    lane_rates: dict[tuple[str, int], float] = {(s, lane): 0.0 for s in SIDES for lane in range(3)}
    lane_turn_sets: dict[tuple[str, int], set[str]] = {(s, lane): set() for s in SIDES for lane in range(3)}

    for side in SIDES:
        arrival_fn = scenario.ARRIVALS[side]
        # Simulation.step clamps every interarrival interval to >= 0.05 s.
        mean_interval = sum(
            max(0.05, float(arrival_fn(rng)) / demand_scale)
            for _ in range(n_samples)
        ) / n_samples
        side_rates[side] = 1.0 / mean_interval

        counts = {t: 0 for t in TURNS}
        for _ in range(n_samples):
            t = scenario.desired_turn(side, rng)
            if t not in TURNS:
                raise ValueError(f"Unexpected turn {t!r} from desired_turn")
            counts[t] += 1
        turn_probs[side] = {t: counts[t] / n_samples for t in TURNS}

        for turn in TURNS:
            prob = turn_probs[side][turn]
            if prob == 0.0:
                continue
            target = destination(side, turn)
            candidates = sorted({c[1] for c in conns if c[0] == side and c[2] == target})
            if not candidates:
                raise ValueError(f"No route connection in scenario for ({side}, {turn})")
            # choose_lane balances queue lengths across candidate lanes for a turn.
            per_lane_flow = (side_rates[side] * prob) / len(candidates)
            for lane in candidates:
                lane_rates[(side, lane)] += per_lane_flow
                lane_turn_sets[(side, lane)].add(turn)

    lane_turns = {k: tuple(sorted(v)) for k, v in lane_turn_sets.items()}
    return DemandModel(
        demand_scale=demand_scale,
        side_rates=side_rates,
        turn_probs=turn_probs,
        lane_rates=lane_rates,
        lane_turns=lane_turns,
    )

def model_traffic_dynamics(
    clearance: float | None = None,
    startup_lost_per_phase: float = 0.0,
    speed: float | None = None,
    min_gap: float | None = None,
    dt: float = DT,
) -> TrafficDynamics:
    """Model saturation flow s and cycle lost time L from simulator physics."""
    spd = scenario.SPEED if speed is None else speed
    gap = scenario.MIN_GAP if min_gap is None else min_gap
    clr = scenario.CLEARANCE if clearance is None else clearance
    if clr < 0 or startup_lost_per_phase < 0:
        raise ValueError("clearance and startup_lost_per_phase must be non-negative")

    # +1 step accounts for descending-s update order in Simulation.step(dt).
    n_steps = math.ceil(gap / (spd * dt) - 1e-12) + 1
    headway = n_steps * dt
    sat_flow = 1.0 / headway
    # Two phases (N/S and E/W), each incurring clearance + any start-up lost time.
    lost_time = 2.0 * (clr + startup_lost_per_phase)
    return TrafficDynamics(
        saturation_flow=sat_flow,
        discharge_headway=headway,
        lost_time=lost_time,
        clearance_per_phase=clr,
        startup_lost_per_phase=startup_lost_per_phase,
    )


def _lane_always_green(side: str, turns: tuple[str, ...], cycle_check: float) -> bool:
    """True if every turn on (side, lane) has an always-on EXTRA_SECTIONS override."""
    if not turns or not scenario.EXTRA_SECTIONS:
        return False
    probes = [i * (cycle_check / 60.0) for i in range(60)]
    for turn in turns:
        extra = scenario.EXTRA_SECTIONS.get((side, turn))
        if extra is None or not all(bool(extra(t)) for t in probes):
            return False
    return True


def webster_plan_cycle(
    demand_scale: float = DEMAND_SCALE,
    startup_lost_per_phase: float = 0.0,
    clearance: float | None = None,
    connections=None,
    cycle_bounds: tuple[int, int] = CYCLE_BOUNDS,
    min_green: int = MIN_GREEN,
    details: bool = False,
):
    """Compute Webster's optimal cycle C_0 = (1.5 L + 5) / (1 - Y) and green splits."""
    demand = estimate_demand(demand_scale=demand_scale, connections=connections)
    dynamics = model_traffic_dynamics(
        clearance=clearance,
        startup_lost_per_phase=startup_lost_per_phase,
    )
    s = dynamics.saturation_flow
    L = dynamics.lost_time

    lane_ratios = {
        key: flow / s
        for key, flow in demand.lane_rates.items()
    }

    ns_candidates = [
        (key, lane_ratios[key])
        for key in lane_ratios
        if key[0] in ("N", "S")
        and demand.lane_rates[key] > 0
        and not _lane_always_green(key[0], demand.lane_turns[key], float(scenario.CYCLE))
    ]
    ew_candidates = [
        (key, lane_ratios[key])
        for key in lane_ratios
        if key[0] in ("E", "W")
        and demand.lane_rates[key] > 0
        and not _lane_always_green(key[0], demand.lane_turns[key], float(scenario.CYCLE))
    ]

    critical_ns, y_ns = max(ns_candidates, key=lambda kv: kv[1]) if ns_candidates else (None, 0.0)
    critical_ew, y_ew = max(ew_candidates, key=lambda kv: kv[1]) if ew_candidates else (None, 0.0)
    Y = y_ns + y_ew

    lo_c, hi_c = cycle_bounds
    min_feasible_cycle = 2 * round(dynamics.clearance_per_phase) + 2 * min_green

    oversaturated = Y >= 1.0
    if oversaturated:
        target_cycle = hi_c
    else:
        raw_cycle = (1.5 * L + 5.0) / (1.0 - Y)
        rounded = round(raw_cycle)
        target_cycle = max(min_feasible_cycle, min(hi_c, rounded))

    return (target_cycle, L, Y, s, raw_cycle if not oversaturated else math.inf) if details else target_cycle