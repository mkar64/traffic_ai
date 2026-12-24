/* Draws the intersection and drives it with Controller (js/controller.js, unchanged from the original project). */
(function () {
  const TEXT = {
    ar: {
      pair: { A: 'الشمال والجنوب', B: 'الشرق والغرب' },
      road: { BR: 'من الجنوب', TL: 'من الشمال', BL: 'من الغرب', TR: 'من الشرق' },
      add: r => `أضف سيارة ${r}`, remove: r => `أزل سيارة ${r}`,
      phase: { GREEN: 'أخضر', YELLOW: 'أصفر', ALL_RED: 'أحمر للجميع' },
      pause: 'إيقاف مؤقت', play: 'تشغيل',
      START: () => 'البداية: أحمر للجميع.',
      NEW: (p, o, m, t) => m || t ? `الأخضر لطريقي ${p}: عدد السيارات ${m} مقابل ${t}.` : `لا سيارات الآن. الأخضر على ${p}.`,
      R1: (p, o) => `لا أحد ينتظر على ${o}، فيبقى الأخضر.`,
      R2: () => 'لم ينتهِ بعد الحد الأدنى للأخضر، وهو 5 ثوانٍ.',
      R3: (p, o) => `طرف ${p} فرغ، فالدور على ${o}.`,
      R4: (p, o) => `طرف ${o} انتظر 120 ثانية، فالدور له.`,
      R5: (p, o, m, t, left) => `تمرّ السيارات التي كانت تنتظر على ${p}. الباقي نحو ${left} ث.`,
      R6: (p, o) => `طرف ${o} عنده الآن سيارتان أكثر على الأقل.`,
      R7: (p, o) => `انتهى وقت التمرير، لكن ليس على ${o} سيارتان أكثر، فيبقى الأخضر.`,
      CLEAR: () => 'أحمر للجميع حتى يخلو التقاطع.'
    },
    en: {
      pair: { A: 'north and south', B: 'east and west' },
      road: { BR: 'From south', TL: 'From north', BL: 'From west', TR: 'From east' },
      add: r => `Add a car ${r.toLowerCase()}`, remove: r => `Remove a car ${r.toLowerCase()}`,
      phase: { GREEN: 'Green', YELLOW: 'Yellow', ALL_RED: 'All red' },
      pause: 'Pause', play: 'Play',
      START: () => 'Starting: all red.',
      NEW: (p, o, m, t) => m || t ? `Green for ${p}: ${m} cars against ${t}.` : `No cars right now. Green is on ${p}.`,
      R1: (p, o) => `No one is waiting on ${o}, so green stays.`,
      R2: () => 'The 5-second minimum green is not over yet.',
      R3: (p, o) => `The ${p} side is empty, so ${o} goes next.`,
      R4: (p, o) => `The ${o} side has waited 120 seconds, so it goes next.`,
      R5: (p, o, m, t, left) => `Passing the cars that were waiting on ${p}. About ${left} s left.`,
      R6: (p, o) => `The ${o} side now has at least two more cars.`,
      R7: (p, o) => `Passing time is over, but ${o} doesn't have two more cars, so green stays.`,
      CLEAR: () => 'All red until the intersection is clear.'
    }
  };
  const $ = s => document.querySelector(s), NS = 'http://www.w3.org/2000/svg';
  const tx = () => TEXT[document.documentElement.lang] || TEXT.ar;
  const ctl = new Controller(), cars = { BR: [], TL: [], BL: [], TR: [] };
  const PAINT = ['#8D7A9B', '#C98F6B', '#7F9A86', '#B7A06A', '#6F87A3'];
  // s = distance before the stop line
  const POS = { BR: s => [430, 488 + s, 0], TL: s => [370, 312 - s, 180], BL: s => [312 - s, 430, 90], TR: s => [488 + s, 370, 270] };
  const ORDER = ['TL', 'BR', 'TR', 'BL'];
  const layer = $('#cars'), GAP = 42;
  let speed = 2, paused = false, auto = true, visible = false, nextCar = 1.2, last = 0, acc = 0, seed = 0;

  $('#steps').innerHTML = ORDER.map(r => `<div class="step"><span data-road="${r}"></span><button type="button" data-add="${r},-1">−</button><output id="n-${r}">0</output><button type="button" data-add="${r},1">+</button></div>`).join('');

  function sprite() {
    const g = document.createElementNS(NS, 'g');
    g.innerHTML = `<rect x="-11" y="-17" width="22" height="34" rx="7" fill="${PAINT[seed++ % PAINT.length]}"/><rect x="-8" y="-8" width="16" height="7" rx="2.5" fill="#FFF8EA"/><rect x="-8" y="7" width="16" height="5" rx="2" fill="#FFF8EA" opacity=".6"/>`;
    layer.append(g); return g;
  }
  function set(r, n) { ctl.setCars(r, Math.max(0, Math.min(30, n))); sync(r, true); }
  function sync(r, manual) {
    const wait = cars[r].filter(c => !c.gone), n = ctl.queues[r];
    for (let i = wait.length; i < n; i++) cars[r].push({ el: sprite(), s: Math.max(i * GAP, 360), v: 0, gone: false });
    for (let i = wait.length; i > n; i--) {
      if (manual) { const c = wait.pop(); c.el.remove(); cars[r].splice(cars[r].indexOf(c), 1); }
      else wait.shift().gone = true;
    }
  }
  function move(dt) {
    for (const r of ROADS) {
      let i = 0;
      for (const c of [...cars[r]]) {
        if (c.gone) {
          c.v = Math.min(260, c.v + 230 * dt); c.s -= c.v * dt;
          if (c.s < -520) { c.el.remove(); cars[r].splice(cars[r].indexOf(c), 1); continue; }
        } else { const to = i++ * GAP, d = c.s - to; c.v = Math.min(210, d * 3); c.s = Math.max(to, c.s - c.v * dt); }
        const [x, y, a] = POS[r](c.s);
        c.el.setAttribute('transform', `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${a})`);
      }
    }
  }
  const put = (el, v) => { if (el.textContent !== v) el.textContent = v; };
  function draw() {
    const t = tx(), p = ctl.pair, o = OTHER[p];
    for (const r of ROADS) {
      const lamp = $(`[data-sig="${r}"]`), c = ctl.color(r);
      if (lamp.dataset.c !== c) lamp.dataset.c = c;
      put($('#n-' + r), String(ctl.queues[r]));
    }
    put($('#phase'), ctl.state === 'ALL_RED' ? t.phase.ALL_RED : `${t.phase[ctl.state]}: ${t.pair[p]}`);
    $('#phase').dataset.c = { GREEN: 'G', YELLOW: 'Y', ALL_RED: 'R' }[ctl.state];
    const left = Math.max(1, Math.ceil(ctl.planned - ctl.elapsed()));
    put($('#why'), t[ctl.rule](t.pair[p], t.pair[o], ctl.demand(p), ctl.demand(o), left));
  }
  function label() {
    const t = tx();
    document.querySelectorAll('[data-road]').forEach(e => put(e, t.road[e.dataset.road]));
    document.querySelectorAll('[data-add]').forEach(b => {
      const [r, d] = b.dataset.add.split(',');
      b.setAttribute('aria-label', (d > 0 ? t.add : t.remove)(t.road[r]));
    });
    put($('#pause'), paused ? t.play : t.pause);
    draw();
  }
  function tick() {
    ctl.step(.05);
    for (const r of ROADS) sync(r, false);
    if (auto && ctl.t >= nextCar) {
      const r = ROADS[Math.floor(Math.random() * 4)];
      if (ctl.queues[r] < 9) set(r, ctl.queues[r] + 1);
      nextCar = ctl.t + 1.2 + Math.random() * 2.6;
    }
  }
  function frame(now) {
    if (!visible) return;
    const dt = Math.min(.1, (now - last) / 1000 || 0); last = now;
    if (!paused) { acc += dt * speed; while (acc >= .05) { tick(); acc -= .05; } move(dt * speed); draw(); }
    requestAnimationFrame(frame);
  }
  const refresh = () => { move(0); draw(); };

  document.querySelectorAll('[data-add]').forEach(b => b.onclick = () => { const [r, d] = b.dataset.add.split(','); set(r, ctl.queues[r] + +d); refresh(); });
  const PRE = { even: [10, 10, 10, 10], side: [1, 1, 9, 7], one: [1, 0, 0, 0], clear: [0, 0, 0, 0] };
  document.querySelectorAll('[data-pre]').forEach(b => b.onclick = () => { ROADS.forEach((r, i) => set(r, PRE[b.dataset.pre][i])); auto = false; $('#auto').checked = false; refresh(); });
  $('#auto').onchange = e => { auto = e.target.checked; nextCar = ctl.t + .5; };
  document.querySelectorAll('[name=speed]').forEach(i => i.onchange = () => { speed = +i.value; });
  $('#pause').onclick = () => { paused = !paused; label(); };
  document.addEventListener('langchange', label);

  [5, 3, 4, 6].forEach((n, i) => { set(ROADS[i], n); cars[ROADS[i]].forEach((c, k) => { c.s = k * GAP; }); });
  move(0); label();
  // The model only runs while it is on screen.
  const stage = new IntersectionObserver(([e]) => {
    const was = visible; visible = e.isIntersecting;
    if (visible && !was) { last = performance.now(); requestAnimationFrame(frame); }
  });
  stage.observe($('.simgrid'));
})();
