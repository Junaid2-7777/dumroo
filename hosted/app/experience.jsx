"use client";

import { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Arrow, Identity } from "./marks";

const BloodScene = dynamic(() => import("./BloodScene"), { ssr: false });

export function Demo({ compact = false }) {
  const dialog = useRef(null);
  const movie = useRef(null);
  function show(e) {
    if (!dialog.current?.showModal || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    dialog.current.showModal();
    movie.current.play().catch(() => {});
  }
  return (
    <>
      <a
        className={compact ? "film-link" : "button watch"}
        href="/Second-Query.mp4"
        onClick={show}
        aria-haspopup="dialog"
      >
        <svg viewBox="0 0 20 20" height="17" width="17" fill="currentColor" aria-hidden="true">
          <path d="M4 3.5Q4 1.6 6 2.7L17 9q1.7 1 0 2L6 17.3q-2 1.2-2-.8Z" />
        </svg>
        Watch demo {!compact && <span>01:21</span>}
      </a>
      <dialog
        ref={dialog}
        aria-label="Second Query demonstration"
        onCancel={() => movie.current?.pause()}
        onClose={() => movie.current?.pause()}
        onClick={(e) => {
          if (e.target === dialog.current) dialog.current.close();
        }}
      >
        <div className="movie">
          <div>
            <span>Second Query · 81 seconds</span>
            <button type="button" onClick={() => dialog.current.close()} aria-label="Close video">
              Close ×
            </button>
          </div>
          <video
            controls
            playsInline
            ref={movie}
            aria-label="Narrated demonstration with on-screen captions"
            preload="none"
            src="/Second-Query.mp4"
          />
        </div>
      </dialog>
    </>
  );
}

export function Hero() {
  const [scene, setScene] = useState(false);
  const [paused, setPaused] = useState(false);
  const [motion, setMotion] = useState(false);
  const [open, setOpen] = useState(false);
  const navButton = useRef(null);
  const stage = useRef(null);
  useEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const toggle = () => {
      setMotion(!media.matches);
      if (media.matches) {
        setScene(false);
        setPaused(false);
      }
    };
    const enter = () => setScene(true);
    window.addEventListener("sq-scene", enter);
    media.addEventListener("change", toggle);
    toggle();
    const close = (e) => {
      if (e.key === "Escape" && navButton.current?.getAttribute("aria-expanded") === "true") {
        setOpen(false);
        navButton.current.focus();
      }
    };
    window.addEventListener("keydown", close);
    let frame = 0;
    const scroll = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        const y = Math.min(window.scrollY / window.innerHeight, 1);
        stage.current?.style.setProperty("--drift", y.toFixed(3));
      });
    };
    scroll();
    window.addEventListener("scroll", scroll, { passive: true });
    const outside = (e) => {
      if (!e.target.closest("header")) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    return () => {
      window.removeEventListener("sq-scene", enter);
      media.removeEventListener("change", toggle);
      window.removeEventListener("keydown", close);
      window.removeEventListener("scroll", scroll);
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      cancelAnimationFrame(frame);
    };
  }, []);
  const pause = () => {
    setPaused(!paused);
    window.dispatchEvent(new CustomEvent("sq-pause", { detail: !paused }));
  };
  return (
    <section className="hero" id="top" ref={stage}>
      <div className="atmosphere" aria-hidden="true">
        <div className={"microscope" + (scene && motion ? " ready" : "")}>
          {motion && <BloodScene />}
        </div>
      </div>
      <div className="loading" aria-hidden="true">
        <span>
          Second <i>Query</i>
        </span>
        <div />
      </div>
      <div className="frame opening">
        <header>
          <Identity />
          <nav
            id="menu"
            className={open ? "open" : ""}
            aria-label="Main navigation"
            onClick={() => setOpen(false)}
          >
            <a href="#study">Study</a>
            <a href="#benchmarks">Benchmarks</a>
            <a href="#privacy">Privacy lab</a>
            <a href="/Second-Query.pdf" target="_blank" rel="noopener">
              Proposal <Arrow />
            </a>
          </nav>
          <a className="outline" href="/workbench.html#sandbox">
            Open sandbox <Arrow />
          </a>
          <button
            className="menu"
            type="button"
            aria-controls="menu"
            aria-expanded={open}
            ref={navButton}
            onClick={() => setOpen(!open)}
          >
            {open ? "Close" : "Menu"}
          </button>
        </header>
        <div className="title">
          <p className="kicker mono">
            <span />
            Mini clinical data platform
          </p>
          <h1>
            <span>
              <b>Second</b>
            </span>{" "}
            <span>
              <em>Query</em>
            </span>
          </h1>
          <p className="intro">
            Who met the metformin study criteria? And what could a second count reveal about them?
          </p>
          <div className="actions">
            <Demo />
            <a className="text-link" href="#study">
              See the result <Arrow down />
            </a>
          </div>
        </div>
        <div className="base mono">
          <span>
            Dumroo Hackathon 2026 <i /> Problem 03
          </span>
          <div>
            <span>1.89 million synthetic rows</span>
            {motion && scene && (
              <button
                aria-label={paused ? "Play animation" : "Pause animation"}
                onClick={pause}
                type="button"
              >
                <svg
                  viewBox="0 0 20 20"
                  height="16"
                  width="16"
                  fill="currentColor"
                  aria-hidden="true"
                >
                  <path d={paused ? "M5 3v14l12-7z" : "M5 4h3v12H5zm7 0h3v12h-3z"} />
                </svg>
              </button>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

export function Reading({ value }) {
  const text = value.toLocaleString("en-US");
  return (
    <span className="reading" aria-label={text}>
      {[...text].map((digit, i) => (
        <span key={i} aria-hidden="true" style={{ "--n": i }}>
          {digit}
        </span>
      ))}
    </span>
  );
}

export function Motion() {
  useEffect(() => {
    const nodes = document.querySelectorAll("[data-in]");
    if (
      matchMedia("(prefers-reduced-motion: reduce)").matches ||
      !("IntersectionObserver" in window)
    )
      return;
    const observer = new IntersectionObserver(
      (entries) =>
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add("entered");
            observer.unobserve(e.target);
          }
        }),
      { rootMargin: "0px 0px 4% 0px" },
    );
    nodes.forEach((n) => {
      if (n.getBoundingClientRect().top > window.innerHeight) {
        n.classList.add("waiting");
        observer.observe(n);
      }
    });
    return () => {
      observer.disconnect();
      nodes.forEach((n) => n.classList.remove("waiting", "entered"));
    };
  }, []);
  return null;
}
