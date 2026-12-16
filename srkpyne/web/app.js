/* SRK Pyne Trading dashboard — plain JS, no build step, works offline in the Windows app and Android WebView. */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const API = (localStorage.getItem("srk_api") || "").replace(/\/$/, "");   // empty = same origin
const store = { get pin() { return localStorage.getItem("srk_pin") || ""; }, set pin(v) { localStorage.setItem("srk_pin", v); } };

(() => {   // Android app hands over the PIN in the URL hash once
  const m = location.hash.match(/pin=([^&]*)/);
  if (m) { localStorage.setItem("srk_pin", decodeURIComponent(m[1])); history.replaceState(null, "", location.pathname); }
})();
const pfOf = s => (!s.gross_loss && (s.gross_profit || 0) > 0) ? Infinity : (s.profit_factor || 0);
const pfTxt = s => pfOf(s) === Infinity ? "∞ (no losses)" : fmt(s.profit_factor);
const S = { meta: null, lib: [], strat: null, run: null, scanJob: null, scanTimer: null };
const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const fmt = (v, d = 2) => v == null || Number.isNaN(v) ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: d, minimumFractionDigits: d });
const rs = v => v == null ? "—" : (v < 0 ? "-₹" : "₹") + inr.format(Math.abs(v));
const cls = v => v > 0 ? "pos" : v < 0 ? "neg" : "";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (store.pin) headers["x-srk-pin"] = store.pin;
  if (opts.json !== undefined) { headers["content-type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
  const r = await fetch(API + path, { ...opts, headers });
  if (r.status === 401) { await askPin(); return api(path, opts); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}
function askPin() {
  return new Promise(res => {
    const d = $("#pinDlg"); d.showModal(); $("#pinIn").value = store.pin; $("#pinIn").focus();
    d.onclose = () => { store.pin = $("#pinIn").value.trim(); res(); };
  });
}
function msg(el, text, kind = "") { el.textContent = text; el.className = "msg " + kind; }

/* ---------------- tabs ---------------- */
function showTab(name) {
  $$("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === name));
  $$(".tab").forEach(t => t.classList.toggle("on", t.id === name));
  if (name === "data") loadData();
  if (name === "history") loadHistory();
  if (name === "signals") { loadLists(); loadWatchlist().then(() => { $("#sgSym").value = S.wl.symbol; $("#sgTf").value = S.wl.tf; }); if (!S.sigLoaded) runSignals(); }
  if (name === "lists") loadLists();
  window.scrollTo({ top: 0 });
}
$("#tabs").onclick = e => { if (e.target.dataset.tab) showTab(e.target.dataset.tab); };

/* ---------------- boot ---------------- */
async function boot() {
  try {
    const p = await api("/api/ping");
    $("#conn").textContent = "● connected"; $("#conn").className = "conn ok";
    if (!p.strategies_ready) msg($("#btMsg"), "Strategy files are missing — run setup (see README).", "err");
  } catch (e) {
    $("#conn").textContent = "● offline"; $("#conn").className = "conn bad"; return;
  }
  S.meta = await api("/api/meta");
  const tfOpts = S.meta.timeframes.map(t => `<option value="${t.tf}" ${t.tf === "1D" ? "selected" : ""}>${t.label}</option>`).join("");
  ["#btTf", "#scTf", "#dTf", "#uTf", "#sgTf"].forEach(s => $(s).innerHTML = tfOpts);
  $("#nStrat").textContent = S.meta.strategies;
  loadLists(); loadWatchlist().then(() => { $("#sgSym").value = S.wl.symbol; $("#sgTf").value = S.wl.tf; });
  $("#tagSel").innerHTML += S.meta.tags.map(t => `<option>${esc(t)}</option>`).join("");
  const syms = await api("/api/symbols");
  $("#symList").innerHTML = syms.map(s => `<option value="${esc(s.symbol)}">${esc(s.name)}</option>`).join("");
  $("#quick").innerHTML = syms.filter(s => s.kind === "index").map(s => `<button class="ghost" data-s="${esc(s.symbol)}">${esc(s.symbol)}</button>`).join("");
  loadLib();
  const last = localStorage.getItem("srk_last_strat");
  if (last) pickStrategy(last, false).catch(() => {});
}
$("#conn").onclick = () => {
  if (window.SRKAndroid) return window.SRKAndroid.changeServer();
  const u = prompt("Server address (leave empty when this page is served by SRK Pyne Trading itself).\nExample: http://192.168.1.20:8765", API);
  if (u !== null) { localStorage.setItem("srk_api", u.trim()); location.reload(); }
};

/* ---------------- library ---------------- */
let libTimer;
["#q", "#tagSel", "#gradeSel", "#singleTf"].forEach(s => $(s).addEventListener("input", () => { clearTimeout(libTimer); libTimer = setTimeout(loadLib, 200); }));
function libQuery() {
  return `q=${encodeURIComponent($("#q").value)}&tag=${encodeURIComponent($("#tagSel").value)}&grade=${$("#gradeSel").value}&single_tf_only=${$("#singleTf").checked}`;
}
async function loadLib() {
  S.lib = await api("/api/strategies?" + libQuery());
  $("#libCount").textContent = `${S.lib.length} strategies`;
  $("#libList").innerHTML = S.lib.slice(0, 300).map(s => `
    <div class="card" data-id="${s.id}">
      <b>${esc(s.title)}</b>
      <div class="chips">
        <span class="chip ${s.grade === "bit-exact" ? "g" : "v"}">${s.grade}</span>
        ${s.needs_security ? '<span class="chip w">multi-timeframe</span>' : ""}
        ${s.tags.map(t => `<span class="chip">${esc(t)}</span>`).join("")}
        <span class="chip">${s.n_inputs} inputs</span>
      </div>
    </div>`).join("") + (S.lib.length > 300 ? `<p class="muted">Showing 300 — refine the search.</p>` : "");
}
$("#libList").onclick = e => { const c = e.target.closest(".card"); if (c) pickStrategy(c.dataset.id); };

/* ---------------- backtest form ---------------- */
async function pickStrategy(id, go = true) {
  const s = await api("/api/strategies/" + encodeURIComponent(id));
  S.strat = s; localStorage.setItem("srk_last_strat", id);
  $("#btTitle").textContent = s.title;
  const st = s.settings || {};
  $("#btSub").innerHTML = `<span class="chip ${s.grade === "bit-exact" ? "g" : "v"}">${s.grade}</span> ` +
    (s.needs_security ? '<span class="chip w">uses other timeframes — may fail on single data</span> ' : "") +
    `<span class="muted">default size: ${esc(String(st.default_qty_type || "fixed").replace("strategy.", "").replace(/_/g, " "))} ${esc(st.default_qty_value ?? 1)}</span>`;
  $("#tvLink").href = s.tv_url; $("#tvLink").classList.toggle("hidden", !s.tv_url);
  $("#srcBtn").classList.remove("hidden");
  $("#starBtn").classList.remove("hidden"); updateStar();
  renderInputs(s.inputs);
  $("#runBt").disabled = false;
  if (go) showTab("backtest");
}
function renderInputs(inputs) {
  const edit = inputs.filter(i => i.editable);
  $("#nInputs").textContent = `(${edit.length})`;
  let lastGrp = null, html = "";
  for (const i of edit) {
    if (i.group && i.group !== lastGrp) { html += `<div class="grp">${esc(i.group)}</div>`; lastGrp = i.group; }
    const id = "in_" + i.name, t = esc(i.title || i.name), tip = i.tooltip ? ` title="${esc(i.tooltip)}"` : "";
    if (i.type === "bool") html += `<label class="chk"${tip}><input type="checkbox" id="${id}" data-n="${i.name}" data-t="bool" ${i.default ? "checked" : ""}> ${t}</label>`;
    else if (i.options) html += `<label${tip}>${t}<select id="${id}" data-n="${i.name}" data-t="${i.type}">${i.options.map(o => `<option ${String(o) === String(i.default) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select></label>`;
    else if (i.type === "int" || i.type === "float") html += `<label${tip}>${t}<input type="number" id="${id}" data-n="${i.name}" data-t="${i.type}" value="${i.default ?? ""}" ${i.step ? `step="${i.step}"` : (i.type === "float" ? 'step="any"' : "")} ${i.minval != null ? `min="${i.minval}"` : ""} ${i.maxval != null ? `max="${i.maxval}"` : ""}></label>`;
    else html += `<label${tip}>${t}<input id="${id}" data-n="${i.name}" data-t="${i.type}" value="${esc(i.default ?? "")}"></label>`;
  }
  $("#inputs").innerHTML = html || '<p class="muted">This strategy has no editable inputs.</p>';
}
$("#resetInputs").onclick = () => S.strat && renderInputs(S.strat.inputs);
function changedInputs() {
  const out = {};
  for (const el of $$("#inputs [data-n]")) {
    const def = S.strat.inputs.find(i => i.name === el.dataset.n);
    let v = el.dataset.t === "bool" ? el.checked : el.value;
    if (el.dataset.t === "int") v = parseInt(v, 10); else if (el.dataset.t === "float") v = parseFloat(v);
    if (v !== "" && !Number.isNaN(v) && String(v) !== String(def.default)) out[el.dataset.n] = v;
  }
  return out;
}
function settingsFrom(cap, qt, qv, comm) {
  const s = { initial_capital: +$(cap).value || 100000, commission_type: "percent", commission_value: +$(comm).value || 0 };
  if ($(qt).value) { s.default_qty_type = $(qt).value; if ($(qv).value) s.default_qty_value = +$(qv).value; }
  return s;
}
$("#runBt").onclick = async () => {
  if (!S.strat) return;
  const b = $("#runBt"); b.disabled = true; b.textContent = "⏳ Running…";
  msg($("#btMsg"), "Running backtest (downloads candles first if needed)…");
  try {
    const r = await api("/api/backtest", { method: "POST", json: {
      strategy: S.strat.id, symbol: $("#btSym").value.trim().toUpperCase(), tf: $("#btTf").value,
      inputs: changedInputs(), settings: settingsFrom("#btCap", "#btQtyType", "#btQty", "#btComm") } });
    showResult(r);
    msg($("#btMsg"), r.ok ? `Done in ${r.seconds}s` : `Failed: ${r.error}`, r.ok ? "ok" : "err");
  } catch (e) { msg($("#btMsg"), e.message, "err"); }
  b.disabled = false; b.textContent = "▶ Run backtest";
};

/* ---------------- results ---------------- */
async function showResult(r) {
  S.run = r;
  const s = r.summary || {};
  if (!r.ok) { $("#kpis").innerHTML = `<p class="msg err">${esc(r.error)}</p>`; $("#chartsBox").classList.add("hidden"); $("#tradesBox").classList.add("hidden"); return; }
  const k = (label, val, c = "", sub = "") => `<div class="kpi"><span>${label}</span><b class="${c}">${val}</b>${sub ? `<small>${sub}</small>` : ""}</div>`;
  $("#kpis").innerHTML =
    k("Net profit", rs(s.net_profit), cls(s.net_profit), fmt(s.net_profit_pct) + "%") +
    k("Win rate", fmt(s.win_rate, 1) + "%", "", `${fmt(s.total_trades, 0)} trades`) +
    k("Profit factor", pfTxt(s), pfOf(s) >= 1 ? "pos" : "neg") +
    k("Max drawdown", rs(s.max_drawdown), "neg", fmt(s.max_drawdown_pct) + "%") +
    k("Buy & hold", fmt(s.buy_hold_pct) + "%", cls(s.buy_hold_pct), `${r.symbol} ${r.tf}`) +
    k("Avg trade", rs(s.avg_trade), cls(s.avg_trade), `win ${rs(s.avg_win)} / loss ${rs(s.avg_loss)}`) +
    k("Long P&L", rs(s.long_net), cls(s.long_net)) + k("Short P&L", rs(s.short_net), cls(s.short_net)) +
    k("Sharpe / Sortino", `${fmt(s.sharpe)} / ${fmt(s.sortino)}`, "", `brokerage ${rs(s.commission)}`);
  $("#chartsBox").classList.remove("hidden"); $("#tradesBox").classList.remove("hidden");
  $("#nTrades").textContent = `(${r.trades.length})`;
  $("#tradesTbl").innerHTML = `<tr><th>#</th><th class="l">Side</th><th class="l">Entry (IST)</th><th>Entry ₹</th><th class="l">Exit (IST)</th><th>Exit ₹</th><th>Qty</th><th>P&amp;L ₹</th><th>P&amp;L %</th><th>Cum ₹</th></tr>` +
    r.trades.slice().reverse().map(t => `<tr><td>${t.n}</td><td class="l ${t.dir === "long" ? "pos" : "neg"}">${t.dir}</td><td class="l">${(t.entry_time || "").slice(0, 16).replace("T", " ")}</td><td>${fmt(t.entry_price)}</td><td class="l">${t.open ? '<span class="chip w">still open</span>' : (t.exit_time || "").slice(0, 16).replace("T", " ")}</td><td>${fmt(t.exit_price)}</td><td>${fmt(t.qty, 2)}</td><td class="${cls(t.profit)}">${fmt(t.profit)}</td><td class="${cls(t.profit_pct)}">${fmt(t.profit_pct)}</td><td class="${cls(t.cum_profit)}">${t.open ? "—" : fmt(t.cum_profit)}</td></tr>`).join("");
  try { S.candles = await api(`/api/data/${encodeURIComponent(r.symbol)}/${r.tf}/candles?n=100000`); } catch { S.candles = []; }
  drawCharts();
}
function setupCanvas(c) {
  const dpr = window.devicePixelRatio || 1, w = c.clientWidth, h = +c.getAttribute("height");
  c.width = w * dpr; c.height = h * dpr; c.style.height = h + "px";
  const x = c.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h);
  x.font = "12px system-ui"; return [x, w, h];
}
function axes(x, w, h, lo, hi, pad, fmtY) {
  x.strokeStyle = "#22304b"; x.fillStyle = "#93a3c0"; x.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = pad.t + (h - pad.t - pad.b) * i / 4, v = hi - (hi - lo) * i / 4;
    x.beginPath(); x.moveTo(pad.l, y); x.lineTo(w - pad.r, y); x.stroke(); x.fillText(fmtY(v), 6, y + 4);
  }
}
function drawCharts() {
  const r = S.run; if (!r || !r.ok) return;
  const toMs = s => new Date(s.replace(/([+-]\d\d)(\d\d)$/, "$1:$2")).getTime();
  // price
  const [x, w, h] = setupCanvas($("#priceChart")), pad = { l: 70, r: 12, t: 12, b: 24 };
  let cs = S.candles || [];
  const firstTrade = r.trades.length ? toMs(r.trades[0].entry_time) : null;
  if (cs.length) {
    const t0 = cs[0][0] * 1000, t1 = cs[cs.length - 1][0] * 1000;
    let lo = Infinity, hi = -Infinity; cs.forEach(c => { lo = Math.min(lo, c[3]); hi = Math.max(hi, c[2]); });
    const X = t => pad.l + (w - pad.l - pad.r) * (t - t0) / Math.max(1, t1 - t0), Y = v => pad.t + (h - pad.t - pad.b) * (hi - v) / Math.max(1e-9, hi - lo);
    axes(x, w, h, lo, hi, pad, v => inr.format(v));
    const step = Math.max(1, Math.floor(cs.length / (w - pad.l - pad.r)));
    x.strokeStyle = "#60a5fa"; x.lineWidth = 1.5; x.beginPath();
    cs.forEach((c, i) => { if (i % step) return; const px = X(c[0] * 1000), py = Y(c[4]); i ? x.lineTo(px, py) : x.moveTo(px, py); }); x.stroke();
    for (const t of r.trades) {
      const mk = (time, price, col, up) => { const px = X(toMs(time)), py = Y(price); x.fillStyle = col; x.beginPath();
        if (up) { x.moveTo(px, py + 2); x.lineTo(px - 5, py + 10); x.lineTo(px + 5, py + 10); } else { x.moveTo(px, py - 2); x.lineTo(px - 5, py - 10); x.lineTo(px + 5, py - 10); } x.fill(); };
      if (t.entry_time) mk(t.entry_time, t.entry_price, t.dir === "long" ? "#22c55e" : "#ef4444", t.dir === "long");
      if (t.exit_time && !t.open) { const px = X(toMs(t.exit_time)), py = Y(t.exit_price); x.fillStyle = "#f5b301"; x.beginPath(); x.arc(px, py, 3.2, 0, 7); x.fill(); }
    }
    x.fillStyle = "#93a3c0"; x.fillText(new Date(t0).toLocaleDateString("en-IN"), pad.l, h - 6);
    const end = new Date(t1).toLocaleDateString("en-IN"); x.fillText(end, w - pad.r - x.measureText(end).width, h - 6);
  }
  // equity
  const [e, ew, eh] = setupCanvas($("#eqChart")), ep = { l: 70, r: 12, t: 12, b: 24 };
  let run = 0;
  const pts = [[firstTrade || 0, 0], ...r.trades.filter(t => t.exit_time && !t.open).map(t => [toMs(t.exit_time), t.profit || 0])
    .sort((a, b) => a[0] - b[0]).map(([tm, p]) => [tm, run += p])];
  if (pts.length > 1) {
    let lo = Math.min(0, ...pts.map(p => p[1])), hi = Math.max(0, ...pts.map(p => p[1]));
    const t0 = pts[0][0], t1 = pts[pts.length - 1][0];
    const X = t => ep.l + (ew - ep.l - ep.r) * (t - t0) / Math.max(1, t1 - t0), Y = v => ep.t + (eh - ep.t - ep.b) * (hi - v) / Math.max(1e-9, hi - lo);
    axes(e, ew, eh, lo, hi, ep, v => rs(v));
    e.strokeStyle = "#ffffff33"; e.beginPath(); e.moveTo(ep.l, Y(0)); e.lineTo(ew - ep.r, Y(0)); e.stroke();
    const g = e.createLinearGradient(0, ep.t, 0, eh - ep.b); g.addColorStop(0, "#f5b30155"); g.addColorStop(1, "#f5b30100");
    e.beginPath(); pts.forEach((p, i) => i ? e.lineTo(X(p[0]), Y(p[1])) : e.moveTo(X(p[0]), Y(p[1])));
    e.strokeStyle = "#f5b301"; e.lineWidth = 2; e.stroke();
    e.lineTo(X(t1), Y(0)); e.lineTo(X(t0), Y(0)); e.fillStyle = g; e.fill();
  } else { e.fillStyle = "#93a3c0"; e.fillText("No closed trades", 20, 30); }
}
window.addEventListener("resize", () => { clearTimeout(window._rz); window._rz = setTimeout(drawCharts, 150); });

/* ---------------- code viewer ---------------- */
let src = null;
$("#srcBtn").onclick = async () => { src = await api(`/api/strategies/${S.strat.id}/pine`); $("#srcPre").textContent = src.pine || src.python; $("#srcDlg").showModal(); };
$("#srcDlg").onclick = e => { if (e.target.dataset.src) $("#srcPre").textContent = src[e.target.dataset.src] || "(not available)"; };
$("#srcClose").onclick = () => $("#srcDlg").close();

/* ---------------- scanner ---------------- */
$("#scRun").onclick = async () => {
  msg($("#scMsg"), "Starting… (downloads candles first if needed)");
  try {
    const job = await api("/api/scan", { method: "POST", json: {
      symbol: $("#scSym").value.trim().toUpperCase(), tf: $("#scTf").value, min_trades: +$("#scMin").value || 0,
      strategies: $("#scWhich").value === "filtered" ? S.lib.map(s => s.id) : null,
      settings: settingsFrom("#scCap", "#scQtyType", "#scQty", "#scComm") } });
    S.scanJob = job.id; $("#scCancel").classList.remove("hidden"); $("#scProg").classList.remove("hidden"); pollScan();
  } catch (e) { msg($("#scMsg"), e.message, "err"); }
};
$("#scCancel").onclick = () => S.scanJob && api(`/api/scan/${S.scanJob}/cancel`, { method: "POST" });
$("#scSave").onclick = async () => {
  const pass = S.scanRanked.filter(r => !r.suspicious && pfOf(r.summary) >= 1.3 && (r.summary.max_drawdown_pct || 99) <= 20 && (r.summary.total_trades || 0) >= 30).length;
  const tfl = { "5": "5m", "15": "15m", "60": "1h", "1D": "1D", "1W": "1W" }[S.scanMeta.tf] || S.scanMeta.tf;
  const r = await ask({ title: "Save best strategies", text: "Suspicious results (impossible drawdown, grid/repainting signs) are never saved.",
    choices: [{ label: `All that pass the filter (${pass})`, mode: "passing", selected: pass > 0 }, { label: "Top 10 by current ranking", mode: "top" }],
    input: `${S.scanMeta.symbol} ${tfl} best · ${new Date().toLocaleDateString("en-IN", { day: "2-digit", month: "short" })}`, ok: "Save as new list" });
  if (!r) return;
  try {
    const out = await api(`/api/scan/${S.scanJob}/save`, { method: "POST", json: { mode: r.choice.mode, top: 10, name: r.value } });
    msg($("#scMsg"), `💾 Saved ${out.saved} strategies to a new list (${out.skipped_suspicious} suspicious skipped). See 📁 Lists.`, "ok"); loadLists();
  } catch (e) { msg($("#scMsg"), e.message, "err"); }
};
$("#scBy").onchange = () => S.scanJob && pollScan(true);
async function pollScan(once = false) {
  clearTimeout(S.scanTimer);
  const j = await api(`/api/scan/${S.scanJob}?by=${$("#scBy").value}`);
  const pct = j.total ? Math.round(100 * j.done / j.total) : 0;
  $("#scProg div").style.width = pct + "%"; $("#scProg span").textContent = `${j.done} / ${j.total} strategies · ${j.elapsed}s`;
  msg($("#scMsg"), `${j.symbol} ${j.tf}: ${j.ranked.length} ranked · ${j.too_few_trades} with too few trades · ${j.failed} could not run`, j.status === "done" ? "ok" : "");
  $("#scTbl").innerHTML = `<tr><th>#</th><th class="l">Strategy</th><th>Net %</th><th>Max DD %</th><th>Ret÷DD</th><th>Win %</th><th>PF</th><th>Trades</th><th>B&amp;H %</th></tr>` +
    j.ranked.map((r, i) => { const s = r.summary; return `<tr class="click" data-id="${r.strategy}"><td>${i + 1}</td><td class="l">${esc(r.title).slice(0, 60)}</td><td class="${cls(s.net_profit_pct)}">${fmt(s.net_profit_pct)}</td><td class="neg">${fmt(s.max_drawdown_pct)}</td><td>${fmt((s.net_profit_pct || 0) / Math.max(s.max_drawdown_pct || .1, .1))}</td><td>${fmt(s.win_rate, 1)}</td><td>${pfTxt(s)}</td><td>${fmt(s.total_trades, 0)}</td><td>${fmt(s.buy_hold_pct)}</td></tr>`; }).join("");
  S.scanRanked = j.ranked; S.scanMeta = { symbol: j.symbol, tf: j.tf };
  $("#scSave").classList.toggle("hidden", j.status === "running" || !j.ranked.length);
  $("#scCards").innerHTML = j.ranked.map((r, i) => { const s = r.summary, rdd = (s.net_profit_pct || 0) / Math.max(s.max_drawdown_pct || .1, .1);
    const good = !r.suspicious && pfOf(s) >= 1.3 && (s.max_drawdown_pct || 99) <= 20 && (s.total_trades || 0) >= 30;
    return `<div class="scCard ${good ? "good" : ""} ${r.suspicious ? "sus" : ""}" data-id="${r.strategy}">
      <div class="scTop"><span class="rank">#${i + 1}</span><b>${esc(r.title)}</b>${good ? '<span class="chip g">passes filter</span>' : ""}${r.suspicious ? `<span class="chip bad">⚠ suspicious: ${esc(r.suspicious)}</span>` : ""}</div>
      <div class="scGrid">
        <div><span>Net</span><b class="${cls(s.net_profit_pct)}">${fmt(s.net_profit_pct, 1)}%</b></div>
        <div><span>Max DD</span><b class="${(s.max_drawdown_pct || 0) <= 20 ? "pos" : "neg"}">${fmt(s.max_drawdown_pct, 1)}%</b></div>
        <div><span>Ret ÷ DD</span><b>${fmt(rdd, 2)}</b></div>
        <div><span>Win rate</span><b>${fmt(s.win_rate, 1)}%</b></div>
        <div><span>Profit factor</span><b class="${pfOf(s) >= 1.3 ? "pos" : ""}">${pfTxt(s)}</b></div>
        <div><span>Trades</span><b>${fmt(s.total_trades, 0)}</b></div>
      </div>
      <div class="scFoot">Buy &amp; hold ${fmt(s.buy_hold_pct, 1)}% · ${r.grade || ""} · tap to open backtest<button class="starMini" data-save="${r.strategy}" data-i="${i}">💾 Save</button></div>
    </div>`; }).join("");
  if (j.status === "running" && !once) S.scanTimer = setTimeout(pollScan, 2000);
  else if (j.status !== "running") $("#scCancel").classList.add("hidden");
}
$("#scCards").onclick = async e => {
  const sv = e.target.dataset.save;
  if (sv) { e.stopPropagation(); const r = S.scanRanked[+e.target.dataset.i];
    if (await saveToList(sv, r && r.summary, S.scanMeta.symbol, S.scanMeta.tf)) e.target.textContent = "✔ Saved"; return; }
  const c = e.target.closest(".scCard"); if (c) openScanRow(c.dataset.id);
};
$("#scTbl").onclick = e => { const tr = e.target.closest("tr.click"); if (tr) openScanRow(tr.dataset.id); };
async function openScanRow(id) {
  const tr = { dataset: { id } };
  await pickStrategy(tr.dataset.id); $("#btSym").value = $("#scSym").value; $("#btTf").value = $("#scTf").value;
  $("#btCap").value = $("#scCap").value; $("#btQtyType").value = $("#scQtyType").value; $("#btQty").value = $("#scQty").value; $("#btComm").value = $("#scComm").value;
  $("#runBt").click();
};

/* ---------------- data ---------------- */
async function fetchData(sym, tf) {
  msg($("#dMsg"), `Downloading ${sym} ${tf}…`);
  try { const d = await api("/api/data/fetch", { method: "POST", json: { symbol: sym, tf } }); msg($("#dMsg"), `${d.symbol} ${d.tf}: ${d.bars} candles (${d.from} → ${d.to})`, "ok"); loadData(); }
  catch (e) { msg($("#dMsg"), e.message, "err"); }
}
$("#dFetch").onclick = () => fetchData($("#dSym").value.trim().toUpperCase(), $("#dTf").value);
$("#quick").onclick = e => { if (e.target.dataset.s) fetchData(e.target.dataset.s, $("#dTf").value); };
$("#uGo").onclick = async () => {
  const f = $("#uFile").files[0], sym = $("#uSym").value.trim().toUpperCase();
  if (!f || !sym) return msg($("#uMsg"), "Choose a file and give it a symbol name.", "err");
  const fd = new FormData(); fd.append("symbol", sym); fd.append("tf", $("#uTf").value); fd.append("file", f);
  try { const d = await api("/api/data/upload", { method: "POST", body: fd }); msg($("#uMsg"), `Saved ${d.bars} candles for ${d.symbol}`, "ok"); loadData(); }
  catch (e) { msg($("#uMsg"), e.message, "err"); }
};
async function loadData() {
  if (!API) api("/api/lan").then(l => { if (l.enabled) { $("#phoneBox").classList.remove("hidden"); $("#lanUrl").textContent = l.url; $("#lanPin").textContent = l.pin || "(none)"; } }).catch(() => {});
  const d = await api("/api/data");
  $("#dataTbl").innerHTML = `<tr><th class="l">Symbol</th><th class="l">TF</th><th>Candles</th><th class="l">From</th><th class="l">To</th><th>Last close</th><th class="l">Updated</th><th></th></tr>` +
    (d.map(r => `<tr><td class="l"><b>${esc(r.symbol)}</b></td><td class="l">${r.tf}</td><td>${inr.format(r.bars)}</td><td class="l">${r.from}</td><td class="l">${r.to}</td><td>${fmt(r.last_close)}</td><td class="l">${r.updated}</td><td><button class="ghost" data-re="${esc(r.symbol)}|${r.tf}">Refresh</button></td></tr>`).join("") || `<tr><td class="l muted" colspan="8">Nothing yet — download a symbol above.</td></tr>`);
}
$("#dataTbl").onclick = e => { const v = e.target.dataset.re; if (v) { const [s, t] = v.split("|"); fetchData(s, t); } };

/* ---------------- history ---------------- */
async function loadHistory() {
  const h = await api("/api/runs");
  $("#histTbl").innerHTML = `<tr><th class="l">When</th><th class="l">Strategy</th><th class="l">Symbol</th><th>Net %</th><th>Win %</th><th>Trades</th><th>Max DD %</th></tr>` +
    (h.map(r => { const s = r.summary || {}; const when = r.id.slice(0, 13).replace(/(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)/, "$3/$2 $4:$5");
      return `<tr class="click" data-run="${r.id}"><td class="l">${when}</td><td class="l">${esc(r.strategy.replace(/^strategy_/, "").replace(/_[A-Za-z0-9]{8}$/, "").replace(/_/g, " ")).slice(0, 50)}</td><td class="l">${esc(r.symbol)} ${r.tf}</td>${r.ok ? `<td class="${cls(s.net_profit_pct)}">${fmt(s.net_profit_pct)}</td><td>${fmt(s.win_rate, 1)}</td><td>${fmt(s.total_trades, 0)}</td><td>${fmt(s.max_drawdown_pct)}</td>` : `<td colspan="4" class="neg">${esc((r.error || "").slice(0, 60))}</td>`}</tr>`; }).join("") || `<tr><td class="l muted" colspan="7">No backtests yet.</td></tr>`);
}
$("#histTbl").onclick = async e => {
  const tr = e.target.closest("tr.click"); if (!tr) return;
  const r = await api("/api/runs/" + tr.dataset.run);
  await pickStrategy(r.strategy); $("#btSym").value = r.symbol; $("#btTf").value = r.tf; showResult(r);
};

/* ---------------- dialogs ---------------- */
function ask({ title, text = "", choices = null, input = null, ok = "OK" }) {
  return new Promise(res => {
    const d = $("#askDlg"); let picked = choices && choices.length ? choices.find(c => c.selected) || choices[0] : null;
    $("#askTitle").textContent = title; $("#askText").textContent = text; $("#askOk").textContent = ok;
    $("#askChoices").innerHTML = (choices || []).map((c, i) => `<button data-i="${i}" class="${c === picked ? "sel" : ""}">${esc(c.label)}</button>`).join("");
    $("#askChoices").onclick = e => { const i = e.target.dataset.i; if (i == null) return; picked = choices[+i];
      $$("#askChoices button").forEach(x => x.classList.toggle("sel", x.dataset.i === i)); if (picked.input === false) $("#askInput").classList.add("hidden"); else if (input !== null) $("#askInput").classList.remove("hidden"); };
    $("#askInput").classList.toggle("hidden", input === null || (picked && picked.input === false)); $("#askInput").value = input || "";
    const done = v => { d.close(); res(v); };
    $("#askOk").onclick = () => done({ choice: picked, value: $("#askInput").value.trim() });
    $("#askCancel").onclick = () => done(null);
    d.showModal();
  });
}

/* ---------------- my lists ---------------- */
S.lists = { lists: [], signal_list: null };
async function loadLists() {
  try { S.lists = await api("/api/lists"); } catch { return; }
  renderLists(); fillListPicker();
}
const tfName = tf => ({ "5": "5 min", "15": "15 min", "60": "1 hour", "1D": "1 day", "1W": "1 week" }[tf] || tf);
function renderLists() {
  $("#listsBox").innerHTML = S.lists.lists.map(l => `
    <div class="listCard ${l.id === S.lists.signal_list ? "sig" : ""}">
      <div class="listHead"><b>${esc(l.name)}</b><span class="chip">${l.count} strategies · ${esc(l.symbol || "")} ${tfName(l.tf)}</span></div>
      ${l.id === S.lists.signal_list ? '<div class="chip g" style="display:inline-block;margin-top:6px">🔔 used for Signals</div>' : ""}
      <div class="listTools">
        ${l.id === S.lists.signal_list ? "" : `<button class="ghost" data-act="sig" data-l="${l.id}">🔔 Use for signals</button>`}
        <button class="ghost" data-act="ren" data-l="${l.id}">✏ Rename</button>
        <button class="ghost" data-act="del" data-l="${l.id}">🗑 Delete</button>
      </div>
      ${l.items.map(it => { const st = it.stats; return `<div class="liItem"><div><div class="t">${esc(it.title)}</div>
        ${st ? `<div class="st">Net ${fmt(st.net_profit_pct, 1)}% · DD ${fmt(st.max_drawdown_pct, 1)}% · PF ${fmt(st.profit_factor)} · ${fmt(st.total_trades, 0)} trades — ${esc(st.symbol || "")} ${tfName(st.tf)}, saved ${esc(st.date || "")}</div>` : ""}</div>
        <div class="bt"><button class="ghost" data-act="open" data-l="${l.id}" data-s="${it.id}">Backtest</button><button class="ghost" data-act="rm" data-l="${l.id}" data-s="${it.id}">✕</button></div></div>`; }).join("") || '<p class="muted">Empty list.</p>'}
    </div>`).join("") || '<div class="panel muted">No lists yet — tap ＋ New list.</div>';
}
$("#newList").onclick = async () => {
  const r = await ask({ title: "New list", text: "Name it — e.g. 'NIFTY 1h best' or 'Swing trades'.", input: "", ok: "Create" });
  if (r && r.value) { await api("/api/lists", { method: "POST", json: { name: r.value, symbol: $("#sgSym").value || "NIFTY", tf: $("#sgTf").value || "60" } }); loadLists(); }
};
$("#listsBox").onclick = async e => {
  const b = e.target.closest("button[data-act]"); if (!b) return;
  const l = S.lists.lists.find(x => x.id === b.dataset.l), act = b.dataset.act;
  if (act === "sig") { await api(`/api/lists/${l.id}`, { method: "PATCH", json: { use_for_signals: true } }); S.sigLoaded = false; await loadLists(); loadWatchlist(); }
  if (act === "ren") { const r = await ask({ title: "Rename list", input: l.name, ok: "Save" }); if (r && r.value) { await api(`/api/lists/${l.id}`, { method: "PATCH", json: { name: r.value } }); loadLists(); } }
  if (act === "del") { const r = await ask({ title: `Delete "${l.name}"?`, text: "The strategies stay in the app; only this list is removed.", ok: "Delete" }); if (r) { await api(`/api/lists/${l.id}`, { method: "DELETE" }); loadLists(); loadWatchlist(); } }
  if (act === "rm") { await api(`/api/lists/${l.id}/remove`, { method: "POST", json: { strategy: b.dataset.s } }); loadLists(); loadWatchlist(); }
  if (act === "open") { await pickStrategy(b.dataset.s); $("#btSym").value = l.symbol || "NIFTY"; $("#btTf").value = l.tf || "60"; }
};
async function saveToList(strategy, summary, symbol, tf) {
  if (!S.lists.lists.length) await loadLists();
  const choices = S.lists.lists.map(l => ({ label: `${l.name}  (${l.count})`, id: l.id, input: false }));
  choices.push({ label: "＋ New list…", id: null, input: true });
  const r = await ask({ title: "Save to list", text: (catalogTitle(strategy) || ""), choices, input: "", ok: "Save" });
  if (!r) return;
  let id = r.choice.id;
  if (!id) { if (!r.value) return; id = (await api("/api/lists", { method: "POST", json: { name: r.value, symbol, tf } })).id; }
  await api(`/api/lists/${id}/add`, { method: "POST", json: { strategy, summary, symbol, tf } });
  await loadLists(); loadWatchlist();
  return id;
}
const catalogTitle = id => (S.strat && S.strat.id === id ? S.strat.title : (S.lib.find(x => x.id === id) || {}).title);

/* ---------------- live signals ---------------- */
S.wl = { symbol: "NIFTY", tf: "60", strategies: [], items: [] };
const inWl = id => (S.wl.strategies || []).includes(id);
function fillListPicker() {
  $("#sgList_").innerHTML = S.lists.lists.map(l => `<option value="${l.id}" ${l.id === S.lists.signal_list ? "selected" : ""}>${esc(l.name)} (${l.count})</option>`).join("");
}
$("#sgList_").onchange = async () => {
  await api(`/api/lists/${$("#sgList_").value}`, { method: "PATCH", json: { use_for_signals: true } });
  await loadLists(); await loadWatchlist(); $("#sgSym").value = S.wl.symbol; $("#sgTf").value = S.wl.tf; runSignals();
};
async function loadWatchlist() {
  try { S.wl = await api("/api/watchlist"); } catch { return; }
  $("#wlName").textContent = S.wl.list_name || "—";
  $("#wlCount").textContent = `(${S.wl.items.length})`;
  $("#wlList").innerHTML = S.wl.items.map(i => `<div class="wlItem"><span>${esc(i.title)}</span><button data-rm="${i.id}">✕</button></div>`).join("")
    || '<p class="muted">Empty — save strategies to this list with 💾.</p>';
}
async function saveWl(ids) {
  await api("/api/watchlist", { method: "PUT", json: { symbol: $("#sgSym").value.trim().toUpperCase() || S.wl.symbol, tf: $("#sgTf").value || S.wl.tf, strategies: ids } });
  await loadWatchlist(); loadLists();
}
function updateStar() {}
$("#starBtn").onclick = () => {
  if (!S.strat) return;
  const sum = S.run && S.run.ok && S.run.strategy === S.strat.id ? S.run.summary : null;
  saveToList(S.strat.id, sum, sum ? S.run.symbol : $("#btSym").value.toUpperCase(), sum ? S.run.tf : $("#btTf").value);
};
$("#wlList").onclick = e => { const id = e.target.dataset.rm; if (id) saveWl(S.wl.strategies.filter(x => x !== id)); };
["#sgSym", "#sgTf"].forEach(sel => $(sel).addEventListener("change", () => saveWl(S.wl.strategies)));

const STATE = {
  "BUY": ["buy", "🟢 BUY", "Enters LONG at the next candle's open"],
  "SELL": ["sell", "🔴 SELL", "Enters SHORT at the next candle's open"],
  "HOLD LONG": ["hold", "📈 HOLDING LONG", ""], "HOLD SHORT": ["hold", "📉 HOLDING SHORT", ""],
  "EXIT LONG": ["exit", "⚠ EXIT LONG", "Closes the long at the next candle's open"],
  "EXIT SHORT": ["exit", "⚠ EXIT SHORT", "Closes the short at the next candle's open"],
  "REVERSE TO LONG": ["buy", "🔁 REVERSE → LONG", "Closes the short and goes long at next open"],
  "REVERSE TO SHORT": ["sell", "🔁 REVERSE → SHORT", "Closes the long and goes short at next open"],
  "NO POSITION": ["flat", "⏸ NO POSITION", "Waiting for a setup"], "ERROR": ["err", "⛔ ERROR", ""],
};
async function runSignals() {
  S.sigLoaded = true;
  const b = $("#sgRun"); b.disabled = true; b.textContent = "⏳ Checking…";
  msg($("#sgMsg"), "Downloading the latest candles and running your strategies…");
  try {
    const r = await api("/api/signals", { method: "POST", json: { symbol: $("#sgSym").value.trim().toUpperCase(), tf: $("#sgTf").value } });
    $("#sgStatus").innerHTML = `<span class="${r.market.open ? "mOpen" : "mClosed"}">${r.market.open ? "● Market open" : "○ Market closed"}</span>
      <span>Last closed candle: ${esc(r.last_candle)}</span><span>Close: ${fmt(r.last_close)}</span>
      ${r.next_close ? `<span>Next candle closes: ${esc(r.next_close)}</span>` : ""}<span>Checked ${esc(r.checked)}</span>`;
    msg($("#sgMsg"), r.note || "", r.note ? "err" : "");
    $("#sgList").innerHTML = r.signals.map(sigCard).join("") || '<div class="panel muted">No strategies in your list.</div>';
  } catch (e) { msg($("#sgMsg"), e.message, "err"); }
  b.disabled = false; b.textContent = "🔄 Check now";
}
function sigCard(s) {
  const [cls, label, note] = STATE[s.state] || ["flat", s.state, ""];
  const cell = (k, v, c = "") => `<div><span>${k}</span><b class="${c}">${v}</b></div>`;
  let grid = "";
  if (s.state.startsWith("HOLD") || s.state.startsWith("EXIT") || s.state.startsWith("REVERSE")) {
    grid = cell("Entry", fmt(s.entry_price)) + cell("Since", esc(s.entry_time || "—")) +
      cell("Open P&L", (s.open_pnl_pct >= 0 ? "+" : "") + fmt(s.open_pnl_pct) + "%", cls_(s.open_pnl_pct));
  } else if (s.state === "BUY" || s.state === "SELL") {
    grid = cell("Signal price (last close)", fmt(s.last_close)) + cell("Entry order", s.order_level ? fmt(s.order_level) : "Market");
  }
  const lv = (k, arr, c) => arr && arr.length ? cell(k, arr.map(v => fmt(v)).join(" / "), c) : "";
  grid += lv("Stop-loss", s.stops, "neg") + lv("Target", s.targets, "pos") + lv("Trailing stop", s.trails, "neg");
  let extra = note;
  if (s.state === "NO POSITION" && s.last_trade) extra = `${s.last_trade.just_closed ? "Just closed" : "Last trade"}: ${s.last_trade.dir} closed ${esc(s.last_trade.exit_time)} (${s.last_trade.profit_pct >= 0 ? "+" : ""}${fmt(s.last_trade.profit_pct)}%)`;
  if (s.state.startsWith("HOLD") && !(s.stops || []).length && !(s.trails || []).length) extra = "No fixed stop-loss — this strategy exits on an opposite signal.";
  if (s.state === "ERROR") extra = esc(s.error || "");
  return `<div class="sgCard ${cls}"><div class="sgHead"><b>${esc(s.title)}</b><span class="badge ${cls}">${label}</span></div>
    ${grid ? `<div class="sgGrid">${grid}</div>` : ""}${extra ? `<div class="sgNote">${extra}</div>` : ""}
    <div class="sgNote"><a href="#" data-open="${s.strategy}">Open backtest</a>${s.tv_url ? ` · <a href="${s.tv_url}" target="_blank" rel="noopener">TradingView ↗</a>` : ""}</div></div>`;
}
const cls_ = v => v > 0 ? "pos" : v < 0 ? "neg" : "";
$("#sgList").onclick = e => { const id = e.target.dataset.open; if (id) { e.preventDefault(); pickStrategy(id).then(() => { $("#btSym").value = $("#sgSym").value; $("#btTf").value = $("#sgTf").value; }); } };
$("#sgRun").onclick = runSignals;
setInterval(() => {
  if ($("#sgAuto").checked && $("#signals").classList.contains("on") && !$("#sgRun").disabled) {
    const t = new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Kolkata" }));
    const m = t.getHours() * 60 + t.getMinutes();
    if (t.getDay() >= 1 && t.getDay() <= 5 && m >= 9 * 60 + 15 && m <= 15 * 60 + 35) runSignals();
  }
}, 5 * 60 * 1000);

boot();
