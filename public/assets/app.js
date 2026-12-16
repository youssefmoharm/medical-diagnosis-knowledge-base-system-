// MedTriage UI. No build step: plain ES module talking to /api/rules and /api/triage.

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
  { label: "Flu vs COVID-19 overlap", symptoms: ["fever", "cough", "fatigue", "shortness_of_breath"], heart_rate: 95, spo2: 96 },
  { label: "Chest pain, cardiac history", symptoms: ["chest_pain", "sweating", "dizziness"], heart_rate: 130, history: ["history_of_heart_disease"] },
  { label: "Breathless, SpO₂ 88%", symptoms: ["shortness_of_breath"], spo2: 88 },
  { label: "Headache + nausea with fever", symptoms: ["headache", "nausea", "fever"] },
  { label: "Fatigue only (no match)", symptoms: ["fatigue"] },
];

const $ = (sel, root = document) => root.querySelector(sel);
const el = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else node.setAttribute(k, v);
  }
  node.append(...children);
  return node;
};

let RULES = [];

function renderChecks(container, items, group) {
  for (const [key, label] of items) {
    container.append(el("label", {}, el("input", { type: "checkbox", name: group, value: key }), label));
  }
}

function renderExamples() {
  const list = $("#examples");
  for (const ex of EXAMPLES) {
    const btn = el("button", { type: "button" }, ex.label);
    btn.addEventListener("click", () => {
      const form = $("#case");
      form.reset();
      for (const box of form.querySelectorAll("input[type=checkbox]")) {
        box.checked = [...(ex.symptoms || []), ...(ex.history || [])].includes(box.value);
      }
      form.heart_rate.value = ex.heart_rate ?? "";
      form.spo2.value = ex.spo2 ?? "";
      run();
    });
    list.append(el("li", {}, btn));
  }
}

function readCase() {
  const form = $("#case");
  const flags = (group) =>
    Object.fromEntries([...form.querySelectorAll(`input[name=${group}]:checked`)].map((b) => [b.value, true]));
  const num = (input) => (input.value === "" ? null : Number(input.value));
  return {
    symptoms: flags("symptom"),
    history: flags("history"),
    vitals: { heart_rate: num(form.heart_rate), spo2: num(form.spo2) },
  };
}

function urgencyClass(u) {
  return "u-" + (["Critical", "High", "Medium", "Low"].includes(u) ? u.toLowerCase() : "none");
}

function conditionChips(rule, row) {
  const frag = document.createDocumentFragment();
  for (const c of rule.conditions) {
    const state = !row ? "" : row.met.includes(c) ? " met" : " missing";
    frag.append(el("span", { class: "cond" + state }, c), " ");
  }
  for (const c of rule.excluded_conditions) {
    const blocked = row && row.blocked_by.includes(c);
    frag.append(el("span", { class: "cond not" + (blocked ? " blocked" : row ? " met" : "") }, c), " ");
  }
  return frag;
}

function renderRules(evaluation = null, primaryId = null) {
  const byId = Object.fromEntries((evaluation || []).map((r) => [r.rule_id, r]));
  const body = $("#rules");
  body.replaceChildren();
  for (const rule of RULES) {
    const row = evaluation ? byId[rule.id] : null;
    let result = "";
    let resClass = "res";
    if (row) {
      if (row.fired) { result = rule.id === primaryId ? "selected" : "fired"; resClass += " on"; }
      else if (row.blocked_by.length) { result = "blocked"; resClass += " blocked"; }
      else { result = `${row.met.length}/${rule.conditions.length}`; }
    }
    const tr = el("tr", { class: [row?.fired && "fired", rule.id === primaryId && "primary"].filter(Boolean).join(" ") },
      el("td", { class: "id" }, rule.id),
      el("td", {}, rule.diagnosis),
      el("td", {}, el("span", { class: urgencyClass(rule.urgency) }, rule.urgency)),
      el("td", { class: "n" }, Math.round(rule.confidence * 100) + "%"),
      el("td", {}, conditionChips(rule, row)),
      el("td", { class: resClass }, result),
    );
    body.append(tr);
  }
}

function renderResult(data) {
  const out = $("#result");
  out.replaceChildren($("#result-tpl").content.cloneNode(true));

  const urgency = $(".urgency", out);
  urgency.textContent = data.status === "match" ? data.urgency : "no match";
  urgency.classList.add(urgencyClass(data.urgency));
  $(".diagnosis", out).textContent = data.diagnosis;
  $(".meta", out).textContent = data.rule_id
    ? `${data.rule_id} · confidence ${Math.round(data.confidence * 100)}%` + (data.alternatives.length ? ` · ${data.alternatives.length} other rule(s) fired` : "")
    : "";
  $(".action", out).textContent = data.action;

  const facts = $(".facts", out);
  facts.append("Facts: ");
  if (data.active_facts.length) {
    data.active_facts.forEach((f, i) => facts.append(i ? " " : "", el("code", {}, f)));
  } else {
    facts.append("none");
  }

  const panes = [
    ["Why", data.why_explanation],
    ["How", data.how_explanation],
    ["JSON", JSON.stringify(data, null, 2)],
  ];
  const tabs = $(".tabs", out);
  const paneBox = $(".panes", out);
  panes.forEach(([name, text], i) => {
    const pane = el("div", { class: "pane", role: "tabpanel", id: `pane-${i}` }, el("pre", {}, text));
    pane.hidden = i !== 0;
    const tab = el("button", { type: "button", role: "tab", "aria-controls": `pane-${i}`, "aria-selected": String(i === 0) }, name);
    tab.addEventListener("click", () => {
      tabs.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", String(b === tab)));
      paneBox.querySelectorAll(".pane").forEach((p) => (p.hidden = p !== pane));
    });
    tabs.append(tab);
    paneBox.append(pane);
  });

  renderRules(data.evaluation, data.rule_id);
  if (matchMedia("(max-width: 760px)").matches) out.scrollIntoView({ behavior: "smooth" });
}

async function run() {
  const form = $("#case");
  const err = $("#form-error");
  err.textContent = "";
  if (!form.reportValidity()) return;
  const btn = $("#run");
  btn.disabled = true;
  try {
    const res = await fetch("/api/triage", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(readCase()),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    renderResult(data);
  } catch (e) {
    err.textContent = e.message;
  } finally {
    btn.disabled = false;
  }
}

async function init() {
  renderChecks($("#symptoms"), SYMPTOMS, "symptom");
  renderChecks($("#history"), HISTORY, "history");
  renderExamples();
  $("#case").addEventListener("submit", (e) => { e.preventDefault(); run(); });
  $("#case").addEventListener("reset", () => {
    $("#form-error").textContent = "";
    renderRules();
  });
  try {
    const res = await fetch("/api/rules");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    RULES = await res.json();
    renderRules();
  } catch (e) {
    $("#rules").replaceChildren(el("tr", {}, el("td", { colspan: "6", class: "err" }, `Could not load rules: ${e.message}`)));
  }
}

init();
