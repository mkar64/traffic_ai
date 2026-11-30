#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
نظام الإشارة المرورية الذكية التكيفية — الإصدار الثاني (v2)
Smart Traffic Controller v2 — Single Intersection MVP

الوصف:
هذا السكربت هو العقل المدبر لإدارة التقاطع الرباعي التكيفي في الوقت الفعلي:
1. يستقبل الفيديو من كاميرا علوية (USB / ESP-CAM / ملف فيديو).
2. يقسّم التقاطع إلى 4 مناطق مستقلة (N: شمال، S: جنوب، E: شرق، W: غرب) بناءً على إعدادات zone_config.json.
3. يستدعي نموذج YOLO المخصص للمنظور العلوي المباشر بصيغة NCNN لحساب كثافة المركبات في كل اتجاه.
4. ينفذ خوارزمية التوقيت التكيفي لحساب مدة الإشارة الخضراء وتقليل زمن الانتظار المهدور.
5. يبث الأوامر فورياً إلى متحكم ESP32 عبر الـ Serial للتحكم في الإشارات الفعلية.
6. يوفّر لوحة مراقبة ويب حية (Flask Web Dashboard) لعرض الحالات والعدادات التنازلية.
"""

import os
import sys
import time
import json
import threading
import argparse
import numpy as np
import cv2
from ultralytics import YOLO

# =====================================================================
# الإعدادات العامة وثوابت الخوارزمية (Algorithm Constants)
# =====================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_GREEN_TIME = 15.0  # الوقت الافتراضي للإشارة الخضراء بالثواني
MIN_GREEN_TIME     = 5.0   # الحد الأدنى لوقت الإشارة الخضراء (عند انعدام الحركة لمنع إهدار الوقت)
MAX_GREEN_TIME     = 45.0  # الحد الأقصى لوقت الإشارة الخضراء (لتفادي حرمان الاتجاهات الأخرى)
YELLOW_TIME        = 3.0   # مدة الإشارة الصفراء التحذيرية الانتقالية
TIME_PER_VEHICLE   = 2.5   # الوقت الإضافي المخصص لكل مركبة متوقفة في الطابور
IMGSZ              = 640   # أبعاد إطار الاستدلال لنموذج YOLO

# قائمة الأصناف الاحتياطية في حال تعذر قراءة أسماء الأصناف من النموذج مباشرة
TARGET_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


# =====================================================================
# كلاس إدارة وتقسيم مناطق التقاطع (Zone Splitter)
# =====================================================================
class ZoneSplitter:
    """
    يقسّم إطار الكاميرا العلوية إلى 4 مناطق مستقلة:
    - N: الشارع الشمالي
    - S: الشارع الجنوبي
    - E: الشارع الشرقي
    - W: الشارع الغربي
    يدعم القراءة المباشرة من zone_config.json المحفوظ من أداة التعيير.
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
            "N": (0, clamp(cy - my, 0, frame_h), clamp(mx, 0, frame_w), clamp(frame_w - mx, 0, frame_w)),
            "S": (clamp(cy + my, 0, frame_h), frame_h, clamp(mx, 0, frame_w), clamp(frame_w - mx, 0, frame_w)),
            "W": (clamp(my, 0, frame_h), clamp(frame_h - my, 0, frame_h), 0, clamp(cx - mx, 0, frame_w)),
            "E": (clamp(my, 0, frame_h), clamp(frame_h - my, 0, frame_h), clamp(cx + mx, 0, frame_w), frame_w),
        }

    @classmethod
    def from_config(cls, frame_w: int, frame_h: int,
                    config_path: str = "", fallback_margin: float = 0.18):
        """
        قراءة وتطبيق إحداثيات المناطق المحفوظة من ملف zone_config.json تلقائياً.
        يدعم الإحداثيات النسبية المحفوظة بالماوس لتعمل مع أي دقة كاميرا.
        """
        candidates = [config_path] if config_path else [
            os.path.join(BASE_DIR, "zone_config.json"),
            os.path.join(BASE_DIR, "zone_config.yaml"),
        ]
        for path in candidates:
            if path and os.path.isfile(path):
                try:
                    if path.endswith(".json"):
                        with open(path, "r", encoding="utf-8") as f:
                            cfg = json.load(f)
                        
                        # إذا كان التحديد مرسوماً بالماوس بنسب مئوية (norm_rois)
                        if "norm_rois" in cfg:
                            obj = cls(frame_w, frame_h)
                            obj.rois = {}
                            for z, n in cfg["norm_rois"].items():
                                x1 = int(n[0] * frame_w)
                                y1 = int(n[1] * frame_h)
                                x2 = int(n[2] * frame_w)
                                y2 = int(n[3] * frame_h)
                                obj.rois[z] = (y1, y2, x1, x2)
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
                    
                    print(f"✅ تم تحميل أبعاد المناطق من: {os.path.basename(path)}")
                    return cls(frame_w, frame_h, margin_x=mx, margin_y=my, cx_off=cx_off, cy_off=cy_off)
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
        colors = {"N": (0, 255, 0), "S": (0, 100, 255), "E": (255, 180, 0), "W": (0, 220, 255)}
        for name, (y1, y2, x1, x2) in self.rois.items():
            cv2.rectangle(frame, (x1, y1), (x2, y2), colors[name], 2)
            cv2.putText(frame, name, (x1 + 5, y1 + 22),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, colors[name], 2)
        return frame


# =====================================================================
# متحكم أطوار وتوقيتات التقاطع (Intersection Controller)
# =====================================================================
class IntersectionController:
    """
    يدير دورات الإشارات في التقاطع الرباعي عبر طورين متناغمين:
    - Phase A: شمال + جنوب (أخضر) | شرق + غرب (أحمر)
    - Phase B: شرق + غرب (أخضر)   | شمال + جنوب (أحمر)
    مع إدراج طور أصفر تحذيري لمدة 3 ثوانٍ قبل كل تبديل.
    """
    PHASES = [
        {"id": "A", "green": ["N", "S"], "red": ["E", "W"]},
        {"id": "B", "green": ["E", "W"], "red": ["N", "S"]},
    ]

    def __init__(self, intersection_id: str = "INT_1"):
        self.id            = intersection_id
        self.queues        = {"N": 0, "S": 0, "E": 0, "W": 0}
        self.phase_idx     = 0          # 0 تعني Phase A و 1 تعني Phase B
        self.phase_state   = "GREEN"    # الحالة الحالية: GREEN أو YELLOW
        self.remaining     = DEFAULT_GREEN_TIME
        self.allocated     = DEFAULT_GREEN_TIME
        self.last_ts       = time.time()
        self.cycle_count   = 0
        self._lock         = threading.Lock()

    def update_queues(self, counts: dict):
        """تحديث أعداد المركبات المرصودة في كل منطقة في الذاكرة المشتركة."""
        with self._lock:
            self.queues.update(counts)

    def _calc_green(self, dirs: list) -> float:
        """
        حساب زمن الإشارة الخضراء التكيفي بناءً على مجموع المركبات في الطور النشط:
        - إذا كان الطريق خالياً تماماً: تقليص الوقت إلى الحد الأدنى (5 ثوانٍ).
        - إذا كان مزدحماً: زيادة الوقت طردياً بمعدل 2.5 ثانية لكل مركبة.
        """
        total = sum(self.queues.get(d, 0) for d in dirs)
        if total == 0:
            return MIN_GREEN_TIME
        t = DEFAULT_GREEN_TIME + (total - 3) * TIME_PER_VEHICLE
        return float(np.clip(t, MIN_GREEN_TIME, MAX_GREEN_TIME))

    def _next_phase_idx(self) -> int:
        """تحديد الطور التالي ومقارنة الأولويات والازدحام."""
        loads = [
            sum(self.queues.get(d, 0) for d in ph["green"])
            for ph in self.PHASES
        ]
        other = 1 - self.phase_idx
        return other if loads[other] > loads[self.phase_idx] else other

    def step(self):
        """تحديث العداد الزمني والتبديل التلقائي بين الأطوار (أخضر -> أصفر -> أحمر)."""
        now = time.time()
        with self._lock:
            dt = now - self.last_ts
            self.last_ts = now
            self.remaining -= dt

            if self.remaining <= 0:
                if self.phase_state == "GREEN":
                    # انتهاء الوقت الأخضر -> التحويل إلى الأصفر التحذيري
                    self.phase_state = "YELLOW"
                    self.remaining   = YELLOW_TIME
                    self.allocated   = YELLOW_TIME
                else:
                    # انتهاء الأصفر -> التبديل للطور التالي وحساب وقته التكيفي
                    self.phase_idx   = self._next_phase_idx()
                    self.phase_state = "GREEN"
                    green_dirs       = self.PHASES[self.phase_idx]["green"]
                    self.allocated   = self._calc_green(green_dirs)
                    self.remaining   = self.allocated
                    self.cycle_count += 1

    def get_states(self) -> dict:
        """إرجاع تقرير شامل عن حالة كل اتشارة ووقتها وطورها الحالي."""
        with self._lock:
            ph = self.PHASES[self.phase_idx]
            states = {}
            for d in ["N", "S", "E", "W"]:
                if d in ph["green"]:
                    states[d] = self.phase_state
                else:
                    states[d] = "RED"
            return {
                "id":        self.id,
                "phase":     ph["id"],
                "states":    states,
                "queues":    dict(self.queues),
                "remaining": round(self.remaining, 1),
                "allocated": round(self.allocated, 1),
                "cycles":    self.cycle_count,
                "ts":        time.time(),
            }


# =====================================================================
# استدلال نموذج الذكاء الاصطناعي على المناطق (AI Zone Inference)
# =====================================================================
def detect_zones(frame, model, splitter: ZoneSplitter) -> dict:
    """
    استخراج المركبات من كل منطقة عبر نموذج YOLO.
    يتعرف تلقائياً على أصناف المركبات سواء كان النموذج COCO أو VisDrone المخصص للكاميرات العلوية.
    """
    zones = splitter.split(frame)
    counts = {}

    model_names = model.names if hasattr(model, 'names') else {}
    target_classes = []
    vehicle_keywords = {'car', 'bus', 'truck', 'van', 'motor', 'motorcycle', 'vehicle'}

    for cls_id, name in model_names.items():
        if any(vk in name.lower() for vk in vehicle_keywords):
            target_classes.append(cls_id)

    if not target_classes:
        target_classes = list(TARGET_CLASSES.keys())

    for name, roi in zones.items():
        if roi.size == 0:
            counts[name] = 0
            continue
        results = model(roi, imgsz=IMGSZ, conf=0.15, verbose=False, classes=target_classes)
        boxes = results[0].boxes
        counts[name] = len(boxes) if boxes is not None else 0
    return counts


# =====================================================================
# طبقة التواصل التسلسلي مع ESP32 (Hardware Serial Layer)
# =====================================================================
class SerialOutput:
    """
    إرسال بيانات الإشارات إلى متحكمات ESP32 عبر بروتوكول تسلسلي خفيف:
      PH:A,N:G,S:G,E:R,W:R,T:12.5\n
    """
    SHORT = {"GREEN": "G", "YELLOW": "Y", "RED": "R"}

    def __init__(self, port: str = None, baud: int = 115200):
        self.ser = None
        if port:
            try:
                import serial
                self.ser = serial.Serial(port, baud, timeout=1)
                print(f"✅ تم الاتصال بمنفذ Serial بنجاح: {port} @ {baud}")
            except Exception as e:
                print(f"⚠️  تعذر فتح منفذ Serial ({e})، سيتم الاكتفاء بالإخراج على Terminal.")

    def send(self, info: dict):
        """تجهيز وبث الأمر التسلسلي."""
        s = info["states"]
        line = (
            f"PH:{info['phase']},"
            f"N:{self.SHORT[s['N']]},"
            f"S:{self.SHORT[s['S']]},"
            f"E:{self.SHORT[s['E']]},"
            f"W:{self.SHORT[s['W']]},"
            f"T:{info['remaining']}\n"
        )
        if self.ser and self.ser.is_open:
            self.ser.write(line.encode())


# =====================================================================
# خادم واجهة الويب التفاعلية (Flask Web Dashboard)
# =====================================================================
_web_state = {"data": {}}

def start_web_server(port: int = 8181):
    """تشغيل خادم الويب في خلفية النظام (Background Thread)."""
    try:
        from flask import Flask, jsonify, Response
        app = Flask(__name__)

        HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8">
  <title>نظام إدارة التقاطع الذكي</title>
  <meta http-equiv="refresh" content="1">
  <style>
    body { background:#0e1117; color:#eee; font-family:'Segoe UI',Tahoma,sans-serif; text-align:center; padding:20px; margin:0; }
    h2 { color:#00d2ff; margin-bottom:5px; }
    .subtitle { color:#888; font-size:0.9rem; margin-bottom:25px; }
    .grid { display:flex; justify-content:center; gap:20px; margin:20px auto; flex-wrap:wrap; max-width:800px; }
    .box {
      width:140px; height:140px; border-radius:14px;
      display:flex; flex-direction:column; align-items:center;
      justify-content:center; font-size:1.1rem; font-weight:bold;
      border: 3px solid #222; transition: all .3s;
    }
    .GREEN  { background:rgba(46,204,64,0.15); border-color:#2ecc40; color:#2ecc40; box-shadow:0 0 25px rgba(46,204,64,0.4); }
    .YELLOW { background:rgba(255,220,0,0.15); border-color:#ffdc00; color:#ffdc00; box-shadow:0 0 25px rgba(255,220,0,0.4); }
    .RED    { background:rgba(255,65,54,0.15); border-color:#ff4136; color:#ff4136; box-shadow:0 0 25px rgba(255,65,54,0.4); }
    .dir { font-size:1.6rem; margin-bottom:4px; }
    .count { font-size:0.9rem; margin-top:8px; color:#ddd; font-weight:normal; }
    .info { margin-top:25px; color:#9ab; font-size:1rem; }
    .timer { font-size:3.5rem; color:#00d2ff; margin:10px 0; font-weight:bold; }
  </style>
</head>
<body>
  <h2>🚦 لوحة تحكم التقاطع التكيفي</h2>
  <div class="subtitle">Smart Adaptive Traffic Light Controller (v2)</div>
  <div class="grid" id="signals"></div>
  <div class="timer" id="timer">--</div>
  <div class="info" id="info">جاري استقبال البيانات...</div>
  <script>
    const DIRS = {N:'⬆️ الشمال', S:'⬇️ الجنوب', E:'➡️ الشرق', W:'⬅️ الغرب'};
    async function update() {
      try {
        const r = await fetch('/api/state');
        const d = await r.json();
        const grid = document.getElementById('signals');
        grid.innerHTML = '';
        for (const [dir, label] of Object.entries(DIRS)) {
          const st = d.states[dir] || 'RED';
          const q  = d.queues[dir] || 0;
          grid.innerHTML += `
            <div class="box ${st}">
              <span class="dir">${label}</span>
              <span>${st}</span>
              <span class="count">🚗 ${q} مركبات</span>
            </div>`;
        }
        document.getElementById('info').innerHTML =
          `الطور الحالي: <b>Phase ${d.phase}</b> &nbsp;|&nbsp; 
           الدورة: <b>#${d.cycles}</b> &nbsp;|&nbsp; 
           إجمالي المركبات في الطابور: <b>${Object.values(d.queues).reduce((a,b)=>a+b,0)}</b>`;
        document.getElementById('timer').textContent = d.remaining + 's';
      } catch(e) {}
    }
    update();
    setInterval(update, 800);
  </script>
</body>
</html>"""

        @app.route("/")
        def index():
            return Response(HTML, mimetype="text/html")

        @app.route("/api/state")
        def api_state():
            return jsonify(_web_state.get("data", {}))

        app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)
    except Exception as e:
        print(f"⚠️ خطأ في خادم الويب: {e}")


# =====================================================================
# الدالة الرئيسية ونقطة التشغيل (Main Loop)
# =====================================================================
def main():
    parser = argparse.ArgumentParser(description="Smart Traffic Controller v2")
    parser.add_argument("--camera",   type=int,   default=0,      help="رقم الكاميرا المتصلة (0, 1, 2...)")
    parser.add_argument("--video",    type=str,   default="",     help="مسار ملف فيديو اختباري")
    parser.add_argument("--model",    type=str,   default="yolov8n_visdrone_ncnn_model", help="مسار نموذج NCNN")
    parser.add_argument("--serial",   type=str,   default="",     help="منفذ التواصل مع ESP32 مثل /dev/ttyUSB0")
    parser.add_argument("--baud",     type=int,   default=115200, help="سرعة الـ Serial")
    parser.add_argument("--web",      action="store_true",        help="تشغيل خادم الويب")
    parser.add_argument("--web-port", type=int,   default=8181,   help="رقم منفذ صفحة الويب")
    parser.add_argument("--show",     action="store_true",        help="عرض نافذة الفيديو المرئي")
    parser.add_argument("--margin",   type=float, default=0.18,   help="نسبة استبعاد مركز التقاطع الافتراضية")
    parser.add_argument("--config",   type=str,   default="",     help="مسار ملف الإعدادات zone_config.json")
    parser.add_argument("--id",       type=str,   default="INT_1",help="معرّف التقاطع")
    args = parser.parse_args()

    print("=" * 60)
    print("🚦 Smart Traffic Controller v2 — Single Intersection MVP")
    print("=" * 60)

    # 1. تحميل نموذج الذكاء الاصطناعي
    model_path = os.path.join(BASE_DIR, args.model)
    if not os.path.exists(model_path):
        fallback_model = os.path.join(BASE_DIR, "yolo11n_ncnn_model")
        if os.path.exists(fallback_model):
            print(f"ℹ️  استخدام النموذج الاحتياطي: {fallback_model}")
            model_path = fallback_model
        else:
            print(f"❌ لم يتم العثور على النموذج: {model_path}")
            sys.exit(1)

    print(f"🔄 جاري تحميل النموذج: {model_path}...")
    model = YOLO(model_path, task="detect")
    print("✅ تم تحميل النموذج بنجاح.")

    # 2. تهيئة مصدر الفيديو
    src = args.video if args.video else args.camera
    cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        print(f"❌ تعذر فتح مصدر الفيديو: {src}")
        sys.exit(1)

    fw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    fh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"📷 أبعاد الفيديو المصدر: {fw}×{fh}")

    # 3. تهيئة مقسم المناطق والمتحكم
    splitter = ZoneSplitter.from_config(fw, fh, config_path=args.config, fallback_margin=args.margin)
    ctrl = IntersectionController(intersection_id=args.id)
    ser_out = SerialOutput(port=args.serial or None, baud=args.baud)

    # 4. تشغيل واجهة الويب في خلفية النظام إن طُلبت
    if args.web:
        wt = threading.Thread(target=start_web_server, args=(args.web_port,), daemon=True)
        wt.start()
        print(f"🌐 لوحة مراقبة الويب متاحة على: http://localhost:{args.web_port}")

    if args.show:
        cv2.namedWindow("Traffic Controller v2", cv2.WINDOW_NORMAL)

    print("\n▶️  النظام يعمل الآن بنجاح! اضغط Ctrl+C للإيقاف...\n")

    fps_timer = time.time()
    frame_count = 0
    fps = 0.0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                if args.video:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                break

            frame_count += 1
            t_now = time.time()

            # حساب معدل الإطارات في الثانية (FPS)
            if t_now - fps_timer >= 2.0:
                fps = frame_count / (t_now - fps_timer)
                frame_count = 0
                fps_timer = t_now

            # تحليل المناطق وتحديث العدادات
            counts = detect_zones(frame, model, splitter)
            ctrl.update_queues(counts)
            ctrl.step()

            info = ctrl.get_states()
            _web_state["data"] = info

            # إرسال التحديث لـ ESP32
            ser_out.send(info)

            # طباعة ملخص تشغيلي مباشر في الطرفية (Terminal)
            st = info["states"]
            q  = info["queues"]
            SYM = {"GREEN": "🟢", "YELLOW": "🟡", "RED": "🔴"}
            line = (
                f"[{info['phase']}] "
                f"N:{SYM[st['N']]}({q.get('N',0)})  "
                f"S:{SYM[st['S']]}({q.get('S',0)})  "
                f"E:{SYM[st['E']]}({q.get('E',0)})  "
                f"W:{SYM[st['W']]}({q.get('W',0)})  "
                f"⏱{info['remaining']}s  "
                f"FPS:{fps:.1f}"
            )
            print(f"\r{line:<90}", end="", flush=True)

            # عرض الإطار المرئي إن تم تفعيله
            if args.show:
                disp = splitter.draw_zones(frame.copy())
                for d, (y1, y2, x1, x2) in splitter.rois.items():
                    state = info["states"][d]
                    color = {"GREEN": (0, 220, 0), "YELLOW": (0, 220, 255), "RED": (0, 0, 220)}[state]
                    overlay = disp[y1:y2, x1:x2].copy()
                    cv2.rectangle(overlay, (0, 0), (overlay.shape[1], overlay.shape[0]), color, -1)
                    cv2.addWeighted(overlay, 0.25, disp[y1:y2, x1:x2], 0.75, 0, disp[y1:y2, x1:x2])
                    cv2.putText(disp, f"{d}: {state[0]} ({q.get(d, 0)})", (x1 + 8, y1 + 35),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                cv2.imshow("Traffic Controller v2", disp)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break

    except KeyboardInterrupt:
        print("\n\n🛑 تم إيقاف النظام يدوياً.")
    finally:
        cap.release()
        if args.show:
            cv2.destroyAllWindows()
        print("🧹 تم تحرير الموارد بنجاح.")


if __name__ == "__main__":
    main()
