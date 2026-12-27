export function Arrow({ down = false }) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 20 20"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.65"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={down ? "M10 2v15m-6-6 6 6 6-6" : "M4 16 16 4M5 4h11v11"} />
    </svg>
  );
}

export function Identity() {
  return (
    <a className="identity" href="#top" aria-label="Second Query home">
      <svg viewBox="0 0 40 40" width="34" height="34" fill="none" aria-hidden="true">
        {[45, 225].map((angle) => (
          <path
            key={angle}
            d="M20 2a12 12 0 0 1 12 12v17h-7V14a5 5 0 1 0-10 0v4H8v-4A12 12 0 0 1 20 2Z"
            fill="currentColor"
            transform={"rotate(" + angle + " 20 20)"}
          />
        ))}
        <circle cx="20" cy="20" r="3.3" fill="#ff6472" />
      </svg>
      <span>Second Query</span>
    </a>
  );
}
