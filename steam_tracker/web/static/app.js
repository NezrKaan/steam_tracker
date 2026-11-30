/* Steam Tracker web GUI - single-page app, no build step. All data is inserted with textContent. */
(function () {
  "use strict";
  const { h } = Charts;
  const t = (key, params) => I18N.t(key, params);
  const F = I18N.fmt;
  const main = document.getElementById("main");

  const app = {
    meta: null,
    snapshot: null,
    seq: 0,
    feed: [],
    page: null, // {name, cleanup, onState}
    pollTimer: null,
    clockTimer: null,
  };

  // ================================================================ API
  class ApiError extends Error {
    constructor(code, message, status) { super(message || code); this.code = code; this.status = status; }
  }
  async function api(path, { method = "GET", body } = {}) {
    const opts = { method, headers: { Accept: "application/json" }, credentials: "same-origin" };
    if (method !== "GET") {
      opts.headers["X-Requested-With"] = "steam-tracker";
      if (body !== undefined) {
        opts.headers["Content-Type"] = "application/json";
        opts.body = JSON.stringify(body);
      }
    }
    let res;
    try {
      res = await fetch(path, opts);
    } catch (e) {
      throw new ApiError("offline", t("err.server_unreachable"), 0);
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new ApiError(data.error || "http", data.message || `HTTP ${res.status}`, res.status);
    return data;
  }
  function errorText(err) {
    const key = `err.${err.code}`;
    const text = I18N.has(key) ? t(key) : err.message;
    return text;
  }
  const withLang = (path) => path + (path.includes("?") ? "&" : "?") + "lang=" + I18N.lang;
  /* Reports lead with daily activity; game details (top games, game sessions, library, achievements,
     Steam level, Steam-reported playtime) only show when they are switched on in Settings. */
  const showGames = () => !!(app.meta && app.meta.show_games);
  const GAME_KINDS = new Set(["level", "library", "playtime", "achievements"]);
  const visibleKind = (kind) => showGames() || !GAME_KINDS.has(kind);

  // ================================================================ small UI helpers
  function toast(text, kind) {
    const el = h("div", { class: "toast" + (kind === "err" ? " err" : "") }, text);
    document.getElementById("toasts").appendChild(el);
    setTimeout(() => el.remove(), kind === "err" ? 6000 : 3200);
  }
  function busy(button, on) {
    if (!button) return;
    if (on) {
      button.dataset.label = button.textContent;
      button.disabled = true;
      button.replaceChildren(h("span", { class: "spin" }), button.dataset.label);
    } else {
      button.disabled = false;
      button.replaceChildren(button.dataset.label || "");
    }
  }
  function avatar(url, name, size) {
    const initial = (name || "?").trim().charAt(0).toUpperCase() || "?";
    const fallback = h("span", { class: "avatar" + (size ? " " + size : ""), "aria-hidden": "true" }, initial);
    if (!url) return fallback;
    const img = h("img", { class: "avatar" + (size ? " " + size : ""), src: url, alt: "", loading: "lazy", referrerpolicy: "no-referrer" });
    img.addEventListener("error", () => img.replaceWith(fallback));
    return img;
  }
  function stateText(state, game) {
    return state === "ingame" && game ? t("state.ingame") : t(`state.${state || "unknown"}`);
  }
  function statusLine(p) {
    const wrap = h("span", { class: "tile-status" }, h("span", { class: `dot ${p.state}` }),
      h("span", { class: `state-label ${p.state}` }, stateText(p.state, p.game)));
    if (p.game) wrap.appendChild(h("span", { class: "game" }, p.game));
    return wrap;
  }
  function clear(el) { el.replaceChildren(); return el; }
  /* Styled confirm dialog. Resolves {ok, checked}. */
  function confirmDialog({ title, body, confirm, danger, checkbox }) {
    return new Promise((resolve) => {
      const box = checkbox ? h("input", { type: "checkbox" }) : null;
      const ok = h("button", { class: "btn " + (danger ? "danger-solid" : "primary"), type: "submit", value: "ok" }, confirm);
      const cancel = h("button", { class: "btn ghost", type: "submit", value: "cancel", formnovalidate: true }, t("common.cancel"));
      const form = h("form", { method: "dialog" },
        h("h2", {}, title),
        body ? h("p", { class: "muted" }, body) : null,
        box ? h("label", { class: "check" }, box, h("span", {}, checkbox)) : null,
        h("div", { class: "row", style: "justify-content:flex-end;margin-top:20px" }, cancel, ok));
      const dlg = h("dialog", { class: "modal", "aria-label": title }, form);
      document.body.appendChild(dlg);
      dlg.addEventListener("close", () => {
        resolve({ ok: dlg.returnValue === "ok", checked: box ? box.checked : false });
        dlg.remove();
      });
      dlg.showModal();
      cancel.focus();
    });
  }
  function section(title) { return h("h2", { class: "section" }, title); }
  /* translated sentence with its values in bold */
  function tb(key, params, attrs = {}) {
    return h("span", {}, I18N.tpl(key, params).map((seg) => (typeof seg === "string" ? seg : h("b", attrs[seg.name] || {}, seg.value))));
  }
  /* Refresh clock-dependent text in place (durations, "x minutes ago", local clocks, ribbon now-lines). */
  function tickLive(root, now) {
    root.querySelectorAll("[data-since]").forEach((el) => { el.textContent = (el.dataset.prefix || "") + F.duration(now - Number(el.dataset.since)); });
    root.querySelectorAll("[data-ago]").forEach((el) => { el.textContent = F.ago(Number(el.dataset.ago), now); });
    root.querySelectorAll("[data-clock]").forEach((el) => { el.textContent = F.hhmm(localHour(now, Number(el.dataset.clock))); });
    root.querySelectorAll(".ribbon-now[data-offset]").forEach((el) => {
      el.style.left = `calc(${(localHour(now, Number(el.dataset.offset)) / 24) * 100}% - 1px)`;
    });
  }
  function externalLink(href, label) {
    return h("a", { href, target: "_blank", rel: "noopener noreferrer" }, label);
  }
  function confBadge(conf) {
    return h("span", { class: `conf ${conf}`, title: t(`conf.${conf}.hint`) },
      h("span", { class: "bars", "aria-hidden": "true" }, h("i"), h("i"), h("i")), t(`conf.${conf}`));
  }
  const ICONS = {
    data: "M4 12h4l3-8 4 16 3-8h4", timezone: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zm0 4v5l3 2",
    schedule: "M4 6h16M4 12h10M4 18h6", activity: "M4 18V10M10 18V6M16 18v-5M22 18H2",
    games: "M6 9h4M8 7v4M15 10h.01M18 8h.01M3 14l2-6h14l2 6-3 3-3-2H9l-3 2z", profile: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm-7 9a7 7 0 0 1 14 0",
  };
  function icon(category) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", ICONS[category] || ICONS.data);
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", "currentColor");
    path.setAttribute("stroke-width", "2");
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("stroke-linejoin", "round");
    svg.appendChild(path);
    return svg;
  }

  // ================================================================ theme & language
  function applyTheme(pref) {
    const resolved = pref === "dark" || (pref !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
    document.documentElement.dataset.theme = resolved;
  }
  function themePref() { try { return localStorage.getItem("st-theme") || "system"; } catch (e) { return "system"; } }
  function setThemePref(v) { try { localStorage.setItem("st-theme", v); } catch (e) { /* storage unavailable */ } applyTheme(v); }
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => applyTheme(themePref()));

  function translateStatic() {
    document.documentElement.lang = I18N.lang;
    document.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  }

  // ================================================================ figure container (chart + table view)
  const resizeObs = new ResizeObserver((entries) => {
    for (const entry of entries) {
      const el = entry.target;
      const w = Math.round(entry.contentRect.width);
      if (!el.__render || !w || w === el.__w) continue;
      el.__w = w;
      if (!el.__queued) {
        el.__queued = true;
        requestAnimationFrame(() => { el.__queued = false; if (el.isConnected) el.__render(); });
      }
    }
  });
  function figure({ title, sub, wide, legend, foot, render, table, id }) {
    const body = h("div", { class: "figure-body" });
    const tools = h("div", { class: "tools" });
    const fig = h("figure", { class: "figure" + (wide ? " wide" : ""), id: id || null });
    let showTable = false;
    const head = h("div", { class: "figure-head" }, h("div", {}, h("h3", { class: "figure-title" }, title), sub ? h("p", { class: "figure-sub" }, sub) : null), tools);
    if (table) {
      const btn = h("button", { class: "btn ghost small", type: "button", "aria-pressed": "false" }, t("fig.table"));
      btn.addEventListener("click", () => {
        showTable = !showTable;
        btn.setAttribute("aria-pressed", String(showTable));
        btn.textContent = showTable ? t("fig.chart") : t("fig.table");
        draw();
      });
      tools.appendChild(btn);
    }
    function draw() {
      Charts.tip.hide();
      if (showTable) {
        const { headers, rows, align } = table();
        const tbl = h("table", { class: "data" });
        tbl.appendChild(h("thead", {}, h("tr", {}, headers.map((x, i) => h("th", { class: align && align[i] === "r" ? "r" : null }, x)))));
        const tb = h("tbody");
        rows.forEach((r) => tb.appendChild(h("tr", {}, r.map((c, i) => h("td", { class: align && align[i] === "r" ? "r" : null }, c)))));
        tbl.appendChild(tb);
        body.replaceChildren(h("div", { class: "table-wrap" }, tbl));
      } else {
        render(body);
      }
    }
    fig.append(head);
    if (legend) fig.append(legend);
    fig.append(body);
    if (foot) fig.append(h("p", { class: "figure-foot" }, foot));
    // First draw happens when the figure is laid out (the observer fires once it has a width),
    // later draws whenever its width changes.
    body.__render = () => { if (!showTable) draw(); };
    resizeObs.observe(body);
    return fig;
  }
  function legendOf(items, line) {
    return h("div", { class: "legend" }, items.filter(Boolean).map((it) =>
      h("span", { class: "key" }, h("span", { class: (line || it.line ? "ln" : "sw") + (it.cls ? ` ${it.cls}` : ""), style: it.cls ? (it.style || null) : `background:${it.color}${it.style ? ";" + it.style : ""}` }), it.label)));
  }

  /* Tracked profiles played with: total time, how sure, sessions and games. */
  function partnerList(items, opts = {}) {
    const max = Math.max(1, ...items.map((x) => x.seconds));
    return h("div", { class: "partners" }, items.map((x) => {
      const recent = x.last && Date.now() / 1000 - x.last < 300;
      const sessions = recent ? t("together.now", { n: x.sessions })
        : x.sessions === 1 ? t("together.sessions_one", { ago: F.ago(x.last) }) : t("together.sessions", { n: x.sessions, ago: F.ago(x.last) });
      const games = x.games && x.games.length ? t("together.mostly", { game: x.games[0].name }) : null;
      const name = opts.pair || !x.steamid ? h("span", { class: "who" }, x.name) : h("a", { class: "who", href: `#/profile/${x.steamid}` }, x.name);
      const sure = Math.min(x.seconds, x.confirmed_seconds || 0);
      return h("div", { class: "partner" },
        h("div", { style: "min-width:0" }, name, h("span", { class: `basis ${x.basis}` }, t(`together.${x.basis}`)),
          h("div", { class: "meta" }, [sessions, games].filter(Boolean).join(", "))),
        h("div", { class: "total" }, F.duration(x.seconds)),
        h("div", { class: "track", "aria-hidden": "true" },
          h("span", { class: "confirmed", style: `width:${(sure / max) * 100}%` }),
          h("span", { class: "likely", style: `width:${((x.seconds - sure) / max) * 100}%` })));
    }));
  }

  // ================================================================ engine status (top bar) & polling
  function renderEngine() {
    const el = document.getElementById("engine");
    const snap = app.snapshot;
    if (!snap) { el.replaceChildren(); return; }
    const st = snap.status;
    const parts = [];
    let dotCls = "", label = "", title = null;
    if (snap.setup_required) { dotCls = "warn"; label = t("engine.setup"); }
    else if (st.state === "running" && st.failures) { dotCls = "warn"; label = t("engine.reconnecting"); title = st.last_error; }
    else if (st.state === "running") { dotCls = "live"; label = t("engine.live"); }
    else if (st.state === "error") {
      dotCls = "err";
      label = st.error_code === "invalid_key" ? t("engine.bad_key") : st.error_code === "locked" ? t("engine.locked") : t("engine.error");
      title = st.error;
    }
    else { dotCls = ""; label = t("engine.stopped"); }
    parts.push(h("span", { class: "state", title: title || label }, h("span", { class: `dot ${dotCls || "offline"}` }), h("span", { class: "state-text" }, label)));
    if (label !== app.engineLabel) {
      app.engineLabel = label;
      const live = document.getElementById("engine-live");
      if (live) live.textContent = label;
    }
    if (st.state === "running" && st.next_poll_at) {
      const secs = Math.max(0, Math.round(st.next_poll_at - Date.now() / 1000));
      parts.push(h("span", { class: "meta" }, t("engine.next", { s: secs })));
    }
    if (!snap.setup_required) {
      const running = st.state === "running";
      const btn = h("button", { class: "btn small" + (running ? "" : " primary"), type: "button" }, running ? t("engine.stop") : t("engine.start"));
      btn.addEventListener("click", async () => {
        busy(btn, true);
        try {
          await api(running ? "/api/engine/stop" : "/api/engine/start", { method: "POST" });
          await poll();
        } catch (e) { toast(errorText(e), "err"); }
        busy(btn, false);
      });
      parts.push(btn);
    }
    el.replaceChildren(...parts);
  }

  function mergeEvents(events) {
    if (!events || !events.length) return;
    const fresh = events.filter((e) => e.seq > app.seq);
    if (!fresh.length) return;
    app.seq = Math.max(app.seq, ...fresh.map((e) => e.seq));
    app.feed = fresh.concat(app.feed).sort((a, b) => b.seq - a.seq).slice(0, 120);
  }

  async function poll() {
    try {
      const snap = await api(`/api/state?after=${app.seq}`);
      mergeEvents(snap.events);
      app.snapshot = snap;
      renderEngine();
      if (app.page && app.page.onState) app.page.onState(snap);
    } catch (e) {
      if (e.code === "offline") {
        const el = document.getElementById("engine");
        el.replaceChildren(h("span", { class: "state" }, h("span", { class: "dot err" }), t("engine.server_down")));
      }
    }
  }
  function startPolling() {
    clearInterval(app.pollTimer);
    app.pollTimer = setInterval(() => { if (!document.hidden) poll(); }, 3000);
    clearInterval(app.clockTimer);
    app.clockTimer = setInterval(() => { renderEngine(); if (app.page && app.page.onTick) app.page.onTick(); }, 1000);
  }

  // ================================================================ router
  const routes = [
    [/^#?\/?$/, "overview"],
    [/^#\/setup$/, "setup"],
    [/^#\/profile\/(\d{17})$/, "profile"],
    [/^#\/lookup(?:\?q=(.*))?$/, "lookup"],
    [/^#\/compare$/, "compare"],
    [/^#\/history$/, "history"],
    [/^#\/settings(?:#([a-z-]+))?$/, "settings"],
  ];
  function route() {
    const hash = location.hash || "#/";
    if (app.page && app.page.cleanup) app.page.cleanup();
    Charts.tip.hide();
    app.page = null;
    for (const [re, name] of routes) {
      const m = hash.match(re);
      if (!m) continue;
      if (app.meta && app.meta.setup_required && !["setup", "settings"].includes(name)) { location.hash = "#/setup"; return; }
      const navName = name === "profile" ? "overview" : name;
      document.querySelectorAll("[data-nav]").forEach((a) => {
        if (a.dataset.nav === navName) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      });
      clear(main);
      main.classList.remove("loading");
      pages[name](m[1] ? decodeURIComponent(m[1]) : undefined);
      window.scrollTo(0, 0);
      return;
    }
    location.hash = "#/";
  }

  const pages = {};

  // ================================================================ setup wizard
  pages.setup = function () {
    document.title = `${t("setup.title")} · Steam Tracker`;
    const wrap = h("div", { class: "setup" });
    main.appendChild(wrap);
    let step = app.meta && app.meta.has_key ? 2 : 1;
    function steps() {
      return h("ol", { class: "steps" }, [1, 2, 3].map((n) => h("li", { class: n === step ? "on" : n < step ? "done" : "", "aria-current": n === step ? "step" : null },
        h("span", { class: "n" }, String(n)), t(`setup.step${n}`))));
    }
    function stepKey() {
      const input = h("input", { class: "input", type: "password", autocomplete: "off", spellcheck: "false", placeholder: t("setup.key_placeholder"), "aria-label": t("settings.api_key"), style: "flex:1;min-width:240px" });
      const btn = h("button", { class: "btn primary", type: "submit" }, t("setup.verify"));
      const msg = h("div", { "aria-live": "polite" });
      const form = h("form", { class: "stack" }, h("div", { class: "row" }, input, btn), msg);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        busy(btn, true);
        msg.replaceChildren();
        try {
          const res = await api("/api/settings/api-key", { method: "POST", body: { api_key: input.value.trim() } });
          app.meta = await api("/api/meta");
          if (!res.verified) toast(t("setup.saved_unverified"));
          step = 2; draw();
        } catch (err) {
          msg.replaceChildren(h("div", { class: "notice err" }, errorText(err)));
        }
        busy(btn, false);
      });
      return [
        h("h1", {}, t("setup.key_title")),
        h("p", { class: "muted" }, t("setup.key_intro")),
        h("ol", { class: "how" }, h("li", {}, t("setup.key_how1"), " ", externalLink("https://steamcommunity.com/dev/apikey", "steamcommunity.com/dev/apikey")),
          h("li", {}, t("setup.key_how2")), h("li", {}, t("setup.key_how3"))),
        form,
        h("p", { class: "faint", style: "font-size:13px" }, t("setup.key_privacy")),
      ];
    }
    function stepTargets() {
      const input = h("textarea", { class: "input wide", rows: "3", placeholder: t("add.placeholder_multi"), "aria-label": t("add.label") });
      const btn = h("button", { class: "btn primary", type: "submit" }, t("setup.add"));
      const results = h("div", { class: "stack" });
      const form = h("form", { class: "stack" }, input, h("div", { class: "row" }, btn, h("button", { class: "btn ghost", type: "button", onclick: () => { step = 3; draw(); } }, t("setup.skip"))), results);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const targets = input.value.split(/[\s,]+/).map((x) => x.trim()).filter(Boolean);
        if (!targets.length) return;
        busy(btn, true);
        try {
          const res = await api("/api/targets", { method: "POST", body: { targets } });
          results.replaceChildren(addResults(res.results));
          if (res.results.some((r) => r.status === "added" || r.status === "exists")) { step = 3; setTimeout(draw, 900); }
        } catch (err) { results.replaceChildren(h("div", { class: "notice err" }, errorText(err))); }
        busy(btn, false);
      });
      return [h("h1", {}, t("setup.targets_title")), h("p", { class: "muted" }, t("setup.targets_intro")), form];
    }
    function stepDone() {
      return [
        h("h1", {}, t("setup.done_title")),
        h("p", { class: "muted" }, t("setup.done_intro")),
        h("div", { class: "row" }, h("a", { class: "btn primary", href: "#/" }, t("setup.open_overview")), h("a", { class: "btn", href: "#/settings" }, t("setup.open_settings"))),
      ];
    }
    function draw() {
      wrap.replaceChildren(steps(), ...(step === 1 ? stepKey() : step === 2 ? stepTargets() : stepDone()));
      const first = wrap.querySelector("input, textarea");
      if (first) first.focus();
    }
    draw();
  };

  function addResults(results) {
    return h("div", { class: "panel" }, results.map((r) => {
      const ok = r.status === "added" || r.status === "exists";
      return h("div", { class: "list-row" },
        ok ? avatar(r.avatar, r.name, "sm") : h("span", { class: "avatar sm" }, "!"),
        h("div", { style: "min-width:0" }, h("div", { style: "font-weight:600" }, r.name || r.input),
          h("div", { class: "faint", style: "font-size:12px" }, r.steamid || r.message || "")),
        h("span", { class: "spacer" }),
        h("span", { class: ok ? "tag" : "tag bad" }, t(`add.${r.status}`)));
    }));
  }

  // ================================================================ overview
  pages.overview = function () {
    document.title = "Steam Tracker";
    const head = h("div", { class: "page-head" }, h("div", {}, h("h1", { class: "page-title" }, t("overview.title")), h("p", { class: "page-sub" }, t("overview.sub"))));
    const input = h("input", { class: "input", type: "text", placeholder: t("add.placeholder"), "aria-label": t("add.label"), autocomplete: "off", spellcheck: "false" });
    const addBtn = h("button", { class: "btn primary", type: "submit" }, t("add.button"));
    const addResultsBox = h("div");
    const addForm = h("form", { class: "add-bar" }, input, addBtn);
    addForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const targets = input.value.split(/[\s,]+/).map((x) => x.trim()).filter(Boolean);
      if (!targets.length) return;
      busy(addBtn, true);
      try {
        const res = await api("/api/targets", { method: "POST", body: { targets } });
        const added = res.results.filter((r) => r.status === "added");
        if (added.length) toast(t("add.toast", { n: added.length }));
        addResultsBox.replaceChildren(res.results.some((r) => r.status !== "added") ? addResults(res.results) : "");
        input.value = "";
        poll();
      } catch (err) { toast(errorText(err), "err"); }
      busy(addBtn, false);
    });
    const nowLine = h("div", { class: "now-line" });
    const tileCache = new Map();
    const tiles = h("div", { class: "tiles" });
    const feed = h("div", { class: "feed" });
    const layout = h("div", { class: "split" },
      h("section", { "aria-label": t("overview.profiles") }, nowLine, tiles),
      h("section", { class: "panel", "aria-label": t("overview.feed") }, h("h3", {}, t("overview.feed")), feed));
    main.append(head, addForm, addResultsBox, layout);

    function renderTiles(snap) {
      const profiles = snap.profiles || [];
      const counts = {};
      profiles.forEach((p) => { counts[p.state] = (counts[p.state] || 0) + 1; });
      nowLine.replaceChildren(...(profiles.length ? ["ingame", "online", "away", "offline"].filter((k) => counts[k] || k === "ingame").map((k) =>
        h("span", { class: "count" }, h("span", { class: `dot ${k}` }), h("strong", {}, String(counts[k] || 0)), t(`count.${k}`))) : []));
      if (!profiles.length) {
        tiles.replaceChildren(h("div", { class: "panel empty" }, h("p", {}, t("overview.empty")), h("p", { class: "faint" }, t("overview.empty_hint"))));
        return;
      }
      const now = snap.now || Date.now() / 1000;
      // Rebuild a tile only when its data changed, so hover and keyboard focus survive the 3-second refresh.
      const els = profiles.map((p) => {
        const sig = JSON.stringify({ ...p, last_seen: 0 });
        const hit = tileCache.get(p.steamid);
        if (hit && hit.sig === sig) return hit.el;
        const el = tile(p, now);
        tileCache.set(p.steamid, { sig, el });
        return el;
      });
      const current = Array.from(tiles.children);
      if (current.length !== els.length || current.some((c, i) => c !== els[i])) {
        const focusedId = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.steamid : null;
        tiles.replaceChildren(...els);
        const again = focusedId && tiles.querySelector(`[data-steamid="${focusedId}"]`);
        if (again) again.focus();
      }
      tickLive(tiles, now);
    }
    let feedTop = -1;
    function renderFeed() {
      const items = app.feed.filter((e) => visibleKind(e.kind));
      const top = items.length ? items[0].seq : 0;
      if (top === feedTop && feed.childNodes.length) { tickLive(feed, Date.now() / 1000); return; }
      feedTop = top;
      if (!items.length) { feed.replaceChildren(h("p", { class: "muted", style: "margin:0" }, t("overview.feed_empty"))); return; }
      feed.replaceChildren(...items.slice(0, 15).map((e) => feedItem(e)));
      if (items.length > 15) feed.appendChild(h("p", { class: "feed-more" }, h("a", { href: "#/history" }, t("overview.feed_all"))));
    }
    const snap = app.snapshot;
    if (snap) { renderTiles(snap); renderFeed(); }
    app.page = {
      name: "overview",
      onState: (s) => { renderTiles(s); renderFeed(); },
      onTick: () => tickLive(tiles, Date.now() / 1000),
    };
    if (!snap) poll();
  };

  function tile(p, now) {
    const link = h("a", { class: "tile" + (p.stale || p.state === "offline" || p.state === "private" ? " dim" : ""), href: `#/profile/${p.steamid}`, "data-steamid": p.steamid });
    const head = h("div", { class: "tile-head" }, avatar(p.avatar, p.name),
      h("div", { style: "min-width:0" }, h("div", { class: "tile-name" }, p.name), statusLine(p)));
    if (p.banned) head.appendChild(h("span", { class: "tag bad", style: "margin-left:auto" }, t("tile.ban")));
    link.appendChild(head);
    const facts = h("div", { class: "tile-facts" });
    const online = !["offline", "private", "waiting", "missing", "unknown"].includes(p.state);
    if (p.since && online) {
      const d = (p.since_exact ? "" : "≥ ") + F.duration(now - p.since);
      const live = { d: { "data-since": p.since, "data-prefix": p.since_exact ? "" : "≥ " } };
      facts.appendChild(p.game ? tb("tile.playing_for", { d }, live) : tb("tile.state_for", { d, state: t(`statel.${p.state}`) }, live));
    } else if (!online && p.last_online) {
      facts.appendChild(tb("tile.last_online", { ago: F.ago(p.last_online, now) }, { ago: { "data-ago": p.last_online } }));
    }
    if (p.today_online >= 60) {
      const d = F.duration(p.today_online);
      // when they first came online today; "already on" when tracking resumed while they were online
      if (p.first_today) facts.appendChild(tb(p.first_today_exact ? "tile.today_first" : "tile.today_already", { d, t: F.time(p.first_today) }));
      else facts.appendChild(tb("tile.today", { d }));
    }
    if (p.client && p.client !== "desktop" && online && I18N.has(`client.${p.client}`)) facts.appendChild(h("span", {}, t(`client.${p.client}`)));
    if (facts.childNodes.length) link.appendChild(facts);
    const notes = [];
    if (p.together && p.together.length) {
      notes.push(h("div", { class: "tile-note" }, h("span", { class: "sw together", "aria-hidden": "true" }), tb("tile.together", { names: p.together.join(", ") })));
    }
    const hl = p.hidden_last;
    if (hl && now - hl.end < 12 * 3600) {
      const text = tb("tile.hidden", { game: hl.game || "?", ago: F.ago(hl.end, now) }, { ago: { "data-ago": hl.end } });
      notes.push(h("div", { class: "tile-note", title: t("legend.hidden") }, h("span", { class: "sw hidden", "aria-hidden": "true" }), text));
    }
    if (notes.length) link.appendChild(h("div", { class: "tile-notes" }, notes));
    if (p.tz && p.tz.usable) {
      const local = localHour(now, p.tz.offset);
      const caption = h("div", { class: "ribbon-caption" },
        h("span", {}, t("tile.their_time"), " ", h("b", { "data-clock": p.tz.offset }, F.hhmm(local)), " ", F.offset(p.tz.offset)),
        h("span", { title: t(`conf.${p.tz.confidence}.hint`) }, t(`conf.${p.tz.confidence}`)));
      if (p.hourly && p.hourly.some((v) => v)) {
        link.appendChild(Charts.ribbon(rotate(p.hourly, p.tz.offset), { nowHour: local, nowOffset: p.tz.offset, ariaLabel: t("ribbon.aria"), caption }));
      } else {
        link.appendChild(caption);
      }
    }
    return link;
  }
  function localHour(now, offset) { const v = ((now / 3600 + offset) % 24 + 24) % 24; return v; }
  function rotate(utcValues, offset) {
    const shift = Math.round(offset);
    return Array.from({ length: 24 }, (_, hr) => utcValues[((hr - shift) % 24 + 24) % 24]);
  }
  /* opts.dayGrouped: the surrounding list already shows the date, so only the time is needed */
  function feedItem(e, opts = {}) {
    const who = e.name ? h("span", { class: "who" }, e.name) : null;
    const link = who && e.steamid ? h("a", { href: `#/profile/${e.steamid}`, class: "who-link" }, who) : who;
    const now = Date.now() / 1000;
    const today = opts.dayGrouped || F.dayKey(e.at) === F.dayKey(now);
    const stamp = h("time", { datetime: new Date(e.at * 1000).toISOString(), title: F.dateTime(e.at) }, F.time(e.at),
      today ? null : h("span", { class: "day" }, F.dayShort(e.at)));
    return h("div", { class: "feed-item" + (e.history ? " history" : "") + (e.level === "error" || e.level === "warn" ? " warn" : "") },
      stamp,
      h("div", {}, h("span", { class: `kind kind-${e.kind}`, role: "img", "aria-label": t(`kind.${e.kind}`), title: t(`kind.${e.kind}`) }),
        link, link ? " " : null, h("span", {}, link ? I18N.eventText(e.kind, e.text, e.data) : capitalize(I18N.eventText(e.kind, e.text, e.data)))));
  }
  function capitalize(text) { return text ? text.charAt(0).toLocaleUpperCase(I18N.lang) + text.slice(1) : text; }

  // ================================================================ profile
  pages.profile = function (steamid) {
    document.title = "Steam Tracker";
    const box = h("div", { class: "stack" }, h("p", { class: "muted" }, t("common.loading")));
    main.appendChild(box);
    let data = null;
    let live = null;
    async function load(refresh, button) {
      try {
        if (refresh) {
          busy(button, true);
          data = await api(withLang(`/api/profile/${steamid}/refresh`), { method: "POST", body: { games: 25 } });
          toast(t("profile.refreshed"));
        } else {
          data = await api(withLang(`/api/profile/${steamid}`));
        }
        draw();
      } catch (err) {
        if (refresh) toast(errorText(err), "err");
        else box.replaceChildren(h("div", { class: "notice err" }, errorText(err)), h("p", {}, h("a", { href: "#/" }, t("common.back"))));
      }
      if (refresh) busy(button, false);
    }
    function draw() {
      document.title = `${data.player.name} · Steam Tracker`;
      live = (app.snapshot && (app.snapshot.profiles || []).find((p) => p.steamid === steamid)) || null;
      box.replaceChildren(...renderReport(data, {
        live,
        onRefresh: (btn) => load(true, btn),
        onRemove: () => removeProfile(steamid, data.player.name),
      }));
    }
    app.page = {
      name: "profile",
      onState: (snap) => {
        if (!data) return;
        const p = (snap.profiles || []).find((x) => x.steamid === steamid);
        const slot = document.getElementById("live-status");
        if (p && slot) slot.replaceChildren(statusLine(p));
      },
      onTick: () => tickLive(box, Date.now() / 1000),
    };
    load(false);
  };

  async function removeProfile(steamid, name, onDone) {
    const answer = await confirmDialog({
      title: t("profile.remove_confirm", { name }), body: t("profile.remove_body"),
      checkbox: t("profile.purge_label"), confirm: t("profile.remove"), danger: true,
    });
    if (!answer.ok) return;
    try {
      await api(`/api/targets/${steamid}${answer.checked ? "?purge=1" : ""}`, { method: "DELETE" });
      toast(t(answer.checked ? "profile.purged" : "profile.removed", { name }));
      poll();
      if (onDone) onDone(); else location.hash = "#/";
    } catch (err) { toast(errorText(err), "err"); }
  }

  // ---------------------------------------------------------------- report (shared by profile & lookup)
  function renderReport(d, opts = {}) {
    const out = [];
    const p = d.player || {};
    const tz = d.timezone;
    const theirs = d.clock && d.clock.theirs;
    const clockLabel = theirs ? t("clock.theirs", { tz: F.offset(d.clock.offset) }) : t("clock.yours", { tz: F.offset(d.clock.offset) });
    const games = showGames();
    const insightList = (d.insights || []).filter((i) => games || i.category !== "games");

    // header
    const actions = h("div", { class: "actions" });
    if (opts.onRefresh) {
      const b = h("button", { class: "btn", type: "button" }, t("profile.refresh"));
      b.addEventListener("click", () => opts.onRefresh(b));
      actions.appendChild(b);
    }
    if (d.tracked) actions.appendChild(h("a", { class: "btn", href: `/api/export?format=csv&steamid=${d.steamid}`, download: "" }, t("profile.export")));
    if (opts.onTrack) {
      const b = h("button", { class: "btn primary", type: "button" }, t("lookup.track"));
      b.addEventListener("click", () => opts.onTrack(b));
      actions.appendChild(b);
    }
    if (opts.onRemove && d.tracked) actions.appendChild(h("button", { class: "btn ghost danger", type: "button", onclick: opts.onRemove }, t("profile.remove")));
    const statusSlot = h("div", { id: "live-status" }, statusLine(opts.live || { state: p.state, game: p.game }));
    out.push(h("section", { class: "profile-head" },
      avatar(p.avatar, p.name, "lg"),
      h("div", { style: "min-width:0" },
        h("h1", { class: "name" }, p.name || d.steamid),
        statusSlot,
        h("div", { class: "ids" }, h("span", {}, d.steamid), h("span", { class: "alt" }, d.steam2), h("span", { class: "alt" }, d.steam3),
          p.profile_url ? externalLink(p.profile_url, t("profile.open_steam")) : null,
          h("span", {}, d.tracked ? t("profile.tracked") : t("profile.not_tracked")))),
      actions));

    // their clock + kpis: daily activity first, game figures only with game details on
    const k = d.kpis || {};
    const prof = d.profile || {};
    const kpis = [];
    const tracked = k.online_per_day !== null && k.online_per_day !== undefined && k.observed_days > 0;
    if (tracked) kpis.push(kpi(t("kpi.online_per_day"), F.duration(k.online_per_day), t("kpi.over_days", { n: F.num(k.observed_days, 1) })));
    if (k.observed_full_days) kpis.push(kpi(t("kpi.active_days"), `${k.active_days}/${k.observed_full_days}`, t("kpi.active_hint")));
    if (k.usual) kpis.push(kpi(t("kpi.usual"), `${F.hhmm(k.usual.first)}–${F.hhmm(k.usual.last)}`, t("kpi.usual_sub", { clock: t(theirs ? "clock.theirs_short" : "clock.yours_short") })));
    // a rough estimate has no clock face next to the numbers, so it gets a tile of its own
    if (tz && tz.offset !== null && tz.offset !== undefined && !theirs) kpis.push(kpi(t("kpi.timezone"), tz.label || F.offset(tz.offset), t(`conf.${tz.confidence}`)));
    if (k.hidden_total >= 15 * 60) kpis.push(kpi(t("kpi.hidden"), F.duration(k.hidden_total), t("kpi.hidden_sub")));
    if (k.untracked_total >= 30 * 60) kpis.push(kpi(t("kpi.untracked"), F.duration(k.untracked_total), t("kpi.untracked_sub")));
    if (games) {
      if (tracked) kpis.push(kpi(t("kpi.in_game_per_day"), F.duration(k.in_game_per_day), k.online_per_day ? t("kpi.share", { p: F.pct(k.in_game_per_day / k.online_per_day) }) : ""));
      if (k.median_session) kpis.push(kpi(t("kpi.median_session"), F.duration(k.median_session), t("kpi.sessions", { n: k.sessions })));
      if (prof.library && prof.library.count) kpis.push(kpi(t("kpi.library"), F.num(prof.library.count, 0), t("kpi.library_hours", { h: F.num(prof.library.hours, 0) })));
      if (prof.level) kpis.push(kpi(t("kpi.level"), String(prof.level.level), t("kpi.badges", { n: prof.level.badges })));
    }

    if (tz && tz.offset !== null && theirs) {
      const now = Date.now() / 1000;
      const local = localHour(now, tz.offset);
      const ribbonValues = tz.observed_local && tz.observed_local.length ? tz.observed_local : null;
      const clock = h("section", { class: "clockface" },
        h("div", { class: "muted" }, t("clock.their_time")),
        h("div", { class: "row", style: "align-items:baseline;gap:14px" }, h("span", { class: "big", id: "their-clock", "data-clock": tz.offset }, F.hhmm(local)),
          h("span", { class: "muted" }, F.offset(tz.offset)), confBadge(tz.confidence)),
        ribbonValues ? Charts.ribbon(ribbonValues, { nowHour: local, nowOffset: tz.offset, large: true, ariaLabel: t("ribbon.aria"),
          caption: h("div", { class: "ribbon-caption" }, h("span", {}, t("ribbon.caption"))) }) : null);
      out.push(h("div", { class: "split", style: "margin-bottom:22px;align-items:stretch" }, kpiGrid(kpis, { margin: 0 }), clock));
    } else if (kpis.length) {
      out.push(kpiGrid(kpis));
    }

    // insights + facts
    const insights = h("ul", { class: "insights" }, insightList.map((i) => {
      const text = h("p", {}, i.text);
      const li = h("li", { class: `insight ${i.tone}` }, h("span", { class: "ico" }, icon(i.category)), text);
      if (i.chart) {
        const a = h("a", { class: "jump", href: `#fig-${i.chart}` }, t("insight.see_chart"));
        a.addEventListener("click", (e) => {
          e.preventDefault();
          const target = document.getElementById(`fig-${i.chart}`);
          if (!target) return;
          target.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
          target.classList.remove("flash"); void target.offsetWidth; target.classList.add("flash");
        });
        text.append(" ", a);
      }
      return li;
    }));
    out.push(h("div", { class: "split" },
      h("section", { class: "panel" }, h("h3", {}, t("insight.title")), insightList.length ? insights : h("p", { class: "muted" }, t("insight.none"))),
      h("section", { class: "panel" }, h("h3", {}, t("facts.title")), facts(d, games))));

    // charts
    const c = d.charts || {};
    const figs = [];
    if (c.strips && c.strips.length) figs.push(stripsFigure(c.strips, d, clockLabel));
    if (c.daily && c.daily.length) {
      const days = c.daily;
      const colors = { game: "var(--st-ingame)", online: "var(--st-online)" };
      const hidden = days.map((x) => x.hidden || 0);
      const anyHidden = hidden.some((v) => v > 0);
      figs.push(figure({
        id: "fig-daily", wide: true, title: t("chart.daily"), sub: t("chart.daily_sub", { clock: clockLabel }),
        legend: legendOf([{ label: t("legend.in_game"), color: colors.game }, anyHidden ? { label: t("legend.hidden"), cls: "tex-hidden" } : null,
          { label: t("legend.online_other"), color: colors.online }]),
        render: (el) => Charts.columns(el, {
          categories: days.map((x) => x.date), stacked: true, height: 230,
          series: [
            { label: t("legend.in_game"), color: colors.game, values: days.map((x, i) => Math.max(0, x.in_game - hidden[i])) },
            { label: t("legend.hidden_short"), color: colors.game, pattern: "estimate", values: hidden, optional: true },
            { label: t("legend.online_other"), color: colors.online, values: days.map((x) => Math.max(0, x.online - x.in_game)) },
          ],
          yFormat: (v) => F.hoursShort(v), valueFormat: (v) => F.duration(v * 3600), totalLabel: t("legend.total_online"),
          faded: (i) => days[i].observed < 12,
          extraRows: (i) => (days[i].untracked > 0.05 ? [{ value: F.duration(days[i].untracked * 3600), label: t("chart.untracked_part") }] : []),
          xLabel: (i) => (days.length <= 14 || i % Math.ceil(days.length / 10) === 0 ? F.dayShort(days[i].date) : ""),
          title: (i) => `${F.dayLong(days[i].date)}${days[i].observed < 12 ? " · " + t("chart.partial_day") : ""}`,
          ariaLabel: t("chart.daily"),
        }),
        table: () => ({ headers: [t("tbl.date"), t("legend.in_game"), t("legend.hidden_short"), t("legend.total_online"), t("tbl.observed"), t("legend.untracked")],
          align: ["l", "r", "r", "r", "r", "r"],
          rows: days.map((x) => [F.dayLong(x.date), F.duration(x.in_game * 3600), x.hidden ? F.duration(x.hidden * 3600) : "–", F.duration(x.online * 3600),
            F.duration(x.observed * 3600), x.untracked ? F.duration(x.untracked * 3600) : "–"]) }),
      }));
    }
    if (c.rhythm && c.rhythm.length >= 2) {
      const r = c.rhythm;
      const anyOpen = r.some((x) => x.first_open || x.last_open);
      const anyGap = r.some((x) => x.gaps && x.gaps.length);
      figs.push(figure({
        id: "fig-rhythm", title: t("chart.rhythm"), sub: t("chart.rhythm_sub", { clock: clockLabel }),
        legend: anyOpen || anyGap ? legendOf([
          anyOpen ? { label: t("rhythm.legend_open"), line: true, color: "var(--series-1)", style: "background:repeating-linear-gradient(90deg,var(--series-1) 0 2px,transparent 2px 5px)" } : null,
          anyGap ? { label: t("rhythm.legend_gap"), cls: "tex-unknown" } : null]) : null,
        render: (el) => Charts.ranges(el, {
          categories: r.map((x) => x.date), items: r.map((x) => ({ lo: x.first, hi: x.last, loOpen: x.first_open, hiOpen: x.last_open, gaps: x.gaps })),
          yMin: 5, yMax: 29, yTicks: [6, 9, 12, 15, 18, 21, 24, 27],
          yFormat: (v) => F.hhmm(v), color: "var(--series-1)", height: 250, night: theirs ? [24, 29] : null, nightLabel: t("chart.night"),
          xLabel: (i) => (r.length <= 10 || i % Math.ceil(r.length / 8) === 0 ? F.dayShort(r[i].date) : ""),
          title: (i) => F.dayLong(r[i].date),
          tooltip: (i) => [{ value: `${F.hhmm(r[i].first)} – ${F.hhmm(r[i].last)}`, label: t("chart.rhythm_window") }, { value: F.duration(r[i].online * 3600), label: t("legend.total_online") },
            ...(r[i].first_open ? [{ value: t("rhythm.open_start") }] : []), ...(r[i].last_open ? [{ value: t("rhythm.open_end") }] : []),
            ...(r[i].live ? [{ value: t("rhythm.live") }] : [])],
          ariaLabel: t("chart.rhythm"),
        }),
        table: () => ({ headers: [t("tbl.date"), t("tbl.first_online"), t("tbl.last_online"), t("legend.total_online")], align: ["l", "r", "r", "r"],
          rows: r.map((x) => [F.dayLong(x.date), F.hhmm(x.first), F.hhmm(x.last), F.duration(x.online * 3600)]) }),
      }));
    }
    if (c.hourly && c.hourly.some((v) => v)) {
      // Quiet hours come from this chart's own data and are already in its clock (the
      // timezone estimate's quiet hours can come from another source, e.g. achievements).
      const bands = [];
      const quiet = c.hourly_quiet && c.hourly_quiet[1] > 0 ? c.hourly_quiet : null;
      if (quiet) {
        const [start, length] = quiet;
        const end = start + length;
        bands.push({ from: start, to: Math.min(24, end) });
        if (end > 24) bands.push({ from: 0, to: end - 24 });
      }
      const unobserved = c.hourly.some((v) => v === null);
      figs.push(figure({
        id: "fig-hourly", title: t("chart.hourly"), sub: t("chart.hourly_sub", { clock: clockLabel }),
        legend: quiet || unobserved ? legendOf([
          quiet ? { label: t("chart.quiet", { range: `${F.hhmm(quiet[0])}–${F.hhmm((quiet[0] + quiet[1]) % 24)}` }), cls: "band" } : null,
          unobserved ? { label: t("legend.not_observed"), cls: "tex-unknown" } : null]) : null,
        render: (el) => Charts.columns(el, {
          categories: c.hourly.map((_, i) => i), series: [{ label: t("legend.online_share"), color: "var(--series-1)", values: c.hourly }],
          missingLabel: t("legend.not_observed"),
          height: 210, bands, yFormat: (v) => F.pct(v, 0), valueFormat: (v) => F.pct(v, 0), valueLabel: t("legend.online_share"),
          xLabel: (i) => (i % 3 === 0 ? String(i).padStart(2, "0") : ""), title: (i) => `${F.hhmm(i)}–${F.hhmm(i + 1)}`, ariaLabel: t("chart.hourly"),
        }),
        table: () => ({ headers: [t("tbl.hour"), t("legend.online_share")], align: ["l", "r"], rows: c.hourly.map((v, i) => [`${F.hhmm(i)}–${F.hhmm(i + 1)}`, v === null ? "–" : F.pct(v, 0)]) }),
      }));
    }
    if (c.heatmap) {
      const days = I18N.weekdaysShort();
      figs.push(figure({
        id: "fig-heatmap", wide: true, title: t("chart.heatmap"), sub: t("chart.heatmap_sub", { clock: clockLabel }),
        legend: Charts.scaleLegend(t("legend.less"), t("legend.more"), t("legend.not_observed")),
        render: (el) => Charts.heatmap(el, {
          rows: days, cols: Array.from({ length: 24 }, (_, i) => i), values: c.heatmap,
          colLabel: (j) => (j % 3 === 0 ? String(j).padStart(2, "0") : ""), format: (v) => t("chart.online_pct", { p: F.pct(v, 0) }),
          noData: t("legend.not_observed"), title: (i, j) => `${I18N.weekdaysLong()[i]} ${F.hhmm(j)}–${F.hhmm(j + 1)}`, ariaLabel: t("chart.heatmap"),
        }),
        table: () => ({ headers: [t("tbl.day"), ...Array.from({ length: 24 }, (_, i) => String(i).padStart(2, "0"))],
          rows: c.heatmap.map((row, i) => [days[i], ...row.map((v) => (v === null ? "–" : F.pct(v, 0)))]) }),
      }));
    }
    if (tz) figs.push(timezoneFigure(tz));
    if (c.points_hourly && !c.hourly) {
      figs.push(figure({
        id: "fig-points", wide: true, title: t("chart.points"), sub: t("chart.points_sub", { clock: clockLabel }),
        render: (el) => Charts.columns(el, {
          categories: c.points_hourly.map((_, i) => i), series: [{ label: t("legend.events"), color: "var(--series-1)", values: c.points_hourly }],
          height: 200, yFormat: (v) => F.num(v, 0), valueLabel: t("legend.events"),
          xLabel: (i) => (i % 3 === 0 ? String(i).padStart(2, "0") : ""), title: (i) => `${F.hhmm(i)}–${F.hhmm(i + 1)}`,
        }),
        table: () => ({ headers: [t("tbl.hour"), t("legend.events")], align: ["l", "r"], rows: c.points_hourly.map((v, i) => [F.hhmm(i), String(v)]) }),
      }));
    }
    // ---- game details: built only when switched on, shown in their own section at the end
    const gameFigs = [];
    const gameData = !!((c.games && c.games.length) || (c.library_recent && c.library_recent.length) || (c.library_top && c.library_top.length) || c.sessions
      || (c.playtime && c.playtime.some((x) => x.hours > 0)));
    const gameBlocks = [];
    if (games) {
      if (c.games && c.games.length) gameBlocks.push(["fig-games", t("chart.games_tracked"), c.games, "var(--st-ingame)"]);
      if (c.library_recent && c.library_recent.length) gameBlocks.push([null, t("chart.games_recent"), c.library_recent, "var(--series-1)"]);
      if (c.library_top && c.library_top.length) gameBlocks.push(["fig-library", t("chart.games_all"), c.library_top, "var(--series-1)"]);
    }
    for (const [id, title, items, color] of gameBlocks) {
      gameFigs.push(figure({
        id, title, render: (el) => Charts.hbars(el, items.slice(0, 8).map((g) => ({ name: g.name, value: g.hours, label: F.hoursShort(g.hours) })), { color }),
        table: () => ({ headers: [t("tbl.game"), t("tbl.hours")], align: ["l", "r"], rows: items.map((g) => [g.name, F.hoursShort(g.hours)]) }),
      }));
    }
    if (games && c.sessions) {
      gameFigs.push(figure({
        id: "fig-sessions", title: t("chart.sessions"), sub: t("chart.sessions_sub"),
        render: (el) => Charts.columns(el, {
          categories: c.sessions.map((x) => x.label), series: [{ label: t("legend.sessions"), color: "var(--st-ingame)", values: c.sessions.map((x) => x.count) }],
          height: 190, yFormat: (v) => F.num(v, 0), valueLabel: t("legend.sessions"), maxBar: 24,
        }),
        table: () => ({ headers: [t("tbl.length"), t("legend.sessions")], align: ["l", "r"], rows: c.sessions.map((x) => [x.label, String(x.count)]) }),
      }));
    }
    if (c.clients && Object.keys(c.clients).length) {
      const clientColors = { desktop: "var(--series-1)", mobile: "var(--series-2)", web: "var(--series-3)", bigpicture: "var(--series-4)", vr: "var(--series-5)" };
      const order = ["desktop", "mobile", "web", "bigpicture", "vr"];
      const parts = order.filter((x) => c.clients[x]).map((x) => ({ name: t(`client.${x}`), value: c.clients[x], color: clientColors[x], label: F.hoursShort(c.clients[x]) }));
      const st = c.states || {};
      const stateParts = [
        { name: t("legend.in_game"), value: d.kpis.in_game_total / 3600, color: "var(--st-ingame)" },
        { name: t("legend.active"), value: Math.max(0, (st.online || 0) + (st.busy || 0) + (st.looking_to_play || 0) + (st.looking_to_trade || 0) + (st.hidden || 0) - d.kpis.in_game_total / 3600), color: "var(--st-online)" },
        { name: t("legend.idle"), value: (st.away || 0) + (st.snooze || 0), color: "var(--st-away)" },
      ];
      figs.push(figure({
        id: "fig-clients", wide: true, title: t("chart.clients"), sub: t("chart.clients_sub"),
        render: (el) => {
          const a = h("div"); const b = h("div", { style: "margin-top:18px" });
          el.replaceChildren(h("div", { class: "label muted", style: "font-size:13px;margin-bottom:6px" }, t("chart.clients_device")), a,
            h("div", { class: "label muted", style: "font-size:13px;margin:16px 0 6px" }, t("chart.clients_state")), b);
          Charts.segments(a, parts, { tall: true });
          Charts.segments(b, stateParts.map((x) => ({ ...x, label: F.hoursShort(x.value) })), { tall: true });
        },
        table: () => ({ headers: [t("tbl.part"), t("tbl.hours")], align: ["l", "r"], rows: parts.concat(stateParts).map((x) => [x.name, F.hoursShort(x.value)]) }),
      }));
    }
    if (games && c.playtime && c.playtime.some((x) => x.hours > 0)) {
      gameFigs.push(figure({
        id: "fig-playtime", wide: true, title: t("chart.playtime"), sub: t("chart.playtime_sub"),
        render: (el) => Charts.columns(el, {
          categories: c.playtime.map((x) => x.date), series: [{ label: t("legend.played"), color: "var(--series-1)", values: c.playtime.map((x) => x.hours) }],
          height: 190, yFormat: (v) => F.hoursShort(v), valueFormat: (v) => F.duration(v * 3600), valueLabel: t("legend.played"),
          xLabel: (i) => (i % 5 === 0 ? F.dayShort(c.playtime[i].date) : ""), title: (i) => F.dayLong(c.playtime[i].date),
        }),
        table: () => ({ headers: [t("tbl.date"), t("legend.played")], align: ["l", "r"], rows: c.playtime.map((x) => [F.dayLong(x.date), F.duration(x.hours * 3600)]) }),
      }));
    }
    if (c.together && c.together.length) {
      figs.push(figure({
        id: "fig-together", title: t("chart.together"), sub: t("chart.together_sub"), foot: t("together.foot"),
        render: (el) => el.replaceChildren(partnerList(c.together)),
        table: () => ({ headers: [t("tbl.player"), t("tbl.hours"), t("legend.sessions"), t("tz.source")], align: ["l", "r", "r", "l"],
          rows: c.together.map((x) => [x.name, F.duration(x.seconds), String(x.sessions), t(`together.${x.basis}`)]) }),
      }));
    }
    if (c.friend_countries && c.friend_countries.items.length) {
      const fc = c.friend_countries;
      figs.push(figure({
        id: "fig-friends", title: t("chart.friends"), sub: t("chart.friends_sub", { n: F.num(fc.with_country, 0), total: F.num(fc.checked || fc.with_country, 0) }),
        foot: t("chart.friends_foot"),
        render: (el) => Charts.hbars(el, fc.items.map((x) => ({ name: x.name || t("friends.other"), value: x.count, label: `${F.pct(x.share, 0)} (${F.num(x.count, 0)})` })), { color: "var(--series-1)" }),
        table: () => ({ headers: [t("facts.country"), t("tbl.part")], align: ["l", "r"], rows: fc.items.map((x) => [x.name || t("friends.other"), `${F.num(x.count, 0)} (${F.pct(x.share, 0)})`]) }),
      }));
    }
    // Each chart carries the conclusions drawn from it, right under the plot.
    const byChart = {};
    insightList.forEach((i) => { if (i.chart) (byChart[i.chart] = byChart[i.chart] || []).push(i); });
    for (const el of figs.concat(gameFigs)) {
      const key = el.id ? el.id.replace(/^fig-/, "") : null;
      const found = key && key !== "timezone" ? byChart[key] : null;
      if (found && found.length) {
        el.appendChild(h("ul", { class: "findings", "aria-label": t("insight.title") }, found.map((i) => h("li", { class: i.tone }, i.text))));
      }
    }
    if (figs.length) {
      out.push(section(t("chart.section")));
      out.push(h("div", { class: "grid-2" }, figs));
    }
    if (gameFigs.length) {
      out.push(section(t("chart.games_section")), h("p", { class: "section-sub" }, t("chart.games_section_sub")));
      out.push(h("div", { class: "grid-2" }, gameFigs));
    } else if (!games && gameData) {
      out.push(h("p", { class: "games-off" }, t("games.off"), " ", h("a", { href: "#/settings#display" }, t("games.off_link"))));
    }
    if (!figs.length && !gameFigs.length && !insightList.length) out.push(h("div", { class: "panel empty" }, t("profile.no_data")));

    // events & names
    const lower = [];
    const timeline = (d.timeline || []).filter((e) => games || !GAME_KINDS.has(e.kind));
    if (timeline.length) {
      lower.push(h("section", { class: "panel" }, h("h3", {}, t("profile.events")), h("div", { class: "feed" },
        timeline.map((e) => feedItem({ ...e, name: "", steamid: null })))));
    }
    if (d.name_history && d.name_history.length) {
      lower.push(h("section", { class: "panel" }, h("h3", {}, t("profile.names")), h("div", { class: "feed" },
        d.name_history.map((n) => h("div", { class: "feed-item" }, h("time", {}, F.dateShort(n.at)), h("div", {}, h("span", { class: "muted" }, n.old || "–"), " → ", h("b", {}, n.new)))))));
    }
    if (lower.length) { out.push(section(t("profile.history_section"))); out.push(h("div", { class: "grid-2" }, lower)); }
    if (d.errors && d.errors.length) out.push(h("p", { class: "faint", style: "font-size:13px;margin-top:18px" }, d.errors.join(" / ")));
    return out;
  }

  function stripsFigure(days, d, clockLabel) {
    const kinds = {
      game: { color: "var(--st-ingame)", label: t("strip.game") },
      online: { color: "var(--st-online)", label: t("strip.online") },
      idle: { color: "var(--st-away)", label: t("strip.idle") },
      offline: { color: "var(--offline-fill)", label: t("strip.offline") },
      hidden: { color: "var(--st-ingame)", texture: "estimate", label: t("strip.hidden") },
      untracked: { color: "var(--axis)", texture: "unknown", label: t("strip.untracked") },
    };
    const used = new Set(days.flatMap((x) => x.segments.map((sg) => sg[2])));
    const wd = I18N.weekdaysShort();
    const dayLabel = (x) => `${wd[x.weekday]} ${Number(x.date.slice(8, 10))}`;
    const at = d.generated_at || Date.now() / 1000;
    const nowMinute = (((at / 60 + d.clock.offset * 60) % 1440) + 1440) % 1440;
    const range = (a, b) => `${F.hhmm(a / 60)}–${F.hhmm(b / 60)}`;
    const reasonText = (r) => (I18N.has(`reason.${r}`) ? t(`reason.${r}`) : t("reason.unknown"));
    return figure({
      id: "fig-strips", wide: true, title: t("chart.strips"), sub: t("chart.strips_sub", { n: days.length, clock: clockLabel }),
      legend: legendOf([
        { label: t("legend.in_game"), color: kinds.game.color },
        used.has("hidden") ? { label: t("legend.hidden"), cls: "tex-hidden" } : null,
        { label: t("legend.online_other"), color: kinds.online.color },
        used.has("idle") ? { label: t("legend.idle"), color: kinds.idle.color } : null,
        { label: t("legend.offline"), cls: "offline-fill" },
        used.has("untracked") ? { label: t("legend.untracked"), cls: "tex-unknown" } : null,
      ]),
      foot: used.has("hidden") || used.has("untracked") ? t("chart.strips_foot") : null,
      render: (el) => Charts.strips(el, {
        days: days.map((x) => ({ label: dayLabel(x), date: x.date, segments: x.segments })),
        kinds, now: { row: days.length - 1, minute: nowMinute }, ariaLabel: t("chart.strips"),
        describe: (day, seg) => {
          const [a, b, kind, label] = seg;
          const rows = [{ value: range(a, b), label: F.duration((b - a) * 60) }];
          if (kind === "hidden") rows.push({ value: t("strip.hidden") }, { value: t("strip.estimated") });
          if (kind === "untracked") rows.push({ value: reasonText(label) });
          const title = (kind === "game" || kind === "hidden") && label ? label : kinds[kind] ? kinds[kind].label : kind;
          return { title: `${F.dayLong(day.date)} · ${title}`, rows };
        },
      }),
      table: () => ({
        headers: [t("tbl.date"), t("tbl.hour"), t("tbl.part"), t("tbl.game")],
        align: ["l", "l", "l", "l"],
        rows: days.flatMap((x) => x.segments.filter((sg) => sg[2] !== "offline").map((sg) => [F.dayLong(x.date), range(sg[0], sg[1]),
          kinds[sg[2]] ? kinds[sg[2]].label : sg[2], sg[2] === "untracked" ? reasonText(sg[3]) : sg[3] || ""])),
      }),
    });
  }

  function kpiGrid(items, opts = {}) {
    const n = items.length;
    // beside the clock face there is room for four across, otherwise six; rows are kept even
    const max = opts.margin === 0 ? 4 : 6;
    const cols = n <= max ? n : Math.ceil(n / Math.ceil(n / max));
    const rem = n % cols;
    if (rem) { items[n - 1].classList.add("fill"); items[n - 1].style.setProperty("--span", String(cols - rem + 1)); }
    return h("div", { class: "kpis", style: `--cols:${cols}${opts.margin === 0 ? ";margin:0" : ""}` }, items);
  }
  function kpi(label, value, sub) {
    return h("div", { class: "kpi" }, h("div", { class: "label" }, label), h("div", { class: "value" }, value), sub ? h("div", { class: "sub" }, sub) : null);
  }

  function facts(d, games) {
    const p = d.player || {};
    const prof = d.profile || {};
    const dl = h("dl", { class: "facts" });
    const add = (k, v) => { if (v === null || v === undefined || v === "") return; dl.append(h("dt", {}, k), h("dd", {}, v)); };
    add(t("facts.visibility"), p.visibility ? t(`visibility.${p.visibility}`) : null);
    // what the profile says, not a verified location
    add(t("facts.location"), p.country_name ? `${p.country_name} (${p.country})${p.region_name ? `, ${p.region_name}` : ""}` : null);
    add(t("facts.realname"), p.realname);
    if (p.created) add(t("facts.account"), `${F.age(p.created)} · ${F.dateShort(p.created)}`);
    if (prof.bans) {
      if (prof.bans_clean) add(t("facts.bans"), t("facts.no_bans"));
      else {
        const b = prof.bans; const parts = [];
        if (b.vac_count) parts.push(t("facts.vac", { n: b.vac_count }));
        if (b.game_bans) parts.push(t("facts.game_bans", { n: b.game_bans }));
        if (b.community) parts.push(t("facts.community_ban"));
        if (b.economy && b.economy !== "none") parts.push(t("facts.trade_ban", { s: I18N.has(`economy.${b.economy}`) ? t(`economy.${b.economy}`) : b.economy }));
        let text = parts.join(", ");
        if (b.days_since_last) text += ` (${F.ago(Date.now() / 1000 - b.days_since_last * 86400)})`;
        add(t("facts.bans"), h("span", { class: "tag bad" }, text));
      }
    }
    if (prof.friends) add(t("facts.friends"), prof.friends.private ? t("facts.private") : `${F.num(prof.friends.count, 0)}${prof.friends.added || prof.friends.removed ? ` (+${prof.friends.added} / −${prof.friends.removed})` : ""}`);
    if (!games) { /* library, platforms, last played and achievements are game details */ }
    else if (prof.library_private) add(t("facts.library"), t("facts.private"));
    else if (prof.library) {
      add(t("facts.library"), t("facts.library_val", { n: F.num(prof.library.count, 0), h: F.num(prof.library.hours, 0), played: F.num(prof.library.played, 0) }));
      const plats = Object.entries(prof.library.platforms || {});
      const total = plats.reduce((a, [, v]) => a + v, 0);
      if (total) add(t("facts.platforms"), plats.slice(0, 3).map(([k, v]) => `${k} ${F.pct(v / total, 0)}`).join(", "));
      if (prof.library.last_played) add(t("facts.last_played"), `${prof.library.last_played.name} (${F.ago(prof.library.last_played.at)})`);
    }
    if (games && prof.achievements && prof.achievements.games) add(t("facts.achievements"), t("facts.achievements_val", { n: F.num(prof.achievements.unlocked, 0), g: prof.achievements.games, p: prof.achievements.perfect }));
    const fc = d.charts && d.charts.friend_countries;
    if (fc && fc.items.length && fc.items[0].code) {
      const top = fc.items[0];
      add(t("facts.friend_countries"), t("facts.friend_countries_val", { share: F.pct(top.share, 0), country: top.name, n: F.num(fc.with_country, 0) }));
    }
    if (p.last_logoff) add(t("facts.last_logoff"), F.ago(p.last_logoff));
    if (d.kpis && d.kpis.first_seen) add(t("facts.tracked_since"), F.dateShort(d.kpis.first_seen));
    if (d.kpis && d.kpis.untracked_total >= 30 * 60) add(t("facts.untracked"), F.duration(d.kpis.untracked_total));
    return dl;
  }

  function timezoneFigure(tz) {
    return figure({
      id: "fig-timezone", wide: true, title: t("tz.title"), sub: t("tz.sub"),
      render: (el) => {
        const evidence = h("div", { class: "table-wrap", style: "max-height:none;margin-top:14px" }, h("table", { class: "data" },
          h("thead", {}, h("tr", {}, h("th", {}, t("tz.source")), h("th", { class: "r" }, t("tz.samples")), h("th", {}, t("tz.points_to")), h("th", {}, t("tz.stability")))),
          h("tbody", {}, (tz.sources || []).map((s) => h("tr", {},
            h("td", {}, t(`tz.src.${s.key}`)), h("td", { class: "r" }, `${F.num(s.samples, 0)} ${t(`tz.unit.${s.key}`)}`),
            h("td", {}, s.best === null || s.best === undefined ? "–" : F.offset(s.best)),
            h("td", { class: s.usable ? "" : "muted" }, s.usable ? F.pct(s.stability, 0) : t("tz.not_used", { why: tzReason(s.reason) })))))));
        const caveat = h("p", { class: "figure-foot" }, t("tz.caveat"));
        if (tz.offset === null || tz.offset === undefined) {
          el.replaceChildren(h("p", { class: "muted", style: "margin:4px 0 0" }, t("tz.none")), evidence);
          return;
        }
        const head = h("div", { class: "tz-head" }, h("span", { class: "tz-big" }, F.offset(tz.offset)), confBadge(tz.confidence),
          h("span", { class: "muted" }, t("tz.range", { r: tz.range_label })));
        const basis = h("p", { class: "tz-basis" }, tzBasis(tz));
        const checks = tzChecks(tz);
        const distEl = h("div");
        const fitEl = h("div");
        const twin = h("div", { class: "grid-2", style: "gap:22px" },
          h("div", {}, h("div", { class: "figure-sub", style: "margin-bottom:6px" }, t("tz.dist")), distEl),
          h("div", {}, h("div", { class: "figure-sub", style: "margin-bottom:6px" }, t("tz.fit")),
            legendOf([{ label: t("tz.fit_observed"), color: "var(--series-1)" }, { label: t("tz.fit_typical"), color: "var(--ink-3)" }], true), fitEl));
        const places = (tz.regions || []).length
          ? h("div", {}, h("div", { class: "figure-sub", style: "margin:14px 0 6px" }, t("tz.same_clock")), h("div", { class: "places" }, tz.regions.map((r) => h("span", {}, r))))
          : null;
        el.replaceChildren(...[head, basis, checks, twin, places, evidence, caveat].filter(Boolean));
        const dist = tz.distribution || [];
        const best = dist.findIndex((x) => x.offset === tz.activity_offset);
        Charts.columns(distEl, {
          categories: dist.map((x) => x.offset), series: [{ label: t("tz.probability"), color: "var(--series-1)", values: dist.map((x) => x.p) }],
          height: 170, highlight: best >= 0 ? best : null, yFormat: (v) => F.pct(v, 0), valueLabel: t("tz.probability"),
          xLabel: (i) => (dist[i].offset % 3 === 0 ? (dist[i].offset > 0 ? "+" : "") + dist[i].offset : ""), title: (i) => F.offset(dist[i].offset),
        });
        const obs = tz.observed_local || [];
        const typ = tz.expected_local || [];
        const maxObs = Math.max(1e-9, ...obs.filter((v) => v !== null));
        Charts.lines(fitEl, {
          categories: Array.from({ length: 24 }, (_, i) => i), height: 170, yMax: 1, hideY: true,
          series: [
            { label: t("tz.fit_typical"), color: "var(--ink-3)", values: typ, dashed: true },
            { label: t("tz.fit_observed"), color: "var(--series-1)", values: obs.map((v) => (v === null ? null : v / maxObs)), area: true },
          ],
          valueFormat: (v) => F.pct(v, 0), xLabel: (i) => (i % 6 === 0 ? String(i).padStart(2, "0") : ""), title: (i) => `${F.hhmm(i)} ${t("tz.local")}`,
        });
      },
      table: () => ({ headers: [t("tz.offset"), t("tz.probability")], align: ["l", "r"], rows: (tz.distribution || []).map((x) => [F.offset(x.offset), F.pct(x.p, 1)]) }),
    });
  }
  function tzPlace(tz) {
    const country = tz.country_name || tz.country;
    return tz.region_name ? `${tz.region_name}, ${country}` : country;
  }
  function tzChecks(tz) {
    const items = [];
    const mark = (ok) => h("span", { class: `mark ${ok === true ? "yes" : ok === false ? "no" : "na"}`, "aria-hidden": "true" }, ok === true ? "✓" : ok === false ? "✗" : "–");
    const verdict = (ok) => (ok === true ? t("tz.check_yes") : ok === false ? t("tz.check_no") : null);
    const line = (label, value, ok) => h("li", {}, mark(ok), h("span", {}, `${label}: `, h("b", {}, value), verdict(ok) ? `, ${verdict(ok)}` : ""));
    items.push(tz.country ? line(t("tz.check_profile"), tzPlace(tz), tz.country_match) : line(t("tz.check_profile"), t("tz.check_unset"), null));
    if (tz.friends) {
      items.push(line(t("tz.check_friends"), t("tz.check_friends_val", { country: tz.friends.country_name || tz.friends.country, share: F.pct(tz.friends.share, 0) }), tz.friends.match));
    }
    return h("div", {}, h("div", { class: "figure-sub", style: "margin:0 0 6px" }, t("tz.checks")), h("ul", { class: "checks" }, items));
  }
  function tzBasis(tz) {
    const country = tzPlace(tz);
    if (tz.corroboration === "friends" && tz.friends) {
      return t("tz.basis_friends", { country: tz.friends.country_name || tz.friends.country, share: F.pct(tz.friends.share, 0) });
    }
    if (tz.country_match === true) {
      return tz.activity_offset === Math.round(tz.offset) ? t("tz.basis_match", { country }) : t("tz.basis_near", { country, a: F.offset(tz.activity_offset), c: F.offset(tz.offset) });
    }
    if (tz.country_match === false) return t("tz.basis_mismatch", { country, zones: (tz.country_offsets || []).map((o) => F.offset(o)).join(", ") });
    return t("tz.basis_only");
  }
  function tzReason(reason) {
    if (!reason) return "";
    if (reason.startsWith("no ")) return t("tz.reason_none");
    if (reason.startsWith("only")) return t("tz.reason_few");
    if (reason.includes("around the clock")) return t("tz.reason_flat");
    if (reason.includes("hours of the day")) return t("tz.reason_coverage");
    return reason;
  }

  // ================================================================ lookup
  pages.lookup = function (query) {
    document.title = `${t("nav.lookup")} · Steam Tracker`;
    const input = h("input", { class: "input", type: "text", placeholder: t("lookup.placeholder"), "aria-label": t("lookup.label"), value: query || "", autocomplete: "off", spellcheck: "false" });
    const btn = h("button", { class: "btn primary", type: "submit" }, t("lookup.button"));
    const form = h("form", { class: "add-bar" }, input, btn);
    const out = h("div", { class: "stack" });
    main.append(h("div", { class: "page-head" }, h("div", {}, h("h1", { class: "page-title" }, t("lookup.title")), h("p", { class: "page-sub" }, t("lookup.sub")))), form, out);
    async function run(q) {
      busy(btn, true);
      out.replaceChildren(h("p", { class: "muted" }, t("lookup.working")));
      try {
        const data = await api(withLang(`/api/lookup?q=${encodeURIComponent(q)}&games=25`));
        out.replaceChildren(...renderReport(data, {
          onTrack: data.tracked ? null : async (b) => {
            busy(b, true);
            try { await api("/api/targets", { method: "POST", body: { targets: [data.steamid] } }); toast(t("add.toast", { n: 1 })); location.hash = `#/profile/${data.steamid}`; }
            catch (err) { toast(errorText(err), "err"); busy(b, false); }
          },
        }));
      } catch (err) { out.replaceChildren(h("div", { class: "notice err" }, errorText(err))); }
      busy(btn, false);
    }
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const q = input.value.trim();
      if (!q) return;
      history.replaceState(null, "", `#/lookup?q=${encodeURIComponent(q)}`);
      run(q);
    });
    if (query) run(query); else input.focus();
    app.page = { name: "lookup" };
  };

  // ================================================================ compare
  pages.compare = function () {
    document.title = `${t("nav.compare")} · Steam Tracker`;
    let days = 30;
    const seg = h("div", { class: "seg", role: "group", "aria-label": t("compare.period") });
    const body = h("div", { class: "stack" }, h("p", { class: "muted" }, t("common.loading")));
    [7, 30, 90].forEach((n) => {
      const b = h("button", { type: "button", "aria-pressed": String(n === days) }, t("compare.days", { n }));
      b.addEventListener("click", () => { days = n; seg.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); load(); });
      seg.appendChild(b);
    });
    main.append(h("div", { class: "page-head" }, h("div", {}, h("h1", { class: "page-title" }, t("compare.title")), h("p", { class: "page-sub" }, t("compare.sub"))), seg), body);
    let sortKey = "online_per_day", sortDir = -1;
    let data = null;
    async function load() {
      body.classList.add("loading");
      try { data = await api(withLang(`/api/compare?days=${days}`)); draw(); }
      catch (err) { body.replaceChildren(h("div", { class: "notice err" }, errorText(err))); }
      body.classList.remove("loading");
    }
    function draw() {
      const rows = (data.rows || []).slice();
      if (!rows.length) { body.replaceChildren(h("div", { class: "panel empty" }, t("overview.empty"))); return; }
      const games = showGames();
      // daily activity first; game columns are added at the end when game details are on
      const cols = [
        ["name", t("tbl.player")], ["observed_days", t("tbl.observed")], ["online_per_day", t("kpi.online_per_day")],
        ["active_days", t("kpi.active_days")], ["usual", t("kpi.usual")], ["hidden_total", t("compare.hidden")],
        ["tz", t("tbl.timezone")], ["last_online", t("tbl.last_online")],
        ...(games ? [["in_game_per_day", t("kpi.in_game_per_day")], ["sessions", t("legend.sessions")], ["median_session", t("kpi.median_session")], ["top_game", t("tbl.top_game")]] : []),
      ];
      if (!cols.some(([key]) => key === sortKey)) { sortKey = "online_per_day"; sortDir = -1; }
      const sortValue = (r) => {
        if (sortKey === "active_days") return r.observed_full_days ? r.active_days / r.observed_full_days : null;
        if (sortKey === "usual") return r.usual ? r.usual.first : null;
        if (sortKey === "tz") return r.tz ? r.tz.offset : null;
        if (sortKey === "name" || sortKey === "top_game") return r[sortKey] ? r[sortKey].toLocaleLowerCase(I18N.lang) : null;
        return r[sortKey];
      };
      rows.sort((a, b) => {
        const va = sortValue(a), vb = sortValue(b);
        if (va === vb) return 0;
        if (va === null || va === undefined) return 1;
        if (vb === null || vb === undefined) return -1;
        return (va > vb ? 1 : -1) * sortDir;
      });
      const textCols = ["name", "top_game", "tz", "last_online"];
      const thead = h("tr", {}, cols.map(([key, label]) => {
        const b = h("button", { class: "sort", type: "button" }, label + (sortKey === key ? (sortDir < 0 ? " ↓" : " ↑") : ""));
        b.addEventListener("click", () => { if (sortKey === key) sortDir *= -1; else { sortKey = key; sortDir = key === "name" || key === "top_game" || key === "usual" ? 1 : -1; } draw(); });
        return h("th", { class: textCols.includes(key) ? "" : "r", "aria-sort": sortKey === key ? (sortDir < 0 ? "descending" : "ascending") : null }, b);
      }));
      const tbody = h("tbody", {}, rows.map((r) => {
        const u = r.usual;
        const cells = [
          h("td", {}, h("a", { href: `#/profile/${r.steamid}`, class: "row", style: "gap:8px;color:inherit;flex-wrap:nowrap" }, avatar(r.avatar, r.name, "sm"), r.name)),
          h("td", { class: "r" }, F.num(r.observed_days, 1)),
          h("td", { class: "r" }, r.observed_days ? F.duration(r.online_per_day) : "–"),
          h("td", { class: "r" }, r.observed_full_days ? `${r.active_days}/${r.observed_full_days}` : "–"),
          h("td", { class: "r nowrap", title: u ? t(u.theirs ? "clock.theirs" : "clock.yours", { tz: F.offset(u.offset) }) : null },
            u ? [`${F.hhmm(u.first)}–${F.hhmm(u.last)} `, h("span", { class: "muted" }, F.offset(u.offset))] : "–"),
          h("td", { class: "r" }, r.hidden_total ? F.duration(r.hidden_total) : "–"),
          h("td", {}, r.tz ? h("span", { title: t(`conf.${r.tz.confidence}.hint`) }, r.tz.label, " ", h("span", { class: "muted" }, t(`conf.${r.tz.confidence}`))) : "–"),
          h("td", {}, r.last_online ? F.ago(r.last_online) : "–"),
        ];
        if (games) {
          cells.push(
            h("td", { class: "r" }, r.observed_days ? F.duration(r.in_game_per_day) : "–"),
            h("td", { class: "r" }, String(r.sessions || 0)),
            h("td", { class: "r" }, r.median_session ? F.duration(r.median_session) : "–"),
            h("td", {}, r.top_game || "–"));
        }
        return h("tr", {}, cells);
      }));
      const table = h("div", { class: "panel table-wrap", style: "max-height:none" }, h("table", { class: "data" }, h("thead", {}, thead), tbody),
        h("p", { class: "figure-foot", style: "margin:10px 0 0" }, t("compare.foot")));
      const withData = rows.filter((r) => r.observed_days > 0);
      const bars = figure({
        title: t("compare.online_chart"), sub: t("compare.online_chart_sub", { n: days }),
        legend: legendOf([{ label: t("legend.in_game"), color: "var(--st-ingame)" }, { label: t("legend.online_other"), color: "var(--st-online)" }]),
        render: (el) => Charts.columns(el, {
          categories: withData.map((r) => r.name), stacked: true, height: 220,
          series: [
            { label: t("legend.in_game"), color: "var(--st-ingame)", values: withData.map((r) => r.in_game_per_day / 3600) },
            { label: t("legend.online_other"), color: "var(--st-online)", values: withData.map((r) => Math.max(0, r.online_per_day - r.in_game_per_day) / 3600) },
          ],
          yFormat: (v) => F.hoursShort(v), valueFormat: (v) => F.duration(v * 3600), totalLabel: t("legend.total_online"),
          xLabel: (i) => (withData[i].name.length > 12 ? withData[i].name.slice(0, 11) + "…" : withData[i].name),
        }),
        table: () => ({ headers: [t("tbl.player"), t("kpi.online_per_day"), t("kpi.in_game_per_day")], align: ["l", "r", "r"],
          rows: withData.map((r) => [r.name, F.duration(r.online_per_day), F.duration(r.in_game_per_day)]) }),
      });
      const multiples = h("div", { class: "grid-2", style: "grid-template-columns:repeat(auto-fill,minmax(min(300px,100%),1fr))" }, withData.map((r) => figure({
        title: r.name, sub: t("compare.rhythm_sub", { tz: F.offset(data.viewer_offset) }),
        render: (el) => Charts.columns(el, {
          categories: r.hourly.map((_, i) => i), series: [{ label: t("legend.online_share"), color: "var(--series-1)", values: r.hourly }],
          missingLabel: t("legend.not_observed"), height: 130, minMax: 1, yFormat: (v) => F.pct(v, 0), valueLabel: t("legend.online_share"), maxBar: 10,
          xLabel: (i) => (i % 6 === 0 ? String(i).padStart(2, "0") : ""), title: (i) => `${F.hhmm(i)}–${F.hhmm(i + 1)}`,
        }),
        table: () => ({ headers: [t("tbl.hour"), t("legend.online_share")], align: ["l", "r"], rows: r.hourly.map((v, i) => [F.hhmm(i), v === null ? "–" : F.pct(v, 0)]) }),
      })));
      const found = compareFindings(withData, data);
      if (found.length) bars.appendChild(h("ul", { class: "findings" }, found.map((text) => h("li", {}, text))));
      const names = Object.fromEntries(rows.map((r) => [r.steamid, r.name]));
      const pairs = (data.pairs || []).filter((x) => x.seconds > 0 || x.confirmed_seconds > 0 || x.sessions);
      const together = rows.length >= 2 ? h("section", { class: "panel" }, h("h3", {}, t("compare.together")),
        h("p", { class: "muted", style: "margin:2px 0 10px;font-size:13px" }, t("compare.together_sub")),
        pairs.length ? partnerList(pairs.map((x) => ({ ...x, name: `${names[x.a] || x.a} + ${names[x.b] || x.b}`, href: null })), { pair: true })
          : h("p", { class: "muted", style: "margin:0" }, t("compare.together_none"))) : "";
      body.replaceChildren(table, withData.length ? bars : "", together, withData.length ? section(t("compare.rhythm")) : "", withData.length ? h("p", { class: "muted", style: "margin-top:-6px" }, t("compare.rhythm_hint")) : "", multiples);
    }
    load();
    app.page = { name: "compare" };
  };

  /* Conclusions across tracked profiles: who is on the most, when they overlap, how spread out they are. */
  function compareFindings(rows, data) {
    const out = [];
    if (rows.length >= 2) {
      const sorted = rows.slice().sort((a, b) => b.online_per_day - a.online_per_day);
      const top = sorted[0], low = sorted[sorted.length - 1];
      if (top.online_per_day > 0) out.push(t("compare.most", { name: top.name, d: F.duration(top.online_per_day) }));
      if (low !== top) out.push(t("compare.least", { name: low.name, d: F.duration(low.online_per_day) }));
      // hours (viewer's clock) where most profiles are usually online
      const counts = Array.from({ length: 24 }, (_, hr) => rows.filter((r) => (r.hourly[hr] || 0) >= 0.4).length);
      const best = Math.max(...counts);
      if (best >= 2) {
        let bestStart = 0, bestLen = 0;
        for (let start = 0; start < 24; start++) {
          if (counts[start] !== best || counts[(start + 23) % 24] === best) continue; // start of a run
          let len = 0;
          while (len < 24 && counts[(start + len) % 24] === best) len++;
          if (len > bestLen) { bestLen = len; bestStart = start; }
        }
        if (!bestLen) { bestStart = counts.indexOf(best); bestLen = 24; }
        const win = bestLen >= 24 ? "00:00–24:00" : `${F.hhmm(bestStart)}–${F.hhmm(bestStart + bestLen)}`;
        out.push(t(best === rows.length ? "compare.overlap_all" : "compare.overlap", { window: win, n: best, total: rows.length, tz: F.offset(data.viewer_offset) }));
      } else {
        out.push(t("compare.overlap_none"));
      }
      const zones = [...new Set(rows.filter((r) => r.tz).sort((a, b) => a.tz.offset - b.tz.offset).map((r) => r.tz.label))];
      if (zones.length >= 2) out.push(t("compare.zones", { n: zones.length, list: zones.join(", ") }));
    }
    return out;
  }

  // ================================================================ history
  pages.history = function () {
    document.title = `${t("nav.history")} · Steam Tracker`;
    const kinds = ["play", "stop", "status", "together", "hidden", "gap", "profile", "bans", "level", "friends", "library", "playtime", "achievements"].filter(visibleKind);
    // Steam-reported playtime is noisy, so it starts unselected even with game details on
    const chosen = new Set(kinds.filter((k) => k !== "playtime"));
    let since = "7d";
    let steamid = "";
    const sel = h("select", { class: "input", "aria-label": t("history.profile") }, h("option", { value: "" }, t("history.all_profiles")));
    ((app.snapshot && app.snapshot.profiles) || []).forEach((p) => sel.appendChild(h("option", { value: p.steamid }, p.name)));
    let limit = 120;
    let request = 0;
    sel.addEventListener("change", () => { steamid = sel.value; limit = 120; load(); });
    const sinceSel = h("select", { class: "input", "aria-label": t("history.period") },
      ["24h", "7d", "30d", "90d", ""].map((v) => h("option", { value: v, selected: v === since }, t(`history.since.${v || "all"}`))));
    sinceSel.addEventListener("change", () => { since = sinceSel.value; limit = 120; load(); });
    const chips = h("div", { class: "chips", role: "group", "aria-label": t("history.kinds") }, kinds.map((k) => {
      const c = h("button", { class: "chip", type: "button", "aria-pressed": String(chosen.has(k)) }, h("span", { class: `kind kind-${k}`, style: "width:8px;height:8px;border-radius:2px;display:inline-block" }), t(`kind.${k}`));
      c.addEventListener("click", () => { if (chosen.has(k)) chosen.delete(k); else chosen.add(k); c.setAttribute("aria-pressed", String(chosen.has(k))); limit = 120; load(); });
      return c;
    }));
    const list = h("div", {}, h("p", { class: "muted" }, t("common.loading")));
    main.append(h("div", { class: "page-head" }, h("div", {}, h("h1", { class: "page-title" }, t("history.title")), h("p", { class: "page-sub" }, t("history.sub")))),
      h("div", { class: "filters" }, sel, sinceSel), chips, list);
    async function load() {
      const mine = ++request;
      list.classList.add("loading");
      try {
        if (!chosen.size) { list.replaceChildren(h("div", { class: "panel empty" }, t("history.empty"))); return; }
        const q = new URLSearchParams({ limit: String(limit), kinds: Array.from(chosen).join(",") });
        if (steamid) q.set("steamid", steamid);
        if (since) q.set("since", since);
        const data = await api(`/api/history?${q}`);
        if (mine !== request) return; // a newer filter change is already loading
        if (!data.items.length) { list.replaceChildren(h("div", { class: "panel empty" }, t("history.empty"))); return; }
        const groups = new Map();
        data.items.forEach((it) => { const key = F.dayKey(it.at); if (!groups.has(key)) groups.set(key, []); groups.get(key).push(it); });
        const parts = Array.from(groups.values()).map((items) => h("section", { class: "day-group" },
          h("h3", {}, F.dayHeading(items[0].at)), h("div", { class: "panel feed" }, items.map((e) => feedItem(e, { dayGrouped: true })))));
        if (data.items.length >= limit && limit < 2000) {
          const more = h("button", { class: "btn", type: "button" }, t("history.more"));
          more.addEventListener("click", () => { limit = Math.min(2000, limit + 200); busy(more, true); load(); });
          parts.push(h("div", { class: "load-more" }, more));
        }
        list.replaceChildren(...parts);
      } catch (err) {
        if (mine === request) list.replaceChildren(h("div", { class: "notice err" }, errorText(err)));
      } finally {
        if (mine === request) list.classList.remove("loading");
      }
    }
    load();
    app.page = { name: "history" };
  };

  // ================================================================ settings
  pages.settings = function (focus) {
    document.title = `${t("nav.settings")} · Steam Tracker`;
    const box = h("div", {}, h("p", { class: "muted" }, t("common.loading")));
    main.append(h("div", { class: "page-head" }, h("div", {}, h("h1", { class: "page-title" }, t("settings.title")), h("p", { class: "page-sub" }, t("settings.sub")))), box);
    let s = null;
    let dirty = false;
    const saveBtn = h("button", { class: "btn primary", type: "button" }, t("settings.save"));
    const discardBtn = h("button", { class: "btn ghost", type: "button" }, t("settings.discard"));
    const saveNote = h("span", { class: "muted", style: "font-size:13px;margin-right:auto" });
    const savebar = h("div", { class: "savebar", hidden: true, role: "region", "aria-label": t("settings.unsaved") }, saveNote, discardBtn, saveBtn);
    const markDirty = () => { dirty = true; saveNote.textContent = t("settings.unsaved"); savebar.hidden = false; };
    const clean = () => { dirty = false; saveNote.textContent = ""; savebar.hidden = true; };
    saveBtn.addEventListener("click", save);
    discardBtn.addEventListener("click", () => { clean(); load(); });
    async function load() {
      try { s = await api("/api/settings"); draw(); }
      catch (err) { box.replaceChildren(h("div", { class: "notice err" }, errorText(err))); }
    }
    async function save() {
      busy(saveBtn, true);
      try {
        const body = {
          poll_interval: s.poll_interval, deep_refresh_minutes: s.deep_refresh_minutes, collect: s.collect, display_timezone: s.display_timezone,
          language: s.language, notifiers: s.notifiers, notify_events: s.notify_events, alert_rules: s.alert_rules,
          track_profile_changes: s.track_profile_changes, autostart: s.autostart, open_browser: s.open_browser, web_host: s.web_host, web_port: s.web_port,
          log_level: s.log_level, database_path: s.database_setting, show_games: s.show_games,
        };
        const langBefore = I18N.lang;
        s = await api("/api/settings", { method: "PUT", body });
        clean();
        if (app.meta) app.meta.show_games = !!s.show_games;
        I18N.setPreference(s.language);
        I18N.setTimeZone(s.display_timezone);
        if (I18N.lang !== langBefore) {
          translateStatic();
          saveBtn.dataset.label = t("settings.save");
          discardBtn.textContent = t("settings.discard");
        }
        toast(t("settings.saved"));
        draw();
      } catch (err) {
        toast(errorText(err), "err");
        if (err.code === "invalid_settings") saveNote.textContent = err.message.split("\n").slice(0, 3).join(" ");
      }
      busy(saveBtn, false);
    }
    function row(label, desc, control) {
      return h("div", { class: "field-row" }, h("div", {}, h("div", { class: "label", style: "font-weight:600" }, label), desc ? h("div", { class: "desc" }, desc) : null), h("div", {}, control));
    }
    function sw(checked, onChange, label) {
      const input = h("input", { type: "checkbox", role: "switch" });
      input.checked = !!checked;
      input.addEventListener("change", () => { onChange(input.checked); markDirty(); });
      return h("label", { class: "switch" }, input, h("span", { class: "track" }), label ? h("span", {}, label) : null);
    }
    function num(value, min, max, onChange, suffix) {
      const input = h("input", { class: "input", type: "number", min, max, value, style: "width:120px" });
      input.addEventListener("change", () => { const v = Math.max(min, Math.min(max, parseInt(input.value || "0", 10))); input.value = v; onChange(v); markDirty(); });
      return h("span", { class: "row" }, input, suffix ? h("span", { class: "muted" }, suffix) : null);
    }
    function draw() {
      const parts = [];
      // --- API key
      const keyCard = h("section", { class: "card", id: "key" }, h("h2", {}, t("settings.api_key")), h("p", { class: "lead" }, t("settings.api_key_lead")));
      const keyInput = h("input", { class: "input", type: "password", autocomplete: "off", spellcheck: "false", placeholder: t("setup.key_placeholder"), style: "width:min(420px,100%)", "aria-label": t("settings.api_key") });
      const keyBtn = h("button", { class: "btn primary", type: "button" }, s.api_key.set ? t("settings.replace_key") : t("setup.verify"));
      keyBtn.addEventListener("click", async () => {
        busy(keyBtn, true);
        try {
          const res = await api("/api/settings/api-key", { method: "POST", body: { api_key: keyInput.value.trim() } });
          s = res.settings; app.meta = await api("/api/meta");
          toast(res.verified ? t("settings.key_saved") : t("setup.saved_unverified"));
          draw(); poll();
        } catch (err) { toast(errorText(err), "err"); busy(keyBtn, false); }
      });
      const current = s.api_key.set
        ? h("div", { class: "keyline" }, h("code", {}, s.api_key.masked), h("span", { class: "muted" }, s.api_key.source === "env" ? t("settings.key_env") : t("settings.key_file")),
            s.api_key.source === "file" ? h("button", { class: "btn ghost small danger", type: "button", onclick: async () => {
              const answer = await confirmDialog({ title: t("settings.remove_key"), body: t("settings.remove_key_confirm"), confirm: t("settings.remove_key"), danger: true });
              if (!answer.ok) return;
              try { s = await api("/api/settings/api-key", { method: "DELETE" }); app.meta = await api("/api/meta"); draw(); poll(); } catch (err) { toast(errorText(err), "err"); }
            } }, t("settings.remove_key")) : null)
        : h("div", { class: "notice warn" }, t("settings.no_key"));
      keyCard.append(row(t("settings.current_key"), null, current),
        row(s.api_key.set ? t("settings.new_key") : t("settings.enter_key"), h("span", {}, t("settings.key_where"), " ", externalLink("https://steamcommunity.com/dev/apikey", "steamcommunity.com/dev/apikey")), h("div", { class: "row" }, keyInput, keyBtn)));
      parts.push(keyCard);

      // --- tracked profiles
      const profCard = h("section", { class: "card" }, h("h2", {}, t("settings.profiles")), h("p", { class: "lead" }, t("settings.profiles_lead")));
      const names = new Map(((app.snapshot && app.snapshot.profiles) || []).map((p) => [p.steamid, p]));
      const list = h("div", {});
      if (!s.target_users.length) list.appendChild(h("p", { class: "muted" }, t("overview.empty")));
      s.target_users.forEach((sid) => {
        const p = names.get(sid) || { name: sid };
        list.appendChild(h("div", { class: "list-row" }, avatar(p.avatar, p.name, "sm"), h("a", { href: `#/profile/${sid}` }, p.name), h("span", { class: "faint", style: "font-size:12px" }, sid),
          h("span", { class: "spacer" }), h("button", { class: "btn ghost small danger", type: "button", onclick: () => removeProfile(sid, p.name, load) }, t("profile.remove"))));
      });
      const addInput = h("input", { class: "input", type: "text", placeholder: t("add.placeholder"), "aria-label": t("add.label"), autocomplete: "off", spellcheck: "false" });
      const trackBtn = h("button", { class: "btn", type: "submit" }, t("add.button"));
      const addOut = h("div");
      const addForm = h("form", { class: "add-bar", style: "margin:14px 0 18px" }, addInput, trackBtn);
      addForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const targets = addInput.value.split(/[\s,]+/).map((x) => x.trim()).filter(Boolean);
        if (!targets.length) return;
        busy(trackBtn, true);
        try {
          const res = await api("/api/targets", { method: "POST", body: { targets } });
          const added = res.results.filter((r) => r.status === "added").length;
          if (added) toast(t("add.toast", { n: added }));
          await poll();
          if (res.results.some((r) => r.status === "not_found")) addOut.replaceChildren(addResults(res.results));
          else { s.target_users = res.targets; draw(); }
        } catch (err) { toast(errorText(err), "err"); }
        busy(trackBtn, false);
      });
      profCard.append(list, addForm, addOut);
      parts.push(profCard);

      // --- tracking
      const tr = h("section", { class: "card" }, h("h2", {}, t("settings.tracking")), h("p", { class: "lead" }, t("settings.tracking_lead")));
      tr.append(
        row(t("settings.poll"), t("settings.poll_desc"), num(s.poll_interval, 10, 3600, (v) => (s.poll_interval = v), t("unit.seconds"))),
        row(t("settings.deep"), t("settings.deep_desc"), num(s.deep_refresh_minutes, 0, 1440, (v) => (s.deep_refresh_minutes = v), t("unit.minutes"))),
        row(t("settings.collect"), t("settings.collect_desc"), h("div", { class: "switch-list" },
          ...["bans", "level", "friends", "library", "achievements"].map((k) => sw(s.collect[k], (v) => (s.collect[k] = v), t(`collect.${k}`))),
          h("p", { class: "desc", style: "margin:2px 0 0;font-size:13px;color:var(--ink-2);max-width:60ch" }, t("settings.hidden_note")))),
        row(t("collect.friend_countries"), t("settings.friend_countries_desc"), sw(s.collect.friend_countries !== false, (v) => (s.collect.friend_countries = v))),
        row(t("settings.ach_games"), t("settings.ach_games_desc"), num(s.collect.achievement_games, 0, 500, (v) => (s.collect.achievement_games = v), t("unit.games"))),
        row(t("settings.profile_changes"), t("settings.profile_changes_desc"), sw(s.track_profile_changes, (v) => (s.track_profile_changes = v))),
        row(t("settings.autostart"), t("settings.autostart_desc"), sw(s.autostart, (v) => (s.autostart = v))),
      );
      parts.push(tr);

      // --- display
      const disp = h("section", { class: "card", id: "display" }, h("h2", {}, t("settings.display")));
      const langSel = h("select", { class: "input" }, [["auto", t("lang.auto")], ["en", "English"], ["tr", "Türkçe"]].map(([v, l]) => h("option", { value: v, selected: s.language === v }, l)));
      langSel.addEventListener("change", () => { s.language = langSel.value; markDirty(); });
      const themeSel = h("select", { class: "input" }, ["system", "light", "dark"].map((v) => h("option", { value: v, selected: themePref() === v }, t(`theme.${v}`))));
      themeSel.addEventListener("change", () => setThemePref(themeSel.value));
      const zones = ["local", "UTC", "Europe/Istanbul", "Europe/London", "Europe/Berlin", "Europe/Moscow", "America/New_York", "America/Chicago", "America/Los_Angeles", "America/Sao_Paulo", "Asia/Dubai", "Asia/Kolkata", "Asia/Shanghai", "Asia/Tokyo", "Australia/Sydney"];
      if (!zones.includes(s.display_timezone)) zones.splice(2, 0, s.display_timezone);
      const tzSel = h("select", { class: "input" }, zones.map((z) => h("option", { value: z, selected: s.display_timezone === z }, z === "local" ? t("settings.tz_local") : z)));
      tzSel.addEventListener("change", () => { s.display_timezone = tzSel.value; markDirty(); });
      disp.append(row(t("settings.language"), null, langSel), row(t("settings.theme"), t("settings.theme_desc"), themeSel), row(t("settings.display_tz"), t("settings.display_tz_desc"), tzSel),
        row(t("settings.show_games"), t("settings.show_games_desc"), sw(s.show_games, (v) => (s.show_games = v))));
      parts.push(disp);

      // --- notifications
      const notif = h("section", { class: "card" }, h("h2", {}, t("settings.notifications")), h("p", { class: "lead" }, t("settings.notifications_lead")));
      const chList = h("div", {});
      s.notifiers.forEach((n, i) => chList.appendChild(notifierRow(n, i)));
      if (!s.notifiers.length) chList.appendChild(h("p", { class: "muted" }, t("settings.no_channels")));
      const addSel = h("select", { class: "input", "aria-label": t("settings.add_channel") }, [["discord", "Discord"], ["telegram", "Telegram"], ["webhook", "Webhook"]].map(([v, l]) => h("option", { value: v }, l)));
      const addBtn = h("button", { class: "btn", type: "button" }, t("settings.add_channel"));
      addBtn.addEventListener("click", () => {
        const type = addSel.value;
        s.notifiers.push(type === "discord" ? { type, enabled: true, webhook_url: "", username: "Steam Tracker" } : type === "telegram" ? { type, enabled: true, bot_token: "", chat_id: "" } : { type, enabled: true, url: "", headers: {} });
        markDirty(); draw();
      });
      const events = h("div", { class: "chips" }, s.event_kinds.map((k) => {
        const c = h("button", { class: "chip", type: "button", "aria-pressed": String(s.notify_events.includes(k)) }, t(`notify.${k}`));
        c.addEventListener("click", () => {
          if (s.notify_events.includes(k)) s.notify_events = s.notify_events.filter((x) => x !== k); else s.notify_events = s.notify_events.concat([k]);
          c.setAttribute("aria-pressed", String(s.notify_events.includes(k))); markDirty();
        });
        return c;
      }));
      notif.append(chList, h("div", { class: "row", style: "padding:12px 0" }, addSel, addBtn), row(t("settings.notify_events"), t("settings.notify_events_desc"), events));
      parts.push(notif);

      // --- alerts
      const alerts = h("section", { class: "card" }, h("h2", {}, t("settings.alerts")), h("p", { class: "lead" }, t("settings.alerts_lead")));
      s.alert_rules.forEach((r, i) => alerts.appendChild(alertRow(r, i)));
      const addRule = h("button", { class: "btn", type: "button" }, t("settings.add_alert"));
      addRule.addEventListener("click", () => { s.alert_rules.push({ name: t("settings.new_alert"), enabled: true, match: { event_kind: "game" } }); markDirty(); draw(); });
      alerts.append(h("div", { style: "padding:12px 0" }, addRule));
      parts.push(alerts);

      // --- data & app
      const data = h("section", { class: "card" }, h("h2", {}, t("settings.data")));
      data.append(
        row(t("settings.export"), t("settings.export_desc"), h("div", { class: "row" }, h("a", { class: "btn", href: "/api/export?format=csv", download: "" }, "CSV (.zip)"), h("a", { class: "btn", href: "/api/export?format=json", download: "" }, "JSON"))),
        row(t("settings.files"), null, h("dl", { class: "facts" }, h("dt", {}, t("settings.config_file")), h("dd", {}, s.config_path), h("dt", {}, t("settings.database")), h("dd", {}, s.database_path))),
        row(t("settings.web"), t("settings.web_desc"), h("div", { class: "row" },
          (() => { const i = h("input", { class: "input", value: s.web_host, style: "width:160px", "aria-label": t("settings.host") }); i.addEventListener("change", () => { s.web_host = i.value.trim(); markDirty(); }); return i; })(),
          num(s.web_port, 1, 65535, (v) => (s.web_port = v))) ),
        row(t("settings.open_browser"), null, sw(s.open_browser, (v) => (s.open_browser = v))),
      );
      if (!s.tz_database) data.append(h("div", { class: "notice warn", style: "margin:8px 0 16px" }, t("settings.no_tzdata")));
      parts.push(data);

      // --- advanced
      const adv = h("section", { class: "card" }, h("h2", {}, t("settings.advanced")), h("p", { class: "lead" }, t("settings.advanced_lead")));
      const dbInput = h("input", { class: "input wide", value: s.database_setting, spellcheck: "false", "aria-label": t("settings.database") });
      dbInput.addEventListener("change", () => { s.database_setting = dbInput.value.trim() || "steam_tracker.db"; markDirty(); });
      const logSel = h("select", { class: "input", "aria-label": t("settings.log_level") },
        ["DEBUG", "INFO", "WARNING", "ERROR"].map((v) => h("option", { value: v, selected: s.log_level === v }, v)));
      logSel.addEventListener("change", () => { s.log_level = logSel.value; markDirty(); });
      adv.append(row(t("settings.database"), t("settings.database_desc"), dbInput), row(t("settings.log_level"), t("settings.log_level_desc"), logSel));
      parts.push(adv);

      parts.push(savebar);
      box.replaceChildren(...parts);
      const target = focus && document.getElementById(focus);
      focus = null; // only the first draw jumps there
      if (target) target.scrollIntoView({ block: "start" });
    }
    function notifierRow(n, i) {
      const wrap = h("div", { class: "field-row" });
      const fields = h("div", { class: "vstack" });
      const input = (key, label, type) => {
        const el = h("input", { class: "input wide", type: type || "text", value: n[key] || "", placeholder: label, "aria-label": label, autocomplete: "off" });
        el.addEventListener("change", () => { n[key] = el.value.trim(); markDirty(); });
        return el;
      };
      if (n.type === "discord") fields.append(input("webhook_url", t("settings.discord_url")), input("username", t("settings.discord_name")));
      if (n.type === "telegram") fields.append(input("bot_token", t("settings.telegram_token")), input("chat_id", t("settings.telegram_chat")));
      if (n.type === "webhook") fields.append(input("url", t("settings.webhook_url")));
      const test = h("button", { class: "btn small", type: "button" }, t("settings.test"));
      test.addEventListener("click", async () => {
        if (dirty) { toast(t("settings.save_first"), "err"); return; }
        busy(test, true);
        try { await api("/api/settings/test-notifier", { method: "POST", body: { index: i } }); toast(t("settings.test_ok")); } catch (err) { toast(errorText(err) + (err.message ? ` (${err.message})` : ""), "err"); }
        busy(test, false);
      });
      const remove = h("button", { class: "btn ghost small danger", type: "button" }, t("settings.remove"));
      remove.addEventListener("click", () => { s.notifiers.splice(i, 1); markDirty(); draw(); });
      fields.append(h("div", { class: "row" }, sw(n.enabled, (v) => (n.enabled = v), t("settings.enabled")), h("span", { class: "spacer" }), test, remove));
      wrap.append(h("div", {}, h("div", { class: "label", style: "font-weight:600" }, n.type === "webhook" ? "Webhook" : n.type.charAt(0).toUpperCase() + n.type.slice(1)), h("div", { class: "desc" }, t(`settings.${n.type}_desc`))), fields);
      return wrap;
    }
    function alertRow(r, i) {
      const m = r.match || (r.match = {});
      const name = h("input", { class: "input", value: r.name, "aria-label": t("settings.alert_name") });
      name.addEventListener("change", () => { r.name = name.value.trim() || t("settings.new_alert"); markDirty(); });
      const kind = h("select", { class: "input", "aria-label": t("settings.alert_when") }, [["game", t("settings.alert_game")], ["status", t("settings.alert_status")]].map(([v, l]) => h("option", { value: v, selected: m.event_kind === v }, l)));
      kind.addEventListener("change", () => { m.event_kind = kind.value; markDirty(); });
      const who = h("select", { class: "input", "aria-label": t("settings.alert_who") }, h("option", { value: "" }, t("history.all_profiles")),
        ...((app.snapshot && app.snapshot.profiles) || []).map((p) => h("option", { value: p.steamid, selected: m.steamid === p.steamid }, p.name)));
      who.addEventListener("change", () => { if (who.value) m.steamid = who.value; else delete m.steamid; markDirty(); });
      const game = h("input", { class: "input", value: m.game || "", placeholder: t("settings.alert_game_ph"), "aria-label": t("settings.alert_game_ph") });
      game.addEventListener("change", () => { if (game.value.trim()) m.game = game.value.trim(); else delete m.game; markDirty(); });
      const from = h("input", { class: "input", type: "number", min: 0, max: 23, value: m.between_hours ? m.between_hours[0] : "", placeholder: "22", style: "width:80px", "aria-label": t("settings.alert_from") });
      const to = h("input", { class: "input", type: "number", min: 0, max: 24, value: m.between_hours ? m.between_hours[1] : "", placeholder: "6", style: "width:80px", "aria-label": t("settings.alert_to") });
      const hours = () => { if (from.value !== "" && to.value !== "") m.between_hours = [parseInt(from.value, 10), parseInt(to.value, 10)]; else delete m.between_hours; markDirty(); };
      from.addEventListener("change", hours); to.addEventListener("change", hours);
      const remove = h("button", { class: "btn ghost small danger", type: "button" }, t("settings.remove"));
      remove.addEventListener("click", () => { s.alert_rules.splice(i, 1); markDirty(); draw(); });
      return h("div", { class: "field-row" }, h("div", {}, name),
        h("div", { class: "vstack" }, h("div", { class: "row" }, kind, who), h("div", { class: "row" }, game),
          h("div", { class: "row" }, h("span", { class: "muted" }, t("settings.alert_between")), from, h("span", { class: "muted" }, "–"), to, h("span", { class: "muted" }, t("settings.alert_local"))),
          h("div", { class: "row" }, sw(r.enabled, (v) => (r.enabled = v), t("settings.enabled")), h("span", { class: "spacer" }), remove)));
    }
    window.addEventListener("beforeunload", warn);
    function warn(e) { if (dirty) { e.preventDefault(); e.returnValue = ""; } }
    app.page = { name: "settings", cleanup: () => window.removeEventListener("beforeunload", warn) };
    load();
  };

  // ================================================================ boot
  async function boot() {
    applyTheme(themePref());
    try {
      app.meta = await api("/api/meta");
    } catch (e) {
      main.replaceChildren(h("div", { class: "notice err" }, t("err.server_unreachable")));
      return;
    }
    I18N.setPreference(app.meta.language);
    I18N.setTimeZone(app.meta.display_timezone);
    translateStatic();
    const skip = document.querySelector(".skip-link");
    if (skip) skip.addEventListener("click", (e) => { e.preventDefault(); main.focus(); });
    await poll();
    window.addEventListener("hashchange", route);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
    if (app.meta.setup_required && location.hash !== "#/settings") location.hash = "#/setup";
    route();
    startPolling();
  }
  window.addEventListener("error", (e) => { console.error(e.error || e.message); });
  boot();
})();
