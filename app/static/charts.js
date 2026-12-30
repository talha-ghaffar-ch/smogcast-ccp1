/* charts.js -- the three pictures of the app, drawn without a library:
     lineChart   hourly values and speedups       (SVG)
     stackChart  where the time of a run goes     (SVG)
     drawMap     the 1 km probability map         (canvas)
   and the small helper functions that app.js uses too.                        */
"use strict";

/* Make an HTML element: h("p", {class: "quiet"}, "text", other elements ...).
   Text is always added as text, so nothing from a file can act as HTML. */
function h(tag, attributes = {}, ...children) {
  return fill(document.createElement(tag), attributes, children);
}
function svg(tag, attributes = {}, ...children) {
  return fill(document.createElementNS("http://www.w3.org/2000/svg", tag), attributes, children);
}
function fill(element, attributes, children) {
  for (const [name, value] of Object.entries(attributes)) {
    if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else if (value === true) element.setAttribute(name, "");
    else if (value !== false && value !== null && value !== undefined) element.setAttribute(name, value);
  }
  element.append(...children.flat(Infinity).filter(c => c !== null && c !== undefined));
  return element;
}

function showTip(event, text) {
  const tip = document.getElementById("tooltip");
  tip.textContent = text;
  tip.hidden = false;
  const box = tip.getBoundingClientRect();
  tip.style.left = Math.min(event.clientX + 14, innerWidth - box.width - 8) + "px";
  tip.style.top = Math.min(event.clientY + 14, innerHeight - box.height - 8) + "px";
}
function hideTip() { document.getElementById("tooltip").hidden = true; }

/* About five round numbers from 0 to at least max. */
function ticks(max) {
  const rough = (max || 1) / 4, power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].find(s => s * power >= rough * 0.999) * power;
  const list = [0];
  while (list.at(-1) < max) list.push(+(list.length * step).toPrecision(6));
  return list;
}
function legend(items) {
  return h("div", {class: "legend"}, items.map(([name, color]) =>
    h("span", {}, h("i", {style: `background:${color}`}), name)));
}

/* Lines over x. series: [{name, color, points: [[x, y]], band: [[x, low, high]], dashed}]
   limits: [{y, name}] are drawn as dashed lines over the whole width.
   tip(x) returns the text that is shown when the mouse is at x.                */
function lineChart({series, limits = [], xs, xLabel, yLabel, tip}) {
  const W = 760, H = 300, left = 52, right = 16, top = 24, bottom = 42;
  const all = series.flatMap(s => [...s.points.map(p => p[1]), ...(s.band || []).map(b => b[2])]);
  const yTicks = ticks(Math.max(...all)), yMax = yTicks.at(-1);
  const first = xs[0], last = xs.at(-1);
  const X = x => left + (last > first ? (x - first) / (last - first) : 0.5) * (W - left - right);
  const Y = y => H - bottom - y / yMax * (H - top - bottom);
  const path = points => "M" + points.map(([x, y]) => `${X(x).toFixed(1)},${Y(y).toFixed(1)}`).join("L");

  const chart = svg("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${yLabel} by ${xLabel}`});
  for (const y of yTicks)
    chart.append(svg("line", {x1: left, x2: W - right, y1: Y(y), y2: Y(y), stroke: y ? "var(--line)" : "var(--axis)"}),
                 svg("text", {x: left - 8, y: Y(y) + 4, "text-anchor": "end"}, String(y)));
  const every = Math.ceil(xs.length / 12);
  xs.forEach((x, i) => { if ((i + 1) % every === 0 || xs.length <= 12)
    chart.append(svg("text", {x: X(x), y: H - bottom + 18, "text-anchor": "middle"}, String(x))); });
  chart.append(svg("text", {x: (left + W - right) / 2, y: H - 6, "text-anchor": "middle"}, xLabel),
               svg("text", {x: left - 40, y: 12}, yLabel));
  for (const s of series) if (s.band)
    chart.append(svg("path", {d: path([...s.band.map(b => [b[0], b[2]]), ...s.band.map(b => [b[0], b[1]]).reverse()]) + "Z",
                              fill: s.color, opacity: 0.14}));
  for (const limit of limits) if (limit.y <= yMax)
    chart.append(svg("line", {x1: left, x2: W - right, y1: Y(limit.y), y2: Y(limit.y), stroke: "var(--quiet)",
                              "stroke-width": 1.5, "stroke-dasharray": "6 4"}),
                 svg("text", {x: left + 6, y: Y(limit.y) - 5}, limit.name));
  for (const s of series) {
    chart.append(svg("path", {d: path(s.points), fill: "none", stroke: s.color, "stroke-width": 2, "stroke-linejoin": "round",
                              "stroke-dasharray": s.dashed ? "6 4" : null}));
    if (s.points.length <= 12 && !s.dashed) for (const [x, y] of s.points)
      chart.append(svg("circle", {cx: X(x), cy: Y(y), r: 5, fill: s.color, stroke: "var(--card)", "stroke-width": 2}));
  }
  /* the line that follows the mouse */
  const cursor = svg("line", {y1: top, y2: H - bottom, stroke: "var(--axis)", visibility: "hidden"});
  chart.append(cursor);
  chart.addEventListener("mousemove", event => {
    const box = chart.getBoundingClientRect(), mouse = (event.clientX - box.left) / box.width * W;
    const x = xs.reduce((a, b) => Math.abs(X(b) - mouse) < Math.abs(X(a) - mouse) ? b : a);
    fill(cursor, {x1: X(x), x2: X(x), visibility: "visible"}, []);
    showTip(event, tip(x));
  });
  chart.addEventListener("mouseleave", () => { cursor.setAttribute("visibility", "hidden"); hideTip(); });
  return h("div", {}, series.length > 1 ? legend(series.map(s => [s.name, s.color])) : null, chart);
}

/* The parts of the run time, always with the same colour. */
const TIME_PARTS = [["stencil", "Time steps (stencil)", "var(--c1)"], ["inputs", "Inputs of each hour (source field)", "var(--c2)"],
                    ["reduce", "Hourly statistics", "var(--c3)"], ["halo", "Halo messages", "var(--c4)"],
                    ["output", "Writing files", "var(--c5)"], ["copy", "Copy to the GPU", "var(--c6)"], ["init", "Start values", "var(--c7)"]];

/* One horizontal bar per row: [{name, times}], times as in the TIMING line. */
function stackChart(rows) {
  const W = 760, left = 210, right = 70, band = 34, H = rows.length * band + 8;
  const max = Math.max(...rows.map(r => r.times.total));
  const chart = svg("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Run time and its parts"});
  rows.forEach((row, k) => {
    const y = k * band + 7, scale = (W - left - right) / max;
    const times = {...row.times, inputs: row.times.host - row.times.copy};     /* copy is a part of host */
    chart.append(svg("text", {x: left - 10, y: y + 15, "text-anchor": "end", class: "strong"}, row.name));
    let x = left;
    for (const [key, name, color] of TIME_PARTS) {
      const width = times[key] * scale;
      if (width > 0.5) chart.append(svg("rect", {x, y, width: Math.max(width - 2, 0.5), height: 20, rx: 2, fill: color,
        onmousemove: e => showTip(e, `${row.name}\n${name}: ${times[key].toFixed(3)} s (${(100 * times[key] / times.total).toFixed(0)}%)`),
        onmouseleave: hideTip}));
      x += width;
    }
    chart.append(svg("text", {x: x + 6, y: y + 15, class: "strong"}, seconds(row.times.total)));
  });
  const used = TIME_PARTS.filter(([key]) => rows.some(r => (key === "inputs" ? r.times.host : r.times[key]) > max / 500));
  return h("div", {}, legend(used.map(([, name, color]) => [name, color])), chart);
}
function seconds(t) {
  return t < 10 ? t.toFixed(2) + " s" : t < 120 ? t.toFixed(1) + " s" : (t / 60).toFixed(1) + " min";
}

/* 1 km map: one colour from light (0%) to dark (100%). Row 0 of the file is the south. */
const RAMP = [[253, 243, 234], [246, 178, 128], [226, 104, 42], [150, 56, 12], [74, 24, 4]];
function rampColor(p) {
  const at = Math.min(p, 1) * (RAMP.length - 1), k = Math.min(Math.floor(at), RAMP.length - 2);
  return RAMP[k].map((low, c) => Math.round(low + (RAMP[k + 1][c] - low) * (at - k)));
}
/* dots: [{x, y, text}] in km, for example the hotspots. */
function drawMap(grid, dots, names) {
  const KM = 120, size = 6, margin = 52, side = KM * size;
  const canvas = h("canvas", {width: side + margin + 8, height: side + margin + 8, role: "img", style: "width:100%;max-width:600px",
                              "aria-label": "Map of the probability that PM2.5 goes above 250 in the forecast period"});
  const g = canvas.getContext("2d"), top = 8;
  const px = x => margin + x * size, py = y => top + side - y * size;
  for (let y = 0; y < KM; y++) for (let x = 0; x < KM; x++) {
    g.fillStyle = `rgb(${rampColor(grid[y][x])})`;
    g.fillRect(px(x), py(y + 1), size, size);
  }
  const style = getComputedStyle(document.body);
  g.strokeStyle = "rgba(0, 0, 0, .55)"; g.fillStyle = style.getPropertyValue("--quiet");
  g.font = "24px system-ui, sans-serif"; g.textAlign = "center";
  for (const km of [0, 40, 80, 120]) {
    if (km % 120) { g.beginPath(); g.moveTo(px(km), top); g.lineTo(px(km), top + side); g.moveTo(px(0), py(km)); g.lineTo(px(120), py(km)); g.stroke(); }
    g.fillText(km, px(km) - (km === 120 ? 16 : 0), top + side + 28);
    g.fillText(km, margin - 26, py(km) + (km === 120 ? 20 : 8));
  }
  for (const dot of dots) {
    g.beginPath(); g.arc(px(dot.x), py(dot.y), 6, 0, 7);
    g.fillStyle = "#257de0"; g.fill(); g.lineWidth = 2; g.strokeStyle = "#fff"; g.stroke();
  }
  canvas.addEventListener("mousemove", event => {
    const box = canvas.getBoundingClientRect(), zoom = canvas.width / box.width;
    const x = ((event.clientX - box.left) * zoom - margin) / size, y = (side + top - (event.clientY - box.top) * zoom) / size;
    if (x < 0 || y < 0 || x >= KM || y >= KM) return hideTip();
    const dot = dots.find(d => Math.hypot(d.x - x, d.y - y) < 1.4);
    showTip(event, `${names[Math.floor(y / 40) * 3 + Math.floor(x / 40)]}, ${x.toFixed(0)} km east, ${y.toFixed(0)} km north\n` +
                   `${(100 * grid[Math.floor(y)][Math.floor(x)]).toFixed(0)}% chance of going above 250` + (dot ? "\n" + dot.text : ""));
  });
  canvas.addEventListener("mouseleave", hideTip);
  const steps = [0, 0.25, 0.5, 0.75, 1].map(p => `rgb(${rampColor(p)}) ${100 * p}%`).join(",");
  const scale = h("div", {class: "quiet", style: "max-width:600px"},
    h("div", {style: `height:10px;border-radius:3px;background:linear-gradient(90deg,${steps})`}),
    h("div", {style: "display:flex;justify-content:space-between"}, h("span", {}, "0%"), h("span", {}, "50%"), h("span", {}, "100%")));
  return h("div", {}, canvas, scale);
}
