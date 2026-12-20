"""
سكربت بسيط ومباشر لالتقاط صور السيارات من الكاميرا وحفظها في مجلد data
لتجهيزها لاحقاً لعمل مربعات التحديد (Annotation / Bounding Boxes).
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import cv2


# ==============================================================================
# الإعدادات
# ==============================================================================

# رقم الكاميرا (0 للكاميرا الافتراضية، غيّره إلى 1 أو 2 إذا كانت لديك كاميرا أخرى)
CAMERA_INDEX: int = 1


# مجلد حفظ الصور (سيتم إنشاؤه تلقائياً باسم data)
OUTPUT_DIR: Path = Path(__file__).resolve().parent.parent / "data"   # data/ في جذر المشروع

# بادئة اسم الملف وعدد الخانات (مثال: car_0001.jpg)
FILE_PREFIX: str = "car"
INDEX_PADDING: int = 4
JPEG_QUALITY: int = 95

WINDOW_NAME: str = "Masar System - Camera Capture"


# ==============================================================================
# الدوال المساعدة
# ==============================================================================

def get_next_image_index(output_dir: Path, prefix: str) -> int:
    """إيجاد أعلى رقم موجود في المجلد للبدء من الرقم الذي يليه دون الكتابة فوق أي صورة."""
    output_dir.mkdir(parents=True, exist_ok=True)
    pattern = re.compile(rf"^{re.escape(prefix)}_(\d+)\.jpg$", re.IGNORECASE)

    max_index = 0
    for file_path in output_dir.iterdir():
        if not file_path.is_file():
            continue
        match = pattern.match(file_path.name)
        if match:
            max_index = max(max_index, int(match.group(1)))

    return max_index + 1


def save_photo(frame, output_dir: Path, prefix: str, index: int) -> tuple[bool, Path, int]:
    """حفظ الصورة بصيغة JPG مع التأكد من عدم تكرار الاسم."""
    while True:
        save_path = output_dir / f"{prefix}_{index:0{INDEX_PADDING}d}.jpg"
        if not save_path.exists():
            break
        index += 1

    success = cv2.imwrite(str(save_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY])
    return success, save_path, index + 1


def draw_hud(frame, total_count: int, session_count: int, notification: str, show_notif: bool):
    """عرض عدد الصور المحفوظة واختصارات لوحة المفاتيح على الشاشة."""
    display = frame.copy()
    h, w = display.shape[:2]

    overlay = display.copy()
    cv2.rectangle(overlay, (10, 10), (min(w - 10, 480), 82), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.55, display, 0.45, 0, display)

    cv2.putText(
        display,
        f"Saved in data/: {total_count} (+{session_count} new)",
        (20, 38),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        display,
        "[s / Space]: Capture Photo   |   [q / ESC]: Quit",
        (20, 68),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.52,
        (0, 220, 255),
        1,
        cv2.LINE_AA,
    )

    if show_notif and notification:
        cv2.rectangle(display, (10, h - 52), (min(w - 10, 400), h - 12), (0, 140, 0), -1)
        cv2.putText(
            display,
            notification,
            (20, h - 25),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )

    return display


# ==============================================================================
# التشغيل الرئيسي
# ==============================================================================

def main() -> None:
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        print(f"[خطأ] تعذر فتح الكاميرا رقم {CAMERA_INDEX}.")
        print("تأكد من توصيل الكاميرا أو غيّر CAMERA_INDEX إلى 1 أو 2.")
        sys.exit(1)

    next_index = get_next_image_index(OUTPUT_DIR, FILE_PREFIX)
    existing_count = next_index - 1
    session_count = 0

    print("الكاميرا تعمل الآن...")
    print(f"مجلد الحفظ: {OUTPUT_DIR.resolve()}")
    print("اضغط [s] أو [Space] لالتقاط صورة | اضغط [q] أو [ESC] للخروج.")

    notification = ""
    notification_until = 0.0
    cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)

    try:
        while True:
            ret, frame = cap.read()
            if not ret or frame is None:
                print("[خطأ] تعذر قراءة الإطار من الكاميرا.")
                break

            now = time.monotonic()
            key = cv2.waitKey(1) & 0xFF

            if key in (ord("q"), ord("Q"), 27):  # q أو ESC للخروج
                break
            elif key in (ord("s"), ord("S"), ord(" ")):  # s أو Space لالتقاط صورة
                success, saved_path, next_index = save_photo(
                    frame, OUTPUT_DIR, FILE_PREFIX, next_index
                )
                if success:
                    session_count += 1
                    notification = f"SAVED: {saved_path.name}"
                    notification_until = now + 1.0
                    print(f"[تم الحفظ] {saved_path}")
                else:
                    print(f"[تحذير] فشل حفظ الصورة: {saved_path}")

            display = draw_hud(
                frame,
                existing_count + session_count,
                session_count,
                notification,
                now < notification_until,
            )
            cv2.imshow(WINDOW_NAME, display)

    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        cv2.destroyAllWindows()
        print(f"\nتم الإغلاق. إجمالي الصور الجديدة المحفوظة: {session_count} في {OUTPUT_DIR.resolve()}")


if __name__ == "__main__":
    main()
