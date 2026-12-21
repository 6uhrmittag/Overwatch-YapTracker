// YAPPED (#705): the show. Slides are all in the page already; this turns them like stories:
// click / space / arrows, a progress bar on top, count-ups, confetti, a shake on big reveals.
// With "reduce motion" on, numbers just stand there and nothing flies.

var YP_AUTO_MS = 7000;  // a slide's time on auto-play

// The rules, without the page, so they can be tested (tests/test_yapped_show.py).
// state: { at, count, auto }. Returns the next state; `close` asks to leave the show.
function ytYappedStep(state, event) {
  const next = { ...state, close: false };
  const last = state.count - 1;
  if (event.type === "next") next.at = Math.min(last, state.at + 1);
  else if (event.type === "prev") next.at = Math.max(0, state.at - 1);
  else if (event.type === "go") next.at = Math.max(0, Math.min(last, event.to));
  else if (event.type === "auto") next.auto = !state.auto;
  else if (event.type === "tick") {  // auto-play's timer: the last slide stays
    if (state.auto && state.at < last) next.at = state.at + 1;
    else next.auto = false;
  } else if (event.type === "close") next.close = true;
  return next;
}

function ytYappedKey(key) {
  if (key === "ArrowRight" || key === " " || key === "Enter" || key === "PageDown") return "next";
  if (key === "ArrowLeft" || key === "Backspace" || key === "PageUp") return "prev";
  if (key === "Escape") return "close";
  if (key === "a" || key === "A") return "auto";
  return null;
}

// 0..1 -> 0..1, fast first, gentle landing
function ytYappedEase(t) { return 1 - Math.pow(1 - Math.min(1, Math.max(0, t)), 3); }

function ytYappedCount(el, calm) {
  const to = Number(el.dataset.to);
  const final = el.dataset.final || el.textContent;
  el.dataset.final = final;
  if (calm || !isFinite(to)) { el.textContent = final; return 0; }
  const ms = 1500, start = performance.now(), run = (el.ytRun = (el.ytRun || 0) + 1);
  const frame = (now) => {
    if (el.ytRun !== run || !el.isConnected) return;
    const t = (now - start) / ms;
    if (t >= 1) { el.textContent = final; return; }
    el.textContent = Math.round(to * ytYappedEase(t)).toLocaleString("en-US");
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
  return ms;
}

function ytYappedConfetti(canvas) {
  const ctx = canvas.getContext("2d");
  const w = (canvas.width = canvas.clientWidth), h = (canvas.height = canvas.clientHeight);
  const colours = ["#ff9c2a", "#ffc83d", "#b98cff", "#00c1ff", "#7ce38b", "#ff5c66", "#f2f4f8"];
  const bits = Array.from({ length: 220 }, (_, i) => ({
    x: w / 2 + (Math.random() - 0.5) * w * 0.2, y: h * 0.45,
    vx: (Math.random() - 0.5) * w * 0.035, vy: -Math.random() * h * 0.035 - 4,
    size: 9 + Math.random() * 12, spin: Math.random() * 6, colour: colours[i % colours.length],
  }));
  const run = (canvas.ytRun = (canvas.ytRun || 0) + 1), start = performance.now();
  const frame = (now) => {
    ctx.clearRect(0, 0, w, h);
    if (canvas.ytRun !== run || !canvas.isConnected || now - start > 3200) return;
    for (const b of bits) {
      b.vy += 0.45; b.vx *= 0.99; b.x += b.vx; b.y += b.vy; b.spin += 0.2;
      ctx.save();
      ctx.translate(b.x, b.y); ctx.rotate(b.spin);
      ctx.globalAlpha = Math.max(0, 1 - (now - start) / 3200);
      ctx.fillStyle = b.colour;
      ctx.fillRect(-b.size / 2, -b.size / 4, b.size, b.size / 2);
      ctx.restore();
    }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

function ytYapped(stage) {
  if (stage.ytYapped) return;
  stage.ytYapped = true;
  const slides = [...stage.querySelectorAll(".yp-slide")];
  const bars = [...stage.querySelectorAll(".yp-bar")];
  const canvas = stage.querySelector(".yp-confetti");
  const autoButton = stage.querySelector(".yp-auto");
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let state = { at: 0, count: slides.length, auto: false };
  let timer = null, shown = -1;

  const draw = () => {
    slides.forEach((s, i) => s.classList.toggle("is-on", i === state.at));
    bars.forEach((b, i) => {
      b.classList.toggle("is-done", i < state.at || (i === state.at && !state.auto));
      b.classList.toggle("is-running", i === state.at && state.auto);
    });
    stage.classList.toggle("is-auto", state.auto);
    stage.classList.toggle("is-first", state.at === 0);
    stage.classList.toggle("is-last", state.at === state.count - 1);
    if (autoButton) autoButton.setAttribute("aria-pressed", String(state.auto));
    const slide = slides[state.at];
    if (slide && shown !== state.at) {
      shown = state.at;
      stage.dataset.mood = slide.dataset.mood || "orange";
      let wait = calm ? 0 : Number(slide.dataset.delay) || 0;  // a reveal that takes its time
      slide.querySelectorAll(".yp-count").forEach((el) => { wait = Math.max(wait, ytYappedCount(el, calm)); });
      canvas.ytRun = (canvas.ytRun || 0) + 1;  // old confetti stops
      stage.classList.remove("yp-shake");
      const at = state.at;
      setTimeout(() => {
        if (shown !== at || !stage.isConnected || calm) return;
        if (slide.dataset.confetti) ytYappedConfetti(canvas);
        if (slide.dataset.shake) { void stage.offsetWidth; stage.classList.add("yp-shake"); }
      }, wait);
    }
    clearTimeout(timer);
    if (state.auto) timer = setTimeout(() => send({ type: "tick" }), YP_AUTO_MS);
  };

  const send = (event) => {
    state = ytYappedStep(state, event);
    if (state.close) { leave(); stage.querySelector(".yp-close").click(); return; }
    draw();
  };

  const onKey = (e) => {
    if (!stage.isConnected) { leave(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;  // Ctrl+A, Alt+Left: not ours
    if (document.querySelector(".q-dialog")) return;  // a dialog over the show (the video): its keys
    const type = ytYappedKey(e.key);
    if (!type || e.target.closest("input:not([type=checkbox]), textarea")) return;
    // Enter or Space on one of the show's own buttons presses that button
    if ((e.key === "Enter" || e.key === " ") && e.target.closest("button, a, input")) return;
    e.preventDefault();
    send({ type });
  };
  const leave = () => { clearTimeout(timer); document.removeEventListener("keydown", onKey); };

  document.addEventListener("keydown", onKey);
  stage.addEventListener("click", (e) => {
    if (e.target.closest("button, a, input, [data-yp-own-click]")) return;  // its own click
    const box = stage.getBoundingClientRect();
    send({ type: e.clientX - box.left < box.width * 0.3 ? "prev" : "next" });
  });
  if (autoButton) autoButton.addEventListener("click", () => send({ type: "auto" }));
  bars.forEach((b, i) => b.addEventListener("click", (e) => { e.stopPropagation(); send({ type: "go", to: i }); }));
  // The stage never scrolls: a focus that lands on a button further down must not shift the show.
  stage.addEventListener("scroll", () => { stage.scrollTop = 0; stage.scrollLeft = 0; });
  stage.focus();
  draw();
}

if (typeof module !== "undefined") module.exports = { ytYappedStep, ytYappedKey, ytYappedEase };
