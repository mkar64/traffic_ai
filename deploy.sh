#!/bin/bash
# deploy.sh — سكريبت النشر على Raspberry Pi
# الاستخدام: bash deploy.sh

set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "======================================"
echo "🚀 Traffic AI — Deploy & Update Script"
echo "======================================"

# 1. جلب آخر تحديثات من GitHub
echo ""
echo "📥 [1/4] تحديث الكود من GitHub..."
git pull origin main
echo "✅ الكود محدّث"

# 2. تفعيل البيئة الافتراضية (أو إنشاؤها لأول مرة)
echo ""
echo "🐍 [2/4] تهيئة البيئة الافتراضية..."
if [ ! -d "venv" ]; then
    echo "   إنشاء venv جديد..."
    python3 -m venv venv
fi
source venv/bin/activate

# 3. تثبيت/تحديث المتطلبات
echo ""
echo "📦 [3/4] تثبيت المتطلبات..."
pip install -q --upgrade pip
pip install -q -r requirements.txt
echo "✅ المتطلبات مثبتة"

# 4. التحقق من النموذج
echo ""
echo "🔍 [4/4] التحقق من النموذج..."
if [ -d "masar_visdrone_best_ncnn_model" ]; then
    echo "✅ النموذج موجود: masar_visdrone_best_ncnn_model/"
else
    echo "⚠️  النموذج غير موجود — تأكد من رفعه على GitHub أو نسخه يدوياً"
fi

echo ""
echo "======================================"
echo "✅ جاهز! شغّل النظام بـ:"
echo ""
echo "  # تقاطع واحد، كاميرا USB، مع صفحة ويب:"
echo "  source venv/bin/activate"
echo "  python traffic_controller_v2.py --camera 0 --web"
echo ""
echo "  # ضبط مناطق التقاطع:"
echo "  python zone_calibrator.py --image path/to/intersection.jpg"
echo "======================================"
