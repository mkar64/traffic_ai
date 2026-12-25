/* القائمة، وحركة الخلفية مع التمرير (parallax). */
(function () {
  // ---------- القائمة ----------
  const menu = document.getElementById('menu');
  const burger = document.getElementById('burger');

  burger.onclick = () => {
    menu.showModal();
    burger.setAttribute('aria-expanded', 'true');
  };
  document.getElementById('closeMenu').onclick = () => menu.close();
  menu.onclose = () => burger.setAttribute('aria-expanded', 'false');
  // اختيار أي رابط يغلق القائمة
  menu.querySelectorAll('a').forEach(link => { link.onclick = () => menu.close(); });

  // ---------- حركة الخلفية ----------
  // data-h: طبقات المشاهد (تلال وبيوت)، data-p: عناصر داخل الأقسام (مثل صور الموبايل).
  // الرقم داخلهما هو سرعة الحركة.
  const reducedMotion = matchMedia('(prefers-reduced-motion:reduce)');
  const bar = document.querySelector('.bar');
  let items = [];
  let queued = false;

  // يحفظ مكان كل عنصر متحرك وحجمه، حتى لا نقيسها من جديد مع كل تمرير
  function measure() {
    items = [...document.querySelectorAll('[data-h],[data-p]')].map(el => {
      el.style.translate = '';
      const isLayer = !!el.dataset.h;
      const box = (isLayer ? el.closest('.scene') : el).getBoundingClientRect();
      return {
        el,
        isLayer,
        speed: +(el.dataset.h || el.dataset.p),
        inHero: !!el.closest('.hero'),
        top: box.top + scrollY,
        height: box.height
      };
    });
    paint();
  }

  // المسافة التي يتحركها العنصر عند موضع التمرير y
  function offset(item, y, view) {
    // الواجهة في أعلى الصفحة، فتبدأ حركتها من الصفر
    if (item.isLayer && item.inHero) return y * item.speed;
    // غيرها يكون في مكانه الأصلي عندما يصل إلى منتصف الشاشة
    const fromCenter = y + view / 2 - item.top - item.height / 2;
    return (item.isLayer ? fromCenter : -fromCenter) * item.speed;
  }

  function paint() {
    queued = false;
    const y = scrollY, view = innerHeight;
    bar.classList.toggle('on', y > 40); // خلفية للشريط العلوي بعد بدء التمرير
    if (reducedMotion.matches) return;

    for (const item of items) {
      // تجاهل العناصر البعيدة عن الشاشة
      const below = item.top > y + view * 1.4;
      const above = item.top + item.height < y - view * .4;
      if (below || above) continue;
      item.el.style.translate = '0 ' + offset(item, y, view).toFixed(1) + 'px';
    }
  }

  // رسمة واحدة فقط لكل إطار مهما تكرر حدث التمرير
  addEventListener('scroll', () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(paint);
  }, { passive: true });

  // أعد القياس كلما تغيّرت أبعاد الصفحة
  addEventListener('resize', measure);
  addEventListener('load', measure);
  document.addEventListener('langchange', measure);
  measure();
})();
