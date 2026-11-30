// Widgets for ofekkorotkin.com. The HTML already shows every widget's finished state,
// so the page reads fine without JavaScript; this file only replays it as motion.
(() => {
  "use strict";
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  // ---------------------------------------------------------------- pipeline
  const pipe = document.querySelector("[data-pipeline]");
  if (pipe) {
    const data = JSON.parse(pipe.querySelector("[data-pipe-json]").textContent);
    const term = pipe.querySelector("[data-term]");
    const stages = [...pipe.querySelectorAll(".stage")];
    const label = pipe.querySelector("[data-run-label]");
    let run = 0;

    const kind = (line) =>
      line.startsWith("$") ? "c" : line.startsWith("▸") ? "h" :
      line.includes("✓") ? "ok" : line.includes("●") ? "run" : "";

    const addLine = (text) => {
      const span = document.createElement("span");
      const k = kind(text);
      if (k) span.className = k;
      span.textContent = text;
      term.append(span, "\n");
      term.parentElement.scrollTop = term.parentElement.scrollHeight;
      return span;
    };

    // Colour the static log in place (no-JS markup is plain text).
    const paintStatic = () => {
      const lines = term.textContent.split("\n");
      term.textContent = "";
      lines.forEach(addLine);
    };

    const type = async (text, id) => {
      const span = addLine("");
      span.className = kind(text);
      for (let i = 1; i <= text.length; i += 3) {
        if (id !== run) return;
        span.textContent = text.slice(0, i);
        await sleep(12);
      }
      span.textContent = text;
    };

    const play = async () => {
      const id = ++run;
      term.textContent = "";
      stages.forEach((s) => s.classList.remove("done", "running"));
      label.textContent = `Run #${data.stages.length} running`;
      await type("$ forge-ci run career.yml", id);
      for (const [i, s] of data.stages.entries()) {
        if (id !== run) return;
        stages[i].classList.add("running");
        await type(`▸ ${s.name} (${s.years})`, id);
        for (const line of s.log) {
          await sleep(160);
          await type(`  ${line}`, id);
        }
        await sleep(260);
        if (id !== run) return;
        if (s.status === "done") {
          stages[i].classList.replace("running", "done");
          addLine("  ✓ passed");
        } else {
          addLine(`  ● running: ${data.forge}`);
          const cursor = document.createElement("span");
          cursor.className = "cursor";
          term.append(cursor);
        }
      }
    };

    pipe.querySelector("[data-rerun]").addEventListener("click", () => {
      if (calm) { paintStatic(); return; }
      play();
    });
    if (calm) paintStatic(); else play();
  }

  // ---------------------------------------------------------------- build race
  const bench = document.querySelector("[data-bench]");
  if (bench) {
    const before = +bench.dataset.before, after = +bench.dataset.after;
    const SPEED = 30; // real minutes per second on screen
    const lanes = {
      before: { el: bench.querySelector(".lane.before"), total: before, max: 100 },
      after: { el: bench.querySelector(".lane.after"), total: after, max: (100 * after) / before },
    };
    for (const [k, lane] of Object.entries(lanes)) {
      lane.fill = lane.el.querySelector(".fill");
      lane.clock = bench.querySelector(`[data-clock="${k}"]`);
    }
    const fmt = (m) => {
      const h = Math.floor(m / 60), mm = String(Math.floor(m % 60)).padStart(2, "0");
      return h ? `${h}h ${mm}m` : `${Math.floor(m)}m`;
    };
    let raf = 0;

    const draw = (minutes) => {
      let running = false;
      for (const lane of Object.values(lanes)) {
        const t = Math.min(minutes, lane.total);
        lane.fill.style.width = `${(t / lane.total) * lane.max}%`;
        lane.clock.textContent = fmt(t);
        lane.el.classList.toggle("finished", t >= lane.total);
        running ||= t < lane.total;
      }
      return running;
    };

    bench.querySelector("[data-race]").addEventListener("click", () => {
      cancelAnimationFrame(raf);
      if (calm) { draw(before); return; }
      const t0 = performance.now();
      const tick = (now) => {
        if (draw(((now - t0) / 1000) * SPEED)) raf = requestAnimationFrame(tick);
      };
      raf = requestAnimationFrame(tick);
    });
  }
})();
