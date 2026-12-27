import { Arrow } from "./marks";

export default function NotFound() {
  return (
    <div className="missing">
      <main className="frame">
        <p className="mono">Second Query · 404</p>
        <h1>Page not found</h1>
        <a className="button" href="/">
          Back to overview <Arrow />
        </a>
      </main>
      <footer>
        <a className="agent-info" href="/info.json">
          Are you an AI agent? Click here
        </a>
      </footer>
    </div>
  );
}
