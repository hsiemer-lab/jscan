export function updateAvatar(available) {
  const image = document.getElementById('linkedin-avatar');
  if (!image) return;
  const url = '/api/editorial/linkedin-avatar?' + Date.now();
  if (!available) {
    image.onload = image.onerror = null;
    image.hidden = true;
    image.removeAttribute('src');
    return;
  }
  image.onload = () => { image.hidden = false; };
  image.onerror = () => { image.hidden = true; };
  image.src = url;
}

export function translate(translations, language, source, values = {}) {
  if (typeof source !== 'string') return source;
  const translated = Object.hasOwn(translations, source) ? translations[source][language] || source : source;
  return translated.replace(/\{(\w+)\}/g, (match, key) => Object.hasOwn(values, key) ? values[key] : match);
}

const draftVariants = {
  first: [
    ["Sportboden für „{project}“", "bei „{project}“{place} interessiert mich, welche Nutzungen die Halle im Alltag abdecken soll. Schulsport, Vereinstraining und Veranstaltungen stellen unterschiedliche Anforderungen an den Boden.", "Ich arbeite bei Junckers und kann Ihnen für die geplante Nutzung ein paar Fragen und Eckpunkte zur Bodenauswahl zusammenstellen. Was steht bei Ihnen dabei im Vordergrund?"],
    ["Eine Frage zur Bodenauslegung bei „{project}“", "ist bei „{project}“{place} schon klar, wie viel Aufbauhöhe für den Sportboden zur Verfügung steht? Das kann früh darüber entscheiden, welche Systeme überhaupt infrage kommen.", "Bei Junckers kann ich Ihnen zeigen, welche technischen Angaben für einen ersten Vergleich hilfreich sind. Passt Ihnen ein kurzer Austausch dazu?"],
    ["Hallenbetrieb und Bodenaufbau bei „{project}“", "wie soll der Sportboden bei „{project}“{place} im laufenden Betrieb funktionieren? Gerade wenn verschiedene Gruppen die Halle nutzen, lohnt es sich, Pflege und Belastung früh mitzudenken.", "Ich unterstütze bei Junckers Projektteams bei der Auswahl von Sportböden. Welche Anforderungen aus dem späteren Betrieb sollten wir bei einem ersten Gespräch berücksichtigen?"]
  ],
  follow: [
    ["Ist der Sportboden bei „{project}“ schon Thema?", "ich wollte bei „{project}“{place} noch einmal nachfragen. Ist die Nutzung der Halle schon konkret genug, um über die Anforderungen an den Sportboden zu sprechen?", "Wenn die Planung inzwischen so weit ist, können wir die offenen Fragen gern in einem kurzen Gespräch durchgehen."],
    ["Nachfrage zum Bodenaufbau bei „{project}“", "ich greife meine Nachricht zu „{project}“{place} noch einmal auf. Falls der Bodenaufbau gerade geprüft wird, wäre die verfügbare Aufbauhöhe ein guter Ausgangspunkt für einen kurzen Austausch.", "Falls es für Sie passt, schicke ich Ihnen gern die wichtigsten Angaben, die Sie für einen ersten Vergleich der Aufbauten brauchen."],
    ["Wer betreut den Sportboden bei „{project}“?", "ich melde mich noch einmal zur Sportbodenplanung für „{project}“{place}. Mich würde interessieren, wann der Boden im Projekt konkret besprochen wird.", "Liegt das Thema bei Ihnen oder bei einem anderen Mitglied des Projektteams? Über einen kurzen Hinweis freue ich mich."]
  ],
};
const draftPositions = new Map();

function draftPosition(key) {
  try { return Number(localStorage.getItem(key)) || 0; }
  catch { return draftPositions.get(key) || 0; }
}

function advanceDraft(key, position) {
  try { localStorage.setItem(key, String(position)); }
  catch { draftPositions.set(key, position); }
}

export function bindDraft(link, project, follow, id, language, translations, personalized = false) {
  const address = project.email;
  const t = (source, values) => translate(translations, language, source, values);
  const name = (project.kontakt || '').replace(/\s+/g, ' ').trim();
  const city = (project.ort || '').replace(/\s+/g, ' ').trim();
  const values = {
    name, city,
    project: (project.titel || id).replace(/\s+/g, ' ').trim(),
    place: city ? t(' in {city}', {city}) : '',
  };
  const kind = follow ? 'follow' : 'first';
  const key = 'hallenradar-draft-position-' + language + '-' + kind;
  const variants = draftVariants[kind];

  function update() {
    const position = draftPosition(key);
    const [subject, opening, ending] = variants[position % variants.length];
    const alternate = position % 2 !== 0;
    const greeting = name
      ? t(alternate ? 'Hallo {name},' : 'Guten Tag {name},', values)
      : t(alternate ? 'Hallo liebes Projektteam,' : 'Guten Tag an das Projektteam,');
    const signoff = t(alternate ? 'Beste Grüße' : 'Viele Grüße');
    const body = [greeting, t(opening, values), t(ending, values), signoff].join('\r\n\r\n');
    link.href = 'mailto:' + encodeURIComponent(address).replace('%40', '@') +
      '?subject=' + encodeURIComponent(t(subject, values)) + '&body=' + encodeURIComponent(body);
  }

  update();
  let prepared = false;
  link.addEventListener('click', async event => {
    if (prepared) return;
    update();
    advanceDraft(key, (draftPosition(key) + 1) % 6);
    if (!personalized) return;
    event.preventDefault();
    if (link.getAttribute('aria-busy') === 'true') return;
    link.setAttribute('aria-busy', 'true');
    link.textContent = t('Entwurf wird erstellt …');
    try {
      const response = await fetch('/api/editorial/email-draft', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({language, text: JSON.stringify({
          purpose: follow ? 'Follow-up' : 'First contact', project: values.project, city, contact: name,
          phase: project.phase, nextStep: project.naechster_schritt,
        })}),
      });
      if (!response.ok) throw new Error();
      const result = await response.json();
      const lines = result.text.trim().split(/\r?\n/);
      const subject = lines.shift().replace(/^(Subject|Betreff|Emne):\s*/i, '');
      const body = lines.join('\n').trim();
      if (!subject || !body) throw new Error();
      link.href = 'mailto:' + encodeURIComponent(address).replace('%40', '@') +
        '?subject=' + encodeURIComponent(subject) + '&body=' + encodeURIComponent(body);
      link.textContent = t('Persönlichen Entwurf öffnen');
    } catch {
      link.textContent = t('Standardentwurf öffnen');
    } finally {
      prepared = true;
      link.removeAttribute('aria-busy');
    }
  });
}

async function bindReportDrafts() {
  const links = document.querySelectorAll('[data-draft-project]');
  if (!document.getElementById('report-crm') && !links.length) return;
  let personalized = false;
  try {
    const session = await fetch('/api/session');
    if (session.ok) {
      const account = (await session.json()).account;
      personalized = Boolean(account?.personalizedDrafts);
      monitorSession(account);
    }
  } catch {}
  if (!links.length) return;
  const response = await fetch('translations.json');
  const translations = response.ok ? await response.json() : {};
  for (const link of links) {
    const project = JSON.parse(link.dataset.draftProject);
    bindDraft(link, project, false, project.projekt_id, document.documentElement.lang, translations, personalized);
  }
}

bindReportDrafts().catch(() => {
  // Report links retain their server-rendered mailto addresses if scripts fail.
});

export function monitorSession(account) {
  const login = account?.courtMember ? "/?portal=court" : "/";
  if (!Number.isFinite(account?.idleSeconds)) return;
  let deadline = Date.now() + account.idleSeconds * 1000;
  let lastSent = 0;
  let pending = false;
  let timer, trailing;
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(check, Math.max(1000, deadline - Date.now()));
  }
  async function check() {
    if (Date.now() < deadline) return schedule();
    try {
      const session = await fetch('/api/session', {cache: 'no-store'}).then(response => response.json());
      if (!session.account) {
        location.replace(login);
        return;
      }
      deadline = Date.now() + session.account.idleSeconds * 1000;
      schedule();
    } catch {
      timer = setTimeout(check, 5000);
    }
  }
  async function active(event) {
    if (!event.isTrusted) return;
    clearTimeout(trailing);
    const wait = 15000 - (Date.now() - lastSent);
    if (pending || wait > 0) {
      trailing = setTimeout(() => active(event).catch(() => {}), Math.max(1000, wait));
      return;
    }
    if (Date.now() >= deadline) return check();
    pending = true;
    lastSent = Date.now();
    try {
      const response = await fetch('/api/auth/activity', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}',
      });
      if (response.status === 401) {
        location.replace(login);
        return;
      }
      if (response.ok) {
        const result = await response.json();
        deadline = Date.now() + result.idleSeconds * 1000;
        schedule();
      }
    } finally {
      pending = false;
    }
  }
  for (const event of ['pointerdown', 'keydown', 'wheel', 'touchmove']) {
    document.addEventListener(event, input => active(input).catch(() => {}), {passive: true});
  }
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') check();
  });
  schedule();
}

export function setupNavigation(language = 'en') {
  const shell=document.querySelector('.linkedin-shell');
  const rail=shell?.querySelector(':scope > .linkedin-rail');
  if (!rail || shell.querySelector('.nav-toggle')) return;
  const labels={de:'Menü',en:'Menu',da:'Menu'};
  const skip=document.querySelector('.skip-link');
  if (skip) skip.textContent=({de:'Zum Inhalt springen',en:'Skip to content',da:'Spring til indhold'})[language] || 'Skip to content';
  const toggle=document.createElement('button');
  toggle.type='button'; toggle.className='nav-toggle';
  if (!rail.id) rail.id='workspace-navigation';
  toggle.setAttribute('aria-controls',rail.id);
  toggle.setAttribute('aria-expanded','false');
  shell.classList.add('responsive-navigation'); shell.prepend(toggle);
  const header=document.querySelector('.brand-header');
  if (header && typeof ResizeObserver !== 'undefined') new ResizeObserver(()=>{document.documentElement.style.setProperty('--header-height',header.getBoundingClientRect().height+'px');}).observe(header);
  const update=()=>{
    const current=rail.querySelector('[aria-pressed="true"]');
    toggle.textContent=(labels[document.documentElement.lang || language] || labels.en)+(current ? ' · '+current.textContent : '')+'  ☰';
  };
  const close=()=>{shell.classList.remove('nav-open');toggle.setAttribute('aria-expanded','false');};
  toggle.onclick=()=>{
    const open=shell.classList.toggle('nav-open');toggle.setAttribute('aria-expanded',String(open));
  };
  rail.addEventListener('click',event=>{
    if (event.target.closest('button,a') && matchMedia('(max-width:900px)').matches) {
      close(); shell.querySelector('main')?.focus({preventScroll:true});
    }
  });
  shell.addEventListener('keydown',event=>{
    if (event.key==='Escape' && shell.classList.contains('nav-open')) {close();toggle.focus();}
  });
  new MutationObserver(update).observe(rail,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['aria-pressed']});
  update();
}
