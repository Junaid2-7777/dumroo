"use client";

import { useEffect, useRef, useState } from "react";
import { Arrow, Identity } from "./marks";

const sections = [
  ["study", "Study"],
  ["benchmarks", "Benchmarks"],
  ["privacy", "Privacy"],
];

export function ChapterBar() {
  const [current, setCurrent] = useState("study");
  const bar = useRef(null);
  useEffect(() => {
    const pages = sections.map(([id]) => document.getElementById(id));
    let frame = 0;
    function measure() {
      frame = 0;
      const focus = innerHeight * 0.36;
      const first = pages[0].getBoundingClientRect().top;
      const last = pages.at(-1).getBoundingClientRect().bottom;
      const progress = (focus - first) / (last - first);
      bar.current.style.setProperty("--read", Math.max(0, Math.min(progress, 1)));
      const section = pages.find((el) => el.getBoundingClientRect().bottom > focus);
      setCurrent(section?.id ?? "privacy");
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(measure);
    }
    measure();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      cancelAnimationFrame(frame);
    };
  }, []);
  return (
    <div className="rail" ref={bar} role="navigation" aria-label="Explore the study">
      <div className="frame">
        <Identity />
        <div>
          {sections.map(([id, label]) => (
            <a key={id} href={"#" + id} aria-current={current === id ? "location" : undefined}>
              {label}
            </a>
          ))}
        </div>
        <a href="/workbench.html#sandbox">
          Sandbox <Arrow />
        </a>
      </div>
    </div>
  );
}

const descriptions = {
  patients: "The import kept every patient record. Each person counts once in the study.",
  conditions: "A type 2 diabetes diagnosis can occur at any point in the record.",
  medications:
    "Every prescription matched a reviewed product. Combination drugs contribute one fact per ingredient.",
  observations:
    "The study checks HbA1c in percent and compares calendar days, even when a result includes a time.",
};
const number = (n) => n.toLocaleString("en-US");

export function SourceChart({ rows, total }) {
  const [selection, setSelection] = useState("medications");
  const row = rows[selection];
  const data = Object.entries(rows);
  return (
    <div data-in className="inventory">
      <div className="stream" aria-hidden="true">
        {data.map(([name, file]) => (
          <i
            key={name}
            className={selection === name ? "lit" : ""}
            style={{ flexGrow: file.input }}
          />
        ))}
      </div>
      <div className="sources" role="group" aria-label="Explore each source file">
        {data.map(([name, file]) => (
          <button
            type="button"
            key={name}
            onClick={() => setSelection(name)}
            aria-pressed={selection === name}
            aria-controls="source-detail"
          >
            <span>
              <i />
              {name}
              <Arrow down />
            </span>
            <strong>{number(file.input)}</strong>
          </button>
        ))}
      </div>
      <div id="source-detail" aria-live="polite" aria-atomic="true">
        <div key={selection}>
          <b className="mono">{selection}.csv</b>
          <span>
            {((100 * row.input) / total).toFixed(2)}% of input rows · {number(row.facts)} stored
            facts
          </span>
          <p>{descriptions[selection]}</p>
        </div>
      </div>
    </div>
  );
}

const thresholds = ["5.7", "6", "7"];
const captions = [
  "The first count divides the 40 cases into two groups of 20. Both meet the minimum of 10.",
  "The next count would reveal a group smaller than 10. The previous answer stays on record.",
  "The wider split leaves every nonempty group at or above 10, so the count can be shared.",
];

export function Experiment({ steps }) {
  const [selected, setSelected] = useState(1);
  const step = steps[selected];
  const released = step.status === "released";
  return (
    <div className="experiment" data-in>
      <div className="snapshot" aria-hidden="true">
        <div className="mono">
          40 cases <i /> Recorded decisions
        </div>
        <div className="constellation" key={selected}>
          {Array.from({ length: 40 }, (_, i) => (
            <i
              key={i}
              className={released && i < step.count ? "lit" : ""}
              style={{ "--n": i % 10 }}
            />
          ))}
          {!released && (
            <span>
              <svg
                width="22"
                height="22"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
              >
                <rect x="4.5" y="10" width="15" height="11" rx="2" />
                <path d="M7.5 10V7a4.5 4.5 0 0 1 9 0v3M12 14v3" />
              </svg>
              Withheld
            </span>
          )}
        </div>
      </div>
      <div className="choices" role="group" aria-label="Review the three HbA1c thresholds in order">
        {steps.map((s, i) => (
          <button
            type="button"
            key={i}
            onClick={() => setSelected(i)}
            aria-pressed={selected === i}
            aria-controls="decision"
          >
            <span>HbA1c &gt; {thresholds[i]}%</span>
            <b>{s.status === "released" ? s.count + " patients" : "Withheld"}</b>
          </button>
        ))}
      </div>
      <div id="decision" aria-live="polite" aria-atomic="true">
        <p key={selected}>{captions[selected]}</p>
      </div>
    </div>
  );
}
