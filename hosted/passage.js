"use strict";

(() => {
  const root = document.documentElement;
  const travel = performance.getEntriesByType("navigation")[0]?.type;
  if (travel === "back_forward" || location.hash === "#top") {
    root.dataset.returning = "";
  }
  window.addEventListener("pagehide", () => {
    root.dataset.returning = "";
  });
  if ("onpagereveal" in window && "CSSViewTransitionRule" in window) return;

  // Preserve ordinary browser navigation, including fragments, modified clicks,
  // history restoration and new tabs. Never persist the practice session.
  let pending;
  const restore = () => {
    clearTimeout(pending);
    delete root.dataset.departing;
  };
  window.addEventListener("pagehide", restore);
  window.addEventListener("pageshow", restore);
  document.addEventListener("click", (event) => {
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.altKey ||
      event.shiftKey ||
      matchMedia("(prefers-reduced-motion: reduce)").matches
    )
      return;
    const link = event.target.closest?.("a[href]");
    if (!link || link.target || link.hasAttribute("download")) return;
    const destination = new URL(link.href);
    const target = location.pathname === "/" ? "/workbench.html" : "/";
    if (destination.origin !== location.origin || destination.pathname !== target) return;
    event.preventDefault();
    restore();
    root.dataset.departing = "";
    pending = setTimeout(() => {
      location.assign(destination.href);
      // A cancelled or stalled navigation must leave the original page usable.
      pending = setTimeout(restore, 1200);
    }, 160);
  });
})();
