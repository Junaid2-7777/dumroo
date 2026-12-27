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

function selectView() {
  const active = location.hash === "#lab" ? "lab" : "study";
  for (const key of ["study", "lab"]) {
    const tab = document.querySelector('nav a[href="#' + key + '"]');
    $(key).hidden = key !== active;
    if (key === active) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  document.title = $(active + "-title").textContent + " · Second Query";
  window.scrollTo(0, 0);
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

function released(result) {
  return result.status === "released" && study && Number.isSafeInteger(result.count)
    && result.count >= study.minimum && typeof result.definition === "string"
    && typeof result.receipt === "string";
}

function fillCatalog(catalog) {
  const option = (label, value) => new Option(label, value);
  $("diagnosis").replaceChildren(
    option("Any diagnosis", ""),
    ...catalog.diagnoses.map((d) => option(d.label + "  ·  SNOMED " + d.code, d.code)),
    option("Other SNOMED code…", "other")
  );
  $("drug").replaceChildren(
    option("Any medication", ""),
    ...catalog.drugs.map((d) => option(d.charAt(0).toUpperCase() + d.slice(1), d))
  );
  $("lab-test").replaceChildren(
    option("Any lab test", ""),
    ...catalog.labs.map((lab) => option(lab.label.includes(lab.code) ? lab.label : lab.label + "  ·  " + lab.code, lab.code))
  );
}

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
  $("unit").textContent = lab ? lab.unit : "";
  $("unit").classList.toggle("long-unit", Boolean(lab && lab.unit.length > 7));
  $("operator").disabled = $("threshold").disabled = !lab;
  $("min-age").disabled = !drug;
  $("timing").disabled = !drug || !lab;
  if ($("timing").disabled) $("timing").value = "any";
  $("max-days").disabled = $("timing").value === "any";
  for (const key of ["min-age", "threshold", "max-days"]) {
    if ($(key).disabled) $(key).value = "";
  }
  $("run").disabled = loading || !($("diagnosis").value || drug || lab);
  $("form-error").hidden = true;
  if (!loading && $("run").disabled) formError("Select a diagnosis, medication or lab test.");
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
      if ($("timing").value !== "after") q.min_days = Number($("timing").value);
      if ($("max-days").value !== "") q.max_days = $("max-days").valueAsNumber;
    }
  }
  return q;
}

function formError(message, field) {
  $("form-error").textContent = message;
  $("form-error").hidden = false;
  if (field) $(field).focus();
}

function validate(q) {
  if (q.max_days && q.min_days && q.max_days < q.min_days) {
    return formError("The last day must be on or after the first day.", "max-days");
  }
  if ("diagnosis" in q && !/^[1-9][0-9]{5,17}$/.test(q.diagnosis)) {
    return formError("Use a 6–18 digit SNOMED code without leading zeros.", "custom-diagnosis");
  }
  if (q.lab && !/^-?[0-9]{1,14}(?:\.[0-9]{1,10})?$/.test(q.threshold)) {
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
    showResult(await request("/api/count", q));
  } catch {
    showResult({ status: "unavailable" });
  } finally {
    busy(false);
  }
  if (follow && !$("study").hidden && window.matchMedia("(max-width: 880px)").matches) {
    $("receipt").focus({ preventScroll: true });
    $("receipt").scrollIntoView({ block: "start" });
  }
}

async function loadStudy() {
  busy(true);
  showResult({ status: "pending" });
  try {
    const data = await request("/api/study");
    if (!Number.isSafeInteger(data.minimum) || data.minimum < 1) throw new Error("Minimum required");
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
  "The policy checks the questions together.",
  "The study history is unchanged."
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
    row.className = fault.passed ? "fault pass" : "fault fail";
    title.textContent = fault.label;
    detail.textContent = fault.passed ? fault.detail : "Check failed. Review the test run.";
    text.append(title, detail);
    row.append(icon(fault.passed ? "check" : "cross"), text);
    container.append(row);
  }
  $("verified").textContent = test.verified ? "Verified" : "Review";
  $("verified").classList.toggle("fail", !test.verified);
}

async function advanceLab() {
  if (advance.disabled) return;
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
    advance.disabled = true;
    label.textContent = "Checking…";
    try {
      if (!study) await loadStudy();
      if (!study) throw new Error("Study unavailable");
      const data = await request("/api/demo", {});
      if (data.steps?.length !== stages.length || !Array.isArray(data.faults)) {
        throw new Error("Incomplete demonstration");
      }
      test = data;
      renderFaults();
    } catch {
      $("step-message").textContent = "The test could not run. Check the local server and retry.";
      label.textContent = "Retry test";
      test = undefined;
      return;
    } finally {
      advance.disabled = false;
    }
  }
  const item = stages[stage];
  const answer = test.steps[stage];
  const status = released(answer) ? "released" : answer.status === "withheld" ? "withheld" : "unavailable";
  const result = status === "released" ? formatCount.format(answer.count) + " patients"
    : status === "withheld" ? "Withheld" : "Unavailable";
  item.dataset.state = status;
  item.querySelector("strong").textContent = result;
  $("step-message").textContent = result + ". " + (test.verified ? messages[stage] : "Review the test outcome.");
  stage++;
  label.textContent = buttons[stage];
}

$("criteria").addEventListener("input", (event) => {
  if (event.target.id === "lab-test") $("threshold").value = "";
  syncInputs();
  if (submitted !== undefined && submitted !== JSON.stringify(buildQuestion())) {
    submitted = undefined;
    showResult({ status: "draft" });
  }
});
$("builder").addEventListener("submit", (event) => { event.preventDefault(); run(); });
$("reset").addEventListener("click", () => { restore(); run(); });
$("copy").addEventListener("click", copyRelease);
$("retry").addEventListener("click", () => study ? run() : loadStudy());
advance.addEventListener("click", advanceLab);
document.querySelectorAll("[data-info]").forEach((button) => {
  button.addEventListener("click", () => { $("protocol").showModal(); });
});
$("protocol").addEventListener("click", (event) => {
  if (event.target === $("protocol")) $("protocol").close();
});

drawSeal();
window.addEventListener("hashchange", selectView);
selectView();
loadStudy();
