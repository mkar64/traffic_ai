#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
مسار سيستم — نظام الإشارة المرورية الذكية التكيفية
Masar Smart Traffic Controller — Single Intersection MVP

الوصف:
هذا السكربت هو العقل المدبر لإدارة التقاطع الرباعي التكيفي في الوقت الفعلي:
1. يستقبل الفيديو من كاميرا علوية (USB / ESP-CAM / ملف فيديو) في خيط منفصل (آخر إطار فقط، بلا تأخير).
2. يقسّم التقاطع إلى 4 مناطق حسب إشاراتها (BR / TL / BL / TR) من config/zone_config.json،
   ولكل منطقة اسم تختاره أنت في "labels" (مثل: أسفل يمين).
3. يشغّل نموذج YOLO (NCNN) مرة واحدة على الإطار ويعدّ السيارات في كل منطقة (مع تنعيم العدّ).
4. ينفذ الخوارزمية التكيفية (القواعد R1–R7، الشرح الرياضي في docs/ALGORITHM.md).
5. يرسل الأضواء للأردوينو عبر Serial (--serial) بالأمر "L GGRR".
6. يعرض لوحة ويب حية (--web) فيها بث الكاميرا والإشارات وسبب كل قرار، مع وضع يدوي احتياطي.

الإشارات (نفس ترتيب الأردوينو):
  BR أسفل يمين (أرجل 13-12-11)  |  TL أعلى يسار (7-6-5)    ← الزوج A
  BL أسفل يسار (4-3-2)          |  TR أعلى يمين (10-9-8)   ← الزوج B

أمثلة:
  python traffic_controller.py --video samples/test_intersection.mp4 --web --demo
  python traffic_controller.py --camera 0 --serial auto --web --demo
"""

import os
import sys
import time
import json
import random
import statistics
import threading
import argparse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import cv2
from ultralytics import YOLO

# =====================================================================
# الإعدادات العامة وثوابت الخوارزمية (Algorithm Constants)
# =====================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_PAGE = os.path.join(BASE_DIR, "web", "live.html")
ZONE_CONFIG = os.path.join(BASE_DIR, "config", "zone_config.json")
DEFAULT_MODEL = "models/masar_visdrone_best_ncnn_model"

IMGSZ = 512   # أبعاد الاستدلال: النموذج مدرّب ومُصدّر على 512 (أكبر من هيك ما بيفيد)
CONF  = 0.5   # أقل ثقة لنعتبرها سيارة. سيارات المجسّم بتطلع 0.8–0.95، فـ 0.5 بترفض الأشياء الشبيهة (راس، إيد...)

# قائمة الأصناف الاحتياطية في حال تعذر قراءة أسماء الأصناف من النموذج مباشرة
TARGET_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}

# الإشارات بترتيب الأردوينو في الأمر "L abcd"، وكل زوج يأخذ الأخضر معاً
ROADS = ["BR", "TL", "BL", "TR"]
PAIRS = {"A": ["BR", "TL"], "B": ["BL", "TR"]}
OTHER = {"A": "B", "B": "A"}
ROAD_INFO = {
    "BR": {"dir": "northbound", "pins": "13 / 12 / 11", "pair": "A"},
    "TL": {"dir": "southbound", "pins": "7 / 6 / 5", "pair": "A"},
    "BL": {"dir": "eastbound", "pins": "4 / 3 / 2", "pair": "B"},
    "TR": {"dir": "westbound", "pins": "10 / 9 / 8", "pair": "B"},
}
DEFAULT_LABELS = {"BR": "أسفل يمين", "TL": "أعلى يسار", "BL": "أسفل يسار", "TR": "أعلى يمين"}
# مفاتيح ملفات الإعدادات القديمة (N/S/E/W) → مفاتيح الإشارات
OLD_KEYS = {"S": "BR", "N": "TL", "W": "BL", "E": "TR"}

# أوقات حقيقية (مختارة بالمحاكاة في docs/REPORT.md)
NORMAL_SETTINGS = {
    "min_green": 5.0,     # أقل مدة للأخضر
    "max_green": 40.0,    # أطول وقت لتمرير السيارات التي كانت تنتظر
    "decide_every": 1.0,  # كل كم ثانية تقرر الخوارزمية
    "margin": 2.0,        # كم سيارة زيادة يحتاج الطرف الأحمر ليأخذ الأخضر
    "jam": 4.0,           # طريق فيه هالعدد أو أكثر = مزدحم (المجسّم صغير، فـ 4 سيارات ازدحام)
    "max_wait": 120.0,    # أطول انتظار على الأحمر لطريق فيه سيارات
    "yellow": 3.0,
    "all_red": 2.0,
    "headway": 2.0,       # ثواني بين سيارة والتي بعدها
    "start_lost": 2.0,    # وقت انطلاق أول سيارة
}
# أوقات العرض أمام الحكام (--demo): نفس القواعد، لكن التبديل يُرى خلال ثوانٍ
DEMO_SETTINGS = dict(NORMAL_SETTINGS, min_green=3.0, max_green=10.0, max_wait=20.0,
                     yellow=2.0, all_red=1.0, headway=1.5, start_lost=1.0)
SETTING_LIMITS = {
    "min_green": (1, 120), "max_green": (1, 300), "decide_every": (0.5, 10), "margin": (1, 50), "jam": (1, 50),
    "max_wait": (5, 300), "yellow": (1, 10), "all_red": (0, 10),
    "headway": (0.5, 10), "start_lost": (0, 10),
}
SMOOTH_FRAMES = 5   # العدّ = الوسيط لآخر 5 إطارات حتى لا يتذبذب القرار


# =====================================================================
# كلاس إدارة وتقسيم مناطق التقاطع (Zone Splitter)
# =====================================================================
class ZoneSplitter:
    """
    يقسّم إطار الكاميرا العلوية إلى 4 مناطق، منطقة لكل إشارة:
    - BR: السيارات التي تقف أمام إشارة أسفل يمين (القادمة من الأسفل)
    - TL: أمام إشارة أعلى يسار (القادمة من الأعلى)
    - BL: أمام إشارة أسفل يسار (القادمة من اليسار)
    - TR: أمام إشارة أعلى يمين (القادمة من اليمين)
    يدعم القراءة المباشرة من zone_config.json المحفوظ من أداة التعيير،
    ويقرأ أسماء الاتجاهات من "labels" فيه.
    """
    def __init__(self, frame_w: int, frame_h: int,
                 margin_x: float = 0.18, margin_y: float = None,
                 cx_off: int = 0, cy_off: int = 0):
        if margin_y is None:
            margin_y = margin_x

        cx = frame_w // 2 + cx_off
        cy = frame_h // 2 + cy_off
        mx = int(frame_w * margin_x)
        my = int(frame_h * margin_y)

        def clamp(v, lo, hi):
            return max(lo, min(hi, v))

        # حساب الإحداثيات المطلقة للمناطق الأربعة (y1, y2, x1, x2)
        self.rois = {
            "BR": (clamp(cy + my, 0, frame_h), frame_h, clamp(mx, 0, frame_w), clamp(frame_w - mx, 0, frame_w)),
            "TL": (0, clamp(cy - my, 0, frame_h), clamp(mx, 0, frame_w), clamp(frame_w - mx, 0, frame_w)),
            "BL": (clamp(my, 0, frame_h), clamp(frame_h - my, 0, frame_h), 0, clamp(cx - mx, 0, frame_w)),
            "TR": (clamp(my, 0, frame_h), clamp(frame_h - my, 0, frame_h), clamp(cx + mx, 0, frame_w), frame_w),
        }
        self.labels = dict(DEFAULT_LABELS)

    @classmethod
    def from_config(cls, frame_w: int, frame_h: int,
                    config_path: str = "", fallback_margin: float = 0.18):
        """
        قراءة وتطبيق إحداثيات المناطق المحفوظة من ملف zone_config.json تلقائياً.
        يدعم الإحداثيات النسبية المحفوظة بالماوس لتعمل مع أي دقة كاميرا.
        """
        candidates = [config_path] if config_path else [
            ZONE_CONFIG,
        ]
        for path in candidates:
            if path and os.path.isfile(path):
                try:
                    if path.endswith(".json"):
                        with open(path, "r", encoding="utf-8") as f:
                            cfg = json.load(f)

                        labels = dict(DEFAULT_LABELS)
                        labels.update({OLD_KEYS.get(k, k): v for k, v in cfg.get("labels", {}).items()})

                        # إذا كان التحديد مرسوماً بالماوس بنسب مئوية (norm_rois)
                        if "norm_rois" in cfg:
                            obj = cls(frame_w, frame_h)
                            obj.rois = {}
                            for z, n in cfg["norm_rois"].items():
                                z = OLD_KEYS.get(z, z)   # ملف قديم بمفاتيح N/S/E/W
                                if z not in ROADS:
                                    continue
                                x1 = int(n[0] * frame_w)
                                y1 = int(n[1] * frame_h)
                                x2 = int(n[2] * frame_w)
                                y2 = int(n[3] * frame_h)
                                obj.rois[z] = (y1, y2, x1, x2)
                            obj.labels = labels
                            print(f"✅ تم تحميل تحديدات الماوس المخصصة من: {os.path.basename(path)}")
                            return obj

                        mx = float(cfg.get("margin_x", fallback_margin))
                        my = float(cfg.get("margin_y", mx))
                        cx_off = int(cfg.get("cx_off", 0))
                        cy_off = int(cfg.get("cy_off", 0))
                    else:
                        import yaml
                        with open(path, "r", encoding="utf-8") as f:
                            cfg = yaml.safe_load(f) or {}
                        zs = cfg.get("zone_splitter", cfg)
                        mx = float(zs.get("margin_x", fallback_margin))
                        my = float(zs.get("margin_y", mx))
                        cx_off = int(zs.get("center_offset_x", zs.get("cx_off", 0)))
                        cy_off = int(zs.get("center_offset_y", zs.get("cy_off", 0)))
                        labels = dict(DEFAULT_LABELS)

                    print(f"✅ تم تحميل أبعاد المناطق من: {os.path.basename(path)}")
                    obj = cls(frame_w, frame_h, margin_x=mx, margin_y=my, cx_off=cx_off, cy_off=cy_off)
                    obj.labels = labels
                    return obj
                except Exception as e:
                    print(f"⚠️  تعذر قراءة {path} ({e})، سيتم استخدام الافتراضي.")

        print(f"ℹ️  لم يُعثر على ملف إعدادات، استخدام الهامش الافتراضي: {fallback_margin}")
        return cls(frame_w, frame_h, margin_x=fallback_margin)

    def split(self, frame):
        """قص واقتطاع كل منطقة من الصورة كإطار منفصل للتحليل."""
        zones = {}
        for name, (y1, y2, x1, x2) in self.rois.items():
            zones[name] = frame[y1:y2, x1:x2]
        return zones

    def draw_zones(self, frame):
        """رسم حدود وتسميات المناطق على الصورة للتصحيح البصري."""
        colors = {"BR": (0, 100, 255), "TL": (0, 255, 0), "BL": (0, 220, 255), "TR": (255, 180, 0)}
        for name, (y1, y2, x1, x2) in self.rois.items():
            cv2.rectangle(frame, (x1, y1), (x2, y2), colors.get(name, (255, 255, 255)), 2)
            cv2.putText(frame, name, (x1 + 5, y1 + 22),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, colors.get(name, (255, 255, 255)), 2)
        return frame


# =====================================================================
# متحكم أطوار وتوقيتات التقاطع (Intersection Controller)
# =====================================================================
class IntersectionController:
    """
    خوارزمية الإشارات التكيفية (القواعد R1–R7، الشرح الرياضي في docs/ALGORITHM.md):
      الزوج A = BR + TL ، الزوج B = BL + TR. زوج واحد فقط أخضر أو أصفر في أي لحظة.
      كل ثانية أثناء الأخضر، بالترتيب:
        R1 الزوج الآخر فاضٍ                          → ابقَ
        R2 لم يمرّ أقل أخضر (min_green)              → ابقَ
        R3 الزوج الأخضر فرغ                          → بدّل
        R4 الزوج الآخر انتظر max_wait               → بدّل
        R4b الزوج الآخر مزدحم (طريق فيه jam سيارة) والأخضر مش مزدحم → بدّل
        R5 لم ينتهِ وقت تمرير السيارات المنتظرة       → ابقَ
        R6 الزوج الآخر أكثر بـ margin سيارة أو أكثر   → بدّل
        R7 غير ذلك                                   → ابقَ
      كل تبديل: أخضر → أصفر → أحمر للكل → الأخضر للزوج الأكثر سيارات.

    مصدر العدد:
      - "camera": من YOLO (update_queues)، والسيارة تنقص عندما تغادر فعلاً.
      - "manual": من صفحة الويب (احتياط للعرض)، والسيارات تمرّ وحدها كل headway ثانية.
    """

    def __init__(self, intersection_id: str = "INT_1", settings: dict = None, labels: dict = None):
        self.id = intersection_id
        self.lock = threading.RLock()
        self.settings = dict(settings or NORMAL_SETTINGS)
        self.labels = dict(DEFAULT_LABELS)
        self.labels.update(labels or {})
        self.mode = "camera"
        self.queues = {r: 0 for r in ROADS}          # العدد الذي تقرر عليه الخوارزمية
        self.camera_counts = {r: 0 for r in ROADS}   # آخر عدّ من الكاميرا (بعد التنعيم)
        self.history = {r: deque(maxlen=SMOOTH_FRAMES) for r in ROADS}
        self.passed = {r: 0 for r in ROADS}
        self.timer = {r: 0.0 for r in ROADS}         # الوقت نحو مغادرة السيارة التالية (يدوي)
        self.state = "ALL_RED"                       # GREEN, YELLOW, ALL_RED
        self.pair = "A"                              # الزوج الأخضر (أو آخر زوج كان أخضر)
        self.next_pair = "A"
        self.state_start = time.monotonic()
        self.last_ts = time.monotonic()
        self.reason = "Starting: all red"
        self.waiting_since = {"A": None, "B": None}
        self.last_decision = 0.0
        self.forced_next = None
        self.planned = 0.0                           # وقت تمرير السيارات المنتظرة عند بداية الأخضر
        self.planned_cars = 0
        self.cycle_count = 0
        self.party = False
        self.party_start = 0.0

    # ---------------------------------------------------------- helpers
    def jammed(self, pair):
        """الزوج مزدحم إذا أي طريق فيه عنده jam سيارة أو أكثر."""
        return any(self.queues[r] >= int(self.settings["jam"]) for r in PAIRS[pair])

    def demand(self, pair):
        """مجموع السيارات المنتظرة على طريقي الزوج."""
        return sum(self.queues[r] for r in PAIRS[pair])

    def pair_label(self, pair):
        return " + ".join(self.labels[r] for r in PAIRS[pair])

    def is_red(self, pair):
        return not (self.state in ("GREEN", "YELLOW") and self.pair == pair)

    def waited(self, pair):
        t = self.waiting_since[pair]
        return 0.0 if t is None else time.monotonic() - t

    def colors(self):
        c = {r: "R" for r in ROADS}
        if self.state in ("GREEN", "YELLOW"):
            for r in PAIRS[self.pair]:
                c[r] = "G" if self.state == "GREEN" else "Y"
        return c

    def _update_waiting(self):
        now = time.monotonic()
        for p in PAIRS:
            if self.is_red(p) and self.demand(p) > 0:
                if self.waiting_since[p] is None:
                    self.waiting_since[p] = now
            else:
                self.waiting_since[p] = None

    def _go(self, state, reason):
        self.state = state
        self.state_start = time.monotonic()
        self.reason = reason

    # ------------------------------------------------- camera input
    def update_queues(self, counts: dict):
        """عدّ YOLO لكل منطقة → الوسيط لآخر SMOOTH_FRAMES قراءة → الخوارزمية."""
        with self.lock:
            colors = self.colors()
            for r in ROADS:
                self.history[r].append(int(counts.get(r, 0)))
                self.camera_counts[r] = int(round(statistics.median(self.history[r])))
            if self.mode == "camera":
                for r in ROADS:
                    n = self.camera_counts[r]
                    if colors[r] == "G" and n < self.queues[r]:
                        self.passed[r] += self.queues[r] - n   # سيارات غادرت على الأخضر
                    self.queues[r] = n

    # --------------------------------------------- one step of the algorithm
    def step(self):
        """تحديث المؤقت والقرار. تُستدعى باستمرار (كل 50ms من خيط التحكم)."""
        with self.lock:
            now = time.monotonic()
            dt = now - self.last_ts
            self.last_ts = now
            if self.party:
                return
            self._step(dt)

    def _step(self, dt):
        s = self.settings
        el = time.monotonic() - self.state_start
        self._update_waiting()

        if self.state == "ALL_RED":
            if el >= s["all_red"]:
                # الأخضر للزوج الأكثر سيارات الآن
                a, b = self.demand("A"), self.demand("B")
                if self.forced_next and self.demand(self.forced_next) > 0:
                    nxt = self.forced_next          # انتظر max_wait: دوره
                elif a != b:
                    nxt = "A" if a > b else "B"
                else:
                    nxt = self.next_pair
                self.forced_next = None
                self.pair = nxt
                for r in ROADS:
                    self.timer[r] = s["headway"]
                self.last_decision = time.monotonic()
                # وقت تمرير السيارات المنتظرة الآن (الطريقان يتحركان معاً، فالأزحم يحدد الوقت)
                busiest = max(self.queues[r] for r in PAIRS[nxt])
                self.planned_cars = self.demand(nxt)
                self.planned = min(s["max_green"], max(s["min_green"],
                                   s["start_lost"] + busiest * s["headway"]))
                self.cycle_count += 1
                self._go("GREEN", f"Pair {nxt} green: {self.demand(nxt)} cars "
                                  f"(other pair {self.demand(OTHER[nxt])})")
                self._update_waiting()

        elif self.state == "GREEN":
            # الوضع اليدوي فقط: السيارات تغادر الطرق الخضراء وحدها.
            # وضع الكاميرا: العدد يأتي من الصورة، والسيارة تنقص حين تغادر فعلاً.
            if self.mode == "manual" and el >= s["start_lost"]:
                for r in PAIRS[self.pair]:
                    if self.queues[r] > 0:
                        self.timer[r] += dt
                        if self.timer[r] >= s["headway"]:
                            self.queues[r] -= 1
                            self.passed[r] += 1
                            self.timer[r] = 0.0
                    else:
                        self.timer[r] = s["headway"]

            # القرار مرة كل decide_every ثانية، حسب عدد السيارات
            now = time.monotonic()
            if now - self.last_decision < s["decide_every"]:
                return
            self.last_decision = now

            p, other = self.pair, OTHER[self.pair]
            mine, theirs = self.demand(p), self.demand(other)
            margin = int(s["margin"])
            if theirs == 0:                                                     # R1
                self.reason = f"Pair {p} stays green: no cars on pair {other}"
            elif el < s["min_green"]:                                           # R2
                self.reason = (f"Pair {p} green: {mine} vs {theirs} cars "
                               f"(minimum green {s['min_green']:g} s)")
            elif mine == 0:                                                     # R3
                self._go("YELLOW", f"Pair {p} is empty, pair {other} has {theirs}: switching")
            elif self.waited(other) >= s["max_wait"]:                           # R4
                self.forced_next = other
                self._go("YELLOW", f"Pair {other} waited {s['max_wait']:g} s: switching")
            elif self.jammed(other) and not self.jammed(p):                    # R4b
                self.forced_next = other
                self._go("YELLOW", f"Pair {other} is congested ({theirs} cars, a road has "
                                   f"{int(s['jam'])}+), pair {p} is not: switching")
            elif el < self.planned:                                             # R5
                self.reason = (f"Pair {p} green: passing the {self.planned_cars} cars that were waiting "
                               f"({self.planned - el:.0f} s more), {theirs} waiting on pair {other}")
            elif theirs >= mine + margin:                                       # R6
                self._go("YELLOW", f"Pair {other} has more cars ({theirs} vs {mine}): switching")
            else:                                                               # R7
                self.reason = (f"Pair {p} stays green: {mine} vs {theirs} cars "
                               f"(switch when pair {other} has {mine + margin})")

        elif self.state == "YELLOW":
            if el >= s["yellow"]:
                self.next_pair = OTHER[self.pair]
                self._go("ALL_RED", "All red: clearing the intersection")

    def _extend_green(self):
        """الوضع اليدوي: أُضيفت سيارات على الزوج الأخضر، أعطه وقتاً لتمريرها."""
        if self.state != "GREEN":
            return
        s = self.settings
        el = time.monotonic() - self.state_start
        busiest = max(self.queues[r] for r in PAIRS[self.pair])
        need = min(s["max_green"], busiest * s["headway"])
        if el + need > self.planned:
            self.planned = el + need
            self.planned_cars = self.demand(self.pair)

    # ------------------------------------------ party mode (للزينة فقط)
    PARTY_PATTERNS = ["random", "chase", "rainbow", "strobe", "spin", "twinkle"]

    def set_party(self, on):
        with self.lock:
            if on and not self.party:
                self.party = True
                self.party_start = time.monotonic()
            elif not on and self.party:
                self.party = False
                # رجوع آمن: أحمر للكل أولاً، ثم تقرر الخوارزمية
                self.forced_next = None
                self._go("ALL_RED", "Party over: all red, then back to normal")

    def party_lamps(self, now):
        """أي من الأضواء الـ12 مضاء: {road: [red, yellow, green]}."""
        t = now - self.party_start
        pattern = self.PARTY_PATTERNS[int(t // 4) % len(self.PARTY_PATTERNS)]
        tick = int(t * 6)
        lamps = {r: [0, 0, 0] for r in ROADS}
        order = ["BR", "BL", "TL", "TR"]
        if pattern == "random":
            rng = random.Random(tick)
            for r in ROADS:
                lamps[r] = [int(rng.random() < 0.5) for _ in range(3)]
        elif pattern == "chase":
            k = tick % 12
            lamps[order[k // 3]][k % 3] = 1
        elif pattern == "rainbow":
            c = (tick // 2) % 3
            for r in ROADS:
                lamps[r][c] = 1
        elif pattern == "strobe":
            on = tick % 2
            for r in ROADS:
                lamps[r] = [on, on, on]
        elif pattern == "spin":
            for i, r in enumerate(order):
                lamps[r][(i + tick // 2) % 3] = 1
        elif pattern == "twinkle":
            rng = random.Random(tick)
            for _ in range(3):
                lamps[rng.choice(ROADS)][rng.randrange(3)] = 1
        return lamps, pattern

    # ----------------------------------------------------------- reports
    def get_states(self) -> dict:
        """تقرير مختصر للطرفية ولنسخة RPi4."""
        with self.lock:
            c = self.colors()
            el = time.monotonic() - self.state_start
            s = self.settings
            if self.state == "YELLOW":
                remaining = s["yellow"] - el
            elif self.state == "ALL_RED":
                remaining = s["all_red"] - el
            else:
                remaining = self.planned - el
            name = {"G": "GREEN", "Y": "YELLOW", "R": "RED"}
            return {
                "id":        self.id,
                "phase":     self.pair if self.state != "ALL_RED" else "-",
                "states":    {r: name[c[r]] for r in ROADS},
                "queues":    dict(self.queues),
                "remaining": round(max(0.0, remaining), 1),
                "allocated": round(self.planned, 1),
                "cycles":    self.cycle_count,
                "reason":    self.reason,
                "ts":        time.time(),
            }

    def snapshot(self) -> dict:
        """الحالة الكاملة لصفحة الويب (web/live.html)."""
        with self.lock:
            el = time.monotonic() - self.state_start
            s = self.settings
            if self.state == "YELLOW":
                left = s["yellow"] - el
            elif self.state == "ALL_RED":
                left = s["all_red"] - el
            else:
                left = None
            if self.party:
                lamps, pattern = self.party_lamps(time.monotonic())
            else:
                c = self.colors()
                lamps = {r: [int(c[r] == k) for k in "RYG"] for r in ROADS}
                pattern = None
            return {
                "id": self.id,
                "mode": self.mode,
                "party": self.party,
                "pattern": pattern,
                "lamps": lamps,
                "state": self.state,
                "pair": self.pair,
                "elapsed": round(el, 1),
                "left": None if left is None else round(max(0, left), 1),
                "reason": self.reason,
                "colors": self.colors(),
                "queues": dict(self.queues),
                "camera_counts": dict(self.camera_counts),
                "passed": dict(self.passed),
                "pairs": {p: {"cars": self.demand(p), "label": self.pair_label(p),
                              "waited": round(self.waited(p), 1),
                              "jammed": self.jammed(p)} for p in PAIRS},
                "settings": dict(self.settings),
                "roads": {r: dict(ROAD_INFO[r], name=self.labels[r]) for r in ROADS},
            }

    # -------------------------------------------------- web page actions
    def set_cars(self, road, count=None, add=None):
        if road not in ROADS:
            raise ValueError("unknown road")
        with self.lock:
            if self.mode != "manual":
                raise ValueError("switch to manual mode to type cars")
            n = self.queues[road]
            if count is not None:
                n = int(count)
            if add is not None:
                n += int(add)
            self.queues[road] = max(0, min(999, n))
            self._extend_green()

    def set_mode(self, mode):
        if mode not in ("camera", "manual"):
            raise ValueError("mode must be camera or manual")
        with self.lock:
            self.mode = mode
            if mode == "camera":
                self.queues = dict(self.camera_counts)

    def set_settings(self, values):
        with self.lock:
            for k, v in values.items():
                if k in SETTING_LIMITS:
                    lo, hi = SETTING_LIMITS[k]
                    v = float(v)
                    if k in ("jam", "margin"):
                        v = float(round(v))   # عدد سيارات: رقم صحيح، عشان الويب والخوارزمية يتفقوا
                    self.settings[k] = max(lo, min(hi, v))
            if self.settings["max_green"] < self.settings["min_green"]:
                self.settings["max_green"] = self.settings["min_green"]
            if self.settings["max_wait"] < self.settings["min_green"]:
                self.settings["max_wait"] = self.settings["min_green"]

    def reset(self):
        with self.lock:
            for r in ROADS:
                self.queues[r] = 0 if self.mode == "manual" else self.camera_counts[r]
                self.passed[r] = 0


# =====================================================================
# الاتصال بالأردوينو (Serial)
# =====================================================================
class ArduinoLink:
    """يرسل ألوان الإشارات للأردوينو (arduino/traffic_lights/traffic_lights.ino)."""

    def __init__(self, port, auto=False):
        self.port = port
        self.auto = auto              # --serial auto: دوّر على المنفذ من جديد عند كل إعادة اتصال
        self.ser = None
        self.connected = False
        self.last_reply = ""
        self.error = ""
        self.last_try = 0.0
        self.lock = threading.Lock()
        if port:
            self._open()

    def _open(self):
        self.last_try = time.monotonic()
        if self.ser is not None:          # سكّر المنفذ القديم قبل ما نفتح من جديد
            try:
                self.ser.close()
            except Exception:
                pass
            self.ser = None
        if self.auto:                     # الكيبل رجع باسم ثاني؟ (ttyACM0 → ttyACM1)
            self.port = find_arduino_port() or self.port
        try:
            import serial
            self.ser = serial.Serial(self.port, 9600, timeout=0.2)
            time.sleep(2)                 # فتح المنفذ يعيد تشغيل الأردوينو
            self.ser.reset_input_buffer()
            self.connected = True
            self.error = ""
            threading.Thread(target=self._reader, daemon=True).start()
        except Exception as e:            # pyserial غير مثبت، منفذ خاطئ، أو المنفذ مشغول
            self.connected = False
            self.error = str(e)

    def _reader(self):
        while self.connected:
            try:
                line = self.ser.readline().decode(errors="ignore").strip()
            except Exception as e:
                self.connected = False
                self.error = str(e)
                return
            if line:
                self.last_reply = line
                if line.startswith("ERR"):
                    print("\n⚠️  Arduino:", line)

    def _write(self, cmd):
        if not self.port:
            return
        if not self.connected:
            if time.monotonic() - self.last_try > 3:   # فُصل الكيبل؟ حاول مرة أخرى
                self._open()
            return
        with self.lock:
            try:
                self.ser.write(cmd.encode())
            except Exception as e:
                self.connected = False
                self.error = str(e)

    def send_lights(self, colors):
        """colors: {"BR": "G", ...} → 'L GGRR'."""
        self._write("L " + "".join(colors[r] for r in ROADS) + "\n")

    def send_party(self, lamps):
        """lamps: {"BR": [r, y, g], ...} → 'P 100010001100'."""
        self._write("P " + "".join(str(int(b)) for r in ROADS for b in lamps[r]) + "\n")

    def close(self):
        if self.connected:
            with self.lock:
                try:
                    self.ser.write(b"AUTO\n")   # أعد الأضواء لتشغيل الأردوينو الطبيعي
                    self.ser.flush()
                except Exception:
                    pass
            self.connected = False
            self.ser.close()

    def info(self):
        return {"port": self.port, "connected": self.connected,
                "error": self.error, "last_reply": self.last_reply}


def find_arduino_port():
    try:
        from serial.tools import list_ports
    except ImportError:
        return None
    ports = list(list_ports.comports())
    for p in ports:
        desc = f"{p.description} {p.manufacturer or ''}".lower()
        if any(k in desc for k in ("arduino", "ch340", "usb serial", "usb-serial", "cp210")):
            return p.device
    usb = [p.device for p in ports if "ttyUSB" in p.device or "ttyACM" in p.device]
    return usb[0] if len(usb) == 1 else None


def control_loop(ctrl, arduino, running):
    """الخوارزمية كل 50ms مهما كانت سرعة YOLO، والأضواء للأردوينو عند كل تغيير ونبضة كل 0.5 ث."""
    sent, last_sent = None, 0.0
    while running.is_set():
        time.sleep(0.05)
        ctrl.step()
        if not arduino:
            continue
        now = time.monotonic()
        with ctrl.lock:
            if ctrl.party:
                lamps, _ = ctrl.party_lamps(now)
                key = ("P", json.dumps(lamps))
            else:
                colors = ctrl.colors()
                key = ("L", json.dumps(colors))
        if key != sent or now - last_sent >= 0.5:
            if key[0] == "P":
                arduino.send_party(lamps)
            else:
                arduino.send_lights(colors)
            sent, last_sent = key, now


# =====================================================================
# قراءة الكاميرا في خيط منفصل (آخر إطار فقط)
# =====================================================================
class FrameGrabber:
    """
    يقرأ الكاميرا باستمرار ويحتفظ بآخر إطار فقط، فلا تتراكم الإطارات القديمة
    مهما كان YOLO بطيئاً. ملف الفيديو يُقرأ بسرعته الحقيقية ويُعاد من البداية.
    إذا انقطعت الكاميرا (أو بث ESP32-CAM) يعيد الاتصال وحده.
    """

    def __init__(self, source, cap):
        self.source = source
        self.is_file = isinstance(source, str) and os.path.isfile(source)
        self.cap = cap
        self.lock = threading.Lock()
        self.frame = None
        self.frame_id = 0
        self.running = True
        fps = cap.get(cv2.CAP_PROP_FPS) if self.is_file else 0
        self.gap = 1.0 / fps if fps and fps > 0 else 0.0
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self.running:
            t0 = time.monotonic()
            ret, frame = self.cap.read() if self.cap is not None else (False, None)
            if not ret:
                if self.is_file:
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                if self.cap is not None:
                    self.cap.release()
                time.sleep(1)
                self.cap = cv2.VideoCapture(self.source)
                if not self.cap.isOpened():
                    self.cap = None
                else:
                    self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                continue
            with self.lock:
                self.frame = frame
                self.frame_id += 1
            if self.gap:
                time.sleep(max(0.0, self.gap - (time.monotonic() - t0)))

    def latest(self):
        with self.lock:
            return self.frame, self.frame_id

    def release(self):
        self.running = False
        time.sleep(0.1)
        if self.cap is not None:
            self.cap.release()


# =====================================================================
# استدلال نموذج الذكاء الاصطناعي على المناطق (AI Zone Inference)
# =====================================================================
def onnx_input_size(model_path: str):
    """إذا النموذج حجم إدخاله ثابت بترجع الحجم (مثلاً 640)، غير هيك None.
    - ملف .onnx: بنقرأ الحجم من الملف نفسه.
    - مجلد NCNN فيه fixed_imgsz بـ metadata.yaml (زي roboflow_yolo26n_ncnn_model)."""
    meta = os.path.join(model_path, "metadata.yaml")
    if os.path.isdir(model_path) and os.path.exists(meta):
        for line in open(meta, encoding="utf-8"):
            if line.startswith("fixed_imgsz:"):
                return int(line.split(":")[1])
        return None
    if not model_path.endswith(".onnx"):
        return None
    try:
        import onnxruntime as ort
        h = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"]).get_inputs()[0].shape[2]
        return h if isinstance(h, int) else None
    except Exception:
        return None


def detect_zones(frame, model, splitter: ZoneSplitter, imgsz: int = IMGSZ, conf: float = CONF):
    """
    تشغيل نموذج YOLO مرة واحدة على الإطار كاملاً، ثم تحديد المنطقة (BR/TL/BL/TR)
    التي يقع بداخلها مركز كل مركبة بناءً على إحداثيات zone_config.json.
    تعيد (العدد لكل منطقة، مربعات المركبات للرسم).
    """
    counts = {name: 0 for name in splitter.rois}

    model_names = model.names if hasattr(model, 'names') else {}
    vehicle_keywords = {'car', 'bus', 'truck', 'van', 'motor', 'motorcycle', 'vehicle'}
    target_classes = [
        cls_id for cls_id, name in model_names.items()
        if any(vk in name.lower() for vk in vehicle_keywords)
    ] or list(TARGET_CLASSES.keys())

    results = model(frame, imgsz=imgsz, conf=conf, verbose=False, classes=target_classes)
    boxes = results[0].boxes
    if boxes is None or len(boxes) == 0:
        return counts, []

    xyxy = boxes.xyxy.cpu().numpy()
    for x1, y1, x2, y2 in xyxy:
        cx = (x1 + x2) * 0.5
        cy = (y1 + y2) * 0.5
        for name, (zy1, zy2, zx1, zx2) in splitter.rois.items():
            if zx1 <= cx <= zx2 and zy1 <= cy <= zy2:
                counts[name] += 1
                break

    return counts, xyxy.tolist()


LIGHT_BGR = {"GREEN": (0, 220, 0), "YELLOW": (0, 220, 255), "RED": (0, 0, 220)}


def draw_frame(frame, splitter, info, boxes):
    """الصورة المعروضة: كل منطقة بلون إشارتها + عددها + مربعات السيارات."""
    disp = frame.copy()
    q = info["queues"]
    for d, (y1, y2, x1, x2) in splitter.rois.items():
        color = LIGHT_BGR[info["states"][d]]
        overlay = disp[y1:y2, x1:x2].copy()
        cv2.rectangle(overlay, (0, 0), (overlay.shape[1], overlay.shape[0]), color, -1)
        cv2.addWeighted(overlay, 0.25, disp[y1:y2, x1:x2], 0.75, 0, disp[y1:y2, x1:x2])
        cv2.rectangle(disp, (x1, y1), (x2, y2), color, 2)
        cv2.putText(disp, f"{d}: {q.get(d, 0)}", (x1 + 8, y1 + 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
    for x1, y1, x2, y2 in boxes:
        cv2.rectangle(disp, (int(x1), int(y1)), (int(x2), int(y2)), (255, 255, 0), 1)
        cv2.circle(disp, (int((x1 + x2) / 2), int((y1 + y2) / 2)), 3, (255, 255, 0), -1)
    return disp


# =====================================================================
# لوحة الويب (web/live.html)
# =====================================================================
class WebState:
    """ما تحتاجه صفحة الويب: آخر صورة للبث ومعلومات الكاميرا والأردوينو."""

    def __init__(self, ctrl, arduino):
        self.ctrl = ctrl
        self.arduino = arduino
        self.lock = threading.Lock()
        self.jpeg = None
        self.jpeg_id = 0
        self.viewers = 0          # لا نضغط الصور إلا إذا كان أحد يشاهد البث
        self.camera = {"source": "", "fps": 0.0, "ms": 0}

    def set_frame(self, img):
        h, w = img.shape[:2]
        if w > 640:
            img = cv2.resize(img, (640, int(h * 640 / w)))
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            with self.lock:
                self.jpeg = buf.tobytes()
                self.jpeg_id += 1

    def state(self):
        s = self.ctrl.snapshot()
        s["camera"] = dict(self.camera)
        s["arduino"] = self.arduino.info() if self.arduino else {
            "port": None, "connected": False, "error": "", "last_reply": ""}
        return s


def make_handler(web):
    ctrl = web.ctrl

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # لا تملأ الطرفية بسجلات الطلبات

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                with open(WEB_PAGE, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            elif path == "/api/state":
                self._send(200, web.state())
            elif path == "/stream.mjpg":
                self._stream()
            else:
                self._send(404, {"error": "not found"})

        def _stream(self):
            """بث MJPEG: الصورة تتحدث وحدها داخل <img> بدون JavaScript."""
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with web.lock:
                web.viewers += 1
            last = -1
            try:
                while True:
                    with web.lock:
                        data, fid = web.jpeg, web.jpeg_id
                    if data is not None and fid != last:
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
                        self.wfile.flush()
                        last = fid
                    time.sleep(0.05)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                with web.lock:
                    web.viewers -= 1

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
                path = urlparse(self.path).path
                if path == "/api/cars":
                    if "all" in body:
                        for road, n in body["all"].items():
                            ctrl.set_cars(road, count=n)
                    else:
                        ctrl.set_cars(body["road"], body.get("count"), body.get("add"))
                elif path == "/api/mode":
                    ctrl.set_mode(body.get("mode"))
                elif path == "/api/settings":
                    ctrl.set_settings(body)
                elif path == "/api/party":
                    ctrl.set_party(bool(body.get("on")))
                elif path == "/api/reset":
                    ctrl.reset()
                else:
                    return self._send(404, {"error": "not found"})
                self._send(200, web.state())
            except (ValueError, KeyError, TypeError) as e:
                self._send(400, {"error": str(e)})

    return Handler


def start_web(web, port):
    try:
        server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(web))
    except OSError as e:
        print(f"❌ تعذر فتح لوحة الويب على المنفذ {port}: {e}")
        print(f"   غالباً في نسخة ثانية شغالة. سكّرها أو استخدم --web-port {port + 1}")
        sys.exit(1)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"🌐 لوحة الويب: http://localhost:{port}")
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        print(f"🌐 من جهاز آخر على نفس الشبكة: http://{s.getsockname()[0]}:{port}")
        s.close()
    except OSError:
        pass
    return server


# =====================================================================
# الدالة الرئيسية ونقطة التشغيل (Main Loop)
# =====================================================================
def main():
    parser = argparse.ArgumentParser(description="Masar Smart Traffic Controller")
    parser.add_argument("--camera",   type=int,   default=0,      help="رقم الكاميرا المتصلة (0, 1, 2...)")
    parser.add_argument("--video",    type=str,   default="",     help="مسار ملف فيديو اختباري أو رابط بث ESP32-CAM")
    parser.add_argument("--model",    type=str,   default=DEFAULT_MODEL, help="مسار نموذج NCNN")
    parser.add_argument("--show",     action="store_true",        help="عرض نافذة الفيديو المرئي")
    parser.add_argument("--margin",   type=float, default=0.18,   help="نسبة استبعاد مركز التقاطع الافتراضية")
    parser.add_argument("--config",   type=str,   default="",     help="ملف الإعدادات (الافتراضي config/zone_config.json)")
    parser.add_argument("--id",       type=str,   default="INT_1",help="معرّف التقاطع")
    parser.add_argument("--serial",   type=str,   default="",     help="منفذ الأردوينو (auto أو /dev/ttyUSB0)، فارغ = بدون")
    parser.add_argument("--web",      action="store_true",        help="تشغيل لوحة الويب (web/live.html)")
    parser.add_argument("--web-port", type=int,   default=8000,   help="منفذ لوحة الويب")
    parser.add_argument("--demo",     action="store_true",        help="أوقات قصيرة للعرض أمام الحكام")
    parser.add_argument("--imgsz",    type=int,   default=None,   help="دقة الاستدلال (512 افتراضياً، 320 أسرع على RPi 4؛ نموذج ONNX بياخد دقته الثابتة لحاله)")
    parser.add_argument("--conf",     type=float, default=CONF,   help="أقل ثقة لاعتبارها سيارة (0.5 افتراضياً)")
    args = parser.parse_args()

    print("=" * 60)
    print("🚦 Masar Smart Traffic Controller — Single Intersection MVP")
    print("=" * 60)

    # 1. تحميل نموذج الذكاء الاصطناعي
    model_path = os.path.join(BASE_DIR, args.model) if not os.path.isabs(args.model) else args.model
    if not os.path.exists(model_path):
        print(f"❌ لم يتم العثور على النموذج: {model_path}")
        sys.exit(1)

    print(f"🔄 جاري تحميل النموذج: {model_path}...")
    model = YOLO(model_path, task="detect")
    print("✅ تم تحميل النموذج بنجاح.")

    # نموذج ONNX من Roboflow حجم إدخاله ثابت (مثلاً 640)، فلازم نستخدم نفس الحجم
    fixed = onnx_input_size(model_path)
    if fixed and args.imgsz not in (None, fixed):
        print(f"⚠️  النموذج ONNX ثابت على {fixed}، تجاهلنا --imgsz {args.imgsz}")
    args.imgsz = fixed or args.imgsz or IMGSZ

    # 2. تهيئة مصدر الفيديو
    src = args.video if args.video else args.camera
    cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        print(f"❌ تعذر فتح مصدر الفيديو: {src}")
        sys.exit(1)
    if not args.video:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    fw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    fh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"📷 أبعاد الفيديو المصدر: {fw}×{fh}")
    grabber = FrameGrabber(src, cap)

    # 3. تهيئة مقسم المناطق والمتحكم
    splitter = ZoneSplitter.from_config(fw, fh, config_path=args.config, fallback_margin=args.margin)
    ctrl = IntersectionController(intersection_id=args.id,
                                  settings=DEMO_SETTINGS if args.demo else NORMAL_SETTINGS,
                                  labels=splitter.labels)
    print(f"⏱️  الأوقات: {'العرض (سريعة)' if args.demo else 'الحقيقية'}  |  🎯 YOLO: imgsz={args.imgsz} conf={args.conf}")
    for r in ROADS:
        print(f"   {r} «{splitter.labels[r]}» ← الزوج {ROAD_INFO[r]['pair']}")

    # 4. الأردوينو
    arduino = None
    if args.serial:
        port = find_arduino_port() if args.serial == "auto" else args.serial
        if not port:
            print("⚠️  لم يُعثر على أردوينو: الإشارات على الويب فقط.")
        else:
            print(f"🔌 جاري الاتصال بالأردوينو على {port} ...")
            arduino = ArduinoLink(port, auto=(args.serial == "auto"))
            print("✅ الأردوينو متصل." if arduino.connected else
                  f"⚠️  تعذر فتح {port}: {arduino.error} (سأعيد المحاولة كل 3 ث)")

    running = threading.Event()
    running.set()
    threading.Thread(target=control_loop, args=(ctrl, arduino, running), daemon=True).start()

    # 5. لوحة الويب
    web = WebState(ctrl, arduino)
    web.camera["source"] = str(src)
    server = start_web(web, args.web_port) if args.web else None

    if args.show:
        cv2.namedWindow("Masar Traffic Controller", cv2.WINDOW_NORMAL)

    print("\n▶️  النظام يعمل الآن بنجاح! اضغط Ctrl+C للإيقاف...\n")

    fps_timer = time.time()
    frame_count = 0
    fps = 0.0
    last_id = 0
    last_stream = 0.0

    try:
        while True:
            frame, fid = grabber.latest()
            if frame is None or fid == last_id:
                time.sleep(0.005)
                continue
            last_id = fid

            frame_count += 1
            t_now = time.time()

            # حساب معدل الإطارات في الثانية (FPS)
            if t_now - fps_timer >= 2.0:
                fps = frame_count / (t_now - fps_timer)
                frame_count = 0
                fps_timer = t_now

            # تحليل المناطق وتحديث العدادات
            t0 = time.monotonic()
            counts, boxes = detect_zones(frame, model, splitter, imgsz=args.imgsz, conf=args.conf)
            web.camera.update(fps=round(fps, 1), ms=round((time.monotonic() - t0) * 1000))
            ctrl.update_queues(counts)

            info = ctrl.get_states()

            # طباعة ملخص تشغيلي مباشر في الطرفية (Terminal)
            st = info["states"]
            q  = info["queues"]
            SYM = {"GREEN": "🟢", "YELLOW": "🟡", "RED": "🔴"}
            line = f"[{info['phase']}] " + "  ".join(
                f"{r}:{SYM[st[r]]}({q.get(r, 0)})" for r in ROADS
            ) + f"  ⏱{info['remaining']}s  FPS:{fps:.1f}"
            print(f"\r{line:<90}", end="", flush=True)

            # الصورة المرسومة: للنافذة و/أو لبث الويب
            # البث للويب بحد أقصى 10 صور/ث حتى لا يثقل على المعالج
            stream_now = web.viewers > 0 and t_now - last_stream >= 0.1
            if args.show or stream_now:
                disp = draw_frame(frame, splitter, info, boxes)
                if stream_now:
                    web.set_frame(disp)
                    last_stream = t_now
                if args.show:
                    cv2.imshow("Masar Traffic Controller", disp)
                    if cv2.waitKey(1) & 0xFF == ord('q'):
                        break

    except KeyboardInterrupt:
        print("\n\n🛑 تم إيقاف النظام يدوياً.")
    finally:
        running.clear()
        grabber.release()
        if server:
            server.shutdown()
        if arduino:
            arduino.close()
        if args.show:
            cv2.destroyAllWindows()
        print("🧹 تم تحرير الموارد بنجاح.")


if __name__ == "__main__":
    main()
