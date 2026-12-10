/* ==========================================================================
   DevOps-курс — поведение сайта
   Прогресс, навигация, поиск, копирование кода. Без зависимостей.
   ========================================================================== */
(function () {
  "use strict";

  var COURSE = window.COURSE || { modules: [], totals: {} };
  var BASE = document.body.getAttribute("data-base") || "";
  var KEY = "devops-progress-v1";
  var NAV_KEY = "devops-nav-open";
  var LAST_KEY = "devops-last";
  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  /* ------------------------------------------------------------ state */

  var state = { topics: {}, gates: {}, updated: null };
  var hasLS = true;
  try {
    localStorage.setItem("__probe", "1");
    localStorage.removeItem("__probe");
  } catch (e) {
    hasLS = false;
  }

  function load() {
    if (!hasLS) return;
    try {
      var raw = localStorage.getItem(KEY);
      if (!raw) return;
      var data = JSON.parse(raw);
      if (data && typeof data === "object") {
        state.topics = data.topics || {};
        state.gates = data.gates || {};
        state.updated = data.updated || null;
      }
    } catch (e) { /* битые данные — начинаем заново */ }
  }

  function save() {
    state.updated = new Date().toISOString();
    if (!hasLS) return;
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {}
  }

  function topicVal(key) { return state.topics[key] || 0; }

  function setTopic(key, value) {
    if (value) state.topics[key] = value;
    else delete state.topics[key];
    save();
    paint();
  }

  function cycleTopic(key) {
    setTopic(key, (topicVal(key) + 1) % 3);
  }

  function toggleGate(id) {
    if (state.gates[id]) delete state.gates[id];
    else state.gates[id] = true;
    save();
    paint();
  }

  /* ------------------------------------------------------------ счётчики */

  function moduleStats(m) {
    var s = 0, a = 0, total = m.topics.length;
    for (var i = 0; i < total; i++) {
      var v = topicVal(m.id + ":" + i);
      if (v === 2) s++;
      else if (v === 1) a++;
    }
    return { strong: s, attn: a, total: total, none: total - s - a };
  }

  function totals() {
    var strong = 0, attn = 0, total = 0, hours = 0, gates = 0;
    COURSE.modules.forEach(function (m) {
      var c = moduleStats(m);
      strong += c.strong;
      attn += c.attn;
      total += c.total;
      hours += m.hours * ((c.strong + c.attn * 0.5) / (c.total || 1));
      if (state.gates[m.id]) gates++;
    });
    return { strong: strong, attn: attn, total: total, none: total - strong - attn, hours: Math.round(hours), gates: gates };
  }

  function pctOf(c) { return c.total ? Math.round((c.strong / c.total) * 100) : 0; }

  /* ------------------------------------------------------------ отрисовка */

  function paintHeader() {
    var t = totals();
    var pct = pctOf(t);
    var fill = $("#pp-fill");
    var val = $("#pp-val");
    if (fill) fill.style.width = pct + "%";
    if (val) val.textContent = pct + "%";
  }

  function paintSidebar() {
    $$(".les[data-topic]").forEach(function (a) {
      var dot = a.querySelector(".les-dot");
      if (!dot) return;
      var v = topicVal(a.getAttribute("data-topic"));
      dot.className = "les-dot" + (v === 2 ? " s2" : v === 1 ? " s1" : "");
    });
  }

  function paintModules() {
    COURSE.modules.forEach(function (m) {
      var c = moduleStats(m);
      var pct = pctOf(c);
      $$('[data-mod-bar="' + m.id + '"]').forEach(function (el) { el.style.width = pct + "%"; });
      $$('[data-mod-pct="' + m.id + '"]').forEach(function (el) { el.textContent = pct + "%"; });
      $$('[data-mod-gate="' + m.id + '"]').forEach(function (el) {
        el.textContent = state.gates[m.id] ? "гейт сдан" : "гейт не сдан";
        el.classList.toggle("is-done", !!state.gates[m.id]);
      });
      $$('.lstate[data-topic-state]').forEach(function (el) {
        var v = topicVal(el.getAttribute("data-topic-state"));
        el.textContent = v === 2 ? "знаю" : v === 1 ? "повторить" : "";
        el.className = "lstate" + (v === 2 ? " s2" : v === 1 ? " s1" : "");
      });
    });
  }

  function paintStateControls() {
    $$(".state-ctl[data-topic]").forEach(function (ctl) {
      var v = topicVal(ctl.getAttribute("data-topic"));
      $$("button", ctl).forEach(function (b) {
        b.classList.toggle("is-on", Number(b.getAttribute("data-state")) === v);
      });
    });
    $$(".gate-btn[data-gate]").forEach(function (b) {
      var on = !!state.gates[b.getAttribute("data-gate")];
      b.classList.toggle("is-on", on);
      var t = b.querySelector(".gt");
      if (t) {
        t.textContent = b.classList.contains("mini")
          ? (on ? "сдан" : "гейт")
          : (on ? "гейт сдан" : "гейт не сдан");
      }
    });
  }

  function paint() {
    paintHeader();
    paintSidebar();
    paintModules();
    paintStateControls();
    if ($("#pmods")) paintProgressPage();
  }

  /* ------------------------------------------------------------ обработчики */

  function bindTopicControls() {
    $$(".state-ctl[data-topic]").forEach(function (ctl) {
      if (ctl.dataset.bound) return;
      ctl.dataset.bound = "1";
      ctl.addEventListener("click", function (e) {
        var b = e.target.closest("button[data-state]");
        if (!b) return;
        setTopic(ctl.getAttribute("data-topic"), Number(b.getAttribute("data-state")));
        toast(b.getAttribute("data-state") === "2" ? "Отмечено: знаю" : b.getAttribute("data-state") === "1" ? "Отмечено: повторить" : "Снята отметка");
      });
    });

    $$(".gate-btn[data-gate]").forEach(function (b) {
      if (b.dataset.bound) return;
      b.dataset.bound = "1";
      b.addEventListener("click", function () {
        toggleGate(b.getAttribute("data-gate"));
        toast(state.gates[b.getAttribute("data-gate")] ? "Гейт сдан" : "Гейт снят");
      });
    });

    $$(".lessons a[data-topic]").forEach(function (a) {
      a.addEventListener("auxclick", function () {});
    });
  }

  /* ------------------------------------------------------------ навигация */

  function initNav() {
    var saved = [];
    try { saved = JSON.parse(localStorage.getItem(NAV_KEY) || "[]"); } catch (e) {}

    $$(".mod[data-nav-mod]").forEach(function (mod) {
      var id = mod.getAttribute("data-nav-mod");
      if (saved.length && saved.indexOf(id) !== -1 && !mod.classList.contains("is-open")) {
        mod.classList.add("is-open");
      }
      var head = $(".mod-head", mod);
      if (!head) return;
      head.addEventListener("click", function () {
        mod.classList.toggle("is-open");
        head.setAttribute("aria-expanded", mod.classList.contains("is-open") ? "true" : "false");
        var open = $$(".mod.is-open[data-nav-mod]").map(function (x) { return x.getAttribute("data-nav-mod"); });
        try { localStorage.setItem(NAV_KEY, JSON.stringify(open)); } catch (e) {}
      });
    });

    var active = $(".les.is-active");
    var box = active ? active.closest(".sidebar") : null;
    if (active && box) {
      var r = active.getBoundingClientRect();
      var b = box.getBoundingClientRect();
      if (r.top < b.top + 60 || r.bottom > b.bottom - 60) {
        box.scrollTop = Math.max(0, active.offsetTop - box.clientHeight * 0.42);
      }
    }

    var burger = $("#burger");
    var scrim = $("#scrim");
    if (burger) {
      burger.addEventListener("click", function () {
        document.body.classList.toggle("nav-open");
        var open = document.body.classList.contains("nav-open");
        burger.setAttribute("aria-expanded", open ? "true" : "false");
        if (scrim) scrim.hidden = !open;
      });
    }
    if (scrim) {
      scrim.addEventListener("click", function () {
        document.body.classList.remove("nav-open");
        scrim.hidden = true;
        if (burger) burger.setAttribute("aria-expanded", "false");
      });
    }
  }

  /* ------------------------------------------------------------ чтение */

  function initReading() {
    var bar = $("#readbar");
    var top = $("#totop");
    var kind = document.documentElement.getAttribute("data-kind");
    if (kind === "lesson" && bar) {
      var upd = function () {
        var h = document.documentElement.scrollHeight - window.innerHeight;
        var y = window.scrollY || document.documentElement.scrollTop;
        bar.style.width = (h > 0 ? Math.min(100, (y / h) * 100) : 0) + "%";
      };
      upd();
      window.addEventListener("scroll", upd, { passive: true });
      window.addEventListener("resize", upd);
    }
    if (top) {
      var show = function () {
        top.classList.toggle("show", (window.scrollY || 0) > 640);
      };
      show();
      window.addEventListener("scroll", show, { passive: true });
      top.addEventListener("click", function () {
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    }
  }

  function initCopy() {
    $$(".doc-body pre").forEach(function (pre) {
      var code = pre.querySelector("code");
      if (!code || pre.querySelector(".copy-btn")) return;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "copy-btn";
      btn.textContent = "copy";
      btn.addEventListener("click", function () {
        var text = code.innerText;
        var done = function () {
          btn.textContent = "ок";
          btn.classList.add("done");
          setTimeout(function () {
            btn.textContent = "copy";
            btn.classList.remove("done");
          }, 1200);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(done, fallback);
        } else fallback();

        function fallback() {
          var ta = document.createElement("textarea");
          ta.value = text;
          ta.style.position = "fixed";
          ta.style.opacity = "0";
          document.body.appendChild(ta);
          ta.select();
          try { document.execCommand("copy"); done(); } catch (e) {}
          document.body.removeChild(ta);
        }
      });
      pre.appendChild(btn);
    });
  }

  function initToc() {
    var links = $$('.toc a[data-toc-link]');
    if (!links.length) return;
    var map = {};
    links.forEach(function (a) { map[a.getAttribute("data-toc-link")] = a; });
    var heads = $$(".doc-body h2[id], .doc-body h3[id]");
    if (!heads.length) return;

    var current = null;
    var onScroll = function () {
      var line = (window.scrollY || 0) + 140;
      var found = heads[0];
      for (var i = 0; i < heads.length; i++) {
        if (heads[i].offsetTop <= line) found = heads[i];
      }
      var id = found.getAttribute("id");
      if (id === current) return;
      current = id;
      links.forEach(function (a) { a.classList.remove("is-current"); });
      if (map[id]) map[id].classList.add("is-current");
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  function initLastPage() {
    var kind = document.documentElement.getAttribute("data-kind");
    var title = document.body.getAttribute("data-lesson-title");
    if (kind === "lesson" && title) {
      try {
        localStorage.setItem(LAST_KEY, JSON.stringify({
          u: document.body.getAttribute("data-url"),
          t: title,
          m: document.body.getAttribute("data-module"),
          at: Date.now()
        }));
      } catch (e) {}
    }
    var card = $("#continue-card");
    if (!card) return;
    var data = null;
    try { data = JSON.parse(localStorage.getItem(LAST_KEY) || "null"); } catch (e) {}
    if (!data || !data.u) return;
    var link = $("#continue-link");
    var mod = COURSE.modules.filter(function (m) { return m.id === data.m; })[0];
    if (link) {
      link.textContent = (mod ? mod.code + " · " : "") + data.t;
      link.setAttribute("href", BASE + data.u);
    }
    card.hidden = false;
  }

  /* ------------------------------------------------------------ поиск */

  var INDEX = null;
  var loading = null;

  function loadIndex() {
    if (INDEX) return Promise.resolve(INDEX);
    if (loading) return loading;
    loading = fetch(BASE + "assets/search.json")
      .then(function (r) { return r.json(); })
      .then(function (data) { INDEX = data; return data; })
      .catch(function () { INDEX = []; return INDEX; });
    return loading;
  }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  function snippetFor(text, terms) {
    var low = text.toLowerCase();
    var at = -1;
    for (var i = 0; i < terms.length && at < 0; i++) at = low.indexOf(terms[i]);
    if (at < 0) at = 0;
    var start = Math.max(0, at - 60);
    var piece = text.slice(start, start + 190);
    var out = esc(piece);
    terms.forEach(function (t) {
      if (!t) return;
      out = out.replace(new RegExp("(" + t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "gi"), "<mark>$1</mark>");
    });
    return (start > 0 ? "…" : "") + out + "…";
  }

  function runSearch(query) {
    var box = $("#sresults");
    var hint = $("#search-hint");
    if (!box) return;
    var q = query.trim().toLowerCase();
    if (q.length < 2) {
      box.innerHTML = "";
      if (hint) hint.textContent = "Ищем по урокам, вопросам, кейсам и плану. Ctrl+K — открыть, Esc — закрыть.";
      return;
    }
    var terms = q.split(/\s+/).filter(Boolean);
    var results = [];
    (INDEX || []).forEach(function (item) {
      var title = (item.t || "").toLowerCase();
      var mod = (item.m || "").toLowerCase();
      var text = (item.x || "").toLowerCase();
      var score = 0, hits = 0;
      terms.forEach(function (t) {
        if (title.indexOf(t) !== -1) score += 8;
        if (mod.indexOf(t) !== -1) score += 2;
        var idx = text.indexOf(t);
        if (idx !== -1) {
          score += 3;
          hits++;
          var n = 0, pos = idx;
          while (pos !== -1 && n < 40) { n++; pos = text.indexOf(t, pos + t.length); }
          score += Math.min(6, n * 0.4);
        }
      });
      if (hits === terms.length) score += 4;
      if (score > 0) results.push({ item: item, score: score });
    });
    results.sort(function (a, b) { return b.score - a.score; });
    results = results.slice(0, 14);

    if (!results.length) {
      box.innerHTML = '<div class="search-empty">Ничего не нашлось. Попробуйте другое слово или английский термин.</div>';
      if (hint) hint.textContent = "0 результатов";
      return;
    }
    box.innerHTML = results.map(function (r, i) {
      return '<a class="sres' + (i === 0 ? " is-sel" : "") + '" href="' + BASE + r.item.u + '">' +
        '<span class="sres-title">' + esc(r.item.t) + "</span>" +
        '<span class="sres-path">' + esc(r.item.m || "") + "</span>" +
        '<span class="sres-snippet">' + snippetFor(r.item.x || "", terms) + "</span></a>";
    }).join("");
    if (hint) hint.textContent = results.length + " результатов · Enter — открыть, ↑↓ — выбор";
  }

  function initSearch() {
    var modal = $("#modal");
    if (!modal) return;
    var input = $("#search-input");
    var opener = $("#search-open");
    var open = false;

    var show = function () {
      modal.hidden = false;
      open = true;
      loadIndex().then(function () { if (input.value) runSearch(input.value); });
      setTimeout(function () { input.focus(); }, 20);
    };
    var hide = function () {
      modal.hidden = true;
      open = false;
    };

    if (opener) opener.addEventListener("click", show);
    modal.addEventListener("click", function (e) { if (e.target === modal) hide(); });
    input.addEventListener("input", function () { runSearch(input.value); });
    input.addEventListener("keydown", function (e) {
      var items = $$(".sres", modal);
      var sel = $(".sres.is-sel", modal);
      if (e.key === "Enter") {
        if (sel) window.location.href = sel.getAttribute("href");
        e.preventDefault();
      } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (!items.length) return;
        var i = items.indexOf(sel);
        i = e.key === "ArrowDown" ? Math.min(items.length - 1, i + 1) : Math.max(0, i - 1);
        items.forEach(function (x) { x.classList.remove("is-sel"); });
        items[i].classList.add("is-sel");
        items[i].scrollIntoView({ block: "nearest" });
      }
    });

    document.addEventListener("keydown", function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        open ? hide() : show();
        return;
      }
      if (e.key === "Escape" && open) { hide(); return; }
      if (open) return;
      var tag = (e.target.tagName || "").toLowerCase();
      if (tag === "input" || tag === "textarea" || e.target.isContentEditable) return;
      if (e.key === "ArrowLeft") {
        var prev = $(".pg.prev");
        if (prev) window.location.href = prev.getAttribute("href");
      } else if (e.key === "ArrowRight") {
        var next = $(".pg.next");
        if (next) window.location.href = next.getAttribute("href");
      }
    });
  }

  /* ------------------------------------------------------------ страница прогресса */

  var expanded = {};

  function renderProgressModules(filter) {
    var host = $("#pmods");
    if (!host) return;
    var q = (filter || "").toLowerCase();
    var html = COURSE.modules.map(function (m) {
      var topics = m.topics;
      var matches = !q || (m.code + " " + m.title).toLowerCase().indexOf(q) !== -1 ||
        topics.some(function (t) { return t.toLowerCase().indexOf(q) !== -1; });
      if (!matches) return "";
      var c = moduleStats(m);
      var pct = pctOf(c);
      var isOpen = expanded[m.id] || (q && matches);
      var segs = "";
      if (c.strong) segs += '<i class="seg-strong" style="width:' + (c.strong / c.total * 100) + '%"></i>';
      if (c.attn) segs += '<i class="seg-attn" style="width:' + (c.attn / c.total * 100) + '%"></i>';
      var rows = topics.map(function (t, i) {
        var v = topicVal(m.id + ":" + i);
        var label = v === 2 ? "знаю" : v === 1 ? "повторить" : "не начато";
        var cls = v === 2 ? "s2" : v === 1 ? "s1" : "";
        return '<div class="topic ' + cls + '" role="button" tabindex="0" data-ptopic="' + m.id + ":" + i + '">' +
          '<span class="dot ' + (v === 2 ? "d-strong" : v === 1 ? "d-attn" : "d-none") + '"></span>' +
          '<span class="tname">' + esc(t) + "</span>" +
          '<span class="tstate">' + label + "</span></div>";
      }).join("");
      return '<section class="pmod' + (isOpen ? " is-open" : "") + '" data-pmod="' + m.id + '">' +
        '<div class="pmod-head" role="button" tabindex="0" aria-expanded="' + (isOpen ? "true" : "false") + '">' +
        '<div class="pmod-title"><span class="mod-code">' + m.code + "</span>" +
        '<span class="pmod-name">' + esc(m.title) + "</span></div>" +
        '<div class="pmod-right"><span class="gate-btn mini' + (state.gates[m.id] ? " is-on" : "") + '" data-gate="' + m.id + '">' +
        '<span class="gd"></span><span class="gt">' + (state.gates[m.id] ? "сдан" : "гейт") + "</span></span>" +
        '<span class="pmod-count">' + c.strong + " / " + c.total + " · " + pct + "%</span></div></div>" +
        '<div class="pmod-bar">' + segs + "</div>" +
        '<div class="topics">' + rows + "</div></section>";
    }).join("");

    host.innerHTML = html || '<div class="sum-card"><p class="note">Ничего не найдено по запросу «' + esc(q) + "»</p></div>";
  }

  function paintProgressPage() {
    renderProgressModules($("#pq") ? $("#pq").value : "");
    var t = totals();
    var pct = pctOf(t);
    var pctEl = $("#pct");
    if (pctEl) pctEl.textContent = pct + "%";
    var strongEl = $("#badgeStrong"); if (strongEl) strongEl.textContent = t.strong;
    var totalEl = $("#badgeTotal"); if (totalEl) totalEl.textContent = t.total;
    var cS = $("#cStrong"); if (cS) cS.textContent = t.strong;
    var cA = $("#cAttn"); if (cA) cA.textContent = t.attn;
    var cN = $("#cNone"); if (cN) cN.textContent = t.none;
    var totalHours = COURSE.modules.reduce(function (s, m) { return s + m.hours; }, 0);
    var hEl = $("#sHours"); if (hEl) hEl.textContent = t.hours + " из " + totalHours;
    var hFill = $("#hoursFill"); if (hFill) hFill.style.width = (totalHours ? (t.hours / totalHours) * 100 : 0) + "%";
    var gEl = $("#sGates"); if (gEl) gEl.textContent = t.gates + " из " + COURSE.modules.length;
    var uEl = $("#sUpdated");
    if (uEl) uEl.textContent = state.updated
      ? new Date(state.updated).toLocaleDateString("ru-RU", { day: "2-digit", month: "short", year: "numeric" })
      : "—";

    var C = 2 * Math.PI * 86;
    var sw = t.total ? C * (t.strong / t.total) : 0;
    var aw = t.total ? C * (t.attn / t.total) : 0;
    var rs = $("#ringStrong"), ra = $("#ringAttn");
    if (rs) rs.setAttribute("stroke-dasharray", sw + " " + (C - sw));
    if (ra) {
      ra.setAttribute("stroke-dasharray", aw + " " + (C - aw));
      ra.setAttribute("stroke-dashoffset", -sw);
    }
  }

  function initProgressPage() {
    var host = $("#pmods");
    if (!host) return;
    renderProgressModules("");

    host.addEventListener("click", function (e) {
      var topic = e.target.closest("[data-ptopic]");
      if (topic) {
        cycleTopic(topic.getAttribute("data-ptopic"));
        return;
      }
      var gate = e.target.closest("[data-gate]");
      if (gate) {
        e.stopPropagation();
        toggleGate(gate.getAttribute("data-gate"));
        return;
      }
      var head = e.target.closest(".pmod-head");
      if (head) {
        var mod = head.closest(".pmod");
        mod.classList.toggle("is-open");
        head.setAttribute("aria-expanded", mod.classList.contains("is-open") ? "true" : "false");
        expanded[mod.getAttribute("data-pmod")] = mod.classList.contains("is-open");
      }
    });

    host.addEventListener("keydown", function (e) {
      var topic = e.target.closest("[data-ptopic]");
      if (topic && (e.key === "Enter" || e.key === " ")) {
        e.preventDefault();
        cycleTopic(topic.getAttribute("data-ptopic"));
      }
    });

    var q = $("#pq");
    if (q) q.addEventListener("input", function () { renderProgressModules(q.value); });

    var exp = $("#pexpand");
    if (exp) exp.addEventListener("click", function () {
      var all = $$(".pmod");
      var openAll = all.some(function (m) { return !m.classList.contains("is-open"); });
      all.forEach(function (m) {
        m.classList.toggle("is-open", openAll);
        expanded[m.getAttribute("data-pmod")] = openAll;
      });
      exp.textContent = openAll ? "Свернуть всё" : "Развернуть всё";
    });

    var saveBtn = $("#psave");
    if (saveBtn) saveBtn.addEventListener("click", function () {
      var payload = {
        app: "devops-progress", version: 1, exportedAt: new Date().toISOString(),
        totals: totals(), topics: state.topics, gates: state.gates, updated: state.updated
      };
      download(JSON.stringify(payload, null, 2), "devops-progress-" + new Date().toISOString().slice(0, 10) + ".json", "application/json");
      toast("JSON сохранён в Загрузки");
    });

    var loadBtn = $("#pload");
    var file = $("#pfile");
    if (loadBtn && file) {
      loadBtn.addEventListener("click", function () { file.click(); });
      file.addEventListener("change", function () {
        var f = file.files && file.files[0];
        if (!f) return;
        var r = new FileReader();
        r.onload = function () {
          try {
            var d = JSON.parse(r.result);
            if (!d || typeof d !== "object") throw new Error("bad");
            if (d.topics) state.topics = d.topics;
            if (d.gates) state.gates = d.gates;
            save();
            paint();
            toast("Прогресс загружен");
          } catch (err) { toast("Файл не похож на бэкап прогресса"); }
        };
        r.readAsText(f);
        file.value = "";
      });
    }

    var md = $("#pmd");
    if (md) md.addEventListener("click", function () {
      var t = totals();
      var lines = ["# Прогресс: DevOps с нуля", "", "Обновлено: " + new Date().toLocaleDateString("ru-RU"), ""];
      COURSE.modules.forEach(function (m) {
        var c = moduleStats(m);
        lines.push("## " + m.code + ". " + m.title + " — " + c.strong + "/" + c.total + " (" + pctOf(c) + "%)" + (state.gates[m.id] ? " · гейт сдан" : ""));
        m.topics.forEach(function (name, i) {
          var v = topicVal(m.id + ":" + i);
          lines.push("- [" + (v === 2 ? "x" : " ") + "] " + name + (v === 1 ? "  _(повторить)_" : ""));
        });
        lines.push("");
      });
      download(lines.join("\n"), "progress-" + new Date().toISOString().slice(0, 10) + ".md", "text/markdown;charset=utf-8");
      toast("Markdown-отчёт сохранён");
    });

    var reset = $("#preset");
    if (reset) reset.addEventListener("click", function () {
      if (!confirm("Сбросить весь прогресс? Отменить это будет нельзя (если не сделали бэкап).")) return;
      state = { topics: {}, gates: {}, updated: null };
      save();
      paint();
      toast("Сброшено");
    });
  }

  /* ------------------------------------------------------------ вспомогательное */

  function download(text, name, type) {
    var blob = new Blob([text], { type: type });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
  }

  var toastTimer = null;
  function toast(message) {
    var el = $("#toast");
    if (!el) return;
    el.textContent = message;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove("show"); }, 2000);
  }

  /* ------------------------------------------------------------ старт */

  load();
  initNav();
  bindTopicControls();
  initReading();
  initCopy();
  initToc();
  initLastPage();
  initSearch();
  initProgressPage();
  paint();
  if (!hasLS) toast("Браузер запретил localStorage — прогресс не сохранится (откройте сайт через локальный сервер)");
})();
