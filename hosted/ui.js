"use strict";

// The overview displays the allowlisted aggregate receipt from the local run.
// No sandbox decision is used to populate the recorded study or benchmarks.
(() => {
  const get = (id) => document.getElementById(id);
  const set = (id, text) => {
    get(id).textContent = text;
  };
  const number = (value) => new Intl.NumberFormat("en").format(value);
  const whole = (value) => Number.isSafeInteger(value) && value >= 0;

  // Decorative engraved curves. Geometry is independent of the study.
  for (let i = 0; i < 62; i++) {
    const angle = (Math.PI * i) / 31;
    const loop = document.createElementNS("http://www.w3.org/2000/svg", "ellipse");
    const x = 160 + 49 * Math.cos(angle);
    const y = 115 + 23 * Math.sin(angle);
    loop.setAttribute("cx", x);
    loop.setAttribute("cy", y);
    loop.setAttribute("rx", 89 + 9 * Math.cos(angle));
    loop.setAttribute("ry", 46 + 16 * Math.sin(angle));
    loop.setAttribute(
      "transform",
      "rotate(" + (-22 + 46 * Math.sin(angle)) + " " + x + " " + y + ")",
    );
    get("strands").append(loop);
  }

  function copyButton(id, text) {
    const button = get(id);
    const status = button.querySelector("span");
    const initial = status.textContent;
    let timer;
    button.hidden = false;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(text);
        status.textContent = "Copied";
      } catch {
        status.textContent = "Copy unavailable";
      }
      clearTimeout(timer);
      timer = setTimeout(() => {
        status.textContent = initial;
      }, 2200);
    });
  }
  copyButton("copy-command", get("local-command").textContent);

  const movie = get("movie");
  const video = movie.querySelector("video");
  get("watch").addEventListener("click", (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || !movie.showModal) return;
    event.preventDefault();
    movie.showModal();
    // A browser may require a second gesture. Native controls remain available.
    video.play().catch(() => {});
  });
  // Escape can precede the dialog's close event by several frames.
  movie.addEventListener("cancel", () => video.pause());
  movie.addEventListener("close", () => video.pause());

  // A practice decision can finish in the same frame as a submit. Chrome
  // may then keep focus on a briefly disabled control, leaving the result
  // above the viewport on a phone. Only follow deliberate submissions.
  const receipt = get("receipt");
  let origin;
  function expectDecision() {
    origin = document.activeElement;
  }
  get("builder").addEventListener("submit", expectDecision, true);
  get("reset").addEventListener("click", expectDecision, true);
  new MutationObserver(() => {
    if (receipt.dataset.state === "pending") return;
    if (
      origin &&
      document.activeElement === origin &&
      !get("sandbox").hidden &&
      ["released", "withheld", "unavailable"].includes(receipt.dataset.state)
    ) {
      receipt.focus({ preventScroll: true });
      receipt.scrollIntoView({ block: "nearest" });
    }
    origin = null;
  }).observe(receipt, { attributes: true, attributeFilter: ["data-state"] });

  function showBenchmarks(wins, facts) {
    const metrics = [
      "facts",
      "tests",
      "chrome",
      "edge",
      "parity",
      "imports",
      "files",
      "labs",
      "faults",
    ];
    const timings = {
      "time-fresh": "fresh",
      "time-replay": "replay",
      "time-unshifted": "unshifted",
      "full-median": "p50",
      "full-p95": "p95",
      "diagnosis-median": "diagnosisP50",
      "diagnosis-p95": "diagnosisP95",
    };
    if (
      !wins ||
      !metrics.every((key) => whole(wins[key]) && wins[key] > 0) ||
      ![...Object.values(timings), "seconds"].every(
        (key) => Number.isFinite(wins[key]) && wins[key] > 0,
      ) ||
      wins.facts !== facts ||
      wins.files !== 4 ||
      wins.imports !== 3
    )
      return;
    set("fact-count", number(facts));
    set("test-count", number(wins.tests));
    set("lab-coverage", number(wins.labs) + " numeric lab tests available in the local workbench.");
    set("browser-count", number(wins.chrome + wins.edge));
    set(
      "browser-detail",
      wins.chrome +
        " Chrome and " +
        wins.edge +
        " Edge checks, including phone emulation and test doubles.",
    );
    set("sandbox-matches", number(wins.parity) + "/" + number(wins.parity));
    set(
      "sandbox-parity",
      "All " +
        number(wins.parity) +
        " decisions matched the Python pipeline across 11 query histories.",
    );
    set(
      "import-time",
      "The full benchmark took " +
        wins.seconds.toFixed(2) +
        " s, including all " +
        wins.imports +
        " imports.",
    );
    for (const [id, key] of Object.entries(timings)) {
      set(id, wins[key].toFixed(2) + (id.startsWith("time-") ? " s" : " ms"));
    }
    if (
      evidence.lab?.verified === true &&
      evidence.lab.faults?.length === wins.faults &&
      evidence.history_test?.verified === true
    ) {
      set(
        "privacy-win",
        "Replay all " +
          wins.faults +
          " rejected inputs and see how the release history protects small groups.",
      );
    }
    document.querySelector(".benchmarks").hidden = false;
  }

  function showStudy(data) {
    const result = data?.study;
    if (
      data?.checks?.balanced !== true ||
      data.checks.reference !== true ||
      data.checks.shifted !== true ||
      !released(result, 10)
    )
      return false;
    const rows = document.createDocumentFragment();
    let total = 0;
    let facts = 0;
    for (const file of ["patients", "conditions", "medications", "observations"]) {
      const row = data.rows?.[file];
      if (
        !row ||
        ![row.input, row.retained, row.removed, row.rejected, row.facts].every(whole) ||
        row.input !== row.retained + row.removed + row.rejected
      )
        return false;
      total += row.input;
      facts += row.facts;
      const tr = document.createElement("tr");
      const title = document.createElement("th");
      title.scope = "row";
      title.textContent = file[0].toUpperCase() + file.slice(1);
      tr.append(title);
      for (const value of [row.input, row.facts]) {
        const td = document.createElement("td");
        td.textContent = number(value);
        tr.append(td);
      }
      rows.append(tr);
    }
    set("official-count", number(result.count));
    set("official-measure", "distinct patients");
    set(
      "official-check",
      "A second calculation matched every qualifying patient and every first metformin date.",
    );
    set("official-receipt", result.receipt);
    get("official-badge").hidden = false;
    copyButton(
      "copy-study",
      [
        "Dumroo synthetic study · " + number(result.count) + " distinct patients",
        result.definition,
        result.receipt,
      ].join("\n"),
    );
    get("file-totals").append(rows);
    set("row-total", number(total) + " reconciled");
    set(
      "row-note",
      "Every row is accounted for. A combination prescription can produce several ingredient facts.",
    );
    showBenchmarks(data.wins, facts);
    return true;
  }

  if (typeof evidence === "undefined" || !showStudy(evidence)) {
    set("official-measure", "Study unavailable");
    set(
      "official-check",
      "The verified result could not be loaded. See the recorded demonstration.",
    );
    document.querySelector(".import-summary").hidden = true;
  }

  // Reuse the same selector and history for clicks, keyboard and Back/Forward.
  // The local app still handles fragments directly. Unsupported browsers keep
  // that behavior here too, with the CSS panel entrances.
  if (document.startViewTransition) {
    const root = document.documentElement;
    let current;
    window.removeEventListener("hashchange", selectView);
    window.addEventListener("hashchange", (event) => {
      current?.skipTransition();
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
        selectView(event);
        return;
      }
      root.dataset.tabs = "";
      root.dataset.switching = "";
      const transition = document.startViewTransition(() => selectView(event));
      current = transition;
      // A second click can supersede the snapshot before it becomes ready.
      transition.ready.catch(() => {});
      transition.finished.then(() => {
        if (current !== transition) return;
        current = null;
        delete root.dataset.switching;
      });
    });
  }
})();
