"""Self-contained frosted-glass HTML report (no external URLs, light and dark themes)."""

from __future__ import annotations

import json

_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root {
  --wall: #cdb9a3; --wall-2: #e9ddcf; --wood: #6b4a33; --wood-2: #8a6447; --floor: #b89a80; --glow: #fff6e6; --leaf: #6f7f52; --sofa-1: #4a3a30; --sofa-2: #2c221c;
  --rack: #2b2622; --rack-2: #3a332d; --led: #5fd38d; --led-2: #f0b45a;
  --ink: #2a2019; --ink-2: rgba(42, 32, 25, .66); --ink-3: rgba(42, 32, 25, .42);
  --glass: rgba(255, 250, 244, .20); --glass-edge: rgba(255, 255, 255, .55); --card: rgba(255, 252, 248, .52); --card-hi: rgba(255, 255, 255, .78); --solidcard: rgba(255, 252, 248, .86);
  --shadow: rgba(70, 40, 20, .22);
  --me: #e2583a; --good: #1f8a66; --good-bg: rgba(31, 154, 114, .14); --bad: #c03f27; --bad-bg: rgba(226, 88, 58, .14); --warn: #9a5e0c; --warn-bg: rgba(200, 130, 20, .15);
  --solid: #2a2019; --solid-fg: #fbf5ee; --orb-hi: #fff; --orb-lo: #3f6532;
  --f-ui: "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif; --f-num: ui-monospace, "Cascadia Mono", "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  --r-lg: 28px; --r-md: 18px; --r-pill: 999px;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --wall: #2a1f19; --wall-2: #3b2c22; --wood: #1d140e; --wood-2: #33241a; --floor: #241a14; --glow: #ffb867; --leaf: #2f3a24;
  --rack: #17120f; --rack-2: #231c17;
  --ink: #f6ece2; --ink-2: rgba(246, 236, 226, .70); --ink-3: rgba(246, 236, 226, .42);
  --glass: rgba(34, 24, 18, .32); --glass-edge: rgba(255, 255, 255, .14); --card: rgba(48, 36, 28, .55); --card-hi: rgba(70, 54, 42, .75); --solidcard: rgba(40, 30, 23, .9);
  --shadow: rgba(0, 0, 0, .45); --me: #ff7a55; --good: #4fd1a1; --good-bg: rgba(79, 209, 161, .14); --bad: #ff8a6a; --bad-bg: rgba(255, 122, 85, .16); --warn: #f0b45a; --warn-bg: rgba(240, 180, 90, .15);
  --solid: #f6ece2; --solid-fg: #2a2019; color-scheme: dark } }
:root[data-theme="dark"] {
  --wall: #2a1f19; --wall-2: #3b2c22; --wood: #1d140e; --wood-2: #33241a; --floor: #241a14; --glow: #ffb867; --leaf: #2f3a24;
  --rack: #17120f; --rack-2: #231c17;
  --ink: #f6ece2; --ink-2: rgba(246, 236, 226, .70); --ink-3: rgba(246, 236, 226, .42);
  --glass: rgba(34, 24, 18, .32); --glass-edge: rgba(255, 255, 255, .14); --card: rgba(48, 36, 28, .55); --card-hi: rgba(70, 54, 42, .75); --solidcard: rgba(40, 30, 23, .9);
  --shadow: rgba(0, 0, 0, .45); --me: #ff7a55; --good: #4fd1a1; --good-bg: rgba(79, 209, 161, .14); --bad: #ff8a6a; --bad-bg: rgba(255, 122, 85, .16); --warn: #f0b45a; --warn-bg: rgba(240, 180, 90, .15);
  --solid: #f6ece2; --solid-fg: #2a2019; color-scheme: dark }

* { box-sizing: border-box }
html, body { min-height: 100%; margin: 0 }
body { background: var(--wall); color: var(--ink); font-family: var(--f-ui); font-size: 14px; line-height: 1.5; -webkit-font-smoothing: antialiased }
.num, code { font-family: var(--f-num); font-variant-numeric: tabular-nums; letter-spacing: -.01em }
code { font-size: 12px; overflow-wrap: anywhere }

.room { position: fixed; inset: 0; z-index: 0; overflow: hidden;
  background: radial-gradient(60% 50% at 78% 18%, var(--glow), transparent 70%), linear-gradient(180deg, var(--wall-2) 0%, var(--wall) 62%, var(--floor) 62.2%, var(--floor) 100%) }
.room i { position: absolute; display: block }
.room .panel { left: 0; top: 0; width: 13%; height: 70%; background: repeating-linear-gradient(90deg, var(--wood) 0 18px, var(--wood-2) 18px 22px) }
/* Subject object: a server rack with status LEDs where the template has a shelf */
.room .rack { right: 7%; top: 9%; width: 22%; height: 58%; border-radius: 8px; background: repeating-linear-gradient(180deg, var(--rack-2) 0 30px, var(--rack) 30px 34px); box-shadow: inset 0 0 0 6px var(--rack), 0 20px 40px -18px var(--shadow) }
.room .leds { right: 9%; top: 11%; width: 10px; height: 54%; background: repeating-linear-gradient(180deg, var(--led) 0 5px, transparent 5px 15px, var(--led-2) 15px 20px, transparent 20px 34px); border-radius: 3px; opacity: .85 }
.room .window { left: 24%; top: 8%; width: 20%; height: 30%; border-radius: 4px; background: linear-gradient(160deg, var(--glow), var(--wall-2)); opacity: .8 }
.room .sofa { left: -4%; bottom: 8%; width: 34%; height: 22%; border-radius: 40px 40px 12px 12px; background: linear-gradient(180deg, var(--sofa-1), var(--sofa-2)) }
.room .lamp { left: 50%; top: 16%; width: 180px; height: 180px; border-radius: 50%; background: radial-gradient(circle, var(--glow) 0%, transparent 65%) }
.room .plant { right: 1%; bottom: 14%; width: 120px; height: 240px; border-radius: 60px 60px 20px 20px; background: radial-gradient(ellipse at 50% 30%, var(--leaf), transparent 70%) }
.room .table { left: 40%; bottom: 4%; width: 26%; height: 9%; border-radius: 50%; background: radial-gradient(ellipse, var(--wood-2), var(--wood) 70%, transparent 72%) }

.glass { background: var(--glass); -webkit-backdrop-filter: blur(26px) saturate(150%); backdrop-filter: blur(26px) saturate(150%);
  border: 1px solid var(--glass-edge); box-shadow: inset 0 1px 0 var(--glass-edge), 0 24px 60px -20px var(--shadow) }
.card { background: var(--card); border: 1px solid var(--glass-edge); border-radius: var(--r-md); box-shadow: inset 0 1px 0 var(--glass-edge); transition: transform .25s cubic-bezier(.2,.8,.2,1), background .25s }
.card.lift:hover { transform: translateY(-4px); background: var(--card-hi) }
.card.solid-read { background: var(--solidcard) }

.app { position: relative; z-index: 1; max-width: 1180px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px;
  padding-block: 18px 110px; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)) }
.bar { display: flex; align-items: center; gap: 12px; padding: 7px 8px; border-radius: var(--r-pill) }
.who { display: flex; align-items: center; gap: 10px; font-weight: 600; font-size: 13px; white-space: nowrap }
.who b { width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; background: var(--solid); color: var(--solid-fg); font-size: 11px; letter-spacing: .04em }
.mid { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; max-width: 460px; margin: 0 auto; padding: 7px 14px; border-radius: var(--r-pill); background: var(--card); font-size: 13px; color: var(--ink-2); overflow: hidden; white-space: nowrap; text-overflow: ellipsis }
.mid .orb { flex: none; width: 14px; height: 14px; border-radius: 50%; background: radial-gradient(circle at 35% 35%, var(--orb-hi), var(--me) 55%, var(--orb-lo)) }
.chip { font: inherit; font-size: 12px; padding: 6px 12px; border-radius: var(--r-pill); background: var(--card); white-space: nowrap; color: var(--ink-2); border: 0; cursor: pointer }

.stage { border-radius: var(--r-lg); padding: clamp(18px, 3vw, 30px); min-height: 60vh }
.head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px; margin-bottom: 20px }
h1 { margin: 0; font-size: clamp(24px, 3.4vw, 32px); font-weight: 600; letter-spacing: -.025em; text-wrap: balance }
.sub { margin: 4px 0 0; color: var(--ink-2); max-width: 70ch }
.tag { font-family: var(--f-num); font-size: 11px; padding: 7px 12px; border-radius: var(--r-pill); background: var(--solid); color: var(--solid-fg); white-space: nowrap }
.view { animation: unfrost .45s cubic-bezier(.2,.8,.2,1) both; display: flex; flex-direction: column; gap: 14px }
@keyframes unfrost { from { filter: blur(14px); opacity: .25; transform: scale(.985) } to { filter: none; opacity: 1; transform: none } }

.tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px }
.tile { padding: 16px 18px; display: flex; flex-direction: column; gap: 6px; min-width: 0 }
.tile .lbl { font-size: 12px; color: var(--ink-2); display: flex; align-items: center; gap: 6px }
.tile .big { font-size: 30px; font-weight: 500 }
.tile .big small { font-size: 16px; opacity: .55 }
.tile.solid { background: var(--solid); color: var(--solid-fg); border-color: transparent }
.tile.solid .lbl, .tile.solid .note { color: inherit; opacity: .8 }
.note { font-size: 12px; color: var(--ink-2) }
.pill { display: inline-flex; align-items: center; gap: 4px; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: var(--r-pill); width: fit-content; white-space: nowrap }
.pill.good { background: var(--good-bg); color: var(--good) }
.pill.bad { background: var(--bad-bg); color: var(--bad) }
.pill.warn { background: var(--warn-bg); color: var(--warn) }
.pill.flat { background: var(--card); color: var(--ink-2) }

.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); gap: 14px }
.panel-card { padding: 18px 20px; min-width: 0 }
.panel-card h2 { margin: 0 0 8px; font-size: 15px; font-weight: 600; display: flex; align-items: center; gap: 6px; flex-wrap: wrap }
.panel-card p { margin: 0 0 10px; max-width: 72ch }
.row-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 8px; margin-bottom: 14px }
.row-head h2 { margin: 0 }
.legend { display: flex; gap: 14px; font-size: 12px; color: var(--ink-2); flex-wrap: wrap }
.legend span { display: inline-flex; align-items: center; gap: 6px }
.legend .sw { width: 14px; height: 8px; border-radius: 3px; background: var(--c) }
.legend .tk { width: 2px; height: 12px; border-radius: 1px; background: var(--ink) }

.fc { display: grid; grid-template-columns: minmax(130px, 240px) minmax(0, 1fr) auto; column-gap: 14px; row-gap: 4px; align-items: center }
.fc .row { display: contents }
.fc .name { font-size: 13px; padding: 4px 0; min-width: 0; overflow-wrap: anywhere }
.fc .name small { display: block; font-size: 11px; color: var(--ink-3) }
.fc .row:hover .name, .fc .row:focus-visible .name { color: var(--me) }
.fc .row:focus-visible { outline: none }
.ftrack { position: relative; height: 26px; border-radius: 6px }
.fc .row:hover .ftrack, .fc .row:focus-visible .ftrack { background: var(--card) }
.ftrack::before { content: ""; position: absolute; inset: 11px 0 auto; height: 4px; background: var(--ink-3); opacity: .25; border-radius: 4px }
.ftrack .fill { position: absolute; left: 0; top: 7px; height: 12px; border-radius: 0 4px 4px 0; background: var(--c) }
.ftrack .base { position: absolute; top: 2px; width: 3px; height: 22px; margin-left: -1.5px; border-radius: 2px; background: var(--ink); box-shadow: 0 0 0 2px var(--card-hi) }
.fc .val { font-size: 12px; white-space: nowrap; text-align: right }
.axis { position: relative; height: 16px; font-size: 10.5px; color: var(--ink-3); margin-top: 4px }
.axis span { position: absolute; transform: translateX(-50%) }

table { width: 100%; border-collapse: collapse; font-size: 13px }
th { text-align: left; font-weight: 500; color: var(--ink-2); font-size: 12px; padding: 0 10px 10px; white-space: nowrap }
td { padding: 9px 10px; border-top: 1px solid var(--glass-edge); vertical-align: top }
tbody tr:hover td { background: var(--card) }
td.n, th.n { text-align: right; white-space: nowrap }
.scroll { overflow-x: auto }
.scroll table { min-width: 560px }
.why { color: var(--ink-2); font-size: 12.5px; margin-top: 3px }
pre { margin: 0; font: 12px/1.55 var(--f-num); overflow-x: auto; white-space: pre; max-height: 460px; padding: 12px; border-radius: 12px; background: var(--card) }
.hint { font-size: 11.5px; color: var(--ink-3); margin-top: 12px }
.seg { display: inline-flex; gap: 4px; padding: 4px; border-radius: var(--r-pill); background: var(--card); flex-wrap: wrap }
.seg button { font: inherit; font-size: 12.5px; border: 0; background: transparent; color: var(--ink-2); padding: 6px 12px; border-radius: var(--r-pill); cursor: pointer }
.seg button[aria-pressed="true"] { background: var(--card-hi); color: var(--ink); box-shadow: 0 4px 14px -6px var(--shadow) }
.empty { padding: 26px; text-align: center; color: var(--ink-2) }
.kind-m { display: none }
@media (max-width: 640px) { .kind-m { display: inline } td.kind-d { display: none !important } }

[data-tip], [data-f] { cursor: help }
.i { flex: none; display: inline-grid; place-items: center; width: 15px; height: 15px; border-radius: 50%; font-size: 10px; font-weight: 700; line-height: 1; border: 1px solid currentColor; opacity: .7; font-family: var(--f-ui) }
.i:hover, .i:focus-visible { opacity: 1 }
.tip { position: fixed; z-index: 30; left: 0; top: 0; max-width: min(320px, calc(100vw - 24px)); padding: 11px 13px; border-radius: 14px;
  background: var(--solid); color: var(--solid-fg); font-size: 12.5px; line-height: 1.5; box-shadow: 0 14px 34px -10px var(--shadow);
  pointer-events: none; opacity: 0; transform: translateY(4px); transition: opacity .15s, transform .15s }
.tip.on { opacity: 1; transform: none }
.tip .t { display: block; font-weight: 600; margin-bottom: 3px }
.tip .r { display: flex; justify-content: space-between; gap: 14px }
.tip .v { font-family: var(--f-num) }
.tip hr { border: 0; border-top: 1px solid currentColor; opacity: .2; margin: 7px 0 }

.dock { position: fixed; z-index: 5; left: 50%; transform: translateX(-50%); bottom: calc(16px + env(safe-area-inset-bottom, 0px));
  display: flex; gap: 4px; padding: 6px; border-radius: var(--r-pill); max-width: calc(100vw - 24px); overflow-x: auto }
.dock button { font: inherit; font-size: 13px; font-weight: 500; color: var(--ink-2); background: transparent; border: 0; padding: 9px 15px; border-radius: var(--r-pill); cursor: pointer; transition: background .2s, color .2s; white-space: nowrap }
.dock button:hover { color: var(--ink) }
.dock button[aria-current="page"] { background: var(--card-hi); color: var(--ink); box-shadow: 0 4px 14px -6px var(--shadow) }
button:focus-visible, [tabindex]:focus-visible { outline: 2px solid var(--me); outline-offset: 2px }

@media (prefers-reduced-motion: reduce) { .view { animation: none } .card, .tip, .dock button { transition: none } }
@media (max-width: 860px) { .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)) } .bar .src { display: none } }
@media (max-width: 640px) {
  .scroll table.stack { min-width: 0 }
  table.stack thead { display: none }
  table.stack, table.stack tbody, table.stack tr, table.stack td { display: block; width: auto }
  table.stack tr { padding: 10px 0; border-top: 1px solid var(--glass-edge) }
  table.stack tr:first-child { border-top: 0 }
  table.stack td { border: 0; padding: 2px 6px }
  table.stack td:first-child { display: flex; gap: 8px; align-items: center }
}
@media (max-width: 520px) {
  .who span { display: none }
  .fc { grid-template-columns: minmax(0, 1fr) auto }
  .fc .name { grid-column: 1 / -1; margin-top: 6px }
  .tile .big { font-size: 24px }
  .dock button { padding: 9px 11px; font-size: 12.5px }
}
</style>
</head>
<body>
<div class="room" aria-hidden="true"><i class="panel"></i><i class="rack"></i><i class="leds"></i><i class="window"></i><i class="lamp"></i><i class="sofa"></i><i class="plant"></i><i class="table"></i></div>

<div class="app">
  <header class="bar glass">
    <div class="who" data-tip="who" tabindex="0"><b>LS</b><span>log-schema</span></div>
    <div class="mid" id="mid"><span class="orb" aria-hidden="true"></span><span id="midtext"></span></div>
    <span class="chip src" data-tip="data" tabindex="0" id="srcchip"></span>
    <button type="button" class="chip" id="theme" aria-label="Switch light or dark theme">Theme</button>
  </header>
  <main class="stage glass" id="stage"></main>
</div>

<nav class="dock glass" aria-label="Views" id="dock"></nav>
<div class="tip" id="tip" role="tooltip"></div>

<script type="application/json" id="data">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById("data").textContent);
const DIFF = D.mode === "diff";
const CUR = D.current, BASE = D.baseline;
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const pct = x => x == null ? "n/a" : (x * 100).toFixed(x >= 0.995 || x === 0 ? 0 : 1) + "%";
const fmtN = x => x == null ? "n/a" : (Math.abs(x) >= 1000 || Number.isInteger(x) ? Math.round(x).toLocaleString("en-US") : (+x).toPrecision(4).replace(/\.?0+$/, ""));
const sevClass = s => s === "high" ? "bad" : s === "medium" ? "warn" : "flat";
const info = key => `<span class="i" data-tip="${key}" tabindex="0" aria-label="What does this mean?">?</span>`;

const TIPS = {
  who: `<span class="t">log-schema</span>Infers a schema from log lines and compares a baseline with a current sample to catch drift before parsers, dashboards and alerts break.`,
  data: `<span class="t">Inputs</span>${CUR.sources.map(s => esc(s.path) + ": " + esc(s.format) + ", " + fmtN(s.lines) + " lines").join("<br>")}`,
  presence: `<span class="t">Presence</span>Share of records in the stream that carry this field (null counts as present). The dark tick is the baseline share.`,
  card: `<span class="t">Distinct values</span>Exact up to 512 distinct values, then a HyperLogLog estimate with about 1.6% standard error (p=12, 4096 registers).`,
  sev: `<span class="t">Severity</span>High: likely to break parsing, indexing or alerting. Medium: changes meaning or volume. Low: worth a look.`,
  templ: `<span class="t">Templates</span>Message shapes mined with a Drain-style parse tree; variable parts become &lt;*&gt;. Templates marked new did not match any baseline template.`,
  conf: `<span class="t">Format confidence</span>Share of the first 200 non-empty lines that parsed as the winning format. Every line is still parsed on its own, so mixed files work.`,
  cfg: `<span class="t">Generated configs</span>JSON Schema and mapping come straight from inferred types. The Vector snippet is a starting point only and was not run against Vector.`
};

function rowTip(f) {
  return `<span class="t">${esc(f.field)}</span>${esc(f.type)}${f.base_type && f.base_type !== f.type ? " (was " + esc(f.base_type) + ")" : ""}<hr>
    <div class="r"><span>Presence now</span><span class="v">${pct(f.presence)}</span></div>
    ${DIFF ? `<div class="r"><span>Baseline</span><span class="v">${f.base_presence == null ? "new field" : pct(f.base_presence)}</span></div>` : ""}
    <div class="r"><span>Distinct</span><span class="v">${fmtN(f.cardinality)}${DIFF && f.base_cardinality != null ? " vs " + fmtN(f.base_cardinality) : ""}</span></div>
    ${f.examples && f.examples.length ? `<hr>e.g. ${esc(f.examples[0]).slice(0, 80)}` : ""}`;
}

let ROWS = [];
function presenceChart(fields) {
  ROWS = fields;
  return `<div class="fc">${fields.map((f, i) => {
    const moved = DIFF && (f.base_presence == null || Math.abs(f.presence - f.base_presence) >= 0.1);
    const c = !DIFF ? "var(--good)" : f.base_presence == null ? "var(--me)" : moved ? "var(--warn)" : "var(--good)";
    return `<div class="row" data-f="${i}" tabindex="0" aria-label="${esc(f.field)} presence ${pct(f.presence)}">
      <div class="name"><code>${esc(f.field)}</code><small>${esc(f.type)}, ${fmtN(f.cardinality)} distinct</small></div>
      <div class="ftrack"><i class="fill" style="width:${(f.presence * 100).toFixed(2)}%;--c:${c}"></i>${DIFF && f.base_presence != null ? `<i class="base" style="left:${(f.base_presence * 100).toFixed(2)}%"></i>` : ""}</div>
      <div class="val num">${pct(f.presence)}${DIFF ? ` <span style="color:var(--ink-3)">vs ${f.base_presence == null ? "new" : pct(f.base_presence)}</span>` : ""}</div></div>`;
  }).join("")}<div></div><div class="axis">${[0, 25, 50, 75, 100].map(t => `<span class="num" style="left:${t}%">${t}%</span>`).join("")}</div><div></div></div>`;
}

const mainStream = CUR.streams[0] || {format: "none", records: 0, fields: [], templates: []};
const totalFields = CUR.streams.reduce((a, s) => a + s.fields.length, 0);

function overview() {
  const c = D.counts;
  const nFind = D.findings.length;
  let fields = mainStream.fields.slice();
  if (DIFF) fields.sort((a, b) => Math.abs(b.presence - (b.base_presence == null ? 0 : b.base_presence)) - Math.abs(a.presence - (a.base_presence == null ? 0 : a.base_presence)) || b.presence - a.presence);
  else fields.sort((a, b) => b.presence - a.presence);
  fields = fields.slice(0, 14);
  const src = CUR.sources[0] || {format: "n/a", confidence: 0};
  const head = DIFF ? `<h1>Did the logs change shape?</h1><p class="sub">Baseline of ${fmtN(BASE.lines)} lines compared with ${fmtN(CUR.lines)} current lines across ${CUR.streams.length} format stream(s). ${nFind ? nFind + " finding(s), worst first." : "No drift found."}</p>`
    : `<h1>What is in these logs?</h1><p class="sub">${fmtN(CUR.lines)} lines, ${CUR.streams.length} format stream(s), ${totalFields} fields inferred.</p>`;
  const kinds = {};
  D.findings.forEach(f => kinds[f.kind] = (kinds[f.kind] || 0) + 1);
  return `<div class="head"><div>${head}</div><span class="tag">${DIFF ? "baseline vs current" : "schema inference"}</span></div>
  <div class="tiles">
    <div class="card lift tile"><span class="lbl">Records (${esc(mainStream.format)})</span><span class="big num">${fmtN(mainStream.records)}</span><span class="pill flat">${CUR.streams.length} stream(s)</span></div>
    <div class="card lift tile"><span class="lbl">Fields ${info("presence")}</span><span class="big num">${totalFields}</span><span class="note">${DIFF && CUR.missing_fields ? CUR.missing_fields.length + " missing vs baseline" : "flattened dotted paths"}</span></div>
    <div class="card lift tile solid"><span class="lbl">Findings ${info("sev")}</span><span class="big num">${nFind}${DIFF ? `<small> / ${c.high} high</small>` : ""}</span><span class="note">${DIFF ? c.medium + " medium, " + c.low + " low" : "run diff to compare"}</span></div>
    <div class="card lift tile"><span class="lbl">Format confidence ${info("conf")}</span><span class="big num">${pct(src.confidence)}</span><span class="pill ${src.mixed ? "warn" : "good"}">${esc(src.format)}${src.mixed ? ", mixed" : ""}</span></div>
  </div>
  <div class="grid2">
  <section class="card panel-card"><div class="row-head"><h2>Field presence${DIFF ? ", biggest moves first" : ""} ${info("presence")}</h2>
    <div class="legend">${DIFF ? `<span><i class="sw" style="--c:var(--good)"></i>Stable</span><span><i class="sw" style="--c:var(--warn)"></i>Moved 10+ pts</span><span><i class="sw" style="--c:var(--me)"></i>New</span><span><i class="tk"></i>Baseline</span>` : `<span><i class="sw" style="--c:var(--good)"></i>Presence</span>`}</div></div>
    ${fields.length ? presenceChart(fields) : `<div class="empty">No fields.</div>`}<p class="hint">Hover or tap a row for detail. Showing ${fields.length} of ${mainStream.fields.length} fields in the ${esc(mainStream.format)} stream.</p></section>
  <section class="card panel-card solid-read"><h2>${DIFF ? "Findings by kind" : "Streams"}</h2>
    ${DIFF ? (nFind ? `<table><tbody>${Object.entries(kinds).map(([k, n]) => `<tr><td><code>${esc(k)}</code></td><td class="n num">${n}</td></tr>`).join("")}</tbody></table>
      <div style="margin-top:14px;display:flex;flex-direction:column;gap:10px">${D.findings.slice(0, 5).map(f => `<div><span class="pill ${sevClass(f.severity)}">${esc(f.severity)}</span> <code>${esc(f.field || f.stream)}</code><div class="why">${esc(f.message)}</div></div>`).join("")}</div>` : `<div class="empty">No drift between baseline and current.</div>`)
    : `<table><thead><tr><th>Format</th><th class="n">Records</th><th class="n">Fields</th><th class="n">Templates</th></tr></thead><tbody>${CUR.streams.map(s => `<tr><td><code>${esc(s.format)}</code></td><td class="n num">${fmtN(s.records)}</td><td class="n num">${s.fields.length}</td><td class="n num">${s.template_clusters}</td></tr>`).join("")}</tbody></table>`}
  </section></div>`;
}

function drift() {
  if (!DIFF) return `<div class="head"><div><h1>Drift</h1><p class="sub">This report came from <code>infer</code>. Run <code>log-schema diff BASELINE CURRENT --format html</code> to compare two samples.</p></div></div>`;
  return `<div class="head"><div><h1>Drift findings</h1><p class="sub">Each finding is a rule with an explicit threshold. Severity says how likely it is to break something downstream.</p></div><span class="tag">${D.findings.length} findings</span></div>
  <section class="card panel-card solid-read"><div class="scroll"><table class="stack"><thead><tr><th>Severity ${info("sev")}</th><th>Kind</th><th>Field</th><th>What changed and why it matters</th></tr></thead><tbody>
  ${D.findings.length ? D.findings.map(f => `<tr><td><span class="pill ${sevClass(f.severity)}">${esc(f.severity)}</span><code class="kind-m">${esc(f.kind)}</code></td><td class="kind-d"><code>${esc(f.kind)}</code></td><td><code>${esc(f.field || "")}</code><div class="why">${esc(f.stream)}</div></td><td>${esc(f.message)}<div class="why">${esc(f.why)}</div></td></tr>`).join("") : `<tr><td colspan="4" class="empty">No drift found.</td></tr>`}
  </tbody></table></div></section>`;
}

let streamSel = 0;
function streamPicker(view) {
  if (CUR.streams.length < 2) return "";
  return `<div class="seg" role="group" aria-label="Stream">${CUR.streams.map((s, i) => `<button type="button" data-stream="${i}" data-for="${view}" aria-pressed="${i === streamSel}">${esc(s.format)} <span class="num">${fmtN(s.records)}</span></button>`).join("")}</div>`;
}
function detailOf(f) {
  if (f.timestamp_formats) return Object.keys(f.timestamp_formats).map(k => `<code>${esc(k)}</code>`).join(", ");
  if (f.numeric) return `<span class="num">p50 ${fmtN(f.numeric.p50)} &middot; p95 ${fmtN(f.numeric.p95)} &middot; max ${fmtN(f.numeric.max)}</span>`;
  if (f.enum_values) return Object.keys(f.enum_values).slice(0, 6).map(v => `<code>${esc(v)}</code>`).join(" ");
  return f.examples && f.examples.length ? `<code>${esc(f.examples[0].slice(0, 60))}</code>` : "";
}
function fieldsView() {
  const s = CUR.streams[streamSel] || mainStream;
  return `<div class="head"><div><h1>Fields</h1><p class="sub">Types, presence, distinct counts and ranges for the <code>${esc(s.format)}</code> stream. Example values pass through secret and PII redaction.</p></div>${streamPicker("fields")}</div>
  <section class="card panel-card solid-read"><div class="scroll"><table><thead><tr><th>Field</th><th>Type</th><th class="n">Presence ${info("presence")}</th><th class="n">Distinct ${info("card")}</th><th>Detail</th></tr></thead><tbody>
  ${s.fields.map(f => `<tr><td><code>${esc(f.field)}</code></td><td>${esc(f.type)}${DIFF && f.base_type && f.base_type !== f.type ? ` <span class="pill bad">was ${esc(f.base_type)}</span>` : ""}${DIFF && f.base_presence == null ? ` <span class="pill warn">new</span>` : ""}</td>
    <td class="n num">${pct(f.presence)}${DIFF && f.base_presence != null && Math.abs(f.presence - f.base_presence) >= 0.1 ? `<div class="why">was ${pct(f.base_presence)}</div>` : ""}</td>
    <td class="n num">${fmtN(f.cardinality)}${f.cardinality_exact ? "" : "~"}${DIFF && f.base_cardinality != null && f.cardinality >= 4 * Math.max(f.base_cardinality, 1) && f.cardinality >= 50 ? `<div class="why">was ${fmtN(f.base_cardinality)}</div>` : ""}</td><td>${detailOf(f)}</td></tr>`).join("")}
  ${DIFF && CUR.missing_fields && CUR.missing_fields.length ? CUR.missing_fields.filter(m => m.stream === s.format).map(m => `<tr><td><code>${esc(m.field)}</code></td><td><span class="pill bad">missing now</span></td><td class="n num">0%<div class="why">was ${pct(m.presence)}</div></td><td class="n num">0</td><td></td></tr>`).join("") : ""}
  </tbody></table></div></section>`;
}
function templatesView() {
  const s = CUR.streams[streamSel] || mainStream;
  return `<div class="head"><div><h1>Message templates</h1><p class="sub">${s.message_field ? `Mined from <code>${esc(s.message_field)}</code> in the ${esc(s.format)} stream: ${s.template_clusters} clusters.` : "This stream has no free-text message field."}</p></div>${streamPicker("templates")}</div>
  <section class="card panel-card solid-read"><h2>Top templates ${info("templ")}</h2>${s.templates.length ? `<div class="scroll"><table><thead><tr><th class="n">Count</th><th class="n">Share</th><th>Template</th></tr></thead><tbody>
  ${s.templates.map(t => `<tr><td class="n num">${fmtN(t.count)}</td><td class="n num">${pct(t.share)}</td><td><code>${esc(t.template)}</code>${t.new ? ` <span class="pill warn">new</span>` : ""}<div class="why">${esc(t.example).slice(0, 140)}</div></td></tr>`).join("")}
  </tbody></table></div>` : `<div class="empty">No templates.</div>`}</section>`;
}
function configsView() {
  const s = CUR.streams[streamSel] || mainStream;
  const cfg = D.configs[s.format] || {json_schema: "", vector: "", mapping: []};
  return `<div class="head"><div><h1>Generated parser configs</h1><p class="sub">Built from the inferred schema of the <code>${esc(s.format)}</code> stream. The pipeline snippet is a starting point, not a tested config.</p></div>${streamPicker("configs")}</div>
  <section class="card panel-card solid-read"><h2>Field mapping ${info("cfg")}</h2><div class="scroll"><table><thead><tr><th>Field</th><th>Type</th><th>Index type</th><th class="n">Presence</th><th class="n">Distinct</th><th>Notes</th></tr></thead><tbody>
  ${cfg.mapping.map(r => `<tr><td><code>${esc(r.field)}</code></td><td>${esc(r.type)}</td><td><code>${esc(r.index_type)}</code></td><td class="n num">${pct(r.presence)}</td><td class="n num">${fmtN(r.cardinality)}</td><td class="why">${esc(r.notes)}</td></tr>`).join("")}</tbody></table></div></section>
  <div class="grid2"><section class="card panel-card solid-read"><h2>JSON Schema</h2><pre>${esc(cfg.json_schema)}</pre></section>
  <section class="card panel-card solid-read"><h2>Vector remap <span class="pill warn">starting point</span></h2><pre>${esc(cfg.vector)}</pre></section></div>`;
}

const SEL = "[data-tip],[data-f]";
const stage = document.getElementById("stage"), tip = document.getElementById("tip");
let tipFor = null;
function tipHTML(el) {
  if (el.dataset.tip) return TIPS[el.dataset.tip] || "";
  if (el.dataset.f) return rowTip(ROWS[+el.dataset.f]);
  return "";
}
function showTip(el) {
  const html = tipHTML(el);
  if (!html) return hideTip();
  tipFor = el; tip.innerHTML = html; tip.classList.add("on");
  const r = (el.classList.contains("row") ? el.querySelector(".ftrack") : el).getBoundingClientRect();
  const t = tip.getBoundingClientRect(), pad = 12;
  const left = Math.max(pad, Math.min(r.left + r.width / 2 - t.width / 2, innerWidth - t.width - pad));
  let top = r.top - t.height - 10;
  if (top < pad) top = Math.min(r.bottom + 10, innerHeight - t.height - pad);
  tip.style.left = left + "px"; tip.style.top = Math.max(pad, top) + "px";
}
function hideTip() { tipFor = null; tip.classList.remove("on") }
document.addEventListener("pointerover", e => {
  if (e.pointerType !== "mouse") return;
  const el = e.target.closest(SEL);
  if (el && el !== tipFor) showTip(el); else if (!el && tipFor) hideTip();
});
document.addEventListener("click", e => {
  const sb = e.target.closest("[data-stream]");
  if (sb) { streamSel = +sb.dataset.stream; show(sb.dataset.for, true); return; }
  const el = e.target.closest(SEL);
  if (el) { el === tipFor && e.pointerType !== "mouse" ? hideTip() : showTip(el) } else hideTip();
});
document.addEventListener("focusin", e => { const el = e.target.closest(SEL); if (el && e.target === el) showTip(el) });
document.addEventListener("focusout", hideTip);
document.addEventListener("keydown", e => { if (e.key === "Escape") hideTip() });
addEventListener("scroll", hideTip, {passive: true});
addEventListener("resize", hideTip);

const VIEWS = {overview, drift, fields: fieldsView, templates: templatesView, configs: configsView};
const LABELS = {overview: "Overview", drift: "Drift", fields: "Fields", templates: "Templates", configs: "Configs"};
const ORDER = DIFF ? ["overview", "drift", "fields", "templates", "configs"] : ["overview", "fields", "templates", "configs"];
const dock = document.getElementById("dock");
dock.innerHTML = ORDER.map(v => `<button type="button" data-view="${v}">${LABELS[v]}</button>`).join("");
let current = "overview";
function show(name, keep) {
  hideTip();
  current = VIEWS[name] ? name : "overview";
  stage.innerHTML = `<div class="view">${VIEWS[current]()}</div>`;
  dock.querySelectorAll("button").forEach(b => b.dataset.view === current ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  if (!keep) { try { history.replaceState(null, "", location.search + "#" + current) } catch (_) {} scrollTo({top: 0}) }
}
dock.querySelectorAll("button").forEach(b => b.addEventListener("click", () => show(b.dataset.view)));
addEventListener("hashchange", () => show(location.hash.slice(1), true));

document.getElementById("midtext").textContent = DIFF ? `${D.findings.length} drift finding(s) between baseline and current` : `Inferred schema for ${CUR.sources.length} source(s)`;
document.getElementById("srcchip").textContent = `${CUR.sources.length} source(s), ${fmtN(CUR.lines)} lines`;
const root = document.documentElement;
const qs = new URLSearchParams(location.search);
if (qs.get("theme") === "dark" || qs.get("theme") === "light") root.dataset.theme = qs.get("theme");
document.getElementById("theme").addEventListener("click", () => {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
});
show(location.hash.slice(1), true);
</script>
</body>
</html>
"""


def render_html(payload: dict) -> str:
    # < keeps "</script>" and "<!--" inside string values from ending the data block early.
    data = json.dumps(payload, default=str).replace("<", "\\u003c")
    title = payload.get("title", "Log schema report").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return _PAGE.replace("__TITLE__", title).replace("__DATA__", data)
