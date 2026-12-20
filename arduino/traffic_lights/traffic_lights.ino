// =====================================================================
//  مفرق 4 إشارات مرور - Arduino (محاكاة مفرق حقيقي)
//
//  مبني على ممارسات هندسة المرور (FHWA / ITE):
//   - نظام مرحلتين (Two-Phase): الإشارات المتقابلة تعمل معاً
//       المرحلة 1: أسفل يمين (شمالاً) + أعلى يسار (جنوباً)
//       المرحلة 2: أسفل يسار (شرقاً)  + أعلى يمين (غرباً)
//   - أصفر 3 ثواني (الحد الأدنى المعتمد 3 ثواني)
//   - أحمر شامل (All-Red) بين المرحلتين لتفريغ المفرق
//   - عند التشغيل: أصفر وامض ثم أحمر للكل قبل أول أخضر
//   - مراقب تعارض: إذا صار أخضر/أصفر بالاتجاهين معاً -> أحمر وامض للكل
//   - وضع ليلي اختياري: أصفر وامض للشارع الرئيسي وأحمر وامض للفرعي
//   - بدون delay() (يستخدم millis) حتى يمكن إضافة حساسات أو أزرار لاحقاً
// =====================================================================

// ---------------- الأزمنة (بالمللي ثانية) ----------------
const unsigned long GREEN_NS   = 5000;  // أخضر شمال/جنوب
const unsigned long GREEN_EW   = 5000;  // أخضر شرق/غرب
const unsigned long YELLOW     = 3000;  // أصفر
const unsigned long ALL_RED    = 2000;  // أحمر للكل بين المرحلتين
const unsigned long STARTUP_FLASH = 6000; // أصفر وامض عند التشغيل
const unsigned long FLASH_RATE = 500;   // سرعة الوميض

// ---------------- الوضع الليلي ----------------
// اجعلها true لتشغيل الوضع الليلي (وميض فقط)
const bool NIGHT_MODE = false;
// الشارع الرئيسي في الوضع الليلي (يومض أصفر): true = شمال/جنوب
const bool MAIN_IS_NS = true;

// ---------------- الإشارات: {أحمر, أصفر, أخضر} ----------------
// منطق الشارع: الإشارتان المتقابلتان قطرياً على نفس الشارع تعملان معاً
//   الزوج 1: أسفل يمين (13-11) + أعلى يسار (7-5)
//   الزوج 2: أسفل يسار (4-2)   + أعلى يمين (10-8)
const int NORTH[3] = {13, 12, 11};  // أسفل يمين
const int SOUTH[3] = {7, 6, 5};     // أعلى يسار
const int EAST[3]  = {4, 3, 2};     // أسفل يسار
const int WEST[3]  = {10, 9, 8};    // أعلى يمين

const int* LIGHTS[4] = {NORTH, SOUTH, EAST, WEST};
enum { RED = 0, YELLOW_C = 1, GREEN = 2, OFF = 3 };

// ---------------- حالات المتحكم ----------------
enum State {
  ST_STARTUP_FLASH,
  ST_STARTUP_RED,
  ST_NS_GREEN, ST_NS_YELLOW, ST_NS_ALLRED,
  ST_EW_GREEN, ST_EW_YELLOW, ST_EW_ALLRED,
  ST_FAULT
};

State state;
unsigned long stateStart = 0;

// ---------------- دوال مساعدة ----------------
void setLight(const int* light, int color) {
  for (int i = 0; i < 3; i++)
    digitalWrite(light[i], i == color ? HIGH : LOW);
}

void setNS(int color) { setLight(NORTH, color); setLight(SOUTH, color); }
void setEW(int color) { setLight(EAST, color);  setLight(WEST, color);  }

bool flashOn() { return (millis() / FLASH_RATE) % 2 == 0; }

// المعامل int وليس State حتى لا يخطئ Arduino IDE بالتعريفات التلقائية
void enterState(int s) {
  state = (State)s;
  stateStart = millis();
  switch (state) {
    case ST_STARTUP_RED:
    case ST_NS_ALLRED:
    case ST_EW_ALLRED: setNS(RED);      setEW(RED);   break;
    case ST_NS_GREEN:  setNS(GREEN);    setEW(RED);   break;
    case ST_NS_YELLOW: setNS(YELLOW_C); setEW(RED);   break;
    case ST_EW_GREEN:  setNS(RED);      setEW(GREEN); break;
    case ST_EW_YELLOW: setNS(RED);      setEW(YELLOW_C); break;
    default: break;  // حالات الوميض تُحدَّث داخل loop
  }
}

bool elapsed(unsigned long t) { return millis() - stateStart >= t; }

// هل الاتجاه يسمح بالحركة (أخضر أو أصفر)؟
bool isMoving(const int* light) {
  return digitalRead(light[GREEN]) == HIGH || digitalRead(light[YELLOW_C]) == HIGH;
}

// مراقب التعارض: لا يجوز أن يتحرك الاتجاهان المتقاطعان معاً
bool conflictDetected() {
  bool ns = isMoving(NORTH) || isMoving(SOUTH);
  bool ew = isMoving(EAST)  || isMoving(WEST);
  return ns && ew;
}

// ---------------- التحكم من بايثون (Serial) ----------------
// الأوامر (كل أمر بسطر، 9600 baud):
//   ON <pin>   تشغيل ضوء معيّن (يدخل وضع الاختبار تلقائياً)
//   OFF <pin>  إطفاء ضوء معيّن
//   ALLOFF     إطفاء كل الأضواء (وضع الاختبار)
//   AUTO       الرجوع للتشغيل الطبيعي
//   STATUS     عرض الوضع الحالي وحالة كل ضوء
//   L abcd     تحكم من واجهة الويب: لون كل إشارة بالترتيب
//              أسفل يمين، أعلى يسار، أسفل يسار، أعلى يمين
//              R أحمر، Y أصفر، G أخضر، O مطفي   (مثال: L GGRR)
//   P bits     وضع الحفلة: 12 رقم 0/1 لكل الأضواء (مثال: P 100010001100)
//              يرفض أي أمر فيه تعارض، وإذا انقطع الاتصال 3 ثواني
//              يرجع الأردوينو للتشغيل الطبيعي لحاله
bool manualMode = false;   // true = الأضواء يتحكم فيها بايثون
bool remoteMode = false;   // true = التحكم من واجهة الويب
unsigned long lastRemote = 0;
const unsigned long REMOTE_TIMEOUT = 3000;
String rxLine = "";

int colorFromChar(char c) {
  switch (c) {
    case 'R': return RED;
    case 'Y': return YELLOW_C;
    case 'G': return GREEN;
    case 'O': return OFF;
    default:  return -1;
  }
}

bool colorMoves(int c) { return c == GREEN || c == YELLOW_C; }

bool isLightPin(int pin) {
  for (int i = 0; i < 4; i++)
    for (int j = 0; j < 3; j++)
      if (LIGHTS[i][j] == pin) return true;
  return false;
}

void allOff() {
  for (int i = 0; i < 4; i++) setLight(LIGHTS[i], OFF);
}

void enterManual() {
  if (!manualMode || remoteMode) {
    manualMode = true;
    remoteMode = false;
    allOff();
  }
}

void printStatus() {
  Serial.print(F("MODE "));
  if (remoteMode)      Serial.println(F("REMOTE"));
  else if (manualMode) Serial.println(F("TEST"));
  else                 Serial.println(F("AUTO"));
  for (int i = 0; i < 4; i++)
    for (int j = 0; j < 3; j++) {
      int p = LIGHTS[i][j];
      Serial.print(F("PIN "));
      Serial.print(p);
      Serial.print(' ');
      Serial.println(digitalRead(p) == HIGH ? F("ON") : F("OFF"));
    }
  Serial.println(F("END"));
}

void handleCommand(String cmd) {
  cmd.trim();
  cmd.toUpperCase();
  if (cmd.length() == 0) return;

  if (cmd == "AUTO") {
    manualMode = false;
    remoteMode = false;
    enterState(ST_STARTUP_RED);   // يبدأ من أحمر للكل للأمان
    Serial.println(F("OK AUTO"));
  } else if (cmd == "ALLOFF") {
    enterManual();
    allOff();
    Serial.println(F("OK ALLOFF"));
  } else if (cmd == "STATUS") {
    printStatus();
  } else if (cmd.startsWith("ON ") || cmd.startsWith("OFF ")) {
    bool on = cmd.startsWith("ON ");
    int pin = cmd.substring(on ? 3 : 4).toInt();
    if (!isLightPin(pin)) {
      Serial.println(F("ERR PIN"));
      return;
    }
    enterManual();
    digitalWrite(pin, on ? HIGH : LOW);
    Serial.print(on ? F("OK ON ") : F("OK OFF "));
    Serial.println(pin);
  } else if (cmd.startsWith("P ") && cmd.length() == 14) {
    // وضع الحفلة: 12 رقم 0 أو 1، ضوء لكل رجل بالترتيب
    // أسفل يمين (أحمر، أصفر، أخضر)، أعلى يسار، أسفل يسار، أعلى يمين
    // للزينة فقط، وإذا انقطع الاتصال 3 ثواني يرجع للتشغيل الطبيعي
    for (int k = 0; k < 12; k++) {
      char c = cmd.charAt(2 + k);
      if (c != '0' && c != '1') { Serial.println(F("ERR PARTY")); return; }
    }
    manualMode = true;
    remoteMode = true;
    lastRemote = millis();
    for (int k = 0; k < 12; k++)
      digitalWrite(LIGHTS[k / 3][k % 3], cmd.charAt(2 + k) == '1' ? HIGH : LOW);
    Serial.println(F("OK P"));
  } else if (cmd.startsWith("L ") && cmd.length() == 6) {
    int col[4];
    for (int i = 0; i < 4; i++) {
      col[i] = colorFromChar(cmd.charAt(2 + i));
      if (col[i] < 0) { Serial.println(F("ERR LIGHTS")); return; }
    }
    // الزوج 1: أسفل يمين + أعلى يسار، الزوج 2: أسفل يسار + أعلى يمين
    bool pair1 = colorMoves(col[0]) || colorMoves(col[1]);
    bool pair2 = colorMoves(col[2]) || colorMoves(col[3]);
    if (pair1 && pair2) { Serial.println(F("ERR CONFLICT")); return; }

    manualMode = true;
    remoteMode = true;
    lastRemote = millis();
    for (int i = 0; i < 4; i++) setLight(LIGHTS[i], col[i]);
    Serial.println(F("OK L"));
  } else {
    Serial.println(F("ERR CMD"));
  }
}

void readSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (rxLine.length() > 0) handleCommand(rxLine);
      rxLine = "";
    } else if (rxLine.length() < 32) {
      rxLine += c;
    }
  }
}

// ---------------- setup ----------------
void setup() {
  Serial.begin(9600);
  for (int i = 0; i < 4; i++)
    for (int j = 0; j < 3; j++)
      pinMode(LIGHTS[i][j], OUTPUT);

  enterState(ST_STARTUP_FLASH);
  Serial.println(F("READY"));
}

// ---------------- loop ----------------
void loop() {
  readSerial();

  // انقطع الاتصال بواجهة الويب -> رجوع للتشغيل الطبيعي (يبدأ بأحمر للكل)
  if (remoteMode && millis() - lastRemote > REMOTE_TIMEOUT) {
    remoteMode = false;
    manualMode = false;
    enterState(ST_STARTUP_RED);
    Serial.println(F("REMOTE LOST"));
  }

  // وضع الاختبار أو الويب: الأضواء يتحكم فيها بايثون فقط
  if (manualMode) return;

  // الوضع الليلي: وميض فقط
  if (NIGHT_MODE) {
    int on = flashOn();
    if (MAIN_IS_NS) {
      setNS(on ? YELLOW_C : OFF);
      setEW(on ? RED : OFF);
    } else {
      setEW(on ? YELLOW_C : OFF);
      setNS(on ? RED : OFF);
    }
    return;
  }

  // حالة عطل: أحمر وامض للكل حتى إعادة التشغيل
  if (state == ST_FAULT) {
    int c = flashOn() ? RED : OFF;
    setNS(c); setEW(c);
    return;
  }

  // الأصفر الوامض عند التشغيل يكون بالاتجاهين معاً عن قصد، فلا نفحصه
  if (state != ST_STARTUP_FLASH && conflictDetected()) {
    enterState(ST_FAULT);
    return;
  }

  switch (state) {
    case ST_STARTUP_FLASH: {
      int c = flashOn() ? YELLOW_C : OFF;
      setNS(c); setEW(c);
      if (elapsed(STARTUP_FLASH)) enterState(ST_STARTUP_RED);
      break;
    }
    case ST_STARTUP_RED: if (elapsed(ALL_RED))  enterState(ST_NS_GREEN);  break;

    case ST_NS_GREEN:    if (elapsed(GREEN_NS)) enterState(ST_NS_YELLOW); break;
    case ST_NS_YELLOW:   if (elapsed(YELLOW))   enterState(ST_NS_ALLRED); break;
    case ST_NS_ALLRED:   if (elapsed(ALL_RED))  enterState(ST_EW_GREEN);  break;

    case ST_EW_GREEN:    if (elapsed(GREEN_EW)) enterState(ST_EW_YELLOW); break;
    case ST_EW_YELLOW:   if (elapsed(YELLOW))   enterState(ST_EW_ALLRED); break;
    case ST_EW_ALLRED:   if (elapsed(ALL_RED))  enterState(ST_NS_GREEN);  break;

    default: break;
  }
}
