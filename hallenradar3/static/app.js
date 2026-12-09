"use strict";
// Hallenradar 3 – single-page UI. All text goes through textContent (no innerHTML with data).

const $main = document.getElementById("main");
let me = null;
let meta = null; // countries, groups, statuses
let pollTimer = null;
let translateTimer = null, translateTries = 0, translateKey = "";
let showOriginal = sessionStorage.getItem("showOriginal") === "1";  // project data untranslated

const STATUS_LABEL = {
  "neu": "Neu", "geprüft": "Geprüft", "strategie": "Strategie bereit", "kontaktiert": "Kontaktiert",
  "termin": "Termin – bei dir", "nachfassen": "Nachfassen geplant", "gewonnen": "Gewonnen",
  "verloren": "Verloren", "verworfen": "Verworfen",
};
const KIND_LABEL = { neubau: "Neubau", sanierung: "Sanierung", wettbewerb: "Wettbewerb",
  ausschreibung: "Ausschreibung", sonstiges: "Sonstiges" };

// ---------- helpers ----------
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

async function api(path, options = {}) {
  const init = { method: options.method || "GET", headers: { "x-hallenradar": "1" }, credentials: "same-origin" };
  if (options.body !== undefined) {
    init.headers["content-type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }
  const res = await fetch(path, init);
  let data = null;
  try { data = await res.json(); } catch { /* empty */ }
  if (!res.ok) {
    if (res.status === 401 && path !== "/api/login") { me = null; route(); }
    throw new Error((data && data.detail && (typeof data.detail === "string" ? data.detail : "Ungültige Eingabe.")) || `Fehler ${res.status}`);
  }
  return data;
}

function toast(text) {
  const t = document.getElementById("toast");
  t.textContent = text; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => { t.hidden = true; }, 4500);
}

async function act(button, fn, done) {
  button.disabled = true;
  try { const r = await fn(); if (done) toast(done); return r; }
  catch (e) { toast(e.message); }
  finally { button.disabled = false; }
}

function formData(form) { return Object.fromEntries(new FormData(form).entries()); }
function fmtDate(ts) { return ts ? new Date(ts * 1000).toLocaleDateString(LOCALE[LANG]) : "–"; }
function fmtDateTime(ts) { return ts ? new Date(ts * 1000).toLocaleString(LOCALE[LANG], { dateStyle: "short", timeStyle: "short" }) : "–"; }
function isoToDe(iso) { return iso ? new Date(`${iso}T12:00:00`).toLocaleDateString(LOCALE[LANG]) : ""; }
function segmentPill(seg) {
  return seg && meta && meta.segments && meta.segments[seg] ? h("span", { class: `pill seg seg-${seg}` }, meta.segments[seg]) : null;
}
function relevancePill(r) { return h("span", { class: "pill" + (r >= 70 ? " hot" : "") }, `Relevanz ${r}`); }
function statusPill(s) {
  const cls = ["termin", "nachfassen"].includes(s) ? " warn" : ["strategie", "kontaktiert", "gewonnen"].includes(s) ? " ok" : "";
  return h("span", { class: "pill" + cls }, STATUS_LABEL[s] || s);
}
function render(...nodes) { clearInterval(pollTimer); clearTimeout(translateTimer); $main.replaceChildren(...nodes.filter((n) => n !== null && n !== undefined && n !== false)); window.scrollTo(0, 0); }
// Project data is translated in the background; check back a few times until it is there.
function whenTranslated(pending, refresh) {
  clearTimeout(translateTimer);
  const key = location.hash;
  if (key !== translateKey) { translateKey = key; translateTries = 0; }
  if (!pending || translateTries >= 8) return;
  translateTries += 1;
  translateTimer = setTimeout(() => {
    if (location.hash !== key) return;
    const typing = document.activeElement && document.activeElement.matches("input, textarea, select") && document.activeElement.value;
    if (typing) whenTranslated(true, refresh); else refresh();
  }, 3500);
}
function originalToggle(refresh) {
  return h("button", { type: "button", class: "link", onclick: () => {
    showOriginal = !showOriginal; sessionStorage.setItem("showOriginal", showOriginal ? "1" : "0"); refresh();
  } }, showOriginal ? "Übersetzung anzeigen" : "Originaltext anzeigen");
}
const originalParam = () => (showOriginal ? "original=1" : "");
function safeUrl(url) { return /^https?:\/\//i.test(url || "") ? url : null; }
function extLink(url, text) {
  const safe = safeUrl(url);
  return safe ? h("a", { href: safe, target: "_blank", rel: "noopener noreferrer" }, text || url) : h("span", {}, text || url);
}

// ---------- navigation: areas in the header, sections in the rail (as in JSCAN) ----------
const $account = document.getElementById("account");
const $rail = document.getElementById("rail");
const $sections = document.getElementById("sections");
const $toggle = document.getElementById("menu-toggle");
const $shell = document.getElementById("shell");

function sectionsFor(area) {
  if (area === "linkedin") return Object.entries(LI_SECTIONS).map(([k, l]) => [`linkedin/${k}`, l]);
  if (area === "court") return courtSections();
  const s = [["radar", "Radar"], ["crm", "Mein CRM"]];
  if (me.assistant) s.push(["assistent", "Assistent"]);
  s.push(["quellen", "Quellen und Suchläufe"], ["alerts", "Alerts"]);
  if (me.role === "inhaber") s.push(["team", me.pending ? `Team · ${me.pending} Freigaben offen` : "Team"]);
  s.push(["einstellungen", "Mein Konto"]);
  return s;
}

function buildNav() {
  const [path] = location.hash.slice(1).split("?");
  const [page, sub] = path.split("/");
  const area = page === "linkedin" ? "linkedin" : page === "court" || me.role === "kunde" ? "court" : "jscan";
  // LinkedIn and COURT-MEMBER only appear once the owner has unlocked them for this person
  const areas = me.role === "kunde" ? [["court", "COURT-MEMBER"]]
    : [["radar", "JSCAN"], me.linkedin ? ["linkedin", "LinkedIn"] : null, me.court_buddy ? ["court", "COURT-MEMBER"] : null].filter(Boolean);
  // The brand text is the JSCAN area link (as on the live site); the other areas are buttons.
  document.getElementById("brand-name").hidden = true;
  $areas.replaceChildren(...areas.map(([id, label]) => h("a", { href: "#" + id, class: id === "radar" ? "area-home" : null,
    "aria-current": (id === "radar" ? "jscan" : id) === area ? "page" : null }, label)));
  $areas.hidden = false;

  const logout = h("button", { type: "button" }, "Abmelden");
  logout.addEventListener("click", async () => {
    await api("/api/logout", { method: "POST" }).catch(() => {});
    me = null; meta = null; location.hash = ""; route();
  });
  $account.replaceChildren(...[
    me.avatar ? h("img", { class: "avatar", src: "/api/linkedin/avatar", alt: "" }) : null,
    me.role !== "kunde" ? h("a", { class: "button", href: "#einstellungen" }, "Mein Konto") : h("span", { class: "meta" }, me.name),
    logout].filter(Boolean));
  $account.hidden = false;

  const items = sectionsFor(area);
  const currentKey = area === "linkedin" ? `linkedin/${sub || "uebersicht"}` : page === "projekt" ? "radar"
    : page === "court" ? (sub ? `court/${sub}` : "court") : (page || (me.role === "kunde" ? "court" : "radar"));
  $sections.replaceChildren(...items.map(([key, label]) => h("a", { href: "#" + key, "aria-current": key === currentKey ? "page" : null }, label)));
  const has = items.length > 0;
  $rail.hidden = !has; $toggle.hidden = !has;
  $shell.classList.toggle("no-rail", !has);
  $shell.classList.remove("menu-open");
  const label = (items.find(([k]) => k === currentKey) || items[0] || [, ""])[1];
  $toggle.textContent = `Menü · ${label} ☰`;
  $toggle.setAttribute("aria-expanded", "false");
}

const $areas = document.getElementById("areas");
$toggle.addEventListener("click", () => {
  const open = $shell.classList.toggle("menu-open");
  $toggle.setAttribute("aria-expanded", String(open));
});

// Language: header picker for everyone (also on the sign-in page); saved per account.
function languagePicker() {
  const select = h("select", { "aria-label": "Sprache", class: "lang" },
    ...Object.entries(LANGUAGE_NAMES).map(([code, name]) => h("option", { value: code, selected: code === LANG }, name)));
  select.addEventListener("change", () => setLanguage(select.value));
  return select;
}

async function setLanguage(code) {
  if (!LANGUAGE_NAMES[code]) return;
  LANG = code;
  document.documentElement.lang = code;
  try { localStorage.setItem("jscan-language", code); } catch { /* private mode */ }
  if (me) {
    me.language = code;
    await api("/api/me/language", { method: "PUT", body: { language: code } }).catch(() => {});
  }
  document.getElementById("lang-slot").replaceChildren(languagePicker());
  if (me) buildNav();
  await route();
}

function hideChrome() {
  document.getElementById("brand-name").hidden = false;
  $areas.hidden = true; $account.hidden = true; $rail.hidden = true; $toggle.hidden = true;
  $shell.classList.add("no-rail");
}

window.addEventListener("hashchange", route);

async function route() {
  const hash = location.hash.slice(1);
  if (hash.startsWith("einladung=")) return viewAcceptInvite(hash.slice("einladung=".length));
  if (hash.startsWith("passwort=")) return viewAcceptInvite(hash.slice("passwort=".length), true);
  if (!me) {
    const state = await api("/api/me");
    if (state.setup_needed) return viewSetup();
    if (!state.user) return viewLogin();
    me = { ...state.user, ai: state.ai, mail: state.mail, mainMail: state.main_mail || "", courtMail: state.court_mail || "", pending: state.pending || 0, avatar: state.avatar };
    if (me.language && me.language !== LANG && LANGUAGE_NAMES[me.language]) {  // the account's language wins
      LANG = me.language; document.documentElement.lang = LANG;
      try { localStorage.setItem("jscan-language", LANG); } catch { /* private mode */ }
      document.getElementById("lang-slot").replaceChildren(languagePicker());
    }
  }
  if (!meta && me.role !== "kunde") meta = await api("/api/regions");
  buildNav();
  const [path, query = ""] = hash.split("?");
  const [page, arg] = path.split("/");
  const views = { radar: viewRadar, crm: viewCrm, projekt: () => viewProject(Number(arg)), assistent: viewAssistant,
    linkedin: () => viewLinkedIn(arg || "uebersicht", query),
    quellen: viewSources, alerts: viewAlerts, team: viewTeam, einstellungen: viewSettings, court: () => viewCourt(arg || "", query) };
  const locked = (page === "linkedin" && !me.linkedin) || (page === "court" && me.role !== "kunde" && !me.court_buddy);
  if (locked) { location.replace("#radar"); return; }  // not unlocked: the area does not exist for this person
  const view = (me.role === "kunde" && page !== "einstellungen" ? views.court : views[page]) || viewRadar;
  try { await view(); } catch (e) { render(h("p", { class: "notice" }, e.message)); }
}

// ---------- login / setup / invite ----------
function viewLogin(mode = "anmelden") {
  hideChrome();
  // Two sign-in blocks: JSCAN for the team (top), COURT-MEMBER for customers (below).
  const signIn = (area, buttonLabel, forgotMode) => {
    const form = h("form", { class: "stack" },
      h("label", {}, "E-Mail", h("input", { name: "email", type: "email", autocomplete: "username", required: true })),
      h("label", {}, "Passwort", h("input", { name: "password", type: "password", autocomplete: "current-password", required: true })),
      h("div", { class: "row" }, h("button", { class: "primary" }, buttonLabel),
        h("button", { type: "button", class: "link", onclick: () => viewLogin(forgotMode) }, "Passwort vergessen?")));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      await act(form.querySelector("button"), async () => {
        await api("/api/login", { method: "POST", body: { ...formData(form), area } }); me = null; await route();
      });
    });
    return form;
  };
  const forgotForm = (backMode) => {
    const done = h("p", { role: "status", class: "card ai-out", hidden: true });
    const form = h("form", { class: "stack" },
      h("p", { class: "meta" }, "Gib die E-Mail-Adresse deines Kontos ein. Du bekommst einen Link, mit dem du ein neues Passwort festlegst."),
      h("label", {}, "E-Mail", h("input", { name: "email", type: "email", autocomplete: "username", required: true })),
      h("div", { class: "row" }, h("button", { class: "primary" }, "Link anfordern"),
        h("button", { type: "button", class: "link", onclick: () => viewLogin(backMode) }, "Zurück zur Anmeldung")));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const r = await act(form.querySelector("button"), () => api("/api/password/forgot", { method: "POST", body: formData(form) }));
      if (r) { form.hidden = true; done.hidden = false; done.textContent = r.message; }
    });
    return h("div", {}, form, done);
  };

  const reg = h("form", { class: "stack" },
    h("label", {}, "Name", h("input", { name: "name", autocomplete: "name", required: true })),
    h("label", {}, "E-Mail", h("input", { name: "email", type: "email", autocomplete: "username", required: true })),
    h("label", {}, "Passwort (mindestens 12 Zeichen)", h("input", { name: "password", type: "password", minlength: 12, autocomplete: "new-password", required: true })),
    h("label", {}, "Deine Region", h("select", { name: "region", required: true }, h("option", { value: "" }, "Bitte wählen"),
      ...REGION_KEYS.map((k) => h("option", { value: k }, regionName(k))))),
    h("input", { type: "hidden", name: "language", value: LANG }),
    h("p", { class: "notice" }, "Die Registrierung ist nur für das Junckers-Team. Court Member melden sich unten im Bereich COURT-MEMBER an."),
    h("p", { class: "meta" }, "Nach der Registrierung prüft der Inhaber deinen Zugang. Du bekommst eine E-Mail, sobald er freigegeben ist."),
    h("button", { class: "primary" }, "Registrieren"));
  const done = h("p", { role: "status", class: "card ai-out", hidden: true });
  reg.addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = await act(reg.querySelector("button"), () => api("/api/register", { method: "POST", body: formData(reg) }));
    if (r) { reg.hidden = true; done.hidden = false; done.textContent = r.message; }
  });
  const switcher = h("div", { class: "row" }, ...[["anmelden", "Anmelden"], ["registrieren", "Registrieren"]].map(([key, label]) =>
    h("button", { type: "button", class: key === mode ? "danger" : "", "aria-pressed": key === mode ? "true" : "false",
      onclick: () => viewLogin(key) }, label)));
  const team = mode === "vergessen" ? forgotForm("anmelden") : mode === "registrieren" ? h("div", {}, reg, done) : signIn("jscan", "Anmelden", "vergessen");
  const court = mode === "court-vergessen" ? forgotForm("anmelden") : signIn("court", "Als Court Member anmelden", "court-vergessen");
  render(h("div", { class: "center" }, h("h1", {}, "JSCAN"),
    portal("Junckers · JSCAN", mode === "vergessen" ? "Passwort zurücksetzen" : "Dein Zugang zu Projekten und Kontakten",
      mode === "vergessen" ? null : switcher, team),
    h("div", { class: "portal portal-dark", id: "court-login" }, h("p", { class: "eyebrow" }, "Junckers · Owners Club"), h("h2", {}, "COURT-MEMBER"),
      h("p", {}, "Dein Court. Dein Service. Dein persönlicher Court Buddy."),
      court,
      mode === "court-vergessen" ? null : h("p", { class: "meta" }, "Noch keinen Zugang? Dein Court Buddy schickt dir eine persönliche Einladung."))));
  if (mode === "court-vergessen") document.getElementById("court-login").scrollIntoView({ block: "start" });
}

function portal(eyebrow, title, ...body) {
  return h("div", { class: "portal" }, h("p", { class: "eyebrow" }, eyebrow), h("h2", {}, title), ...body);
}

function viewSetup() {
  hideChrome();
  const form = h("form", { class: "stack" },
    h("label", {}, "Dein Name", h("input", { name: "name", required: true, autocomplete: "name" })),
    h("label", {}, "E-Mail", h("input", { name: "email", type: "email", required: true, autocomplete: "username" })),
    h("label", {}, "Passwort (mindestens 12 Zeichen)", h("input", { name: "password", type: "password", minlength: 12, required: true, autocomplete: "new-password" })),
    h("label", {}, "Einrichtungscode (steht im Server-Log)", h("input", { name: "code", required: true, autocomplete: "off", spellcheck: "false" })),
    h("button", { class: "primary" }, "Inhaberkonto anlegen"));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    await act(form.querySelector("button"), async () => { await api("/api/setup", { method: "POST", body: formData(form) }); me = null; location.hash = "einstellungen"; await route(); });
  });
  render(h("div", { class: "center" }, h("h1", {}, "JSCAN einrichten"),
    portal("Junckers · JSCAN", "Inhaberkonto anlegen",
      h("p", { class: "meta" }, "Das erste Konto ist das Inhaberkonto. Nur dieses Konto hat den persönlichen Assistenten."), form)));
}

function viewAcceptInvite(token, reset = false) {
  hideChrome();
  const form = h("form", { class: "stack" },
    h("label", {}, "Neues Passwort (mindestens 12 Zeichen)", h("input", { name: "password", type: "password", minlength: 12, required: true, autocomplete: "new-password" })),
    h("button", { class: "primary" }, "Passwort speichern"));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    await act(form.querySelector("button"), async () => {
      await api("/api/invite/accept", { method: "POST", body: { token, password: formData(form).password } });
      history.replaceState(null, "", location.pathname);
      toast("Passwort gespeichert. Bitte jetzt anmelden.");
      me = null; viewLogin();
    });
  });
  render(h("div", { class: "center" }, h("h1", {}, "JSCAN"), portal("Junckers · JSCAN", reset ? "Neues Passwort festlegen" : "Einladung annehmen", form)));
}

// ---------- radar ----------
async function viewRadar() {
  const saved = JSON.parse(sessionStorage.getItem("radarFilter") || "{}");
  const q = h("input", { type: "search", placeholder: "Suche: Titel, Ort, Bauherr …", value: saved.q || "" });
  const group = h("select", {}, h("option", { value: "" }, "Alle Regionen"),
    ...Object.keys(meta.groups).map((g) => h("option", { value: g }, g)));
  const land = h("select");
  // The country list follows the chosen region (DACH → Germany, Austria, Switzerland).
  const fillCountries = () => {
    const codes = group.value && meta.groups[group.value] ? meta.groups[group.value].filter((c) => meta.countries[c]) : Object.keys(meta.countries);
    const keep = codes.includes(land.value) ? land.value : "";
    land.replaceChildren(h("option", { value: "" }, group.value ? `Alle Länder in ${group.value}` : "Alle Länder"),
      ...codes.map((c) => h("option", { value: c }, country(c))));
    land.value = keep;
  };
  const status = h("select", {}, h("option", { value: "" }, "Alle offenen"),
    ...meta.statuses.map((s) => h("option", { value: s }, STATUS_LABEL[s] || s)));
  const segment = h("select", {}, h("option", { value: "" }, "Alle Bereiche"),
    ...Object.entries(meta.segments).map(([k, l]) => h("option", { value: k }, l)));
  const REL_DEFAULT = "40";  // weak finds (below 40) stay hidden until someone asks for them
  const rel = h("select", {}, h("option", { value: "0" }, "Jede Relevanz"), h("option", { value: "40" }, "Relevanz ab 40"),
    h("option", { value: "50" }, "Relevanz ab 50"), h("option", { value: "70" }, "Relevanz ab 70"));
  segment.value = saved.segment || "";
  group.value = saved.group || ""; fillCountries(); land.value = saved.country || ""; status.value = saved.status || ""; rel.value = saved.rel ?? REL_DEFAULT;
  const list = h("div", { class: "list" });
  const count = h("p", { class: "meta" });

  const more = h("button", { hidden: true }, "Weitere laden");
  const itemOf = (p) => h("a", { class: "item", href: `#projekt/${p.id}` },
    h("strong", {}, p.title),
    h("span", { class: "row" }, segmentPill(p.segment), statusPill(p.status)),
    h("span", { class: "meta" }, [country(p.country), p.region, p.city].filter(Boolean).join(" · "),
      " · ", KIND_LABEL[p.kind] || p.kind || "", p.stage ? ` · Stand: ${p.stage}` : ""),
    h("span", { class: "meta" }, relevancePill(p.relevance), ` ${p.sources} Quellen · gesehen ${fmtDate(p.last_seen)}`),
    h("span", { class: "meta" }, p.contacts ? `✓ Ansprechpartner (${p.contacts})` : "Ansprechpartner wird beim Öffnen gesucht",
      p.assigned_to === me.id ? h("span", { class: "pill ok" }, "In deinem CRM") : p.assignee ? ` · In Arbeit bei ${p.assignee}` : ""));
  let shown = 0;
  let total = 0;
  let params = null;

  async function load() {
    const f = { q: q.value, segment: segment.value, group: group.value, country: land.value, status: status.value, rel: rel.value };
    sessionStorage.setItem("radarFilter", JSON.stringify(f));
    params = new URLSearchParams({ q: f.q, segment: f.segment, group: f.group, country: f.country, status: f.status, min_relevance: f.rel });
    if (showOriginal) params.set("original", "1");
    // counts come from the server for the whole selection; the list loads in pages of 500
    const [rows, stats] = await Promise.all([api("/api/projects?" + params), api("/api/projects/stats?" + params)]);
    whenTranslated(rows.some((p) => p.translating), load);
    total = stats.total; shown = rows.length;
    const filtered = !!(f.q.trim() || f.segment || f.group || f.country || f.status || f.rel !== REL_DEFAULT);
    drawTiles(stats, filtered);
    extras.then(() => drawTiles(stats, filtered));
    list.replaceChildren(...(rows.length ? rows.map(itemOf)
      : [h("p", { class: "empty" }, "Keine Projekte für diese Auswahl. Unter „Quellen“ kann eine Suche gestartet werden.")]));
    showCount();
  }
  function showCount() {
    const n = (x) => x.toLocaleString(LOCALE[LANG]);
    count.textContent = shown < total ? `${n(shown)} von ${n(total)} Projekten angezeigt` : `${n(total)} Projekte`;
    more.hidden = shown >= total;
  }
  more.addEventListener("click", () => act(more, async () => {
    const next = new URLSearchParams(params); next.set("offset", String(shown));
    const rows = await api("/api/projects?" + next);
    list.append(...rows.map(itemOf));
    shown += rows.length;
    if (!rows.length) total = shown;
    showCount();
  }));
  let timer;
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(load, 300); });
  group.addEventListener("change", fillCountries);
  for (const s of [segment, group, land, status, rel]) s.addEventListener("change", load);

  const addForm = h("form", { class: "card stack", hidden: true },
    h("h3", {}, "Projekt von Hand erfassen"),
    h("label", {}, "Titel", h("input", { name: "title", required: true })),
    h("label", {}, "Bereich", h("select", { name: "segment", required: true }, ...Object.entries(meta.segments).map(([k, l]) => h("option", { value: k }, l)))),
    h("label", {}, "Land", h("select", { name: "country", required: true }, ...Object.keys(meta.countries).map((c) => h("option", { value: c }, country(c))))),
    h("label", {}, "Ort", h("input", { name: "city" })),
    h("label", {}, "Quelle (Link)", h("input", { name: "url", type: "url", placeholder: "https://…" })),
    h("label", {}, "Kurzbeschreibung", h("textarea", { name: "summary" })),
    h("div", { class: "row" }, h("button", { class: "primary" }, "Speichern")));
  addForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = await act(addForm.querySelector("button"), () => api("/api/projects", { method: "POST", body: formData(addForm) }));
    if (r) location.hash = `projekt/${r.id}`;
  });
  const addBtn = h("button", { onclick: () => { addForm.hidden = !addForm.hidden; } }, "+ Projekt erfassen");
  // Tiles at the top follow the current selection; the extra (non-project) tiles are loaded once.
  const metrics = h("div", { class: "metrics" });
  let extraTiles = [];
  const drawTiles = (stats, filtered) => {
    const tiles = [["#radar", filtered ? "In der Auswahl" : "Radarprojekte", stats.total],
      ["#radar", "Neu in 7 Tagen", stats.new7], ["#crm", "In meinem CRM", stats.mine], ...extraTiles];
    metrics.replaceChildren(...tiles.map(([href, label, n]) => h("a", { href }, h("span", {}, label), h("strong", {}, Number(n).toLocaleString(LOCALE[LANG])))));
  };
  const extras = (async () => {
    if (me.role === "inhaber" && me.pending) extraTiles.push(["#team", "Registrierungen zur Freigabe", me.pending]);
    if (me.assistant) {
      const inbox = await api("/api/assistant/inbox");
      const today = new Date().toISOString().slice(0, 10);
      extraTiles.push(["#assistent", "Entwürfe zur Freigabe", inbox.drafts.length],
        ["#assistent", "Nachfassen fällig", inbox.followups.filter((f) => f.followup_at <= today).length]);
    }
  })().catch(() => {});
  render(h("h1", {}, "JSCAN"), metrics, h("div", { class: "filters" }, q, segment, group, land, status, rel),
    h("div", { class: "row" }, count, addBtn, originalToggle(viewRadar)), addForm, list, h("div", { class: "row" }, more));
  await load();
}

// ---------- project ----------
async function viewProject(id) {
  const p = await api(`/api/projects/${id}?${originalParam()}`);
  const reload = () => viewProject(id);
  const facts = [["Land", country(p.country)], ["Region", p.region], ["Ort", p.city], ["Art", KIND_LABEL[p.kind] || p.kind],
    ["Stand", p.stage], ["Bauherr", p.client_org], ["Architekt", p.architect], ["Größe", p.size], ["Kosten", p.budget],
    ["Termine", p.timeline], ["Erstmals gefunden", fmtDate(p.first_seen)], ["Zuletzt bestätigt", fmtDate(p.last_seen)]]
    .filter(([, v]) => v);
  const overview = h("div", {},
    h("h2", {}, "Projekt"),
    p.summary ? h("p", {}, p.summary) : null,
    h("dl", {}, ...facts.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
    h("h2", {}, "Quellen"),
    h("ul", {}, ...p.sources.map((s) => h("li", {}, extLink(s.url, s.title || s.url), h("span", { class: "meta" }, ` · ${s.via} · ${fmtDate(s.seen)}`)))),
    notesBlock(p));

  const header = h("div", {},
    h("p", { class: "meta" }, h("a", { href: "#radar" }, "← Radar"), " · ", h("a", { href: "#crm" }, "Mein CRM")),
    h("h1", {}, p.title),
    h("div", { class: "row" }, segmentPill(p.segment), statusPill(p.status), relevancePill(p.relevance),
      p.in_crm ? h("span", { class: "pill ok" }, "In deinem CRM") : p.assignee ? h("span", { class: "pill" }, `In Arbeit bei ${p.assignee}`) : null,
      p.followup_at ? h("span", { class: "pill warn" }, `Nachfassen ab ${isoToDe(p.followup_at)}`) : null,
      p.translating ? h("span", { class: "meta" }, "Übersetzung wird erstellt …") : null, originalToggle(reload)),
    await projectActions(p),
    p.review_state === "zweifel" && me.role === "inhaber" ? h("div", { class: "notice" },
      h("strong", {}, "Bestandsprüfung: zweifelhaft. "), p.review_note || "",
      h("div", { class: "row" }, h("button", { onclick: (e) => act(e.currentTarget, async () => {
        await api(`/api/review/${p.id}/keep`, { method: "POST" }); reload(); }, "Projekt bleibt im Radar.") }, "Behalten"))) : null);
  // The right contact is the heart of every project: contacts and mails come first.
  const contactArea = h("div", {}, contactsBlock(p), mailsBlock(p));

  if (!p.can_work) render(header, contactArea, overview);
  else {
    const panes = { "Überblick": h("div", {}, contactArea, overview), "Assistent": assistantPane(p) };
    const body = h("div");
    const tabs = h("div", { class: "tabs", role: "tablist" }, ...Object.keys(panes).map((name) =>
      h("button", { role: "tab", onclick: (e) => select(name, e.currentTarget) }, name)));
    function select(name, btn) {
      tabs.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", b === btn ? "true" : "false"));
      body.replaceChildren(panes[name]);
      sessionStorage.setItem("projectTab", name);
    }
    render(header, tabs, body);
    const wanted = sessionStorage.getItem("projectTab") || "Überblick";
    const idx = Math.max(0, Object.keys(panes).indexOf(wanted));
    select(Object.keys(panes)[idx], tabs.children[idx]);
  }
  const focus = sessionStorage.getItem("focusDraft");
  if (focus) {
    sessionStorage.removeItem("focusDraft");
    const el = document.getElementById(`entwurf-${focus}`);
    if (el) { el.scrollIntoView({ behavior: "smooth", block: "start" }); el.classList.add("flash"); }
  }
  whenTranslated(p.translating, reload);
  if (p.job === "läuft" || p.contacts_job === "läuft") pollTimer = setInterval(async () => {
    const fresh = await api(`/api/projects/${id}?${originalParam()}`);
    if (fresh.job !== "läuft" && fresh.contacts_job !== "läuft") {
      clearInterval(pollTimer);
      for (const job of [fresh.job, fresh.contacts_job]) if (job && job.startsWith("Fehler")) toast(job);
      reload();
    }
  }, 5000);
}

// CRM, status, assignment and removal – everything one can do with a project, in one row.
async function projectActions(p) {
  const reload = () => viewProject(p.id);
  const items = [];
  if (p.can_claim) items.push(h("button", { class: "primary", onclick: (e) => act(e.currentTarget, async () => {
    await api(`/api/projects/${p.id}/claim`, { method: "POST" }); reload(); }, "Das Projekt liegt jetzt in deinem CRM.") }, "+ In mein CRM"));
  if (p.in_crm) items.push(h("button", { onclick: (e) => act(e.currentTarget, async () => {
    await api(`/api/projects/${p.id}/release`, { method: "POST" }); reload(); }, "Das Projekt ist wieder frei für das Team.") }, "Aus meinem CRM nehmen"));
  if (p.can_edit && (p.assigned_to || me.role === "inhaber")) items.push(statusSelect(p, reload));
  if (!p.busy_with) {
    const seg = h("select", {}, ...Object.entries(meta.segments).map(([k, l]) => h("option", { value: k, selected: k === p.segment }, l)));
    seg.addEventListener("change", () => act(seg, async () => {
      await api(`/api/projects/${p.id}/segment`, { method: "POST", body: { segment: seg.value } }); reload();
    }, "Bereich geändert."));
    items.push(h("label", {}, "Bereich", seg));
  }
  if (me.role === "inhaber") {
    const users = (await api("/api/users")).filter((u) => u.approved && u.active && u.role === "kollege");
    const select = h("select", {}, h("option", { value: "" }, "Niemand"), h("option", { value: me.id, selected: p.assigned_to === me.id }, "Ich"),
      ...users.map((u) => h("option", { value: u.id, selected: u.id === p.assigned_to }, u.name)));
    select.addEventListener("change", () => act(select, async () => {
      await api(`/api/projects/${p.id}/assign`, { method: "POST", body: { user_id: select.value ? Number(select.value) : null } }); reload();
    }, "Zuständigkeit gespeichert."));
    items.push(h("label", {}, "Im CRM von", select));
  }
  if (!p.busy_with) items.push(h("button", { class: "danger", onclick: (e) => removeProject(e.currentTarget, p, () => { location.hash = "radar"; }) },
    "Uninteressant – entfernen"));
  return h("div", { class: "row actions" }, ...items);
}

function statusSelect(p, reload) {
  const select = h("select", {}, ...meta.statuses.map((s) => h("option", { value: s, selected: s === p.status }, STATUS_LABEL[s] || s)));
  select.addEventListener("change", () => act(select, async () => {
    await api(`/api/projects/${p.id}/status`, { method: "POST", body: { status: select.value } }); reload();
  }, "Status geändert."));
  return h("label", {}, "Status", select);
}

async function removeProject(button, p, after) {
  const reason = window.prompt(`${p.title}\n\n${tr("Als uninteressant entfernen? Das Projekt wird für das ganze Team gelöscht und taucht auch in künftigen Suchen nicht wieder auf.")}\n\n${tr("Grund (optional):")}`, "");
  if (reason === null) return;
  const r = await act(button, () => api(`/api/projects/${p.id}/uninteressant`, { method: "POST", body: { reason } }), "Projekt entfernt. Es taucht nicht wieder auf.");
  if (r) after();
}

function contactsBlock(p) {
  const reload = () => viewProject(p.id);
  const searching = p.contacts_job === "läuft";
  const canMail = !p.busy_with && me.ai;
  const cards = p.contacts.map((c) => {
    const mail = h("button", { class: "primary", disabled: !canMail }, "Erstkontakt-Mail schreiben");
    mail.addEventListener("click", async () => {
      mail.textContent = tr("Mail wird geschrieben …");
      const d = await act(mail, () => api(`/api/projects/${p.id}/contacts/${c.id}/mail`, { method: "POST" }),
        "Die Mail ist fertig. Prüfen, anpassen und in Outlook öffnen.");
      if (d) { sessionStorage.setItem("focusDraft", d.id); sessionStorage.setItem("projectTab", "Überblick"); reload(); }
      else mail.textContent = tr("Erstkontakt-Mail schreiben");
    });
    const buttons = [mail];
    if (!c.is_primary && !p.busy_with) buttons.push(h("button", { onclick: (e) => act(e.currentTarget, async () => {
      await api(`/api/projects/${p.id}/contacts/${c.id}/primary`, { method: "POST" }); reload(); }, "Als Erstkontakt gewählt.") }, "Als Erstkontakt wählen"));
    if (!p.busy_with) buttons.push(h("button", { class: "ghost", onclick: (e) => { if (window.confirm(tr("Diesen Ansprechpartner entfernen?"))) act(e.currentTarget, async () => {
      await api(`/api/projects/${p.id}/contacts/${c.id}`, { method: "DELETE" }); reload(); }); } }, "Entfernen"));
    return h("div", { class: "card contact" + (c.is_primary ? " recommended" : "") },
      c.is_primary ? h("span", { class: "pill ok" }, "Empfohlener Erstkontakt") : null,
      c.confirmed ? h("span", { class: "pill", title: tr("JSCAN hat die Quellseite selbst gelesen und die Kontaktdaten dort gefunden.") }, "✓ Auf der Quelle geprüft") : null,
      h("h3", {}, c.name ? [c.salutation, c.name].filter(Boolean).join(" ") : (c.role || c.organisation)),
      h("div", { class: "meta" }, [c.name ? c.role : "", c.organisation].filter(Boolean).join(" · ")),
      c.email ? h("div", {}, h("a", { href: `mailto:${c.email}` }, c.email)) : h("div", { class: "meta" }, "Keine E-Mail-Adresse veröffentlicht – im Entwurf ergänzen."),
      c.phone ? h("div", {}, h("a", { href: `tel:${c.phone.replace(/[^+\d]/g, "")}` }, c.phone)) : null,
      c.why ? h("p", {}, c.why) : null,
      c.source_url ? h("div", { class: "meta" }, "Quelle: ", extLink(c.source_url)) : null,
      h("div", { class: "row" }, ...buttons));
  });

  const form = h("form", { class: "card stack", hidden: true },
    h("h3", {}, "Ansprechpartner selbst eintragen"),
    h("div", { class: "grid2" }, h("label", {}, "Name", h("input", { name: "name" })), h("label", {}, "Funktion", h("input", { name: "role", placeholder: "z. B. Projektarchitekt" })),
      h("label", {}, "Organisation", h("input", { name: "organisation" })), h("label", {}, "E-Mail", h("input", { name: "email", type: "email" })),
      h("label", {}, "Telefon", h("input", { name: "phone" }))),
    h("div", { class: "row" }, h("button", { class: "primary" }, "Speichern")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = await act(form.querySelector("button"), () => api(`/api/projects/${p.id}/contacts`, { method: "POST", body: formData(form) }), "Ansprechpartner gespeichert.");
    if (r) reload();
  });
  const search = h("button", { disabled: searching || !me.ai }, p.contacts.length ? "Weitere Ansprechpartner suchen" : "Ansprechpartner suchen");
  search.addEventListener("click", () => act(search, async () => {
    await api(`/api/projects/${p.id}/contacts/search`, { method: "POST" }); reload();
  }, "JSCAN sucht den passenden Ansprechpartner."));

  let status = null;
  if (searching) status = h("p", { class: "notice" }, "JSCAN sucht gerade gründlich nach dem passenden Ansprechpartner – auch auf der Website des Architekturbüros (Team, Kontakt, Impressum). Das dauert zwei bis vier Minuten.");
  else if (!p.contacts.length) status = h("p", { class: "empty" }, !me.ai ? "Die Kontaktsuche startet, sobald der Claude-Schlüssel hinterlegt ist."
    : p.contacts_checked ? "Kein öffentlich belegter Ansprechpartner gefunden. Trag einen bekannten Kontakt ein oder starte die Suche erneut."
      : "Noch kein Ansprechpartner gesucht.");
  return h("section", { class: "contacts" },
    h("h2", {}, "Ansprechpartner"),
    p.busy_with ? h("p", { class: "notice" }, `${p.busy_with} hat das Projekt im CRM und kümmert sich um den Kontakt.`) : null,
    !me.ai && p.contacts.length ? h("p", { class: "meta" }, "Erstkontakt-Mails schreibt JSCAN, sobald der Claude-Schlüssel hinterlegt ist.") : null,
    status,
    cards.length ? h("div", { class: "grid2" }, ...cards) : null,
    h("div", { class: "row" }, search, h("button", { onclick: () => { form.hidden = !form.hidden; } }, "+ Kontakt selbst eintragen")),
    form);
}

function mailsBlock(p) {
  if (!p.drafts.length) return null;
  return h("section", {}, h("h2", {}, p.can_work ? "Mails und Entwürfe" : "Deine Mails zu diesem Projekt"),
    h("p", { class: "meta" }, "Die Mail öffnet sich in Outlook bzw. deinem Mailprogramm. Dort prüfst du den Absender und sendest. Danach hier „Als gesendet markieren“."),
    ...p.drafts.map((d) => draftCard(d, () => viewProject(p.id), false, p.contacts)));
}

function notesBlock(p) {
  const form = h("form", { class: "stack" }, h("textarea", { name: "text", placeholder: "Notiz für das Team …", required: true }),
    h("div", { class: "row" }, h("button", {}, "Notiz speichern")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    await act(form.querySelector("button"), async () => { await api(`/api/projects/${p.id}/notes`, { method: "POST", body: formData(form) }); viewProject(p.id); });
  });
  return h("div", {}, h("h2", {}, "Notizen"), form,
    ...p.notes.map((n) => h("div", { class: "card" }, h("div", { class: "meta" }, `${n.author} · ${fmtDateTime(n.created)}`), h("dd", {}, n.text))));
}

function assistantPane(p) {
  const d = p.dossier;
  const running = p.job === "läuft";
  const verifyBtn = h("button", { class: "primary", disabled: running || !me.ai },
    running ? "Assistent arbeitet …" : d ? "Neu prüfen" : "Prüfen und Strategie entwickeln");
  verifyBtn.addEventListener("click", () => act(verifyBtn, async () => {
    await api(`/api/projects/${p.id}/assistant/pruefen`, { method: "POST" }); viewProject(p.id);
  }, "Der Assistent recherchiert. Das dauert einige Minuten."));

  const handoff = handoffBlock(p);
  const out = [h("div", { class: "row" }, verifyBtn,
    !me.ai ? h("span", { class: "meta" }, me.role === "inhaber" ? "Erst unter Einstellungen den API-Schlüssel hinterlegen." : "Der Inhaber muss noch den API-Schlüssel hinterlegen.") : null,
    p.job && p.job.startsWith("Fehler") ? h("span", { class: "pill hot" }, p.job) : null)];
  if (!d) {
    out.push(h("p", { class: "empty" }, "Noch kein Dossier. Der Assistent prüft das Projekt, sucht die Entscheider und schlägt eine Kontaktstrategie mit Entwürfen vor."));
    out.push(handoff);
    return h("div", {}, ...out);
  }
  out.push(
    h("p", { class: "meta" }, `Dossier vom ${fmtDateTime(d.updated)}`),
    h("div", { class: "card" }, h("div", { class: "row" },
      h("span", { class: "pill " + (d.verified ? "ok" : "warn") }, d.verified ? "Belegt" : "Nicht belegt"),
      h("span", { class: "pill" }, `Sicherheit ${d.confidence} %`)), h("p", {}, d.verification_note)),
    h("h2", {}, "Strategie"), h("p", {}, d.strategy_summary),
    h("ol", { class: "steps" }, ...d.steps.sort((a, b) => a.order - b.order).map((s) =>
      h("li", {}, h("strong", {}, `${s.when}: ${s.who}`), h("span", { class: "meta" }, ` (${s.channel})`), h("div", {}, s.action)))),
    h("h2", {}, "Entscheider"),
    d.decision_makers.length ? h("div", { class: "grid2" }, ...d.decision_makers.map((m) => h("div", { class: "card" },
      h("strong", {}, m.name || m.role), h("div", { class: "meta" }, [m.role, m.organisation].filter(Boolean).join(" · ")),
      m.email ? h("div", {}, h("a", { href: `mailto:${m.email}` }, m.email)) : null,
      m.phone ? h("div", {}, h("a", { href: `tel:${m.phone.replace(/[^+\d]/g, "")}` }, m.phone)) : null,
      h("p", {}, m.why), h("div", { class: "meta" }, "Quelle: ", extLink(m.source_url))))) : h("p", { class: "empty" }, "Keine öffentlich belegten Entscheider gefunden."),
    h("h2", {}, "Analyse"),
    h("dl", {}, h("dt", {}, "Passung"), h("dd", {}, d.analysis.fit), h("dt", {}, "Umfang"), h("dd", {}, d.analysis.opportunity),
      h("dt", {}, "Entscheidung"), h("dd", {}, d.analysis.decision_timing), h("dt", {}, "Risiken"), h("dd", {}, d.analysis.risks)),
    d.analysis.open_questions.length ? h("div", {}, h("h3", {}, "Offene Fragen"), h("ul", {}, ...d.analysis.open_questions.map((q) => h("li", {}, q)))) : null,
    handoff);
  return h("div", {}, ...out);
}

function handoffBlock(p) {
  const termin = h("button", {}, "Termin vereinbart – ich übernehme");
  termin.addEventListener("click", () => act(termin, async () => {
    await api(`/api/projects/${p.id}/handoff`, { method: "POST", body: { action: "termin" } }); viewProject(p.id);
  }, "Projekt liegt jetzt bei dir."));
  const inDays = new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10);
  const form = h("form", { class: "stack" },
    h("label", {}, "Nachfassen ab", h("input", { type: "date", name: "date", value: p.followup_at || inDays, required: true })),
    h("label", {}, "Übergabenotiz für den Assistenten (Gesprächsergebnis, Absprachen)", h("textarea", { name: "note" })),
    h("div", { class: "row" }, h("button", { class: "primary" }, "Zurück an den Assistenten"),
      p.status === "nachfassen" && me.ai ? h("button", { type: "button", onclick: (e) => act(e.currentTarget, async () => {
        await api(`/api/projects/${p.id}/assistant/nachfassen`, { method: "POST" }); viewProject(p.id);
      }, "Nachfass-Entwurf wird erstellt.") }, "Jetzt nachfassen") : null));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    await act(form.querySelector("button"), async () => {
      await api(`/api/projects/${p.id}/handoff`, { method: "POST", body: { action: "zurueck", ...formData(form) } }); viewProject(p.id);
    }, "Der Assistent fasst zum Datum nach.");
  });
  return h("div", {}, h("h2", {}, "Übergabe"), h("div", { class: "row" }, termin), form);
}

// E-mails are never sent by the server: they open as a new message in the mail app the
// browser uses (Outlook or the default mail program); the person checks the sender and sends.
const MAILTO_LIMIT = 1800; // longer mailto links are cut off by some mail programs
async function openInMail(to, subject, body) {
  const enc = (v) => encodeURIComponent(v || "").replace(/%0A/g, "%0D%0A");
  const address = (to || "").replace(/[\s,;?&]/g, "");
  let url = `mailto:${address}?subject=${enc(subject)}&body=${enc(body)}`;
  if (url.length > MAILTO_LIMIT) {
    await navigator.clipboard.writeText(body).catch(() => {});
    url = `mailto:${address}?subject=${enc(subject)}`;
    toast("Der Text ist lang und liegt in der Zwischenablage – bitte in die neue E-Mail einfügen.");
  } else {
    toast("Die E-Mail ist in deinem Mailprogramm geöffnet. Absender prüfen und dort senden.");
  }
  window.location.href = url;
}

function draftCard(d, reload, withProject = false, contacts = []) {
  const open = d.status === "entwurf";
  // The project's known addresses as suggestions: the field offers them as soon as it is focused.
  const known = contacts.filter((c) => c.email);
  const listId = `adressen-${d.id}`;
  const recipient = h("input", { value: d.recipient, placeholder: known.length ? "E-Mail-Adresse wählen oder eingeben" : "E-Mail-Adresse",
    disabled: !open, type: "email", list: known.length ? listId : null });
  const suggestions = known.length ? h("datalist", { id: listId },
    ...known.map((c) => h("option", { value: c.email }, [c.name || c.role, c.organisation].filter(Boolean).join(" · ")))) : null;
  const subject = h("input", { value: d.subject, placeholder: "Betreff", disabled: !open });
  const body = h("textarea", { disabled: !open }); body.value = d.body;
  const save = () => api(`/api/drafts/${d.id}`, { method: "PATCH", body: { recipient: recipient.value, subject: subject.value, body: body.value } });
  const buttons = [];
  if (open && d.channel === "email") {
    const mail = h("button", { class: "primary" }, "In Outlook / E-Mail-App öffnen");
    mail.addEventListener("click", () => act(mail, async () => {
      await save();
      await openInMail(recipient.value, subject.value, body.value);
    }));
    buttons.push(mail);
  }
  if (open) {
    buttons.push(h("button", { onclick: (e) => act(e.currentTarget, save, "Gespeichert.") }, "Speichern"));
    buttons.push(h("button", { onclick: (e) => act(e.currentTarget, async () => { await navigator.clipboard.writeText(body.value); }, "Text kopiert.") }, "Kopieren"));
    buttons.push(h("button", { onclick: (e) => act(e.currentTarget, async () => { await save(); await api(`/api/drafts/${d.id}/erledigt`, { method: "POST" }); reload(); }, "Als erledigt markiert.") },
      d.channel === "email" ? "Als gesendet markieren" : "Erledigt"));
    buttons.push(h("button", { class: "danger", onclick: (e) => act(e.currentTarget, async () => { await api(`/api/drafts/${d.id}/verwerfen`, { method: "POST" }); reload(); }, "Verworfen.") }, "Verwerfen"));
  }
  return h("div", { class: "card", id: `entwurf-${d.id}` },
    h("div", { class: "row" }, h("span", { class: "pill" }, d.purpose === "nachfassen" ? "Nachfassen" : "Erstkontakt"),
      h("span", { class: "pill" }, d.channel), d.suggested_date ? h("span", { class: "meta" }, `empfohlen am ${isoToDe(d.suggested_date)}`) : null,
      h("span", { class: "pill " + (d.status === "gesendet" ? "ok" : "") }, d.status)),
    withProject ? h("p", {}, h("a", { href: `#projekt/${d.project_id}` }, d.project_title)) : null,
    d.channel === "email" ? h("div", { class: "stack" }, recipient, suggestions, subject) : null,
    h("p", {}), body, h("div", { class: "row" }, ...buttons));
}

// ---------- my CRM ----------
const CRM_GROUPS = [["Zu kontaktieren", ["neu", "geprüft", "strategie"]], ["Kontaktiert", ["kontaktiert"]], ["Termin", ["termin"]],
  ["Nachfassen", ["nachfassen"]], ["Gewonnen", ["gewonnen"]]];

async function viewCrm() {
  const data = await api("/api/crm");
  const today = new Date().toISOString().slice(0, 10);
  const card = (r) => h("div", { class: "card crm-item" },
    h("div", { class: "row between" }, h("a", { href: `#projekt/${r.id}` }, h("strong", {}, r.title)), statusSelect(r, viewCrm)),
    h("div", { class: "row" }, segmentPill(r.segment), h("span", { class: "meta" }, [country(r.country), r.city, r.stage].filter(Boolean).join(" · "))),
    r.contact_name || r.contact_role || r.contact_org
      ? h("div", { class: "crm-contact" }, h("span", { class: "meta" }, "Ansprechpartner: "),
        h("strong", {}, r.contact_name || r.contact_role || r.contact_org),
        h("span", { class: "meta" }, " · " + [r.contact_name ? r.contact_role : "", r.contact_org].filter(Boolean).join(" · ")),
        r.contact_email ? h("span", {}, " · ", h("a", { href: `mailto:${r.contact_email}` }, r.contact_email)) : null)
      : h("div", { class: "meta" }, "Noch kein Ansprechpartner – Projekt öffnen, JSCAN sucht ihn."),
    h("div", { class: "row" },
      r.open_drafts ? h("span", { class: "pill" }, `${r.open_drafts} Entwurf offen`) : null,
      r.last_sent ? h("span", { class: "meta" }, `Zuletzt geschrieben: ${fmtDate(r.last_sent)}`) : null,
      r.followup_at ? h("span", { class: "pill " + (r.followup_at <= today ? "hot" : "warn") }, `Nachfassen ab ${isoToDe(r.followup_at)}`) : null),
    h("div", { class: "row" },
      h("a", { class: "button primary", href: `#projekt/${r.id}` }, "Öffnen und Kontakt aufnehmen"),
      h("button", { onclick: (e) => act(e.currentTarget, async () => { await api(`/api/projects/${r.id}/release`, { method: "POST" }); viewCrm(); },
        "Das Projekt ist wieder frei für das Team.") }, "Aus meinem CRM nehmen"),
      h("button", { class: "danger", onclick: (e) => removeProject(e.currentTarget, r, viewCrm) }, "Uninteressant – entfernen")));
  const groups = CRM_GROUPS.map(([label, statuses]) => [label, data.projects.filter((r) => statuses.includes(r.status))]).filter(([, rows]) => rows.length);
  render(h("h1", {}, "Mein CRM"),
    h("p", { class: "meta" }, "Hier liegen alle Projekte, an denen du arbeitest – mit dem empfohlenen Ansprechpartner. Neue Projekte nimmst du im Radar mit „+ In mein CRM“ auf, oder sie landen hier, sobald du eine Erstkontakt-Mail schreibst."),
    h("p", { class: "meta" }, "Verlorene und verworfene Projekte blendet JSCAN aus. Du findest sie im Radar über den Status-Filter („Verloren“, „Verworfen“)."),
    data.projects.length ? null : h("div", { class: "card" }, h("p", { class: "empty" }, "Noch keine Projekte in deinem CRM."), h("a", { class: "button primary", href: "#radar" }, "Zum Radar")),
    ...groups.flatMap(([label, rows]) => [h("h2", {}, `${label} (${rows.length})`), ...rows.map(card)]));
  whenTranslated(data.translating, viewCrm);
}

// ---------- assistant inbox ----------
async function viewAssistant() {
  const data = await api("/api/assistant/inbox");
  const list = (rows, fn, empty) => rows.length ? h("div", { class: "list" }, ...rows.map(fn)) : h("p", { class: "empty" }, empty);
  const projectLink = (p, extra) => h("a", { class: "item", href: `#projekt/${p.id}` }, h("strong", {}, p.title),
    h("span", { class: "meta" }, extra || ""), h("span", { class: "meta" }, [country(p.country), p.city].filter(Boolean).join(" · ")));
  render(
    h("h1", {}, "Dein Assistent"),
    !me.ai ? h("p", { class: "notice" }, me.role === "inhaber" ? "Noch kein Anthropic-API-Schlüssel hinterlegt – siehe Einstellungen." : "Der Inhaber muss noch den API-Schlüssel hinterlegen.") : null,
    h("p", { class: "meta" }, "E-Mail-Entwürfe öffnest du mit einem Klick in Outlook oder deinem Mailprogramm und sendest sie dort. Danach „Als gesendet markieren“."),
    h("h2", {}, `Freizugebende Entwürfe (${data.drafts.length})`),
    data.drafts.length ? h("div", {}, ...data.drafts.map((d) => draftCard(d, viewAssistant, true))) : h("p", { class: "empty" }, "Keine offenen Entwürfe."),
    h("h2", {}, "Termine – liegen bei dir"),
    list(data.appointments, (p) => projectLink(p, `seit ${fmtDate(p.updated)}`), "Keine."),
    h("h2", {}, "Nachfassen geplant"),
    list(data.followups, (p) => projectLink(p, `ab ${isoToDe(p.followup_at)}`), "Keine."),
    h("h2", {}, "Noch nicht geprüft (höchste Relevanz zuerst)"),
    list(data.unchecked, (p) => projectLink(p, `Relevanz ${p.relevance}`), "Alles geprüft."),
    me.role !== "inhaber" ? h("h2", {}, "Offene Projekte in deiner Region – zum Übernehmen") : null,
    me.role !== "inhaber" ? list(data.open, (p) => projectLink(p, `Relevanz ${p.relevance}`), "Keine offenen Projekte.") : null);
  whenTranslated(data.translating, viewAssistant);
}

// ---------- sources ----------
async function viewSources() {
  const [runs, feeds] = await Promise.all([api("/api/runs"), api("/api/feeds")]);
  const isOwner = me.role === "inhaber";
  const parts = [h("h1", {}, "Quellen und Suchläufe")];
  const modeLabel = (m) => runs.modes[m] || m;

  // automatic schedule and progress of this month's web search
  const now = new Date();
  const day = runs.search_day || 1;  // by hand: count from the 1st of the month
  const monthStart = new Date(now.getFullYear(), now.getMonth(), day).getTime() / 1000;
  const since = now.getTime() / 1000 >= monthStart ? monthStart : new Date(now.getFullYear(), now.getMonth() - 1, day).getTime() / 1000;
  const done = runs.coverage.filter((c) => c.last_run >= since).length;
  parts.push(h("div", { class: "card" }, h("h2", {}, "Automatischer Ablauf"),
    h("ul", {},
      runs.search_day ? h("li", {}, `Einmal im Monat (am ${runs.search_day}., nachts): Websuche über alle Regionen – ${runs.sweep_modes.map((m) => tr(modeLabel(m))).join(", ")}`)
        : h("li", {}, "Websuche: nur auf Knopfdruck – unten „Komplette Suche starten“"),
      h("li", {}, `Jeden Abend um ${runs.search_hour}:00 Uhr: Alerts, Vergabeportale (TED, simap.ch, PNCP, SECOP II), Ansprechpartner für einige neue Projekte und fälliges Nachfassen des Assistenten`),
      h("li", {}, "Freitagabend: JSCAN lernt aus den Entscheidungen des Teams (siehe „Lernen“)"),
      runs.digest.hour >= 0 ? h("li", {}, `Jeden Morgen um ${runs.digest.hour}:00 Uhr, wenn es neue Projekte gibt: E-Mail (Relevanz ab ${runs.digest.min_relevance}) an alle mit Radar-Zugang – jeweils nur ihre Regionen`) : null),
    h("p", { class: "meta" }, `Websuche seit dem ${new Date(since * 1000).toLocaleDateString(LOCALE[LANG])}: ${done} von ${runs.coverage.length} Suchaufträgen erledigt.`)));

  // portals
  const portalBtn = isOwner ? h("button", { disabled: runs.jobs.portale === "läuft" }, runs.jobs.portale === "läuft" ? "Portale werden abgefragt …" : "Portale jetzt abfragen") : null;
  if (portalBtn) portalBtn.addEventListener("click", () => act(portalBtn, async () => { await api("/api/portals/run", { method: "POST" }); viewSources(); }, "Portale werden abgefragt."));
  if (isOwner) parts.push(await reviewCard(), await learningCard());  // right after the schedule: the owner's decisions come first
  parts.push(h("div", { class: "card" }, h("h2", {}, "Vergabeportale"),
    h("p", { class: "meta" }, "Öffentliche Bekanntmachungen zu Sporthallen und zu Parkett- und Holzbodenarbeiten werden abgeholt und von Claude bewertet; passende werden zu Projekten."),
    h("div", { class: "scroll" }, h("table", {},
      h("tr", {}, h("th", {}, "Portal"), h("th", {}, "Meldungen"), h("th", {}, "übernommen"), h("th", {}, "offen"), h("th", {}, "zuletzt")),
      ...runs.portals.map((p) => h("tr", {}, h("td", {}, p.label, p.error ? h("div", { class: "meta" }, p.error) : null),
        h("td", {}, p.total), h("td", {}, p.taken), h("td", {}, p.waiting), h("td", {}, p.polled ? fmtDateTime(p.polled) : "–"))))),
    portalBtn ? h("div", { class: "row" }, portalBtn) : null));

  if (isOwner) {
    const countries = h("select", { multiple: true, size: 8 }, ...Object.entries(meta.groups).map(([g, codes]) =>
      h("optgroup", { label: g }, ...codes.map((c) => h("option", { value: c }, country(c))))));
    const modes = h("div", { class: "row checks" }, ...Object.entries(runs.modes).map(([k, l]) =>
      h("label", { class: "check" }, h("input", { type: "checkbox", value: k, checked: true }), l)));
    const slots = h("input", { type: "number", min: 1, max: 30, value: 3 });
    const go = h("button", { class: "primary", disabled: !me.ai || runs.jobs.suche === "läuft" },
      runs.jobs.suche === "läuft" ? "Suche läuft …" : "Suche starten");
    go.addEventListener("click", () => {
      if (!window.confirm(`${tr("Websuche starten?")}\n\n${tr("Suchaufträge")}: ${slots.value}\n${costLine(Number(slots.value))}`)) return;
      act(go, async () => {
      const chosen = [...countries.selectedOptions].map((o) => o.value);
      const r = await api("/api/search/run", { method: "POST", body: { countries: chosen, slots: Number(slots.value), modes: checkedRegions(modes) } });
      toast(`Gestartet: ${r.started.join(", ")}`); viewSources();
    });
    });
    // complete search over all regions – by hand only, after a confirmation with size and cost
    const est = runs.estimate;
    const costLine = (n) => est.usd !== null && est.usd !== undefined
      ? `${tr("Geschätzte Kosten")}: ≈ ${Math.round((est.usd / est.slots) * n)} USD (${tr("Durchschnitt bisheriger Läufe")})`
      : `${tr("Kosten: noch keine Erfahrungswerte – je Auftrag bis zu 12 Websuchen plus Auswertung durch Claude.")}`;
    const sweeping = runs.jobs["suche-komplett"] === "läuft";
    const sweep = h("button", { class: "primary", disabled: !me.ai || sweeping || runs.jobs.suche === "läuft" },
      sweeping ? "Komplette Suche läuft …" : "Komplette Suche starten");
    sweep.addEventListener("click", () => {
      const message = `${tr("Komplette Websuche über alle Regionen starten?")}\n\n${tr("Suchaufträge")}: ${est.slots}\n${costLine(est.slots)}\n\n${tr("Die Suche läuft im Hintergrund und kann jederzeit angehalten werden.")}`;
      if (!window.confirm(message)) return;
      act(sweep, async () => { await api("/api/search/sweep", { method: "POST" }); viewSources(); }, "Die komplette Suche läuft.");
    });
    const stop = h("button", { class: "danger" }, "Anhalten");
    stop.addEventListener("click", () => act(stop, async () => { await api("/api/search/stop", { method: "POST" }); },
      "Die Suche hält nach dem laufenden Auftrag an."));
    const jobState = runs.jobs["suche-komplett"] || "";
    parts.push(h("div", { class: "card" }, h("h2", {}, "Komplette Suche"),
      h("p", { class: "meta" }, `${tr("Alle Regionen aus allen Blickwinkeln")} (${runs.sweep_modes.map((m) => tr(modeLabel(m))).join(", ")}): ${est.slots} ${tr("Suchaufträge")}. ${costLine(est.slots)}`),
      h("p", { class: "meta" }, `${done} von ${runs.coverage.length} Suchaufträgen seit dem ${new Date(since * 1000).toLocaleDateString(LOCALE[LANG])} erledigt.`),
      jobState.startsWith("Fehler") ? h("p", { class: "notice" }, jobState) : null,
      h("div", { class: "row" }, sweep, sweeping || runs.jobs.suche === "läuft" ? stop : null)));
    parts.push(h("div", { class: "card" }, h("h2", {}, "Teilsuche starten"),
      h("p", { class: "meta" }, "Ohne Länderauswahl werden die Suchaufträge genommen, die am längsten warten."),
      h("div", {}, h("p", { class: "meta" }, "Blickwinkel"), modes),
      h("div", { class: "row" }, h("label", {}, "Länder (Mehrfachauswahl)", countries), h("label", {}, "Anzahl Suchaufträge", slots), go)));

    const digestBtn = h("button", {}, "Projektmail jetzt senden");
    digestBtn.addEventListener("click", () => {
      if (confirm("Die Projektmail mit allen neuen Projekten seit der letzten Mail jetzt an alle verschicken?"))
        act(digestBtn, async () => { const r = await api("/api/digest/send", { method: "POST" }); toast(`Projektmail an ${r.queued} Personen.`); });
    });
    const previewBtn = h("button", { class: "primary" }, "Vorschau an mich senden");
    previewBtn.addEventListener("click", () => act(previewBtn, async () => {
      const r = await api("/api/digest/preview", { method: "POST" }); toast(`${tr("Vorschau geht an")} ${r.to}.`);
    }));
    parts.push(h("div", { class: "card" }, h("h2", {}, "Projektmail"),
      !me.mail ? h("p", { class: "notice" }, "Der Server-Mailversand ist nicht eingerichtet: Die Projektmail wird erst verschickt, wenn SMTP in der .env eingetragen ist.") : null,
      h("p", { class: "meta" }, "Jeden Morgen, wenn es neue Projekte gibt, bekommt jede Person die neuen Projekte ihrer Regionen – nach Bereich gruppiert, mit Ansprechpartner. Montags kommen ihre fälligen Nachfass-Termine dazu. Welche Bereiche drin sind und ob sie die Mail bekommt, stellt jede Person unter „Mein Konto“ ein."),
      h("dl", {},
        h("dt", {}, "Versand"), h("dd", {}, runs.digest.hour >= 0 ? `Jeden Morgen um ${runs.digest.hour}:00 Uhr, wenn es neue Projekte gibt` : "ausgeschaltet"),
        h("dt", {}, "Absender"), h("dd", {}, me.mainMail || "nicht eingerichtet"),
        h("dt", {}, "Zuletzt verschickt"), h("dd", {}, runs.digest.last_sent ? fmtDateTime(runs.digest.last_sent) : "noch nie")),
      h("div", { class: "row" }, previewBtn, digestBtn)));

  }
  parts.push(h("div", { class: "card" }, h("h2", {}, "Alerts"),
    h("p", { class: "meta" }, `${feeds.filter((f) => f.active).length} aktive Alarme. Anlegen, sortieren und auswerten im eigenen Reiter.`),
    h("a", { class: "button", href: "#alerts" }, "Zu den Alerts →")));


  parts.push(h("h2", {}, "Letzte Läufe"), runs.runs.length ? h("div", { class: "scroll" }, h("table", {},
    h("tr", {}, h("th", {}, "Start"), h("th", {}, "Art"), h("th", {}, "Bereich"), h("th", {}, "Treffer"), h("th", {}, "neu"), h("th", {}, "Hinweis")),
    ...runs.runs.map((r) => h("tr", {}, h("td", {}, fmtDateTime(r.started)), h("td", {}, r.kind), h("td", {}, r.label),
      h("td", {}, r.finished ? r.found : "läuft"), h("td", {}, r.finished ? r.created : ""), h("td", {}, r.error))))) :
    h("p", { class: "empty" }, "Noch keine Läufe."));

  // source directory per country and angle
  const mine = Object.keys(meta.countries);
  const listed = mine.filter((c) => runs.directory.countries[c]);
  parts.push(h("h2", {}, "Quellenverzeichnis"),
    h("p", { class: "meta" }, "Diese Quellen nennt JSCAN der Websuche gezielt – je Land und Blickwinkel. Für Länder ohne eigene Liste gelten die allgemeinen Quellentypen."),
    ...listed.map((c) => h("details", { class: "card" }, h("summary", {}, country(c)),
      ...Object.entries(runs.directory.countries[c]).map(([m, list]) => h("div", {}, h("h4", {}, modeLabel(m)),
        h("ul", {}, ...list.map((x) => h("li", {}, x))))))),
    h("details", { class: "card" }, h("summary", {}, "Alle anderen Länder"),
      ...Object.entries(runs.directory.general).map(([m, list]) => h("div", {}, h("h4", {}, modeLabel(m)), h("ul", {}, ...list.map((x) => h("li", {}, x)))))));
  if (isOwner) {
    const removed = await api("/api/blocked");
    parts.push(h("details", { class: "card" }, h("summary", {}, `Als uninteressant entfernte Projekte (${removed.length})`),
      h("p", { class: "meta" }, "Diese Projekte nimmt keine Suche wieder auf. Mit „Wieder zulassen“ darf die Suche sie erneut finden."),
      removed.length ? h("div", { class: "list" }, ...removed.map((b) => h("div", { class: "item" },
        h("strong", {}, b.title), h("span", { class: "meta" }, [country(b.country), b.city].filter(Boolean).join(" · ")),
        h("span", { class: "meta" }, `${b.by_name || "–"} · ${fmtDate(b.created)}${b.reason ? " · " + b.reason : ""}`),
        h("button", { onclick: (e) => act(e.currentTarget, async () => { await api(`/api/blocked/${b.id}`, { method: "DELETE" }); viewSources(); }, "Wieder zugelassen.") }, "Wieder zulassen"))))
        : h("p", { class: "empty" }, "Keine.")));
  }
  render(...parts);
  if (Object.values(runs.jobs).includes("läuft") || runs.runs.some((r) => !r.finished)) {
    pollTimer = setInterval(async () => {
      const fresh = await api("/api/runs");
      if (!Object.values(fresh.jobs).includes("läuft") && !fresh.runs.some((r) => !r.finished)) { clearInterval(pollTimer); viewSources(); }
    }, 8000);
  }
}

// Stock review: Claude checks existing projects against the Junckers scope; the owner decides.
async function reviewCard() {
  const data = await api("/api/review");
  const running = data.job === "läuft";
  const start = h("button", { class: "primary", disabled: running || !data.pending || !me.ai },
    running ? "Bestand wird geprüft …" : `Bestand jetzt prüfen (${data.pending} Projekte)`);
  start.addEventListener("click", () => act(start, async () => {
    await api("/api/review/run", { method: "POST" }); viewSources();
  }, "Die Bestandsprüfung läuft. Das dauert je nach Bestand einige Minuten."));
  const item = (p) => h("div", { class: "card review-item" },
    h("div", { class: "row between" }, h("a", { href: `#projekt/${p.id}` }, h("strong", {}, p.title)), segmentPill(p.segment)),
    h("div", { class: "meta" }, [country(p.country), p.city, p.stage].filter(Boolean).join(" · "),
      p.assignee ? ` · In Arbeit bei ${p.assignee}` : ""),
    p.review_note ? h("p", {}, p.review_note) : null,
    h("div", { class: "row" },
      h("button", { onclick: (e) => act(e.currentTarget, async () => { await api(`/api/review/${p.id}/keep`, { method: "POST" }); viewSources(); },
        "Projekt bleibt im Radar.") }, "Behalten"),
      h("button", { class: "danger", onclick: (e) => removeProject(e.currentTarget, p, viewSources) }, "Uninteressant – entfernen")));
  if (running) {
    clearInterval(reviewCard.timer);
    reviewCard.timer = setInterval(async () => {
      if (location.hash.slice(1).split("?")[0] !== "quellen") return clearInterval(reviewCard.timer);
      const fresh = await api("/api/review");
      if (fresh.job !== "läuft") {
        clearInterval(reviewCard.timer);
        if (fresh.job.startsWith("Fehler")) toast(fresh.job); else toast("Bestandsprüfung abgeschlossen.");
        viewSources();
      }
    }, 6000);
  }
  // Folded by default: the summary line shows the state, the list opens only on demand.
  const state = running ? h("span", { class: "pill warn" }, "Prüfung läuft …")
    : data.doubtful.length ? h("span", { class: "pill hot" }, `${data.doubtful.length} zweifelhaft`)
      : data.pending ? h("span", { class: "pill" }, `${data.pending} ungeprüft`) : h("span", { class: "pill ok" }, "Alle Projekte geprüft");
  const box = h("details", { class: "card review" },
    h("summary", {}, h("strong", {}, "Bestandsprüfung"), " ", state),
    h("p", { class: "meta" }, "Claude prüft die vorhandenen Projekte gegen die Junckers-Abgrenzung (Sport, Wohnungsbau, Gewerblich), setzt den Bereich und markiert Projekte, bei denen ein Holzboden zweifelhaft ist. Gelöscht wird nichts automatisch – du entscheidest unten. Neue Projekte werden schon beim Finden so bewertet."),
    !me.ai ? h("p", { class: "meta" }, "Die Prüfung startet, sobald der Claude-Schlüssel hinterlegt ist.") : null,
    data.pending || running ? h("div", { class: "row" }, start) : null,
    data.doubtful.length ? h("h3", {}, `Zweifelhafte Projekte (${data.doubtful.length})`) : null,
    data.doubtful.length ? h("div", {}, ...data.doubtful.map(item)) : null);
  try { box.open = sessionStorage.getItem("reviewOpen") === "1"; } catch { /* private mode */ }
  box.addEventListener("toggle", () => { try { sessionStorage.setItem("reviewOpen", box.open ? "1" : "0"); } catch { /* private mode */ } });
  return box;
}

// Learning: rules Claude derives from the team's decisions; applied to every future search.
async function learningCard() {
  const d = await api("/api/learning");
  const running = d.job === "läuft";
  const rules = d.rules || { prefer: [], avoid: [], search_terms: [], channel_notes: [] };
  const shown = (t) => (rules.display && rules.display[t]) || t;  // translated for the reader, struck by the original
  const total = d.signals.good + d.signals.bad;
  const active = d.manual.prefer.length + d.manual.avoid.length + rules.prefer.length + rules.avoid.length + rules.search_terms.length;
  const strike = (kind, text) => h("button", { class: "ghost small", title: tr("Regel streichen"), "aria-label": tr("Regel streichen"),
    onclick: (e) => act(e.currentTarget, async () => { await api("/api/learning/strike", { method: "POST", body: { kind, text } }); viewSources(); },
      "Regel gestrichen.") }, "×");
  const ruleList = (kind, learned, own) => !learned.length && !own.length ? h("p", { class: "empty" }, "Noch keine.") : h("ul", { class: "rules" },
    ...own.map((r) => h("li", {}, h("span", { class: "pill" }, "eigene"), " ", r, " ", strike(kind, r))),
    ...learned.map((r) => h("li", {}, h("span", { "data-raw": "" }, shown(r)), " ", strike(kind, r))));
  const start = h("button", { class: "primary", disabled: running || total < d.min_signals || !me.ai }, running ? "Lernt gerade …" : "Jetzt aus Entscheidungen lernen");
  start.addEventListener("click", () => act(start, async () => { await api("/api/learning/run", { method: "POST" }); viewSources(); },
    "JSCAN lernt aus den Entscheidungen des Teams."));
  const kind = h("select", { name: "kind" }, h("option", { value: "prefer" }, "Bevorzugen"), h("option", { value: "avoid" }, "Vermeiden"));
  const form = h("form", { class: "row" }, kind, h("input", { name: "text", required: true, minlength: 5, placeholder: "z. B. Hotelprojekte ab 100 Zimmern bevorzugen" }),
    h("button", {}, "Regel hinzufügen"));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = await act(form.querySelector("button"), () => api("/api/learning/rule", { method: "POST", body: formData(form) }), "Regel gespeichert.");
    if (r) viewSources();
  });
  if (running) {
    clearInterval(learningCard.timer);
    learningCard.timer = setInterval(async () => {
      if (location.hash.slice(1).split("?")[0] !== "quellen") return clearInterval(learningCard.timer);
      const fresh = await api("/api/learning");
      if (fresh.job !== "läuft") { clearInterval(learningCard.timer); toast(fresh.job.startsWith("Fehler") ? fresh.job : "Neue Regeln gelernt."); viewSources(); }
    }, 6000);
  }
  const state = running ? h("span", { class: "pill warn" }, "Lernt gerade …")
    : total < d.min_signals ? h("span", { class: "pill" }, `Noch zu wenig Entscheidungen (${total} von ${d.min_signals})`)
      : h("span", { class: "pill ok" }, `${active} Regeln aktiv`);
  const box = h("details", { class: "card review" },
    h("summary", {}, h("strong", {}, "Lernen"), " ", state),
    h("p", { class: "meta" }, "JSCAN lernt aus den Entscheidungen des Teams: Projekte im CRM, angeschrieben oder gewonnen sind gute Beispiele; als uninteressant entfernte (mit Grund) und verlorene sind schlechte. Daraus leitet Claude jeden Freitag Regeln ab, die Websuche, Alerts, Portale und Bestandsprüfung ab dann nutzen. Streichst du eine Regel, lernt JSCAN sie nicht wieder."),
    h("div", { class: "row" }, start, rules.updated ? h("span", { class: "meta" }, `Zuletzt gelernt: ${fmtDateTime(rules.updated)} · aus ${rules.good} guten und ${rules.bad} entfernten Projekten`) : null),
    rules.summary ? h("p", { "data-raw": "" }, shown(rules.summary)) : null,
    h("h3", {}, "Bevorzugen"), ruleList("prefer", rules.prefer, d.manual.prefer),
    h("h3", {}, "Vermeiden"), ruleList("avoid", rules.avoid, d.manual.avoid),
    rules.search_terms.length ? h("div", {}, h("h3", {}, "Zusätzliche Suchbegriffe"),
      h("div", { class: "row" }, ...rules.search_terms.map((t) => h("span", { class: `pill seg seg-${t.segment}` }, `${t.term} (${t.language})`, " ", strike("search_terms", t.term))))) : null,
    rules.channel_notes.length ? h("div", {}, h("h3", {}, "Hinweise zu Kanälen"), ruleList("channel_notes", rules.channel_notes, [])) : null,
    h("h3", {}, "Eigene Regel"), form,
    d.channels.length ? h("div", {}, h("h3", {}, "Kanäle: was bringt Treffer, was Rauschen"),
      h("div", { class: "scroll" }, h("table", {},
        h("tr", {}, h("th", {}, "Kanal"), h("th", {}, "Projekte"), h("th", {}, "bearbeitet"), h("th", {}, "entfernt"), h("th", {}, "Rauschen")),
        ...d.channels.map((c) => h("tr", {}, h("td", {}, tr(c.label)), h("td", {}, c.found), h("td", {}, c.worked), h("td", {}, c.removed),
          h("td", {}, h("span", { class: "pill" + (c.noise >= 50 ? " hot" : c.noise >= 25 ? " warn" : "") }, `${c.noise} %`))))))) : null);
  try { box.open = sessionStorage.getItem("learningOpen") === "1"; } catch { /* private mode */ }
  box.addEventListener("toggle", () => { try { sessionStorage.setItem("learningOpen", box.open ? "1" : "0"); } catch { /* private mode */ } });
  return box;
}

// After the server mailed an invitation or password link: a confirmation, with the link as fallback.
function sentCard(name, email, link, reset = false) {
  return h("div", { class: "card sent" },
    h("p", {}, h("span", { class: "pill ok" }, "✓ verschickt"), " ",
      reset ? `Der Link für ein neues Passwort ist an ${email} unterwegs.` : `Die Einladung ist an ${email} unterwegs.`),
    h("p", { class: "meta" }, `${name} bekommt eine gestaltete E-Mail mit dem persönlichen Link. Antworten landen bei dir.`),
    h("details", {}, h("summary", {}, "Link anzeigen (falls die Mail nicht ankommt)"), h("div", { class: "link-box" }, link),
      h("button", { onclick: (e) => act(e.currentTarget, () => navigator.clipboard.writeText(link), "Link kopiert.") }, "Link kopieren")));
}

// ---------- alerts (own tab) ----------

async function viewAlerts() {
  const [feeds, runs] = await Promise.all([api("/api/feeds"), api("/api/runs")]);
  const canEdit = !!me.alerts_admin;
  const parts = [h("h1", {}, "Alerts"),
    h("p", { class: "meta" }, "Alarme suchen jeden Abend nach neuen Meldungen – als Suchbegriff bei Google News oder als Feed aus Google Alerts, getrennt nach Regionen. Claude prüft jede Meldung gegen die Junckers-Abgrenzung; nur passende werden zu Projekten. Neue Alarme werden sofort einmal abgefragt; mit „Testen“ siehst du, wie viele Meldungen ein Alarm gerade liefert.")];
  const active = feeds.filter((f) => f.active);
  const totals = feeds.reduce((a, f) => ({ items: a.items + f.items, taken: a.taken + f.taken }), { items: 0, taken: 0 });
  parts.push(h("div", { class: "metrics" },
    h("div", {}, h("span", {}, "Aktive Alarme"), h("strong", {}, active.length)),
    h("div", {}, h("span", {}, "Meldungen"), h("strong", {}, totals.items)),
    h("div", {}, h("span", {}, "Zu Projekten übernommen"), h("strong", {}, totals.taken))));

  if (canEdit) {
    // one button for all alerts: fetch every active alert now and let Claude judge the new reports
    const running = runs.jobs.alerts === "läuft";
    const fetchBtn = h("button", { class: "primary", disabled: running || !active.length },
      running ? "Alle Alerts laufen gerade …" : `${tr("Alle Alerts jetzt auslösen")} (${active.length})`);
    fetchBtn.addEventListener("click", () => {
      if (!window.confirm(tr("Alle aktiven Alerts jetzt abrufen? Claude prüft danach jede neue Meldung, das kostet ein paar Cent je 15 Meldungen."))) return;
      act(fetchBtn, async () => { await api("/api/alerts/run", { method: "POST" }); viewAlerts(); }, "Alle Alerts werden abgerufen und geprüft.");
    });
    const lastRun = runs.runs.find((r) => r.kind === "alerts");
    parts.push(h("div", { class: "card" },
      h("div", { class: "row" }, fetchBtn,
        lastRun ? h("span", { class: "meta" }, running ? `${tr("Läuft seit")} ${fmtDateTime(lastRun.started)}`
          : `${tr("Zuletzt")} ${fmtDateTime(lastRun.finished || lastRun.started)}: ${lastRun.found} ${tr("passende Meldungen")}, ${lastRun.created} ${tr("neue Projekte")}`
            + (lastRun.error ? ` · ${lastRun.error}` : "")) : h("span", { class: "meta" }, "Noch kein Lauf.")),
      h("p", { class: "meta" }, "Ruft alle aktiven Alerts aller Regionen sofort ab, statt bis zum Abendlauf um 20 Uhr zu warten. Neue Meldungen prüft Claude gleich danach; passende werden zu Projekten im Radar.")));
    const myRegions = me.role === "inhaber" ? REGION_KEYS : REGION_KEYS.filter((k) => (me.regions || []).includes(k));
    const region = h("select", { name: "region" }, ...myRegions.map((k) => h("option", { value: k }, regionName(k))));
    const market = h("select", { name: "market" });
    const fillMarkets = () => {
      const codes = ALERT_MARKETS.filter((c) => (meta.groups[REGION_GROUP[region.value]] || []).includes(c.split("-")[0]));
      market.replaceChildren(h("option", { value: "alle" }, "Alle Länder der Region"), ...codes.map((c) => h("option", { value: c }, marketLabel(c))));
    };
    region.addEventListener("change", fillMarkets);
    fillMarkets();
    const form = h("form", { class: "stack" },
      h("label", {}, "Alarme, je Zeile einer",
        h("textarea", { name: "lines", required: true, rows: 6,
          placeholder: "z. B.\nAusschreibung Sporthalle\nNeubau Dreifeldhalle\nWohnquartier Parkett Baubeginn\nHotel Neubau Parkett\nhttps://www.google.de/alerts/feeds/…" })),
      h("div", { class: "row" }, h("label", {}, "Region", region), h("label", {}, "Land für Suchbegriffe", market)),
      h("p", { class: "meta" }, "Platzhalter wie [Stadt] oder [Bundesland] lässt JSCAN weg – ein Alarm sucht ohnehin im ganzen Land. Bestehende Google Alerts übernimmst du, indem du dort bei „Zustellung an“ den Punkt „RSS-Feed“ wählst und die Feed-Adresse hier einfügst."),
      h("p", { class: "meta" }, "Tipp: Ein Suchbegriff findet nur Meldungen, die alle Wörter enthalten, und nur auf Nachrichtenseiten. Kurze Begriffe finden mehr. Mit OR verbindest du Varianten, z. B. „Neubau Sporthalle OR Turnhalle OR Dreifeldhalle“. Seiten von Gemeinden und Ämtern erreichen die RSS-Feeds aus Google Alerts besser."),
      h("div", { class: "row" }, h("button", { class: "primary" }, "Alarme anlegen")));
    const result = h("div");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const r = await act(form.querySelector("button"), () => api("/api/feeds/bulk", { method: "POST", body: formData(form) }));
      if (!r) return;
      sessionStorage.setItem("alertResult", JSON.stringify(r));
      viewAlerts();
    });
    const last = JSON.parse(sessionStorage.getItem("alertResult") || "null");
    if (last) {
      sessionStorage.removeItem("alertResult");
      result.replaceChildren(h("div", { class: "card ai-out" }, h("p", {}, `${last.added.length} Alarme angelegt.`),
        last.skipped.length ? h("p", { class: "meta" }, "Nicht angelegt: ", last.skipped.join(" · ")) : null,
        last.added.length ? h("p", { class: "meta" }, "Sie werden gleich zum ersten Mal abgefragt.") : null));
    }
    parts.push(h("details", { class: "card review", open: !feeds.length || !!last },
      h("summary", {}, h("strong", {}, "Alarme anlegen")), result, form));
  }

  const rate = (f) => (f.items ? Math.round((100 * f.taken) / f.items) : 0);
  const row = (f) => h("tr", { class: f.active ? null : "paused" },
    h("td", {}, f.label, h("div", { class: "meta" }, f.query ? `Suchbegriff · ${marketLabel(f.market)}` : "Google-Alerts-Feed",
      f.active ? "" : " · pausiert", f.created_by_name ? ` · ${f.created_by_name}` : ""), f.last_error ? h("div", { class: "meta" }, f.last_error) : null),
    h("td", {}, f.items), h("td", {}, f.taken),
    h("td", {}, f.items ? h("span", { class: "pill" + (rate(f) >= 20 ? " ok" : rate(f) === 0 && f.items >= 20 ? " hot" : "") }, `${rate(f)} %`) : "–"),
    h("td", {}, fmtDateTime(f.last_polled)),
    h("td", {}, canEdit ? h("div", { class: "row" },
      !f.query ? regionSelect(f) : null,
      h("button", { onclick: (e) => act(e.currentTarget, async () => {
        const r = await api(`/api/feeds/${f.id}/test`, { method: "POST" });
        toast(r.error ? r.error : `${tr("Liefert gerade")} ${r.items} ${tr("Meldungen")}, ${r.new} ${tr("davon neu")}.`);
        viewAlerts();
      }) }, "Testen"),
      h("button", { onclick: (e) => act(e.currentTarget, async () => { await api(`/api/feeds/${f.id}`, { method: "PATCH", body: { active: !f.active } }); viewAlerts(); },
        f.active ? "Alarm pausiert." : "Alarm läuft wieder.") }, f.active ? "Pausieren" : "Fortsetzen"),
      h("button", { class: "danger", onclick: (e) => { if (confirm("Alarm entfernen?")) act(e.currentTarget, async () => { await api(`/api/feeds/${f.id}`, { method: "DELETE" }); viewAlerts(); }); } }, "Entfernen")) : ""));
  // Google Alerts feeds have no country: the region is chosen here
  const regionSelect = (f) => {
    const sel = h("select", { "aria-label": "Region" }, ...REGION_KEYS.map((k) => h("option", { value: k, selected: k === f.region }, regionName(k))));
    sel.addEventListener("change", () => act(sel, async () => { await api(`/api/feeds/${f.id}`, { method: "PATCH", body: { region: sel.value } }); viewAlerts(); },
      "Region gespeichert."));
    return sel;
  };
  const table = (rows) => h("div", { class: "scroll" }, h("table", {},
    h("tr", {}, h("th", {}, "Alarm"), h("th", {}, "Meldungen"), h("th", {}, "übernommen"), h("th", {}, "Ausbeute"), h("th", {}, "zuletzt"), h("th", {}, "")),
    ...rows.map(row)));
  // told apart only by region; the most productive alarms first
  const regionOf = (f) => f.region || "";
  for (const key of [...REGION_KEYS, ""]) {
    const rows = feeds.filter((f) => regionOf(f) === key).sort((a, b) => b.taken - a.taken || rate(b) - rate(a) || a.label.localeCompare(b.label));
    if (!rows.length) continue;
    parts.push(h("h2", {}, key ? regionName(key) : "Ohne Region", h("span", { class: "meta" }, ` · ${rows.length}`)), table(rows));
  }
  if (!feeds.length) parts.push(h("p", { class: "empty" }, canEdit ? "Noch keine Alarme – leg oben die ersten an." : "Noch keine Alarme."));
  render(...parts);
  if (runs.jobs["alerts-sortieren"] === "läuft" || runs.jobs.alerts === "läuft") {
    pollTimer = setInterval(async () => {
      const fresh = await api("/api/runs");
      if (fresh.jobs["alerts-sortieren"] !== "läuft" && fresh.jobs.alerts !== "läuft") { clearInterval(pollTimer); viewAlerts(); }
    }, 6000);
  }
}

// ---------- team ----------
const REGION_KEYS = ["dach", "latam", "saudi", "nigeria"];
const ALERT_MARKETS = ["DE", "AT", "CH", "BR", "MX", "CO", "CL", "AR", "PE", "SA", "SA-en", "NG"];
const REGION_GROUP = { dach: "DACH", latam: "Zentralamerika, Karibik & Südamerika", saudi: "Saudi-Arabien", nigeria: "Nigeria" };
// a market is a country, or a country in one of its languages (Saudi Arabia: Arabic and English press)
const MARKET_LANG = { SA: "Arabisch", "SA-en": "Englisch" };
const marketLabel = (m) => country(m.split("-")[0]) + (MARKET_LANG[m] ? ` (${tr(MARKET_LANG[m])})` : "");
const RESET_MAIL = {
  de: ["Neues Passwort für {area}", "Hallo {name},\n\nüber diesen persönlichen Link legst du ein neues Passwort für {area} fest (gültig 24 Stunden):\n\n{link}\n\nViele Grüße\n{me}"],
  en: ["New password for {area}", "Hello {name},\n\nuse this personal link to set a new password for {area} (valid for 24 hours):\n\n{link}\n\nBest regards\n{me}"],
  da: ["Ny adgangskode til {area}", "Hej {name},\n\nbrug dette personlige link til at vælge en ny adgangskode til {area} (gyldigt i 24 timer):\n\n{link}\n\nVenlig hilsen\n{me}"],
};
const INVITE_MAIL = {
  de: ["Deine Einladung zu {area}", "Hallo {name},\n\nhiermit lade ich dich zu {area} ein. Über diesen persönlichen Link legst du dein Passwort fest (gültig 72 Stunden):\n\n{link}\n\nViele Grüße\n{me}"],
  en: ["Your invitation to {area}", "Hello {name},\n\nI am inviting you to {area}. Use this personal link to set your password (valid for 72 hours):\n\n{link}\n\nBest regards\n{me}"],
  da: ["Din invitation til {area}", "Hej {name},\n\nhermed inviterer jeg dig til {area}. Brug dette personlige link til at vælge din adgangskode (gyldigt i 72 timer):\n\n{link}\n\nVenlig hilsen\n{me}"],
};

function regionChecks(selected, onChange) {
  return h("div", { class: "row checks" }, ...REGION_KEYS.map((key) => {
    const box = h("input", { type: "checkbox", value: key, checked: selected.includes(key) });
    if (onChange) box.addEventListener("change", () => onChange(box));
    return h("label", { class: "check" }, box, regionName(key));
  }));
}
const checkedRegions = (el) => [...el.querySelectorAll("input[type=checkbox][value]")].filter((b) => b.checked).map((b) => b.value);

async function viewTeam(invite) {
  const users = await api("/api/users");
  me.pending = users.filter((u) => !u.approved).length;
  buildNav();
  const reload = () => viewTeam();
  const linkBox = h("div");
  const showLink = ({ link, name, email, role, language, sent }, reset = false) => {
    if (sent) return linkBox.replaceChildren(sentCard(name, email, link, reset));
    const area = role === "kunde" ? "COURT-MEMBER" : "JSCAN";
    const texts = reset ? RESET_MAIL : INVITE_MAIL;
    const [subjectT, bodyT] = texts[language] || texts.de;
    const fill = (t) => t.replace("{area}", area).replace("{name}", name).replace("{link}", link).replace("{me}", me.name);
    const mail = h("button", { class: "primary" }, reset ? "Link in Outlook / E-Mail-App öffnen" : "Einladung in Outlook / E-Mail-App öffnen");
    mail.addEventListener("click", () => act(mail, () => openInMail(email, fill(subjectT), fill(bodyT))));
    linkBox.replaceChildren(h("div", { class: "card" },
      h("p", {}, reset ? `Link für ein neues Passwort für ${name} (24 Stunden gültig). Der Link ist persönlich – nur an diese Person senden:`
        : `Einladungslink für ${name} (72 Stunden gültig). Der Link ist persönlich – nur an diese Person senden:`),
      h("div", { class: "link-box" }, link),
      h("div", { class: "row" }, mail, h("button", { onclick: (e) => act(e.currentTarget, () => navigator.clipboard.writeText(link), "Link kopiert.") }, "Link kopieren"))));
  };

  // pending registrations: confirm region and decide about the assistant, then approve
  const pending = users.filter((u) => !u.approved);
  const pendingBox = pending.length ? h("div", { class: "card" }, h("h2", {}, `Offene Registrierungen (${pending.length})`),
    !me.mail ? h("p", { class: "notice" }, "Der Server-Mailversand ist nicht eingerichtet: Freigabe-Anfragen und Bestätigungen werden erst verschickt, wenn SMTP in der .env eingetragen ist.") : null,
    ...pending.map((u) => {
      const regions = regionChecks(u.regions.split(","));
      const assistant = h("input", { type: "checkbox" });
      const buddy = h("input", { type: "checkbox" });
      const alertsRight = h("input", { type: "checkbox" });
      const linkedinRight = h("input", { type: "checkbox" });
      return h("div", { class: "pending" },
        h("p", {}, h("strong", {}, u.name), " · ", u.email, h("span", { class: "meta" }, ` · ${LANGUAGE_NAMES[u.language] || u.language} · ${fmtDateTime(u.created)}`)),
        regions, h("label", { class: "check" }, assistant, "Persönlichen Assistenten freischalten"),
        h("label", { class: "check" }, buddy, "Als Court Buddy freischalten"),
        h("label", { class: "check" }, alertsRight, "Alerts verwalten (sieht Websuche, legt Alerts an)"),
        h("label", { class: "check" }, linkedinRight, "LinkedIn-Bereich freischalten"),
        h("div", { class: "row" },
          h("button", { class: "primary", onclick: (e) => act(e.currentTarget, async () => {
            await api(`/api/users/${u.id}/approve`, { method: "POST", body: { regions: checkedRegions(regions), assistant: assistant.checked, court_buddy: buddy.checked, alerts_admin: alertsRight.checked, linkedin: linkedinRight.checked } }); reload();
          }, `${u.name} ist freigegeben.`) }, "Freigeben"),
          h("button", { class: "danger", onclick: (e) => { if (confirm(`Registrierung von ${u.name} ablehnen und löschen?`)) act(e.currentTarget, async () => { await api(`/api/users/${u.id}/reject`, { method: "POST" }); reload(); }); } }, "Ablehnen")));
    })) : null;

  const rows = users.filter((u) => u.approved).map((u) => {
    const owner = u.role === "inhaber";
    const regions = owner ? h("span", {}, "Alle Regionen") : regionChecks(u.regions.split(","), (box) => act(box, async () => {
      await api(`/api/users/${u.id}`, { method: "PATCH", body: { regions: checkedRegions(regions) } });
    }, "Regionen gespeichert.").then((r) => { if (r === undefined) box.checked = !box.checked; }));
    let assistant = h("span", {}, owner ? "ja" : "–");
    if (u.role === "kollege") {
      const box = h("input", { type: "checkbox", checked: !!u.assistant });
      box.addEventListener("change", () => act(box, () => api(`/api/users/${u.id}`, { method: "PATCH", body: { assistant: box.checked } }),
        box.checked ? "Assistent freigeschaltet." : "Assistent entzogen. Die Projekte bleiben im CRM der Person."));
      assistant = h("label", { class: "check" }, box, "Assistent");
    }
    let buddy = h("span", {}, owner ? "ja" : "–");
    if (u.role === "kollege") {
      const box = h("input", { type: "checkbox", checked: !!u.court_buddy });
      box.addEventListener("change", () => act(box, () => api(`/api/users/${u.id}`, { method: "PATCH", body: { court_buddy: box.checked } }),
        box.checked ? "Als Court Buddy freigeschaltet." : "Court Buddy entzogen. Die Court Member der Person liegen jetzt bei dir."));
      buddy = h("label", { class: "check" }, box, "Court Buddy");
    }
    let alertsCell = h("span", {}, owner ? "ja" : "–");
    if (u.role === "kollege") {
      const box = h("input", { type: "checkbox", checked: !!u.alerts_admin });
      box.addEventListener("change", () => act(box, () => api(`/api/users/${u.id}`, { method: "PATCH", body: { alerts_admin: box.checked } }),
        box.checked ? "Darf jetzt Alerts verwalten." : "Recht „Alerts verwalten“ entzogen."));
      alertsCell = h("label", { class: "check" }, box, "Alerts");
    }
    let linkedinCell = h("span", {}, owner ? "ja" : "–");
    if (u.role === "kollege") {
      const box = h("input", { type: "checkbox", checked: !!u.linkedin });
      box.addEventListener("change", () => act(box, () => api(`/api/users/${u.id}`, { method: "PATCH", body: { linkedin: box.checked } }),
        box.checked ? "LinkedIn-Bereich freigeschaltet." : "LinkedIn-Bereich entzogen."));
      linkedinCell = h("label", { class: "check" }, box, "LinkedIn");
    }
    if (u.role === "kunde") return null;  // Court Members are managed under COURT-MEMBER
    return h("tr", {}, h("td", {}, u.name, h("div", { class: "meta" }, u.email)), h("td", {}, ROLE_LABEL[u.role] || u.role),
      h("td", {}, regions), h("td", {}, assistant), h("td", {}, buddy), h("td", {}, linkedinCell), h("td", {}, alertsCell),
      h("td", {}, !u.active ? "gesperrt" : u.activated ? "aktiv" : u.invite_open ? "eingeladen" : "Einladung abgelaufen"),
      h("td", {}, owner ? "" : h("div", { class: "row" },
        !u.activated ? h("button", { onclick: (e) => act(e.currentTarget, async () => showLink({ ...u, ...(await api(`/api/users/${u.id}/invite`, { method: "POST" })) })) }, "Einladung erneut senden")
          : h("button", { onclick: (e) => act(e.currentTarget, async () => showLink({ ...u, ...(await api(`/api/users/${u.id}/invite?reset=1`, { method: "POST" })) }, true)) }, "Passwort-Link senden"),
        h("button", { class: u.active ? "danger" : "", onclick: (e) => {
          if (u.active && !window.confirm(`${u.name}: ${tr("Zugang sperren? Die Person wird sofort abgemeldet. Entsperren ist jederzeit möglich.")}`)) return;
          act(e.currentTarget, async () => { await api(`/api/users/${u.id}/active`, { method: "POST", body: { active: !u.active } }); reload(); },
            u.active ? "Zugang gesperrt." : "Zugang wieder freigegeben.");
        } }, u.active ? "Sperren" : "Entsperren"),
        h("button", { class: "ghost", onclick: (e) => confirmByName(u.name, "Konto endgültig löschen? Die Projekte aus dem CRM der Person werden wieder frei, Notizen bleiben erhalten.",
          (name) => act(e.currentTarget, async () => { await api(`/api/users/${u.id}`, { method: "DELETE", body: { name } }); reload(); }, "Konto gelöscht.")) }, "Löschen"))));
  });

  const inviteRegions = regionChecks(["dach"]);
  const inviteAssistant = h("input", { type: "checkbox" });
  const inviteBuddy = h("input", { type: "checkbox" });
  const inviteAlerts = h("input", { type: "checkbox" });
  const inviteLinkedin = h("input", { type: "checkbox" });
  const form = h("form", { class: "stack" },
    h("label", {}, "Name", h("input", { name: "name", required: true })),
    h("label", {}, "E-Mail", h("input", { name: "email", type: "email", required: true })),
    h("input", { type: "hidden", name: "role", value: "kollege" }),
    h("p", { class: "meta" }, "Kunden (Court Member) lädst du unter COURT-MEMBER ein – dort bekommen sie gleich ihren Court Buddy."),
    h("label", {}, "Sprache", h("select", { name: "language" }, ...Object.entries(LANGUAGE_NAMES).map(([c, n]) => h("option", { value: c, selected: c === LANG }, n)))),
    h("div", {}, h("p", { class: "meta" }, "Region"), inviteRegions),
    h("label", { class: "check" }, inviteAssistant, "Persönlichen Assistenten freischalten"),
    h("label", { class: "check" }, inviteBuddy, "Als Court Buddy freischalten"),
    h("label", { class: "check" }, inviteAlerts, "Alerts verwalten (sieht Websuche, legt Alerts an)"),
    h("label", { class: "check" }, inviteLinkedin, "LinkedIn-Bereich freischalten"),
    h("div", { class: "row" }, h("button", { class: "primary" }, "Einladen")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const values = { ...formData(form), regions: checkedRegions(inviteRegions), assistant: inviteAssistant.checked, court_buddy: inviteBuddy.checked, alerts_admin: inviteAlerts.checked, linkedin: inviteLinkedin.checked };
    const r = await act(form.querySelector("button.primary"), () => api("/api/users", { method: "POST", body: values }));
    if (r) await viewTeam({ ...values, ...r });
  });

  render(h("h1", {}, "Team"), pendingBox, linkBox,
    h("p", { class: "meta" }, "Rechte gibst und entziehst du direkt mit den Haken – die Änderung gilt sofort. „Sperren“ beendet den Zugang sofort und lässt sich rückgängig machen. „Löschen“ entfernt das Konto endgültig; Projekte aus dem CRM der Person werden wieder frei."),
    h("div", { class: "scroll" }, h("table", {},
      h("tr", {}, h("th", {}, "Name"), h("th", {}, "Rolle"), h("th", {}, "Region"), h("th", {}, "Assistent"), h("th", {}, "Court Buddy"), h("th", {}, "LinkedIn"), h("th", {}, "Alerts"), h("th", {}, "Status"), h("th", {}, "")),
      ...rows)),
    h("h2", {}, "Neue Person einladen"), h("div", { class: "card" }, form));
  if (invite && invite.link) showLink(invite);
}

// Monday mail: on/off and which segments (Sport, Wohnungsbau, Gewerblich) it covers.
function weeklyMailSettings() {
  const on = me.weekly_mail !== 0 && me.weekly_mail !== false;
  const chosen = (me.mail_segments || "").split(",").filter(Boolean);
  const box = h("input", { type: "checkbox", checked: on });
  const segs = Object.entries(meta.segments).map(([k, l]) => {
    const b = h("input", { type: "checkbox", value: k, checked: !chosen.length || chosen.includes(k), disabled: !on });
    b.addEventListener("change", () => {
      const picked = segs.filter((x) => x.firstChild.checked).map((x) => x.firstChild.value);
      act(b, async () => { await api("/api/me/weekly-mail", { method: "PUT", body: { segments: picked } }); me.mail_segments = picked.join(","); },
        "Bereiche der Projektmail gespeichert.").then((r) => { if (r === undefined && !picked.length) b.checked = true; });
    });
    return h("label", { class: "check" }, b, l);
  });
  box.addEventListener("change", () => act(box, async () => {
    await api("/api/me/weekly-mail", { method: "PUT", body: { weekly_mail: box.checked } });
    me.weekly_mail = box.checked; segs.forEach((x) => { x.firstChild.disabled = !box.checked; });
  }, box.checked ? "Du bekommst die Projektmail." : "Projektmail abbestellt."));
  return h("div", { class: "stack" },
    h("label", { class: "check" }, box, "Morgens eine E-Mail, wenn es in meinen Regionen neue Projekte gibt"),
    h("div", {}, h("p", { class: "meta" }, "Diese Bereiche sollen drin sein:"), h("div", { class: "row checks" }, ...segs)),
    h("p", { class: "meta" }, "Dazu kommen deine fälligen Nachfass-Termine und offenen Mail-Entwürfe aus „Mein CRM“."));
}

// ---------- settings ----------
async function viewSettings() {
  const isOwner = me.role === "inhaber";
  const parts = [h("h1", {}, "Mein Konto")];

  const language = h("select", {}, ...Object.entries(LANGUAGE_NAMES).map(([c, n]) => h("option", { value: c, selected: c === LANG }, n)));
  language.addEventListener("change", () => setLanguage(language.value));
  parts.push(h("div", { class: "card" }, h("h2", {}, "Dein Konto"),
    h("dl", {}, h("dt", {}, "Name"), h("dd", {}, me.name), h("dt", {}, "E-Mail"), h("dd", {}, me.email),
      ...(me.role === "kunde" ? [] : [
        h("dt", {}, "Region"), h("dd", {}, isOwner ? "Alle Regionen" : me.regions.map(regionName).join(", ")),
        h("dt", {}, "Persönlicher Assistent"), h("dd", {}, me.assistant ? "freigeschaltet" : "nicht freigeschaltet – entscheidet der Inhaber"),
        h("dt", {}, "Court Buddy"), h("dd", {}, me.court_buddy ? "ja" : "nein – entscheidet der Inhaber"),
        h("dt", {}, "LinkedIn-Bereich"), h("dd", {}, me.linkedin ? "freigeschaltet" : "nicht freigeschaltet – entscheidet der Inhaber")])),
    h("label", {}, "Sprache", language),
    me.role !== "kunde" ? weeklyMailSettings() : null));

  const pwForm = h("form", { class: "stack" },
    h("label", {}, "Aktuelles Passwort", h("input", { name: "current", type: "password", autocomplete: "current-password", required: true })),
    h("label", {}, "Neues Passwort (mindestens 12 Zeichen)", h("input", { name: "new", type: "password", minlength: 12, autocomplete: "new-password", required: true })),
    h("div", { class: "row" }, h("button", { class: "primary" }, "Passwort ändern")));
  pwForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    await act(pwForm.querySelector("button"), async () => { await api("/api/me/password", { method: "PUT", body: formData(pwForm) }); pwForm.reset(); }, "Passwort geändert.");
  });
  parts.push(h("div", { class: "card" }, h("h2", {}, "Passwort ändern"), pwForm));

  if (me.role !== "kunde") {
    const profile = await api("/api/profile");
    const fields = [["name", "Dein Name"], ["position", "Position"], ["company", "Firma"], ["email", "E-Mail"], ["phone", "Telefon"]];
    const profileForm = h("form", { class: "stack" },
      ...fields.map(([k, label]) => h("label", {}, label, h("input", { name: k, value: profile[k] || "" }))),
      h("label", {}, "Angebot und Stärken (Grundlage für Mails und Strategie)", Object.assign(h("textarea", { name: "offer" }), { value: profile.offer || "" })),
      h("label", {}, "Signatur", Object.assign(h("textarea", { name: "signature" }), { value: profile.signature || "" })),
      h("div", { class: "row" }, h("button", { class: "primary" }, "Profil speichern")));
    profileForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      await act(profileForm.querySelector("button"), () => api("/api/profile", { method: "PUT", body: formData(profileForm) }), "Profil gespeichert.");
    });
    parts.push(h("div", { class: "card" }, h("h2", {}, "Absenderprofil für deine E-Mails"),
      h("p", { class: "meta" }, "Damit unterschreibt JSCAN die Erstkontakt-Mails, die es für dich schreibt."), profileForm));
  }
  if (me.role !== "kunde") parts.push(h("div", { class: "card" }, h("h2", {}, "E-Mails"),
    h("p", { class: "meta" }, "Mails an Projektkontakte (Erstkontakt, Nachfassen) öffnen sich in Outlook bzw. dem Mailprogramm, das in deinem Browser als Standard eingerichtet ist. Dort wählst du den Absender und sendest. Einladungen, Passwort-Links und die Projektmail verschickt JSCAN selbst."),
    isOwner ? h("dl", {},
      h("dt", {}, "Systemmails (Freigaben, Passwort-Links, Projektmail)"), h("dd", {}, me.mainMail || "nicht eingerichtet"),
      h("dt", {}, "Systemmails im COURT-MEMBER-Bereich"), h("dd", {}, me.courtMail || "nicht eingerichtet – COURT_SMTP_… in der .env eintragen"))
      : null));
  if (!isOwner) return render(...parts);

  const keyForm = h("form", { class: "stack" },
    h("label", {}, "Anthropic-API-Schlüssel", h("input", { name: "key", type: "password", autocomplete: "off", placeholder: me.ai ? "hinterlegt – zum Ändern neu eingeben" : "sk-ant-…", required: true })),
    h("div", { class: "row" }, h("button", { class: "primary" }, "Schlüssel speichern")));
  keyForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    await act(keyForm.querySelector("button"), async () => { await api("/api/ai-key", { method: "PUT", body: formData(keyForm) }); me.ai = true; keyForm.reset(); }, "Schlüssel gespeichert.");
  });
  parts.push(h("div", { class: "card" }, h("h2", {}, "Claude"), h("p", { class: "meta" }, "Den Schlüssel erstellst du unter console.anthropic.com → API Keys. Er wird nur auf dem Server gespeichert."), keyForm));
  const usage = await api("/api/usage");
  const num = (n) => n.toLocaleString(LOCALE[LANG]);
  parts.push(h("h2", {}, "KI-Kosten (Schätzung nach Listenpreis)"),
    usage.length ? h("div", { class: "scroll" }, h("table", {},
      h("tr", {}, h("th", {}, "Monat"), h("th", {}, "Zweck"), h("th", {}, "Anfragen"), h("th", {}, "Websuchen"), h("th", {}, "Tokens ein/aus"), h("th", {}, "≈ USD")),
      ...usage.map((u) => h("tr", {}, h("td", {}, u.month), h("td", {}, u.purpose), h("td", {}, u.requests), h("td", {}, u.searches),
        h("td", {}, `${num(u.input)} / ${num(u.output)}`), h("td", {}, u.usd.toLocaleString(LOCALE[LANG], { minimumFractionDigits: 2 })))))) :
      h("p", { class: "empty" }, "Noch keine KI-Anfragen."));
  render(...parts);
}

// ---------- court (next phase) ----------

// "Back to top": appears bottom right as soon as the page is scrolled down a bit.
function backToTop() {
  const button = h("button", { type: "button", id: "to-top", class: "to-top", "aria-label": "Nach oben", title: "Nach oben", hidden: true },
    h("span", { "aria-hidden": "true" }, "↑"), h("span", { class: "to-top-label" }, "Nach oben"));
  button.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  const update = () => { button.hidden = window.scrollY < 400; };
  window.addEventListener("scroll", update, { passive: true });
  document.body.append(button);
  update();
}

document.addEventListener("DOMContentLoaded", () => {  // after linkedin.js has loaded
  backToTop();
  document.getElementById("lang-slot").replaceChildren(languagePicker());
  route();
});
