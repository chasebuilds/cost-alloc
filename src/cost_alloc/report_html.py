"""Self-contained frosted-glass HTML report (no external URLs or fonts, light and dark themes).

All data goes in one JSON block with "<" escaped, and every string is HTML-escaped by esc()
before it touches innerHTML, because tag values and resource ids are untrusted text.
"""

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
  --board: #e8d4b0; --board-2: #d9c194; --pin: #e2583a; --ink-bar: #3d5a4a;
  --ink: #2a2019; --ink-2: rgba(42, 32, 25, .66); --ink-3: rgba(42, 32, 25, .42);
  --glass: rgba(255, 250, 244, .20); --glass-edge: rgba(255, 255, 255, .55); --card: rgba(255, 252, 248, .52); --card-hi: rgba(255, 255, 255, .78); --solidcard: rgba(255, 252, 248, .86);
  --shadow: rgba(70, 40, 20, .22);
  --me: #e2583a; --me-2: rgba(226, 88, 58, .38); --good: #1f8a66; --good-bg: rgba(31, 154, 114, .14); --bad: #c03f27; --bad-bg: rgba(226, 88, 58, .14); --warn: #9a5e0c; --warn-bg: rgba(200, 130, 20, .15);
  --solid: #2a2019; --solid-fg: #fbf5ee; --orb-hi: #fff; --orb-lo: #3f6532;
  --f-ui: "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif; --f-num: ui-monospace, "Cascadia Mono", "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  --r-lg: 28px; --r-md: 18px; --r-pill: 999px;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --wall: #2a1f19; --wall-2: #3b2c22; --wood: #1d140e; --wood-2: #33241a; --floor: #241a14; --glow: #ffb867; --leaf: #2f3a24;
  --board: #3a2c1f; --board-2: #2e2318; --ink-bar: #6fae8c;
  --ink: #f6ece2; --ink-2: rgba(246, 236, 226, .70); --ink-3: rgba(246, 236, 226, .42);
  --glass: rgba(34, 24, 18, .32); --glass-edge: rgba(255, 255, 255, .14); --card: rgba(48, 36, 28, .55); --card-hi: rgba(70, 54, 42, .75); --solidcard: rgba(40, 30, 23, .9);
  --shadow: rgba(0, 0, 0, .45); --me: #ff7a55; --me-2: rgba(255, 122, 85, .4); --good: #4fd1a1; --good-bg: rgba(79, 209, 161, .14); --bad: #ff8a6a; --bad-bg: rgba(255, 122, 85, .16); --warn: #f0b45a; --warn-bg: rgba(240, 180, 90, .15);
  --solid: #f6ece2; --solid-fg: #2a2019; color-scheme: dark } }
:root[data-theme="dark"] {
  --wall: #2a1f19; --wall-2: #3b2c22; --wood: #1d140e; --wood-2: #33241a; --floor: #241a14; --glow: #ffb867; --leaf: #2f3a24;
  --board: #3a2c1f; --board-2: #2e2318; --ink-bar: #6fae8c;
  --ink: #f6ece2; --ink-2: rgba(246, 236, 226, .70); --ink-3: rgba(246, 236, 226, .42);
  --glass: rgba(34, 24, 18, .32); --glass-edge: rgba(255, 255, 255, .14); --card: rgba(48, 36, 28, .55); --card-hi: rgba(70, 54, 42, .75); --solidcard: rgba(40, 30, 23, .9);
  --shadow: rgba(0, 0, 0, .45); --me: #ff7a55; --me-2: rgba(255, 122, 85, .4); --good: #4fd1a1; --good-bg: rgba(79, 209, 161, .14); --bad: #ff8a6a; --bad-bg: rgba(255, 122, 85, .16); --warn: #f0b45a; --warn-bg: rgba(240, 180, 90, .15);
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
/* Subject object: a pinned cost chart on a cork board where the template has a shelf */
.room .board { right: 6%; top: 10%; width: 24%; height: 40%; border-radius: 6px; background: radial-gradient(circle at 30% 30%, var(--board), var(--board-2)); box-shadow: inset 0 0 0 7px var(--wood-2), 0 20px 40px -18px var(--shadow) }
.room .bars { right: 9%; top: 22%; width: 18%; height: 24%; background:
  linear-gradient(0deg, var(--ink-bar) 40%, transparent 40%) 0 100% / 14% 100% no-repeat,
  linear-gradient(0deg, var(--ink-bar) 62%, transparent 62%) 25% 100% / 14% 100% no-repeat,
  linear-gradient(0deg, var(--pin) 95%, transparent 95%) 50% 100% / 14% 100% no-repeat,
  linear-gradient(0deg, var(--ink-bar) 55%, transparent 55%) 75% 100% / 14% 100% no-repeat,
  linear-gradient(0deg, var(--ink-bar) 70%, transparent 70%) 100% 100% / 14% 100% no-repeat; opacity: .85 }
.room .pinA { right: 28%; top: 12%; width: 12px; height: 12px; border-radius: 50%; background: var(--pin) }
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
.sub { margin: 4px 0 0; color: var(--ink-2); max-width: 72ch }
.controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center }
.view { animation: unfrost .45s cubic-bezier(.2,.8,.2,1) both; display: flex; flex-direction: column; gap: 14px }
@keyframes unfrost { from { filter: blur(14px); opacity: .25; transform: scale(.985) } to { filter: none; opacity: 1; transform: none } }

.tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px }
.tile { padding: 16px 18px; display: flex; flex-direction: column; gap: 6px; min-width: 0 }
.tile .lbl { font-size: 12px; color: var(--ink-2); display: flex; align-items: center; gap: 6px }
.tile .big { font-size: 28px; font-weight: 500; overflow-wrap: anywhere }
.tile .big small { font-size: 15px; opacity: .55 }
.tile.solid { background: var(--solid); color: var(--solid-fg); border-color: transparent }
.tile.solid .lbl, .tile.solid .note { color: inherit; opacity: .8 }
.note { font-size: 12px; color: var(--ink-2) }
.pill { display: inline-flex; align-items: center; gap: 4px; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: var(--r-pill); width: fit-content; white-space: nowrap }
.pill.good { background: var(--good-bg); color: var(--good) }
.pill.bad { background: var(--bad-bg); color: var(--bad) }
.pill.warn { background: var(--warn-bg); color: var(--warn) }
.pill.flat { background: var(--card); color: var(--ink-2) }

.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 360px), 1fr)); gap: 14px }
.wide { display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr); gap: 14px }
.panel-card { padding: 18px 20px; min-width: 0 }
.panel-card h2 { margin: 0 0 8px; font-size: 15px; font-weight: 600; display: flex; align-items: center; gap: 6px; flex-wrap: wrap }
.panel-card p { margin: 0 0 10px; max-width: 72ch }
.row-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 8px; margin-bottom: 14px }
.row-head h2 { margin: 0 }
.legend { display: flex; gap: 14px; font-size: 12px; color: var(--ink-2); flex-wrap: wrap }
.legend span { display: inline-flex; align-items: center; gap: 6px }
.legend .sw { width: 14px; height: 8px; border-radius: 3px; background: var(--c) }
.legend .tk { width: 2px; height: 12px; border-radius: 1px; background: var(--ink) }

.fc { display: grid; grid-template-columns: minmax(110px, 170px) minmax(0, 1fr) auto; column-gap: 14px; row-gap: 4px; align-items: center }
.fc .row { display: contents }
.fc .name { font-size: 13px; padding: 4px 0; min-width: 0; overflow-wrap: anywhere }
.fc .name small { display: block; font-size: 11px; color: var(--ink-3) }
.fc .row:hover .name, .fc .row:focus-visible .name { color: var(--me) }
.fc .row:focus-visible { outline: none }
.ftrack { position: relative; height: 26px; border-radius: 6px }
.fc .row:hover .ftrack, .fc .row:focus-visible .ftrack { background: var(--card) }
.ftrack::before { content: ""; position: absolute; inset: 11px 0 auto; height: 4px; background: var(--ink-3); opacity: .25; border-radius: 4px }
.ftrack .fill { position: absolute; top: 7px; height: 12px; background: var(--c) }
.ftrack .fill.a { border-radius: 4px 0 0 4px }
.ftrack .fill.b { border-radius: 0 4px 4px 0 }
.ftrack .base { position: absolute; top: 2px; width: 3px; height: 22px; margin-left: -1.5px; border-radius: 2px; background: var(--ink); box-shadow: 0 0 0 2px var(--card-hi) }
.fc .val { font-size: 12px; white-space: nowrap; text-align: right }
.axis { position: relative; height: 16px; font-size: 10.5px; color: var(--ink-3); margin-top: 4px }
.axis span { position: absolute; transform: translateX(-50%); white-space: nowrap }

table { width: 100%; border-collapse: collapse; font-size: 13px }
th { text-align: left; font-weight: 500; color: var(--ink-2); font-size: 12px; padding: 0 10px 10px; white-space: nowrap }
td { padding: 9px 10px; border-top: 1px solid var(--glass-edge); vertical-align: top }
tbody tr:hover td { background: var(--card) }
td.n, th.n { text-align: right; white-space: nowrap }
.scroll { overflow-x: auto }
.scroll table { min-width: 520px }
.why { color: var(--ink-2); font-size: 12.5px; margin-top: 3px }
.hint { font-size: 11.5px; color: var(--ink-3); margin-top: 12px }
.seg { display: inline-flex; gap: 4px; padding: 4px; border-radius: var(--r-pill); background: var(--card); flex-wrap: wrap }
.seg button { font: inherit; font-size: 12.5px; border: 0; background: transparent; color: var(--ink-2); padding: 6px 12px; border-radius: var(--r-pill); cursor: pointer }
.seg button[aria-pressed="true"] { background: var(--card-hi); color: var(--ink); box-shadow: 0 4px 14px -6px var(--shadow) }
.empty { padding: 26px; text-align: center; color: var(--ink-2) }
.alist { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); gap: 12px }
.acard { padding: 14px 16px; display: flex; flex-direction: column; gap: 6px; min-width: 0 }
.acard .t { font-weight: 600; overflow-wrap: anywhere }
.spark { width: 100%; height: 54px; display: block }
.spark .l { fill: none; stroke: var(--ink-2); stroke-width: 1.5 }
.spark .hl { fill: var(--me-2) }
.spark .pt { fill: var(--me) }

[data-tip], [data-r] { cursor: help }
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
@media (max-width: 900px) { .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)) } .bar .src { display: none } .wide { grid-template-columns: minmax(0, 1fr) } }
@media (max-width: 520px) {
  .who span { display: none }
  .fc { grid-template-columns: minmax(0, 1fr) auto }
  .fc .name { grid-column: 1 / -1; margin-top: 6px }
  .fc .axis, .fc .axis + div, .fc > div:empty { display: none }
  .tile .big { font-size: 22px }
  .dock button { padding: 9px 11px; font-size: 12.5px }
}
</style>
</head>
<body>
<div class="room" aria-hidden="true"><i class="panel"></i><i class="board"></i><i class="bars"></i><i class="pinA"></i><i class="window"></i><i class="lamp"></i><i class="sofa"></i><i class="plant"></i><i class="table"></i></div>

<div class="app">
  <header class="bar glass">
    <div class="who" data-tip="who" tabindex="0"><b>CA</b><span>cost-alloc</span></div>
    <div class="mid"><span class="orb" aria-hidden="true"></span><span id="midtext"></span></div>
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
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const num = x => x === "" || x == null ? null : +x;
const usd = (x, d = 2) => x == null || x === "" ? "n/a" : (+x < 0 ? "-$" : "$") + Math.abs(+x).toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
const usdK = x => { const v = Math.abs(+x); const s = v >= 1e6 ? (v / 1e6).toFixed(2) + "M" : v >= 1e4 ? (v / 1e3).toFixed(1) + "k" : v.toLocaleString("en-US", {maximumFractionDigits: 0}); return (+x < 0 ? "-$" : "$") + s };
const pct = x => x == null || x === "" ? "n/a" : (+x).toFixed(1) + "%";
const info = key => `<span class="i" data-tip="${key}" tabindex="0" aria-label="What does this mean?">?</span>`;
const MONTHS = D.months;
let month = MONTHS[MONTHS.length - 1] || "";
let view = D.view === "unblended" ? "unblended" : "amortized";

const TIPS = {
  who: `<span class="t">cost-alloc</span>Allocates cloud billing lines to teams with ordered rules, splits shared costs, and reconciles the result to the billed total to the cent.`,
  data: `<span class="t">Input</span>${esc(D.source || "billing export")}<br>${(+D.read.accepted).toLocaleString("en-US")} lines read, ${D.read.rejected} rejected.`,
  recon: `<span class="t">Reconciliation</span>Each month's allocated cents must add up to the billed total rounded to cents. Splits are exact fractions; the largest remainder method places the last cents.`,
  shared: `<span class="t">Shared costs</span>Pool balances split by their method: even, proportional to direct spend, fixed percentages, or a usage driver. Pools can feed other pools; cycles are rejected.`,
  cov: `<span class="t">Tag coverage</span>Share of cost on lines that carry the required tag with a known team value. Cost is grouped by the team the rules assigned.`,
  views: `<span class="t">Unblended vs amortized</span>Unblended shows upfront commitment fees on the purchase day. Amortized spreads them by day across the term.`,
  anom: `<span class="t">Anomalies</span>Spike: robust z-score (median and MAD of the last 14 days) above the threshold and above the dollar floor. Ramp: last 7 days vs the 21 before. New: a service that first appears mid-period.`,
  topk: `<span class="t">Top offenders</span>Bounded top-k (Space-Saving). Cost is an upper bound; the true total is at least cost minus the error bound. Error 0.00 means exact.`,
  budget: `<span class="t">Budget</span>Dark tick on the bar. Variance is total minus budget for the month.`
};

const sb = () => D.showback[view] || [];
const rowsFor = m => sb().filter(r => r.month === m);
const prevMonth = m => { const i = MONTHS.indexOf(m); return i > 0 ? MONTHS[i - 1] : null };
const recon = (v, m) => (D.recon[v] || []).find(r => r.month === m) || {};

function controls(opts = {}) {
  const ms = `<div class="seg" role="group" aria-label="Month">${MONTHS.map(m => `<button type="button" data-month="${esc(m)}" aria-pressed="${m === month}">${esc(m)}</button>`).join("")}</div>`;
  const vs = opts.noView ? "" : `<div class="seg" role="group" aria-label="Cost view">${["amortized", "unblended"].map(v => `<button type="button" data-cview="${v}" aria-pressed="${v === view}">${v}</button>`).join("")}</div>`;
  return `<div class="controls">${ms}${vs}${opts.noView ? "" : info("views")}</div>`;
}

let ROWS = [];
function teamTip(r) {
  return `<span class="t">${esc(r.team)}, ${esc(r.month)}</span>
    <div class="r"><span>Direct</span><span class="v">${usd(r.direct)}</span></div>
    <div class="r"><span>Shared</span><span class="v">${usd(r.shared)}</span></div>
    <div class="r"><span>Total</span><span class="v">${usd(r.total)}</span></div>
    ${r.mom_delta !== "" ? `<hr><div class="r"><span>vs last month</span><span class="v">${usd(r.mom_delta)}${r.mom_pct ? " (" + r.mom_pct + "%)" : ""}</span></div>` : ""}
    ${r.budget !== "" ? `<div class="r"><span>Budget</span><span class="v">${usd(r.budget)}</span></div><div class="r"><span>Used</span><span class="v">${pct(r.budget_used_pct)}</span></div>` : ""}`;
}
function teamChart(rows) {
  ROWS = rows;
  const max = Math.max(1, ...rows.map(r => Math.max(+r.total, num(r.budget) || 0)));
  return `<div class="fc">${rows.map((r, i) => {
    const d = Math.max(0, +r.direct) / max * 100, s = Math.max(0, +r.shared) / max * 100;
    const over = r.budget !== "" && +r.total > +r.budget;
    return `<div class="row" data-r="${i}" tabindex="0" aria-label="${esc(r.team)} total ${usd(r.total)}">
      <div class="name"><code>${esc(r.team)}</code><small>${r.mom_pct !== "" ? (+r.mom_pct >= 0 ? "+" : "") + r.mom_pct + "% vs last month" : "first month"}</small></div>
      <div class="ftrack"><i class="fill a" style="left:0;width:${d.toFixed(2)}%;--c:${r.team === "unallocated" ? "var(--warn)" : "var(--ink-bar, var(--good))"}"></i><i class="fill b" style="left:${d.toFixed(2)}%;width:${s.toFixed(2)}%;--c:var(--me-2)"></i>${r.budget !== "" ? `<i class="base" style="left:${(+r.budget / max * 100).toFixed(2)}%"></i>` : ""}</div>
      <div class="val num">${usd(r.total, 0)}${over ? ` <span class="pill bad">over</span>` : ""}</div></div>`;
  }).join("")}<div></div><div class="axis">${[0, .25, .5, .75, 1].map(t => `<span class="num" style="left:${t * 100}%">${usdK(max * t)}</span>`).join("")}</div><div></div></div>`;
}

function overview() {
  const rows = rowsFor(month).filter(r => +r.total !== 0 || +r.direct !== 0).sort((a, b) => +b.total - +a.total);
  const rc = recon(view, month), ru = recon("unblended", month);
  const unal = rows.find(r => r.team === "unallocated");
  const covM = (D.coverage.month || []).find(r => r.month === month);
  const anoms = D.anomalies.filter(a => a.start.slice(0, 7) === month);
  const pm = prevMonth(month);
  const tot = rows.reduce((a, r) => a + +r.total, 0);
  const prevTot = pm ? rowsFor(pm).reduce((a, r) => a + +r.total, 0) : null;
  const movers = rows.filter(r => r.mom_delta !== "").sort((a, b) => Math.abs(+b.mom_delta) - Math.abs(+a.mom_delta)).slice(0, 6);
  return `<div class="head"><div><h1>Who spent what in ${esc(month)}?</h1><p class="sub">${usd(ru.billed)} billed across ${rows.length} owners. Every cent is allocated to a team or shown as unallocated, and the ${esc(view)} total reconciles to ${usd(rc.expected)}.</p></div>${controls()}</div>
  <div class="tiles">
    <div class="card lift tile"><span class="lbl">Billed (${esc(month)})</span><span class="big num">${usdK(ru.billed)}</span><span class="note">${prevTot != null ? (tot >= prevTot ? "+" : "") + ((tot - prevTot) / Math.abs(prevTot || 1) * 100).toFixed(1) + "% vs " + esc(pm) + " (" + esc(view) + ")" : "first month in the file"}</span></div>
    <div class="card lift tile"><span class="lbl">Residual ${info("recon")}</span><span class="big num">${usd(rc.residual)}</span><span class="pill ${+rc.residual === 0 && rc.exact_match ? "good" : "bad"}">${+rc.residual === 0 && rc.exact_match ? "reconciled to the cent" : "does not reconcile"}</span></div>
    <div class="card lift tile"><span class="lbl">Tag coverage ${info("cov")}</span><span class="big num">${covM ? pct(covM.coverage_pct) : "n/a"}</span><span class="note">${unal ? usd(unal.total, 0) + " unallocated" : "nothing unallocated"}</span></div>
    <div class="card lift tile solid"><span class="lbl">Anomalies ${info("anom")}</span><span class="big num">${anoms.length}</span><span class="note">${["spike", "ramp", "new"].map(k => anoms.filter(a => a.kind === k).length + " " + k).join(", ")}</span></div>
  </div>
  <div class="wide">
  <section class="card panel-card"><div class="row-head"><h2>Showback by team ${info("shared")}</h2>
    <div class="legend"><span><i class="sw" style="--c:var(--ink-bar)"></i>Direct</span><span><i class="sw" style="--c:var(--me-2)"></i>Shared</span>${D.budgets_given ? `<span><i class="tk"></i>Budget</span>` : ""}</div></div>
    ${rows.length ? teamChart(rows) : `<div class="empty">No costs this month.</div>`}<p class="hint">Hover or tap a row for the split.</p></section>
  <section class="card panel-card solid-read"><h2>Biggest moves vs ${esc(pm || "previous month")}</h2>
    ${movers.length ? `<table><thead><tr><th>Team</th><th class="n">Total</th><th class="n">Change</th></tr></thead><tbody>${movers.map(r => `<tr><td><code>${esc(r.team)}</code></td><td class="n num">${usd(r.total, 0)}</td><td class="n"><span class="pill ${+r.mom_delta > 0 ? "warn" : "good"}">${+r.mom_delta > 0 ? "+" : ""}${usd(r.mom_delta, 0)}${r.mom_pct ? " / " + r.mom_pct + "%" : ""}</span></td></tr>`).join("")}</tbody></table>` : `<div class="empty">No previous month to compare.</div>`}
    ${anoms.length ? `<h2 style="margin-top:16px">Flagged this month</h2>${anoms.slice(0, 4).map(a => `<div style="margin-bottom:8px"><span class="pill ${a.kind === "spike" ? "bad" : "warn"}">${esc(a.kind)}</span> <code>${esc(a.team)}</code> ${esc(a.service)}<div class="why">${esc(a.start)}: ${usd(a.cost, 0)} vs ${usd(a.expected, 0)} expected</div></div>`).join("")}` : ""}
  </section></div>`;
}

function showbackView() {
  const teams = [...new Set(sb().map(r => r.team))];
  const cell = (t, m) => sb().find(r => r.team === t && r.month === m);
  const tot = m => rowsFor(m).reduce((a, r) => a + +r.total, 0);
  return `<div class="head"><div><h1>Showback, ${esc(view)}</h1><p class="sub">Team totals per month (direct plus allocated shared cost), with month-over-month change${D.budgets_given ? " and budget for the selected month" : ""}.</p></div>${controls()}</div>
  <section class="card panel-card solid-read"><div class="scroll"><table><thead><tr><th>Team</th>${MONTHS.map(m => `<th class="n">${esc(m)}</th>`).join("")}${D.budgets_given ? `<th class="n">Budget ${esc(month)} ${info("budget")}</th><th class="n">Variance</th>` : ""}</tr></thead><tbody>
  ${teams.map(t => { const s = cell(t, month) || {}; return `<tr><td><code>${esc(t)}</code></td>${MONTHS.map(m => { const c = cell(t, m) || {}; return `<td class="n num">${usd(c.total, 0)}${c.mom_pct ? `<div class="why">${+c.mom_pct >= 0 ? "+" : ""}${esc(c.mom_pct)}%</div>` : ""}</td>` }).join("")}
    ${D.budgets_given ? `<td class="n num">${s.budget !== "" && s.budget != null ? usd(s.budget, 0) : "n/a"}</td><td class="n">${s.variance !== "" && s.variance != null ? `<span class="pill ${+s.variance > 0 ? "bad" : "good"}">${+s.variance > 0 ? "+" : ""}${usd(s.variance, 0)}</span>` : ""}</td>` : ""}</tr>` }).join("")}
  <tr><td><b>Total</b></td>${MONTHS.map(m => `<td class="n num"><b>${usd(tot(m), 0)}</b></td>`).join("")}${D.budgets_given ? "<td></td><td></td>" : ""}</tr>
  </tbody></table></div></section>
  <section class="card panel-card solid-read"><h2>Reconciliation ${info("recon")}</h2><div class="scroll"><table><thead><tr><th>View</th><th>Month</th><th class="n">Billed</th><th class="n">Expected</th><th class="n">Allocated</th><th class="n">Residual</th><th class="n">Cents placed by remainder</th><th>Exact</th></tr></thead><tbody>
  ${["unblended", "amortized"].flatMap(v => (D.recon[v] || []).map(r => `<tr><td>${esc(v)}</td><td>${esc(r.month)}</td><td class="n num">${usd(r.billed)}</td><td class="n num">${usd(r.expected)}</td><td class="n num">${usd(r.allocated)}</td><td class="n num">${usd(r.residual)}</td><td class="n num">${esc(r.remainder_cents)}</td><td><span class="pill ${r.exact_match ? "good" : "bad"}">${r.exact_match ? "yes" : "no"}</span></td></tr>`)).join("")}
  </tbody></table></div><p class="hint">Amortized "expected" is billed minus upfront fees plus the amortized share of those fees that falls in the month.</p></section>`;
}

function sharedView() {
  const fl = (D.flows[view] || []).filter(f => f.month === month);
  const pools = [...new Set(fl.map(f => f.pool))];
  return `<div class="head"><div><h1>Shared costs</h1><p class="sub">How each pool's ${esc(month)} balance was split. Pools are processed upstream first, so a pool that feeds another pool is emptied before the downstream split.</p></div>${controls()}</div>
  ${pools.length ? `<div class="grid2">${pools.map(p => { const rows = fl.filter(f => f.pool === p); const total = rows.reduce((a, f) => a + +f.amount, 0);
    return `<section class="card panel-card solid-read"><div class="row-head"><h2><code>${esc(p)}</code> ${info("shared")}</h2><span class="pill flat">${esc(rows[0].method)}, ${usd(total, 2)}</span></div>
    <table><thead><tr><th>To</th><th class="n">Share</th><th class="n">Amount</th></tr></thead><tbody>${rows.map(f => `<tr><td><code>${esc(f.target)}</code></td><td class="n num">${(+f.share_pct).toFixed(2)}%</td><td class="n num">${usd(f.amount)}</td></tr>`).join("")}</tbody></table>
    ${rows[0].note ? `<p class="why">${esc(rows[0].note)}</p>` : ""}</section>` }).join("")}</div>` : `<section class="card panel-card"><div class="empty">No shared-pool cost in ${esc(month)}.</div></section>`}
  ${D.notes.length ? `<section class="card panel-card solid-read"><h2>Notes</h2>${D.notes.map(n => `<div class="why">${esc(n)}</div>`).join("")}</section>` : ""}`;
}

function coverageView() {
  const byTeam = (D.coverage.team || []).filter(r => r.month === month && +r.cost > 0 && !r.team.startsWith("pool:")).sort((a, b) => +a.coverage_pct - +b.coverage_pct);
  const bySvc = (D.coverage.service || []).filter(r => r.month === month && +r.cost > 0).sort((a, b) => +b.cost - +a.cost);
  const trend = D.coverage.month || [];
  return `<div class="head"><div><h1>Tags and unallocated spend</h1><p class="sub">Coverage is the share of cost on lines with a valid <code>team</code> tag. Lines without one can still be allocated by account, naming or service rules; the ones nothing claims are unallocated.</p></div>${controls({noView: true})}</div>
  <div class="tiles">${trend.map(r => `<div class="card lift tile${r.month === month ? " solid" : ""}"><span class="lbl">Coverage ${esc(r.month)}</span><span class="big num">${pct(r.coverage_pct)}</span><span class="note">${usd(r.tagged, 0)} of ${usd(r.cost, 0)}</span></div>`).join("")}</div>
  <div class="grid2">
  <section class="card panel-card solid-read"><h2>By team ${info("cov")}</h2><table><thead><tr><th>Team</th><th class="n">Cost</th><th class="n">Coverage</th></tr></thead><tbody>${byTeam.map(r => `<tr><td><code>${esc(r.team)}</code></td><td class="n num">${usd(r.cost, 0)}</td><td class="n"><span class="pill ${+r.coverage_pct >= 90 ? "good" : +r.coverage_pct >= 70 ? "warn" : "bad"}">${pct(r.coverage_pct)}</span></td></tr>`).join("")}</tbody></table></section>
  <section class="card panel-card solid-read"><h2>By service</h2><table><thead><tr><th>Service</th><th class="n">Cost</th><th class="n">Coverage</th></tr></thead><tbody>${bySvc.map(r => `<tr><td>${esc(r.service)}</td><td class="n num">${usd(r.cost, 0)}</td><td class="n"><span class="pill ${+r.coverage_pct >= 90 ? "good" : +r.coverage_pct >= 70 ? "warn" : "bad"}">${pct(r.coverage_pct)}</span></td></tr>`).join("")}</tbody></table></section>
  </div>
  <section class="card panel-card solid-read"><h2>Top unallocated (all months) ${info("topk")}</h2>${D.top_unallocated.length ? `<div class="scroll"><table><thead><tr><th>Resource</th><th>Service</th><th>Why</th><th class="n">Cost</th><th class="n">Error bound</th></tr></thead><tbody>${D.top_unallocated.slice(0, 12).map(r => `<tr><td><code>${esc(r.resource)}</code><div class="why">${esc(r.account)}</div></td><td>${esc(r.service)}</td><td class="why">${esc(r.why)}</td><td class="n num">${usd(r.cost)}</td><td class="n num">${usd(r.error_bound)}</td></tr>`).join("")}</tbody></table></div>` : `<div class="empty">Every line was claimed by a rule.</div>`}</section>
  <section class="card panel-card solid-read"><h2>Top untagged (all months) ${info("topk")}</h2><div class="scroll"><table><thead><tr><th>Resource</th><th>Service</th><th>Allocated to</th><th class="n">Cost</th><th class="n">Lines</th></tr></thead><tbody>${D.top_untagged.slice(0, 12).map(r => `<tr><td><code>${esc(r.resource)}</code><div class="why">${esc(r.account)}</div></td><td>${esc(r.service)}</td><td><code>${esc(r.allocated_to)}</code></td><td class="n num">${usd(r.cost)}</td><td class="n num">${esc(r.lines)}</td></tr>`).join("")}</tbody></table></div></section>`;
}

function spark(a) {
  const s = a.series || [], w = 300, h = 54, pad = 3;
  const vals = s.map(v => v == null ? 0 : v), max = Math.max(1, ...vals);
  const n = Math.max(1, vals.length - 1);
  const x = i => pad + i / n * (w - 2 * pad), y = v => h - pad - v / max * (h - 2 * pad);
  const d = vals.map((v, i) => (i ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1)).join(" ");
  const k = Math.min(a.kind === "ramp" ? 7 : a.days, vals.length);
  const x0 = x(vals.length - k) - (k === 1 ? 3 : 0);
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Daily cost, last ${vals.length} days"><rect class="hl" x="${x0.toFixed(1)}" y="0" width="${(x(vals.length - 1) - x0 + 3).toFixed(1)}" height="${h}" rx="3"></rect><path class="l" d="${d}"></path><circle class="pt" cx="${x(vals.length - 1).toFixed(1)}" cy="${y(vals[vals.length - 1]).toFixed(1)}" r="3"></circle></svg>`;
}
let akind = "all";
function anomaliesView() {
  const list = D.anomalies.filter(a => akind === "all" || a.kind === akind);
  const kinds = ["all", "spike", "ramp", "new"];
  return `<div class="head"><div><h1>Cost anomalies</h1><p class="sub">Daily direct cost per team and service. A flag needs both a statistical signal and a dollar floor, so small noisy series stay quiet. ${info("anom")}</p></div>
    <div class="seg" role="group" aria-label="Kind">${kinds.map(k => `<button type="button" data-akind="${k}" aria-pressed="${k === akind}">${k} <span class="num">${k === "all" ? D.anomalies.length : D.anomalies.filter(a => a.kind === k).length}</span></button>`).join("")}</div></div>
  ${list.length ? `<div class="alist">${list.map(a => `<article class="card lift acard"><div style="display:flex;justify-content:space-between;gap:8px;align-items:center"><span class="pill ${a.kind === "spike" ? "bad" : "warn"}">${esc(a.kind)}</span><span class="note num">${esc(a.start)}${a.end !== a.start ? " to " + esc(a.end) : ""}</span></div>
    <div class="t"><code>${esc(a.team)}</code> ${esc(a.service)}</div>${spark(a)}
    <div class="why">${a.kind === "spike" ? `Peak ${usd(a.cost, 0)}/day vs ${usd(a.expected, 0)} median, z ${(+a.score).toFixed(1)}, ${usd(a.excess, 0)} extra over ${a.days} day(s).` : a.kind === "ramp" ? `Last 7 days ${usd(a.cost, 0)}/day vs ${usd(a.expected, 0)} before (x${(+a.score).toFixed(2)}), about ${usd(a.excess, 0)} more per week.` : `First seen at ${usd(a.cost, 0)}/day.`}</div></article>`).join("")}</div>` : `<section class="card panel-card"><div class="empty">No anomalies of this kind.</div></section>`}`;
}

function rulesView() {
  const total = D.rule_stats.reduce((a, r) => a + +r.cost, 0) || 1;
  return `<div class="head"><div><h1>Rules</h1><p class="sub">Evaluated top to bottom; the first rule that matches a line owns it. Cost here is unblended, as billed.</p></div></div>
  <section class="card panel-card solid-read"><div class="scroll"><table><thead><tr><th class="n">#</th><th>Rule</th><th>Type</th><th class="n">Lines</th><th class="n">Cost</th><th class="n">Share</th></tr></thead><tbody>
  ${D.rule_stats.map(r => `<tr><td class="n num">${esc(r.order)}</td><td>${esc(r.name)}</td><td><span class="pill ${r.type === "unallocated" ? "warn" : "flat"}">${esc(r.type)}</span></td><td class="n num">${(+r.lines).toLocaleString("en-US")}</td><td class="n num">${usd(r.cost, 0)}</td><td class="n num">${(+r.cost / total * 100).toFixed(1)}%</td></tr>`).join("")}
  </tbody></table></div><p class="hint">${(+D.invalid_tag_lines).toLocaleString("en-US")} lines carried a team tag that is not a known team (typos); they fell through to later rules.</p></section>
  <div class="grid2">
  <section class="card panel-card solid-read"><h2>Lint</h2>${D.lint.length ? D.lint.map(i => `<div style="margin-bottom:6px"><span class="pill ${i.level === "error" ? "bad" : "warn"}">${esc(i.level)}</span> <code>${esc(i.where)}</code><div class="why">${esc(i.message)}</div></div>`).join("") : `<div class="empty">No lint findings.</div>`}</section>
  <section class="card panel-card solid-read"><h2>Input</h2><p>${(+D.read.rows).toLocaleString("en-US")} rows, ${(+D.read.accepted).toLocaleString("en-US")} accepted, ${D.read.rejected} rejected.</p>${D.read.errors.slice(0, 8).map(e => `<div class="why">line ${esc(e.line)}: ${esc(e.error)}</div>`).join("")}</section>
  </div>`;
}

function amortView() {
  const u = D.showback.unblended.filter(r => r.month === month), a = D.showback.amortized.filter(r => r.month === month);
  const teams = [...new Set([...u, ...a].map(r => r.team))];
  const get = (rows, t) => rows.find(r => r.team === t) || {total: "0"};
  const sched = D.amortization.filter(r => r.month === month || r.month === "after window");
  return `<div class="head"><div><h1>Unblended vs amortized</h1><p class="sub">Upfront commitment fees land on the purchase day in the unblended view. The amortized view spreads them evenly by day across the term and gives each month its share. ${info("views")}</p></div>${controls({noView: true})}</div>
  <div class="grid2">
  <section class="card panel-card solid-read"><h2>${esc(month)} by team</h2><table><thead><tr><th>Team</th><th class="n">Unblended</th><th class="n">Amortized</th><th class="n">Difference</th></tr></thead><tbody>
  ${teams.map(t => { const x = +get(u, t).total, y = +get(a, t).total; return `<tr><td><code>${esc(t)}</code></td><td class="n num">${usd(x, 0)}</td><td class="n num">${usd(y, 0)}</td><td class="n num">${y - x > 0 ? "+" : ""}${usd(y - x, 0)}</td></tr>` }).join("")}
  </tbody></table></section>
  <section class="card panel-card solid-read"><h2>Commitment schedule</h2>${sched.length ? `<table><thead><tr><th>Commitment</th><th>Month</th><th class="n">Days</th><th class="n">Amount</th></tr></thead><tbody>${sched.map(r => `<tr><td><code>${esc(r.commitment)}</code><div class="why">fee ${usd(r.fee, 0)}, ${esc(r.term_months)} months from ${esc(r.purchased)}</div></td><td>${esc(r.month)}<div class="why">${esc(r.assigned_to)}</div></td><td class="n num">${r.days == null ? "" : esc(r.days)}</td><td class="n num">${usd(r.amount)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">No upfront fees in this file.</div>`}</section>
  </div>`;
}

const SEL = "[data-tip],[data-r]";
const stage = document.getElementById("stage"), tip = document.getElementById("tip");
let tipFor = null;
function tipHTML(el) {
  if (el.dataset.tip) return TIPS[el.dataset.tip] || "";
  if (el.dataset.r) return teamTip(ROWS[+el.dataset.r]);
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
  const b = e.target.closest("[data-month],[data-cview],[data-akind]");
  if (b) {
    if (b.dataset.month) month = b.dataset.month;
    if (b.dataset.cview) view = b.dataset.cview;
    if (b.dataset.akind) akind = b.dataset.akind;
    show(current, true); return;
  }
  const el = e.target.closest(SEL);
  if (el) { el === tipFor && e.pointerType !== "mouse" ? hideTip() : showTip(el) } else hideTip();
});
document.addEventListener("focusin", e => { const el = e.target.closest(SEL); if (el && e.target === el) showTip(el) });
document.addEventListener("focusout", hideTip);
document.addEventListener("keydown", e => { if (e.key === "Escape") hideTip() });
addEventListener("scroll", hideTip, {passive: true});
addEventListener("resize", hideTip);

const VIEWS = {overview, showback: showbackView, shared: sharedView, coverage: coverageView, anomalies: anomaliesView, amortization: amortView, rules: rulesView};
const LABELS = {overview: "Overview", showback: "Showback", shared: "Shared", coverage: "Coverage", anomalies: "Anomalies", amortization: "Amortized", rules: "Rules"};
const dock = document.getElementById("dock");
dock.innerHTML = Object.keys(VIEWS).map(v => `<button type="button" data-view="${v}">${LABELS[v]}</button>`).join("");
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

const allBilled = Object.values(D.billed).reduce((a, x) => a + +x, 0);
document.getElementById("midtext").textContent = `${MONTHS.length} month(s), ${usd(allBilled, 0)} billed, ${D.anomalies.length} anomaly flag(s)`;
document.getElementById("srcchip").textContent = `${(+D.read.accepted).toLocaleString("en-US")} lines`;
const root = document.documentElement;
const qs = new URLSearchParams(location.search);
if (qs.get("theme") === "dark" || qs.get("theme") === "light") root.dataset.theme = qs.get("theme");
if (qs.get("month") && MONTHS.includes(qs.get("month"))) month = qs.get("month");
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
    # Escaping "<" keeps "</script>" and "<!--" inside string values from ending the data block early.
    data = json.dumps(payload, default=str).replace("<", "\\u003c")
    title = str(payload.get("title", "Cost allocation")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    before, after = _PAGE.split("__DATA__")
    return before.replace("__TITLE__", title) + data + after
