"use strict";

// Educational browser exercise only. This script never loads clinical files,
// sends requests or persists a record. Reloading starts a fresh exercise.
(() => {
  const minimum = 10;
  const catalog = {
    diagnoses: [
      { code: "44054006", label: "Diabetes" },
      { code: "15777000", label: "Prediabetes" }
    ],
    drugs: ["aspirin", "metformin"],
    labs: [{ code: "4548-4", label: "HbA1c", unit: "%" }]
  };
  const preset = {
    diagnosis: "44054006", drug: "metformin", min_age: 18,
    lab: "4548-4", unit: "%", op: "gt", threshold: "5.7", after: true
  };
  const symbols = { gt: ">", gte: ">=", lt: "<", lte: "<=", eq: "=" };
  const fields = new Set([...Object.keys(preset), "min_days", "max_days"]);
  const universe = Array.from({ length: 40 }, (_, i) => i);
  let cells = [universe];

  // The same measurement groups as secondquery.fixtures._measurement.
  // Vary the age, diagnosis, drug and day to make follow-up questions useful.
  function measurement(i) {
    if (i < 10) return "8";
    if (i < 19) return "6.5";
    return i === 19 ? "5.8" : "5.5";
  }

  // Compare fixed-point integers at the local DECIMAL(24,10) precision.
  // The workbench supplies strings, preserving every typed decimal place.
  function decimal(value) {
    if (typeof value === "number" && Number.isFinite(value)) {
      const text = String(value).includes("e-") ? value.toFixed(10) : String(value);
      if (Number(text) !== value) return null;
      value = text;
    }
    if (typeof value !== "string" || !/^-?[0-9]{1,14}(?:\.[0-9]{1,10})?$/.test(value)) return null;
    const [whole, fraction = ""] = value.replace(/^-/, "").split(".");
    const magnitude = BigInt(whole + fraction.padEnd(10, "0"));
    const negative = value.startsWith("-") && magnitude !== 0n;
    const tail = fraction.replace(/0+$/, "");
    return {
      scaled: negative ? -magnitude : magnitude,
      text: (negative ? "-" : "") + BigInt(whole).toString() + (tail ? "." + tail : "")
    };
  }

  function object(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }

  function inRange(value, low, high) {
    return Number.isInteger(value) && value >= low && value <= high;
  }

  function validate(body) {
    if (!object(body) || Object.keys(body).some(key => !fields.has(key))) return null;
    const q = { after: false, ...body };
    if (!q.diagnosis && !q.drug && !q.lab) return null;
    if (q.diagnosis != null && !catalog.diagnoses.some(d => d.code === q.diagnosis)) return null;
    if (q.drug != null) {
      if (typeof q.drug !== "string" || q.drug.length > 100) return null;
      q.drug = q.drug.trim().toLowerCase();
      if (!catalog.drugs.includes(q.drug)) return null;
    }
    if (q.min_age != null && (!q.drug || !inRange(q.min_age, 0, 130))) return null;
    if ([q.lab, q.unit, q.op, q.threshold].some(x => x != null)) {
      if (q.lab !== "4548-4" || q.unit !== "%" || typeof q.op !== "string"
        || !Object.hasOwn(symbols, q.op)) return null;
      q.threshold = decimal(q.threshold);
      if (!q.threshold) return null;
    }
    if (typeof q.after !== "boolean" || (q.after && !(q.drug && q.lab))) return null;
    for (const bound of [q.min_days, q.max_days]) {
      if (bound != null && (!q.after || !inRange(bound, 1, 36500))) return null;
    }
    if (q.max_days != null && (q.min_days ?? 1) > q.max_days) return null;
    return q;
  }

  function matches(i, q) {
    if (q.diagnosis && q.diagnosis !== (i < 30 ? "44054006" : "15777000")) return false;
    if (q.drug && q.drug !== (i < 30 ? "metformin" : "aspirin")) return false;
    if (q.min_age != null && (i < 30 ? 35 : 17) < q.min_age) return false;
    if (!q.lab) return true;
    const day = i % 2 === 0 ? 30 : 120;
    if (q.after && (day < (q.min_days ?? 1) || day > (q.max_days ?? Infinity))) return false;
    const value = decimal(measurement(i)).scaled;
    const target = q.threshold.scaled;
    switch (q.op) {
      case "gt": return value > target;
      case "gte": return value >= target;
      case "lt": return value < target;
      case "lte": return value <= target;
      case "eq": return value === target;
    }
  }

  function describe() {
    // Check this exercise's partition and preset only. The hosted version
    // uses relative days and performs no import, shifting or CSV verification.
    const ordinals = cells.flat();
    const seen = new Set(ordinals);
    const q = validate(preset);
    const checks = {
      balanced: ordinals.length === universe.length && universe.every(i => seen.has(i)),
      reference: universe.every(i => matches(i, q) === (i < 30 && Number(measurement(i)) > 5.7)),
      shifted: false
    };
    return structuredClone({ question: preset, catalog, minimum, checks });
  }

  function definition(q) {
    const parts = ["Practice cohort"];
    if (q.diagnosis) parts.push(catalog.diagnoses.find(d => d.code === q.diagnosis).label + " at any time");
    if (q.drug) {
      const age = q.min_age == null ? "" : " at age " + q.min_age + "+";
      parts.push("First " + q.drug + " start" + age);
    }
    if (q.lab) {
      let lab = "HbA1c " + symbols[q.op] + " " + q.threshold.text + " %";
      if (q.after) {
        const first = q.min_days ?? 1;
        if (q.max_days != null) lab += " on days " + first + "–" + q.max_days + " after start";
        else if (first > 1) lab += " at least " + first + " days after start";
        else lab += " on a later day";
      }
      parts.push(lab);
    }
    return parts.join(" · ");
  }

  async function count(q) {
    const label = definition(q);
    const bytes = new TextEncoder().encode("practice-partition-v1/" + label);
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    const receipt = "SQ-" + Array.from(new Uint8Array(digest, 0, 4),
      byte => byte.toString(16).padStart(2, "0")).join("").toUpperCase();

    // No await inside this section. Concurrent calls see every earlier commit.
    // Check every intersection and its complement before changing any state.
    const next = [];
    let total = 0;
    for (const cell of cells) {
      const inside = [], outside = [];
      for (const i of cell) (matches(i, q) ? inside : outside).push(i);
      total += inside.length;
      for (const part of [outside, inside]) {
        if (part.length === 0) continue;
        if (part.length < minimum) return { status: "withheld" };
        next.push(part);
      }
    }
    if (total < minimum) return { status: "withheld" };
    cells = next;
    return { status: "released", count: total, definition: label, receipt };
  }

  globalThis.practiceRequest = async function practiceRequest(path, body) {
    if (path === "/api/study" && body === undefined) return describe();
    if (path === "/api/count") {
      const q = validate(body);
      return q ? count(q) : { status: "invalid" };
    }
    if ((path === "/api/demo" || path === "/api/history-test")
      && object(body) && Object.keys(body).length === 0) {
      const replay = path === "/api/demo" ? evidence.lab : evidence.history_test;
      if (replay?.verified === true) return structuredClone(replay);
      return { status: "unavailable" };
    }
    return { status: "invalid" };
  };
})();
