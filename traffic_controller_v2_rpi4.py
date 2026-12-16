#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
نظام الإشارة المرورية الذكية التكيفية — نسخة Raspberry Pi 4 المُحسّنة (v2 RPi4)
Smart Traffic Controller v2 — Raspberry Pi 4 Optimized Edition

التحسينات المخصصة لـ Raspberry Pi 4:
1. تقليل أبعاد الاستدلال (imgsz=320 افتراضياً بدلاً من 640) لتخفيف الحمل على المعالج والذاكرة.
2. تخطي الإطارات (Frame Skipping): معالجة إطار واحد كل 3 إطارات (--skip 3) باستخدام cap.grab()
   للتخلص من الإطارات المتراكمة في المخزن المؤقت (Buffer) ومنع تكدس الصور والتأخير (Backlog/Delay).
3. تقليل حجم المخزن المؤقت للكاميرا (CAP_PROP_BUFFERSIZE = 1) لقراءة أحدث إطار دائماً.
4. الحفاظ على تشغيل نموذج NCNN واستمرار تحديث مؤقت الإشارات (ctrl.step) في الزمن الحقيقي.
"""

import os
import sys
import time
import argparse
import cv2
from ultralytics import YOLO

from traffic_controller_v2 import (
    BASE_DIR,
    TARGET_CLASSES,
    ZoneSplitter,
    IntersectionController,
)


def detect_zones_rpi4(frame, model, splitter: ZoneSplitter, imgsz: int = 320, conf: float = 0.25) -> dict:
    """استدلال YOLO بدقة وحد ثقة مخصصين لـ Raspberry Pi 4 وحساب المركبات في كل منطقة."""
    counts = {name: 0 for name in splitter.rois}

    model_names = model.names if hasattr(model, "names") else {}
    vehicle_keywords = {"car", "bus", "truck", "van", "motor", "motorcycle", "vehicle"}
    target_classes = [
        cls_id for cls_id, name in model_names.items()
        if any(vk in name.lower() for vk in vehicle_keywords)
    ] or list(TARGET_CLASSES.keys())

    results = model(frame, imgsz=imgsz, conf=conf, verbose=False, classes=target_classes)
    boxes = results[0].boxes
    if boxes is None or len(boxes) == 0:
        return counts

    for x1, y1, x2, y2 in boxes.xyxy.cpu().numpy():
        cx = (x1 + x2) * 0.5
        cy = (y1 + y2) * 0.5
        for name, (zy1, zy2, zx1, zx2) in splitter.rois.items():
            if zx1 <= cx <= zx2 and zy1 <= cy <= zy2:
                counts[name] += 1
                break

    return counts


def main():
    parser = argparse.ArgumentParser(description="Smart Traffic Controller v2 (Raspberry Pi 4 Optimized)")
    parser.add_argument("--camera", type=int, default=0, help="رقم الكاميرا المتصلة (0, 1, 2...)")
    parser.add_argument("--video", type=str, default="", help="مسار ملف فيديو اختباري")
    parser.add_argument("--model", type=str, default="masar_visdrone_best_ncnn_model", help="مسار نموذج NCNN")
    parser.add_argument("--show", action="store_true", help="عرض نافذة الفيديو المرئي")
    parser.add_argument("--margin", type=float, default=0.18, help="نسبة استبعاد مركز التقاطع الافتراضية")
    parser.add_argument("--config", type=str, default="", help="مسار ملف الإعدادات zone_config.json")
    parser.add_argument("--id", type=str, default="INT_1", help="معرّف التقاطع")
    parser.add_argument("--imgsz", type=int, default=320, help="دقة الاستدلال لنموذج YOLO (افتراضياً 320 لـ RPi 4)")
    parser.add_argument("--skip", type=int, default=3, help="معالجة إطار واحد من كل N إطارات (افتراضياً 3)")
    parser.add_argument("--conf", type=float, default=0.25, help="حد الثقة الأدنى لاكتشاف المركبات")
    args = parser.parse_args()

    skip_n = max(1, args.skip)

    print("=" * 64)
    print("🚦 Smart Traffic Controller v2 — Raspberry Pi 4 Optimized")
    print(f"⚙️  imgsz={args.imgsz} | skip=1/{skip_n} | conf={args.conf}")
    print("=" * 64)

    model_path = os.path.join(BASE_DIR, args.model) if not os.path.isabs(args.model) else args.model
    if not os.path.exists(model_path):
        print(f"❌ لم يتم العثور على النموذج: {model_path}")
        sys.exit(1)

    print(f"🔄 جاري تحميل النموذج: {model_path}...")
    model = YOLO(model_path, task="detect")
    print("✅ تم تحميل النموذج بنجاح.")

    src = args.video if args.video else args.camera
    cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        print(f"❌ تعذر فتح مصدر الفيديو: {src}")
        sys.exit(1)

    # تقليل حجم المخزن المؤقت للكاميرا لمنع تراكم الإطارات القديمة
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    fw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    fh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"📷 أبعاد الفيديو المصدر: {fw}×{fh}")

    splitter = ZoneSplitter.from_config(fw, fh, config_path=args.config, fallback_margin=args.margin)
    ctrl = IntersectionController(intersection_id=args.id)

    if args.show:
        cv2.namedWindow("Traffic Controller v2 (RPi4)", cv2.WINDOW_NORMAL)

    print("\n▶️  النظام يعمل الآن (وضع RPi 4 الخفيف)! اضغط Ctrl+C للإيقاف...\n")

    fps_timer = time.time()
    processed_count = 0
    frame_idx = 0
    fps = 0.0

    try:
        while True:
            frame_idx += 1

            # تخطي الإطارات غير المطلوبة باستخدام grab() بدون فك تشفيرها لتخفيف الحمل
            if (frame_idx - 1) % skip_n != 0:
                grabbed = cap.grab()
                if not grabbed:
                    if args.video:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue
                    break
                ctrl.step()
                continue

            ret, frame = cap.read()
            if not ret:
                if args.video:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                break

            processed_count += 1
            t_now = time.time()

            if t_now - fps_timer >= 2.0:
                fps = processed_count / (t_now - fps_timer)
                processed_count = 0
                fps_timer = t_now

            counts = detect_zones_rpi4(frame, model, splitter, imgsz=args.imgsz, conf=args.conf)
            ctrl.update_queues(counts)
            ctrl.step()

            info = ctrl.get_states()
            st = info["states"]
            q = info["queues"]
            sym = {"GREEN": "🟢", "YELLOW": "🟡", "RED": "🔴"}
            line = (
                f"[{info['phase']}] " 
                f"N:{sym[st['N']]}({q.get('N', 0)})  "
                f"S:{sym[st['S']]}({q.get('S', 0)})  "
                f"E:{sym[st['E']]}({q.get('E', 0)})  "
                f"W:{sym[st['W']]}({q.get('W', 0)})  "
                f"⏱{info['remaining']}s  "
                f"FPS:{fps:.1f}"
            )
            print(f"\r{line:<90}", end="", flush=True)

            if args.show:
                disp = splitter.draw_zones(frame.copy())
                for d, (y1, y2, x1, x2) in splitter.rois.items():
                    state = info["states"][d]
                    color = {"GREEN": (0, 220, 0), "YELLOW": (0, 220, 255), "RED": (0, 0, 220)}[state]
                    overlay = disp[y1:y2, x1:x2].copy()
                    cv2.rectangle(overlay, (0, 0), (overlay.shape[1], overlay.shape[0]), color, -1)
                    cv2.addWeighted(overlay, 0.25, disp[y1:y2, x1:x2], 0.75, 0, disp[y1:y2, x1:x2])
                    cv2.putText(
                        disp, f"{d}: {state[0]} ({q.get(d, 0)})", (x1 + 8, y1 + 35),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2
                    )
                cv2.imshow("Traffic Controller v2 (RPi4)", disp)
                if cv2.waitKey(1) & 0xFF == ord("q"):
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
