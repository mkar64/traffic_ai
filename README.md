# 🚦 نظام الإشارة المرورية الذكية التكيفية (Smart Traffic AI — V2)
## Smart Adaptive Traffic Light Controller & Intersection MVP

نظام ذكي متكامل للتحكم التكيفي في أزمنة إشارات المرور للتقاطعات الرباعية (4 اتجاهات: شمال، جنوب، شرق، غرب) عبر كاميرا علوية واحدة (Overhead Camera)، مدعوم بنموذج **YOLOv8n VisDrone (FP16 NCNN)** ومُحسّن للعمل على **Raspberry Pi 5** و **Raspberry Pi 4** مع تكامل متحكمات **ESP32** ومحاكاة ويب تفاعلية.

---

## ✨ أبرز الميزات (الإصدار V2)

1. **تقسيم التقاطع الرباعي إلى 4 مناطق مستقلة (`ZoneSplitter`)**:
   - كاميرا علوية واحدة تغطي: **الشمال (`N`)**، **الجنوب (`S`)**، **الشرق (`E`)**، **الغرب (`W`)**.
   - استبعاد مساحة وسط التقاطع لعدم احتساب المركبات العابرة ضمن طوابير الانتظار.
2. **أداة التعيير التفاعلية بالماوس (`zone_calibrator.py`)**:
   - رسم مربعات الشوارع بالماوس (Click & Drag) على الصور أو الفيديو أو الكاميرا.
   - حفظ الإحداثيات في `zone_config.json` بصيغة نسب مئوية (Normalized) لتعمل على أي دقة شاشة.
3. **متحكم التقاطع الذكي (`traffic_controller_v2.py`)**:
   - إدارة أطوار الإشارات:
     - **Phase A**: شمال + جنوب (أخضر) | شرق + غرب (أحمر).
     - **Phase B**: شرق + غرب (أخضر) | شمال + جنوب (أحمر).
   - توقيت تكيفي ديناميكي يعتمد على عدد المركبات في كل اتجاه.
4. **نسخة مخصصة ومُحسّنة لـ Raspberry Pi 4 (`traffic_controller_v2_rpi4.py`)**:
   - تقليل دقة الاستدلال (`--imgsz 320`) وتخطي الإطارات (`--skip 3`) مع تفريغ المخزن المؤقت لمنع تكدس الصور والتأخير.
5. **أدوات اختبار شاملة**:
   - `test_yolo_boxes.py`: اختبار اكتشاف المركبات فقط مع نسبة الثقة.
   - `test_all_detections.py`: اختبار شامل يعرض **جميع الأصناف (Classes)** التي يلتقطها النموذج مع اسم الصنف ونسبة الثقة على الشاشة وفي الطرفية.

---

## 📁 هيكلية المشروع

```text
traffic_ai/
├── traffic_controller_v2.py       # المتحكم الرئيسي للنسخة الثانية (V2)
├── traffic_controller_v2_rpi4.py  # نسخة V2 المُحسّنة خصيصاً لـ Raspberry Pi 4
├── zone_calibrator.py             # أداة تعيير وضبط مناطق التقاطع بالماوس
├── zone_config.json               # ملف إعدادات مربعات التقاطع المحفوظة
├── test_yolo_boxes.py             # اختبار اكتشاف المركبات فقط ونسبة الثقة
├── test_all_detections.py         # اختبار شامل لجميع الأصناف المكتشفة (Classes)
├── web_simulator.py               # سيرفر محاكي الويب الكرتوني (Port 8080)
├── traffic_counter.py             # عدّاد المرور (الإصدار الأول ثنائي الاتجاه)
├── traffic_counter_esp.py         # عدّاد المرور مع تكامل ESP32
├── deploy.sh                      # سكربت النشر والتحديث السريع على Raspberry Pi
├── traffic.service                # ملف خدمة systemd للتشغيل التلقائي عند الإقلاع
├── test_intersection.mp4          # فيديو تقاطع علوي للاختبار
├── yolov8n_visdrone_fp16_ncnn_model/ # نموذج YOLOv8n VisDrone بصيغة NCNN
├── smart_city/                    # أصول وواجهة محاكي التقاطع
├── requirements.txt               # المتطلبات البرمجية
└── README.md                      # دليل التوثيق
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

## 🎮 دليل الأوامر الشامل (V2)

### 1. أداة تعيير مناطق التقاطع (`zone_calibrator.py`)
**الوظيفة:** تحديد ورسم مناطق الشوارع الأربعة (N, S, E, W) على صورة أو فيديو أو كاميرا وحفظها في `zone_config.json`.

**الوسائط (Arguments):**
- `--image`: مسار صورة ثابتة للتعيير.
- `--video`: مسار ملف فيديو للتعيير.
- `--camera`: رقم الكاميرا (مثل `0`).
- `--model`: مسار مجلد النموذج (الافتراضي: `yolov8n_visdrone_fp16_ncnn_model`).

**أمثلة عملية:**
```bash
python zone_calibrator.py --video test_intersection.mp4
python zone_calibrator.py --image smart_city/assets/samples/real_intersection.jpg
python zone_calibrator.py --camera 0
```
**اختصارات داخل الأداة:** `1` (شمال)، `2` (جنوب)، `3` (شرق)، `4` (غرب)، `Y` (اختبار YOLO)، `S` (حفظ)، `Q` (خروج).

---

### 2. المتحكم الرئيسي للتقاطع (`traffic_controller_v2.py`)
**الوظيفة:** تشغيل النظام الكامل لإدارة التقاطع الرباعي، عدّ المركبات في كل منطقة، وتحديث أطوار الإشارة التكيفية مع طباعة الحالة الحية في الطرفية.

**الوسائط (Arguments):**
- `--camera`: رقم الكاميرا المتصلة (الافتراضي: `0`).
- `--video`: مسار ملف فيديو اختباري (إذا تُرك فارغاً يستخدم الكاميرا).
- `--model`: مسار نموذج NCNN (الافتراضي: `yolov8n_visdrone_fp16_ncnn_model`).
- `--show`: تفعيل عرض نافذة الفيديو المرئية مع تلوين المناطق.
- `--margin`: نسبة استبعاد مركز التقاطع الافتراضية (الافتراضي: `0.18`).
- `--config`: مسار ملف `zone_config.json` (اختياري، يقرأه تلقائياً من المجلد).
- `--id`: معرّف التقاطع (الافتراضي: `INT_1`).

**أمثلة عملية:**
```bash
# اختبار على فيديو مع عرض النافذة
python traffic_controller_v2.py --video test_intersection.mp4 --show

# تشغيل على كاميرا USB بدون نافذة (Headless)
python traffic_controller_v2.py --camera 0
```

---

### 3. المتحكم المُحسّن لـ Raspberry Pi 4 (`traffic_controller_v2_rpi4.py`)
**الوظيفة:** نسخة خفيفة مخصصة لـ Raspberry Pi 4 تقلل استهلاك المعالج وتمنع تكدس الإطارات عبر تصغير أبعاد الاستدلال وتخطي الإطارات الزائدة.

**الوسائط (Arguments):**
- جميع وسائط `traffic_controller_v2.py` (`--camera`, `--video`, `--model`, `--show`, `--margin`, `--config`, `--id`).
- `--imgsz`: دقة الاستدلال للنموذج (الافتراضي: `320` بدلاً من `640`).
- `--skip`: معالجة إطار واحد من كل N إطارات (الافتراضي: `3`).
- `--conf`: حد الثقة الأدنى لاكتشاف المركبات (الافتراضي: `0.25`).

**أمثلة عملية:**
```bash
# التشغيل الافتراضي المُحسّن على Raspberry Pi 4 (دقة 320، إطار من كل 3)
python traffic_controller_v2_rpi4.py --camera 0

# اختبار على فيديو مع تخصيص الدقة والتخطي
python traffic_controller_v2_rpi4.py --video test_intersection.mp4 --imgsz 320 --skip 3 --show
```

---

### 4. الاختبار الشامل لجميع الأصناف (`test_all_detections.py`)
**الوظيفة:** اختبار النموذج على صورة أو فيديو أو كاميرا لعرض **جميع الأصناف (Classes)** التي يستطيع التعرف عليها (وليس السيارات فقط) مع اسم الصنف ونسبة الثقة (%) على الشاشة وفي الطرفية.

**الوسائط (Arguments):**
- `--camera`: رقم الكاميرا (الافتراضي: `0`).
- `--video`: مسار ملف فيديو.
- `--image`: مسار صورة ثابتة.
- `--model`: مسار مجلد النموذج (الافتراضي: `yolov8n_visdrone_fp16_ncnn_model`).
- `--conf`: حد الثقة الأدنى (الافتراضي: `0.15`).
- `--imgsz`: حجم صورة الإدخال للنموذج (الافتراضي: `640`).
- `--no-show`: تعطيل نافذة العرض والاكتفاء بطباعة النتائج في الطرفية.

**أمثلة عملية:**
```bash
python test_all_detections.py --video test_intersection.mp4
python test_all_detections.py --image smart_city/assets/samples/real_intersection.jpg
python test_all_detections.py --camera 0 --conf 0.20 --no-show
```

---

### 5. اختبار مربعات المركبات فقط (`test_yolo_boxes.py`)
**الوظيفة:** عرض مربعات المركبات فقط (`car`, `bus`, `truck`, `van`, `motor`) مع نسبة الثقة وعداد المركبات.

**أمثلة عملية:**
```bash
python test_yolo_boxes.py --video test_intersection.mp4
python test_yolo_boxes.py --camera 0 --imgsz 320 --conf 0.25
```

---

### 6. محاكي الويب (`web_simulator.py`)
**الوظيفة:** تشغيل خادم ويب محلي لمحاكاة التقاطع المروري الكرتوني عبر المتصفح على المنفذ `8080`.

**مثال عملي:**
```bash
python web_simulator.py
# افتح المتصفح على: http://localhost:8080
```

---

### 7. عدّاد المرور — الإصدار الأول (`traffic_counter.py` / `traffic_counter_esp.py`)
**الوظيفة:** الإصدار الأول (ثنائي الاتجاه) لعدّ المركبات وحساب الكثافة مع دعم الإرسال إلى ESP32 في `traffic_counter_esp.py`.

**مثال عملي:**
```bash
python traffic_counter.py
```

---

## 🧠 لماذا يحدث تكدس الصور والبطء على Raspberry Pi 4 مقارنة بـ Raspberry Pi 5؟

حتى عند استخدام نموذج **NCNN** مصغّر، يظهر فرق واضح في الأداء بين Raspberry Pi 4 و Raspberry Pi 5:

1. **مشكلة تكدس الإطارات (Frame Queue / Backlog) والتأخير (Delay):**
   - الكاميرا أو ملف الفيديو يضخ إطارات جديدة بمعدل ثابت (مثلاً 30 إطاراً في الثانية، أي إطار كل `33ms`).
   - على **Raspberry Pi 4** (معالج أبطأ مقارنة بـ Pi 5)، قد يستغرق استدلال YOLO لإطار واحد بدقة `640×640` وقتاً أطول من `33ms` (مثلاً `150ms–300ms`).
   - بينما يعالج المعالج الإطار الحالي، تستمر الكاميرا في وضع إطارات جديدة داخل المخزن المؤقت (Buffer). النتيجة: **تراكم الإطارات القديمة في الطابور**، فيرى النظام المشهد متأخراً عدة ثوانٍ عن الواقع وينخفض معدل الإطارات الفعلي (FPS).

2. **كيف يحل `traffic_controller_v2_rpi4.py` هذه المشكلة؟**
   - **تقليل دقة الاستدلال (`--imgsz 320`)**: تقليل أبعاد الصورة من `640` إلى `320` يقلل عدد العمليات الحسابية بمقدار ~4 أضعاف، مما يسرّع الاستدلال بشكل كبير.
   - **تخطي الإطارات (`--skip 3`)**: معالجة إطار واحد فقط من كل 3 إطارات باستخدام `cap.grab()` للإطارات المتخطاة (بدون فك تشفيرها)، مما يفرّغ الطابور باستمرار ويبقي المعالج متزامناً مع اللحظة الحالية.
   - **تقليل المخزن المؤقت (`CAP_PROP_BUFFERSIZE = 1`)**: يضمن قراءة أحدث إطار متاح من الكاميرا دائماً دون الاحتفاظ بطابور إطارات قديمة.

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
   لمتابعة السجلات:
   ```bash
   sudo journalctl -u traffic -f
   ```
