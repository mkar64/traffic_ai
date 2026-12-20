#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
سكربت بسيط لاختبار نموذج YOLO ورسم مربع حول كل مركبة مع نسبة الثقة (%).

الاستخدام:
  python tools/test_yolo_boxes.py --camera 0
  python tools/test_yolo_boxes.py --video samples/test_intersection.mp4
  python tools/test_yolo_boxes.py --image صورة.jpg
  python tools/test_yolo_boxes.py --camera 0 --model models/masar_visdrone_best_ncnn_model
"""

import os
import sys
import time
import argparse
import cv2
from ultralytics import YOLO

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # جذر المشروع
VEHICLE_KEYWORDS = {"car", "bus", "truck", "van", "motor", "motorcycle", "vehicle"}


def get_vehicle_classes(model) -> list[int]:
    """استخراج أرقام أصناف المركبات تلقائياً من أسماء النموذج."""
    names = model.names if hasattr(model, "names") else {}
    classes = [
        cls_id for cls_id, name in names.items()
        if any(k in name.lower() for k in VEHICLE_KEYWORDS)
    ]
    return classes if classes else [2, 3, 5, 7]


def draw_detections(frame, result, names: dict):
    """رسم مربع حول كل مركبة مكتشفة مع اسم الصنف ونسبة التعرف (%)."""
    boxes = result.boxes
    count = 0
    if boxes is None or len(boxes) == 0:
        return frame, count

    xyxy_list = boxes.xyxy.cpu().numpy().astype(int)
    cls_list = boxes.cls.int().tolist()
    conf_list = boxes.conf.cpu().numpy().tolist()

    for (x1, y1, x2, y2), cls_id, conf in zip(xyxy_list, cls_list, conf_list):
        count += 1
        cls_name = names.get(cls_id, str(cls_id))
        pct = int(round(conf * 100))
        label = f"{cls_name} {pct}%"

        color = (0, 230, 120) if pct >= 50 else (0, 180, 255)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
        tag_y1 = max(0, y1 - th - 8)
        cv2.rectangle(frame, (x1, tag_y1), (x1 + tw + 8, y1), color, -1)
        cv2.putText(
            frame, label, (x1 + 4, max(th + 2, y1 - 4)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (10, 15, 20), 2, cv2.LINE_AA
        )

    return frame, count


def main():
    parser = argparse.ArgumentParser(description="عرض مربعات YOLO ونسبة التعرف (%)")
    parser.add_argument("--camera", type=int, default=0, help="رقم الكاميرا")
    parser.add_argument("--video", type=str, default="", help="مسار ملف فيديو")
    parser.add_argument("--image", type=str, default="", help="مسار صورة")
    parser.add_argument("--model", type=str, default="models/masar_visdrone_best_ncnn_model", help="مجلد النموذج")
    parser.add_argument("--conf", type=float, default=0.15, help="حد الثقة الأدنى (0.0 - 1.0)")
    parser.add_argument("--imgsz", type=int, default=512, help="حجم صورة الإدخال للنموذج")
    args = parser.parse_args()

    model_path = os.path.join(BASE_DIR, args.model) if not os.path.isabs(args.model) else args.model
    if not os.path.exists(model_path):
        print(f"❌ النموذج غير موجود: {model_path}")
        sys.exit(1)

    model = YOLO(model_path, task="detect")
    target_classes = get_vehicle_classes(model)
    win = "YOLO Detection & Confidence (%) - [Q] Quit"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)

    # وضع الصورة الثابتة
    if args.image:
        frame = cv2.imread(args.image)
        if frame is None:
            print(f"❌ تعذر قراءة الصورة: {args.image}")
            sys.exit(1)
        res = model(frame, imgsz=args.imgsz, conf=args.conf, classes=target_classes, verbose=False)[0]
        out, count = draw_detections(frame.copy(), res, model.names)
        cv2.putText(out, f"Vehicles: {count}", (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 255), 2)
        cv2.imshow(win, out)
        cv2.waitKey(0)
        cv2.destroyAllWindows()
        return

    # وضع الكاميرا أو الفيديو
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

            res = model(frame, imgsz=args.imgsz, conf=args.conf, classes=target_classes, verbose=False)[0]
            out, count = draw_detections(frame.copy(), res, model.names)

            cv2.putText(
                out, f"Vehicles: {count} | FPS: {fps:.1f}", (15, 35),
                cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 255, 255), 2, cv2.LINE_AA
            )
            cv2.imshow(win, out)

            if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q"), 27):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
