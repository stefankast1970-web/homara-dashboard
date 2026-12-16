let _inited = false;

let images = [];
let idx = 0;
let timer = null;
let idleTimer = null;
let intervalMs = 15000;
const IDLE_OVERLAY_MS = 5 * 60 * 1000;
const TRANSITIONS = ["fade", "slide-left", "slide-right", "slide-up", "slide-down", "zoom"];

const elImg = () => document.getElementById("frameImg");
const elStatus = () => document.getElementById("frameStatus");
const elNext = () => document.getElementById("frameNextBtn");
const elPrev = () => document.getElementById("framePrevBtn");
const elOverlay = () => document.getElementById("frameOverlay");
const elOverlayImg = () => document.getElementById("frameOverlayImg");
const elOverlayClock = () => document.getElementById("frameOverlayClock");

function setStatus(t) {
  const el = elStatus();
  if (el) el.textContent = t || "";
}

function pickTransition() {
  return TRANSITIONS[Math.floor(Math.random() * TRANSITIONS.length)];
}

function clearTransitionClasses(img) {
  img.classList.remove("is-fading", "frame-enter");
  TRANSITIONS.forEach((name) => img.classList.remove(`fx-${name}`));
}

function animateImage(img, nextSrc, transition) {
  if (!img || !nextSrc) return;
  clearTransitionClasses(img);
  img.classList.add("is-fading");

  const onLoad = () => {
    img.removeEventListener("load", onLoad);
    img.classList.remove("is-fading");
    img.classList.add("frame-enter", `fx-${transition}`);
    window.setTimeout(() => {
      img.classList.remove("frame-enter", `fx-${transition}`);
    }, 720);
  };

  img.addEventListener("load", onLoad, { once: true });

  window.setTimeout(() => {
    img.src = nextSrc;
    window.setTimeout(() => {
      img.classList.remove("is-fading");
    }, 500);
  }, 90);
}

function show(i) {
  const img = elImg();
  if (!img) return;

  if (!images.length) {
    setStatus("Keine Bilder gefunden.");
    img.removeAttribute("src");
    return;
  }

  idx = (i + images.length) % images.length;
  const nextSrc = images[idx];
  const transition = pickTransition();

  setStatus(`${idx + 1}/${images.length}`);

  const overlay = elOverlay();
  const overlayImg = elOverlayImg();
  if (overlay && overlayImg && !overlay.classList.contains("hidden")) {
    animateImage(overlayImg, nextSrc, transition);
  }

  animateImage(img, nextSrc, transition);
}

function next() { show(idx + 1); }
function prev() { show(idx - 1); }

function startAuto() {
  stopAuto();
  timer = setInterval(next, intervalMs);
}

function stopAuto() {
  if (timer) clearInterval(timer);
  timer = null;
}

async function loadList() {
  try {
    const r = await fetch("/api/frame-images", { cache: "no-store" });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);

    const data = await r.json();
    images = data.images || [];
    intervalMs = data.interval_ms || 15000;

    if (data.error) setStatus(data.error);

    show(0);
    startAuto();
  } catch (e) {
    console.warn("Frame list load failed:", e);
    setStatus("Bilderliste nicht erreichbar.");
  }
}

function openOverlay() {
  const img = elImg();
  const overlay = elOverlay();
  const overlayImg = elOverlayImg();

  if (!img || !overlay || !overlayImg) return;
  if (!img.src) return;

  overlayImg.src = img.src;
  updateOverlayClock();
  overlay.classList.remove("hidden");
}

function closeOverlay() {
  elOverlay()?.classList.add("hidden");
}

function updateOverlayClock() {
  const clock = elOverlayClock();
  if (!clock) return;
  clock.textContent = new Date().toLocaleTimeString("de-DE", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function openIdleOverlay() {
  const overlay = elOverlay();
  if (!overlay || !overlay.classList.contains("hidden")) return;
  openOverlay();
}

function resetIdleTimer() {
  if (idleTimer) window.clearTimeout(idleTimer);
  closeOverlay();
  idleTimer = window.setTimeout(openIdleOverlay, IDLE_OVERLAY_MS);
}

function wireIdleOverlay() {
  ["mousemove", "mousedown", "keydown", "touchstart", "wheel", "scroll"].forEach((eventName) => {
    document.addEventListener(eventName, resetIdleTimer, { passive: true });
  });
  window.setInterval(updateOverlayClock, 1000);
  resetIdleTimer();
}

export function initFrame() {
  if (!elImg()) return;
  if (_inited) return;
  _inited = true;

  elNext()?.addEventListener("click", () => { next(); startAuto(); });
  elPrev()?.addEventListener("click", () => { prev(); startAuto(); });

  elImg()?.addEventListener("click", openOverlay);
  elOverlay()?.addEventListener("click", resetIdleTimer);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") resetIdleTimer();
  });

  wireIdleOverlay();
  loadList();
}
