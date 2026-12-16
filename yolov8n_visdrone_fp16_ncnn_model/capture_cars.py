import os
import time
import cv2

# إعدادات مجلدات الحفظ
base_dir = "cars_capture"
shots_dir = os.path.join(base_dir, "snapshots")
frames_dir = os.path.join(base_dir, "extracted_frames")
os.makedirs(shots_dir, exist_ok=True)
os.makedirs(frames_dir, exist_ok=True)

video_path = os.path.join(base_dir, "cars_session.mp4")

# فتح الكاميرا (0 للكاميرا الافتراضية، غيّرها إلى 1 أو 2 إذا كان لديك أكثر من كاميرا)
cap = cv2.VideoCapture(0)
if not cap.isOpened():
    raise RuntimeError("تعذر فتح الكاميرا. تأكد من توصيلها أو غيّر رقم الكاميرا (0, 1, 2).")

# قراءة أبعاد الإطار ومعدل الفريمات لإعداد تسجيل الفيديو
width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 640
height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 480
fps = cap.get(cv2.CAP_PROP_FPS)
if not fps or fps <= 1:
    fps = 20.0

fourcc = cv2.VideoWriter_fourcc(*"mp4v")
writer = cv2.VideoWriter(video_path, fourcc, fps, (width, height))

frame_count = 0
shot_count = 0
saved_frame_count = 0
step = 10  # حفظ صورة واحدة من كل 10 إطارات من الفيديو لتنويع اللقطات

print("بدأت الكاميرا...")
print("- اضغط [SPACE] لالتقاط صورة فورية.")
print("- اضغط [Q] أو [ESC] لإنهاء التصوير واستخراج الإطارات.")

try:
    while True:
        ret, frame = cap.read()
        if not ret:
            print("تنبيه: تعذر قراءة إطار من الكاميرا.")
            break

        # حفظ الإطار في ملف الفيديو
        writer.write(frame)

        # استخراج إطار تلقائي كل (step) إطارات
        if frame_count % step == 0:
            out_frame_path = os.path.join(frames_dir, f"frame_{saved_frame_count:04d}.jpg")
            cv2.imwrite(out_frame_path, frame)
            saved_frame_count += 1

        frame_count += 1

        # عرض معاينة حية (إذا كنت تعمل على بيئة فيها شاشة واجهة رسومية)
        cv2.imshow("Car Dataset Capture - SPACE: Shot | Q: Quit", frame)
        key = cv2.waitKey(1) & 0xFF

        if key == ord(" "):
            shot_path = os.path.join(shots_dir, f"shot_{shot_count:04d}.jpg")
            cv2.imwrite(shot_path, frame)
            shot_count += 1
            print(f"تم حفظ لقطة: {shot_path}")
        elif key in (ord("q"), ord("Q"), 27):  # 27 = ESC
            break

finally:
    cap.release()
    writer.release()
    cv2.destroyAllWindows()
    time.sleep(0.2)

print("\nاكتمل التصوير!")
print(f"- إجمالي إطارات الفيديو المسجلة: {frame_count}")
print(f"- الصور المستخرجة تلقائياً في: {frames_dir} ({saved_frame_count} صورة)")
print(f"- اللقطات اليدوية في: {shots_dir} ({shot_count} صورة)")