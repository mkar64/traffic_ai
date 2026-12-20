#!/bin/bash
# deploy.sh — تثبيت وتحديث المشروع على Raspberry Pi (أو أي جهاز Linux)
#
# الاستخدام (من أي مكان):
#   bash deploy/deploy.sh                  سحب آخر تحديث من GitHub + تثبيت المتطلبات
#   bash deploy/deploy.sh install-service  نفس الشي + تشغيل النظام لحاله عند إقلاع الريزبري

set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"     # جذر المشروع
cd "$ROOT"

echo "======================================"
echo "🚀 Masar — Deploy & Update Script"
echo "======================================"

# 1. جلب آخر تحديثات من GitHub
echo ""
echo "📥 [1/5] تحديث الكود من GitHub..."
git pull origin main
echo "✅ الكود محدّث"

# 2. تفعيل البيئة الافتراضية (أو إنشاؤها لأول مرة)
echo ""
echo "🐍 [2/5] تهيئة البيئة الافتراضية..."
if [ ! -d "venv" ]; then
    echo "   إنشاء venv جديد..."
    python3 -m venv venv
fi
source venv/bin/activate

# 3. torch نسخة CPU (بدون CUDA): أصغر بكثير، والريزبري ما فيه كرت NVIDIA
echo ""
echo "🔥 [3/5] تثبيت torch (CPU فقط)..."
pip install -q --upgrade pip
pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cpu
echo "✅ torch جاهز"

# 4. باقي المتطلبات
echo ""
echo "📦 [4/5] تثبيت المتطلبات..."
pip install -q -r requirements.txt
echo "✅ المتطلبات مثبتة"

# 5. التحقق من النموذج والإعدادات
echo ""
echo "🔍 [5/5] التحقق من الملفات..."
if [ -f "models/masar_visdrone_best_ncnn_model/model.ncnn.bin" ]; then
    echo "✅ النموذج موجود: models/masar_visdrone_best_ncnn_model/"
else
    echo "⚠️  النموذج غير موجود في models/ — تأكد من رفعه على GitHub أو نسخه يدوياً"
fi
python -c "import ncnn, serial, cv2; print('✅ ncnn و pyserial و OpenCV شغالين')"

# (اختياري) خدمة systemd: النظام بيشتغل لحاله عند الإقلاع
if [ "$1" == "install-service" ]; then
    echo ""
    echo "⚙️  تثبيت خدمة traffic (المستخدم: $USER، المسار: $ROOT)..."
    sed -e "s|__USER__|$USER|g" -e "s|__DIR__|$ROOT|g" deploy/traffic.service \
        | sudo tee /etc/systemd/system/traffic.service > /dev/null
    sudo systemctl daemon-reload
    sudo systemctl enable traffic
    sudo systemctl restart traffic
    echo "✅ الخدمة شغالة. السجلات: sudo journalctl -u traffic -f"
fi

echo ""
echo "======================================"
echo "✅ جاهز! للتشغيل يدوياً:"
echo ""
echo "  source venv/bin/activate"
echo "  python tools/zone_calibrator.py --camera 0                       # ضبط المناطق (مرة وحدة)"
echo "  python traffic_controller.py --camera 0 --serial auto --web --demo"
echo ""
echo "  ثم افتح: http://$(hostname -I 2>/dev/null | awk '{print $1}'):8000"
echo "======================================"
