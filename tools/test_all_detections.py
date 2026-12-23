#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
سكربت اختبار شامل يعرض جميع الأصناف (Classes) التي يستطيع نموذج YOLO التقاطها
مع اسم الصنف ونسبة الثقة/الاحتمال (%) على الشاشة وفي الطرفية.

الاستخدام:
  python tools/test_all_detections.py --camera 0
  python tools/test_all_detections.py --video samples/test_intersection.mp4
  python tools/test_all_detections.py --image صورة.jpg
  python tools/test_all_detections.py --video samples/test_intersection.mp4 --no-show
"""

import os
import sys
import time
import argparse
from collections import Counter
import cv2
from ultralytics import YOLO

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # جذر المشروع

# ألوان مميزة للأصناف المختلفة
PALETTE = [
    (0, 230, 120),
    (255, 180, 0),
    (0, 180, 255),
    (255, 80, 180),
    (120, 255, 80),
    (80, 120, 255),
    (255, 220, 80),
    (200, 100, 255),
]


def draw_and_collect_detections(frame, result, names: dict):
    """رسم مربعات جميع الأصناف المكتشفة وإرجاع قائمة التفاصيل وملخص الأعداد."""
    boxes = result.boxes
    detections = []
    counts = Counter()

    if boxes is None or len(boxes) == 0:
        return frame, detections, counts

    xyxy_list = boxes.xyxy.cpu().numpy().astype(int)
    cls_list = boxes.cls.int().tolist()
    conf_list = boxes.conf.cpu().numpy().tolist()

    for (x1, y1, x2, y2), cls_id, conf in zip(xyxy_list, cls_list, conf_list):
        cls_name = names.get(cls_id, str(cls_id))
        pct = round(conf * 100, 1)
        counts[cls_name] += 1
        detections.append((cls_name, pct))

        color = PALETTE[cls_id % len(PALETTE)]
        label = f"{cls_name} {int(round(pct))}%"

        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
        tag_y1 = max(0, y1 - th - 8)
        cv2.rectangle(frame, (x1, tag_y1), (x1 + tw + 8, y1), color, -1)
        cv2.putText(
            frame, label, (x1 + 4, max(th + 2, y1 - 4)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (10, 15, 20), 2, cv2.LINE_AA
        )

    return frame, detections, counts


def print_terminal_summary(detections: list, counts: Counter, fps: float = None):
    """طباعة ملخص الأصناف المكتشفة ونسب الثقة في الطرفية."""
    total = len(detections)
    if total == 0:
        summary = "لا توجد عناصر مكتشفة"
    else:
        counts_str = ", ".join(f"{name}: {cnt}" for name, cnt in counts.most_common())
        details_str = " | ".join(f"{name} ({pct}%)" for name, pct in detections[:8])
        if len(detections) > 8:
            details_str += f" ... (+{len(detections) - 8})"
        summary = f"الإجمالي: {total} [{counts_str}] -> {details_str}"

    if fps is not None:
        print(f"\rFPS: {fps:.1f} | {summary:<100}", end="", flush=True)
    else:
        print(summary)


def main():
    parser = argparse.ArgumentParser(description="اختبار شامل لجميع الأصناف المكتشفة في YOLO")
    parser.add_argument("--camera", type=int, default=0, help="رقم الكاميرا")
    parser.add_argument("--video", type=str, default="", help="مسار ملف فيديو")
    parser.add_argument("--image", type=str, default="", help="مسار صورة")
    parser.add_argument("--model", type=str, default="models/masar_visdrone_best_ncnn_model", help="مجلد النموذج")
    parser.add_argument("--conf", type=float, default=0.15, help="حد الثقة الأدنى (0.0 - 1.0)")
    parser.add_argument("--imgsz", type=int, default=None, help="حجم صورة الإدخال (512 افتراضياً؛ نموذج Roboflow بياخد 640 لحاله)")
    parser.add_argument("--no-show", action="store_true", help="تعطيل نافذة العرض والاكتفاء بالطرفية")
    args = parser.parse_args()

    model_path = os.path.join(BASE_DIR, args.model) if not os.path.isabs(args.model) else args.model
    if not os.path.exists(model_path):
        print(f"❌ النموذج غير موجود: {model_path}")
        sys.exit(1)

    model = YOLO(model_path, task="detect")
    sys.path.insert(0, BASE_DIR)
    from traffic_controller import onnx_input_size  # نفس منطق الكود الأساسي للحجم الثابت
    args.imgsz = onnx_input_size(model_path) or args.imgsz or 512
    print(f"✅ تم تحميل النموذج: {model_path}  (imgsz={args.imgsz}, conf={args.conf})")
    print(f"📋 الأصناف المدعومة ({len(model.names)}): {dict(model.names)}")

    win = "All YOLO Detections - [Q] Quit"
    if not args.no_show:
        cv2.namedWindow(win, cv2.WINDOW_NORMAL)

    if args.image:
        frame = cv2.imread(args.image)
        if frame is None:
            print(f"❌ تعذر قراءة الصورة: {args.image}")
            sys.exit(1)
        res = model(frame, imgsz=args.imgsz, conf=args.conf, verbose=False)[0]
        out, detections, counts = draw_and_collect_detections(frame.copy(), res, model.names)
        print_terminal_summary(detections, counts)

        if not args.no_show:
            cv2.putText(out, f"Total Detections: {len(detections)}", (15, 35),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 255), 2)
            cv2.imshow(win, out)
            cv2.waitKey(0)
            cv2.destroyAllWindows()
        return

    src = args.video if args.video else args.camera
    cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        print(f"❌ تعذر فتح المصدر: {src}")
        sys.exit(1)

    prev_t = time.time()
    fps = 0.0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                if args.video:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                break

            now = time.time()
            dt = now - prev_t
            prev_t = now
            if dt > 0:
                fps = 0.9 * fps + 0.1 * (1.0 / dt) if fps > 0 else (1.0 / dt)

            res = model(frame, imgsz=args.imgsz, conf=args.conf, verbose=False)[0]
            out, detections, counts = draw_and_collect_detections(frame.copy(), res, model.names)
            print_terminal_summary(detections, counts, fps=fps)

            if not args.no_show:
                cv2.putText(
                    out, f"Detections: {len(detections)} | FPS: {fps:.1f}", (15, 35),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 255, 255), 2, cv2.LINE_AA
                )
                cv2.imshow(win, out)
                if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q"), 27):
                    break
    except KeyboardInterrupt:
        print("\n🛑 تم الإيقاف يدوياً.")
    finally:
        cap.release()
        if not args.no_show:
            cv2.destroyAllWindows()
        print()


if __name__ == "__main__":
    main()
