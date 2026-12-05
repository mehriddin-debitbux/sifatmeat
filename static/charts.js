/* Куй оптом — енгил диаграммалар (ташқи кутубхонасиз, SVG) */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const C = { s1: "#257de0", s2: "#f47230", grid: "#e8ecf1", axis: "#8a96a3", ink: "#1d2733" };

  function el(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function full(v) { return Math.round(v).toLocaleString("ru-RU").replace(/,/g, " "); }
  function short(v) {
    const a = Math.abs(v), s = v < 0 ? "-" : "";
    if (a >= 1e9) return s + (a / 1e9).toFixed(a >= 1e10 ? 0 : 1).replace(".0", "") + " млрд";
    if (a >= 1e6) return s + (a / 1e6).toFixed(a >= 1e7 ? 0 : 1).replace(".0", "") + " млн";
    if (a >= 1e3) return s + (a / 1e3).toFixed(a >= 1e4 ? 0 : 1).replace(".0", "") + " минг";
    return s + Math.round(a);
  }
  function niceTicks(min, max, n) {
    if (max === min) { max = min + 1; }
    const span = max - min, step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
    const err = step0 / mag, step = (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1) * mag;
    const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step, t = [];
    for (let v = lo; v <= hi + step / 2; v += step) t.push(v);
    return t;
  }
  function tip(host) {
    let t = host.querySelector(".kc-tip");
    if (!t) { t = document.createElement("div"); t.className = "kc-tip"; host.appendChild(t); }
    return {
      show(html, x, y) {
        t.innerHTML = html; t.style.display = "block";
        const w = t.offsetWidth, W = host.clientWidth;
        t.style.left = Math.max(4, Math.min(W - w - 4, x - w / 2)) + "px";
        t.style.top = Math.max(0, y - t.offsetHeight - 10) + "px";
      },
      hide() { t.style.display = "none"; }
    };
  }
  function legend(host, series) {
    if (series.length < 2) return;
    const lg = document.createElement("div"); lg.className = "kc-legend";
    series.forEach(s => {
      const i = document.createElement("span");
      i.innerHTML = `<i style="background:${s.color}"></i>${s.name}`;
      lg.appendChild(i);
    });
    host.appendChild(lg);
  }
  function mount(host, draw) {
    host.classList.add("kc");
    let w = 0;
    const run = () => {
      if (host.clientWidth === w) return;
      w = host.clientWidth;
      host.querySelectorAll("svg,.kc-legend,.kc-tip").forEach(n => n.remove());
      draw(w);
    };
    run();
    window.addEventListener("resize", () => { clearTimeout(host._t); host._t = setTimeout(run, 120); });
  }

  /* Устунли диаграмма: бир ёки бир неча қатор, гуруҳланган */
  function bars(host, o) {
    const series = o.series.map((s, i) => Object.assign({ color: i ? C.s2 : C.s1 }, s));
    const H = o.height || 240, fmt = o.fmt || full;
    mount(host, W => {
      legend(host, series);
      const m = { l: 58, r: 8, t: 10, b: 26 }, iw = W - m.l - m.r, ih = H - m.t - m.b;
      const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}` }, host);
      const all = series.flatMap(s => s.values.map(v => v || 0));
      const ticks = niceTicks(Math.min(0, ...all), Math.max(0, ...all), 4);
      const y0 = ticks[0], y1 = ticks[ticks.length - 1], Y = v => m.t + ih - (v - y0) / (y1 - y0) * ih;
      ticks.forEach(t => {
        el("line", { x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), stroke: t === 0 ? "#c9d1da" : C.grid }, svg);
        el("text", { x: m.l - 8, y: Y(t) + 4, "text-anchor": "end", class: "kc-ax" }, svg).textContent = short(t);
      });
      const n = o.labels.length, band = iw / n, gap = 2;
      const bw = Math.max(2, Math.min(28, (band * 0.72 - gap * (series.length - 1)) / series.length));
      const every = Math.ceil(n / Math.max(1, Math.floor(iw / 46)));
      const tp = tip(host);
      o.labels.forEach((lab, i) => {
        const gx = m.l + band * i + band / 2, totalW = bw * series.length + gap * (series.length - 1);
        series.forEach((s, j) => {
          const v = s.values[i] || 0, x = gx - totalW / 2 + j * (bw + gap);
          const top = Y(Math.max(v, 0)), bot = Y(Math.min(v, 0)), h = Math.max(v ? 1 : 0, bot - top);
          const r = Math.min(4, bw / 2, h);
          // юқори бурчаклари юмалоқ, асоси тўғри
          el("path", {
            d: `M${x},${top + h} V${top + r} Q${x},${top} ${x + r},${top} H${x + bw - r} Q${x + bw},${top} ${x + bw},${top + r} V${top + h} Z`,
            fill: s.color
          }, svg);
        });
        if (i % every === 0)
          el("text", { x: gx, y: H - 8, "text-anchor": "middle", class: "kc-ax" }, svg).textContent = lab;
        const hit = el("rect", { x: m.l + band * i, y: m.t, width: band, height: ih, fill: "transparent" }, svg);
        hit.addEventListener("mousemove", () => {
          hit.setAttribute("fill", "rgba(37,125,224,.06)");
          const rows = series.map(s => `<div><i style="background:${s.color}"></i>${s.name}: <b>${fmt(s.values[i] || 0)}</b></div>`).join("");
          tp.show(`<div class="kc-tt">${(o.titles || o.labels)[i]}</div>${rows}`, gx, Y(Math.max(...series.map(s => s.values[i] || 0), 0)));
        });
        hit.addEventListener("mouseleave", () => { hit.setAttribute("fill", "transparent"); tp.hide(); });
        if (o.onclick) { hit.style.cursor = "pointer"; hit.addEventListener("click", () => o.onclick(i)); }
      });
    });
  }

  /* Чизиқли диаграмма: вақт бўйича (зинапоя ёки тўғри чизиқ) */
  function line(host, o) {
    const H = o.height || 240, fmt = o.fmt || full, color = o.color || C.s1;
    const pts = o.points.map(p => ({ x: new Date(p[0] + "T00:00:00").getTime(), y: +p[1], d: p[0] }));
    if (!pts.length) { host.innerHTML = '<div class="kc-empty">Маълумот йўқ</div>'; return; }
    mount(host, W => {
      const m = { l: 58, r: 12, t: 12, b: 26 }, iw = W - m.l - m.r, ih = H - m.t - m.b;
      const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}` }, host);
      const ys = pts.map(p => p.y), ticks = niceTicks(Math.min(0, ...ys), Math.max(0, ...ys), 4);
      const y0 = ticks[0], y1 = ticks[ticks.length - 1];
      const xe = o.end ? new Date(o.end + "T00:00:00").getTime() : 0;
      const x0 = pts[0].x, x1 = Math.max(pts[pts.length - 1].x, xe, x0 + 864e5);
      const X = v => m.l + (v - x0) / (x1 - x0) * iw, Y = v => m.t + ih - (v - y0) / (y1 - y0) * ih;
      ticks.forEach(t => {
        el("line", { x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), stroke: t === 0 ? "#c9d1da" : C.grid }, svg);
        el("text", { x: m.l - 8, y: Y(t) + 4, "text-anchor": "end", class: "kc-ax" }, svg).textContent = short(t);
      });
      const nl = Math.max(1, Math.min(Math.floor(iw / 80), Math.round((x1 - x0) / 864e5)));
      for (let i = 0; i <= nl; i++) {
        const t = x0 + (x1 - x0) * i / nl, d = new Date(t);
        el("text", { x: X(t), y: H - 8, "text-anchor": i === 0 ? "start" : i === nl ? "end" : "middle", class: "kc-ax" }, svg)
          .textContent = String(d.getDate()).padStart(2, "0") + "." + String(d.getMonth() + 1).padStart(2, "0") + (x1 - x0 > 300 * 864e5 ? "." + String(d.getFullYear()).slice(2) : "");
      }
      let d = `M${X(pts[0].x)},${Y(pts[0].y)}`;
      pts.slice(1).forEach((p, i) => { d += o.step ? ` H${X(p.x)} V${Y(p.y)}` : ` L${X(p.x)},${Y(p.y)}`; });
      if (o.step) d += ` H${X(x1)}`;
      const base = Y(Math.min(Math.max(0, y0), y1));
      el("path", { d: d + ` V${base} H${X(pts[0].x)} Z`, fill: color, opacity: 0.08 }, svg);
      el("path", { d, fill: "none", stroke: color, "stroke-width": 2, "stroke-linejoin": "round" }, svg);
      const last = pts[pts.length - 1];
      el("circle", { cx: X(last.x), cy: Y(last.y), r: 4, fill: color, stroke: "#fff", "stroke-width": 2 }, svg);
      const cross = el("line", { y1: m.t, y2: m.t + ih, stroke: "#9aa6b2", "stroke-dasharray": "3 3", visibility: "hidden" }, svg);
      const dot = el("circle", { r: 4.5, fill: color, stroke: "#fff", "stroke-width": 2, visibility: "hidden" }, svg);
      const tp = tip(host);
      const hit = el("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent" }, svg);
      hit.addEventListener("mousemove", ev => {
        const r = svg.getBoundingClientRect(), mx = ev.clientX - r.left, t = x0 + (mx - m.l) / iw * (x1 - x0);
        let p = pts[0];
        for (const q of pts) { if (q.x <= t) p = q; else break; }
        if (!o.step) p = pts.reduce((a, q) => Math.abs(q.x - t) < Math.abs(a.x - t) ? q : a, pts[0]);
        const cx = o.step ? mx : X(p.x);
        cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("visibility", "visible");
        dot.setAttribute("cx", cx); dot.setAttribute("cy", Y(p.y)); dot.setAttribute("visibility", "visible");
        const dd = p.d.split("-").reverse().join(".");
        tp.show(`<div class="kc-tt">${dd}</div><div>${o.name || ""}: <b>${fmt(p.y)}</b></div>`, cx, Y(p.y));
      });
      hit.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); tp.hide(); });
    });
  }

  /* Горизонтал устунлар (HTML) — рейтинг учун */
  function hbar(host, o) {
    const fmt = o.fmt || full, max = Math.max(...o.items.map(i => i.value), 1);
    host.classList.add("kc-h");
    host.innerHTML = o.items.map(i => `
      <div class="kc-hrow" title="${i.label}: ${fmt(i.value)}">
        <div class="kc-hl">${i.href ? `<a href="${i.href}">${i.label}</a>` : i.label}</div>
        <div class="kc-hb"><span style="width:${Math.max(0.5, i.value / max * 100)}%;background:${i.color || o.color || C.s1}"></span></div>
        <div class="kc-hv">${fmt(i.value)}${i.sub ? `<small>${i.sub}</small>` : ""}</div>
      </div>`).join("") || '<div class="kc-empty">Маълумот йўқ</div>';
  }

  window.KChart = { bars, line, hbar, full, short, C };
})();
