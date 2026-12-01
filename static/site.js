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
      await type("$ forge-ci run career.yml", id);
      for (const [i, s] of data.stages.entries()) {
        if (id !== run) return;
        stages[i].classList.add("running");
        await type(`▸ ${s.name} (${s.years})${s.parallel ? "  [parallel]" : ""}`, id);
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
          addLine(`  ● running: ${s.note}`);
        }
      }
      if (id !== run) return;
      const cursor = document.createElement("span");
      cursor.className = "cursor";
      term.append(cursor);
    };

    pipe.querySelector("[data-rerun]").addEventListener("click", () => {
      typed = null;
      if (calm) { paintStatic(); return; }
      busy = true;
      play().then(() => { busy = false; });
    });

    // Easter egg: the log is a tiny shell. Focus it and type `help`.
    const pre = term.parentElement;
    let busy = !calm, typed = null;
    const prompt = () => {
      term.querySelector(".cursor")?.remove();
      const line = document.createElement("span");
      line.className = "c";
      line.textContent = "$ ";
      typed = document.createElement("span");
      const cursor = document.createElement("span");
      cursor.className = "cursor";
      term.append(line, typed, cursor);
      pre.scrollTop = pre.scrollHeight;
    };
    const runCmd = (cmd) => {
      term.querySelector(".cursor")?.remove();
      term.append("\n");
      const c = cmd.trim();
      if (c === "help") addLine("  commands: help, whoami, rerun, clear");
      else if (c === "whoami") addLine("  ofek");
      else if (c === "clear") term.textContent = "";
      else if (c === "rerun") { busy = true; typed = null; play().then(() => { busy = false; }); return; }
      else if (c) addLine(`  ${c.split(" ")[0]}: command not found. try help`);
      prompt();
    };
    pre.addEventListener("keydown", (e) => {
      if (busy || e.ctrlKey || e.metaKey || e.altKey) return;
      if (!typed) prompt();
      if (e.key === "Enter") { e.preventDefault(); runCmd(typed.textContent); }
      else if (e.key === "Backspace") { e.preventDefault(); typed.textContent = typed.textContent.slice(0, -1); }
      else if (e.key.length === 1 && typed.textContent.length < 40) { e.preventDefault(); typed.textContent += e.key; }
    });

    if (calm) paintStatic(); else play().then(() => { busy = false; });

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
      return h ? (mm === "00" ? `${h}h` : `${h}h ${mm}m`) : `${Math.floor(m)}m`;
    };
    let raf = 0;

    const draw = (minutes) => {
      let running = false;
      for (const lane of Object.values(lanes)) {
        const t = Math.min(minutes, lane.total);
        lane.fill.style.width = `${(t / lane.total) * lane.max}%`;
        lane.clock.textContent = fmt(t);
        const done = t >= lane.total;
        if (done && !lane.el.classList.contains("finished") && lane === lanes.after) {
          // The fast build finishes with the team's mark instead of a checkmark.
          const img = new Image(26, 26);
          img.src = "crew.png";
          img.alt = "";
          img.className = "crew-badge";
          lane.clock.after(img);
        }
        if (!done) lane.el.querySelector(".crew-badge")?.remove();
        lane.el.classList.toggle("finished", done);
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
  // ---------------------------------------------------------------- old vs new pipeline
  const cmp = document.querySelector("[data-compare]");
  if (cmp) {
    const { stages, components } = JSON.parse(cmp.querySelector("[data-compare-json]").textContent);
    const yaml = cmp.querySelector("[data-yaml]");
    const picks = [...cmp.querySelectorAll("[data-pick]")];
    const toggles = [...cmp.querySelectorAll("[data-stage]")];
    const jobsOf = (c) => c.stages ?? stages;
    let changed = picks.find((b) => b.getAttribute("aria-pressed") === "true").dataset.pick;

    const affected = (name) => {
      const hit = new Set([name]);
      for (let grew = true; grew;) {
        grew = false;
        for (const c of components) {
          if (!hit.has(c.name) && (c.deps || []).some((d) => hit.has(d))) { hit.add(c.name); grew = true; }
        }
      }
      return components.map((c) => c.name).filter((n) => hit.has(n));
    };

    const update = () => {
      const hit = affected(changed);
      const on = toggles.filter((t) => t.checked).map((t) => t.dataset.stage);
      let n = 0;
      for (const cell of cmp.querySelectorAll('[data-grid="new"] .job')) {
        const c = components.find((x) => x.name === cell.dataset.c);
        const run = hit.includes(c.name) && on.includes(cell.dataset.s) && jobsOf(c).includes(cell.dataset.s);
        cell.classList.toggle("run", run);
        cell.classList.toggle("skip", !run);
        if (run) { n++; if (!calm) { cell.classList.remove("pop"); void cell.offsetWidth; cell.classList.add("pop"); } }
      }
      cmp.querySelector('[data-count="new"]').textContent = n;
      picks.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.pick === changed)));
      yaml.textContent =
        "# pipeline.yml: read when the run starts\n" +
        `changed: ${changed}/\n` +
        `targets: bazel-diff   # ${hit.join(", ")}\n` +
        `stages: [${on.join(", ")}]`;
    };

    picks.forEach((b) => b.addEventListener("click", () => { changed = b.dataset.pick; update(); }));
    toggles.forEach((t) => t.addEventListener("change", update));
  }
  // ---------------------------------------------------------------- forge meter
  const meter = document.querySelector("[data-meter]");
  if (meter) {
    const levels_ = [...meter.querySelectorAll(".level")];
    // The mask shapes live in <defs>, which Chrome does not restyle when an inherited custom
    // property changes on an ancestor, so the level is set on them directly as well.
    const setFill = (v) => [meter, ...levels_].forEach((el) =>
      v == null ? el.style.removeProperty("--fill") : el.style.setProperty("--fill", v));
    const forgingNow = meter.classList.contains("forging");
    const levels = {};
    meter.querySelectorAll(".meter-phases li").forEach((li) => {
      levels[li.dataset.phase] = { level: li.dataset.level, last: li.dataset.last === "true" };
    });
    if (!calm && "IntersectionObserver" in window) {
      // Start empty; pour the metal up to the real level when the anvil scrolls into view.
      levels_.forEach((l) => { l.style.transition = "none"; });
      setFill("0");
      const io = new IntersectionObserver((es) => {
        if (!es.some((e) => e.isIntersecting)) return;
        io.disconnect();
        requestAnimationFrame(() => { levels_.forEach((l) => { l.style.transition = ""; }); light(hovered); });
      }, { threshold: .4 });
      io.observe(meter);
    }
    const links = document.querySelectorAll("[data-phase]");
    let hovered = null;
    const light = (id) => {
      hovered = id;
      const l = id && levels[id];
      // Hovering a phase pours the metal to the end of that phase; the last phase lights the fire.
      setFill(l ? l.level : null);
      meter.classList.toggle("forging", forgingNow || !!(l && l.last));
      links.forEach((el) => el.classList.toggle("on", el.dataset.phase === id));
    };
    links.forEach((el) => {
      el.addEventListener("mouseenter", () => light(el.dataset.phase));
      el.addEventListener("mouseleave", () => light(null));
      el.addEventListener("focus", () => light(el.dataset.phase));
      el.addEventListener("blur", () => light(null));
    });
  }
})();
