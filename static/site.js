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

    // Jump straight to the finished run (the visitor started typing mid-replay).
    const finishNow = () => {
      run++;
      term.textContent = "";
      addLine("$ forge-ci run career.yml");
      data.stages.forEach((s, i) => {
        addLine(`▸ ${s.name} (${s.years})${s.parallel ? "  [parallel]" : ""}`);
        s.log.forEach((l) => addLine(`  ${l}`));
        addLine(s.status === "done" ? "  ✓ passed" : `  ● running: ${s.note}`);
        stages[i].classList.remove("done", "running");
        stages[i].classList.add(s.status === "done" ? "done" : "running");
      });
      busy = false;
      prompt();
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
    const badge = pipe.querySelector("[data-type-hint]");
    const used = () => { badge?.classList.add("used"); pipe.classList.add("typed"); };
    badge?.addEventListener("click", () => pre.focus());
    pre.addEventListener("keydown", (e) => {
      if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
      if (busy && (e.key.length === 1 || e.key === "Enter")) finishNow();
      if (busy) return;
      used();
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

    // "Type to enter": with the terminal on screen and nothing else focused, typing goes to the shell.
    let onScreen = false;
    if ("IntersectionObserver" in window) {
      new IntersectionObserver((es) => { onScreen = es[0].isIntersecting; }, { threshold: .5 }).observe(pre);
    }
    addEventListener("keydown", (e) => {
      if (!onScreen || e.ctrlKey || e.metaKey || e.altKey || !/^[a-z0-9]$/i.test(e.key)) return;
      const a = document.activeElement;
      if (a && a !== document.body && a !== pre) return;
      if (a === pre) return; // handled by the terminal itself
      e.preventDefault();
      pre.focus({ preventScroll: true });
      pre.dispatchEvent(new KeyboardEvent("keydown", { key: e.key }));
    });

    if (calm) { paintStatic(); prompt(); } else rerun();
  }

  // ---------------------------------------------------------------- build time: flip the switch
  const bench = document.querySelector("[data-bench]");
  if (bench) {
    const before = +bench.dataset.before, after = +bench.dataset.after;
    const fill = bench.querySelector("[data-bench-fill]");
    const clock = bench.querySelector("[data-bench-clock]");
    const label = bench.querySelector("[data-bench-label]");
    const saved = bench.querySelector("[data-bench-saved]");
    const sw = bench.querySelector("[data-bench-switch]");
    const hint = bench.querySelector("[data-bench-hint]");
    bench.querySelector("[data-bench-ctl]").hidden = false;
    const fmt = (m) => {
      const h = Math.floor(m / 60), mm = String(Math.floor(m % 60)).padStart(2, "0");
      return h ? (mm === "00" ? `${h}h` : `${h}h ${mm}m`) : `${Math.floor(m)}m`;
    };
    const ease = (t) => (t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
    let raf = 0, cur = before;
    const show = (m) => {
      cur = m;
      fill.style.width = `${(100 * m) / before}%`;
      clock.textContent = fmt(m);
    };
    const settle = (on) => {
      label.textContent = on ? "After: Bazel + remote execution" : "Before: legacy build system";
      bench.classList.toggle("finished", on);
      saved.style.opacity = on ? "1" : "0";
      if (on && !bench.querySelector(".crew-badge")) {
        // The fast build finishes with the team's mark.
        const img = new Image(28, 28);
        img.src = "crew.png"; img.alt = ""; img.className = "crew-badge";
        clock.before(img);
      }
      if (!on) bench.querySelector(".crew-badge")?.remove();
    };
    const go = (on) => {
      cancelAnimationFrame(raf);
      sw.setAttribute("aria-checked", String(on));
      hint.textContent = on ? "Flip it back to feel the old wait" : "Flip it and watch the build";
      settle(false);
      if (on) label.textContent = "Building with Bazel...";
      const from = cur, to = on ? after : before;
      if (calm) { show(to); settle(on); return; }
      const t0 = performance.now(), dur = 1400;
      const tick = (now) => {
        const t = Math.min(1, (now - t0) / dur);
        show(from + (to - from) * ease(t));
        if (t < 1) raf = requestAnimationFrame(tick); else settle(on);
      };
      raf = requestAnimationFrame(tick);
    };
    // Start in the "before" state so the visitor gets to make the build fast.
    show(before); settle(false); bench.classList.add("armed");
    sw.addEventListener("click", () => { bench.classList.remove("armed"); go(sw.getAttribute("aria-checked") !== "true"); });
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
  // ---------------------------------------------------------------- Forge timeline + anvil
  const anvil = document.querySelector("[data-anvil]");
  const heat = (level) => {
    if (!anvil) return;
    if (level == null) anvil.style.removeProperty("--fill"); else anvil.style.setProperty("--fill", level);
    anvil.classList.toggle("forging", +(level ?? anvil.style.getPropertyValue("--p")) >= 1);
  };
  if (anvil && !calm && "IntersectionObserver" in window) {
    // Start cold; heat up to the real level when the anvil comes into view.
    heat("0");
    const io = new IntersectionObserver((es) => {
      if (!es.some((e) => e.isIntersecting)) return;
      io.disconnect();
      setTimeout(() => heat(null), 150);
    }, { threshold: .5 });
    io.observe(anvil);
  }
  const tl = document.querySelector("[data-timeline]");
  if (tl) {
    const tabs = [...tl.querySelectorAll('[role="tab"]')];
    const panels = [...tl.querySelectorAll('[role="tabpanel"]')];
    const select = (tab, focus = false) => {
      tabs.forEach((t) => {
        const on = t === tab;
        t.setAttribute("aria-selected", String(on));
        t.tabIndex = on ? 0 : -1;
      });
      panels.forEach((p) => { p.hidden = p.id !== tab.getAttribute("aria-controls"); });
      if (focus) tab.focus();
    };
    select(tabs.find((t) => t.getAttribute("aria-selected") === "true") || tabs[0]);
    tabs.forEach((t, i) => {
      t.addEventListener("click", () => select(t));
      t.addEventListener("keydown", (e) => {
        const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (d) { e.preventDefault(); select(tabs[(i + d + tabs.length) % tabs.length], true); }
      });
      // Hovering a phase heats the anvil to the end of that phase.
      t.addEventListener("mouseenter", () => heat(t.dataset.level));
      t.addEventListener("mouseleave", () => heat(null));
      t.addEventListener("focus", () => heat(t.dataset.level));
      t.addEventListener("blur", () => heat(null));
    });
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
