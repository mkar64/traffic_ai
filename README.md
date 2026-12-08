# 🚦 نظام الإشارة المرورية الذكية التكيفية (Smart Traffic AI)
## Smart Adaptive Traffic Light Controller & Intersection MVP

نظام ذكي متكامل للتحكم التكيفي في أزمنة إشارات المرور للتقاطعات الرباعية (4 اتجاهات / 8 إشارات فعلية) عبر كاميرا علوية واحدة (Overhead Camera)، مدعوم بنموذج **YOLO11n (NCNN)** ومُحسّن للعمل بكفاءة على **Raspberry Pi 5** و **Raspberry Pi 4** مع تكامل متحكمات **ESP32** عبر Serial/UART وشبكة ويب تفاعلية.

---

## ✨ أبرز الميزات الجديدة (الإصدار v2)

1. **تقسيم التقاطع الرباعي إلى 4 مناطق مستقلة (Zone Splitting)**:
   - كاميرا علوية واحدة تغطي: **الشمال (North)**، **الجنوب (South)**، **الشرق (East)**، **الغرب (West)**.
   - استبعاد مساحة وسط التقاطع لعدم احتساب السيارات العابرة كمركبات منتظرة في الطابور.
2. **أداة التعيير التفاعلية بالماوس (`zone_calibrator.py`)**:
   - إمكانية تحديد ورسم مربعات الشوارع بحرية بالماوس (Click & Drag) على الصور أو مقاطع الفيديو الحية.
   - حفظ التحديدات في ملف `zone_config.json` بصيغة نسب مئوية (Normalized)، مما يجعلها تعمل بدقة على أي أبعاد للكاميرا (480p, 720p, 1080p).
3. **متحكم التقاطع الذكي (`traffic_controller_v2.py`)**:
   - إدارة أطوار الإشارات المرورية:
     - **Phase A**: شمال + جنوب (أخضر) | شرق + غرب (أحمر).
     - **Phase B**: شرق + غرب (أخضر) | شمال + جنوب (أحمر).
   - توقيت تكيفي ديناميكي يعتمد على عدد المركبات في كل اتجاه ومقارنة الحمل المروري.
4. **تواصل متكامل للأجهزة الحقيقية (Real Hardware Integration)**:
   - **Serial / UART**: إرسال أوامر تشغيل الإشارات فورياً إلى ESP32 (صيغة خفيفة: `PH:A,N:G,S:G,E:R,W:R,T:12.5`).
   - **Web Status Dashboard**: واجهة ويب سريعة وخفيفة لمتابعة حالات الإشارات، الطور النشط، عدد المركبات، والعداد التنازلي التكيفي من أي هاتف أو كمبيوتر على نفس الشبكة.
5. **نشر سلس على Raspberry Pi**:
   - سكربت `deploy.sh` للتحديث التلقائي من GitHub.
   - خدمة `traffic.service` لتشغيل النظام تلقائياً عند إقلاع الراسبيري باي.

---

## 📁 هيكلية المشروع

```text
traffic_ai/
├── traffic_controller_v2.py    # المتحكم الرئيسي الجديد (4 اتجاهات، توقيت تكيفي، Web + Serial)
├── zone_calibrator.py          # أداة تعيير وضبط مناطق التقاطع بالماوس على الصور والفيديو
├── zone_config.json            # ملف إعدادات مربعات التقاطع المحفوظة
├── deploy.sh                   # سكربت النشر والتحديث السريع على Raspberry Pi
├── traffic.service             # ملف تشغيل الخدمة التلقائية على نظام Linux/RPi (systemd)
├── test_intersection.mp4       # فيديو تقاطع علوي حقيقي للاختبار
│
├── traffic_counter.py          # الإصدار الأول (MVP ثنائي الاتجاه / Dual-Zone)
├── web_simulator.py            # سيرفر محاكي الويب الكرتوني (Port 8080)
├── yolov8n_visdrone_fp16_ncnn_model/ # نموذج YOLOv8n VisDrone المكمم (FP16 NCNN)
│   ├── model.ncnn.bin
│   ├── model.ncnn.param
│   └── metadata.yaml
├── smart_city/                 # أصول وواجهة محاكي التقاطع القديم
├── requirements.txt            # المتطلبات البرمجية
└── README.md                   # دليل التوثيق
```

---

## 🛠️ التثبيت والإعداد

```bash
# 1. تفعيل البيئة الافتراضية
source venv/bin/activate

# 2. تثبيت المتطلبات
pip install -r requirements.txt
```

---

## 🎮 دليل الاستخدام

### 1. تعيير وضبط مربعات التقاطع (`zone_calibrator.py`)
قبل تشغيل النظام لأول مرة على كاميرا جديدة أو فيديو تجريبي، يتم ضبط مناطق الشوارع الأربعة:

```bash
# تشغيل الأداة على فيديو التقاطع
python zone_calibrator.py --video test_intersection.mp4

# أو على صورة
python zone_calibrator.py --image smart_city/assets/samples/real_intersection.jpg

# أو على كاميرا USB مباشرة
python zone_calibrator.py --camera 0
```

#### اختصارات لوحة المفاتيح والماوس داخل الأداة:
- اضغط **`1`**: لاختيار اتجاه **الشمال (North)** ثم اسحب بالماوس لتحديد مربعه.
- اضغط **`2`**: لاختيار اتجاه **الجنوب (South)** ثم اسحب بالماوس لتحديد مربعه.
- اضغط **`3`**: لاختيار اتجاه **الشرق (East)** ثم اسحب بالماوس لتحديد مربعه.
- اضغط **`4`**: لاختيار اتجاه **الغرب (West)** ثم اسحب بالماوس لتحديد مربعه.
- اضغط **`Y`**: لتشغيل YOLO واختبار عدّ المركبات في كل منطقة فوراً.
- اضغط **`S`**: لحفظ الإعدادات في ملف `zone_config.json`.
- اضغط **`Q`**: للخروج.

---

### 2. تشغيل متحكم المرور الذكي (`traffic_controller_v2.py`)

#### أ) التشغيل على الكمبيوتر لاختبار الفيديو مع واجهة الويب والشاشة:
```bash
python traffic_controller_v2.py --video test_intersection.mp4 --web --show
```
- افتح المتصفح على: `http://localhost:8181` لمشاهدة لوحة المراقبة التفاعلية.

#### ب) التشغيل الفعلي على Raspberry Pi مع كاميرا USB وإرسال الأوامر لـ ESP32:
```bash
python traffic_controller_v2.py --camera 0 --serial /dev/ttyUSB0 --web
```
- يتم إرسال بيانات الإشارات باستمرار إلى ESP32 لتشغيل الليدات الحقيقية.
- يمكن فتح لوحة المراقبة من الهاتف عبر عنوان الراسبيري باي: `http://<IP_RASPBERRY_PI>:8181`.

---

## 🔌 بروتوكول التواصل مع متحكمات ESP32

يرسل النظام عبر Serial/UART سطراً نصياً مع كل تحديث بصيغة بسيطة وسريعة:
```text
PH:A,N:G,S:G,E:R,W:R,T:12.5\n
```
- `PH`: الطور الحالي (`A` أو `B`).
- `N`, `S`, `E`, `W`: حالات إشارات كل اتجاه (`G`=أخضر، `Y`=أصفر، `R`=أحمر).
- `T`: الوقت المتبقي بالثواني قبل التبديل.

### كود أردوينو مصغر للاستقبال على ESP32:
```cpp
void loop() {
  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    // التحكم بالليدات بناء على الحالة المستلمة
    if (cmd.indexOf("N:G") >= 0) digitalWrite(LED_NORTH_GREEN, HIGH);
    else digitalWrite(LED_NORTH_GREEN, LOW);
  }
}
```

---

## 🚀 النشر التلقائي على Raspberry Pi

1. اسحب التعديلات من GitHub وثبت الاعتماديات بخطوة واحدة:
   ```bash
   bash deploy.sh
   ```
2. لتشغيل النظام كخدمة خلفية تبدأ تلقائياً مع تشغيل الراسبيري باي:
   ```bash
   sudo cp traffic.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable traffic
   sudo systemctl start traffic
   ```
   لمتابعة اللوج:
   ```bash
   sudo journalctl -u traffic -f
   ```
