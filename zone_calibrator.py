#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
أداة ضبط وتعيير مناطق التقاطع التفاعلية (Zone Calibrator Pro)
Interactive Zone Calibration Tool for Overhead Intersection Cameras

الوصف:
تتيح هذه الأداة للمستخدم رسم وتحديد مناطق الإشارات الأربع (BR / TL / BL / TR)
بشكل حر ومباشر باستخدام الماوس على أي صورة أو فيديو تقاطع علوي:
1. يختار المستخدم الاتجاه بالضغط على الأرقام [1, 2, 3, 4].
2. ينقر ويسحب بالماوس (Click & Drag) لرسم وتحديد المربع المطلوب بدقة.
3. يمكن اختبار كشف المركبات فورياً بالضغط على زر [Y].
4. تحفظ الإعدادات في zone_config.json بنسب مئوية (Normalized Coordinates)
   لتعمل تلقائياً مع أي دقة كاميرا مستخدمة في المشروع.
"""

import os
import sys
import json
import argparse
import numpy as np
import cv2

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ألوان التمييز لكل منطقة (منطقة لكل إشارة، بنفس ترتيب الأردوينو)
ZONE_COLORS = {
    "BR": (0, 100, 255),   # برتقالي: أسفل يمين
    "TL": (0, 240, 50),    # أخضر: أعلى يسار
    "BL": (0, 220, 255),   # أصفر: أسفل يسار
    "TR": (255, 180, 0),   # سماوي: أعلى يمين
}

# على الصورة تظهر المفاتيح فقط (OpenCV لا يكتب العربي)، والأسماء في "labels" بالملف
ZONE_LABELS = {
    "BR": "BR [1]",
    "TL": "TL [2]",
    "BL": "BL [3]",
    "TR": "TR [4]"
}
ZONE_KEYS = {ord('1'): "BR", ord('2'): "TL", ord('3'): "BL", ord('4'): "TR"}
# مفاتيح الملفات القديمة (N/S/E/W) → مفاتيح الإشارات
OLD_KEYS = {"S": "BR", "N": "TL", "W": "BL", "E": "TR"}

# حالة الأداة التفاعلية ومواقع المؤشر
state = {
    "active_zone": "BR",
    "drawing": False,
    "start_pt": (0, 0),
    "current_pt": (0, 0),
    # إحداثيات نسبية افتراضية [x1, y1, x2, y2]
    "norm_rois": {
        "BR": [0.28, 0.72, 0.72, 1.00],
        "TL": [0.28, 0.00, 0.72, 0.28],
        "BL": [0.00, 0.25, 0.25, 0.75],
        "TR": [0.75, 0.25, 1.00, 0.75],
    },
    # أسماء الاتجاهات (عدّلها في zone_config.json كما تريد، وتظهر في لوحة الويب)
    "labels": {"BR": "أسفل يمين", "TL": "أعلى يسار", "BL": "أسفل يسار", "TR": "أعلى يمين"},
    "yolo_counts": {},
    "saved": False
}


def is_video_file(path: str) -> bool:
    """التحقق مما إذا كان الملف المدخل ملف فيديو."""
    video_exts = ('.mp4', '.avi', '.mkv', '.mov', '.flv', '.wmv', '.webm', '.m4v')
    return path.lower().endswith(video_exts)


def load_existing_config(path: str):
    """استرجاع الإعدادات المحفوظة مسبقاً إن وجدت في المشروع."""
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if "norm_rois" in cfg:
                for k, v in cfg["norm_rois"].items():
                    k = OLD_KEYS.get(k, k)
                    if k in ZONE_COLORS:
                        state["norm_rois"][k] = v
                for k, v in cfg.get("labels", {}).items():
                    k = OLD_KEYS.get(k, k)
                    if k in ZONE_COLORS:
                        state["labels"][k] = v
                print(f"✅ تم استرجاع التحديدات السابقة من: {os.path.basename(path)}")
        except Exception as e:
            print(f"⚠️  تعذر قراءة الإعدادات السابقة: {e}")


def save_config(w: int, h: int, path: str):
    """
    حفظ الإعدادات في ملف JSON:
    - norm_rois: إحداثيات نسبية (0.0 إلى 1.0) للتوافق مع أي دقة شاشة.
    - rois: إحداثيات مطلقة بالبكسل للدقة الحالية.
    """
    abs_rois = {}
    for z, r in state["norm_rois"].items():
        x1 = int(r[0] * w)
        y1 = int(r[1] * h)
        x2 = int(r[2] * w)
        y2 = int(r[3] * h)
        abs_rois[z] = {"x1": x1, "y1": y1, "x2": x2, "y2": y2}

    cfg = {
        "labels": state["labels"],
        "norm_rois": state["norm_rois"],
        "rois": abs_rois,
        "calibrated_resolution": {"width": w, "height": h}
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    state["saved"] = True
    print(f"\n✅ تم حفظ التحديد الجديد بنجاح في: {path}")


def mouse_callback(event, x, y, flags, param):
    """دالة معالجة أحداث النقر والسحب بالماوس لرسم المربعات التفاعلية."""
    w, h = param["w"], param["h"]
    z = state["active_zone"]

    if event == cv2.EVENT_LBUTTONDOWN:
        # بدء عملية السحب
        state["drawing"] = True
        state["start_pt"] = (x, y)
        state["current_pt"] = (x, y)
        state["saved"] = False

    elif event == cv2.EVENT_MOUSEMOVE:
        # تحديث أبعاد المربع أثناء السحب
        if state["drawing"]:
            state["current_pt"] = (x, y)

    elif event == cv2.EVENT_LBUTTONUP:
        # إنهاء السحب وحساب الإحداثيات النسبية
        if state["drawing"]:
            state["drawing"] = False
            x1 = min(state["start_pt"][0], x)
            x2 = max(state["start_pt"][0], x)
            y1 = min(state["start_pt"][1], y)
            y2 = max(state["start_pt"][1], y)

            if (x2 - x1) > 10 and (y2 - y1) > 10:
                state["norm_rois"][z] = [
                    round(max(0.0, min(1.0, x1 / w)), 4),
                    round(max(0.0, min(1.0, y1 / h)), 4),
                    round(max(0.0, min(1.0, x2 / w)), 4),
                    round(max(0.0, min(1.0, y2 / h)), 4)
                ]
                print(f"🎯 تم ضبط {ZONE_LABELS[z]}: {state['norm_rois'][z]}")


def run_yolo(frame, model_path="masar_visdrone_best_ncnn_model"):
    """تشغيل نموذج YOLO تجريبياً لعد المركبات والتأكد من صحة التعيير."""
    model_full = os.path.join(BASE_DIR, model_path)
    if not os.path.exists(model_full):
        print(f"⚠️ النموذج غير موجود: {model_full}")
        return
    try:
        from ultralytics import YOLO
        h, w = frame.shape[:2]
        print("🔄 جاري فحص المركبات عبر YOLO...")
        model = YOLO(model_full, task="detect")

        target_classes = []
        vehicle_keywords = {'car', 'bus', 'truck', 'van', 'motor', 'motorcycle', 'vehicle'}
        for cls_id, name in model.names.items():
            if any(vk in name.lower() for vk in vehicle_keywords):
                target_classes.append(cls_id)
        if not target_classes:
            target_classes = [2, 3, 5, 7]

        counts = {}
        for name, norm in state["norm_rois"].items():
            x1, y1 = int(norm[0] * w), int(norm[1] * h)
            x2, y2 = int(norm[2] * w), int(norm[3] * h)
            roi = frame[y1:y2, x1:x2]
            if roi.size == 0:
                counts[name] = 0
                continue
            res = model(roi, imgsz=512, conf=0.15, verbose=False, classes=target_classes)
            cnt = len(res[0].boxes) if res[0].boxes else 0
            counts[name] = cnt
            print(f"  {ZONE_LABELS[name]}: {cnt} مركبة")
        state["yolo_counts"] = counts
    except Exception as e:
        print(f"❌ خطأ YOLO: {e}")


def run_calibrator(source, model_path="masar_visdrone_best_ncnn_model"):
    """تشغيل الواجهة الرسومية لأداة التعيير."""
    WIN = "Zone Calibrator Pro - Drag with Mouse"

    cap = None
    if isinstance(source, str) and os.path.isfile(source):
        if is_video_file(source):
            cap = cv2.VideoCapture(source)
            if not cap.isOpened():
                print(f"❌ تعذر فتح ملف الفيديو: {source}")
                sys.exit(1)
            ret, frame_orig = cap.read()
            if not ret:
                print(f"❌ تعذر قراءة الإطار من الفيديو: {source}")
                sys.exit(1)
        else:
            frame_orig = cv2.imread(source)
            if frame_orig is None:
                print(f"❌ تعذر قراءة ملف الصورة: {source}")
                sys.exit(1)
    else:
        cap = cv2.VideoCapture(source)
        if not cap.isOpened():
            print(f"❌ تعذر الاتصال بالكاميرا: {source}")
            sys.exit(1)
        ret, frame_orig = cap.read()
        if not ret:
            print("❌ لا يوجد إطار متاح من الكاميرا")
            sys.exit(1)

    h, w = frame_orig.shape[:2]
    cfg_path = os.path.join(BASE_DIR, "zone_config.json")
    load_existing_config(cfg_path)

    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    cv2.imshow(WIN, frame_orig)
    cv2.setMouseCallback(WIN, mouse_callback, {"w": w, "h": h})

    print("=" * 60)
    print("🖱️  دليل تعيير المناطق:")
    print("  1- اضغط رقم المنطقة: [1]=BR أسفل يمين, [2]=TL أعلى يسار, [3]=BL أسفل يسار, [4]=TR أعلى يمين")
    print("  2- انقر واسحب بالماوس (Click & Drag) لرسم المربع المناسب.")
    print("  3- اضغط [Y] لتجربة فحص YOLO على المناطق المحددة.")
    print("  4- اضغط [S] لحفظ الإعدادات في zone_config.json.")
    print("  5- اضغط [Q] للخروج.")
    print("=" * 60)

    while True:
        if cap:
            ret, frame_orig = cap.read()
            if not ret:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ret, frame_orig = cap.read()

        disp = frame_orig.copy()
        overlay = disp.copy()

        # رسم المربعات الحالية مع ألوانها
        for z_name, norm in state["norm_rois"].items():
            x1, y1 = int(norm[0] * w), int(norm[1] * h)
            x2, y2 = int(norm[2] * w), int(norm[3] * h)
            col = ZONE_COLORS[z_name]
            is_active = (z_name == state["active_zone"])

            cv2.rectangle(overlay, (x1, y1), (x2, y2), col, -1)
            thickness = 3 if is_active else 1
            cv2.rectangle(disp, (x1, y1), (x2, y2), col, thickness)

            cnt = state["yolo_counts"].get(z_name, "--")
            tag = f"{ZONE_LABELS[z_name]} ({cnt})"
            (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            cv2.rectangle(disp, (x1, max(0, y1 - 22)), (x1 + tw + 10, max(22, y1)), col, -1)
            cv2.putText(disp, tag, (x1 + 5, max(15, y1 - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)

        cv2.addWeighted(overlay, 0.25, disp, 0.75, 0, disp)

        # رسم المربع أثناء السحب بالماوس
        if state["drawing"]:
            sx, sy = state["start_pt"]
            cx, cy = state["current_pt"]
            cur_col = ZONE_COLORS[state["active_zone"]]
            cv2.rectangle(disp, (sx, sy), (cx, cy), cur_col, 2)
            cv2.putText(disp, f"Drawing {state['active_zone']}...", (sx, max(20, sy - 10)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, cur_col, 1)

        # شريط المعلومات العلوي
        cv2.rectangle(disp, (0, 0), (w, 36), (20, 24, 30), -1)
        active_str = f"SELECTED: {ZONE_LABELS[state['active_zone']]}"
        cv2.putText(disp, active_str, (10, 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, ZONE_COLORS[state["active_zone"]], 2, cv2.LINE_AA)

        info_txt = "Press [1]=BR [2]=TL [3]=BL [4]=TR | Drag with Mouse | [Y]=YOLO [S]=Save [Q]=Quit"
        cv2.putText(disp, info_txt, (260, 23),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.43, (220, 220, 220), 1, cv2.LINE_AA)

        if state["saved"]:
            cv2.rectangle(disp, (w // 2 - 120, h - 50), (w // 2 + 120, h - 10), (0, 180, 50), -1)
            cv2.putText(disp, "CONFIG SAVED!", (w // 2 - 90, h - 23),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

        cv2.imshow(WIN, disp)

        key = cv2.waitKey(30 if cap else 50) & 0xFF
        if key in (ord('q'), ord('Q'), 27):
            break
        elif key in ZONE_KEYS:
            state["active_zone"] = ZONE_KEYS[key]
            state["saved"] = False
        elif key in (ord('y'), ord('Y')):
            run_yolo(frame_orig, model_path)
        elif key in (ord('s'), ord('S')):
            save_config(w, h, cfg_path)

    if cap:
        cap.release()
    cv2.destroyAllWindows()


def main():
    parser = argparse.ArgumentParser(description="Zone Calibrator Pro")
    parser.add_argument("--image", type=str, default="", help="مسار الصورة أو الفيديو")
    parser.add_argument("--video", type=str, default="", help="مسار الفيديو")
    parser.add_argument("--camera", type=int, default=None, help="رقم الكاميرا")
    parser.add_argument("--model", type=str, default="masar_visdrone_best_ncnn_model", help="مسار النموذج")
    args = parser.parse_args()

    if args.video:
        src = args.video
    elif args.image:
        src = args.image
    elif args.camera is not None:
        src = args.camera
    else:
        default_img = os.path.join(BASE_DIR, "smart_city/assets/samples/real_intersection.jpg")
        src = default_img if os.path.exists(default_img) else 0

    run_calibrator(src, args.model)


if __name__ == "__main__":
    main()
