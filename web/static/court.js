import {translate, monitorSession, setupNavigation} from './drafts.js';

const $ = id => document.getElementById(id);
let language = 'en', catalog = {}, data, active = 'home', selectedCourt = '';
let basket = [];
const t = label => translate(catalog, language, label);
function el(tag, text) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  return node;
}
function button(label, handler) {
  const node = el('button', t(label));
  node.type = 'button';
  node.onclick = handler;
  return node;
}
function field(box, name, label, value = '', type = 'text', required = false) {
  const wrapper = el('label', t(label));
  const input = el(type === 'textarea' ? 'textarea' : 'input');
  if (type !== 'textarea') input.type = type;
  input.name = name;
  input.required = required;
  input.defaultValue = value;
  input.value = value;
  wrapper.append(input);
  box.append(wrapper);
  return input;
}
function select(box, name, label, options, value = '') {
  const wrapper = el('label', t(label));
  const input = el('select');
  input.name = name;
  for (const [key, caption] of options) {
    const option = el('option', caption);
    option.value = key;
    input.append(option);
  }
  if (value) input.value = value;
  wrapper.append(input);
  box.append(wrapper);
  return input;
}
function panel(title) {
  const node = el('section');
  node.className = 'card';
  node.append(el('h2', t(title)));
  $('court-content').append(node);
  return node;
}
function anchor(label, href, external = false) {
  const node = el('a', label);
  node.href = href;
  if (external) { node.target = '_blank'; node.rel = 'noopener noreferrer'; }
  return node;
}
async function api(path, body, options = {}) {
  const response = await fetch(path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : options);
  if (response.status === 401) { location.replace('/?portal=court'); throw new Error(t('Bitte melde dich erneut an.')); }
  let result;
  try { result = await response.json(); }
  catch (_) { throw new Error(t('Der Server konnte die Anfrage nicht verarbeiten.') + ' HTTP ' + response.status); }
  if (!response.ok) throw new Error(t(result.error || 'Die Anfrage ist fehlgeschlagen.'));
  return result;
}
const courtApi = (action, body, options) => api('/api/courts/' + action, body, options);

async function prepareCourtPhoto(file) {
  if (!file || file.size > 20 * 1024 * 1024) throw new Error(t('Bitte ein Foto bis 20 MB auswählen.'));
  const url = URL.createObjectURL(file);
  try {
    const picture = new Image();
    await new Promise((resolve, reject) => { picture.onload=resolve; picture.onerror=reject; picture.src=url; });
    const scale = Math.min(1, 1024 / Math.max(picture.naturalWidth,picture.naturalHeight));
    const canvas = document.createElement('canvas');
    canvas.width=Math.max(1,Math.round(picture.naturalWidth*scale));
    canvas.height=Math.max(1,Math.round(picture.naturalHeight*scale));
    const context=canvas.getContext('2d');
    context.fillStyle='#ffffff'; context.fillRect(0,0,canvas.width,canvas.height);
    context.drawImage(picture,0,0,canvas.width,canvas.height);
    const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',0.88));
    return blob || file;
  } catch (_) {
    return file; // HEIC and other phone encodings can be decoded on the server.
  } finally { URL.revokeObjectURL(url); }
}

function submission(form, label, action) {
  const send = el('button', t(label));
  send.className = 'primary';
  send.type = 'submit';
  form.append(send);
  const feedback = el('p');
  feedback.className = 'form-feedback';
  feedback.setAttribute('role', 'status');
  form.append(feedback);
  form.onsubmit = async event => {
    event.preventDefault();
    send.disabled = true;
    $('court-status').textContent = '';
    feedback.classList.remove('form-error');
    feedback.textContent = t('Wird verarbeitet …');
    try { await action(Object.fromEntries(new FormData(form))); }
    catch (error) {
      feedback.textContent = error.message;
      feedback.classList.add('form-error');
      $('court-status').textContent = error.message;
      feedback.scrollIntoView({block:'nearest'});
    }
    finally { send.disabled = false; if (!feedback.classList.contains('form-error')) feedback.textContent=''; }
  };
}
async function reload() {
  data = await courtApi('data');
  render(active);
}
function contactFields(form, member = {}) {
  field(form, 'name', 'Name', member.name, 'text', true);
  field(form, 'email', 'E-Mail-Adresse', member.email, 'email', true);
  for (const [key, label] of [['company','Organisation'],['phone','Telefon'],['address','Adresse']]) field(form,key,label,member[key]);
}
function chooseCourt(form, courts, required = true) {
  const options = courts.map(item => [item.id, item.name]);
  options.unshift(['', t(required ? 'Court auswählen' : 'Allgemeine Anfrage')]);
  const choice = select(form, 'court', 'Court', options, selectedCourt);
  choice.required = required;
  const preview = el('div');
  function updatePreview() {
    selectedCourt = choice.value;
    const court = courts.find(item => item.id === selectedCourt);
    preview.replaceChildren(...(court?.photo ? [courtPhoto(court)] : []));
  }
  choice.onchange = updatePreview;
  updatePreview();
  form.append(preview);
}
function home(member) {
  const section = panel('Willkommen');
  if (!member) return;
  section.append(el('p', member.name), el('h3', 'Court Buddy'),
    el('p', member.buddyName || t('Noch kein Court Buddy zugeordnet.')));
  if (member.buddyEmail) section.append(anchor(member.buddyEmail, 'mailto:' + encodeURIComponent(member.buddyEmail)));
  if (member.buddyPhone) section.append(el('p'), anchor(member.buddyPhone, 'tel:'+member.buddyPhone.replace(/[^+0-9]/g,'')));
  const actions = el('div');
  actions.className = 'actions';
  for (const [key,label] of [['service','Service'],['courts','YOUR COURTS'],['shop','J-SHOP']]) actions.append(button(label, () => render(key)));
  section.append(actions);
  const registered = panel('Deine Courts');
  if (!member.courts.length) registered.append(el('p', t('Noch keine Courts hinterlegt.')));
  for (const court of member.courts) registered.append(courtRow(court));
}
function service(member) {
  const section = panel('Service');
  const form = el('form');
  chooseCourt(form, member.courts, false);
  field(form, 'message', 'Wie können wir dir helfen?', '', 'textarea', true);
  submission(form, 'Serviceanfrage senden', async values => {
    await courtApi('service', values);
    form.reset();
    $('court-status').textContent = t('Deine Anfrage wurde für den Versand an deinen Court Buddy aufgenommen.');
  });
  section.append(form);
}
function shop(member) {
  const section = panel('J-SHOP');
  section.append(el('p', t('Dein Court Buddy klärt Preis, Verfügbarkeit und Lieferung mit dir.')));
  if (!member.courts.length) {
    section.append(el('p', t('Sobald dein Court angelegt ist, kannst du eine Bestellanfrage senden.')));
    return;
  }
  const form = el('form');
  form.noValidate = true;
  chooseCourt(form, member.courts);
  const products = el('div');
  products.className = 'court-products';
  const cart = el('section');
  cart.className = 'card shop-basket';
  function showBasket() {
    cart.replaceChildren(el('h3', t('Deine Bestellanfrage')+' · '+basket.length));
    if (!basket.length) cart.append(el('p',t('Wähle ein Produkt und füge die gewünschte Menge zu deiner Anfrage hinzu.')));
    for (const [index, item] of basket.entries()) {
      const row = el('div');
      row.append(el('p', item.summary), button('Entfernen', () => { basket.splice(index,1); showBasket(); }));
      if (item.basis) row.append(el('p', item.basis));
      cart.append(row);
    }
  }
  for (const [id, product] of Object.entries(data.catalog)) {
    const productCard = el('article');
    productCard.className = 'card';
    const image = el('img');
    image.src = product.image;
    image.alt = product.name;
    image.loading = 'lazy';
    const productHeader=el('div'); productHeader.className='shop-product-header';
    productHeader.append(image, anchor(product.name, product.page, true));
    productCard.append(productHeader);
    const card=el('details'); card.className='product-options';
    card.append(el('summary',t('Produkt und Menge auswählen')));
    const variant = select(card, id+'variant', id === 'hp800-sport' ? 'Glanzgrad' : 'Farbe', Object.keys(product.variants).map(v => [v,t(v)]));
    const pack = select(card, id+'pack', 'Gebindegröße', []);
    const modes = [['manual',t('Anzahl Gebinde eingeben')]];
    if (product.calculator) modes.push(['area',t('Menge aus Fläche berechnen')]);
    if (product.calculator === 'lines') modes.push(['lines',t('Menge aus Linien berechnen')]);
    const mode = select(card,id+'mode','Mengenbestimmung',modes,
      product.calculator === 'lines' ? 'lines' : product.calculator ? 'area' : 'manual');
    const quantity = field(card,id+'qty','Anzahl Gebinde','1','number');
    const area = field(card,id+'area','Fläche (m²)','','number');
    const coats = select(card,id+'coats','Anzahl Aufträge',[['1','1'],['2','2']]);
    const length = field(card,id+'length','Linienlänge (m)','','number');
    const width = field(card,id+'width','Linienbreite (cm)','5','number');
    for (const input of [quantity,area,length,width]) { input.min='0.01'; input.max='1000000'; input.step='any'; }
    quantity.min='1'; quantity.max='999'; quantity.step='1';
    const result = el('p');
    result.setAttribute('aria-live','polite');
    function visibility() {
      const single = product.calculator === 'lines' || id === 'wb-primer-11' && variant.value === 'Clear';
      if (single) coats.value='1';
      coats.disabled = single;
      quantity.parentElement.hidden = mode.value !== 'manual';
      area.parentElement.hidden = mode.value !== 'area';
      coats.parentElement.hidden = mode.value !== 'area';
      length.parentElement.hidden = width.parentElement.hidden = mode.value !== 'lines';
      result.textContent='';
    }
    function variants() {
      pack.replaceChildren(...product.variants[variant.value].map(size => {
        const option=el('option',size+' L'); option.value=size; return option;
      }));
      visibility();
    }
    variant.onchange=variants;
    mode.onchange=visibility;
    variants();
    if (product.calculator) {
      card.append(el('p', t(product.calculator === 'lines' ? '120 m × 5 cm ≈ 1 L. Flächen: 6–8 m²/L; Gebindeplanung mit 6 m²/L.' :
        product.calculator === 'primer' ? '8 m²/L je Auftrag. Clear: 1 Auftrag; White/Nordic: 1 oder 2 Aufträge.' :
        '10 m²/L je Auftrag. Gebinde inklusive Härter.')));
    }
    function selection() { return {product:id, variant:variant.value, pack:pack.value, mode:mode.value,
      quantity:quantity.value, area:area.value, coats:coats.value, length:length.value, width:width.value}; }
    const add = button('Berechnen und zur Anfrage hinzufügen', async () => {
      add.disabled=true;
      try {
        const estimate = await courtApi('estimate',selection());
        if (basket.length >= 50) throw new Error(t('Maximal 50 Positionen pro Anfrage.'));
        basket.push(estimate);
        result.textContent = estimate.summary + (estimate.litresMax ? ' · '+t('Bedarf ca.')+' '+estimate.litresMin.toFixed(2)+'–'+estimate.litresMax.toFixed(2)+' L' : '');
        showBasket();
      } catch (error) { result.textContent=error.message; }
      finally { add.disabled=false; }
    });
    card.append(add,result);
    productCard.append(card);
    products.append(productCard);
  }
  form.append(products,cart);
  showBasket();
  form.append(el('p',t('Richtwerte ohne zusätzliche Reserve. Es wird auf volle Gebinde aufgerundet. Bitte prüfe die ausgewählten Positionen.')));
  field(form, 'message', 'Hinweise', '', 'textarea');
  submission(form, 'Bestellanfrage senden', async values => {
    if (!values.court) throw new Error(t('Court auswählen'));
    if (!basket.length) throw new Error(t('Wähle mindestens ein Produkt.'));
    await courtApi('order', {court:values.court, message:values.message, selections:basket.map(item=>item.selection)});
    basket=[];
    showBasket();
    $('court-status').textContent = t('Deine Anfrage wurde für den Versand an deinen Court Buddy aufgenommen.');
  });
  section.append(form);
}
function courtPhoto(court) {
  const image = el('img');
  image.src = court.photo;
  image.alt = court.name;
  image.className = 'court-photo';
  image.loading = 'lazy';
  image.onerror = () => {
    const fallback = el('span', t('Foto nicht verfügbar'));
    fallback.className = 'court-photo court-photo-placeholder';
    fallback.title = t('Das Court-Profilbild konnte nicht geladen werden. Bitte die Seite neu laden oder das Foto erneut hochladen.');
    image.replaceWith(fallback);
    $('court-status').textContent = court.name + ': ' + fallback.title;
  };
  return image;
}
function courtIdentity(court) {
  const header = el('div');
  header.className = 'court-identity';
  const photo = court.photo ? courtPhoto(court) : el('span', court.name.slice(0,2).toUpperCase());
  if (!court.photo) photo.className = 'court-photo court-photo-placeholder';
  const info = el('div');
  info.append(el('strong',court.name),el('span',court.location || t('Dein Junckers Court')));
  header.append(photo,info);
  return header;
}
function documentLibrary(court) {
  const library = el('section');
  library.className = 'court-library';
  const heading = el('div'); heading.className='library-heading';
  heading.append(el('h3',t('Dokumentenbibliothek')),el('span',String(court.files.length)));
  library.append(heading);
  if (!court.files.length) { library.append(el('p',t('Hier findest du bald die Unterlagen zu deinem Court.'))); return library; }
  const search = field(library, 'file-search', 'Dokumente durchsuchen', '', 'search');
  search.placeholder=t('Name oder Dateityp');
  const contents=el('div'); library.append(contents);
  function draw() {
    contents.replaceChildren();
    const groups={};
    for(const file of [...court.files].sort((a,b)=>a.name.localeCompare(b.name,language))) {
      if(!file.name.toLowerCase().includes(search.value.toLowerCase())) continue;
      const type=file.name.split('.').pop().toLowerCase();
      const group=['dwg','dxf'].includes(type)?'Zeichnungen & Pläne':['jpg','jpeg','png','webp'].includes(type)?'Bilder':
        ['xlsx','csv'].includes(type)?'Tabellen':type==='zip'?'Archive':'Dokumente';
      (groups[group] ||= []).push({...file,type});
    }
    for(const group of ['Zeichnungen & Pläne','Dokumente','Bilder','Tabellen','Archive']) {
      if(!groups[group]) continue;
      contents.append(el('h4',t(group)));
      const grid=el('div'); grid.className='document-grid';
      for(const file of groups[group]) {
        const link=anchor('', '/api/courts/file?id='+encodeURIComponent(file.id));
        link.className='document-tile';
        const badge=el('span',file.type.toUpperCase()); badge.className='document-type';
        const details=el('div'); details.append(el('strong',file.name),el('small',
          (file.size ? (file.size/1024/1024>=1 ? (file.size/1024/1024).toFixed(1)+' MB' : Math.max(1,Math.ceil(file.size/1024))+' KB')+' · ' : '')+t('Herunterladen')));
        link.append(badge,details,el('span','↓'));
        const tile=el('div'); tile.className='document-entry'; tile.append(link);
        deleteControl(tile,'delete-file',file.id,file.name,'Datei löschen','Diese Datei wird endgültig gelöscht.',court.canDeleteFiles);
        grid.append(tile);
      }
      contents.append(grid);
    }
    if(!Object.keys(groups).length) contents.append(el('p',t('Keine passenden Dokumente.')));
  }
  search.oninput=draw;draw();return library;
}
function courtDetails(box, court, showPhoto = true) {
  if (showPhoto) box.append(courtIdentity(court));
  if(court.details) box.append(el('p', court.details));
  box.append(documentLibrary(court));
}
function courtActions(box,court) {
  const actions=el('div'); actions.className='actions';
  for (const [view,label] of [['service','Service'],['shop','J-SHOP']]) actions.append(button(label,()=>{selectedCourt=court.id;render(view);}));
  box.append(actions);
}
function courtRow(court) {
  const row=el('article'); row.className='court-compact-row';
  const open=button('',()=>{selectedCourt=court.id;render('court');});
  open.className='court-row-open';
  const title=el('span'); title.append(el('strong',court.name),el('small',court.location));
  const photo=court.photo ? courtPhoto(court) : el('span',court.name.slice(0,2).toUpperCase());
  photo.className='court-photo'+(court.photo ? '' : ' court-photo-placeholder');
  open.append(photo,title);
  row.append(open); courtActions(row,court); return row;
}
function customerCourts(member) {
  const list=panel('Deine Courts');
  for (const court of member.courts) list.append(courtRow(court));
  if (!member.courts.length) list.append(el('p',t('Noch keine Courts hinterlegt.')));
}
function customerCourt(member) {
  const court=member.courts.find(item=>item.id===selectedCourt);
  if (!court) {customerCourts(member);return;}
  const section=panel(court.name);
  section.append(button('Zurück zu deinen Courts',()=>render('courts')));
  courtActions(section,court); courtDetails(section,court);
}
function courtForm(box, member, court = {}) {
  const form = el('form');
  field(form,'name','Court-Name',court.name,'text',true);
  field(form,'location','Standort',court.location);
  field(form,'details','Beschreibung',court.details,'textarea');
  submission(form, court.id ? 'Court speichern' : 'Court anlegen', async values => {
    await courtApi('court', {...values, id:court.id || '', member:member.user_id});
    await reload();
  });
  box.append(form);
  if (!court.id) return;
  const photoForm = el('form');
  photoForm.className = 'court-upload-panel';
  photoForm.append(el('h3',t('Court-Profilbild')),el('p',t('Ein Foto pro Court. Ein neues Foto ersetzt das bisherige Profilbild.')));
  const photo = field(photoForm, 'photo', 'Court-Foto (JPG, PNG, WebP oder HEIC, maximal 20 MB)', '', 'file', true);
  photo.accept = 'image/*,.heic,.heif';
  submission(photoForm, court.photo ? 'Court-Foto ersetzen' : 'Court-Foto hochladen', async () => {
    const attachment = await prepareCourtPhoto(photo.files[0]);
    await courtApi('photo?id=' + encodeURIComponent(court.id), null, {method:'PUT',
      headers:{'Content-Type':attachment.type}, body:attachment});
    await reload();
    $('court-status').textContent = t('Court-Profilbild gespeichert.') + ' ' + court.name;
  });
  box.append(photoForm);
  if (court.photo) deleteControl(photoForm,'delete-photo',court.id,court.name,'Profilbild löschen','Das Profilbild dieses Courts wird endgültig gelöscht.',court.canDeleteFiles);
  const upload = el('form');
  upload.className = 'court-upload-panel';
  upload.append(el('h3',t('Dokumente hinzufügen')));
  const file = field(upload, 'file', 'Datei hinzufügen', '', 'file', true);
  file.accept = '.pdf,.jpg,.jpeg,.jfif,.png,.webp,.heic,.heif,.dwg,.dxf,.docx,.xlsx,.zip';
  submission(upload, 'Datei hochladen', async () => {
    const attachment = file.files[0];
    await courtApi('file?court=' + encodeURIComponent(court.id), null, {method:'PUT',
      headers:{'Content-Type':attachment.type || 'application/octet-stream','X-File-Name':encodeURIComponent(attachment.name)},body:attachment});
    await reload();
  });
  box.append(upload);
}
function staffOptions() { return data.staff.filter(item => item.buddy).map(item => [item.id, item.name + ' · ' + item.email]); }
function deleteControl(box, action, id, name, label, warning, allowed = data.admin) {
  if (!allowed) return;
  const remove = button(label, async () => {
    const confirmation = prompt(t(warning) + '\n\n' + t('Gib zur Bestätigung den Namen ein:') + '\n' + name);
    if (confirmation === null) return;
    if (confirmation !== name) { $('court-status').textContent = t('Der Name stimmt nicht überein. Es wurde nichts gelöscht.'); return; }
    remove.disabled = true;
    try {
      await courtApi(action, {id,confirmation});
      await reload();
      $('court-status').textContent = t('Gelöscht.');
    } catch (error) { $('court-status').textContent = error.message; }
    finally { remove.disabled = false; }
  });
  remove.className = 'danger';
  box.append(remove);
}
function management() {
  if (data.isBuddy) {
  const contact=panel('Court Buddy · Telefon');
  const contactForm=el('form'); field(contactForm,'phone','Telefon',data.buddyPhone,'tel');
  submission(contactForm,'Speichern',async values=>{await courtApi('buddy-contact',values);await reload();});
  contact.append(contactForm);
  }
  if (!data.admin) customerInvitation();
  if (!data.members.length) panel('Noch keine Court Member zugeordnet.');
  for (const member of data.members) {
    const section = panel(member.name);
    const form = el('form');
    contactFields(form, member);
    if (data.admin) select(form, 'buddy', 'Court Buddy', [['',t('Wähle einen aktiven Court Buddy.')], ...staffOptions()], member.buddy).required = true;
    submission(form, 'Kontaktdaten speichern', async values => {
      await courtApi('member', {...values, buddy:Number(values.buddy), id:member.user_id});
      await reload();
    });
    section.append(form);
    section.append(button('Neuen Einladungslink erstellen', () => {
      invitation('renew-invite', {id:member.user_id}).catch(error => {
        $('court-status').textContent = error.message;
      });
    }));
    for (const court of member.courts) {
      const details = el('details');
      const title = el('summary');
      title.append(courtIdentity(court));
      details.append(title);
      courtDetails(details, court, false);
      courtForm(details, member, court);
      deleteControl(details,'delete-court',court.id,court.name,'Court löschen','Dieser Court und alle zugehörigen Dateien werden endgültig gelöscht.');
      section.append(details);
    }
    const add = el('details');
    add.append(el('summary', t('Court anlegen')));
    courtForm(add, member);
    section.append(add);
    deleteControl(section,'delete-member',member.user_id,member.name,'Court Member löschen','Dieses Kundenkonto, alle zugehörigen Courts, Dateien und offenen Court-Anfragen werden endgültig gelöscht.');
  }
}
function invitation(action, values) {
  return courtApi(action, values).then(async result => {
    try { await reload(); }
    catch (error) { $('court-status').textContent = error.message; }
    const section = panel('Einladungslink');
    $('court-content').prepend(section);
    section.append(el('p', t('Gib den Link sicher an die eingeladene Person weiter. Er gilt 72 Stunden.')));
    section.append(el('p', t('Der Link wird nicht automatisch per E-Mail versendet. Kopiere ihn und sende ihn an die eingeladene Person.')));
    const link = field(section, 'invite', 'Einladungslink', result.invite);
    link.readOnly = true;
    const draftButton = button('KI-Einladung für Outlook vorbereiten', async () => {
      draftButton.disabled = true;
      $('court-status').textContent = t('Einladung wird formuliert …');
      try {
        const draft = await courtApi('invitation-draft', {id:result.id});
        const wording = {
          de:['Deine Einladung zu Junckers', 'Über diesen Link kannst du dein Passwort festlegen. Der Link gilt 72 Stunden:', 'Viele Grüße'],
          en:['Your invitation to Junckers', 'Use this link to set your password. The link is valid for 72 hours:', 'Best regards'],
          da:['Din invitation til Junckers', 'Brug dette link til at oprette din adgangskode. Linket er gyldigt i 72 timer:', 'Venlig hilsen'],
        }[draft.language] || ['Your invitation to Junckers', 'Use this link to set your password. The link is valid for 72 hours:', 'Best regards'];
        const subject = field(section, 'subject', 'Betreff', wording[0]);
        const body = field(section, 'body', 'Einladung prüfen und bearbeiten',
          draft.intro + '\n\n' + wording[1] + '\n' + result.invite + '\n\n' + wording[2] + '\nJunckers', 'textarea');
        body.rows = 12;
        section.append(button('In Outlook / E-Mail-App öffnen', () => {
          location.href = 'mailto:' + encodeURIComponent(draft.email) + '?subject=' + encodeURIComponent(subject.value) + '&body=' + encodeURIComponent(body.value);
        }));
        section.append(button('E-Mail-Text kopieren', async () => {
          try { await navigator.clipboard.writeText(subject.value + '\n\n' + body.value); }
          catch (_) { body.focus(); body.select(); }
        }));
        section.append(el('p', t('Öffnet dein Standard-Mailprogramm. Stelle Outlook als Standard ein. Erst dort auf Senden klicken.')));
        section.append(el('p', t('Wähle in Outlook courtbuddy@sposearch.de als Absender. Das Postfach muss dort eingerichtet sein.')));
        $('court-status').textContent = t('Entwurf bereit. Noch keine E-Mail versendet.');
        draftButton.hidden = true;
      } catch (error) { $('court-status').textContent = error.message; }
      finally { draftButton.disabled = false; }
    });
    section.append(draftButton);
    section.append(button('Link kopieren', async () => {
      try {
        await navigator.clipboard.writeText(result.invite);
        $('court-status').textContent = t('Link kopiert.');
      } catch (_) { link.focus(); link.select(); }
    }));
    section.scrollIntoView({behavior:'smooth', block:'start'});
    link.focus({preventScroll:true});
    link.select();
  });
}
function customerInvitation() {
  const section = panel('Court Member einladen');
  const form = el('form');
  contactFields(form);
  select(form,'language','Sprache',[['en','English'],['de','Deutsch'],['da','Dansk']],language);
  submission(form, 'Einladungslink erstellen', values => invitation('invite-customer', values));
  section.append(form);
}
function administration() {
  for (const buddy of data.staff.filter(item=>item.buddy)) {
    const contact=panel(buddy.name+' · Court Buddy');
    const form=el('form'); field(form,'phone','Telefon',buddy.phone,'tel');
    submission(form,'Speichern',async values=>{await courtApi('buddy-contact',{...values,id:buddy.id});await reload();});
    contact.append(form);
  }
  const existing = panel('Bestehenden JSCAN-Nutzer als Court Buddy zuordnen');
  const form = el('form');
  select(form, 'id', 'JSCAN-Nutzer', [['',t('JSCAN-Nutzer')], ...data.staff.filter(item => !item.buddy).map(item => [item.id,item.name])]).required = true;
  submission(form, 'Court Buddy zuordnen', async values => {
    await courtApi('buddy', {id:Number(values.id)});
    await reload();
  });
  existing.append(form);
  for (const customer of [false,true]) {
    const section = panel(customer ? 'Court Member einladen' : 'Court Buddy anlegen');
    const invite = el('form');
    if (customer) contactFields(invite);
    else {
      field(invite,'name','Name','','text',true);
      field(invite,'email','E-Mail-Adresse','','email',true);
      select(invite,'workspace','Umgebung',[['dach','DACH'],['emea',t('EMEA & Afrika')],['southamerica',t('Südamerika')]]);
    }
    select(invite,'language','Sprache',[['en','English'],['de','Deutsch'],['da','Dansk']],language);
    if (customer) select(invite, 'buddy', 'Court Buddy', [['',t('Wähle einen aktiven Court Buddy.')], ...staffOptions()]).required = true;
    submission(invite, 'Einladungslink erstellen', values => invitation(customer ? 'invite-customer' : 'invite-buddy',
      {...values,buddy:Number(values.buddy)}));
    section.append(invite);
  }
}
function render(view) {
  active = view;
  const labels = data.customer ? {home:'Startseite', service:'Service', courts:'YOUR COURTS', shop:'J-SHOP'} :
    {manage:'Court Member', ...(data.admin ? {admin:'Administration'} : {})};
  $('court-heading').textContent = t(view==='court' ? 'Dein Court' : labels[view]);
  $('court-content').replaceChildren();
  $('court-nav').replaceChildren(...Object.entries(labels).map(([key,label]) => {
    const node=button(label,()=>render(key));
    node.setAttribute('aria-pressed',String(key===view));
    return node;
  }));
  const help = anchor(t('Hilfe'), '/' + ({de:'hilfe.html',en:'help.html',da:'hjaelp.html'}[language] || 'help.html') + '#court-start');
  help.className = 'button';
  $('court-nav').append(help);
  const member = data.members[0];
  if (view === 'home') home(member);
  if (view === 'service' && member) service(member);
  if (view === 'courts' && member) customerCourts(member);
  if (view === 'court' && member) customerCourt(member);
  if (view === 'shop' && member) shop(member);
  if (view === 'manage') management();
  if (view === 'admin') administration();
}
async function main() {
  const {account} = await api('/api/session');
  if (!account) { location.replace('/?portal=court'); return; }
  if (!account.courtMember && !account.courtManager) { location.replace('/?view=radar'); return; }
  language = account.language || 'en';
  document.documentElement.lang = language;
  catalog = await api('/translations.json');
  setupNavigation(language);
  monitorSession(account);
  $('jscan').hidden = account.courtMember;
  $('logout').textContent = t('Abmelden');
  $('logout').onclick = async () => {
    try { await api('/api/auth/logout', {}); location.replace(account.courtMember ? '/?portal=court' : '/'); }
    catch (error) { $('court-status').textContent = error.message; }
  };
  active = account.courtMember ? 'home' : account.admin && location.search.includes('view=admin') ? 'admin' : 'manage';
  await reload();
}
main().catch(error => { $('court-status').textContent = error.message; });
