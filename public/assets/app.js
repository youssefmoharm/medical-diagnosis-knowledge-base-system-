// MedTriage UI. Plain ES module, no build step.
// Talks to /api/rules, /api/derivation-rules and /api/triage.

const SYMPTOM_GROUPS = [
  ["General", [["fever", "Fever"], ["fatigue", "Fatigue"], ["body_aches", "Body aches"], ["sweating", "Sweating"],
    ["dizziness", "Dizziness"], ["fainting", "Fainting"], ["confusion", "Confusion"], ["rash", "Rash"]]],
  ["Breathing", [["cough", "Cough"], ["shortness_of_breath", "Short of breath"], ["wheezing", "Wheezing"],
    ["sore_throat", "Sore throat"], ["runny_nose", "Runny nose"]]],
  ["Heart & circulation", [["chest_pain", "Chest pain"], ["palpitations", "Palpitations"], ["leg_swelling", "Leg swelling"]]],
  ["Brain & nerves", [["headache", "Headache"], ["light_sensitivity", "Light sensitivity"], ["stiff_neck", "Stiff neck"],
    ["facial_droop", "Facial droop"], ["arm_weakness", "Arm weakness"], ["speech_difficulty", "Slurred speech"]]],
  ["Stomach & urine", [["nausea", "Nausea"], ["vomiting", "Vomiting"], ["diarrhea", "Diarrhoea"], ["abdominal_pain", "Abdominal pain"],
    ["painful_urination", "Painful urination"], ["frequent_urination", "Frequent urination"], ["flank_pain", "Flank pain"]]],
];
const HISTORY = [
  ["history_of_asthma", "Asthma"], ["history_of_copd", "COPD"], ["history_of_heart_disease", "Heart disease"],
  ["history_of_diabetes", "Diabetes"], ["recent_immobility", "Recent surgery / bed rest"],
];
// key: [label, unit, min, max, step, slider min, slider max, slider default, hint]
const VITALS = [
  ["heart_rate", "Heart rate", "bpm", 20, 300, 1, 30, 200, 72, "> 100 high_heart_rate · < 50 low_heart_rate"],
  ["spo2", "SpO₂", "%", 50, 100, 1, 70, 100, 98, "< 94 low_oxygen_level"],
  ["temperature", "Temperature", "°C", 30, 45, 0.1, 32, 42, 37, "≥ 38 fever · < 35 hypothermia"],
  ["respiratory_rate", "Resp. rate", "/min", 4, 60, 1, 6, 40, 16, "≥ 22 rapid_breathing"],
  ["systolic_bp", "Systolic BP", "mmHg", 50, 260, 1, 60, 230, 120, "≤ 100 low_blood_pressure · ≥ 180 severe_hypertension"],
];
const EXAMPLES = [
  { label: "Fever, confused, fast breathing", symptoms: ["confusion"], temperature: 39.2, heart_rate: 118, respiratory_rate: 26, systolic_bp: 92 },
  { label: "Face droop, slurred speech", symptoms: ["facial_droop", "speech_difficulty"], systolic_bp: 168 },
  { label: "Fever, headache, stiff neck", symptoms: ["headache", "stiff_neck", "light_sensitivity"], temperature: 39.0 },
  { label: "Swollen leg after surgery, breathless", symptoms: ["leg_swelling", "shortness_of_breath"], history: ["recent_immobility"], heart_rate: 112, spo2: 93 },
  { label: "Chest pain, cardiac history", symptoms: ["chest_pain", "sweating", "dizziness"], history: ["history_of_heart_disease"], heart_rate: 130 },
  { label: "Asthma, wheezy, low SpO₂", symptoms: ["wheezing", "shortness_of_breath", "cough"], history: ["history_of_asthma"], spo2: 91, respiratory_rate: 24 },
  { label: "Vomiting and diarrhoea, dizzy", symptoms: ["vomiting", "diarrhea", "dizziness"], heart_rate: 104 },
  { label: "Cough and sore throat", symptoms: ["cough", "sore_throat", "runny_nose"], temperature: 37.2 },
];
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
let DERIVATIONS = [];
let running = false;

/* ── vitals monitor ─────────────────────────────────────── */

const vitals = { heart_rate: null, spo2: null, temperature: null, respiratory_rate: null, systolic_bp: null };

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
  const ecg = makeChannel($("#ecg"), ecgWave, "#5fe08a", () => ({ rate: vitals.heart_rate ?? 72, live: vitals.heart_rate !== null }));
  const pleth = makeChannel($("#pleth"), plethWave, "#59c7f2", () => ({ rate: vitals.heart_rate ?? 72, live: vitals.spo2 !== null }));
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
  const show = (id, value, alarm) => {
    const out = $(id);
    out.textContent = value ?? "--";
    out.parentElement.classList.toggle("alarm", value !== null && alarm(value));
  };
  show("#hr-out", vitals.heart_rate, (v) => v > 100 || v < 50);
  show("#spo2-out", vitals.spo2, (v) => v < 94);
  show("#sbp-out", vitals.systolic_bp, (v) => v <= 100 || v >= 180);
  show("#rr-out", vitals.respiratory_rate, (v) => v >= 22);
  show("#temp-out", vitals.temperature === null ? null : vitals.temperature.toFixed(1), (v) => v >= 38 || v < 35);
}

function renderVitals() {
  const box = $("#vitals");
  return VITALS.map(([key, label, unit, lo, hi, step, smin, smax, sdef, hint]) => {
    const num = el("input", { id: key, name: key, type: "number", inputmode: step < 1 ? "decimal" : "numeric", min: lo, max: hi, step, placeholder: "—" });
    const range = el("input", { type: "range", min: smin, max: smax, step, value: sdef, "aria-label": `${label} slider`, tabindex: "-1" });
    const row = el("div", { class: "vital unset" },
      el("label", { for: key }, label), num, el("span", { class: "unit" }, unit), range,
      el("p", { class: "hint" }, hint));
    box.append(row);
    const sync = () => {
      const raw = num.value.trim();
      const v = raw === "" ? null : Number(raw);
      const ok = v === null || (Number.isFinite(v) && v >= lo && v <= hi && (step < 1 || Number.isInteger(v)));
      num.classList.toggle("bad", !ok);
      vitals[key] = ok ? v : null;
      row.classList.toggle("unset", v === null);
      if (ok && v !== null) range.value = v;
      updateReadouts();
    };
    num.addEventListener("input", sync);
    range.addEventListener("input", () => { num.value = range.value; sync(); });
    return sync;
  });
}

/* ── intake form ────────────────────────────────────────── */

function chip(key, label, group) {
  return el("label", { class: "chip" }, el("input", { type: "checkbox", name: group, value: key }), el("span", {}, label));
}

function renderInputs() {
  for (const [title, items] of SYMPTOM_GROUPS) {
    $("#symptoms").append(el("div", { class: "group" },
      el("p", { class: "group-title" }, title),
      el("div", { class: "chips" }, ...items.map(([k, l]) => chip(k, l, "symptom")))));
  }
  $("#history").append(...HISTORY.map(([k, l]) => chip(k, l, "history")));
}

function renderExamples(syncs) {
  EXAMPLES.forEach((ex, i) => {
    const btn = el("button", { type: "button", class: "case" }, el("small", {}, `CASE ${String(i + 1).padStart(2, "0")}`), ex.label);
    btn.addEventListener("click", () => {
      const form = $("#case");
      form.reset();
      const on = new Set([...(ex.symptoms || []), ...(ex.history || [])]);
      $$("input[type=checkbox]", form).forEach((b) => (b.checked = on.has(b.value)));
      for (const [key] of VITALS) form.elements[key].value = ex[key] ?? "";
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
  return {
    symptoms: flags("symptom"),
    history: flags("history"),
    vitals: Object.fromEntries(VITALS.map(([key]) => [key, vitals[key]])),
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
      el("small", {}, el("b", {}, rule.urgency), ` · ${Math.round(rule.confidence * 100)}% · ${rule.category}`)),
    conds,
    el("div", { class: "r-res" }, el("span", { class: "r-text" }, "—"), el("span", { class: "r-bar" }, el("i"))),
  );
}

function renderRules() {
  $("#rules").replaceChildren(...RULES.map(ruleRow));
  $("#trace-status").textContent = `${RULES.length} diagnostic rules · ${DERIVATIONS.length} derivation rules`;
  $("#brand-sub").textContent = `Forward chaining over ${RULES.length + DERIVATIONS.length} production rules`;
}

function setCollapsed(collapsed) {
  const list = $("#rules"), more = $("#more-rules");
  const hidden = $$(".rule.dim", list);
  list.classList.toggle("collapsed", collapsed && hidden.length > 0);
  more.hidden = hidden.length === 0;
  more.textContent = collapsed ? `Show the ${hidden.length} rules that didn't fire` : "Hide rules that didn't fire";
  more.setAttribute("aria-expanded", String(!collapsed));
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
  list.classList.remove("collapsed");
  $("#more-rules").hidden = true;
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
    await wait(RULES.length > 20 ? 45 : 110);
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
  await wait(450);
  setCollapsed(true);
}

/* ── verdict ────────────────────────────────────────────── */


/* ── forward chaining ───────────────────────────────────── */

async function animateChain(data) {
  const box = $("#chain"), list = $("#chain-steps"), status = $("#chain-status");
  list.replaceChildren();
  if (!data.derivations.length) { box.hidden = true; return; }
  box.hidden = false;
  const cycles = Math.max(...data.derivations.map((d) => d.cycle));
  status.textContent = `${data.derivations.length} fact(s) derived in ${cycles} cycle(s)`;
  for (let c = 1; c <= cycles; c++) {
    const steps = data.derivations.filter((d) => d.cycle === c);
    const items = el("div", { class: "cycle-items" });
    list.append(el("li", { class: "cycle" }, el("span", { class: "cycle-n" }, `cycle ${c}`), items));
    for (const d of steps) {
      const note = DERIVATIONS.find((r) => r.id === d.rule_id)?.note ?? "";
      const lhs = el("span", { class: "lhs" });
      d.conditions.forEach((cond, i) => lhs.append(i ? el("span", { class: "and" }, "∧") : "", el("span", { class: "c met" }, cond)));
      items.append(el("div", { class: "step-row" },
        el("span", { class: "d-id" }, d.rule_id), lhs, el("span", { class: "arrow" }, "→"),
        el("span", { class: "c derived" }, d.asserts), el("span", { class: "d-note" }, note)));
      await wait(180);
    }
  }
  status.textContent += " · no rule adds anything new, chaining stops";
  await wait(250);
}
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
  $("#chain").hidden = true;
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
  const fromVitals = new Set(data.facts_from_vitals);
  const fromRules = new Set(data.derivations.map((d) => d.asserts));
  data.active_facts.forEach((f, i) => {
    const kind = fromRules.has(f) ? " by-rule" : fromVitals.has(f) ? " by-vitals" : "";
    const title = fromRules.has(f) ? "derived by a rule" : fromVitals.has(f) ? "from vital signs" : "reported";
    facts.append(el("span", { class: "fact" + kind, style: `animation-delay:${i * 50}ms`, title }, f));
  });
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
  const bad = $$(".vital input.bad").map((i) => i.closest(".vital").querySelector("label").textContent);
  if (bad.length) {
    err.textContent = `Check ${bad.join(", ")}: the value is outside the accepted range.`;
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
    await animateChain(data);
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
  renderInputs();
  const syncs = renderVitals();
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
  $("#more-rules").addEventListener("click", () => setCollapsed(!$("#rules").classList.contains("collapsed")));

  try {
    const [rules, derivations] = await Promise.all(["/api/rules", "/api/derivation-rules"].map(async (url) => {
      const res = await fetch(url);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    }));
    RULES = rules;
    DERIVATIONS = derivations;
    renderRules();
  } catch (e) {
    $("#trace-status").textContent = `could not load rules: ${e.message}`;
  }
}

init();
