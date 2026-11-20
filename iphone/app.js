const graph = 'https://graph.microsoft.com/v1.0';
const scope = 'https://graph.microsoft.com/Lists.SelectedOperations.Selected';
const keyPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const $ = id => document.getElementById(id);
const el = (tag, text, className) => {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
};
const statusNames = {
  sent: 'E-Mail gesendet', note: 'Notiz', rescheduled: 'Wiedervorlage geplant',
  replied: 'Antwort erhalten', closed: 'Abgeschlossen',
};
const fieldNames = {
  projekt_id: 'Projekt-ID', titel: 'Projekt', land: 'Land', ort: 'Ort', standort: 'Standort',
  phase: 'Phase', baustart: 'Baustart', boden: 'Sportboden', relevanz: 'Relevanz für Junckers',
  bauherr: 'Bauherr', kontakt: 'Kontakt', kontaktrolle: 'Funktion', email: 'E-Mail',
  telefon: 'Telefon', projektquelle: 'Projektquelle', kontaktquelle: 'Kontaktquelle',
  naechster_schritt: 'Nächster Schritt', zuletzt_geprueft: 'Zuletzt geprüft',
};
let config, token, expires, items, authority;
let records = new Map(), activeView = 'crm', selected = null, busy = false;

function today(days = 0) {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()]
    .map(part => String(part).padStart(2, '0')).join('-');
}

function bytes64(bytes) {
  return btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
}

async function hash(value) {
  return new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value)));
}

async function signIn() {
  const state = bytes64(crypto.getRandomValues(new Uint8Array(32)));
  const verifier = bytes64(crypto.getRandomValues(new Uint8Array(48)));
  sessionStorage.setItem('hallenradar.pkce', JSON.stringify({ state, verifier }));
  const args = new URLSearchParams({
    client_id: config.clientId, scope, response_type: 'code', redirect_uri: redirectUri(),
    state, code_challenge: bytes64(await hash(verifier)), code_challenge_method: 'S256',
  });
  location.assign(authority + '/authorize?' + args);
}

function redirectUri() {
  return location.origin + location.pathname;
}

async function finishSignIn() {
  const query = new URLSearchParams(location.search);
  if (!query.has('code') && !query.has('error')) return;
  history.replaceState(null, '', location.pathname);
  const saved = JSON.parse(sessionStorage.getItem('hallenradar.pkce') || 'null');
  sessionStorage.removeItem('hallenradar.pkce');
  if (!saved || saved.state !== query.get('state') || !query.has('code')) {
    throw new Error('Microsoft-Anmeldung abgebrochen. Bitte erneut anmelden.');
  }
  const response = await fetch(authority + '/token', {
    method: 'POST', body: new URLSearchParams({
      client_id: config.clientId, scope, redirect_uri: redirectUri(),
      grant_type: 'authorization_code', code: query.get('code'), code_verifier: saved.verifier,
    }),
  });
  if (!response.ok) throw new Error('Microsoft-Anmeldung fehlgeschlagen.');
  const session = await response.json();
  token = session.access_token;
  expires = Date.now() + (session.expires_in - 60) * 1000;
  $('login').hidden = true;
  $('workspace').hidden = false;
}

async function request(url, options = {}) {
  if (!url.startsWith(graph + '/')) throw new Error('Unerwartete SharePoint-Adresse.');
  if (!token || Date.now() >= expires) {
    $('login').hidden = false;
    throw new Error('Die Microsoft-Anmeldung ist abgelaufen.');
  }
  const headers = { Authorization: 'Bearer ' + token, Accept: 'application/json' };
  if (options.body) headers['Content-Type'] = 'application/json';
  const response = await fetch(url, { ...options, headers, cache: 'no-store' });
  if (!response.ok) {
    if (response.status === 401) $('login').hidden = false;
    throw new Error(response.status === 403 ? 'Kein Zugriff auf die Hallenradar-Liste.' :
      'SharePoint konnte den Vorgang nicht abschließen (' + response.status + ').');
  }
  return response.json();
}

async function refresh() {
  let pageUrl = items + '?' + new URLSearchParams({ '$expand': 'fields($select=Title,Payload)', '$top': 200 });
  const next = new Map();
  while (pageUrl) {
    const page = await request(pageUrl);
    for (const item of page.value) {
      next.set(item.fields.Title, { ...JSON.parse(item.fields.Payload), sequence: Number(item.id) });
    }
    pageUrl = page['@odata.nextLink'];
  }
  records = next;
}

async function add(title, record) {
  try {
    await request(items, { method: 'POST', body: JSON.stringify({fields: {Title: title, Payload: JSON.stringify(record)}}) });
  } catch (error) {
    await refresh();
    if (!records.has(title)) throw error;
  }
}

function getProjects(kind) {
  const result = new Map();
  for (const item of records.values()) {
    if (item.type !== kind) continue;
    const previous = result.get(item.projectId);
    const date = item.project.zuletzt_geprueft || '';
    const previousDate = previous?.project.zuletzt_geprueft || '';
    if (!previous || date > previousDate || (date === previousDate && item.sequence > previous.sequence)) {
      result.set(item.projectId, item);
    }
  }
  return result;
}

function activities(id) {
  return [...records.values()].filter(item => item.type === 'activity' && item.projectId === id)
    .sort((a, b) => Date.parse(b.recorded) - Date.parse(a.recorded) || b.sequence - a.sequence);
}

function followup(id) {
  const last = activities(id).find(item => item.kind !== 'note');
  return last && ['sent', 'rescheduled'].includes(last.kind) ? last.detail : '';
}

function renderList() {
  const list = $('projects');
  list.replaceChildren();
  $('crm-tab').setAttribute('aria-pressed', activeView === 'crm');
  $('radar-tab').setAttribute('aria-pressed', activeView === 'radar');
  const radar = getProjects('radar');
  const leads = getProjects('lead');
  const projects = activeView === 'radar' ? radar : leads;
  const search = $('search').value.trim().toLocaleLowerCase('de');
  const entries = [...projects.keys()].map(id => ({ id, project: (radar.get(id) || leads.get(id)).project, due: followup(id) }));
  entries.sort((a, b) => (a.due || '9999').localeCompare(b.due || '9999') || (a.project.titel || '').localeCompare(b.project.titel || ''));
  for (const {id, project, due} of entries) {
    const name = project.titel || id;
    if (![name, project.ort, project.kontakt].join(' ').toLocaleLowerCase('de').includes(search)) continue;
    const card = el('button', '', 'card');
    card.append(el('strong', name), el('small', [project.ort, due && 'Wiedervorlage ' + due].filter(Boolean).join(' · '),
      due && due <= today() ? 'due' : ''));
    card.addEventListener('click', () => { selected = id; renderDetail(); });
    list.append(card);
  }
  if (!list.childElementCount) list.append(el('p', search ? 'Keine passenden Projekte.' : 'Hier sind noch keine Projekte.'));
}

function draft(project, follow) {
  const address = project.email;
  if (typeof address !== 'string' || !/^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}$/.test(address) ||
      !webLink(project.kontaktquelle)) return null;
  const subject = (follow ? 'Kurze Nachfrage zur Sportbodenplanung für ' : 'Sportbodenplanung für ') + (project.titel || '');
  const body = follow
    ? 'Guten Tag,\n\nich hatte Ihnen zur Sportbodenplanung für „' + project.titel + '“ geschrieben. Falls Sie den Bodenaufbau oder die Anforderungen für die geplante Nutzung klären, tausche ich mich dazu gern mit Ihnen aus.\n\nViele Grüße'
    : 'Guten Tag,\n\nich arbeite bei Junckers und berate Planende bei der Wahl des Sportbodens. Zum Projekt „' + project.titel + '“ würde ich mich gern mit Ihnen zur Sportbodenplanung austauschen. Hätten Sie Zeit für ein kurzes Gespräch?\n\nViele Grüße';
  const link = el('a', follow ? 'Nachfassen entwerfen' : 'Erstkontakt entwerfen', 'button');
  link.href = 'mailto:' + encodeURIComponent(address).replace('%40', '@') +
    '?subject=' + encodeURIComponent(subject) + '&body=' + encodeURIComponent(body);
  return link;
}

function webLink(value) {
  try { const url = new URL(value); return /^https?:$/.test(url.protocol) ? url.href : ''; }
  catch { return ''; }
}

function control(label, action, primary = false) {
  const button = el('button', label, primary ? 'primary' : '');
  button.type = 'button';
  button.addEventListener('click', action);
  return button;
}

function renderDetail() {
  const radar = getProjects('radar').get(selected);
  const lead = getProjects('lead').get(selected);
  const item = radar || lead;
  if (!item) return;
  const id = selected;
  const project = item.project;
  $('workspace').hidden = true;
  $('detail').hidden = false;
  const panel = $('project');
  panel.replaceChildren(el('h1', project.titel || id));
  if (!lead) {
    panel.append(control('Ins CRM übernehmen', () => act(async () => {
      await refresh();
      if (!getProjects('lead').has(id)) {
        await add('lead:' + id, { type: 'lead', projectId: id, identity: item.identity, project });
      }
    }), true));
  } else {
    const due = followup(id);
    if (due) panel.append(el('p', 'Wiedervorlage ' + due, due <= today() ? 'due' : ''));
    const actions = el('div', '', 'actions');
    for (const link of [draft(project, false), draft(project, true)]) if (link) actions.append(link);
    actions.append(control('E-Mail gesendet', () => saveEvent(id, 'sent', today(7)), true),
      control('Antwort erhalten', () => saveEvent(id, 'replied')),
      control('Abgeschlossen', () => saveEvent(id, 'closed')));
    panel.append(actions);
    const date = el('input');
    date.type = 'date'; date.min = today(); date.value = due >= today() ? due : today(7);
    const dateLabel = el('label', 'Wiedervorlage');
    dateLabel.append(' ', date);
    panel.append(dateLabel, ' ', control('Termin setzen', () => {
      if (date.value >= today()) saveEvent(id, 'rescheduled', date.value);
      else $('message').textContent = 'Bitte ein Datum ab heute wählen.';
    }));
    const note = el('textarea');
    note.rows = 2; note.maxLength = 20000;
    note.setAttribute('aria-label', 'Notiz');
    const form = el('form');
    form.append(note, control('Notiz speichern', () => {
      if (note.value.trim()) return saveEvent(id, 'note', note.value.trim());
    }));
    panel.append(form, el('h2', 'Kontaktverlauf'));
    for (const event of activities(id)) {
      const stamp = new Intl.DateTimeFormat('de-DE', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(event.recorded));
      panel.append(el('p', [stamp, statusNames[event.kind], event.detail].filter(Boolean).join(' · '), 'card'));
    }
  }
  panel.append(el('h2', 'Projekt und Quellen'));
  const fields = el('dl');
  for (const [key, value] of Object.entries(project)) {
    if (!value) continue;
    const description = el('dd');
    const link = key.endsWith('quelle') && webLink(value);
    if (link) {
      const anchor = el('a', value); anchor.href = link; anchor.target = '_blank'; anchor.rel = 'noopener noreferrer';
      description.append(anchor);
    } else {
      description.textContent = typeof value === 'string' ? value : JSON.stringify(value);
    }
    fields.append(el('dt', fieldNames[key] || key), description);
  }
  panel.append(fields);
}

function saveEvent(projectId, kind, detail = '') {
  if (busy) return;
  const eventId = crypto.randomUUID();
  return act(() => add('activity:' + eventId, {
    type: 'activity', projectId, eventId, recorded: new Date().toISOString(), kind, detail,
  }));
}

async function act(action, silent = false) {
  if (busy) return;
  busy = true;
  if (action) $('message').textContent = 'Wird gespeichert …';
  try {
    if (action) await action();
    await refresh();
    $('message').textContent = '';
    // Keep an open form intact during background refresh.
    if (selected && !silent) renderDetail();
    else if (!selected) renderList();
  } catch (error) {
    $('message').textContent = error.message;
  } finally {
    busy = false;
  }
}

async function main() {
  const response = await fetch('config.json', { cache: 'no-store' });
  if (!response.ok) throw new Error('Die Junckers-IT muss die SharePoint-Verbindung einrichten.');
  config = await response.json();
  const [host, site, web] = config.siteId.split(',');
  if (![config.tenantId, config.clientId, config.listId, site, web].every(value => keyPattern.test(value)) ||
      !/^[a-z0-9.-]+\.sharepoint\.com$/i.test(host)) throw new Error('Ungültige SharePoint-Konfiguration.');
  authority = 'https://login.microsoftonline.com/' + config.tenantId + '/oauth2/v2.0';
  items = graph + '/sites/' + encodeURIComponent(config.siteId) + '/lists/' + config.listId + '/items';
  $('sign-in').disabled = false;
  $('sign-in').onclick = () => signIn().catch(error => { $('message').textContent = error.message; });
  $('refresh').onclick = () => act();
  $('search').oninput = renderList;
  $('back').onclick = () => {
    selected = null; $('detail').hidden = true; $('workspace').hidden = false; renderList();
  };
  for (const view of ['crm', 'radar']) {
    $(view + '-tab').onclick = () => { activeView = view; renderList(); };
  }
  await finishSignIn();
  if (token) await act();
  setInterval(() => { if (token && document.visibilityState === 'visible' && !selected) act(null, true); }, 60000);
}
main().catch(error => { $('message').textContent = error.message; });
