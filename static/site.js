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

    // The log is a tiny shell: after the replay it waits at a prompt for the visitor.
    const pre = term.parentElement;
    const sh = data.shell || {};
    let busy = !calm, typed = null;
    const prompt = () => {
      term.querySelector(".cursor")?.remove();
      term.querySelector(".ghost")?.remove();
      const line = document.createElement("span");
      line.className = "c";
      line.textContent = "$ ";
      typed = document.createElement("span");
      const cursor = document.createElement("span");
      cursor.className = "cursor";
      const ghost = document.createElement("span");
      ghost.className = "ghost";
      ghost.textContent = " type help and press Enter";
      term.append(line, typed, cursor, ghost);
      pre.scrollTop = pre.scrollHeight;
    };
    const say = (...lines) => lines.forEach((l) => addLine(`  ${l}`));
    const rerun = () => {
      busy = true; typed = null;
      const done = play(), id = run; // play() claims its run id synchronously
      done.then(() => { if (id === run) { busy = false; prompt(); } });
    };
    const runCmd = (cmd) => {
      term.querySelector(".cursor")?.remove();
      term.querySelector(".ghost")?.remove();
      term.append("\n");
      const c = cmd.trim().toLowerCase();
      if (c === "help") say("commands: help, whoami, resume, contact, rerun, clear");
      else if (c === "whoami") say(`${sh.name}, ${sh.role}`, "this log is my career, run as a CI pipeline");
      else if (c === "resume" && sh.resume) { say("opening resume..."); setTimeout(() => { location.href = sh.resume; }, 400); }
      else if (c === "contact") say(`linkedin: ${sh.linkedin}`, `github:   ${sh.github}`);
      else if (c === "clear") term.textContent = "";
      else if (c === "rerun") { rerun(); return; }
      else if (c) say(`${c.split(" ")[0]}: command not found. try help`);
      prompt();
    };
    // Typing a command for the visitor makes the buttons visibly drive the same shell.
    let typing = false;
    const typeCmd = async (cmd) => {
      if (typing) return;
      typing = true; run++; busy = true;
      if (!typed || !typed.isConnected) prompt();
      term.querySelector(".ghost")?.remove();
      typed.textContent = "";
      for (const ch of cmd) { typed.textContent += ch; if (!calm) await sleep(45); }
      busy = typing = false;
      runCmd(cmd);
    };
    pipe.querySelectorAll("[data-cmd]").forEach((b) =>
      b.addEventListener("click", () => typeCmd(b.dataset.cmd)));
    pre.addEventListener("keydown", (e) => {
      if (busy || e.ctrlKey || e.metaKey || e.altKey) return;
      if (!typed || !typed.isConnected) prompt();
      term.querySelector(".ghost")?.remove();
      if (e.key === "Enter") { e.preventDefault(); runCmd(typed.textContent); }
      else if (e.key === "Backspace") { e.preventDefault(); typed.textContent = typed.textContent.slice(0, -1); }
      else if (e.key.length === 1 && typed.textContent.length < 40) { e.preventDefault(); typed.textContent += e.key; }
    });

    pipe.querySelector("[data-rerun]").addEventListener("click", () => {
      typed = null;
      if (calm) { paintStatic(); prompt(); return; }
      rerun();
    });

    if (calm) { paintStatic(); prompt(); } else rerun();
  }

  // ---------------------------------------------------------------- build time, driven by scroll
  const bench = document.querySelector("[data-bench]");
  if (bench && !calm) {
    const before = +bench.dataset.before, after = +bench.dataset.after;
    const fill = bench.querySelector("[data-bench-fill]");
    const clock = bench.querySelector("[data-bench-clock]");
    const label = bench.querySelector("[data-bench-label]");
    const saved = bench.querySelector("[data-bench-saved]");
    const fmt = (m) => {
      const h = Math.floor(m / 60), mm = String(Math.floor(m % 60)).padStart(2, "0");
      return h ? (mm === "00" ? `${h}h` : `${h}h ${mm}m`) : `${Math.floor(m)}m`;
    };
    const ease = (t) => 1 - Math.pow(1 - t, 3);
    let queued = false;
    const draw = () => {
      queued = false;
      // 0 when the bar enters the lower part of the screen, 1 once it reaches the upper third.
      const r = fill.getBoundingClientRect(), vh = window.innerHeight;
      const t = Math.min(1, Math.max(0, (vh * .9 - r.top) / (vh * .55)));
      const m = before - (before - after) * ease(t);
      fill.style.width = `${(100 * m) / before}%`;
      clock.textContent = fmt(m);
      const done = t >= 1;
      label.textContent = t <= 0 ? "Before: legacy build system" : done ? "After: Bazel + remote execution" : "Migrating to Bazel...";
      bench.classList.toggle("finished", done);
      saved.style.opacity = done ? "1" : "0";
      if (done && !bench.querySelector(".crew-badge")) {
        // The fast build finishes with the team's mark.
        const img = new Image(28, 28);
        img.src = "crew.png"; img.alt = ""; img.className = "crew-badge";
        clock.before(img);
      }
      if (!done) bench.querySelector(".crew-badge")?.remove();
    };
    const onScroll = () => { if (!queued) { queued = true; requestAnimationFrame(draw); } };
    addEventListener("scroll", onScroll, { passive: true });
    addEventListener("resize", onScroll);
    draw();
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
  // ---------------------------------------------------------------- build log
  // Entries are collapsed rows; a link to one (e.g. from a milestone) opens it.
  const openHash = () => {
    const el = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (el && el.tagName === "DETAILS") el.open = true;
  };
  addEventListener("hashchange", openHash);
  openHash();
})();
