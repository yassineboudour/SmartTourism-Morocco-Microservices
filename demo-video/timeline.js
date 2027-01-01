/* SmartTourism Morocco V2 — Deterministic GSAP Timeline for HyperFrames
 * Duration: 150s (2 min 30 s) | 8 scenes | Canvas: 1920x1080
 * Registered at: window.__timelines["smarttourism-demo"]
 */
(function () {
  "use strict";

  const COMPOSITION_ID = "smarttourism-demo";
  const TOTAL_DURATION = 150;
  const params = new URLSearchParams(window.location.search);
  const isRenderMode = Boolean(navigator.webdriver) || params.get("render") === "1";

  if (isRenderMode) {
    document.body.classList.add("render-mode");
  }

  /* Responsive viewport scaling for interactive browser preview */
  const rootEl = document.getElementById("root");
  function fitCanvas() {
    if (isRenderMode || !rootEl) return;
    const scale = Math.min(window.innerWidth / 1920, window.innerHeight / 1080) * 0.96;
    rootEl.style.transform = `scale(${scale})`;
  }
  window.addEventListener("resize", fitCanvas);
  fitCanvas();

  if (typeof gsap === "undefined") {
    console.error("GSAP library failed to load.");
    return;
  }

  const tl = gsap.timeline({ paused: true });

  /* Helper: animated golden/emerald wipe transition between scenes */
  function addWipe(time) {
    tl.fromTo(
      "#transition-wipe",
      { xPercent: -115, opacity: 1 },
      { xPercent: 115, opacity: 1, duration: 1.05, ease: "power3.inOut" },
      time
    ).set("#transition-wipe", { opacity: 0 }, time + 1.06);
  }

  /* Helper: animate numeric counters deterministically */
  function animateCounters(selector, startTime, duration) {
    document.querySelectorAll(selector).forEach((el) => {
      const target = Number(el.getAttribute("data-target") || "0");
      const proxy = { val: 0 };
      tl.to(
        proxy,
        {
          val: target,
          duration,
          ease: "power2.out",
          onUpdate: () => {
            const n = Math.round(proxy.val);
            el.textContent = n >= 1000 ? n.toLocaleString("fr-FR").replace(/\u202f/g, " ") : String(n);
          },
        },
        startTime
      );
    });
  }

  /* Helper: show/hide scene visibility cleanly */
  function showScene(id, start, end) {
    tl.set(id, { autoAlpha: 1, zIndex: 10 }, start);
    if (end < TOTAL_DURATION) {
      tl.set(id, { autoAlpha: 0, zIndex: 1 }, end);
    }
  }

  /* Prepare SVG wires for stroke-draw animation */
  document.querySelectorAll(".arch-wire").forEach((path) => {
    if (typeof path.getTotalLength === "function") {
      const len = Math.ceil(path.getTotalLength());
      if (!path.classList.contains("dashed")) {
        gsap.set(path, { strokeDasharray: len, strokeDashoffset: len });
      } else {
        gsap.set(path, { opacity: 0 });
      }
    }
  });

  /* Prepare progress bars at scaleX: 0 */
  document.querySelectorAll(".bar-fill").forEach((bar) => {
    const w = bar.getAttribute("data-width") || "100%";
    bar.style.width = w;
    gsap.set(bar, { scaleX: 0 });
  });

  /* =========================================================
     SCÈNE 1 — OUVERTURE & VISION (0s -> 14s)
     ========================================================= */
  showScene("#scene-1", 0, 14);
  tl.from("#scene-1 .s1-emblem", { scale: 0.4, rotation: -35, opacity: 0, duration: 0.9, ease: "back.out(1.6)" }, 0.3)
    .from("#scene-1 .s1-kicker", { y: 24, opacity: 0, duration: 0.65, ease: "power3.out" }, 0.7)
    .from("#scene-1 .s1-title", { y: 42, opacity: 0, duration: 0.85, ease: "power3.out" }, 1.0)
    .from("#scene-1 .s1-divider", { scaleX: 0, opacity: 0, duration: 0.7, ease: "power2.out" }, 1.45)
    .from("#scene-1 .s1-subtitle", { y: 26, opacity: 0, duration: 0.75, ease: "power3.out" }, 1.75)
    .from("#scene-1 .s1-stat-card", { y: 34, opacity: 0, scale: 0.94, duration: 0.75, stagger: 0.2, ease: "power3.out" }, 2.4)
    .to("#scene-1 .orb-gold", { x: -55, y: 36, duration: 12, ease: "sine.inOut" }, 0);
  animateCounters("#scene-1 .counter", 2.7, 2.2);

  addWipe(13.45);

  /* =========================================================
     SCÈNE 2 — ARCHITECTURE MICROSERVICES (14s -> 34s)
     ========================================================= */
  showScene("#scene-2", 14, 34);
  tl.from("#scene-2 .scene-header", { y: -26, opacity: 0, duration: 0.7, ease: "power3.out" }, 14.35)
    .from("#scene-2 .mobile-node", { x: -55, opacity: 0, scale: 0.92, duration: 0.75, ease: "power3.out" }, 14.9)
    .from("#scene-2 .gateway-node", { y: 35, opacity: 0, scale: 0.9, duration: 0.75, ease: "back.out(1.4)" }, 15.6)
    .from("#scene-2 .svc-card", { x: 48, opacity: 0, duration: 0.65, stagger: 0.35, ease: "power3.out" }, 16.4)
    .from("#scene-2 .db-node", { x: 60, opacity: 0, scale: 0.92, duration: 0.8, ease: "power3.out" }, 18.2)
    .from("#scene-2 .db-pill", { y: 12, opacity: 0, duration: 0.45, stagger: 0.14, ease: "power2.out" }, 18.9)
    .to("#scene-2 .arch-wire:not(.dashed)", { strokeDashoffset: 0, duration: 1.35, stagger: 0.12, ease: "power2.inOut" }, 19.3)
    .to("#scene-2 .arch-wire.dashed", { opacity: 0.88, duration: 0.65, stagger: 0.25, ease: "power2.out" }, 21.4)
    .from("#scene-2 .arch-legend", { y: 20, opacity: 0, duration: 0.65, ease: "power2.out" }, 22.3)
    .to("#scene-2 .svc-card.is-ai", { boxShadow: "0 20px 50px rgba(200, 155, 60, 0.38)", duration: 0.9, yoyo: true, repeat: 2, ease: "sine.inOut" }, 24.5);

  addWipe(33.45);

  /* =========================================================
     SCÈNE 3 — DONNÉES, QUALITÉ & SÉCURITÉ (34s -> 54s)
     ========================================================= */
  showScene("#scene-3", 34, 54);
  tl.from("#scene-3 .scene-header", { y: -26, opacity: 0, duration: 0.7, ease: "power3.out" }, 34.35)
    .from("#scene-3 .panel-card", { y: 40, opacity: 0, duration: 0.75, stagger: 0.25, ease: "power3.out" }, 34.8)
    .from("#scene-3 .funnel-row", { x: -34, opacity: 0, duration: 0.6, stagger: 0.35, ease: "power3.out" }, 35.6)
    .from("#scene-3 .sec-tile", { scale: 0.9, y: 22, opacity: 0, duration: 0.55, stagger: 0.28, ease: "back.out(1.4)" }, 38.2)
    .from("#scene-3 .ml-note, #scene-3 .sec-strip", { y: 16, opacity: 0, duration: 0.6, stagger: 0.25, ease: "power2.out" }, 41.2);

  addWipe(53.45);

  /* =========================================================
     SCÈNE 4 — RECOMMANDEUR HYBRIDE v1.2.0 (54s -> 74s)
     ========================================================= */
  showScene("#scene-4", 54, 74);
  tl.from("#scene-4 .scene-header", { y: -26, opacity: 0, duration: 0.7, ease: "power3.out" }, 54.35)
    .from("#scene-4 .panel-card", { y: 40, opacity: 0, duration: 0.75, stagger: 0.25, ease: "power3.out" }, 54.8)
    .to("#scene-4 .bar-fill", { scaleX: 1, duration: 1.15, stagger: 0.2, ease: "power3.out" }, 55.8)
    .from("#scene-4 .metric-delta", { scale: 0.8, opacity: 0, duration: 0.5, stagger: 0.35, ease: "back.out(1.6)" }, 57.6)
    .from("#scene-4 .rag-kpi", { scale: 0.88, opacity: 0, duration: 0.55, stagger: 0.18, ease: "back.out(1.4)" }, 57.2)
    .from("#scene-4 .rag-step", { x: 26, opacity: 0, duration: 0.55, stagger: 0.28, ease: "power3.out" }, 60.0)
    .from("#scene-4 .ml-note, #scene-4 .cosine-row", { y: 16, opacity: 0, duration: 0.55, ease: "power2.out" }, 62.6);

  addWipe(73.45);

  /* =========================================================
     SCÈNE 5 — ASSISTANT RAG MULTILINGUE (74s -> 92s)
     ========================================================= */
  showScene("#scene-5", 74, 92);
  tl.from("#scene-5 .scene-header", { y: -26, opacity: 0, duration: 0.7, ease: "power3.out" }, 74.35)
    .from("#scene-5 .panel-card", { y: 38, opacity: 0, duration: 0.75, stagger: 0.25, ease: "power3.out" }, 74.8)
    .from("#scene-5 .pipe-step", { x: -32, opacity: 0, duration: 0.6, stagger: 0.36, ease: "power3.out" }, 75.6)
    .to("#scene-5 .bar-fill", { scaleX: 1, duration: 1.1, stagger: 0.24, ease: "power3.out" }, 78.2)
    .from("#scene-5 .rag-eval-pill", { y: 18, scale: 0.9, opacity: 0, duration: 0.55, stagger: 0.2, ease: "back.out(1.4)" }, 80.6)
    .from("#scene-5 .cosine-row, #scene-5 .ml-note", { y: 14, opacity: 0, duration: 0.55, ease: "power2.out" }, 82.6);

  addWipe(91.45);

  /* =========================================================
     SCÈNE 6 — FONCTIONNALITÉS & MOBILE EXPO (92s -> 112s)
     ========================================================= */
  showScene("#scene-6", 92, 112);
  tl.from("#scene-6 .scene-header", { y: -26, opacity: 0, duration: 0.7, ease: "power3.out" }, 92.35)
    .from("#scene-6 .phone-frame", { y: 65, rotation: -3, opacity: 0, duration: 0.9, ease: "power3.out" }, 92.8)
    .from("#scene-6 .phone-hero, #scene-6 .phone-card", { y: 20, opacity: 0, duration: 0.55, stagger: 0.22, ease: "power2.out" }, 93.6)
    .from("#scene-6 .feat-card", { x: 46, opacity: 0, duration: 0.65, stagger: 0.26, ease: "power3.out" }, 94.0)
    .to("#scene-6 .phone-frame", { y: -12, duration: 3.0, yoyo: true, repeat: 2, ease: "sine.inOut" }, 97.5);

  addWipe(111.45);

  /* =========================================================
     SCÈNE 7 — PERSPECTIVES & APIS (112s -> 134s)
     ========================================================= */
  showScene("#scene-7", 112, 134);
  tl.from("#scene-7 .scene-header", { y: -26, opacity: 0, duration: 0.7, ease: "power3.out" }, 112.35)
    .from("#scene-7 .s5-hub", { scale: 0.55, opacity: 0, duration: 0.9, ease: "back.out(1.5)" }, 112.9)
    .from("#scene-7 .api-weather", { x: -48, opacity: 0, duration: 0.7, ease: "power3.out" }, 113.8)
    .from("#scene-7 .api-events", { x: 48, opacity: 0, duration: 0.7, ease: "power3.out" }, 114.6)
    .from("#scene-7 .api-transport", { x: -48, opacity: 0, duration: 0.7, ease: "power3.out" }, 115.4)
    .from("#scene-7 .api-rag", { x: 48, opacity: 0, duration: 0.7, ease: "power3.out" }, 116.2)
    .from("#scene-7 .api-fx", { x: -48, opacity: 0, duration: 0.7, ease: "power3.out" }, 117.0)
    .from("#scene-7 .api-access", { x: 48, opacity: 0, duration: 0.7, ease: "power3.out" }, 117.8)
    .to("#scene-7 .s5-hub", { boxShadow: "0 0 0 30px rgba(200, 155, 60, 0.24), 0 0 0 60px rgba(15, 61, 46, 0.12), 0 22px 55px rgba(15, 61, 46, 0.14)", duration: 2.0, yoyo: true, repeat: 3, ease: "sine.inOut" }, 118.8);

  addWipe(133.45);

  /* =========================================================
     SCÈNE 8 — VALIDATION LIVE & CLÔTURE (134s -> 150s)
     ========================================================= */
  showScene("#scene-8", 134, 150);
  tl.from("#scene-8 .s1-kicker", { y: -20, opacity: 0, duration: 0.7, ease: "power3.out" }, 134.4)
    .from("#scene-8 .s6-card", { y: 36, opacity: 0, scale: 0.9, duration: 0.7, stagger: 0.22, ease: "back.out(1.4)" }, 134.9)
    .from("#scene-8 .s6-closing h2", { y: 28, opacity: 0, duration: 0.85, ease: "power3.out" }, 137.0)
    .from("#scene-8 .s6-closing p", { y: 18, opacity: 0, duration: 0.7, ease: "power3.out" }, 137.8)
    .from("#scene-8 .s6-repo", { scale: 0.9, opacity: 0, duration: 0.7, ease: "power2.out" }, 138.6)
    .to("#scene-8 .orb-gold", { scale: 1.12, opacity: 0.35, duration: 5.5, yoyo: true, repeat: 1, ease: "sine.inOut" }, 139.0);

  /* Register exact timeline for HyperFrames deterministic seeking */
  window.__timelines = window.__timelines || {};
  window.__timelines[COMPOSITION_ID] = tl;

  /* =========================================================
     INTERACTIVE BROWSER PREVIEW CONTROLS
     ========================================================= */
  if (!isRenderMode) {
    const playBtn = document.getElementById("btn-play");
    const scrub = document.getElementById("hud-scrub");
    const timeLabel = document.getElementById("hud-time");
    const jumps = Array.from(document.querySelectorAll(".scene-jump"));
    const sceneBounds = [0, 14, 34, 54, 74, 92, 112, 134, 150];

    function syncHud() {
      const t = tl.time();
      if (scrub) scrub.value = t.toFixed(2);
      if (timeLabel) timeLabel.textContent = `${t.toFixed(1).padStart(5, "0")} / ${TOTAL_DURATION}s`;
      jumps.forEach((btn, i) => {
        btn.classList.toggle("active", t >= sceneBounds[i] && t < sceneBounds[i + 1]);
      });
    }

    tl.eventCallback("onUpdate", syncHud);
    tl.eventCallback("onComplete", () => {
      if (playBtn) playBtn.textContent = "Rejouer";
    });

    if (playBtn) {
      playBtn.addEventListener("click", () => {
        if (tl.time() >= TOTAL_DURATION - 0.05) {
          tl.restart();
          playBtn.textContent = "Pause";
        } else if (tl.paused()) {
          tl.play();
          playBtn.textContent = "Pause";
        } else {
          tl.pause();
          playBtn.textContent = "Lire";
        }
      });
    }

    if (scrub) {
      scrub.addEventListener("input", (e) => {
        const val = parseFloat(e.target.value);
        tl.pause(val);
        if (playBtn) playBtn.textContent = "Lire";
        syncHud();
      });
    }

    jumps.forEach((btn) => {
      btn.addEventListener("click", () => {
        const t = parseFloat(btn.getAttribute("data-time") || "0");
        tl.play(t);
        if (playBtn) playBtn.textContent = "Pause";
        syncHud();
      });
    });

    tl.play(0);
    syncHud();
  } else {
    tl.pause(0);
  }
})();
