// MedTriage UI. Plain ES module, no build step. Talks to /api/rules and /api/triage.

const SYMPTOMS = [
  ["fever", "Fever"], ["cough", "Cough"], ["fatigue", "Fatigue"],
  ["shortness_of_breath", "Short of breath"], ["headache", "Headache"], ["nausea", "Nausea"],
  ["chest_pain", "Chest pain"], ["sore_throat", "Sore throat"], ["sweating", "Sweating"],
  ["dizziness", "Dizziness"], ["light_sensitivity", "Light sensitivity"], ["abdominal_pain", "Abdominal pain"],
];
const HISTORY = [
  ["history_of_asthma", "Asthma"],
  ["history_of_heart_disease", "Heart disease"],
];
const EXAMPLES = [
  { label: "Cough and sore throat", symptoms: ["cough", "sore_throat"] },
  { label: "Flu or COVID-19?", symptoms: ["fever", "cough", "fatigue", "shortness_of_breath"], heart_rate: 95, spo2: 96 },
  { label: "Chest pain, cardiac history", symptoms: ["chest_pain", "sweating", "dizziness"], heart_rate: 130, history: ["history_of_heart_disease"] },
  { label: "Breathless, low SpO₂", symptoms: ["shortness_of_breath"], spo2: 88 },
  { label: "Headache, nausea, fever", symptoms: ["headache", "nausea", "fever"] },
  { label: "Fatigue only", symptoms: ["fatigue"] },
];
const DERIVED = new Set(["high_heart_rate", "low_oxygen_level"]);
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const el = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "style") node.style.cssText = v;
    else node.setAttribute(k, v);
  }
  node.append(...children);
  return node;
};
const wait = (ms) => new Promise((r) => setTimeout(r, REDUCED ? 0 : ms));
const urgencyClass = (u) => "u-" + (["Critical", "High", "Medium", "Low"].includes(u) ? u.toLowerCase() : "none");

let RULES = [];
let running = false;

/* ── vitals monitor ─────────────────────────────────────── */

const vitals = { hr: null, spo2: null };

// One heartbeat, phase 0..1 -> amplitude (P wave, QRS complex, T wave).
function ecgWave(p) {
  const g = (mu, sigma, a) => a * Math.exp(-((p - mu) ** 2) / (2 * sigma * sigma));
  return g(0.12, 0.022, 0.12) + g(0.235, 0.008, -0.14) + g(0.255, 0.009, 1) + g(0.278, 0.009, -0.28) + g(0.46, 0.045, 0.24);
}
// Pulse oximeter pleth: fast upstroke, dicrotic notch, slow decay.
function plethWave(p) {
  const up = p < 0.18 ? Math.sin((p / 0.18) * Math.PI / 2) : Math.exp(-(p - 0.18) * 3.2);
  const notch = 0.12 * Math.exp(-((p - 0.42) ** 2) / 0.003);
  return up * 0.9 + notch - 0.45;
}

function makeChannel(canvas, wave, color, getRate) {
  const ctx = canvas.getContext("2d");
  const state = { x: 0, phase: 0, lastY: null, w: 0, h: 0 };
  const resize = () => {
    const dpr = devicePixelRatio || 1;
    state.w = canvas.clientWidth; state.h = canvas.clientHeight;
    canvas.width = state.w * dpr; canvas.height = state.h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, state.w, state.h);
    state.x = 0; state.lastY = null;
  };
  resize();
  addEventListener("resize", resize);
  const speed = 90; // px per second
  return (dt) => {
    const { rate, live } = getRate();
    const beatsPerSec = rate / 60;
    const steps = Math.max(1, Math.round(speed * dt));
    ctx.lineWidth = 1.6; ctx.lineJoin = "round"; ctx.lineCap = "round";
    ctx.strokeStyle = live ? color : "rgba(120,140,130,.45)";
    for (let i = 0; i < steps; i++) {
      state.phase = (state.phase + beatsPerSec / speed) % 1;
      const y = state.h * 0.58 - wave(state.phase) * state.h * 0.42;
      // erase a gap ahead of the pen, like a sweeping bedside monitor
      ctx.clearRect(state.x + 1, 0, 14, state.h);
      if (state.lastY !== null && state.x > 0) {
        ctx.beginPath(); ctx.moveTo(state.x - 1, state.lastY); ctx.lineTo(state.x, y); ctx.stroke();
      }
      state.lastY = y;
      state.x += 1;
      if (state.x >= state.w) { state.x = 0; state.lastY = null; }
    }
  };
}

function startMonitor() {
  const ecg = makeChannel($("#ecg"), ecgWave, "#5fe08a", () => ({ rate: vitals.hr ?? 72, live: vitals.hr !== null }));
  const pleth = makeChannel($("#pleth"), plethWave, "#59c7f2", () => ({ rate: vitals.hr ?? 72, live: vitals.spo2 !== null }));
  if (REDUCED) { ecg(3); pleth(3); return; }
  let last = performance.now();
  const tick = (now) => {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    ecg(dt); pleth(dt);
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

function updateReadouts() {
  const hrOut = $("#hr-out"), spOut = $("#spo2-out");
  hrOut.textContent = vitals.hr ?? "--";
  spOut.textContent = vitals.spo2 ?? "--";
  hrOut.parentElement.classList.toggle("alarm", vitals.hr !== null && vitals.hr > 100);
  spOut.parentElement.classList.toggle("alarm", vitals.spo2 !== null && vitals.spo2 < 94);
}

function bindVital(numId, rangeId, key, [lo, hi]) {
  const num = $("#" + numId), range = $("#" + rangeId), box = num.closest(".vital");
  const sync = () => {
    const raw = num.value.trim();
    const v = raw === "" ? null : Number(raw);
    const ok = v === null || (Number.isInteger(v) && v >= lo && v <= hi);
    num.classList.toggle("bad", !ok);
    vitals[key] = ok ? v : null;
    box.classList.toggle("unset", v === null);
    if (ok && v !== null) range.value = v;
    updateReadouts();
  };
  num.addEventListener("input", sync);
  range.addEventListener("input", () => { num.value = range.value; sync(); });
  return sync;
}

/* ── intake form ────────────────────────────────────────── */

function renderChips(container, items, group) {
  for (const [key, label] of items) {
    container.append(el("label", { class: "chip" }, el("input", { type: "checkbox", name: group, value: key }), el("span", {}, label)));
  }
}

function renderExamples(syncs) {
  EXAMPLES.forEach((ex, i) => {
    const btn = el("button", { type: "button", class: "case" }, el("small", {}, `CASE ${String(i + 1).padStart(2, "0")}`), ex.label);
    btn.addEventListener("click", () => {
      const form = $("#case");
      form.reset();
      const on = new Set([...(ex.symptoms || []), ...(ex.history || [])]);
      $$("input[type=checkbox]", form).forEach((b) => (b.checked = on.has(b.value)));
      form.heart_rate.value = ex.heart_rate ?? "";
      form.spo2.value = ex.spo2 ?? "";
      syncs.forEach((s) => s());
      setTimeout(() => $$(".case").forEach((c) => c.classList.toggle("active", c === btn)));
      run();
    });
    $("#examples").append(btn);
  });
}

function readCase() {
  const form = $("#case");
  const flags = (group) => Object.fromEntries($$(`input[name=${group}]:checked`, form).map((b) => [b.value, true]));
  const num = (input) => (input.value.trim() === "" ? null : Number(input.value));
  return {
    symptoms: flags("symptom"),
    history: flags("history"),
    vitals: { heart_rate: num(form.heart_rate), spo2: num(form.spo2) },
  };
}

/* ── inference trace ────────────────────────────────────── */

function ruleRow(rule) {
  const conds = el("div", { class: "r-conds" });
  for (const c of rule.conditions) conds.append(el("span", { class: "c", "data-c": c }, c));
  for (const c of rule.excluded_conditions) conds.append(el("span", { class: "c not", "data-x": c }, c));
  return el("li", { class: `rule ${urgencyClass(rule.urgency)}`, "data-id": rule.id },
    el("span", { class: "r-id" }, rule.id),
    el("div", { class: "r-name" }, rule.diagnosis,
      el("small", {}, el("b", {}, rule.urgency), ` · ${Math.round(rule.confidence * 100)}% confidence`)),
    conds,
    el("div", { class: "r-res" }, el("span", { class: "r-text" }, "—"), el("span", { class: "r-bar" }, el("i"))),
  );
}

function renderRules() {
  $("#rules").replaceChildren(...RULES.map(ruleRow));
  $("#trace-status").textContent = `${RULES.length} rules loaded`;
}

// Animate list items from their old positions to their new DOM order.
function flip(list, reorder) {
  const items = [...list.children];
  const before = new Map(items.map((n) => [n, n.getBoundingClientRect().top]));
  reorder();
  if (REDUCED) return;
  for (const n of items) {
    const dy = before.get(n) - n.getBoundingClientRect().top;
    if (!dy) continue;
    n.animate([{ transform: `translateY(${dy}px)` }, { transform: "translateY(0)" }], { duration: 650, easing: "cubic-bezier(.2,.8,.2,1)" });
  }
}

function resetTrace() {
  const list = $("#rules");
  flip(list, () => {
    const byId = Object.fromEntries([...list.children].map((n) => [n.dataset.id, n]));
    list.append(...RULES.map((r) => byId[r.id]));
  });
  for (const row of list.children) {
    row.classList.remove("fired", "primary", "dim", "scan");
    $$(".c", row).forEach((c) => c.classList.remove("met", "blocked"));
    $(".r-text", row).textContent = "—";
    $(".r-res", row).classList.remove("on", "blk");
    $(".r-bar i", row).style.width = "0";
  }
}

async function animateTrace(data) {
  const list = $("#rules");
  const status = $("#trace-status");
  const evalById = Object.fromEntries(data.evaluation.map((e) => [e.rule_id, e]));
  resetTrace();
  await wait(200);

  for (const row of list.children) {
    const ev = evalById[row.dataset.id];
    const rule = RULES.find((r) => r.id === row.dataset.id);
    status.textContent = `testing ${rule.id} · ${rule.diagnosis}`;
    row.classList.add("scan");
    for (const chip of $$(".c", row)) {
      if (chip.dataset.c && ev.met.includes(chip.dataset.c)) chip.classList.add("met", "flash");
      if (chip.dataset.x) chip.classList.add(ev.blocked_by.includes(chip.dataset.x) ? "blocked" : "met", "flash");
      setTimeout(() => chip.classList.remove("flash"), 220);
    }
    $(".r-bar i", row).style.width = `${(ev.met.length / rule.conditions.length) * 100}%`;
    const text = $(".r-text", row), res = $(".r-res", row);
    if (ev.fired) { text.textContent = "fired"; res.classList.add("on"); row.classList.add("fired"); }
    else if (ev.blocked_by.length) { text.textContent = "blocked"; res.classList.add("blk"); }
    else text.textContent = `${ev.met.length} / ${rule.conditions.length}`;
    await wait(110);
    row.classList.remove("scan");
  }

  const ranked = data.rule_id ? [data.rule_id, ...data.alternatives.map((a) => a.rule_id)] : [];
  if (ranked.length > 1) {
    status.textContent = `${ranked.length} rules fired · resolving conflict by urgency, then confidence`;
    await wait(500);
  }
  flip(list, () => {
    const byId = Object.fromEntries([...list.children].map((n) => [n.dataset.id, n]));
    const rest = RULES.map((r) => r.id).filter((id) => !ranked.includes(id));
    list.append(...[...ranked, ...rest].map((id) => byId[id]));
  });
  for (const row of list.children) {
    row.classList.toggle("dim", !ranked.includes(row.dataset.id));
    row.classList.toggle("primary", row.dataset.id === data.rule_id);
    if (row.dataset.id === data.rule_id) $(".r-text", row).textContent = "selected";
  }
  status.textContent = ranked.length
    ? `${ranked.length} of ${RULES.length} fired · ${data.rule_id} selected`
    : `0 of ${RULES.length} fired`;
  await wait(350);
}

/* ── verdict ────────────────────────────────────────────── */

function countUp(node, to) {
  if (REDUCED) { node.textContent = to; return; }
  const start = performance.now(), dur = 1100;
  const step = (now) => {
    const t = Math.min(1, (now - start) / dur);
    node.textContent = Math.round(to * (1 - (1 - t) ** 3));
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function setGauge(fraction) {
  $(".g-fill").style.strokeDashoffset = String(326.7 * (1 - fraction));
}

function showPending() {
  const v = $("#verdict");
  v.className = "verdict u-none is-empty";
  $(".verdict-body", v).replaceChildren(
    el("p", { class: "verdict-kicker" }, "Running"),
    el("h1", { class: "verdict-title" }, "Testing each rule against working memory…"),
  );
  setGauge(0);
  $("#g-num").textContent = "–";
  $("#facts").hidden = true;
  $("#explain").hidden = true;
}

function showVerdict(data) {
  const v = $("#verdict");
  const matched = data.status === "match";
  const kicker = el("p", { class: "verdict-kicker" }, matched ? `${data.urgency} urgency` : "No rule fired");
  const title = el("h1", { class: "verdict-title" }, matched ? data.diagnosis : "No conclusion");
  const action = el("p", { class: "verdict-action" }, data.action);
  const meta = el("p", { class: "verdict-meta" },
    matched
      ? `Rule ${data.rule_id}` + (data.alternatives.length ? ` · outranked ${data.alternatives.map((a) => a.rule_id).join(", ")}` : "")
      : "Every rule is missing at least one condition.");
  $(".verdict-body", v).replaceChildren(kicker, title, action, meta);

  v.className = `verdict ${urgencyClass(matched ? data.urgency : "")} pre`;
  void v.offsetWidth; // restart transitions
  v.classList.remove("pre");
  v.classList.add("reveal");

  setGauge(data.confidence);
  if (matched) countUp($("#g-num"), Math.round(data.confidence * 100)); else $("#g-num").textContent = "–";

  const facts = $("#facts");
  facts.hidden = false;
  facts.replaceChildren("Working memory");
  if (!data.active_facts.length) facts.append(el("span", {}, "is empty"));
  data.active_facts.forEach((f, i) =>
    facts.append(el("span", {
      class: "fact" + (DERIVED.has(f) ? " derived" : ""),
      style: `animation-delay:${i * 60}ms`,
      title: DERIVED.has(f) ? "derived from vitals" : "",
    }, f)));
}

function showExplain(data) {
  const box = $("#explain");
  box.hidden = false;
  box.style.animation = "none"; void box.offsetWidth; box.style.animation = "";
  const tabs = $(".tabs", box), panes = $(".panes", box);
  tabs.replaceChildren(); panes.replaceChildren();
  const ink = el("span", { class: "tab-ink" });
  const items = [["Why", data.why_explanation, ""], ["How", data.how_explanation, ""], ["Raw JSON", JSON.stringify(data, null, 2), "json"]];
  const select = (tab, pane) => {
    $$("button", tabs).forEach((b) => b.setAttribute("aria-selected", String(b === tab)));
    $$(".pane", panes).forEach((p) => (p.hidden = p !== pane));
    ink.style.width = tab.offsetWidth + "px";
    ink.style.transform = `translateX(${tab.offsetLeft}px)`;
  };
  items.forEach(([name, text, cls], i) => {
    const pane = el("div", { class: `pane ${cls}`, role: "tabpanel", id: `pane-${i}` }, el("pre", {}, text));
    const tab = el("button", { type: "button", role: "tab", "aria-controls": `pane-${i}` }, name);
    tab.addEventListener("click", () => select(tab, pane));
    tabs.append(tab); panes.append(pane);
  });
  tabs.append(ink);
  requestAnimationFrame(() => select(tabs.firstChild, panes.firstChild));
}

/* ── run ────────────────────────────────────────────────── */

async function run() {
  if (running) return;
  const err = $("#form-error");
  err.textContent = "";
  if ($$(".vital input.bad").length) {
    err.textContent = "Heart rate must be 20–300 and SpO₂ 50–100 (whole numbers).";
    return;
  }
  running = true;
  const btn = $("#run");
  btn.classList.add("busy"); btn.disabled = true;
  try {
    const res = await fetch("/api/triage", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(readCase()),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Request failed (HTTP ${res.status})`);
    showPending();
    if (matchMedia("(max-width: 1080px)").matches) $("#verdict").scrollIntoView({ behavior: REDUCED ? "auto" : "smooth", block: "start" });
    await animateTrace(data);
    showVerdict(data);
    showExplain(data);
  } catch (e) {
    err.textContent = e.message;
  } finally {
    running = false;
    btn.classList.remove("busy"); btn.disabled = false;
  }
}

async function init() {
  renderChips($("#symptoms"), SYMPTOMS, "symptom");
  renderChips($("#history"), HISTORY, "history");
  const syncs = [
    bindVital("heart_rate", "heart_rate_range", "hr", [20, 300]),
    bindVital("spo2", "spo2_range", "spo2", [50, 100]),
  ];
  syncs.forEach((s) => s());
  renderExamples(syncs);
  startMonitor();

  const form = $("#case");
  form.addEventListener("submit", (e) => { e.preventDefault(); run(); });
  form.addEventListener("reset", () => {
    setTimeout(() => {
      syncs.forEach((s) => s());
      $$(".case").forEach((c) => c.classList.remove("active"));
    });
    $("#form-error").textContent = "";
  });

  try {
    const res = await fetch("/api/rules");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    RULES = await res.json();
    renderRules();
  } catch (e) {
    $("#trace-status").textContent = `could not load rules: ${e.message}`;
  }
}

init();
