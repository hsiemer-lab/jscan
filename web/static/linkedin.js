import {translate, updateAvatar, monitorSession, setupNavigation} from './drafts.js';

const $ = id => document.getElementById(id);
const stages = {idea: 'Idee', writing: 'In Arbeit', scheduled: 'Eingeplant', archive: 'Archiv'};
const labels = {
  home: 'Übersicht', compose: 'Redaktion · Ideen & Texte', plan: 'Redaktionsplan', connections: 'Projekte und Verbindungen',
  search: 'Suche', actions: 'Aktionen', knowledge: 'Wissensdatenbank', profile: 'Profil', help: 'Hilfe',
};
let accountName = '';
let allowedWorkspaces = [];
const requestedSection=new URLSearchParams(location.search).get('view');
let language = 'en', catalog = {}, data, active = Object.hasOwn(labels,requestedSection) ? requestedSection : 'home';
const t = label => translate(catalog, language, label);
function element(tag, text) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  return node;
}
function button(label, action, submit = false) {
  const node = element('button', t(label));
  node.type = submit ? 'submit' : 'button';
  if (action) node.onclick = action;
  return node;
}
function link(label, href) {
  const node = element('a', t(label));
  node.href = href;
  node.target = '_blank';
  node.rel = 'noopener noreferrer';
  return node;
}
function field(form, name, label, type = 'text', initial = '', required = false) {
  const wrapper = element('label', t(label));
  const input = element(type === 'textarea' ? 'textarea' : 'input');
  if (type !== 'textarea') input.type = type;
  else input.rows = 5;
  input.name = name;
  input.required = required;
  input.value = initial;
  wrapper.append(input);
  form.append(wrapper);
  return input;
}
function values(form) { return Object.fromEntries(new FormData(form)); }

async function request(path, payload) {
  const options = payload ? {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
  } : {};
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(t(result.error || 'Die Anfrage ist fehlgeschlagen.'));
  return result;
}

function submit(form, label, action) {
  const save = button(label, null, true);
  form.append(save);
  form.onsubmit = async event => {
    event.preventDefault();
    save.disabled = true;
    $('status').textContent = t('Wird verarbeitet …');
    try {
      await action(values(form));
      $('status').textContent = '';
    } catch (error) {
      $('status').textContent = error.message;
    } finally {
      save.disabled = false;
    }
  };
  return save;
}

function panel(title) {
  const section = element('section');
  section.className = 'card';
  section.append(element('h2', t(title)));
  $('section').append(section);
  return section;
}

async function reload() {
  data = await request('/api/editorial/data');
  render(active);
}

const searchFields = [
  ['query', 'Stichwörter'], ['industry', 'Branche'], ['place', 'Ort'],
  ['role', 'Position oder Funktion'], ['person', 'Name der Person'],
  ['company', 'Aktuelle Firma'], ['previous', 'Frühere Firma'],
];

export function linkedInQuery(fields) {
  const keywords = (fields.query || '').trim();
  const terms = searchFields.slice(1).map(([name]) => (fields[name] || '').replace(/"/g, '').trim())
    .filter(Boolean).map(value => '"' + value + '"');
  if (keywords) terms.unshift(terms.length ? '(' + keywords + ')' : keywords);
  return terms.join(' AND ');
}

function renderSearch() {
  const layout = element('div');
  layout.className = 'linkedin-search-layout';
  const form = element('form');
  form.className = 'linkedin-filters';
  const primary = element('section');
  primary.className = 'card filter-block';
  primary.append(element('h2', t('Wichtigste Suchfelder')));
  const category = element('select');
  category.name = 'category';
  const scope = element('label', t('Suchbereich'));
  for (const [value, label] of Object.entries({people:'Personen', companies:'Unternehmen', content:'Beiträge'})) {
    const option = element('option', t(label));
    option.value = value;
    category.append(option);
  }
  scope.append(category);
  primary.append(scope);
  for (const [name, label] of searchFields.slice(0, 3)) field(primary, name, label);
  form.append(primary);

  const groups = [
    ['Person', searchFields.slice(3, 5)],
    ['Firma', searchFields.slice(5)],
  ];
  const optional = [];
  for (const [title, fields] of groups) {
    const details = element('details');
    details.className = 'card filter-block';
    details.append(element('summary', t(title)));
    for (const [name, label] of fields) optional.push([name, field(details, name, label)]);
    form.append(details);
  }

  const preview = element('aside');
  preview.className = 'card linkedin-preview';
  const query = element('output');
  query.setAttribute('aria-live', 'polite');
  const run = button('Auf LinkedIn suchen', null, true);
  run.className = 'primary';
  const clear = button('Suche zurücksetzen', () => { form.reset(); update(); });
  function update() {
    for (const [name, input] of optional) {
      input.disabled = category.value === 'content' || (category.value === 'companies' && name !== 'company');
      input.parentElement.hidden = input.disabled;
    }
    for (const details of form.querySelectorAll('details')) {
      details.hidden = [...details.querySelectorAll('input')].every(input => input.disabled);
    }
    const search = linkedInQuery(values(form));
    query.textContent = search || t('Gib mindestens einen Suchbegriff ein.');
    run.disabled = !search;
  }
  form.oninput = update;
  form.onchange = update;
  form.onsubmit = event => {
    event.preventDefault();
    const search = linkedInQuery(values(form));
    if (!search) return;
    const url = new URL('https://www.linkedin.com/search/results/' + category.value + '/');
    url.searchParams.set('keywords', search);
    window.open(url.href, '_blank', 'noopener,noreferrer');
  };
  preview.append(element('h2', t('Suchvorschau')),
    element('p', t('Die Felder werden zu Suchbegriffen für LinkedIn kombiniert.')), query, run, clear,
    element('p', t('Netzwerkgrad und genaue Orts-, Branchen- oder Firmenfilter stellst du in LinkedIn unter „Alle Filter“ ein.')),
    link('Sales Navigator öffnen', 'https://www.linkedin.com/sales/search/people'));
  form.append(preview);
  layout.append(form);
  $('section').append(layout);
  update();
}

async function remove(entry) {
  if (!window.confirm(t('Diesen Eintrag löschen?'))) return;
  try {
    await request('/api/editorial/delete', {id: entry.id});
    await reload();
  } catch (error) { $('status').textContent = error.message; }
}

function renderKnowledge(edit) {
  const section = panel('Unternehmensdatenbank');
  section.append(element('p', t('Alle freigegebenen Nutzer können diese Unternehmenseinträge lesen und als Quelle für Texte nutzen.')));
  const importer = element('form');
  field(importer, 'source', 'Quellenlink', 'url', '', true);
  importer.append(element('p', t('Link auslesen: Die KI wählt passende Fakten anhand deines gespeicherten Profils aus. Position und Firma kannst du unter Profil ergänzen.')));
  submit(importer, 'Link mit KI auslesen', async payload => {
    const entry = await request('/api/editorial/knowledge-import', {...payload, language});
    if ((form.elements.title.value || form.elements.text.value) && !window.confirm(t('Vorhandenen Entwurf durch den Link-Import ersetzen?'))) return;
    form.elements.title.value = entry.title;
    form.elements.text.value = entry.text;
    form.elements.source.value = entry.source;
    form.elements.text.focus();
    note.textContent = t('Import fertig. Prüfe die Fakten und speichere den Eintrag, um ihn mit allen zu teilen.');
  });
  const note = element('p'); note.setAttribute('role', 'status');
  section.append(importer, note);
  const form = element('form');
  field(form, 'title', 'Titel', 'text', edit?.title, true);
  field(form, 'text', 'Wissen oder Fakten', 'textarea', edit?.text, true);
  field(form, 'source', 'Quellenlink', 'url', edit?.source);
  submit(form, 'Eintrag speichern', async payload => {
    await request('/api/editorial/knowledge', {...payload, id: edit?.id || ''});
    await reload();
  });
  section.append(form);
  const search = element('input');
  search.type = 'search';
  search.placeholder = t('Wissen durchsuchen');
  search.setAttribute('aria-label', search.placeholder);
  const list = element('div');
  function filter() {
    const term = search.value.toLocaleLowerCase(language);
    list.replaceChildren();
    for (const entry of data.knowledge) {
      if (!(entry.title + ' ' + entry.text).toLocaleLowerCase(language).includes(term)) continue;
      const details = element('details');
      details.append(element('summary', entry.title), element('p', entry.text));
      if (entry.source) details.append(link('Quelle öffnen', entry.source));
      if (entry.editable) details.append(button('Bearbeiten', () => render('knowledge', entry)), button('Löschen', () => remove(entry)));
      list.append(details);
    }
  }
  search.oninput = filter;
  filter();
  section.append(search, list);
  aiForm(panel('Wissen abfragen'), 'ask', 'Frage zum Unternehmen', 'Antwort erstellen');
}

function aiForm(section, action, label, caption, resultTarget) {
  const form = element('form');
  field(form, 'text', label, 'textarea', '', action !== 'profile');
  if (action === 'compose') {
    const sources = element('select');
    sources.name = 'knowledgeId';
    const automatic = element('option', t('Passende Einträge automatisch auswählen'));
    automatic.value = '';
    sources.append(automatic);
    for (const entry of data.knowledge) {
      const option = element('option', entry.title);
      option.value = entry.id;
      sources.append(option);
    }
    const wrapper = element('label', t('Wissen aus der Wissensdatenbank'));
    wrapper.append(sources);
    form.append(wrapper);
    if (!data.knowledge.length) form.append(element('p', t('In der Wissensdatenbank sind noch keine Einträge vorhanden.')));
  }
  const output = element('div');
  const save = submit(form, caption, async payload => {
    const result = await request('/api/editorial/' + action, {...payload, language});
    if (resultTarget) {
      resultTarget.value = result.text;
      resultTarget.focus();
    }
    else {
      const text = element('p', result.text);
      text.className = 'editorial-text';
      output.replaceChildren(text);
    }
    if (resultTarget) output.replaceChildren();
    if (result.suggestion) {
      const profile = $('brand-form');
      const edits = element('div');
      const headline = field(edits, 'headline', 'Vorgeschlagener Profilslogan', 'text', result.suggestion.headline);
      const about = field(edits, 'about', 'Vorgeschlagener Info-Text', 'textarea', result.suggestion.about);
      edits.append(button('Vorschläge in persönliche Marke übernehmen', () => {
        profile.elements.headline.value = headline.value;
        profile.elements.about.value = about.value;
        profile.elements.headline.dispatchEvent(new Event('input', {bubbles: true}));
        $('status').textContent = t('Vorschläge übernommen. Speichere die persönliche Marke, um sie zu behalten.');
      }));
      output.prepend(edits);
    }
    if (result.sources.length) {
      output.append(element('p', t('Wissenseinträge für diese Anfrage')));
      const list = element('ul');
      for (const source of result.sources) {
        const item = element('li');
        item.append(source.source ? link(source.title, source.source) : source.title);
        list.append(item);
      }
      output.append(list);
    }
  });
  save.disabled = !data.ai;
  if (!data.ai) section.append(element('p', t('Für die KI-Funktion fehlt der OpenAI-API-Schlüssel.')));
  section.append(form, output);
}

const previewUrls=new Set();
function releasePreview(item) {
  if (item.url?.startsWith('blob:')) {URL.revokeObjectURL(item.url);previewUrls.delete(item.url);}
}
function mediaPreview(item) {
  const card=element('figure');card.className='post-media-card';
  const open=link('',item.url);open.className='post-media-open';
  if (item.preview) {
    const image=element('img');image.src=item.preview;image.alt=item.name;image.loading='lazy';
    image.onerror=()=>{image.replaceWith(element('span',t(item.url.startsWith('blob:') ? 'Vorschau nach dem Speichern verfügbar.' : 'Vorschau konnte nicht geladen werden. Bitte neu laden.')));};
    open.append(image);
  } else {
    open.append(element('span',item.mime==='video/mp4' ? '▶ Video' : 'PDF'),element('small',item.name));
  }
  card.append(open);return card;
}
function mediaGallery(draft, removable=false) {
  const gallery=element('div');gallery.className='post-media-grid';
  for (const item of draft.attachments || []) {
    const card=mediaPreview(item);
    if (removable && !['sending','unknown','published'].includes(draft.publish_status)) {
      card.append(button('Entfernen',async event=>{
        if (!confirm(t('Medium entfernen? Eine geplante Veröffentlichung wird angehalten und muss erneut eingeplant werden.'))) return;
        event.target.disabled=true;
        try {
          const response=await fetch(item.url,{method:'DELETE'});
          if (!response.ok) throw new Error(t((await response.json()).error));
          await reload();
        } catch(error) {$('status').textContent=error.message;event.target.disabled=false;}
      }));
    }
    gallery.append(card);
  }
  return gallery;
}

function draftForm(section, entry) {
  const form = element('form');
  field(form, 'title', 'Titel', 'text', entry?.title, true);
  const text = field(form, 'text', 'Entwurf', 'textarea', entry?.text);
  const stage = element('select');
  stage.name = 'stage';
  for (const [value, label] of Object.entries(stages)) {
    const option = element('option', t(label));
    option.value = value;
    stage.append(option);
  }
  stage.value = entry?.stage || 'idea';
  const label = element('label', t('Status'));
  label.append(stage);
  form.append(label);
  const scheduled = entry?.scheduled_at ? new Date(entry.scheduled_at * 1000) : null;
  const local = scheduled ? new Date(scheduled.getTime() - scheduled.getTimezoneOffset() * 60000).toISOString() : '';
  const date = field(form, 'date', 'Geplant für', 'date', local.slice(0, 10) || entry?.date);
  const time = field(form, 'local_time', 'Uhrzeit', 'time', local.slice(11, 16) || entry?.local_time);
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const zone = element('small', t('Zeitzone dieses Geräts') + ' · ' + timezone);
  const publishing = element('p', t('Zum gewählten Termin wird dieser Beitrag öffentlich auf deinem verbundenen LinkedIn-Profil veröffentlicht.'));
  form.append(zone, publishing);
  const file = field(form, 'attachment', 'Bilder, Video oder PDF', 'file');
  file.accept = 'image/jpeg,image/png,image/gif,image/webp,image/heic,image/heif,.heic,.heif,video/mp4,application/pdf';
  file.multiple=true;
  form.append(element('small',t('Bis zu 20 Bilder oder ein Video/PDF. Je Datei maximal 25 MB. Bilder werden als JPG bis 5 MB optimiert; GIFs werden als Standbild gespeichert.')));
  form.append(element('small',t('Medienänderungen werden mit dem Beitrag gespeichert.')));
  const gallery=element('div');gallery.className='post-media-grid';form.append(gallery);
  let savedMedia=[...(entry?.attachments || [])], pendingMedia=[], removedMedia=[];
  let savingMedia=false;
  function drawMedia() {
    gallery.replaceChildren();
    for (const item of [...savedMedia,...pendingMedia]) {
      const card=mediaPreview(item);
      const remove=button('Entfernen',()=>{
        if (savingMedia) return;
        if (item.file) {
          pendingMedia=pendingMedia.filter(other=>other!==item);releasePreview(item);
        } else {removedMedia.push(item);savedMedia=savedMedia.filter(other=>other.id!==item.id);}
        drawMedia();
      });
      remove.disabled=savingMedia;remove.setAttribute('aria-label',t('Entfernen')+' · '+item.name);
      card.append(remove);gallery.append(card);
    }
  }
  file.onchange=()=>{
    try {
      const selected=[...file.files];
      const existing=[...savedMedia,...pendingMedia];
      const isImage=item=>item.mime?.startsWith('image/') || /\.(jpe?g|png|gif|webp|heic|heif)$/i.test(item.name);
      const next=selected.map(file=>({file,name:file.name,mime:file.type}));
      const total=[...existing,...next];
      if (total.length>20) throw new Error(t('Maximal 20 Bilder pro Beitrag.'));
      if (total.length>1 && total.some(item=>!isImage(item))) throw new Error(t('Bilder können nicht mit Video oder PDF kombiniert werden.'));
      if (selected.some(file=>file.size>25*1024*1024 || !file.size)) throw new Error(t('Wähle Dateien mit höchstens 25 MB.'));
      for (const item of next) {
        item.id=crypto.randomUUID();item.url=URL.createObjectURL(item.file);
        if (isImage(item)) {item.mime=item.mime || 'image/jpeg';item.preview=item.url;}
        previewUrls.add(item.url);pendingMedia.push(item);
      }
      $('status').textContent='';drawMedia();
    } catch(error) {$('status').textContent=error.message;}
    file.value='';
  };
  drawMedia();
  function update() {
    const planned = stage.value === 'scheduled';
    date.parentElement.hidden = time.parentElement.hidden = zone.hidden = publishing.hidden = !planned;
    date.required = time.required = planned;
    if (planned && !time.value) time.value = '09:00';
  }
  stage.onchange = update;
  update();
  let draftId = entry?.id || '';
  let immediate=false;
  const save=submit(form, 'Im Redaktionsplan speichern', async payload => {
    const {attachment, ...fields} = payload;
    if (immediate) { fields.stage='writing'; fields.date=''; fields.local_time=''; }
    const planned = fields.stage === 'scheduled';
    if (planned && !data.linkedin.ready) throw new Error(t('Verbinde LinkedIn und füge einen Beitragstext hinzu.'));
    const scheduledAt = planned ? Math.floor(new Date(fields.date + 'T' + fields.local_time).getTime() / 1000) : null;
    if (planned && (!Number.isFinite(scheduledAt) || scheduledAt <= Date.now() / 1000)) {
      throw new Error(t('Bitte wähle einen zukünftigen Veröffentlichungstermin.'));
    }
    if (planned && (!fields.text.trim() || fields.text.trim().length > 3000)) {
      throw new Error(t(fields.text.trim() ? 'Der LinkedIn-Text darf höchstens 3.000 Zeichen enthalten.' : 'Verbinde LinkedIn und füge einen Beitragstext hinzu.'));
    }
    if (pendingMedia.length || removedMedia.length) {
      const saved = await request('/api/editorial/draft', {...fields, id: draftId, stage:'writing'});
      draftId=saved.id;
      savingMedia=true;file.disabled=true;drawMedia();
      try {
        while (removedMedia.length) {
          const item=removedMedia[0];
          const response=await fetch(item.url,{method:'DELETE'});
          if (!response.ok) throw new Error(t((await response.json()).error));
          removedMedia.shift();
        }
        while (pendingMedia.length) {
          const item=pendingMedia[0];
          const url='/api/editorial/media/'+draftId+'/'+item.id;
          const response=await fetch(url,{method:'PUT',headers:{'Content-Type':item.file.type || 'application/octet-stream','X-File-Name':encodeURIComponent(item.name)},body:item.file});
          if (!response.ok) throw new Error(t((await response.json()).error));
          pendingMedia.shift();releasePreview(item);
          savedMedia.push({id:item.id,name:item.name,mime:item.preview ? 'image/jpeg':item.mime,url,preview:item.preview ? url+'?thumbnail=1':''});
        }
      } finally {savingMedia=false;file.disabled=false;drawMedia();}
    }
    const result=await request('/api/editorial/draft', {...fields, id: draftId, scheduled_at: scheduledAt});
    draftId=result.id;
    if (immediate) await request('/api/editorial/publish-now', {id:draftId});
    active = 'plan';
    await reload();
  });
  const now=button('Jetzt posten', async () => {
    if (!form.elements.title.reportValidity() || !confirm(t('Diesen Beitrag jetzt öffentlich auf deinem LinkedIn-Profil veröffentlichen?'))) return;
    if (save.disabled) return;
    now.disabled=true; immediate=true;
    try { await form.onsubmit({preventDefault(){}}); }
    finally { immediate=false; now.disabled=false; }
  });
  now.disabled=!data.linkedin.ready;
  form.append(now);
  section.append(form);
  return text;
}

function renderConnection() {
  const section = panel('LinkedIn-Konto');
  const connection = data.linkedin;
  if (connection.name) section.append(element('p', connection.name + ' · ' + t(connection.ready ? 'Verbunden' : 'Freigabe erneuern')));
  const actions = element('div');
  actions.className = 'actions';
  const setup = element('p');
  setup.hidden = connection.configured;
  setup.setAttribute('role', 'status');
  setup.textContent = t('Die LinkedIn-Verbindung muss zuerst vom Admin auf dem Server eingerichtet werden.');
  const connect = button(connection.ready ? 'Verbindung erneuern' : 'Mit LinkedIn verbinden', async () => {
    if (!connection.configured) {
      setup.hidden = false;
      setup.tabIndex = -1;
      setup.focus();
      return;
    }
    connect.disabled = true;
    try { location.assign((await request('/api/editorial/linkedin-connect', {})).url); }
    catch (error) { $('status').textContent = error.message; }
    finally { connect.disabled = false; }
  });
  connect.className = 'primary';
  actions.append(connect);
  if (connection.name) actions.append(button('Verbindung lösen', async () => {
    if (!window.confirm(t('Verbindung lösen und geplante Veröffentlichungen anhalten?'))) return;
    try { await request('/api/editorial/linkedin-disconnect', {}); updateAvatar(false); await reload(); }
    catch (error) { $('status').textContent = error.message; }
  }));
  section.append(actions, setup);
}

function renderPlan(entry) {
  if (!data.linkedin.ready) {
    const account = button('LinkedIn-Verbindung unter Profil öffnen', () => render('profile'));
    $('section').append(account);
  }
  if (entry) draftForm(panel('Entwurf bearbeiten'), entry);
  const board = element('div');
  board.className = 'editorial-board';
  for (const [stage, label] of Object.entries(stages)) {
    const column = element('section');
    column.className = 'card';
    column.append(element('h2', t(label)));
    for (const draft of data.drafts.filter(item => item.stage === stage)
      .sort((a, b) => stage === 'scheduled' ? (a.scheduled_at || Infinity) - (b.scheduled_at || Infinity) : 0)) {
      const item = element('article');
      item.append(element('strong', draft.title));
      const event = draft.published_at ? new Date(draft.published_at) : draft.scheduled_at ? new Date(draft.scheduled_at * 1000) : null;
      if (event) item.append(element('p', new Intl.DateTimeFormat(language, {dateStyle: 'medium', timeStyle: 'short'}).format(event)));
      else if (draft.date) item.append(element('p', draft.date));
      if (draft.attachments?.length) item.append(mediaGallery(draft,!entry));
      if (draft.post_url) item.append(link('Veröffentlichten Beitrag öffnen', draft.post_url), element('br'));
      const messages = {sending: 'Wird veröffentlicht …', reconnect: 'LinkedIn erneut verbinden und Termin speichern.',
        failed: 'Veröffentlichung fehlgeschlagen. Prüfe den Beitrag und speichere einen neuen Termin.',
        unknown: 'Bitte prüfe diesen Beitrag zuerst auf LinkedIn.'};
      const message = messages[draft.publish_status] || (stage === 'scheduled' && !draft.scheduled_at ? 'Ergänze eine Uhrzeit für die Veröffentlichung.' : '');
      if (message) item.append(element('p', t(message)));
      if (!['sending','unknown','published'].includes(draft.publish_status)) item.append(button('Bearbeiten', () => render('plan', draft)));
      if (!['sending','unknown','published'].includes(draft.publish_status)) item.append(button('Jetzt posten', async event => {
        if (!confirm(t('Diesen Beitrag jetzt öffentlich auf deinem LinkedIn-Profil veröffentlichen?'))) return;
        event.target.disabled=true;
        try { await request('/api/editorial/publish-now',{id:draft.id}); await reload(); }
        catch(error) { $('status').textContent=error.message; event.target.disabled=false; }
      }));
      if (draft.publish_status !== 'sending') item.append(button('Löschen', () => remove(draft)));
      column.append(item);
    }
    board.append(column);
  }
  $('section').append(board);
}

let brandTab = 'identity';
const brandGroups = {
  identity: [
    ['Interner Name', [['internalName', 'Name in JSCAN']]],
    ['Identität', [['displayName', 'Anzeigename'], ['background', 'Hintergrund', 'textarea'],
      ['mission', 'Mission', 'textarea'], ['vision', 'Vision', 'textarea'], ['values', 'Werte']]],
    ['Aktuelles LinkedIn-Profil', [['position', 'Position oder Funktion'], ['company', 'Aktuelle Firma'], ['headline', 'Aktueller Profilslogan'], ['about', 'Aktueller Info-Text', 'textarea']]],
  ],
  tone: [['Tonalität', [['audience', 'Zielgruppe'], ['tone', 'Gewünschter Ton', 'textarea'],
    ['preferred', 'Bevorzugte Wörter und Formulierungen'], ['avoid', 'Wörter und Formulierungen vermeiden']]]],
  language: [],
};

function renderBrandPhotos(append = true) {
  const section = element('section');
  section.className = 'card';
  section.append(element('h2', t('Visuelle Identität')));
  section.append(element('p', t('Speichere bis zu sechs private Referenzbilder.')));
  const pictures = element('div');
  pictures.className = 'brand-photos';
  for (const id of data.brandPhotos) {
    const item = element('figure');
    const image = element('img');
    image.src = '/api/editorial/brand-photo/' + id;
    image.alt = t('Referenzbild');
    image.loading = 'lazy';
    item.append(image, button('Entfernen', async () => {
      try {
        const response = await fetch(image.src, {method: 'DELETE'});
        if (!response.ok) throw new Error(t((await response.json()).error));
        data.brandPhotos = data.brandPhotos.filter(value => value !== id);
        item.remove();
        upload.parentElement.hidden = false;
      } catch (error) { $('status').textContent = error.message; }
    }));
    pictures.append(item);
  }
  const upload = field(section, 'photo', 'Referenzbild hinzufügen', 'file');
  upload.accept = 'image/jpeg,image/png';
  upload.parentElement.hidden = data.brandPhotos.length >= 6;
  upload.onchange = async () => {
    const photo = upload.files[0];
    if (!photo) return;
    upload.disabled = true;
    try {
      const response = await fetch('/api/editorial/brand-photo', {
        method: 'PUT', headers: {'Content-Type': photo.type}, body: photo,
      });
      const result = await response.json();
      if (!response.ok) throw new Error(t(result.error));
      data.brandPhotos.push(result.id);
      section.replaceWith(renderBrandPhotos(false));
    } catch (error) { $('status').textContent = error.message; }
    finally { upload.value = ''; upload.disabled = false; }
  };
  section.append(pictures);
  if (append) $('section').append(section);
  return section;
}

function renderProfile() {
  renderConnection();
  const controls = element('div');
  controls.className = 'actions brand-toolbar';
  controls.append(link('Eigenes Profil öffnen', 'https://www.linkedin.com/in/me/'));
  $('section').append(controls);
  const tabs = element('nav');
  tabs.setAttribute('aria-label', t('Persönliche Marke'));
  $('section').append(tabs);
  const preview = element('div');
  preview.hidden = true;
  const form = element('form');
  form.id = 'brand-form';
  if (data.linkedin.name) {
    const load = button('LinkedIn-Daten abrufen', async () => {
      load.disabled = true;
      try {
        const profile = await request('/api/editorial/linkedin-profile', {});
        if (profile.name) {
          accountName = profile.name;
          data.linkedin.name = profile.name;
          for (const name of ['internalName', 'displayName']) {
            data.brand[name] = profile.name;
            form.elements[name].value = profile.name;
          }
        }
        updateAvatar(profile.hasPhoto);
        preview.replaceChildren(element('p', t('LinkedIn-Name und Profilfoto wurden aktualisiert.')),
          element('p', t('LinkedIn liefert über diese Verbindung keine Position, Firma, keinen Profilslogan und keinen Info-Text. Bitte kopiere diese Angaben aus deinem LinkedIn-Profil in die Felder unten und speichere sie. Bereits gespeicherte Angaben bleiben erhalten.')));
        preview.hidden = false;
      } catch (error) { $('status').textContent = error.message; }
      finally { load.disabled = false; }
    });
    controls.prepend(load);
  }
  $('section').append(preview);
  const groups = {};
  for (const [tab, label] of Object.entries({identity: 'Identität', tone: 'Tonalität', language: 'Sprache'})) {
    const tabButton = button(label, () => {
      brandTab = tab;
      for (const [name, [group, control]] of Object.entries(groups)) {
        group.hidden = name !== tab;
        control.setAttribute('aria-pressed', String(name === tab));
      }
    });
    tabButton.setAttribute('aria-pressed', String(tab === brandTab));
    tabs.append(tabButton);
    const group = element('div');
    group.hidden = tab !== brandTab;
    groups[tab] = [group, tabButton];
    form.append(group);
    for (const [heading, fields] of brandGroups[tab]) {
      const card = element('section');
      card.className = 'card brand-card';
      card.append(element('h2', t(heading)));
      if (heading === 'Aktuelles LinkedIn-Profil') card.append(element('p', t('Diese Angaben werden nicht von LinkedIn übertragen. Bitte aus deinem Profil kopieren und speichern.')));
      const inputs = element('div');
      inputs.className = 'brand-fields';
      for (const [key, caption, type] of fields) {
        const input = field(inputs, key, caption, type, data.brand[key] ?? (key === 'internalName' ? accountName : ''));
        if (data.linkedin.name && ['internalName', 'displayName'].includes(key)) {
          input.readOnly = true;
          input.title = t('Dieser Name wird aus deinem verbundenen LinkedIn-Profil übernommen.');
        }
        if (key === 'mission' || key === 'vision') input.parentElement.className = 'brand-half';
      }
      card.append(inputs);
      group.append(card);
    }
  }
  const languageBox = element('section');
  languageBox.className = 'card brand-card';
  languageBox.append(element('h2', t('Schreibsprache')));
  const wrapper = element('label', t('Sprache für neue LinkedIn-Texte'));
  const select = element('select');
  select.name = 'writingLanguage';
  for (const [value, label] of Object.entries({'': 'Profilsprache verwenden', en: 'English', de: 'Deutsch', da: 'Dansk'})) {
    const option = element('option', t(label));
    option.value = value;
    select.append(option);
  }
  select.value = data.brand.writingLanguage || '';
  wrapper.append(select);
  languageBox.append(wrapper);
  groups.language[0].append(languageBox);
  const save = submit(form, 'Persönliche Marke speichern', async payload => {
    const result = await request('/api/editorial/brand', payload);
    data.brand = result.brand;
    save.textContent = t('Gespeichert');
  });
  save.className = 'primary';
  save.setAttribute('form', form.id);
  controls.append(save);
  form.oninput = () => { save.textContent = t('Persönliche Marke speichern'); };
  $('section').append(form);
  const section = panel('LinkedIn-Profil verbessern');
  section.append(element('p', t('Der Profilcheck verwendet deine gespeicherte Marke. Ergänze bei Bedarf, was du verbessern möchtest.')));
  aiForm(section, 'profile', 'Was möchtest du verbessern?', 'Profil prüfen');
  section.append(link('LinkedIns Hinweise für ein gutes Profil', 'https://www.linkedin.com/help/linkedin/answer/a554351'));
  renderBrandPhotos();
}

const helpSections = [
  [
    "1. LinkedIn-Profil verbinden",
    "linkedin.help.1.1",
    "linkedin.help.1.2"
  ],
  [
    "2. Unternehmenswissen hinterlegen",
    "linkedin.help.2.1",
    "linkedin.help.2.2"
  ],
  [
    "3. Von der Idee zum Entwurf",
    "linkedin.help.3.1",
    "linkedin.help.3.2"
  ],
  [
    "4. Beiträge planen und wiederfinden",
    "linkedin.help.4.1",
    "linkedin.help.4.2",
    "linkedin.help.4.3"
  ],
  [
    "5. Personen, Unternehmen und Beiträge suchen",
    "linkedin.help.5.1"
  ],
  [
    "6. Das eigene Profil überarbeiten",
    "linkedin.help.6.1"
  ],
  ["7. Projekte und Verbindungen", "linkedin.help.7.1", "linkedin.help.7.2"],
  ["8. Navigation, Sicherheit und Hilfe", "linkedin.help.navigation", "linkedin.help.8.1", "linkedin.help.8.2", "linkedin.help.8.3"],
  ["9. Aktionen und Engagement", "linkedin.help.engagement"],
  ["10. Bilder und Medien", "linkedin.help.media"]
];

function renderHelp() {
  const overview = link('JSCAN & COURT-MEMBER · Hilfe', '/' + ({de:'hilfe.html',en:'help.html',da:'hjaelp.html'}[language] || 'help.html'));
  overview.className='button';
  $('section').append(overview);
  panel('Übersicht').append(element('p',t('linkedin.help.new')));
  for (const [heading, ...steps] of helpSections) {
    const list = element('ol');
    for (const step of steps) list.append(element('li', t(step)));
    panel(heading).append(list);
  }
}

function linkedInSearch(category, terms) {
  const url = new URL('https://www.linkedin.com/search/results/' + category + '/');
  url.searchParams.set('keywords', terms.filter(Boolean).join(' '));
  return url.href;
}

function sourceLink(label, value) {
  try {
    const url = new URL(value);
    if (['https:', 'http:'].includes(url.protocol)) return link(label, url.href);
  } catch {}
  return null;
}

async function renderConnections() {
  const card = panel('Projekte und Verbindungen');
  card.append(element('p', t('Hier siehst du deine CRM-Projekte. Prüfe passende Profile und gemeinsame Kontakte direkt in LinkedIn.')));
  const filters = element('form');
  filters.className = 'connection-filters';
  filters.onsubmit = event => event.preventDefault();
  const search = field(filters, 'projectSearch', 'Projekte suchen', 'search');
  const workspace = element('select');
  workspace.setAttribute('aria-label', t('Umgebung'));
  for (const [value, label] of Object.entries({all:'Alle Bereiche', dach:'DACH', emea:'EMEA & Afrika', southamerica:'Südamerika'})) {
    if (value !== 'all' && !allowedWorkspaces.includes(value)) continue;
    const option = element('option', t(label));
    option.value = value;
    workspace.append(option);
  }
  filters.append(workspace);
  const list = element('div');
  list.className = 'connections-list';
  const count = element('p');
  count.setAttribute('role', 'status');
  card.append(filters, count, list);
  count.textContent = t('Wird verarbeitet …');
  const {projects} = await request('/api/editorial/projects');
  const regions = new Intl.DisplayNames([language], {type:'region'});
  const country = project => /^[A-Z]{2}$/.test(project.land) ? regions.of(project.land) : project.land;
  const sorted = [...projects].sort((a, b) => Number(Boolean(b.kontakt)) - Number(Boolean(a.kontakt)) ||
    a.titel.localeCompare(b.titel, language));
  let limit = 24;

  function update() {
    const terms = search.value.trim().toLocaleLowerCase(language).split(/\s+/).filter(Boolean);
    const matches = sorted.filter(project => (workspace.value === 'all' || project.workspace === workspace.value) &&
      terms.every(term => [project.id, project.titel, project.ort, project.kontakt, project.bauherr, country(project)]
        .join(' ').toLocaleLowerCase(language).includes(term)));
    count.textContent = translate(catalog, language, '{count} passende Projekte', {count:matches.length});
    list.replaceChildren();
    for (const project of matches.slice(0, limit)) {
      const row = element('article');
      row.className = 'card connection-project';
      row.append(element('h3', project.titel || project.id),
        element('p', [project.ort, country(project), t(project.workspace === 'dach' ? 'DACH' : 'EMEA & Afrika'),
          project.assigned && t('Im CRM') + ' · ' + project.assigned].filter(Boolean).join(' · ')));
      const contact = [project.kontakt, project.kontaktrolle, project.bauherr].filter(Boolean).join(' · ');
      row.append(element('p', contact || t('Kontakt offen')));
      const route = project.email && sourceLink('Kontaktquelle', project.kontaktquelle)
        ? 'Prüfe die veröffentlichte E-Mail-Adresse. Eine kurze, konkrete Frage zum Projekt ist ein guter Einstieg.'
        : project.kontakt
          ? 'Prüfe zuerst Name und Organisation auf LinkedIn. Bei einer bestehenden Verbindung bietet sich eine kurze Nachricht an.'
          : 'Suche zuerst nach der zuständigen Organisation oder Rolle. Bitte um Weiterleitung an die Projektverantwortlichen.';
      row.append(element('p', t(route)));
      const actions = element('div');
      actions.className = 'actions';
      actions.append(link(project.kontakt ? 'Ansprechpartner auf LinkedIn suchen' : 'Zuständige auf LinkedIn suchen',
        linkedInSearch('people', project.kontakt ? [project.kontakt, project.bauherr || project.ort] :
          [project.kontaktrolle || t('Sportstättenplanung'), project.bauherr || project.ort])));
      if (project.bauherr) actions.append(link('Organisation auf LinkedIn suchen', linkedInSearch('companies', [project.bauherr])));
      actions.append(link('Beiträge zum Projekt suchen', linkedInSearch('content', [project.titel || project.id, project.ort])));
      for (const [label, url] of [['Projektquelle', project.projektquelle], ['Kontaktquelle', project.kontaktquelle]]) {
        const source = sourceLink(label, url);
        if (source) actions.append(source);
      }
      row.append(actions);
      if (data.ai) {
        const output = element('p');
        output.className = 'editorial-text';
        output.setAttribute('role', 'status');
        const draft = button('Kontaktvorschlag erstellen', async () => {
          draft.disabled = true;
          output.textContent = t('Wird verarbeitet …');
          try {
            const result = await request('/api/editorial/project-outreach', {language, text: JSON.stringify(project)});
            output.textContent = result.text;
          } catch (error) { output.textContent = error.message; }
          finally { draft.disabled = false; }
        });
        row.append(draft, output);
      }
      list.append(row);
    }
    if (matches.length > limit) list.append(button('Weitere Projekte anzeigen', () => { limit += 24; update(); }));
  }
  search.value=new URLSearchParams(location.search).get('project') || '';
  search.oninput = workspace.onchange = () => { limit = 24; update(); };
  update();
}

function renderEngagement() {
  const steps=element('ol'); steps.className='engagement-steps';
  for (const label of ['Beiträge finden','Beitrag auswählen','Vorschlag prüfen']) steps.append(element('li',t(label)));
  $('section').append(steps);
  const searchPanel=panel('Engagement · Beiträge finden');
  searchPanel.append(element('p',t('Suche nach Themen, zu denen du einen hilfreichen Beitrag leisten kannst. Die Ergebnisse öffnen sich direkt auf LinkedIn.')));
  const form=element('form');
  const keywords=field(form,'keywords','Stichwörter','text',data.engagement?.keywords || '',true);
  keywords.maxLength=500;
  keywords.placeholder=t('Zum Beispiel: Sporthallenbau, Sportboden, Nachhaltigkeit');
  const modeLabel=element('label',t('Engagement-Modus'));
  const mode=element('select');mode.name='mode';
  for (const [value,label] of [
    ['suggestions','Reaktions- und Kommentarvorschläge'],
    ['automatic_reaction','Automatische Reaktion – nicht verfügbar'],
    ['automatic_reaction_comment','Automatische Reaktion mit Kommentarvorschlag – nicht verfügbar'],
    ['automatic','Vollautomatisch – nicht verfügbar']]) {
    const option=element('option',t(label)); option.value=value; option.disabled=value!=='suggestions';mode.append(option);
  }
  modeLabel.append(mode);form.append(modeLabel);
  const notice=element('p',t('Die aktuelle Anbindung kann keine LinkedIn-Beiträge per Stichwort abrufen oder automatisch darauf reagieren. Kommentare werden hier vorbereitet und von dir auf LinkedIn geprüft und veröffentlicht.'));
  notice.className='engagement-notice';form.append(notice);
  const saved=element('p');saved.setAttribute('role','status');
  submit(form,'Stichwörter speichern',async values=>{
    await request('/api/editorial/engagement-settings',values);
    data.engagement={keywords:values.keywords,mode:values.mode};saved.textContent=t('Stichwörter für dein Konto gespeichert.');
  });
  const search=link('Beiträge auf LinkedIn suchen',linkedInSearch('content',[keywords.value]));
  search.className='button primary engagement-search-link';
  keywords.addEventListener('input',()=>{search.href=linkedInSearch('content',[keywords.value.trim()]);});
  search.onclick=event=>{if (!keywords.reportValidity()) event.preventDefault();};
  form.append(search,saved);searchPanel.append(form);

  const prepare=panel('Engagement · Vorschläge vorbereiten');
  prepare.append(element('p',t('Öffne einen passenden Beitrag auf LinkedIn und füge seinen Text hier ein. Die KI berücksichtigt dein gespeichertes Profil und passende Unternehmensinformationen.')));
  const proposal=element('form');
  const source=field(proposal,'source','Link zum LinkedIn-Beitrag (optional)','url');
  source.placeholder='https://www.linkedin.com/posts/…';source.maxLength=2000;
  const text=field(proposal,'text','Beitragstext von LinkedIn','textarea','',true);text.maxLength=10000;
  const intent=field(proposal,'intent','Was möchtest du beitragen? (optional)','textarea');intent.maxLength=1000;
  const output=element('div');output.className='engagement-result';output.hidden=true;
  const response=field(output,'suggestion','Dein editierbarer Vorschlag','textarea');
  const status=element('p');status.setAttribute('role','status');
  const open=link('Originalbeitrag auf LinkedIn öffnen','https://www.linkedin.com/');open.hidden=true;
  const copy=button('Vorschlag kopieren',async()=>{
    try {await navigator.clipboard.writeText(response.value);status.textContent=t('Kopiert. Prüfe den Text vor dem Veröffentlichen auf LinkedIn.');}
    catch (_) {response.focus();response.select();status.textContent=t('Bitte den markierten Text manuell kopieren.');}
  });
  const actions=element('div');actions.className='actions';actions.append(copy,open);output.append(actions,status);
  const generate=submit(proposal,'Vorschläge erstellen',async values=>{
    let url='';
    if (values.source) {
      const parsed=new URL(values.source);
      if (parsed.protocol!=='https:' || !(parsed.hostname==='linkedin.com' || parsed.hostname.endsWith('.linkedin.com')) || parsed.username || parsed.password) throw new Error(t('Bitte einen gültigen LinkedIn-Link eingeben.'));
      url=parsed.href;
    }
    const result=await request('/api/editorial/engagement',{language,mode:'suggestions',text:JSON.stringify({post:values.text,intent:values.intent,source:url})});
    response.value=result.text;status.textContent=t('Entwurf – noch nicht veröffentlicht.');
    open.hidden=!url;if(url)open.href=url;
    output.hidden=false;response.focus();
  });
  generate.className='primary';generate.disabled=!data.ai;
  if (!data.ai) prepare.append(element('p',t('Für die KI-Funktion fehlt der OpenAI-API-Schlüssel.')));
  prepare.append(proposal,output);
}

function renderHome() {
  const overview=panel('Deine LinkedIn-Übersicht');
  overview.append(element('p',data.linkedin.name || accountName));
  overview.append(element('p',t(data.linkedin.ready ? 'Verbunden' : 'LinkedIn erneut verbinden und Termin speichern.')));
  const upcoming=data.drafts.filter(item=>item.stage==='scheduled' && item.scheduled_at && !item.publish_status)
    .sort((a,b)=>a.scheduled_at-b.scheduled_at);
  const next=panel('Nächster Beitrag');
  if (upcoming.length) {
    const post=upcoming[0];
    next.append(element('h3',post.title),element('p',new Date(post.scheduled_at*1000).toLocaleString(language)),
      element('p',post.text.slice(0,300)),button('Bearbeiten',()=>render('plan',post)));
    if (post.attachments?.length) next.append(mediaGallery(post));
    if (post.scheduled_at*1000<Date.now()) next.append(element('p',t('Termin erreicht – Veröffentlichungsstatus im Redaktionsplan prüfen.')));
  } else next.append(element('p',t('Noch kein Beitrag mit Uhrzeit eingeplant.')));
  const problems=data.drafts.filter(item=>['failed','unknown','reconnect'].includes(item.publish_status));
  if (problems.length) overview.append(element('p',t('Beiträge mit Handlungsbedarf')+': '+problems.length));
  overview.append(button('Redaktionsplan',()=>render('plan')),button('Redaktion · Ideen & Texte',()=>render('compose')));
  const inbox=panel('LinkedIn-Postfach');
  inbox.append(element('p',t('Nachrichten können mit dieser LinkedIn-Anbindung nicht gelesen oder beantwortet werden. Öffne dafür dein LinkedIn-Postfach.')),
    link('LinkedIn-Postfach öffnen','https://www.linkedin.com/messaging/'));
}

function render(section, entry) {
  for (const url of previewUrls) URL.revokeObjectURL(url);
  previewUrls.clear();
  active = section;
  $('section').replaceChildren();
  $('linkedin-heading').textContent = t(labels[section]);
  $('sections').replaceChildren(...Object.entries(labels).map(([key, label]) => {
    const tab = button(label, () => render(key));
    tab.setAttribute('aria-pressed', String(key === section));
    return tab;
  }));
  if (section === 'home') renderHome();
  if (section === 'actions') renderEngagement();
  if (section === 'search') renderSearch();
  if (section === 'knowledge') renderKnowledge(entry);
  if (section === 'compose') {
    const briefing = panel('Redaktion · Ideen & Texte');
    const output = draftForm(panel('Entwurf'), null);
    aiForm(briefing, 'compose', 'Thema, Zielgruppe und Ziel des Beitrags', 'Entwurf erstellen', output);
  }
  if (section === 'plan') renderPlan(entry);
  if (section === 'connections') renderConnections().catch(error => { $('status').textContent = error.message; });
  if (section === 'profile') renderProfile();
  if (section === 'help') renderHelp();
}

async function main() {
  const session = await request('/api/session');
  if (!session.account?.workspaces?.length) {
    location.replace('/');
    return;
  }
  language = session.account.language;
  accountName = session.account.name || '';
  allowedWorkspaces = session.account.workspaces;
  updateAvatar(session.account.linkedinPhoto);
  monitorSession(session.account);
  document.documentElement.lang = language;
  const translations = await fetch('translations.json');
  if (translations.ok) catalog = await translations.json();
  setupNavigation(language);
  $('linkedin-account').textContent=t('Mein Konto');
  $('linkedin-logout').textContent=t('Abmelden');
  $('linkedin-logout').onclick=async () => {
    try { await request('/api/auth/logout',{}); location.replace('/'); }
    catch(error) { $('status').textContent=error.message; }
  };
  const result = new URLSearchParams(location.search).get('connection');
  await reload();
  if (result) {
    history.replaceState(null, '', location.pathname);
    $('status').textContent = t(result === 'connected' ? 'LinkedIn verbunden.' : 'Die LinkedIn-Verbindung konnte nicht hergestellt werden.');
  }
  $('sections').hidden = false;
  setInterval(async () => {
    if (!['home','plan'].includes(active) || $('section').querySelector('form') || document.visibilityState !== 'visible') return;
    try { await reload(); } catch (error) { $('status').textContent = error.message; }
  }, 15000);
}

main().catch(error => { $('status').textContent = error.message; });
