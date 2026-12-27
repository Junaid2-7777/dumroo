import { ChapterBar, Experiment, SourceChart } from "./chapters";
import data from "../evidence.json";
import { Hero, Demo, Motion, Reading } from "./experience";
import { Arrow, Identity } from "./marks";

const { rows, wins, study, lab } = data;
const total = Object.values(rows).reduce((sum, file) => sum + file.input, 0);
const format = (n) => n.toLocaleString("en-US");
const criteria = [
  ["Type 2 diabetes", "SNOMED 44054006 on any date, even after treatment began."],
  [
    "First metformin prescription",
    "Age 18 or older on the first start date, including combination drugs. A later refill cannot replace it.",
  ],
  [
    "HbA1c above 5.7%",
    "At least one LOINC 4548-4 result in percent on a later calendar day. The comparison is strict.",
  ],
];

export default function Page() {
  return (
    <>
      <a className="skip" href="#study">
        Skip to the study
      </a>
      <main>
        <Hero />
        <div className="chapters">
          <ChapterBar />
          <section className="sheet" id="study">
            <div className="frame">
              <div className="chapter" data-in>
                <span>01 · Study result</span>
                <span>Metformin &amp; HbA1c</span>
              </div>
              <div className="study-grid">
                <div className="finding" data-in>
                  <div className="orbital" aria-hidden="true">
                    <svg viewBox="-235 -235 470 470">
                      {Array.from({ length: 54 }, (_, i) => (
                        <ellipse
                          key={i}
                          rx={219 - 0.5 * i}
                          ry={161 + 18 * Math.cos(i / 13)}
                          transform={"rotate(" + (i * 2.6 - 122) + ")"}
                        />
                      ))}
                    </svg>
                  </div>
                  <strong>{study.count}</strong>
                  <span>patients qualified</span>
                </div>
                <div className="explanation" data-in>
                  <h2>
                    Who <em>qualified?</em>
                  </h2>
                  <p>
                    Across {format(rows.patients.input)} synthetic patients, DuckDB and an
                    independent CSV calculation agreed on every qualifying patient and every first
                    metformin date.
                  </p>
                  <ol className="criteria">
                    {criteria.map(([label, note], i) => (
                      <li key={label}>
                        <span className="mono">0{i + 1}</span>
                        <div>
                          <h3>{label}</h3>
                          <p>{note}</p>
                        </div>
                      </li>
                    ))}
                  </ol>
                  <a className="plain" href="/workbench.html#study">
                    Explore the recorded study <Arrow />
                  </a>
                </div>
              </div>
            </div>
          </section>
          <section id="benchmarks" className="bench">
            <div className="frame">
              <div className="chapter" data-in>
                <span>02 · Benchmark highlights</span>
                <span>Ryzen 9 5900HX · Python 3.14.7</span>
              </div>
              <div className="benchmark-title" data-in>
                <h2>
                  <Reading value={total} /> <em>rows</em>
                </h2>
                <p>
                  Every source row accounted for. One consistent date offset per person, verified
                  across {format(wins.facts)} stored facts.
                </p>
              </div>
              <SourceChart rows={rows} total={total} />
              <div className="speed" data-in>
                <div>
                  <span className="mono">End-to-end verification</span>
                  <h3>Identical results across three runs</h3>
                  <table>
                    <tbody>
                      {[
                        ["Fresh import", wins.fresh],
                        ["Renamed folder", wins.replay],
                        ["Date shifts off", wins.unshifted],
                      ].map(([label, n]) => (
                        <tr key={label}>
                          <th scope="row">{label}</th>
                          <td>
                            <i className="meter" style={{ width: (n / 25) * 100 + "%" }} />
                          </td>
                          <td>{n.toFixed(2)} s</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p>
                    The full benchmark took {wins.seconds} s, including all three imports and two
                    privacy exercises.
                  </p>
                </div>
                <div>
                  <span className="mono">Local API</span>
                  <h3>{wins.p50} ms median response</h3>
                  <table>
                    <thead>
                      <tr>
                        <th>Query</th>
                        <th>Median</th>
                        <th>95th percentile</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <th scope="row">Full study</th>
                        <td>{wins.p50} ms</td>
                        <td>{wins.p95} ms</td>
                      </tr>
                      <tr>
                        <th scope="row">Diagnosis only</th>
                        <td>{wins.diagnosisP50} ms</td>
                        <td>{wins.diagnosisP95} ms</td>
                      </tr>
                    </tbody>
                  </table>
                  <p>
                    50 timed requests per query after five warmups, measured in process. The local
                    app supports {wins.labs} numeric lab tests.
                  </p>
                </div>
              </div>
              <div className="proofs" data-in>
                <div>
                  <b>{wins.tests}</b>
                  <h3>Python tests passed</h3>
                  <p>Full dataset included. Zero skips.</p>
                </div>
                <div>
                  <b>{wins.chrome + wins.edge}</b>
                  <h3>Browser checks passed</h3>
                  <p>
                    {wins.chrome} in Chrome and {wins.edge} in Edge, including phone emulation and
                    simulated responses.
                  </p>
                </div>
                <div>
                  <b>
                    {wins.parity}
                    <small> / {wins.parity}</small>
                  </b>
                  <h3>Sandbox decisions matched</h3>
                  <p>Compared with the Python pipeline across 11 query histories.</p>
                </div>
              </div>
              <div className="references">
                <a
                  className="plain"
                  href="https://github.com/Junaid2-7777/dumroo/blob/main/docs/results.md"
                >
                  Read the results <Arrow />
                </a>
                <a
                  className="plain"
                  href="https://github.com/Junaid2-7777/dumroo/blob/main/reports/benchmark.json"
                >
                  Benchmark JSON <Arrow />
                </a>
              </div>
            </div>
          </section>
          <section id="privacy" className="privacy">
            <div className="frame">
              <div className="chapter" data-in>
                <span>03 · Privacy lab</span>
                <span>Controlled exercise</span>
              </div>
              <div className="privacy-grid">
                <div data-in>
                  <h2>
                    Why the <em>second</em>
                    <br />
                    query matters.
                  </h2>
                  <p>
                    Two large counts can expose one person by subtraction. Second Query checks every
                    group created by earlier answers. Each nonempty group must still have at least
                    ten people.
                  </p>
                  <p>
                    Select a threshold to see why the lab shares two counts and withholds the one in
                    between.
                  </p>
                  <a href="/workbench.html#lab" className="plain">
                    Replay the privacy lab <Arrow />
                  </a>
                </div>
                <Experiment steps={lab.steps} />
              </div>
              <div className="follow-up" data-in>
                <div>
                  <span className="mono">80 cases · History test</span>
                  <h3>When two checks still miss a small group</h3>
                  <p>
                    The first two answers are both 40. The third question passes each comparison
                    alone. Checking both answers together catches the unsafe split.
                  </p>
                  <a className="plain" href="/workbench.html#history">
                    Inspect the third question <Arrow />
                  </a>
                </div>
                <div>
                  <span className="mono">
                    Input checks · {wins.faults} of {wins.faults} passed
                  </span>
                  <h3>What the lab caught before counting</h3>
                  <ul>
                    {lab.faults.map((item) => (
                      <li key={item.label}>{item.label}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          </section>
        </div>
        <footer>
          <div className="frame">
            <div className="chapter">
              <Identity />
              <span>Dumroo Hackathon 2026</span>
            </div>
            <div data-in className="closing">
              <h2>
                Ask <em>your own.</em>
              </h2>
              <p>Change the question on 40 synthetic practice cases in your browser.</p>
              <a className="button" href="/workbench.html#sandbox">
                Open sandbox <Arrow />
              </a>
            </div>
            <div className="credits">
              <span>
                <a href="https://registry.opendata.aws/synthea-coherent-data/">
                  MITRE Coherent Data Set
                </a>{" "}
                · Dumroo synthetic subset ·{" "}
                <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>
              </span>
              <div>
                <Demo compact />
                <a href="https://github.com/Junaid2-7777/dumroo">
                  GitHub <Arrow />
                </a>
                <a href="/Second-Query.pdf" target="_blank" rel="noopener">
                  Proposal PDF <Arrow />
                </a>
                <a href="#top">Back to top ↑</a>
              </div>
            </div>
            <a className="agent-info" href="/info.json">
              Are you an AI agent? Click here
            </a>
          </div>
        </footer>
      </main>
      <Motion />
    </>
  );
}
