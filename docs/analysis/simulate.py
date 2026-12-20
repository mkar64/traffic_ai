"""
Traffic simulation of the intersection, used to compare signal algorithms.

Model (values from the Highway Capacity Manual, see REPORT.md):
  * 4 lanes: BR, TL (pair A) and BL, TR (pair B). Pairs never move together.
  * Arrivals: random (Bernoulli each second, close to Poisson), lam veh/s per lane.
  * Discharge: on green, the first car leaves after START_LOST = 2 s,
    then one car every HEADWAY = 2 s per lane (saturation flow 1800 veh/h/lane).
  * Change interval: YELLOW = 3 s then ALL_RED = 2 s. Nobody moves in them.
  * Time step 1 s.

Run:  python simulate.py            (prints the tables used in REPORT.md)
"""

import json
import math
import random
import statistics
import sys
from collections import deque
from pathlib import Path

LANES = ["BR", "TL", "BL", "TR"]
PAIRS = {"A": ["BR", "TL"], "B": ["BL", "TR"]}
OTHER = {"A": "B", "B": "A"}

HEADWAY = 2          # s per car  -> 1800 veh/h/lane
START_LOST = 2       # s
YELLOW = 3
ALL_RED = 2
MIN_GREEN = 5
LOST_PER_PHASE = START_LOST + YELLOW + ALL_RED   # 7 s with no car moving
SAT_FLOW = 3600 / HEADWAY                        # 1800 veh/h/lane

WARMUP = 600         # s, not measured
DURATION = 3600      # s, measured
STORAGE = 20         # cars a lane can hold before it blocks the street behind


# ======================================================================
# Controllers. Each one sees what a camera would see: queues, waits.
# ======================================================================
class View:
    """What the controller is allowed to know at a decision."""
    def __init__(self, sim):
        self.q = {r: len(sim.queue[r]) for r in LANES}
        self.pair = sim.pair
        self.tau = sim.tau
        self.wait = dict(sim.wait)
        self.rate = dict(sim.rate_est)          # estimated arrivals veh/s per lane

    def Q(self, p):
        return sum(self.q[r] for r in PAIRS[p])

    def M(self, p):
        return max(self.q[r] for r in PAIRS[p])


class FixedWebster:
    """Fixed-time plan from Webster's formula, with the TRUE average demand
    (the best a fixed plan can do)."""
    name = "Fixed-time (Webster)"

    def __init__(self, lam):
        y = {p: max(lam[r] for r in PAIRS[p]) * HEADWAY for p in PAIRS}
        Y = y["A"] + y["B"]
        L = 2 * LOST_PER_PHASE
        C = 120 if Y >= 0.95 else min(120, max(30, (1.5 * L + 5) / (1 - Y)))
        share = {p: (y[p] / Y if Y > 0 else 0.5) for p in PAIRS}
        self.green = {p: max(MIN_GREEN, (C - L) * share[p] + START_LOST) for p in PAIRS}

    def start_green(self, v):
        pass

    def on_arrival(self, v):
        pass

    def should_switch(self, v):
        return v.tau >= self.green[v.pair]

    def next_pair(self, v, last):
        return OTHER[last]


class Actuated:
    """Classic actuated control: extend green while cars keep coming,
    max green 40 s, take turns, rest in green if the other side is empty."""
    name = "Actuated (classic)"

    def start_green(self, v):
        pass

    def on_arrival(self, v):
        pass

    def should_switch(self, v):
        other = OTHER[v.pair]
        if v.Q(other) == 0:
            return False
        if v.tau < MIN_GREEN:
            return False
        return v.Q(v.pair) == 0 or v.tau >= 40

    def next_pair(self, v, last):
        return OTHER[last] if v.Q(OTHER[last]) > 0 or v.Q(last) == 0 else last


class CountBased:
    """The current algorithm in web_server.py (rules R1-R7)."""
    name = "Current (count-based)"

    def __init__(self, gmax=40, wmax=60, margin=2):
        self.gmax, self.wmax, self.margin = gmax, wmax, margin
        self.T = 0
        self.forced = None

    def start_green(self, v):
        self.T = min(self.gmax, max(MIN_GREEN, START_LOST + HEADWAY * v.M(v.pair)))

    def on_arrival(self, v):          # cars added to the green pair extend T
        need = min(self.gmax, HEADWAY * v.M(v.pair))
        self.T = max(self.T, v.tau + need)

    def should_switch(self, v):
        p, o = v.pair, OTHER[v.pair]
        if v.Q(o) == 0 or v.tau < MIN_GREEN:
            return False
        if v.Q(p) == 0:
            return True
        if v.wait[o] >= self.wmax:
            self.forced = o
            return True
        if v.tau < self.T:
            return False
        return v.Q(o) >= v.Q(p) + self.margin

    def next_pair(self, v, last):
        if self.forced and v.Q(self.forced) > 0:
            nxt = self.forced
        elif v.Q("A") != v.Q("B"):
            nxt = "A" if v.Q("A") > v.Q("B") else "B"
        else:
            nxt = OTHER[last]
        self.forced = None
        return nxt


class MaxPressure:
    """Max-pressure (Varaiya 2013) for one intersection: every slot of 10 s,
    give green to the pair with the largest queue pressure."""
    name = "Max-pressure (10 s slots)"
    SLOT = 10

    def start_green(self, v):
        pass

    def on_arrival(self, v):
        pass

    def pressure(self, v, p):
        return sum(v.q[r] for r in PAIRS[p])

    def should_switch(self, v):
        if v.tau < self.SLOT or v.tau % self.SLOT:
            return False
        return self.pressure(v, OTHER[v.pair]) > self.pressure(v, v.pair)

    def next_pair(self, v, last):
        return "A" if self.pressure(v, "A") >= self.pressure(v, "B") else "B"


class Final(CountBased):
    """The final algorithm chosen from these tests (REPORT.md, section 5):
    serve a pair until it is empty, give the next green to the pair with
    more cars, and never let cars wait more than 120 s on red."""
    name = "Final (serve-until-empty, wait <= 120 s)"

    def __init__(self):
        super().__init__(gmax=40, wmax=120, margin=2)


class AdaptiveWebster:
    """A candidate that was tested and NOT chosen (REPORT.md, section 4).

    1. Estimate the arrival rate of each lane (moving average of what the
       camera sees arriving).
    2. From those rates, Webster gives the best cycle C* and each pair's
       fair share of green: G_max(p) = (C* - L) * y_p / Y + START_LOST.
    3. Green ends early when its lanes are empty (gap-out).
    4. Green may run past its share only while its critical queue is
       clearly bigger, and nobody has waited W_MAX.
    """
    name = "Adaptive Webster (tested)"

    def __init__(self, wmax=90, cmax=120):
        self.wmax, self.cmax = wmax, cmax
        self.gmax = {"A": 40, "B": 40}

    def plan(self, v):
        y = {p: max(v.rate[r] for r in PAIRS[p]) * HEADWAY for p in PAIRS}
        Y = y["A"] + y["B"]
        L = 2 * LOST_PER_PHASE
        if Y >= 0.92:
            C = self.cmax
        else:
            C = min(self.cmax, max(30, (1.5 * L + 5) / (1 - Y)))
        for p in PAIRS:
            share = y[p] / Y if Y > 0 else 0.5
            self.gmax[p] = max(MIN_GREEN + 5, (C - L) * share + START_LOST)

    def start_green(self, v):
        self.plan(v)

    def on_arrival(self, v):
        pass

    def should_switch(self, v):
        p, o = v.pair, OTHER[v.pair]
        if v.Q(o) == 0 or v.tau < MIN_GREEN:
            return False
        if v.Q(p) == 0:                                  # gap-out: green side empty
            return True
        if v.wait[o] >= self.wmax:                       # nobody waits forever
            return True
        if v.tau < self.gmax[p]:                         # inside its fair share
            return False
        # past its share: keep green only while clearly busier
        return v.M(o) * HEADWAY + START_LOST >= 0.5 * v.M(p) * HEADWAY

    def next_pair(self, v, last):
        def pr(p):
            return v.M(p) * (1 + v.wait[p] / 60)
        o = OTHER[last]
        if v.Q(o) == 0:
            return last
        if v.Q(last) == 0:
            return o
        return o if pr(o) >= pr(last) else last


# ======================================================================
# The simulator
# ======================================================================
class Sim:
    def __init__(self, ctrl, demand, seed):
        self.ctrl = ctrl
        self.demand = demand                 # function t -> {lane: veh/s}
        self.rng = random.Random(seed)
        self.queue = {r: deque() for r in LANES}
        self.next_free = {r: 0 for r in LANES}
        self.phase, self.pair, self.tau = "R", "A", 0
        self.wait_start = {"A": None, "B": None}
        self.wait = {"A": 0, "B": 0}
        self.rate_est = {r: 0.05 for r in LANES}
        self.last_green = "B"
        # results
        self.delays = []
        self.max_q = 0
        self.t_spill = 0
        self.greens = 0
        self.failures = 0
        self.switches = 0

    def run(self):
        T_END = WARMUP + DURATION
        for t in range(T_END):
            measure = t >= WARMUP
            lam = self.demand(t)
            # 1. arrivals
            arrived_green = False
            for r in LANES:
                a = 1 if self.rng.random() < lam[r] else 0
                self.rate_est[r] += (a - self.rate_est[r]) / 300.0   # 5-minute moving average
                if a:
                    self.queue[r].append(t)
                    if self.phase == "G" and r in PAIRS[self.pair]:
                        arrived_green = True
            # 2. departures
            if self.phase == "G" and self.tau >= START_LOST:
                for r in PAIRS[self.pair]:
                    if self.queue[r] and t >= self.next_free[r]:
                        arr = self.queue[r].popleft()
                        self.next_free[r] = t + HEADWAY
                        if arr >= WARMUP:
                            self.delays.append(t - arr)
            # 3. waiting times
            for p in PAIRS:
                red = not (self.phase in "GY" and self.pair == p)
                if red and any(self.queue[r] for r in PAIRS[p]):
                    if self.wait_start[p] is None:
                        self.wait_start[p] = t
                    self.wait[p] = t - self.wait_start[p]
                else:
                    self.wait_start[p], self.wait[p] = None, 0
            # 4. phase logic
            if self.phase == "G":
                v = View(self)
                if arrived_green:
                    self.ctrl.on_arrival(v)
                if self.tau >= MIN_GREEN and self.ctrl.should_switch(v):
                    if measure:
                        self.greens += 1
                        if v.Q(self.pair) > 0:
                            self.failures += 1
                        self.switches += 1
                    self.phase, self.tau = "Y", 0
                    continue
            elif self.phase == "Y" and self.tau >= YELLOW:
                self.phase, self.tau = "R", 0
                continue
            elif self.phase == "R" and self.tau >= ALL_RED:
                v = View(self)
                self.last_green = self.pair
                self.pair = self.ctrl.next_pair(v, self.pair)
                self.phase, self.tau = "G", 0
                for r in PAIRS[self.pair]:
                    self.next_free[r] = t + START_LOST
                self.ctrl.start_green(View(self))
                continue
            # 5. measures
            if measure:
                ql = max(len(self.queue[r]) for r in LANES)
                self.max_q = max(self.max_q, ql)
                if ql > STORAGE:
                    self.t_spill += 1
            self.tau += 1

        # cars still waiting at the end count with the delay they have so far
        left = [T_END - a for r in LANES for a in self.queue[r] if a >= WARMUP]
        all_d = self.delays + left
        avg = statistics.fmean(all_d) if all_d else 0.0
        p95 = sorted(all_d)[int(0.95 * (len(all_d) - 1))] if all_d else 0
        end_q = max(len(self.queue[r]) for r in LANES)
        return {
            "avg_delay": avg,
            "p95_delay": p95,
            "max_queue": self.max_q,
            "end_queue": end_q,
            "spill_time": self.t_spill / DURATION,
            "fail_rate": self.failures / self.greens if self.greens else 0.0,
            "switches_per_h": self.switches,
        }


def los(d):
    for limit, grade in ((10, "A"), (20, "B"), (35, "C"), (55, "D"), (80, "E")):
        if d <= limit:
            return grade
    return "F"


def is_crisis(res):
    """Crisis = LOS F (average delay > 80 s, HCM) or a queue that keeps growing."""
    return res["avg_delay"] > 80 or res["end_queue"] > 2 * STORAGE


# ======================================================================
# Experiments
# ======================================================================
LEVELS = [50, 150, 300, 450, 600, 750, 900]     # veh/h per lane


def steady(va, vb, split=1.0):
    """va, vb veh/h on the busier lane of each pair; the other lane gets split x that."""
    lam = {"BR": va / 3600, "TL": va * split / 3600, "BL": vb / 3600, "TR": vb * split / 3600}
    return lambda t: lam, lam


def make_ctrls(lam):
    return [FixedWebster(lam), Actuated(), MaxPressure(), AdaptiveWebster(),
            CountBased(), Final()]


def grid(seeds=3, split=1.0, only=None):
    out = []
    for va in LEVELS:
        for vb in LEVELS:
            fn, lam = steady(va, vb, split)
            for i, ctrl_proto in enumerate(make_ctrls(lam)):
                if only is not None and i not in only:
                    continue
                runs = []
                for s in range(seeds):
                    ctrl = make_ctrls(lam)[i]
                    runs.append(Sim(ctrl, fn, seed=1000 * s + va + 7 * vb).run())
                agg = {k: statistics.fmean(r[k] for r in runs) for k in runs[0]}
                agg["crisis"] = statistics.fmean(1.0 if is_crisis(r) else 0.0 for r in runs)
                out.append({"va": va, "vb": vb, "algo": ctrl_proto.name, **agg})
    return out


def scenario_runs(seeds=5):
    """Time-varying situations that cause real jams."""
    def peak(t):          # rush hour: demand rises to 1.6x then falls
        f = 1 + 0.6 * math.exp(-((t - 2400) / 900) ** 2)
        return {"BR": 500 * f / 3600, "TL": 350 * f / 3600, "BL": 400 * f / 3600, "TR": 250 * f / 3600}

    def surge(t):         # a burst on pair B (match ends, accident on a parallel road)
        b = 900 if 1800 <= t < 2400 else 250
        return {"BR": 350 / 3600, "TL": 300 / 3600, "BL": b / 3600, "TR": b * 0.8 / 3600}

    def unbalanced(t):    # one lane of a pair is much busier than its partner
        return {"BR": 700 / 3600, "TL": 100 / 3600, "BL": 300 / 3600, "TR": 300 / 3600}

    def light(t):
        return {r: 80 / 3600 for r in LANES}

    scen = {"Rush hour": peak, "Sudden surge on B": surge,
            "Unbalanced lanes": unbalanced, "Light night traffic": light}
    out = []
    for name, fn in scen.items():
        avg_lam = {r: statistics.fmean(fn(t)[r] for t in range(WARMUP, WARMUP + DURATION)) for r in LANES}
        for i, proto in enumerate(make_ctrls(avg_lam)):
            runs = [Sim(make_ctrls(avg_lam)[i], fn, seed=s).run() for s in range(seeds)]
            agg = {k: statistics.fmean(r[k] for r in runs) for k in runs[0]}
            agg["crisis"] = statistics.fmean(1.0 if is_crisis(r) else 0.0 for r in runs)
            out.append({"scenario": name, "algo": proto.name, **agg})
    return out


def poisson_cycle_failure(lam_h, green_eff, cycle):
    """P(arrivals in one cycle > cars the green can serve), arrivals Poisson."""
    mu = lam_h / 3600 * cycle
    cap = int(green_eff // HEADWAY)
    p, term = 0.0, math.exp(-mu)
    for k in range(cap + 1):
        p += term
        term *= mu / (k + 1)
    return max(0.0, 1 - p)


def summarize(rows, key="algo"):
    algos = []
    for r in rows:
        if r[key] not in algos:
            algos.append(r[key])
    table = []
    for a in algos:
        rs = [r for r in rows if r[key] == a]
        table.append({
            "algo": a,
            "crisis": statistics.fmean(r["crisis"] for r in rs),
            "avg_delay": statistics.fmean(min(r["avg_delay"], 600) for r in rs),
            "spill": statistics.fmean(r["spill_time"] for r in rs),
            "fail": statistics.fmean(r["fail_rate"] for r in rs),
            "switches": statistics.fmean(r["switches_per_h"] for r in rs),
        })
    return table


def main():
    out_dir = Path(__file__).parent
    print("Running the demand grid (7 x 7 demand levels, 5 algorithms) ...", flush=True)
    rows = grid(seeds=int(sys.argv[1]) if len(sys.argv) > 1 else 3)
    print("Running time-varying scenarios ...", flush=True)
    scen = scenario_runs()
    (out_dir / "results.json").write_text(json.dumps({"grid": rows, "scenarios": scen}, indent=1))

    print("\n== Whole grid (all 49 demand combinations) ==")
    for s in summarize(rows):
        print(f"{s['algo']:<42} crisis {s['crisis']*100:5.1f}%  delay {s['avg_delay']:6.1f}s  "
              f"spill {s['spill']*100:5.1f}%  fail {s['fail']*100:5.1f}%  switches/h {s['switches']:5.0f}")

    # crisis probability by flow ratio Y = (va + vb) / saturation flow
    bands = [(0, 0.5), (0.5, 0.7), (0.7, 0.8), (0.8, 0.88), (0.88, 1.0), (1.0, 9)]
    print("\n== Crisis probability by flow ratio Y = (va+vb)/1800 ==")
    algos = list(dict.fromkeys(r["algo"] for r in rows))
    head = "".join(f"{lo:.2f}-{hi if hi < 9 else 'up':<5}" for lo, hi in bands)
    print(f"{'':<42} {head}")
    for a in algos:
        cells = []
        for lo, hi in bands:
            rs = [r for r in rows if r["algo"] == a and lo <= (r["va"] + r["vb"]) / SAT_FLOW < hi]
            cells.append(f"{statistics.fmean(r['crisis'] for r in rs)*100:5.0f}%    " if rs else "   -      ")
        print(f"{a:<42} {''.join(cells)}")
    print("cells per band:", [sum(1 for r in rows if r['algo'] == algos[0] and lo <= (r['va'] + r['vb']) / SAT_FLOW < hi) for lo, hi in bands])

    print("\n== Average delay (s) by flow ratio ==")
    for a in algos:
        cells = []
        for lo, hi in bands:
            rs = [r for r in rows if r["algo"] == a and lo <= (r["va"] + r["vb"]) / SAT_FLOW < hi]
            cells.append(f"{statistics.fmean(min(r['avg_delay'], 600) for r in rs):6.0f}    " if rs else "   -      ")
        print(f"{a:<42} {''.join(cells)}")

    print("\n== LOS of the final algorithm for every demand pair (rows: pair A veh/h, cols: pair B) ==")
    fin = {(r["va"], r["vb"]): r for r in rows if r["algo"].startswith("Final")}
    print("      " + "".join(f"{v:>6}" for v in LEVELS))
    for va in LEVELS:
        print(f"{va:>6}" + "".join(f"{los(fin[(va, vb)]['avg_delay']):>6}" for vb in LEVELS))

    print("\n== Poisson cycle-failure probability, fixed Webster plan, equal demand on both pairs ==")
    for v in (150, 300, 450, 600, 700, 780):
        lam = {r: v / 3600 for r in LANES}
        fw = FixedWebster(lam)
        C = sum(fw.green.values()) + 2 * (YELLOW + ALL_RED)
        g_eff = fw.green["A"] - START_LOST
        print(f"  {v:>4} veh/h/lane: cycle {C:5.0f} s, green {fw.green['A']:4.0f} s, "
              f"P(failure) = {poisson_cycle_failure(v, g_eff, C)*100:5.1f}%")
    print("\n== Scenarios ==")
    for r in scen:
        print(f"{r['scenario']:<20} {r['algo']:<40} delay {r['avg_delay']:6.1f}s ({los(r['avg_delay'])})  "
              f"p95 {r['p95_delay']:5.0f}s  maxQ {r['max_queue']:4.0f}  crisis {r['crisis']*100:4.0f}%")


if __name__ == "__main__":
    main()
