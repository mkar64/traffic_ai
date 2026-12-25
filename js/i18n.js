/* Language switch. Every visit opens in Arabic; the choice is kept while the tab stays open. */
(function () {
  const KEY = 'masar-lang', root = document.documentElement;
  const TARGETS = [
    ['data-i18n', (el, v) => { el.innerHTML = v; }, el => el.innerHTML],
    ['data-i18n-aria', (el, v) => el.setAttribute('aria-label', v), el => el.getAttribute('aria-label')],
    ['data-i18n-alt', (el, v) => { el.alt = v; }, el => el.alt]
  ];
  const meta = document.querySelector('meta[name=description]');
  const ar = { title: document.title, description: meta.content };
  for (const [attr, , read] of TARGETS)
    document.querySelectorAll(`[${attr}]`).forEach(el => { ar[el.getAttribute(attr)] = read(el); });
  const texts = { ar, en: window.MASAR_EN };

  // Table cells repeat their column name on narrow screens.
  function labelCells() {
    document.querySelectorAll('table').forEach(t => {
      const heads = [...t.tHead.rows[0].cells].map(c => c.textContent);
      for (const row of t.tBodies[0].rows) [...row.cells].forEach((c, i) => { c.dataset.label = heads[i]; });
    });
  }

  function apply(lang) {
    const t = texts[lang];
    root.lang = lang; root.dir = lang === 'ar' ? 'rtl' : 'ltr';
    document.title = t.title; meta.content = t.description;
    for (const [attr, write] of TARGETS)
      document.querySelectorAll(`[${attr}]`).forEach(el => write(el, t[el.getAttribute(attr)]));
    document.querySelectorAll('[data-lang]').forEach(b => b.setAttribute('aria-pressed', b.dataset.lang === lang));
    labelCells();
    document.dispatchEvent(new CustomEvent('langchange', { detail: lang }));
  }

  // Text length differs between languages, so hold the reader at the same place in the same section.
  function place() {
    const line = innerHeight * .3;
    for (const el of document.querySelectorAll('main > *, footer')) {
      const r = el.getBoundingClientRect();
      if (r.top <= line && r.bottom > line) return { el, part: (line - r.top) / r.height, line };
    }
  }
  function restore(p) {
    if (!p || scrollY < 10) return;
    const r = p.el.getBoundingClientRect();
    scrollBy({ top: r.top + p.part * r.height - p.line, behavior: 'instant' });
  }

  function set(lang) {
    if (root.lang === lang) return;
    try { sessionStorage.setItem(KEY, lang); } catch (e) { /* storage blocked: the switch still works */ }
    const run = () => { const p = place(); apply(lang); restore(p); };
    if (document.startViewTransition && !matchMedia('(prefers-reduced-motion:reduce)').matches) document.startViewTransition(run);
    else run();
  }

  document.querySelectorAll('[data-lang]').forEach(b => b.addEventListener('click', () => set(b.dataset.lang)));
  let saved = null;
  try { saved = sessionStorage.getItem(KEY); } catch (e) { /* start in Arabic */ }
  if (saved === 'en') apply('en'); else labelCells();
})();
