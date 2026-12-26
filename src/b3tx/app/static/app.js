// Screen of b3-transmissao-rag. Document text only enters the page through textContent.
"use strict";

const CO = { TAESA: { name: "Taesa", color: "#257de0" }, ISA: { name: "ISA Energia", color: "#f47230" }, ALUPAR: { name: "Alupar", color: "#00b894" } };
const TYPES = [
  { key: "auction_won", label: "Leilão vencido", symbol: "triangle" },
  { key: "debt_issuance", label: "Emissão de dívida", symbol: "diamond" },
  { key: "reorganization", label: "Aquisição ou reorganização", symbol: "rect" },
  { key: "operation_start", label: "Entrada em operação", symbol: "circle" },
];
const FIRST_YEAR = 2019, LAST_YEAR = 2026;
const state = { company: null, start: FIRST_YEAR, end: LAST_YEAR, data: { ntnb: [], spreads: [], events: [] } };

const fmt = (v, d = 2) => v.toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d });
const sign = v => (v > 0 ? "+" : v < 0 ? "−" : "") + fmt(Math.abs(v));
const br = iso => iso.split("-").reverse().join("/");
const year = iso => +iso.slice(0, 4);
const el = (tag, props = {}, ...kids) => { const e = document.createElement(tag); Object.assign(e, props); kids.forEach(k => e.append(k)); return e; };
const $ = id => document.getElementById(id);

function status(text) { const s = $("status"); s.textContent = text || ""; s.hidden = !text; }

async function getJSON(url, options) {
  const r = await fetch(url, options);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || `erro ${r.status}`);
  return body;
}

// ---------- controls
function setupControls() {
  const chips = $("companies");
  [[null, "Todas"], ...Object.entries(CO).map(([k, v]) => [k, v.name])].forEach(([key, name]) => {
    const b = el("button", { className: "chip", type: "button" });
    if (key) b.append(el("span", { className: "dot", style: `background:${CO[key].color}` }));
    b.append(name);
    b.setAttribute("aria-pressed", String(key === state.company));
    b.onclick = () => {
      state.company = key;
      [...chips.children].forEach(c => c.setAttribute("aria-pressed", "false"));
      b.setAttribute("aria-pressed", "true");
      load();
    };
    chips.append(b);
  });
  for (const id of ["start", "end"]) {
    const s = $(id);
    for (let y = FIRST_YEAR; y <= LAST_YEAR; y++) s.append(el("option", { value: y, textContent: y }));
    s.value = state[id];
    s.onchange = () => {
      state[id] = +s.value;
      if (state.start > state.end) {
        const other = id === "start" ? "end" : "start";
        state[other] = +s.value; $(other).value = s.value;
      }
      render();
    };
  }
}

// ---------- data
async function load() {
  try {
    const q = state.company ? `?company=${encodeURIComponent(state.company)}` : "";
    state.data = await getJSON(`/api/timeline${q}`);
    status("");
  } catch (e) {
    status(`Não foi possível carregar os dados: ${e.message}`);
    state.data = { ntnb: [], spreads: [], events: [] };
  }
  render();
  const last = state.data.spreads[state.data.spreads.length - 1];
  if (last) showSpread(last); else emptyDetail();
}

// ---------- KPIs and chart
function kpi(id, from, to) {
  const xs = state.data.spreads.filter(s => year(s.ref_date) >= from && year(s.ref_date) <= to);
  $(id).textContent = xs.length ? sign(xs.reduce((a, s) => a + s.spread_over_ntnb_pct, 0) / xs.length) + " p.p." : "—";
  $(id + "s").textContent = xs.length ? `${xs.length} séries em IPCA` : "nenhuma série em IPCA";
}

const chart = echarts.init($("chart"), null, { renderer: "svg" });
chart.on("click", p => {
  const d = p.data && p.data[2];
  if (!d || p.seriesType === "line") return;
  if (d.spread_over_ntnb_pct !== undefined) showSpread(d); else showEvent(d);
});
window.addEventListener("resize", () => chart.resize());

function render() {
  kpi("k1", 2019, 2021); kpi("k2", 2024, 2026);
  const ntnbAll = state.data.ntnb;
  const last = ntnbAll[ntnbAll.length - 1];
  $("k3").textContent = last ? fmt(last.rate_pct) + "%" : "—";
  $("k3s").textContent = last ? `IPCA + taxa, vencimento ${br(last.maturity)}` : "";

  const inRange = iso => year(iso) >= state.start && year(iso) <= state.end;
  const spreads = state.data.spreads.filter(s => inRange(s.ref_date));
  const events = state.data.events.filter(e => inRange(e.delivered));
  const ntnb = ntnbAll.filter(n => inRange(n.month));
  const x0 = `${state.start}-01-01`, x1 = `${state.end}-12-31`;
  const xAxis = i => ({ type: "time", gridIndex: i, min: x0, max: x1, axisLabel: { show: i === 2, color: "#5c6370" }, axisLine: { lineStyle: { color: "#d1d5db" } }, splitLine: { show: false } });
  const shown = Object.entries(CO).filter(([k]) => !state.company || k === state.company);

  const series = [{ name: "NTN-B ~10 anos", type: "line", xAxisIndex: 0, yAxisIndex: 0, showSymbol: false, lineStyle: { width: 2, color: "#6b7280" }, data: ntnb.map(n => [n.month, n.rate_pct, n]) }];
  shown.forEach(([k, c], i) => {
    series.push({ name: c.name, type: "scatter", color: c.color, xAxisIndex: 1, yAxisIndex: 1, symbolSize: 11,
      itemStyle: { color: p => p.data[2].approximated ? "#ffffff" : c.color, borderColor: c.color, borderWidth: 2 },
      emphasis: { scale: 1.5 },
      data: spreads.filter(s => s.company_key === k).map(s => [s.ref_date, s.spread_over_ntnb_pct, s]),
      markLine: i === 0 ? { silent: true, symbol: "none", label: { formatter: "mesma taxa do Tesouro", position: "insideEndTop", color: "#5c6370", fontSize: 11 }, lineStyle: { color: "#9ca3af", type: "dashed" }, data: [{ yAxis: 0 }] } : undefined });
  });
  TYPES.forEach((t, i) => series.push({ name: t.label, type: "scatter", xAxisIndex: 2, yAxisIndex: 2, symbol: t.symbol, symbolSize: 10,
    itemStyle: { color: p => CO[p.data[2].company_key].color, opacity: 0.85 },
    data: events.filter(e => e.event_type === t.key).map(e => [e.delivered, i, e]) }));

  chart.setOption({
    animation: false,
    grid: [{ left: 168, right: 24, top: 28, height: 90 }, { left: 168, right: 24, top: 160, height: 230 }, { left: 168, right: 24, top: 420, height: 110 }],
    xAxis: [xAxis(0), xAxis(1), xAxis(2)],
    yAxis: [
      { gridIndex: 0, name: "NTN-B (% a.a.)", nameTextStyle: { color: "#5c6370", align: "left" }, scale: true, splitNumber: 2, axisLabel: { color: "#5c6370" }, splitLine: { lineStyle: { color: "#eef0f3" } } },
      { gridIndex: 1, name: "Spread sobre a NTN-B (p.p.)", nameTextStyle: { color: "#5c6370", align: "left" }, axisLabel: { color: "#5c6370", formatter: v => sign(v) }, splitLine: { lineStyle: { color: "#eef0f3" } } },
      { gridIndex: 2, type: "category", data: TYPES.map(t => t.label), inverse: true, axisLabel: { color: "#5c6370", fontSize: 11 }, axisTick: { show: false }, axisLine: { show: false }, splitLine: { show: true, lineStyle: { color: "#f1f2f4" } } },
    ],
    axisPointer: { link: [{ xAxisIndex: "all" }], lineStyle: { color: "#9ca3af" } },
    tooltip: { trigger: "item", confine: true, formatter: tooltip },
    legend: { top: 0, right: 24, data: shown.map(([, c]) => c.name), textStyle: { color: "#374151" }, itemWidth: 10, itemHeight: 10 },
    graphic: spreads.length ? [] : [{ type: "text", left: "center", top: 260, style: { text: "Nenhuma emissão em IPCA neste período", fill: "#5c6370", fontSize: 14 } }],
    series,
  }, true);
}

// Tooltips carry only numbers, dates and fixed labels (never document text).
function tooltip(p) {
  const d = p.data[2];
  if (p.seriesType === "line") return `NTN-B ${br(d.month).slice(3)}<br><b>${fmt(d.rate_pct)}%</b> (venc. ${br(d.maturity)})`;
  if (d.spread_over_ntnb_pct !== undefined) {
    return `${CO[d.company_key].name} · ${br(d.ref_date)}<br>Taxa IPCA + <b>${fmt(d.debt_rate_pct, 4)}%</b><br>` +
      `NTN-B ${fmt(d.ntnb_rate_pct)}% → spread <b>${sign(d.spread_over_ntnb_pct)} p.p.</b>` +
      (d.approximated ? "<br><i>comparação aproximada</i>" : "");
  }
  return `${CO[d.company_key].name} · ${br(d.delivered)}<br>${TYPES.find(t => t.key === d.event_type).label}`;
}

// ---------- detail panel
function emptyDetail() {
  $("detail").replaceChildren(el("h3", { textContent: "Detalhe" }),
    el("p", { className: "empty", textContent: "Clique num ponto de dívida ou num evento para ver o trecho do documento e o link para a CVM." }));
}

// Only web links become clickable (the API already drops the rest; this is the second fence).
function safeHref(url) { return /^https?:\/\//i.test(url || "") ? url : null; }

function docLink(url, text) {
  const href = safeHref(url);
  return href ? el("p", {}, el("a", { href, target: "_blank", rel: "noopener", textContent: text })) : el("span");
}

function showSpread(d) {
  const box = $("detail"); box.replaceChildren();
  box.append(el("h3", { textContent: "Série de dívida" }),
    el("div", { className: "title", textContent: `${CO[d.company_key].name} · ${d.issue_number ? d.issue_number + "ª emissão" : "emissão"}` }));
  const dl = el("dl");
  [["Data", br(d.ref_date)], ["Taxa", `IPCA + ${fmt(d.debt_rate_pct, 4)}%`],
   ["NTN-B de referência", `${fmt(d.ntnb_rate_pct)}% (venc. ${br(d.ntnb_maturity)})`],
   ["Spread", `${sign(d.spread_over_ntnb_pct)} p.p.`],
   ["Incentivada (isenta de IR)", d.incentivized === null ? "não informado" : d.incentivized ? "sim" : "não"]]
    .forEach(([a, b]) => dl.append(el("dt", { textContent: a }), el("dd", { textContent: b })));
  box.append(dl);
  if (d.approximated) box.append(el("span", { className: "flag", textContent: "comparação aproximada: série sem vencimento registrado (NTN-B de ~10 anos) ou NTN-B a mais de 2 anos dela" }));
  if (d.ref_date_is_fallback) box.append(el("span", { className: "flag", textContent: "data de entrega do documento (sem data do bookbuilding)" }));
  box.append(docLink(d.url, `Documento na CVM: ${d.subject || "abrir"}`));
}

const DETAIL_LABELS = { auction: "Leilão", lot: "Lote", annual_revenue_brl: "RAP", discount_pct: "Deságio", capex_brl: "Investimento",
  issue_number: "Emissão", bookbuilding_date: "Bookbuilding", operation_date: "Operação", event_date: "Data do evento" };

function detailValue(k, v) {
  if (k.endsWith("_brl")) return "R$ " + (v / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " milhões";
  if (k.endsWith("_pct")) return fmt(v) + "%";
  if (k.endsWith("_date")) return br(String(v));
  return String(v);
}

function showEvent(d) {
  const t = TYPES.find(t => t.key === d.event_type);
  const box = $("detail"); box.replaceChildren();
  box.append(el("h3", { textContent: t ? t.label : d.event_type }), el("div", { className: "title", textContent: `${CO[d.company_key].name} · ${br(d.delivered)}` }));
  if (d.summary) box.append(el("p", { textContent: d.summary, style: "font-size:14px;margin:4px 0" }));
  const dl = el("dl");
  for (const [k, v] of Object.entries(d.details)) {
    if (!DETAIL_LABELS[k] || typeof v === "object") continue;
    dl.append(el("dt", { textContent: DETAIL_LABELS[k] }), el("dd", { textContent: detailValue(k, v) }));
  }
  if (dl.children.length) box.append(dl);
  box.append(el("blockquote", { textContent: "“" + d.quote + "”" }));
  box.append(docLink(d.url, `${d.subject} · página ${d.page}`));
}

// ---------- questions
async function setupQuestions() {
  try {
    const questions = await getJSON("/api/demo-questions");
    questions.forEach(q => $("ready").append(el("button", { type: "button", textContent: q.question, onclick: () => ask(q.question, false) })));
  } catch (e) { /* the box still works for typed questions */ }
  $("askform").onsubmit = ev => { ev.preventDefault(); const q = $("q").value.trim(); if (q) ask(q, true); };
}

async function ask(question, withFilters) {
  $("q").value = question;
  const box = $("answer");
  box.replaceChildren(el("div", { className: "loading", textContent: "Buscando nos documentos…" }));
  // Ready-made questions go without filters: that is how they were recorded.
  const body = { question, companies: withFilters && state.company ? [state.company] : [],
    start: withFilters ? state.start : null, end: withFilters ? state.end : null };
  try {
    const r = await getJSON("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    r.mode === "answer" ? showAnswer(r) : showSearchOnly(r);
  } catch (e) {
    box.replaceChildren(el("div", { className: "error", textContent: e.message }));
  }
}

function citeChip(n, onclick) { return el("span", { className: "cite", textContent: `[${n}]`, onclick }); }

function showAnswer(r) {
  const box = $("answer"), left = el("div"), right = el("div");
  const text = el("div", { className: "text" });
  r.answer.split(/(\[\d+\])/).forEach(part => {
    const m = part.match(/^\[(\d+)\]$/);
    const known = m && r.sources.some(s => s.n === +m[1]);
    text.append(known ? citeChip(+m[1], () => showSource(r, +m[1], right)) : part);
  });
  if (r.sources.length && !/\[\d+\]/.test(r.answer)) r.sources.forEach(s => text.append(" ", citeChip(s.n, () => showSource(r, s.n, right))));
  left.append(text, el("div", { className: "model", textContent: r.sources.length
    ? "Qwen3 14B (local) · busca híbrida, 5 trechos" : "Sem trecho que responda: o modelo não opina." }));
  box.style.gridTemplateColumns = "";
  box.replaceChildren(left, right);
  if (r.sources.length) showSource(r, r.sources[0].n, right);
}

function sourceCard(s) {
  return el("div", { className: "source" },
    el("div", { className: "meta", textContent: `[${s.n}] ${s.company} · ${br(s.delivered)} · ${s.subject} · página ${s.page}` }),
    el("div", { className: "body", textContent: s.text }),
    safeHref(s.url) ? el("p", { style: "margin:6px 0 0" }, el("a", { href: safeHref(s.url), target: "_blank", rel: "noopener", textContent: "Abrir o documento na CVM" })) : el("span"));
}

function showSource(r, n, box) {
  const s = r.sources.find(s => s.n === n);
  box.replaceChildren(...(s ? [sourceCard(s)] : []));
}

function showSearchOnly(r) {
  const list = el("div", { className: "sources" }, ...r.sources.map(sourceCard));
  $("answer").replaceChildren(el("div", {}, el("p", { className: "empty", textContent: r.notice }),
    r.sources.length ? list : el("p", { className: "empty", textContent: "A busca não encontrou trechos." })));
  $("answer").style.gridTemplateColumns = "1fr";
}

setupControls();
setupQuestions();
load();
