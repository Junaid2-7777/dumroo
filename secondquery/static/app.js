"use strict";

// This client receives approved aggregates only. No cohort or policy decisions
// are made from browser history, URL parameters or client-side storage.
const $ = (id) => document.getElementById(id);
const svgNS = "http://www.w3.org/2000/svg";
const formatCount = new Intl.NumberFormat("en");
let study;
let submitted;
let loading = false;

function icon(name) {
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(svgNS, "use");
  use.setAttribute("href", "#" + name);
  svg.append(use);
  return svg;
}

// The engraved motif has fixed geometry. It encodes no individual or count.
function drawSeal() {
  for (let index = 0; index < 40; index++) {
    const angle = index * Math.PI / 20;
    const ellipse = document.createElementNS(svgNS, "ellipse");
    ellipse.setAttribute("cx", 110 + 34 * Math.sin(angle));
    ellipse.setAttribute("cy", 82 + 13 * Math.cos(angle));
    ellipse.setAttribute("rx", 57 + 9 * Math.sin(angle));
    ellipse.setAttribute("ry", 31 + 12 * Math.cos(angle));
    ellipse.setAttribute("transform", "rotate(" + (angle * 16 - 67) + " 110 82)");
    $("filaments").append(ellipse);
  }
}

const views = ["study", "lab", "history"];
function selectView(event) {
  const name = location.hash.slice(1);
  const active = views.includes(name) ? name : "study";
  for (const key of views) {
    const tab = document.querySelector('nav a[href="#' + key + '"]');
    $(key).hidden = key !== active;
    if (key === active) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  document.title = $(active + "-title").textContent + " · Second Query";
  if (event) {
    document.querySelector("dialog[open]")?.close();
    $(active + "-title").focus({ preventScroll: true });
  }
  window.scrollTo(0, 0);
  if (active === "study" && !loading && !study) loadStudy();
}

async function request(path, body) {
  const options = { cache: "no-store", mode: "same-origin", signal: AbortSignal.timeout(30000) };
  if (body) {
    options.method = "POST";
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  if (response.status === 400) return { status: "invalid" };
  if (!response.ok) throw new Error("Unavailable");
  return response.json();
}

// This is a display guard for a broken or mismatched local service. Only
// the server can authorize a release, including its complete history check.
function validMinimum(value) {
  return Number.isSafeInteger(value) && value >= 10;
}

function released(result, minimum = study?.minimum) {
  return validMinimum(minimum) && result?.status === "released"
    && Number.isSafeInteger(result.count) && result.count >= minimum
    && typeof result.definition === "string" && result.definition.trim().length > 0
    && typeof result.receipt === "string" && /^SQ-[0-9A-F]{8}$/.test(result.receipt);
}

function withheld(result) {
  return result?.status === "withheld" && Object.keys(result).length === 1;
}

function fillCatalog(catalog) {
  const option = (label, value) => new Option(label, value);
  $("diagnosis").replaceChildren(
    option("No diagnosis filter", ""),
    ...catalog.diagnoses.map((d) => option(d.label + "  ·  SNOMED " + d.code, d.code)),
    option("Other SNOMED code…", "other")
  );
  $("drug").replaceChildren(
    option("No drug filter", ""),
    ...catalog.drugs.map((d) => option(d.charAt(0).toUpperCase() + d.slice(1), d))
  );
  const named = document.createElement("optgroup");
  named.label = "By name";
  const coded = document.createElement("optgroup");
  coded.label = "By LOINC code";
  const sorted = [...catalog.labs].sort((a, b) =>
    a.label.localeCompare(b.label, "en", { numeric: true })
  );
  for (const lab of sorted) {
    if (lab.label === "LOINC " + lab.code) coded.append(option(lab.code + " · " + lab.unit, lab.code));
    else named.append(option(lab.label + " · " + lab.code, lab.code));
  }
  $("lab-test").replaceChildren(option("No lab filter", ""));
  for (const group of [named, coded]) {
    if (group.childElementCount) $("lab-test").append(group);
  }
}

// Browsing the published catalog is entirely local. No patient data or
// release requests are involved when searching or selecting a test.
const picker = $("lab-picker");
const search = $("lab-search");
const matches = $("lab-matches");

function searchLabs() {
  const words = search.value.toLowerCase().trim().split(/\s+/);
  const results = study.catalog.labs.filter((lab) => {
    const entry = [lab.label, "LOINC", lab.code, lab.unit].join(" ").toLowerCase();
    return words.every((word) => entry.includes(word));
  });
  const rows = document.createDocumentFragment();
  for (const lab of results) {
    const row = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.tabIndex = rows.childElementCount ? -1 : 0;
    button.dataset.code = lab.code;
    const title = document.createElement("span");
    title.textContent = lab.label;
    const info = document.createElement("small");
    info.textContent = (lab.label.includes(lab.code) ? "" : "LOINC " + lab.code + " · ") + lab.unit;
    title.append(info);
    button.append(title);
    if (lab.code === $("lab-test").value) {
      button.setAttribute("aria-current", "true");
      button.append(icon("check"));
    }
    row.append(button);
    rows.append(row);
  }
  matches.replaceChildren(rows);
  matches.scrollTop = 0;
  $("match-message").textContent = results.length
    ? results.length + (results.length === 1 ? " test" : " tests") + " in the catalog"
    : "No matching tests. Try a shorter name or a LOINC code.";
}

$("find-lab").addEventListener("click", () => {
  search.value = "";
  searchLabs();
  picker.showModal();
});
search.addEventListener("input", searchLabs);
picker.addEventListener("keydown", (event) => {
  const item = event.target.closest("li");
  if (event.key === "Escape") {
    event.preventDefault();
    picker.close();
  } else if (event.key === "ArrowDown") {
    event.preventDefault();
    (item ? item.nextElementSibling : matches.firstElementChild)?.firstElementChild.focus();
  } else if (event.key === "ArrowUp" && item) {
    event.preventDefault();
    (item.previousElementSibling?.firstElementChild ?? search).focus();
  } else if (event.key === "Enter" && event.target === search) {
    event.preventDefault();
    const first = matches.querySelector("button");
    if (matches.childElementCount === 1) first.click();
    else first?.focus();
  }
});
matches.addEventListener("click", (event) => {
  const chosen = event.target.closest("button");
  if (!chosen) return;
  picker.close();
  if ($("lab-test").value !== chosen.dataset.code) {
    $("lab-test").value = chosen.dataset.code;
    $("lab-test").dispatchEvent(new Event("input", { bubbles: true }));
    $("threshold").focus();
  }
});

function showChecks(checks) {
  for (const key of ["balanced", "shifted", "reference"]) {
    const span = $(key);
    if (checks[key] === true) {
      span.className = "pass";
      span.replaceChildren(icon("check"), key === "shifted" ? "Enabled" : "Passed");
    } else {
      span.className = "";
      span.textContent = key === "shifted" && checks[key] === false ? "Off" : "Unverified";
    }
  }
}

function visibleLab() {
  return study.catalog.labs.find((lab) => lab.code === $("lab-test").value);
}

function syncInputs() {
  const selected = $("diagnosis").value === "other";
  const custom = $("custom-diagnosis");
  custom.parentElement.hidden = !selected;
  custom.required = selected;
  custom.disabled = !selected;

  const drug = Boolean($("drug").value);
  const lab = visibleLab();
  const selectedLab = $("lab-test").selectedOptions[0].textContent;
  $("lab-test").title = selectedLab;
  $("lab-detail").textContent = selectedLab;
  $("lab-detail").hidden = !lab || selectedLab.length <= 16;
  $("unit").textContent = lab ? lab.unit : "";
  $("unit").classList.toggle("long-unit", Boolean(lab && lab.unit.length > 7));
  $("operator").disabled = $("threshold").disabled = !lab;
  $("min-age").disabled = !drug;
  $("timing").disabled = !drug || !lab;
  if ($("timing").disabled) $("timing").value = "any";
  $("min-days").disabled = $("timing").value !== "custom";
  $("min-days").parentElement.hidden = $("min-days").disabled;
  $("max-days").disabled = $("timing").value === "any";
  for (const key of ["min-age", "threshold", "min-days", "max-days"]) {
    if ($(key).disabled) $(key).value = "";
  }
  $("run").disabled = loading || !($("diagnosis").value || drug || lab);
  $("form-error").hidden = true;
  for (const field of $("criteria").querySelectorAll('[aria-invalid]')) {
    field.removeAttribute("aria-invalid");
    field.removeAttribute("aria-errormessage");
  }
  if (!loading && $("run").disabled) formError("Select a diagnosis, medication or lab test.");
  updatePreview(buildQuestion());
}

function restore() {
  const q = study.question;
  $("diagnosis").value = q.diagnosis;
  $("drug").value = q.drug;
  $("min-age").value = q.min_age;
  $("lab-test").value = q.lab;
  $("operator").value = q.op;
  $("threshold").value = q.threshold;
  $("timing").value = q.after ? "after" : "any";
  $("max-days").value = q.max_days ?? "";
  $("custom-diagnosis").value = "";
  syncInputs();
}

function buildQuestion() {
  // Omit inactive filters instead of sending empty strings or hidden values.
  const q = {};
  const diagnosis = $("diagnosis").value;
  if (diagnosis) {
    q.diagnosis = diagnosis === "other" ? $("custom-diagnosis").value.trim() : diagnosis;
  }
  if ($("drug").value) q.drug = $("drug").value;
  if (q.drug && $("min-age").value !== "") q.min_age = $("min-age").valueAsNumber;
  const lab = visibleLab();
  if (lab) {
    q.lab = lab.code;
    q.unit = lab.unit;
    q.op = $("operator").value;
    q.threshold = $("threshold").value.trim();
    if (q.drug && $("timing").value !== "any") {
      q.after = true;
      if ($("timing").value === "custom") q.min_days = $("min-days").valueAsNumber;
      else if ($("timing").value !== "after") q.min_days = Number($("timing").value);
      if ($("max-days").value !== "") q.max_days = $("max-days").valueAsNumber;
    }
  }
  return q;
}

const decimal = /^-?[0-9]{1,14}(?:\.[0-9]{1,10})?$/;
const code = /^[1-9][0-9]{5,17}$/;

// Only describe the active filters. This preview is local and sends no
// queries. Never echo free text or an unreviewed code outside its input.
function updatePreview(q) {
  const preview = $("preview");
  const preset = Object.entries(study.question).every(([key, value]) => q[key] === value)
    && Object.keys(q).length === Object.keys(study.question).length;
  $("result-heading").textContent = preset ? "Cohort result" : "Edited question";
  preview.hidden = preset || !Object.keys(q).length;
  preview.textContent = "";
  if (preview.hidden) return;
  const parts = [];
  if ("diagnosis" in q) {
    const term = study.catalog.diagnoses.find((item) => item.code === q.diagnosis);
    parts.push(term ? term.label + " (SNOMED " + term.code + ")" : "Custom diagnosis");
  }
  if (q.drug) {
    const age = q.min_age === undefined ? "any age" : "age " + q.min_age + "+";
    parts.push("First " + q.drug + " start at " + age);
  }
  if (q.lab) {
    const comparison = $("operator").selectedOptions[0].textContent.trim().split(/\s/)[0];
    const value = decimal.test(q.threshold) ? comparison + " " + q.threshold + " " + q.unit : "needs a value";
    const first = q.min_days ?? 1;
    let timing = "on any date";
    if (q.after) {
      if (!Number.isInteger(first)) timing = "needs a first day";
      else if (q.max_days !== undefined) timing = "on days " + first + "–" + q.max_days + " after start";
      else timing = "from day " + first + " after start";
    }
    parts.push(visibleLab().label + " (" + q.lab + ") " + value + " " + timing);
  }
  preview.textContent = parts.join(" · ");
}

function formError(message, field) {
  $("form-error").textContent = message;
  $("form-error").hidden = false;
  if (field) {
    $(field).setAttribute("aria-invalid", "true");
    $(field).setAttribute("aria-errormessage", "form-error");
    $(field).focus();
  }
}

function wholeNumber(id) {
  const field = $(id);
  return field.disabled || (field.validity.valid && /^\d*$/.test(field.value));
}

function validate(q) {
  if (!wholeNumber("min-age")) {
    return formError("Enter a whole age from 0 to 130, or leave age blank.", "min-age");
  }
  if (!wholeNumber("min-days")) {
    return formError("Enter a first day from 1 to 36,500 after the medication start.", "min-days");
  }
  if (!wholeNumber("max-days")) {
    return formError("Enter 1 to 36,500 whole days, or leave the window open.", "max-days");
  }
  if (q.max_days && q.min_days && q.max_days < q.min_days) {
    return formError("The last day must be on or after the first day.", "max-days");
  }
  if ("diagnosis" in q && !code.test(q.diagnosis)) {
    return formError("Use a 6–18 digit SNOMED code without leading zeros.", "custom-diagnosis");
  }
  if (q.lab && !q.threshold) return formError("Enter a value for the selected lab test.", "threshold");
  if (q.lab && !decimal.test(q.threshold)) {
    return formError("Enter a number with up to 14 whole digits and 10 decimal places.", "threshold");
  }
  return Boolean(q.diagnosis || q.drug || q.lab);
}

let copyTimer;
const notices = {
  pending: ["Checking…", "Evaluating your criteria and the release policy."],
  draft: ["Ready to run", "Your criteria changed. Run the query to check the new count."],
  withheld: ["Withheld", "Result withheld under the release policy."],
  invalid: ["Check criteria", "This question isn’t supported. Check the fields or restore the study."],
  unavailable: ["Unavailable", "The local study could not respond. Check the server and retry."]
};

function showResult(result) {
  clearTimeout(copyTimer);
  const status = released(result) ? "released" : Object.hasOwn(notices, result.status)
    ? result.status : "unavailable";
  const approved = status === "released";
  $("receipt").dataset.state = status;
  $("badge").hidden = !approved && status !== "withheld";
  $("badge").replaceChildren(approved ? icon("check") : icon("lock"), approved ? "Released" : "Protected");
  $("count").textContent = approved ? formatCount.format(result.count) : notices[status][0];
  $("count").classList.toggle("long", approved && result.count >= 1000);
  $("measure").textContent = approved ? "patients" : "";
  $("definition").textContent = approved ? result.definition : notices[status][1];
  $("receipt-id").textContent = approved ? result.receipt : "";
  $("copy").hidden = !approved;
  $("copy").querySelector("span").textContent = "Copy result";
  $("retry").hidden = status !== "unavailable";
}

function busy(value) {
  loading = value;
  $("criteria").disabled = value || !study;
  $("reset").disabled = value || !study;
  $("run").disabled = value || !study;
  $("run").querySelector("span").textContent = value ? "Checking…" : "Run query";
  $("receipt").setAttribute("aria-busy", String(value));
}

async function run(follow = true) {
  if (!study || loading) return;
  const q = buildQuestion();
  if (!validate(q)) return;
  busy(true);
  submitted = JSON.stringify(q);
  showResult({ status: "pending" });
  try {
    const result = await request("/api/count", q);
    if (!released(result) && !withheld(result) && result?.status !== "invalid") {
      throw new Error("Incomplete decision");
    }
    showResult(result);
  } catch {
    showResult({ status: "unavailable" });
  } finally {
    busy(false);
  }
  if (follow && !$("study").hidden && document.activeElement === document.body) {
    $("receipt").focus({ preventScroll: true });
    $("receipt").scrollIntoView({ block: "nearest" });
  }
}

async function loadStudy() {
  busy(true);
  showResult({ status: "pending" });
  try {
    const data = await request("/api/study");
    if (!validMinimum(data.minimum) || data.checks?.balanced !== true || data.checks.reference !== true
        || typeof data.checks.shifted !== "boolean") throw new Error("Study checks required");
    fillCatalog(data.catalog);
    showChecks(data.checks);
    document.querySelectorAll(".minimum").forEach((el) => { el.textContent = data.minimum; });
    study = data;
    restore();
  } catch {
    study = undefined;
    showChecks({});
    showResult({ status: "unavailable" });
  } finally {
    busy(false);
  }
  if (study) await run(false);
}

async function copyRelease() {
  if ($("receipt").dataset.state !== "released") return;
  const label = $("copy").querySelector("span");
  const receipt = $("receipt-id").textContent;
  const message = [$("count").textContent + " patients", $("definition").textContent, receipt].join("\n");
  try {
    await navigator.clipboard.writeText(message);
    if ($("receipt-id").textContent === receipt) label.textContent = "Copied";
  } catch {
    if ($("receipt-id").textContent === receipt) label.textContent = "Copy unavailable";
  }
  copyTimer = setTimeout(() => { label.textContent = "Copy result"; }, 2300);
}

const stages = [...document.querySelectorAll("#sequence li")];
const advance = $("advance");
const messages = [
  "A released answer now shapes the next check.",
  "Subtraction would isolate a small group.",
  "Both parts of the split meet the minimum. The study history is unchanged."
];
const buttons = ["Begin test", "Check follow-up", "Check wider split", "Run again"];
let test;
let stage = 0;

function renderFaults() {
  const container = $("fault-body");
  container.replaceChildren();
  for (const fault of test.faults) {
    const row = document.createElement("div");
    const text = document.createElement("div");
    const title = document.createElement("h3");
    const detail = document.createElement("p");
    row.className = "fault pass";
    title.textContent = fault.label;
    detail.textContent = fault.detail;
    text.append(title, detail);
    row.append(icon("check"), text);
    container.append(row);
  }
  $("verified").textContent = "Verified";
}

function verifiedDemo(data, minimum) {
  return data?.verified === true && Array.isArray(data.steps) && data.steps.length === 3
    && released(data.steps[0], minimum) && withheld(data.steps[1]) && released(data.steps[2], minimum)
    && Array.isArray(data.faults) && data.faults.length === 4
    && new Set(data.faults.map((fault) => fault?.label)).size === data.faults.length
    && data.faults.every((fault) => fault?.passed === true && typeof fault.label === "string"
      && fault.label.trim() && typeof fault.detail === "string" && fault.detail.trim());
}

async function advanceLab() {
  if (advance.getAttribute("aria-busy") === "true") return;
  const label = advance.querySelector("span");
  if (!test || stage === stages.length) {
    stage = 0;
    test = undefined;
    stages.forEach((item) => {
      delete item.dataset.state;
      item.querySelector("strong").textContent = "";
    });
    $("verified").textContent = "";
    $("fault-body").textContent = "";
    $("step-message").textContent = "Running the test in isolation…";
    advance.setAttribute("aria-busy", "true");
    label.textContent = "Checking…";
    try {
      const minimum = study?.minimum ?? (await request("/api/study")).minimum;
      const data = await request("/api/demo", {});
      if (!verifiedDemo(data, minimum)) throw new Error("Incomplete demonstration");
      test = data;
      renderFaults();
    } catch {
      $("step-message").textContent = "Could not verify this test. Check the local server and retry.";
      label.textContent = "Retry test";
      test = undefined;
      return;
    } finally {
      advance.removeAttribute("aria-busy");
    }
  }
  const item = stages[stage];
  const answer = test.steps[stage];
  const result = answer.status === "released" ? formatCount.format(answer.count) + " patients" : "Withheld";
  item.dataset.state = answer.status;
  item.querySelector("strong").textContent = result;
  $("step-message").textContent = result + ". " + messages[stage];
  stage++;
  label.textContent = buttons[stage];
}

// The diagram is a qualitative legend for A and B. It never receives
// memberships, cell sizes or a count for the withheld question.
const historyPanel = $("history-workspace");
const historyButton = $("history-advance");
const questions = [...$("history-questions").children];
const comparisons = document.querySelectorAll("#history-comparison dd");
let historyResult;

function verifiedHistory(data) {
  return data?.verified === true && validMinimum(data.minimum)
    && Array.isArray(data.steps) && data.steps.length === 3 && released(data.steps[0], data.minimum)
    && released(data.steps[1], data.minimum) && withheld(data.steps[2])
    && Array.isArray(data.pairwise) && data.pairwise.length === 2
    && data.pairwise[0] === true && data.pairwise[1] === true;
}

async function advanceHistory() {
  if (historyButton.hasAttribute("aria-busy")) return;
  const label = historyButton.querySelector("span");
  const message = $("history-message");
  if (!historyResult) {
    historyPanel.dataset.step = "0";
    questions.forEach((row) => {
      delete row.dataset.state;
      row.querySelector("strong").textContent = "";
    });
    comparisons.forEach((result) => { result.textContent = "Pending"; });
    historyButton.setAttribute("aria-busy", "true");
    message.textContent = "Checking the questions on a separate population…";
    label.textContent = "Checking…";
    try {
      const data = await request("/api/history-test", {});
      if (!verifiedHistory(data)) throw new Error("Unverified test");
      historyResult = data.steps;
    } catch {
      label.textContent = "Retry test";
      message.textContent = "Could not verify this test. Check the local server and retry.";
      return;
    } finally {
      historyButton.removeAttribute("aria-busy");
    }
  }
  const index = Number(historyPanel.dataset.step);
  const row = questions[index];
  const answer = historyResult[index];
  const output = answer.status === "released" ? formatCount.format(answer.count) + " patients" : "Withheld";
  row.querySelector("strong").textContent = output;
  row.dataset.state = answer.status;
  historyPanel.dataset.step = String(index + 1);
  if (index === 0) {
    message.textContent = "A released for " + output + ". Next, add the second question.";
    label.textContent = "Add medication";
  } else if (index === 1) {
    message.textContent = "B released for " + output + ". Four groups now matter.";
    label.textContent = "Check lab result";
  } else {
    comparisons.forEach((result, i) => {
      const permitted = i < 2;
      result.replaceChildren(icon(permitted ? "check" : "lock"), permitted ? "Permitted" : "Withheld");
    });
    message.textContent = "C passes both pairwise checks. The full history withholds it.";
    label.textContent = "Run again";
    historyResult = undefined;
    if (window.matchMedia("(max-width: 880px)").matches && !$("history").hidden) {
      historyButton.scrollIntoView({ block: "start" });
    }
  }
}

$("criteria").addEventListener("input", (event) => {
  if (event.target.id === "lab-test") $("threshold").value = "";
  syncInputs();
  if (submitted !== undefined && (submitted !== JSON.stringify(buildQuestion()) || !event.target.validity.valid)) {
    submitted = undefined;
    showResult({ status: "draft" });
  }
});
$("builder").addEventListener("submit", (event) => { event.preventDefault(); run(); });
$("reset").addEventListener("click", () => { restore(); run(); });
$("copy").addEventListener("click", copyRelease);
$("retry").addEventListener("click", () => study ? run() : loadStudy());
advance.addEventListener("click", advanceLab);
historyButton.addEventListener("click", advanceHistory);
document.querySelectorAll("[data-info]").forEach((button) => {
  button.addEventListener("click", () => { $("protocol").showModal(); });
});
document.querySelectorAll("dialog").forEach((dialog) => {
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
});

drawSeal();
window.addEventListener("hashchange", selectView);
selectView();
