/* Small SVG/HTML chart kit for Steam Tracker (no dependencies).
   Rules followed: thin bars (<=24px) with 4px rounded data ends, 2px surface gaps, 2px lines,
   solid hairline grids, text in text colours (never series colours), tooltips on hover AND
   keyboard focus (arrow keys), every label inserted with textContent. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  let uid = 0;

  function s(tag, attrs, parent) {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === undefined || v === null) continue;
      if (k === "text") el.textContent = v;
      else if (k === "style") el.setAttribute("style", v);
      else el.setAttribute(k, v);
    }
    if (parent) parent.appendChild(el);
    return el;
  }

  function h(tag, attrs, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "style") el.setAttribute("style", v);
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const c of children.flat()) {
      if (c === null || c === undefined || c === false) continue;
      el.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return el;
  }

  // ------------------------------------------------------------------ tooltip
  const tip = {
    el: null,
    get() { return (this.el = this.el || document.getElementById("tooltip")); },
    show(content, x, y) {
      const el = this.get();
      if (!el) return;
      el.replaceChildren(content);
      el.hidden = false;
      const pad = 14;
      const r = el.getBoundingClientRect();
      let left = x + pad, top = y + pad;
      if (left + r.width > window.innerWidth - 8) left = x - r.width - pad;
      if (top + r.height > window.innerHeight - 8) top = y - r.height - pad;
      el.style.left = Math.max(8, left) + "px";
      el.style.top = Math.max(8, top) + "px";
    },
    hide() { const el = this.get(); if (el) el.hidden = true; },
  };

  function tipBody(title, rows) {
    const box = h("div");
    if (title) box.appendChild(h("div", { class: "tt-title" }, title));
    for (const r of rows) {
      const row = h("div", { class: "tt-row" });
      if (r.color) row.appendChild(h("span", { class: "ln", style: `background:${r.color}` }));
      row.appendChild(h("b", {}, r.value));
      if (r.label) row.appendChild(h("span", { class: "lab" }, r.label));
      box.appendChild(row);
    }
    return box;
  }

  // ------------------------------------------------------------------ scales
  /* Round step (1, 2, 2.5 or 5 x 10^n) giving about `count` intervals up to `max`. */
  function niceStep(max, count) {
    const raw = max / Math.max(1, count);
    const exp = Math.pow(10, Math.floor(Math.log10(raw)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * exp >= raw) return m * exp;
    return 10 * exp;
  }
  function scale(max, count = 4) {
    if (!(max > 0)) return { max: 1, ticks: [0, 0.25, 0.5, 0.75, 1].slice(0, count + 1) };
    const step = niceStep(max, count);
    const top = Math.ceil(max / step - 1e-9) * step;
    const out = [];
    for (let v = 0; v <= top + step / 2; v += step) out.push(+v.toFixed(6));
    return { max: top, ticks: out };
  }
  function niceMax(max) { return scale(max).max; }

  // Column path: grows up from the baseline, 4px rounded data end, square at the baseline.
  function colPath(x, y, w, hgt, r) {
    r = Math.max(0, Math.min(r, w / 2, hgt));
    return `M${x},${y + hgt}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + hgt}Z`;
  }

  // Keyboard + pointer interaction shared by indexed charts.
  function interactive(svgEl, count, onFocus, onBlur) {
    let index = -1;
    svgEl.setAttribute("tabindex", "0");
    svgEl.addEventListener("keydown", (e) => {
      if (!count) return;
      if (e.key === "ArrowRight" || e.key === "ArrowDown") index = Math.min(count - 1, index + 1);
      else if (e.key === "ArrowLeft" || e.key === "ArrowUp") index = Math.max(0, index - 1);
      else if (e.key === "Home") index = 0;
      else if (e.key === "End") index = count - 1;
      else if (e.key === "Escape") { onBlur(); return; }
      else return;
      e.preventDefault();
      onFocus(index, null);
    });
    svgEl.addEventListener("blur", onBlur);
    svgEl.addEventListener("pointerleave", onBlur);
    return { set(i) { index = i; } };
  }

  /* Diagonal texture for "estimated" and "unknown" fills: stripes of `color` on `bg`.
     45° marks estimates (hidden play), 135° marks unknown time, so they differ beyond colour. */
  function hatch(root, color, opts = {}) {
    const id = `hp-${++uid}`;
    const defs = root.querySelector("defs") || s("defs", {}, root);
    const size = opts.size || 6;
    const p = s("pattern", { id, patternUnits: "userSpaceOnUse", width: size, height: size, patternTransform: `rotate(${opts.angle || 45})` }, defs);
    s("rect", { width: size, height: size, style: `fill:${opts.bg || "var(--surface)"}` }, p);
    s("rect", { width: opts.line || 2.4, height: size, style: `fill:${color}` }, p);
    return `url(#${id})`;
  }
  const FILL_HIDDEN = { bg: "color-mix(in srgb, var(--st-ingame) 16%, var(--surface))", angle: 45 };
  const FILL_UNKNOWN = { bg: "var(--surface)", angle: 135, line: 1.6 };

  function anchorOf(svgEl, x, y) {
    const r = svgEl.getBoundingClientRect();
    const vb = svgEl.viewBox.baseVal;
    const sx = r.width / (vb.width || r.width);
    return [r.left + x * sx, r.top + y * sx];
  }

  // ------------------------------------------------------------------ columns
  /* opts: {categories, series:[{label,color,values}], stacked, height, yFormat, valueFormat,
            xLabel(i)->string|null, title(i)->string, bands:[{from,to,label}], highlight, maxBar,
            missingLabel} — with missingLabel, a column whose values are all null is drawn as
            unknown (hatched) and its tooltip says so, instead of passing for 0. */
  function columns(el, opts) {
    const width = Math.max(260, el.clientWidth || 600);
    const height = opts.height || 220;
    const m = { top: 12, right: 8, bottom: 26, left: 44 };
    const n = opts.categories.length;
    const series = opts.series;
    const totals = opts.categories.map((_, i) =>
      opts.stacked ? series.reduce((a, sr) => a + (sr.values[i] || 0), 0) : Math.max(...series.map((sr) => sr.values[i] || 0)));
    const sc = scale(Math.max(opts.minMax || 0, ...totals), opts.tickCount || 4);
    const max = sc.max;
    const iw = width - m.left - m.right, ih = height - m.top - m.bottom;
    const band = iw / Math.max(1, n);
    const groups = opts.stacked ? 1 : series.length;
    const barW = Math.max(2, Math.min(opts.maxBar || 24, (band - 2) / groups - (groups > 1 ? 2 : 0)));
    const y = (v) => m.top + ih - (v / max) * ih;

    const root = s("svg", { class: "chart", viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": opts.ariaLabel || "" });
    const fills = series.map((sr) => (sr.pattern ? hatch(root, sr.color, sr.pattern === "unknown" ? FILL_UNKNOWN : FILL_HIDDEN) : sr.color));
    const bandLabels = [];
    for (const b of opts.bands || []) {
      const x0 = m.left + b.from * band, x1 = m.left + Math.min(n, b.to) * band;
      s("rect", { class: "band", x: x0, y: m.top, width: Math.max(0, x1 - x0), height: ih }, root);
      if (b.label) bandLabels.push({ class: "band-label", x: x0 + 4, y: m.top + 11, text: b.label, maxWidth: x1 - x0 - 8 });
    }
    const missing = (i) => !!opts.missingLabel && series.every((sr) => sr.values[i] === null || sr.values[i] === undefined);
    const anyMissing = opts.categories.some((_, i) => missing(i));
    if (anyMissing) {
      const unknown = hatch(root, "var(--axis)", FILL_UNKNOWN);
      for (let i = 0; i < n; i++) {
        if (missing(i)) s("rect", { class: "unknown", x: m.left + band * i + 1, y: m.top, width: Math.max(1, band - 2), height: ih, rx: 2, style: `fill:${unknown}` }, root);
      }
    }
    const grid = s("g", { class: "grid" }, root);
    for (const t of sc.ticks) {
      if (t > 0) s("line", { x1: m.left, x2: width - m.right, y1: y(t), y2: y(t) }, grid);
      s("text", { class: "tick", x: m.left - 8, y: y(t) + 4, "text-anchor": "end", text: (opts.yFormat || String)(t) }, root);
    }
    s("line", { class: "baseline", x1: m.left, x2: width - m.right, y1: y(0), y2: y(0) }, root);

    const marks = s("g", {}, root);
    const colGroups = [];
    for (let i = 0; i < n; i++) {
      const g = s("g", { class: "mark" }, marks);
      colGroups.push(g);
      const cx = m.left + band * i + band / 2;
      if (opts.stacked) {
        let acc = 0;
        const parts = series.map((sr, k) => ({ v: sr.values[i] || 0, color: fills[k], k })).filter((p) => p.v > 0);
        parts.forEach((p, idx) => {
          const y0 = y(acc), y1 = y(acc + p.v);
          acc += p.v;
          const top = idx === parts.length - 1;
          const hgt = Math.max(0, y0 - y1 - (idx > 0 ? 2 : 0));
          if (hgt <= 0) return;
          const x = cx - barW / 2;
          if (top) s("path", { d: colPath(x, y1, barW, hgt, 4), style: `fill:${p.color}` }, g);
          else s("rect", { x, y: y1, width: barW, height: hgt, style: `fill:${p.color}` }, g);
        });
      } else {
        series.forEach((sr, k) => {
          const v = sr.values[i] || 0;
          if (v <= 0) return;
          const x = cx - (groups * barW + (groups - 1) * 2) / 2 + k * (barW + 2);
          const yy = y(v);
          s("path", { d: colPath(x, yy, barW, y(0) - yy, 4), style: `fill:${fills[k]}` }, g);
        });
      }
      if (opts.highlight !== undefined && opts.highlight !== null && i !== opts.highlight) g.classList.add("dim");
      if (opts.faded && opts.faded(i)) g.classList.add("faded");
      const label = opts.xLabel ? opts.xLabel(i) : opts.categories[i];
      if (label) s("text", { class: "tick", x: cx, y: height - 8, "text-anchor": "middle", text: label }, root);
    }

    for (const { maxWidth, ...l } of bandLabels) {
      // on top of the bars, with a halo (CSS); dropped when it would spill out of its band
      const el = s("text", l, root);
      el.dataset.maxWidth = String(maxWidth);
    }
    const hover = s("g", {}, root);
    function focus(i, evt) {
      colGroups.forEach((g, k) => g.classList.toggle("dim", k !== i));
      const rows = missing(i) ? [{ value: opts.missingLabel }] : series.filter((sr) => !sr.optional || sr.values[i] > 0).map((sr) => ({
        color: sr.color, label: series.length > 1 ? sr.label : opts.valueLabel || "",
        value: (opts.valueFormat || opts.yFormat || String)(sr.values[i] || 0),
      }));
      if (!missing(i) && opts.totalLabel && series.length > 1) rows.push({ value: (opts.valueFormat || String)(totals[i]), label: opts.totalLabel });
      if (!missing(i) && opts.extraRows) rows.push(...opts.extraRows(i));
      const title = opts.title ? opts.title(i) : opts.categories[i];
      const [ax, ay] = evt ? [evt.clientX, evt.clientY] : anchorOf(root, m.left + band * i + band / 2, y(totals[i]));
      tip.show(tipBody(title, rows), ax, ay);
      ctrl.set(i);
    }
    function blur() {
      colGroups.forEach((g, k) => g.classList.toggle("dim", opts.highlight !== undefined && opts.highlight !== null && k !== opts.highlight));
      tip.hide();
    }
    for (let i = 0; i < n; i++) {
      const hit = s("rect", { class: "hit", x: m.left + band * i, y: m.top, width: band, height: ih + 4 }, hover);
      hit.addEventListener("pointermove", (e) => focus(i, e));
    }
    const ctrl = interactive(root, n, focus, blur);
    el.replaceChildren(root);
    // Text can only be measured once it is in the document.
    for (const l of root.querySelectorAll("text.band-label[data-max-width]")) {
      try { if (l.getComputedTextLength() > Number(l.dataset.maxWidth)) l.remove(); } catch (_) { /* not rendered */ }
    }
    return root;
  }

  // ------------------------------------------------------------------ ranges (daily rhythm)
  /* opts: {categories, items:[{lo,hi,loOpen,hiOpen,gaps:[[a,b]]}|null], yMin, yMax, yFormat, color, title(i), xLabel(i),
            tooltip(i)->rows}. An open end (the tracker wasn't watching there) gets a dotted
            continuation; gaps are drawn as unknown (hatched) behind the bar. */
  function ranges(el, opts) {
    const width = Math.max(260, el.clientWidth || 600);
    const height = opts.height || 240;
    const m = { top: 10, right: 8, bottom: 26, left: 48 };
    const n = opts.categories.length;
    const iw = width - m.left - m.right, ih = height - m.top - m.bottom;
    const band = iw / Math.max(1, n);
    const barW = Math.max(3, Math.min(14, band - 4));
    const y = (v) => m.top + ((v - opts.yMin) / (opts.yMax - opts.yMin)) * ih;
    const root = s("svg", { class: "chart", viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": opts.ariaLabel || "" });
    const grid = s("g", { class: "grid" }, root);
    const yTicks = opts.yTicks || [];
    if (!yTicks.length) for (let v = opts.yMin; v <= opts.yMax; v += opts.yStep || 4) yTicks.push(v);
    for (const v of yTicks) {
      s("line", { x1: m.left, x2: width - m.right, y1: y(v), y2: y(v) }, grid);
      s("text", { class: "tick", x: m.left - 8, y: y(v) + 4, "text-anchor": "end", text: opts.yFormat(v) }, root);
    }
    let nightLabel = null;
    if (opts.night) {
      const [a, b] = opts.night;
      s("rect", { class: "band", x: m.left, y: y(a), width: iw, height: y(b) - y(a) }, root);
      if (opts.nightLabel) nightLabel = { class: "band-label", x: width - m.right - 4, y: y(b) - 5, "text-anchor": "end", text: opts.nightLabel };
    }
    const marks = [];
    const unknown = opts.items.some((it) => it && it.gaps && it.gaps.length) ? hatch(root, "var(--axis)", FILL_UNKNOWN) : null;
    const clampY = (v) => y(Math.max(opts.yMin, Math.min(opts.yMax, v)));
    for (let i = 0; i < n; i++) {
      const it = opts.items[i];
      const cx = m.left + band * i + band / 2;
      const g = s("g", { class: "mark" }, root);
      marks.push(g);
      if (it) {
        for (const [a, b] of it.gaps || []) {
          const ya = clampY(a), yb = clampY(b);
          if (yb - ya > 0.5) s("rect", { x: m.left + band * i + 1, y: ya, width: Math.max(1, band - 2), height: yb - ya, rx: 2, style: `fill:${unknown}` }, g);
        }
        const top = y(it.lo), bot = y(it.hi);
        s("rect", { x: cx - barW / 2, y: top, width: barW, height: Math.max(3, bot - top), rx: Math.min(4, barW / 2), style: `fill:${opts.color}` }, g);
        const ext = Math.min(18, ih * 0.06);
        const dotted = `stroke:${opts.color};stroke-width:2;stroke-linecap:round;stroke-dasharray:0.5 4`;
        if (it.loOpen) s("line", { x1: cx, x2: cx, y1: top - 3, y2: Math.max(m.top, top - 3 - ext), style: dotted }, g);
        if (it.hiOpen) s("line", { x1: cx, x2: cx, y1: bot + 3, y2: Math.min(m.top + ih, bot + 3 + ext), style: dotted }, g);
      }
      const label = opts.xLabel ? opts.xLabel(i) : "";
      if (label) s("text", { class: "tick", x: cx, y: height - 8, "text-anchor": "middle", text: label }, root);
    }
    if (nightLabel) s("text", nightLabel, root);
    function focus(i, evt) {
      marks.forEach((g, k) => g.classList.toggle("dim", k !== i));
      const it = opts.items[i];
      const [ax, ay] = evt ? [evt.clientX, evt.clientY] : anchorOf(root, m.left + band * i + band / 2, it ? y(it.lo) : m.top);
      tip.show(tipBody(opts.title(i), opts.tooltip(i)), ax, ay);
      ctrl.set(i);
    }
    function blur() { marks.forEach((g) => g.classList.remove("dim")); tip.hide(); }
    for (let i = 0; i < n; i++) {
      const hit = s("rect", { class: "hit", x: m.left + band * i, y: m.top, width: band, height: ih }, root);
      hit.addEventListener("pointermove", (e) => focus(i, e));
    }
    const ctrl = interactive(root, n, focus, blur);
    el.replaceChildren(root);
    return root;
  }

  // ------------------------------------------------------------------ heatmap
  /* opts: {rows:[label], cols:[label], values:[[v|null]], colLabel(j)->string|null, format(v), title(i,j)} */
  function heatmap(el, opts) {
    const width = Math.max(300, el.clientWidth || 600);
    const nr = opts.rows.length, nc = opts.cols.length;
    const m = { top: 4, right: 4, bottom: 22, left: 40 };
    const cw = (width - m.left - m.right) / nc;
    const ch = Math.max(16, Math.min(26, cw * 0.9));
    const height = m.top + nr * ch + m.bottom;
    const flat = opts.values.flat().filter((v) => v !== null && v !== undefined);
    const max = Math.max(1e-9, ...flat);
    const steps = 7;
    const root = s("svg", { class: "chart", viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": opts.ariaLabel || "" });
    // "not observed" cells are hatched so they never look like a real zero
    const hatchId = `hatch-${++uid}`;
    const pattern = s("pattern", { id: hatchId, patternUnits: "userSpaceOnUse", width: 5, height: 5, patternTransform: "rotate(45)" }, s("defs", {}, root));
    s("rect", { width: 5, height: 5, style: "fill:var(--surface)" }, pattern);
    s("line", { x1: 0, y1: 0, x2: 0, y2: 5, style: "stroke:var(--axis);stroke-width:1.4" }, pattern);
    const cells = [];
    for (let i = 0; i < nr; i++) {
      s("text", { class: "tick", x: m.left - 8, y: m.top + i * ch + ch / 2 + 4, "text-anchor": "end", text: opts.rows[i] }, root);
      for (let j = 0; j < nc; j++) {
        const v = opts.values[i][j];
        const x = m.left + j * cw + 1, yy = m.top + i * ch + 1;
        let fill;
        if (v === null || v === undefined) fill = `url(#${hatchId})`;
        else if (v <= 0) fill = "var(--seq-0)";
        else fill = `var(--seq-${Math.max(1, Math.min(steps, Math.ceil((v / max) * steps)))})`;
        const r = s("rect", { x, y: yy, width: Math.max(1, cw - 2), height: ch - 2, rx: 3, style: `fill:${fill}` }, root);
        cells.push({ r, i, j, x: x + cw / 2, y: yy });
      }
    }
    for (let j = 0; j < nc; j++) {
      const label = opts.colLabel ? opts.colLabel(j) : opts.cols[j];
      if (label) s("text", { class: "tick", x: m.left + j * cw + cw / 2, y: height - 6, "text-anchor": "middle", text: label }, root);
    }
    let active = null;
    function focus(k, evt) {
      if (active) active.r.removeAttribute("stroke");
      const c = cells[k];
      active = c;
      c.r.setAttribute("stroke", "var(--ink)");
      c.r.setAttribute("stroke-width", "1.5");
      const v = opts.values[c.i][c.j];
      const [ax, ay] = evt ? [evt.clientX, evt.clientY] : anchorOf(root, c.x, c.y);
      tip.show(tipBody(opts.title(c.i, c.j), [{ value: v === null || v === undefined ? opts.noData : opts.format(v) }]), ax, ay);
      ctrl.set(k);
    }
    function blur() { if (active) active.r.removeAttribute("stroke"); active = null; tip.hide(); }
    cells.forEach((c, k) => c.r.addEventListener("pointermove", (e) => focus(k, e)));
    const ctrl = interactive(root, cells.length, focus, blur);
    el.replaceChildren(root);
    return root;
  }

  function scaleLegend(lessText, moreText, noDataText) {
    const wrap = h("div", { class: "legend" });
    const key = h("span", { class: "key" }, lessText);
    for (let i = 1; i <= 7; i++) key.appendChild(h("span", { class: "sw", style: `background:var(--seq-${i})` }));
    key.appendChild(document.createTextNode(moreText));
    wrap.appendChild(key);
    if (noDataText) wrap.appendChild(h("span", { class: "key" }, h("span", { class: "sw hatch" }), noDataText));
    return wrap;
  }

  // ------------------------------------------------------------------ lines
  /* opts: {categories, series:[{label,color,values, area}], height, yFormat, valueFormat, title(i), xLabel(i), yMax, markers:[{index,label}]} */
  function lines(el, opts) {
    const width = Math.max(260, el.clientWidth || 600);
    const height = opts.height || 220;
    const m = { top: 12, right: 12, bottom: 26, left: 44 };
    const n = opts.categories.length;
    const iw = width - m.left - m.right, ih = height - m.top - m.bottom;
    const all = opts.series.flatMap((sr) => sr.values.filter((v) => v !== null && v !== undefined));
    const sc = opts.yMax ? { max: opts.yMax, ticks: [0, opts.yMax / 4, opts.yMax / 2, (3 * opts.yMax) / 4, opts.yMax] } : scale(Math.max(...all, 0));
    const max = sc.max;
    const x = (i) => m.left + (n <= 1 ? iw / 2 : (i / (n - 1)) * iw);
    const y = (v) => m.top + ih - (v / max) * ih;
    const root = s("svg", { class: "chart", viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": opts.ariaLabel || "" });
    for (const b of opts.bands || []) {
      s("rect", { class: "band", x: x(b.from), y: m.top, width: Math.max(0, x(b.to) - x(b.from)), height: ih }, root);
      if (b.label) s("text", { class: "band-label", x: x(b.from) + 4, y: m.top + 11, text: b.label }, root);
    }
    const grid = s("g", { class: "grid" }, root);
    if (!opts.hideY) {
      for (const t of sc.ticks) {
        if (t > 0) s("line", { x1: m.left, x2: width - m.right, y1: y(t), y2: y(t) }, grid);
        s("text", { class: "tick", x: m.left - 8, y: y(t) + 4, "text-anchor": "end", text: (opts.yFormat || String)(t) }, root);
      }
    }
    s("line", { class: "baseline", x1: m.left, x2: width - m.right, y1: y(0), y2: y(0) }, root);
    for (const sr of opts.series) {
      let d = "", area = "", started = false, first = null, last = null;
      sr.values.forEach((v, i) => {
        if (v === null || v === undefined) { started = false; return; }
        d += `${started ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
        if (first === null) first = i;
        last = i;
        started = true;
      });
      if (sr.area && first !== null) {
        area = d + `L${x(last)},${y(0)}L${x(first)},${y(0)}Z`;
        s("path", { d: area, style: `fill:${sr.color};opacity:.1` }, root);
      }
      s("path", { d, fill: "none", style: `stroke:${sr.color};stroke-width:2;stroke-linejoin:round;stroke-linecap:round${sr.dashed ? ";stroke-dasharray:1 5" : ""}` }, root);
    }
    for (let i = 0; i < n; i++) {
      const label = opts.xLabel ? opts.xLabel(i) : opts.categories[i];
      if (label) s("text", { class: "tick", x: x(i), y: height - 8, "text-anchor": "middle", text: label }, root);
    }
    const cross = s("line", { class: "hover-line", y1: m.top, y2: m.top + ih, visibility: "hidden" }, root);
    const dots = opts.series.map((sr) => s("circle", { r: 4, class: "ring", style: `fill:${sr.color}`, visibility: "hidden" }, root));
    function focus(i, evt) {
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
      opts.series.forEach((sr, k) => {
        const v = sr.values[i];
        if (v === null || v === undefined) { dots[k].setAttribute("visibility", "hidden"); return; }
        dots[k].setAttribute("cx", x(i)); dots[k].setAttribute("cy", y(v)); dots[k].setAttribute("visibility", "visible");
      });
      const rows = opts.series.map((sr) => ({ color: sr.color, label: sr.label, value: sr.values[i] === null || sr.values[i] === undefined ? "–" : (opts.valueFormat || opts.yFormat || String)(sr.values[i]) }));
      const [ax, ay] = evt ? [evt.clientX, evt.clientY] : anchorOf(root, x(i), m.top);
      tip.show(tipBody(opts.title ? opts.title(i) : opts.categories[i], rows), ax, ay);
      ctrl.set(i);
    }
    function blur() { cross.setAttribute("visibility", "hidden"); dots.forEach((d) => d.setAttribute("visibility", "hidden")); tip.hide(); }
    const hit = s("rect", { class: "hit", x: m.left, y: m.top, width: iw, height: ih }, root);
    hit.addEventListener("pointermove", (e) => {
      const r = root.getBoundingClientRect();
      const px = ((e.clientX - r.left) / r.width) * width;
      const i = Math.max(0, Math.min(n - 1, Math.round(((px - m.left) / iw) * (n - 1))));
      focus(i, e);
    });
    const ctrl = interactive(root, n, focus, blur);
    el.replaceChildren(root);
    return root;
  }

  // ------------------------------------------------------------------ strips (day-by-day timeline)
  /* One row per day, 00:00-24:00, every stretch of time drawn in its state.
     opts: {days:[{label, segments:[[startMin, endMin, kind, label]]}], kinds:{kind:{color, texture:"estimate"|"unknown", label}},
            describe(day, seg)->{title, rows}, now:{row, minute}, ariaLabel}
     Empty space means no data (before tracking started, or still to come today). */
  function strips(el, opts) {
    const width = Math.max(300, el.clientWidth || 600);
    const days = opts.days;
    const n = days.length;
    const narrow = width < 520;
    const m = { top: 4, right: 6, bottom: 22, left: narrow ? 48 : 70 };
    const rowH = narrow ? 14 : 16, gap = narrow ? 5 : 6;
    const height = m.top + n * (rowH + gap) - gap + m.bottom;
    const iw = width - m.left - m.right;
    const x = (min) => m.left + (Math.max(0, Math.min(1440, min)) / 1440) * iw;
    const root = s("svg", { class: "chart strips", viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": opts.ariaLabel || "" });
    const fills = {};
    for (const [kind, k] of Object.entries(opts.kinds)) {
      fills[kind] = k.texture ? hatch(root, k.color, k.texture === "unknown" ? FILL_UNKNOWN : FILL_HIDDEN) : k.color;
    }
    const grid = s("g", { class: "grid" }, root);
    const step = narrow ? 6 : 3;
    for (let hr = 0; hr <= 24; hr += step) {
      s("line", { x1: x(hr * 60), x2: x(hr * 60), y1: m.top - 2, y2: height - m.bottom + 2 }, grid);
      s("text", { class: "tick", x: x(hr * 60), y: height - 6, "text-anchor": hr === 0 ? "start" : hr === 24 ? "end" : "middle", text: String(hr % 24).padStart(2, "0") }, root);
    }
    const items = [];  // every drawn segment, for keyboard navigation
    const rowsG = [];
    days.forEach((day, i) => {
      const yy = m.top + i * (rowH + gap);
      const g = s("g", { class: "mark" }, root);
      rowsG.push(g);
      s("text", { class: "tick", x: m.left - 8, y: yy + rowH / 2 + 4, "text-anchor": "end", text: day.label }, root);
      for (const seg of day.segments) {
        const [a, b, kind] = seg;
        const x0 = x(a), x1 = x(b);
        const r = s("rect", { x: x0, y: yy, width: Math.max(0.8, x1 - x0), height: rowH, "data-kind": kind, style: `fill:${fills[kind] || "var(--axis)"}` }, g);
        if (kind === "offline") r.setAttribute("class", "quiet");
        items.push({ i, seg, x: (x0 + x1) / 2, y: yy });
      }
    });
    if (opts.now && opts.now.row >= 0 && opts.now.row < n) {
      const yy = m.top + opts.now.row * (rowH + gap);
      s("line", { class: "now-mark", x1: x(opts.now.minute), x2: x(opts.now.minute), y1: yy - 3, y2: yy + rowH + 3 }, root);
    }
    let active = null;
    function focus(k, evt) {
      const it = items[k];
      if (!it) return;
      rowsG.forEach((g, j) => g.classList.toggle("dim", j !== it.i));
      if (active) active.remove();
      const [a, b] = it.seg;
      active = s("rect", { class: "seg-focus", x: x(a) - 1, y: m.top + it.i * (rowH + gap) - 1, width: Math.max(2.5, x(b) - x(a) + 2), height: rowH + 2 }, root);
      const info = opts.describe(days[it.i], it.seg);
      const [ax, ay] = evt ? [evt.clientX, evt.clientY] : anchorOf(root, it.x, it.y);
      tip.show(tipBody(info.title, info.rows), ax, ay);
      ctrl.set(k);
    }
    function blur() { rowsG.forEach((g) => g.classList.remove("dim")); if (active) active.remove(); active = null; tip.hide(); }
    days.forEach((day, i) => {
      const yy = m.top + i * (rowH + gap);
      const hit = s("rect", { class: "hit", x: m.left, y: yy - gap / 2, width: iw, height: rowH + gap }, root);
      hit.addEventListener("pointermove", (e) => {
        const r = root.getBoundingClientRect();
        const px = ((e.clientX - r.left) / r.width) * width;
        const minute = ((px - m.left) / iw) * 1440;
        let best = -1, dist = Infinity;
        items.forEach((it, k) => {
          if (it.i !== i) return;
          const [a, b] = it.seg;
          const d = minute < a ? a - minute : minute > b ? minute - b : 0;
          if (d < dist) { dist = d; best = k; }
        });
        if (best >= 0 && dist <= 20) focus(best, e); else blur();
      });
    });
    const ctrl = interactive(root, items.length, focus, blur);
    el.replaceChildren(root);
    return root;
  }

  // ------------------------------------------------------------------ HTML pieces
  function hbars(el, items, opts = {}) {
    const max = Math.max(1e-9, ...items.map((i) => i.value));
    const wrap = h("div", { class: "hbars" });
    for (const it of items) {
      const fill = h("span", { class: "fill", style: `width:${Math.max(1, (it.value / max) * 100)}%;background:${opts.color || "var(--series-1)"}` });
      wrap.appendChild(h("div", { class: "hbar", title: `${it.name}: ${it.label}` },
        h("span", { class: "name" }, it.name), h("span", { class: "track" }, fill), h("span", { class: "val" }, it.label)));
    }
    el.replaceChildren(wrap);
    return wrap;
  }

  function segments(el, parts, opts = {}) {
    const total = parts.reduce((a, p) => a + p.value, 0) || 1;
    const bar = h("div", { class: "segbar" + (opts.tall ? " tall" : ""), role: "img", "aria-label": parts.map((p) => `${p.name} ${Math.round((p.value / total) * 100)}%`).join(", ") });
    for (const p of parts) {
      if (p.value <= 0) continue;
      const share = p.value / total;
      const seg = h("span", { style: `flex:${share} 1 0;background:${p.color}` });
      if (opts.tall && share > 0.12) seg.textContent = `${Math.round(share * 100)}%`;
      seg.addEventListener("pointermove", (e) => tip.show(tipBody(p.name, [{ value: `${Math.round(share * 100)}%`, label: p.label || "" }]), e.clientX, e.clientY));
      seg.addEventListener("pointerleave", () => tip.hide());
      bar.appendChild(seg);
    }
    const legend = h("div", { class: "legend", style: "margin-top:8px" });
    for (const p of parts) {
      if (p.value <= 0) continue;
      legend.appendChild(h("span", { class: "key" }, h("span", { class: "sw", style: `background:${p.color}` }), `${p.name} ${Math.round((p.value / total) * 100)}%`));
    }
    el.replaceChildren(bar, legend);
  }

  /* 24-hour ribbon: values[24] in [0..1] or null, already in the clock to display. */
  function ribbon(values, opts = {}) {
    const max = Math.max(1e-9, ...values.filter((v) => v !== null && v !== undefined));
    const cells = h("div", { class: "ribbon-cells", role: "img", "aria-label": opts.ariaLabel || "" });
    values.forEach((v, hr) => {
      let cls = "ribbon-cell", style = "";
      if (v === null || v === undefined) cls += " none";
      else if (v > 0) style = `background:var(--seq-${Math.max(1, Math.min(7, Math.ceil((v / max) * 7)))})`;
      const cell = h("span", { class: cls, style });
      if (opts.cellTitle) cell.title = opts.cellTitle(hr, v);
      cells.appendChild(cell);
    });
    if (opts.nowHour !== undefined && opts.nowHour !== null) {
      cells.appendChild(h("span", { class: "ribbon-now", style: `left:calc(${(opts.nowHour / 24) * 100}% - 1px)`, "data-offset": opts.nowOffset }));
    }
    const box = h("div", { class: "ribbon" + (opts.large ? " lg" : "") }, cells);
    if (opts.axis !== false) box.appendChild(h("div", { class: "ribbon-axis" }, h("span", {}, "00"), h("span", {}, "06"), h("span", {}, "12"), h("span", {}, "18")));
    if (opts.caption) box.appendChild(opts.caption);
    return box;
  }

  window.Charts = { columns, ranges, heatmap, lines, hbars, segments, ribbon, strips, scaleLegend, tip, tipBody, h, niceMax };
})();
