() => {
  const VW = window.innerWidth, VH = window.innerHeight;
  const de = document.documentElement, bd = document.body;
  const CS = (el) => getComputedStyle(el);
  const R = (el) => {
    const r = el.getBoundingClientRect();
    return { x: Math.round(r.x * 10) / 10, y: Math.round(r.y * 10) / 10, w: Math.round(r.width * 10) / 10,
      h: Math.round(r.height * 10) / 10, left: Math.round(r.left), right: Math.round(r.right),
      top: Math.round(r.top), bottom: Math.round(r.bottom) };
  };
  const vis = (el) => {
    if (!el || el.nodeType !== 1) return false;
    if (el.closest('[hidden]')) return false;
    // Un <details> chiuso in Chromium lascia rect e computed style normali ai
    // figli (content-visibility non riflessa): va escluso esplicitamente.
    for (let a = el; a && a !== document.body; a = a.parentElement) {
      if (a.tagName === 'DETAILS' && !a.open) {
        const s = a.querySelector(':scope > summary');
        if (!s || !s.contains(el)) return false;
      }
    }
    const c = CS(el);
    if (c.display === 'none' || c.visibility === 'hidden' || c.visibility === 'collapse') return false;
    if (parseFloat(c.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return !(r.width < 0.5 || r.height < 0.5);
  };
  const textOf = (el) => ((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim());
  const sel = (el) => {
    if (!el || el.nodeType !== 1) return '';
    const tag = el.tagName.toLowerCase();
    if (el.id) return tag + '#' + el.id;
    let s = tag;
    if (el.className && typeof el.className === 'string') {
      const cls = el.className.trim().split(/\s+/).filter(Boolean).slice(0, 2);
      if (cls.length) s += '.' + cls.join('.');
    }
    const p = el.parentElement;
    if (p) {
      const sibs = Array.from(p.children).filter((x) => x.tagName === el.tagName);
      if (sibs.length > 1) s += ':nth-of-type(' + (sibs.indexOf(el) + 1) + ')';
    }
    return s;
  };
  const parseColor = (str) => {
    if (!str) return null;
    const m = str.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(',').map((x) => parseFloat(x));
    return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
  };
  const blend = (fg, bg) => {
    const a = fg[3] + bg[3] * (1 - fg[3]);
    if (a <= 0) return [0, 0, 0, 0];
    return [(fg[0] * fg[3] + bg[0] * bg[3] * (1 - fg[3])) / a,
            (fg[1] * fg[3] + bg[1] * bg[3] * (1 - fg[3])) / a,
            (fg[2] * fg[3] + bg[2] * bg[3] * (1 - fg[3])) / a, a];
  };
  const effBg = (el) => {
    let stack = [], unknown = false, n = el;
    while (n && n.nodeType === 1) {
      const c = CS(n);
      if (c.backgroundImage && c.backgroundImage !== 'none') unknown = true;
      const bg = parseColor(c.backgroundColor);
      if (bg && bg[3] > 0) {
        stack.push(bg);
        if (bg[3] >= 0.999) break;
      }
      n = n.parentElement;
    }
    let out = [255, 255, 255, 1];
    for (let i = stack.length - 1; i >= 0; i--) out = blend(stack[i], out);
    return { color: out, unknown: unknown };
  };
  const lum = (c) => {
    const f = (v) => { v = v / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
  };
  const contrast = (a, b) => {
    const l1 = lum(a), l2 = lum(b);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  };
  const accName = (el) => {
    const al = el.getAttribute('aria-label');
    if (al && al.trim()) return al.trim();
    const lbl = el.getAttribute('aria-labelledby');
    if (lbl) {
      const t = lbl.split(/\s+/).map((id) => { const e = document.getElementById(id); return e ? (e.textContent || '').trim() : ''; }).join(' ').trim();
      if (t) return t;
    }
    const title = (el.getAttribute('title') || '').trim();
    const tag = el.tagName;
    if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') {
      if ((el.type === 'submit' || el.type === 'button') && (el.value || '').trim()) return el.value.trim();
      if (el.id) {
        const l = document.querySelector('label[for="' + el.id + '"]');
        if (l && (l.textContent || '').trim()) return (l.textContent || '').trim();
      }
      const cl = el.closest('label');
      if (cl && (cl.textContent || '').trim()) return (cl.textContent || '').trim();
      if (el.getAttribute('placeholder')) return el.getAttribute('placeholder');
      if (title) return title;
      return '';
    }
    const t = textOf(el);
    if (t) return t.slice(0, 100);
    if (tag === 'IMG') return (el.getAttribute('alt') || '').trim() || title;
    return title;
  };

  // ---------- 1. page overflow ----------
  const overflowOff = [], clippedList = [];
  let clippedCount = 0;
  const all = Array.from(document.querySelectorAll('body *'));
  for (const el of all) {
    const tag = el.tagName;
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'LINK' || tag === 'META' || tag === 'TITLE') continue;
    if (el.closest('.skip')) continue; // skip-link fuori schermo per design (visibile su :focus)
    if (!vis(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.right <= VW + 1 && r.left >= -1) continue;
    let inScroller = false;
    let p = el.parentElement;
    while (p && p !== document.body) {
      const c = CS(p);
      if (c.overflowX === 'auto' || c.overflowX === 'scroll' || c.overflowX === 'hidden' || c.overflowX === 'clip') {
        const pr = p.getBoundingClientRect();
        if (pr.width > 0 && pr.left >= -1 && pr.right <= VW + 1) { inScroller = true; break; }
      }
      p = p.parentElement;
    }
    const item = { sel: sel(el), tag: tag.toLowerCase(), text: textOf(el).slice(0, 60),
      left: Math.round(r.left), right: Math.round(r.right), w: Math.round(r.width), h: Math.round(r.height),
      top: Math.round(r.top), pos: CS(el).position };
    if (inScroller) {
      clippedCount++;
      if (clippedList.length < 10) clippedList.push(item);
    } else {
      overflowOff.push(item);
    }
  }
  overflowOff.sort((a, b) => Math.max(b.right - VW, -b.left) - Math.max(a.right - VW, -a.left));

  // ---------- 2. touch targets ----------
  const IQ = 'a[href], button, select, textarea, input:not([type="hidden"]), summary, [role="button"], [role="tab"], [role="switch"], [onclick], [tabindex="0"]';
  const interSeen = new Set(), inter = [];
  for (const el of Array.from(document.querySelectorAll(IQ))) {
    if (interSeen.has(el)) continue;
    interSeen.add(el);
    if (el.disabled) continue;
    if (el.getAttribute('aria-hidden') === 'true') continue;
    if (!vis(el)) continue;
    inter.push(el);
  }
  const touch = { total: 0, lt44: 0, lt32: 0, lt24: 0, inlineProseExcluded: 0,
    lt44NoInline: 0, lt32NoInline: 0, lt24NoInline: 0, byTagLt44: {}, offenders: [] };
  for (const el of inter) {
    const r = el.getBoundingClientRect();
    const w = Math.round(r.width * 10) / 10, h = Math.round(r.height * 10) / 10;
    const c = CS(el);
    // 1.3.2.31 - i link di attribuzione Leaflet/OSM sono testo legale inline, non touch target
    const inlineProse = el.tagName === 'A' && c.display === 'inline' && ((el.parentElement && textOf(el.parentElement).length > 40) || !!(el.closest && el.closest('.leaflet-control-attribution')));
    const small44 = w < 44 || h < 44, small32 = w < 32 || h < 32, small24 = w < 24 || h < 24;
    touch.total++;
    if (inlineProse) { touch.inlineProseExcluded++; continue; }
    if (small44) { touch.lt44++; touch.lt44NoInline++; const t = el.tagName.toLowerCase(); touch.byTagLt44[t] = (touch.byTagLt44[t] || 0) + 1; }
    if (small32) { touch.lt32++; touch.lt32NoInline++; }
    if (small24) { touch.lt24++; touch.lt24NoInline++; }
    if (small44) {
      touch.offenders.push({ sel: sel(el), tag: el.tagName.toLowerCase(), text: textOf(el).slice(0, 45),
        name: (el.getAttribute('aria-label') || '').slice(0, 40), w: w, h: h,
        x: Math.round(r.x), y: Math.round(r.y), fs: Math.round(parseFloat(c.fontSize) * 10) / 10 });
    }
  }
  touch.offenders.sort((a, b) => Math.min(a.w, a.h) - Math.min(b.w, b.h));
  touch.offenders = touch.offenders.slice(0, 30);

  // ---------- 3. readability / contrast ----------
  const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'OPTION', 'OPTGROUP', 'TEMPLATE', 'TITLE', 'META', 'LINK', 'HEAD', 'DATALIST', 'BR', 'HR', 'SOURCE', 'TRACK']);
  const font = { totalTextEls: 0, lt12: 0, lt11: 0, lt10: 0, sizes: {}, offenders: [] };
  const con = { evaluated: 0, failed: 0, failedLarge: 0, failedNormal: 0, unknownBg: 0, minRatio: null, offenders: [] };
  for (const el of all) {
    if (SKIP.has(el.tagName)) continue;
    if (el.ownerSVGElement || el.tagName.toLowerCase() === 'svg') continue;
    let hasText = false;
    for (const n of el.childNodes) { if (n.nodeType === 3 && n.textContent.trim().length > 0) { hasText = true; break; } }
    if (!hasText) continue;
    if (!vis(el)) continue;
    const c = CS(el);
    const fs = Math.round(parseFloat(c.fontSize) * 100) / 100;
    if (!fs || isNaN(fs)) continue;
    font.totalTextEls++;
    const key = String(fs);
    font.sizes[key] = (font.sizes[key] || 0) + 1;
    if (fs < 12) font.lt12++;
    if (fs < 11) font.lt11++;
    if (fs < 10) font.lt10++;
    if (fs < 11) {
      font.offenders.push({ sel: sel(el), text: textOf(el).slice(0, 50), fs: fs, color: c.color });
    }
    const fg = parseColor(c.color);
    const bgi = effBg(el);
    if (!fg) continue;
    let fgc = fg;
    if (fg[3] < 0.999) fgc = blend(fg, bgi.color);
    const ratio = contrast(fgc, bgi.color);
    if (bgi.unknown) { con.unknownBg++; continue; }
    con.evaluated++;
    const fw = parseInt(c.fontWeight, 10) || 400;
    const large = fs >= 24 || (fs >= 18.66 && fw >= 700);
    const need = large ? 3.0 : 4.5;
    if (con.minRatio === null || ratio < con.minRatio) con.minRatio = Math.round(ratio * 100) / 100;
    if (ratio < need) {
      con.failed++;
      if (large) con.failedLarge++; else con.failedNormal++;
      con.offenders.push({ sel: sel(el), text: textOf(el).slice(0, 50), fs: fs, fw: fw,
        fg: c.color, bg: 'rgb(' + bgi.color.slice(0, 3).map(Math.round).join(',') + ')',
        ratio: Math.round(ratio * 100) / 100, need: need, large: large });
    }
  }
  font.offenders.sort((a, b) => a.fs - b.fs);
  font.offenders = font.offenders.slice(0, 30);
  font.sizesSorted = Object.keys(font.sizes).map((k) => ({ px: parseFloat(k), n: font.sizes[k] })).sort((a, b) => a.px - b.px).slice(0, 12);
  delete font.sizes;
  con.offenders.sort((a, b) => a.ratio - b.ratio);
  con.offenders = con.offenders.slice(0, 30);

  // ---------- 4. static accessibility ----------
  const a11y = { buttons: 0, links: 0, inputs: 0, selects: 0, summaries: 0, unnamed: [], unnamedCount: 0,
    images: 0, imagesNoAlt: 0, lang: de.getAttribute('lang') || bd.getAttribute('lang') || '',
    title: document.title, headings: {}, landmarks: {}, ariaLive: 0, roles: {}, tabindex0: 0, skipLink: false };
  for (const el of Array.from(document.querySelectorAll('body *'))) {
    const tag = el.tagName;
    if (tag === 'BUTTON' || tag === 'A' || tag === 'INPUT' || tag === 'SELECT' || tag === 'SUMMARY' || tag === 'TEXTAREA') {
      if (!vis(el)) continue;
      const k = tag === 'A' ? 'links' : tag === 'BUTTON' ? 'buttons' : tag === 'INPUT' ? 'inputs' : tag === 'SELECT' ? 'selects' : tag === 'SUMMARY' ? 'summaries' : null;
      if (k) a11y[k]++;
      if ((tag === 'BUTTON' || tag === 'A' || (tag === 'INPUT' && !['hidden', 'checkbox', 'radio'].includes(el.type)) || tag === 'SELECT') && !accName(el)) {
        a11y.unnamedCount++;
        if (a11y.unnamed.length < 20) a11y.unnamed.push({ sel: sel(el), tag: tag.toLowerCase(), type: el.type || '' });
      }
    }
    if (tag === 'IMG') { a11y.images++; if (!el.hasAttribute('alt') || !(el.getAttribute('alt') || '').trim()) a11y.imagesNoAlt++; }
    const hm = /^H([1-6])$/.exec(tag);
    if (hm) { const k = 'h' + hm[1]; a11y.headings[k] = (a11y.headings[k] || 0) + 1; }
    if (tag === 'HEADER' || tag === 'MAIN' || tag === 'NAV' || tag === 'FOOTER' || tag === 'ASIDE') {
      a11y.landmarks[tag.toLowerCase()] = (a11y.landmarks[tag.toLowerCase()] || 0) + 1;
    }
    if (el.hasAttribute('aria-live')) a11y.ariaLive++;
    const role = el.getAttribute('role');
    if (role) a11y.roles[role] = (a11y.roles[role] || 0) + 1;
    if (el.getAttribute('tabindex') === '0') a11y.tabindex0++;
    if (tag === 'A' && /^#/.test(el.getAttribute('href') || '') && /skip|salta/i.test((el.textContent || '') + (el.className || ''))) a11y.skipLink = true;
  }
  a11y.headingsList = Array.from(document.querySelectorAll('h1,h2,h3')).slice(0, 25).map((h) => ({ tag: h.tagName.toLowerCase(), text: textOf(h).slice(0, 70), visible: vis(h) }));

  // ---------- 5. landmarks / nav ----------
  const IDS = ['help-btn', 'help-modal', 'help-close', 'intro-banner', 'intro-reopen', 'product-select', 'product-select-row', 'metric-select',
    'metric-select-row', 'app-mode-select', 'btn-d0', 'btn-d1', 'btn-d2', 'sync-timeline-panel', 'live-panel', 'sources-panel', 'forecast-maps-panel',
    'nowcast-panel', 'teleconn-panel', 'indici-panel', 'forecast-legend-panel', 'mare-panel', 'legend-container', 'radar-legend', 'app-footer',
    'leaflet-map', 'risk-summary', 'stale-banner', 'stale-badge', 'hydro-panel', 'sc-radar-panel', 'forecast-slot-container', 'nc-view-label',
    'card', 'geo-input', 'geo-me', 'geo-list', 'layer-select', 'map', 'live-nowcast-sec', 'map-coast', 'panel-mareggiate', 'panel-coste', 'panel-mappa',
    'events-list', 'zone-cards', 'coast-tbody', 'point-panel'];
  const LM = {};
  for (const id of IDS) {
    const el = document.getElementById(id);
    if (!el) { continue; }
    LM[id] = { vis: vis(el), rect: vis(el) ? R(el) : null };
  }
  const fixed = [];
  for (const el of all) {
    if (CS(el).position !== 'fixed') continue;
    if (!vis(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    fixed.push({ sel: sel(el), text: textOf(el).slice(0, 35), rect: R(el), z: CS(el).zIndex });
  }
  const scrollers = [];
  for (const el of all) {
    if (!vis(el)) continue;
    const c = CS(el);
    if ((c.overflowX === 'auto' || c.overflowX === 'scroll') && el.scrollWidth > el.clientWidth + 2) {
      scrollers.push({ sel: sel(el), clientW: el.clientWidth, scrollW: el.scrollWidth,
        items: el.children.length, rect: R(el) });
    }
  }
  const selects = [];
  for (const el of Array.from(document.querySelectorAll('select'))) {
    if (!vis(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.top > VH * 1.2) continue;
    selects.push({ id: el.id || '', sel: sel(el), rect: R(el), fs: parseFloat(CS(el).fontSize), options: el.options ? el.options.length : 0 });
  }

  // ---------- 6. perf ----------
  const res = performance.getEntriesByType('resource');
  const byType = {}; let transfer = 0;
  for (const r of res) { const t = r.initiatorType || 'other'; byType[t] = (byType[t] || 0) + 1; transfer += (r.transferSize || 0); }
  const nav = performance.getEntriesByType('navigation')[0];
  const topRes = res.map((r) => {
    let u = r.name || ''; try { u = new URL(u).pathname; } catch (e) {}
    return { path: u.slice(0, 90), kb: Math.round((r.transferSize || r.decodedBodySize || 0) / 1024), type: r.initiatorType || '', durMs: Math.round(r.duration || 0) };
  }).sort((a, b) => b.kb - a.kb).slice(0, 10);
  const perf = { resources: res.length, byType: byType, transferKB: Math.round(transfer / 1024), topResources: topRes,
    domNodes: document.getElementsByTagName('*').length,
    heapMB: (performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1048576 * 10) / 10 : null),
    dclMs: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
    loadMs: nav ? Math.round(nav.loadEventEnd) : null, nowMs: Math.round(performance.now()) };

  // ---------- 7. map coverage ----------
  let mapMeta = null;
  const mapEl = document.getElementById('leaflet-map') || document.getElementById('map');
  if (mapEl && vis(mapEl)) {
    const mr = mapEl.getBoundingClientRect();
    const ctrls = Array.from(document.querySelectorAll('.map-corner-switches > *, .leaflet-control-zoom, .leaflet-control-attribution, #forecast-slot-container, #nc-view-label, .leaflet-control-layers'));
    let covered = 0; const list = [];
    for (const c of ctrls) {
      if (!vis(c)) continue;
      const r = c.getBoundingClientRect();
      const ix = Math.max(0, Math.min(r.right, mr.right) - Math.max(r.left, mr.left));
      const iy = Math.max(0, Math.min(r.bottom, mr.bottom) - Math.max(r.top, mr.top));
      const a = ix * iy;
      if (a > 0) {
        covered += a;
        list.push({ sel: sel(c), text: textOf(c).slice(0, 25), rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
          areaPct: Math.round(a / (mr.width * mr.height) * 1000) / 10 });
      }
    }
    mapMeta = { rect: [Math.round(mr.x), Math.round(mr.y), Math.round(mr.width), Math.round(mr.height)],
      viewportH: VH, visibleH: Math.max(0, Math.round(Math.min(mr.bottom, VH) - Math.max(mr.top, 0))),
      controls: list, coveredPctSum: Math.round(covered / (mr.width * mr.height) * 1000) / 10 };
  }

  // active: html/body classes
  return {
    map: mapMeta,
    viewport: { w: VW, h: VH, dpr: window.devicePixelRatio, docW: de.scrollWidth, bodyW: bd ? bd.scrollWidth : null, docH: de.scrollHeight,
      overflowX: de.scrollWidth - VW, bodyOverflowX: bd ? bd.scrollWidth - VW : null,
      htmlClass: de.className, bodyClass: bd ? bd.className : '' },
    overflow: { unclippedCount: overflowOff.length, clippedInScrollers: clippedCount,
      offenders: overflowOff.slice(0, 20), clippedSample: clippedList },
    touch: touch,
    font: font,
    contrast: con,
    a11y: a11y,
    landmarks: LM,
    fixed: fixed.slice(0, 20),
    scrollers: scrollers.slice(0, 12),
    selectsVisibleTop: selects.slice(0, 20),
    perf: perf,
    scrollY: Math.round(window.scrollY),
    bodyTextLen: textOf(bd || de).length
  };
}
