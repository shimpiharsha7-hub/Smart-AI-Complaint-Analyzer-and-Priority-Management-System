/* Tiny dependency-free SVG chart renderer (bar, hbar, line, doughnut).
   Usage: <div class="chart" data-chart="bar" data-src="json-script-id" data-palette="status"></div> */
(function () {
  "use strict";
  var PALETTES = {
    category: ["#0d9488", "#2563eb", "#7c3aed", "#d97706", "#db2777", "#0891b2", "#65a30d", "#dc2626", "#4f46e5", "#ca8a04", "#64748b"],
    status: { "Pending": "#94a3b8", "Assigned": "#7c3aed", "In Progress": "#2563eb", "Resolved": "#16a34a", "Rejected": "#dc2626" },
    priority: { "High": "#dc2626", "Medium": "#ea580c", "Low": "#16a34a", "HIGH": "#dc2626", "MEDIUM": "#ea580c", "LOW": "#16a34a" },
    brand: ["#0d9488"]
  };
  var NS = "http://www.w3.org/2000/svg";

  function colorFor(palette, label, i) {
    var p = PALETTES[palette] || PALETTES.category;
    if (Array.isArray(p)) return p[i % p.length];
    return p[label] || PALETTES.category[i % PALETTES.category.length];
  }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function niceMax(v) {
    if (v <= 4) return 4;
    if (v <= 20) return Math.ceil(v / 4) * 4;
    var mag = Math.pow(10, Math.floor(Math.log10(v))), n = v / mag;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * mag;
  }
  function tipFor(el) {
    var t = el.querySelector(".chart-tip");
    if (!t) { t = document.createElement("div"); t.className = "chart-tip"; el.appendChild(t); }
    return t;
  }
  function bindTips(el) {
    var tip = tipFor(el);
    el.querySelectorAll("[data-tip]").forEach(function (node) {
      node.addEventListener("mousemove", function (e) {
        var r = el.getBoundingClientRect();
        tip.textContent = node.getAttribute("data-tip");
        tip.style.left = (e.clientX - r.left) + "px";
        tip.style.top = (e.clientY - r.top) + "px";
        tip.style.opacity = 1;
      });
      node.addEventListener("mouseleave", function () { tip.style.opacity = 0; });
    });
  }
  function legend(labels, values, palette) {
    return '<div class="chart-legend">' + labels.map(function (l, i) {
      return '<span><i style="background:' + colorFor(palette, l, i) + '"></i>' + esc(l) + ' <b>' + values[i] + '</b></span>';
    }).join("") + "</div>";
  }

  function bar(el, d, palette) {
    var W = 560, H = 240, padL = 34, padB = 46, padT = 12, n = d.labels.length;
    var max = niceMax(Math.max.apply(null, d.values.concat([1])));
    var plotW = W - padL - 8, plotH = H - padB - padT, bw = Math.min(46, plotW / n * 0.62);
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Bar chart">';
    for (var g = 0; g <= 4; g++) {
      var y = padT + plotH - plotH * g / 4;
      s += '<line x1="' + padL + '" x2="' + W + '" y1="' + y + '" y2="' + y + '" stroke="#e8edf2"/>';
      s += '<text x="' + (padL - 6) + '" y="' + (y + 4) + '" text-anchor="end">' + Math.round(max * g / 4) + "</text>";
    }
    d.labels.forEach(function (l, i) {
      var v = d.values[i], h = plotH * v / max, x = padL + plotW / n * (i + 0.5) - bw / 2, yb = padT + plotH - h;
      s += '<rect class="bar-rect" data-tip="' + esc(l) + ": " + v + '" x="' + x + '" y="' + yb + '" width="' + bw + '" height="' + Math.max(h, 0.5) + '" rx="4" fill="' + colorFor(palette, l, i) + '"/>';
      if (v) s += '<text x="' + (x + bw / 2) + '" y="' + (yb - 5) + '" text-anchor="middle" style="fill:#334155;font-weight:600">' + v + "</text>";
      var lbl = l.length > 12 ? l.slice(0, 11) + "…" : l;
      s += '<text x="' + (x + bw / 2) + '" y="' + (H - padB + 16) + '" text-anchor="middle">' + esc(lbl) + "</text>";
    });
    el.innerHTML = s + "</svg>";
  }

  function hbar(el, d, palette) {
    var rowH = 30, W = 560, padL = 140, H = d.labels.length * rowH + 10;
    var max = Math.max.apply(null, d.values.concat([1]));
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Bar chart">';
    d.labels.forEach(function (l, i) {
      var v = d.values[i], w = (W - padL - 40) * v / max, y = i * rowH + 6;
      var lbl = l.length > 20 ? l.slice(0, 19) + "…" : l;
      s += '<text x="' + (padL - 10) + '" y="' + (y + 14) + '" text-anchor="end" style="fill:#334155">' + esc(lbl) + "</text>";
      s += '<rect x="' + padL + '" y="' + y + '" width="' + (W - padL - 40) + '" height="18" rx="5" fill="#f1f5f9"/>';
      s += '<rect class="bar-rect" data-tip="' + esc(l) + ": " + v + '" x="' + padL + '" y="' + y + '" width="' + Math.max(w, 2) + '" height="18" rx="5" fill="' + colorFor(palette, l, i) + '"/>';
      s += '<text x="' + (padL + Math.max(w, 2) + 6) + '" y="' + (y + 14) + '" style="fill:#0f172a;font-weight:600">' + v + "</text>";
    });
    el.innerHTML = s + "</svg>";
  }

  function line(el, d) {
    var W = 560, H = 230, padL = 34, padB = 30, padT = 14, n = d.labels.length;
    var max = niceMax(Math.max.apply(null, d.values.concat([1])));
    var plotW = W - padL - 14, plotH = H - padB - padT;
    var pts = d.values.map(function (v, i) {
      return [padL + (n === 1 ? plotW / 2 : plotW * i / (n - 1)), padT + plotH - plotH * v / max];
    });
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Line chart"><defs><linearGradient id="lg" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#14b8a6" stop-opacity=".28"/><stop offset="1" stop-color="#14b8a6" stop-opacity="0"/></linearGradient></defs>';
    for (var g = 0; g <= 4; g++) {
      var y = padT + plotH - plotH * g / 4;
      s += '<line x1="' + padL + '" x2="' + W + '" y1="' + y + '" y2="' + y + '" stroke="#e8edf2"/>';
      s += '<text x="' + (padL - 6) + '" y="' + (y + 4) + '" text-anchor="end">' + Math.round(max * g / 4) + "</text>";
    }
    if (pts.length) {
      var path = pts.map(function (p, i) { return (i ? "L" : "M") + p[0] + " " + p[1]; }).join(" ");
      s += '<path d="' + path + " L" + pts[pts.length - 1][0] + " " + (padT + plotH) + " L" + pts[0][0] + " " + (padT + plotH) + ' Z" fill="url(#lg)"/>';
      s += '<path d="' + path + '" fill="none" stroke="#0d9488" stroke-width="2.5" stroke-linejoin="round"/>';
      pts.forEach(function (p, i) {
        s += '<circle data-tip="' + esc(d.labels[i]) + ": " + d.values[i] + '" cx="' + p[0] + '" cy="' + p[1] + '" r="4.5" fill="#fff" stroke="#0d9488" stroke-width="2.5"/>';
        s += '<text x="' + p[0] + '" y="' + (H - 8) + '" text-anchor="middle">' + esc(d.labels[i]) + "</text>";
      });
    }
    el.innerHTML = s + "</svg>";
  }

  function doughnut(el, d, palette) {
    var total = d.values.reduce(function (a, b) { return a + b; }, 0);
    var R = 80, r = 52, cx = 100, cy = 100, a0 = -Math.PI / 2;
    var s = '<svg viewBox="0 0 200 200" style="max-width:220px;margin:0 auto" role="img" aria-label="Doughnut chart">';
    if (!total) s += '<circle cx="100" cy="100" r="' + (R + r) / 2 + '" fill="none" stroke="#eef2f6" stroke-width="' + (R - r) + '"/>';
    d.values.forEach(function (v, i) {
      if (!v) return;
      var frac = v / total, a1 = a0 + frac * Math.PI * 2, large = frac > 0.5 ? 1 : 0;
      if (frac >= 0.9999) a1 = a0 + Math.PI * 2 - 0.0001;
      var p = [
        "M", cx + R * Math.cos(a0), cy + R * Math.sin(a0), "A", R, R, 0, large, 1, cx + R * Math.cos(a1), cy + R * Math.sin(a1),
        "L", cx + r * Math.cos(a1), cy + r * Math.sin(a1), "A", r, r, 0, large, 0, cx + r * Math.cos(a0), cy + r * Math.sin(a0), "Z"
      ].join(" ");
      s += '<path class="slice" data-tip="' + esc(d.labels[i]) + ": " + v + " (" + Math.round(frac * 100) + '%)" d="' + p + '" fill="' + colorFor(palette, d.labels[i], i) + '" stroke="#fff" stroke-width="2"/>';
      a0 = a1;
    });
    s += '<text x="100" y="98" text-anchor="middle" style="font-size:26px;font-weight:700;fill:#0f172a">' + total + '</text><text x="100" y="118" text-anchor="middle">total</text></svg>';
    el.innerHTML = s + legend(d.labels, d.values, palette);
  }

  function render(el) {
    var src = document.getElementById(el.getAttribute("data-src"));
    if (!src) return;
    var d = JSON.parse(src.textContent);
    if (typeof d === "string") d = JSON.parse(d);
    var type = el.getAttribute("data-chart"), palette = el.getAttribute("data-palette") || "category";
    var hasData = d.values && d.values.some(function (v) { return v > 0; });
    if (!hasData) { el.innerHTML = '<div class="chart-empty">No data to display yet.</div>'; return; }
    ({ bar: bar, hbar: hbar, line: line, doughnut: doughnut }[type] || bar)(el, d, palette);
    bindTips(el);
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-chart]").forEach(render);
  });
})();
