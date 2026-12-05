// Logique de la bulle. window.aiko vient de preload.js, R de render.js.
'use strict';
const $ = (id) => document.getElementById(id);
const STATES = {
  idle: '',
  'thinking-speaking': 'réfléchit / parle…',
  listening: 'écoute…',
  waiting: '',
  interrupted: 'interrompue',
  loading: 'chargement…',
};
const VERBS = {
  Edit: 'modifier un fichier', MultiEdit: 'modifier un fichier', Write: 'écrire un fichier',
  NotebookEdit: 'modifier un notebook', Bash: 'lancer une commande', WebFetch: 'ouvrir une page',
  ExitPlanMode: 'passer à l’action avec ce plan',
};

// ------------------------------------------------------------------ saisie
$('form').addEventListener('submit', (e) => {
  e.preventDefault();
  const text = $('text').value.trim();
  if (!text) return;
  window.aiko.send(text);
  $('text').value = '';
});
$('mic').addEventListener('click', () => window.aiko.mic());
$('stop').addEventListener('click', () => window.aiko.interrupt());
$('hide').addEventListener('click', () => window.aiko.hide());
$('move').addEventListener('click', () => window.aiko.moveAvatar());
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (!$('dirs').hidden) $('dirs').hidden = true;
    else window.aiko.interrupt();
  }
});

// --------------------------------------------------------------- affichage
const log = $('log');
let live = false; // canal code connecté : affichage riche
let busy = false;
let aiState = 'idle';
let emotionRe = null;
let seg = null; // segment en cours : { kind, el, text }
let pendingRender = false;
const tools = new Map(); // id d'outil -> carte

const nearBottom = () => log.scrollHeight - log.scrollTop - log.clientHeight < 60;
const scroll = (force) => { if (force || nearBottom()) log.scrollTop = log.scrollHeight; };
const clean = (t) => (emotionRe ? t.replace(emotionRe, '') : t);

function add(node) {
  const stick = nearBottom();
  log.append(node);
  if (stick) log.scrollTop = log.scrollHeight;
  return node;
}


function renderSegment() {
  if (!pendingRender) return;
  pendingRender = false;
  if (!seg) return;
  const stick = nearBottom();
  if (seg.kind === 'text') {
    seg.el.replaceChildren(R.markdown(clean(seg.text).replace(/^\s+/, '')));
  } else {
    seg.body.textContent = seg.text;
  }
  if (stick) log.scrollTop = log.scrollHeight;
}

function endSegment() {
  if (pendingRender) renderSegment();
  seg = null;
}

function append(kind, text) {
  if (!seg || seg.kind !== kind) {
    endSegment();
    if (kind === 'text') {
      seg = { kind, text: '', el: add(R.el('div', 'msg ai')) };
    } else {
      const det = R.el('details', 'thinking');
      det.append(R.el('summary', null, 'réflexion'));
      const body = R.el('div', 'thinking-body');
      det.append(body);
      seg = { kind, text: '', el: add(det), body };
    }
  }
  seg.text += text;
  if (!pendingRender) { pendingRender = true; requestAnimationFrame(renderSegment); }
}

function note(text, cls = '') { add(R.el('div', `note ${cls}`, text)); }

function setBusy(b) {
  busy = b;
  showState();
}
function showState() {
  $('state').textContent = STATES[aiState] || (busy ? 'travaille…' : '');
}

// ----------------------------------------------------------- permissions
function permissionCard(ev) {
  const card = R.el('div', 'perm');
  card.dataset.id = ev.id;
  const title = R.el('div', 'perm-title');
  title.append(I.icon('shield-alert'), R.el('strong', null, 'Claude veut '));
  title.append(VERBS[ev.tool] || `utiliser ${ev.tool}`);
  card.append(title);
  card.append(R.el('div', 'perm-what', R.summary(ev.tool, ev.input)));
  if (ev.description) card.append(R.el('div', 'perm-why', ev.description));
  const d = R.detail(ev.tool, ev.input);
  if (d) { const box = R.el('div', 'perm-detail'); box.append(d); card.append(box); }
  const row = R.el('div', 'perm-buttons');
  const btn = (label, decision, cls, tip) => {
    const b = R.el('button', `pbtn ${cls}`, label);
    b.type = 'button';
    if (tip) b.title = tip;
    b.addEventListener('click', () => {
      row.querySelectorAll('button').forEach((x) => { x.disabled = true; });
      window.aiko.code({ cmd: 'permission', id: ev.id, decision });
    });
    row.append(b);
  };
  btn('Accepter', 'allow', 'yes');
  if (ev.can_remember) btn('Toujours', 'allow_always', 'always', 'Accepter et ne plus demander pour ce genre d’action (cette session)');
  btn('Refuser', 'deny', 'no');
  card.append(row);
  return card;
}

const DECISIONS = {
  allow: ['accepté', 'ok'], allow_always: ['accepté (toujours)', 'ok'],
  deny: ['refusé', 'no'], timeout: ['sans réponse, refusé', 'no'], cancelled: ['annulé', 'no'],
};

// ------------------------------------------------------- barre Claude Code
let status = { cwd: '', home: '', recent: [], modes: [], mode: 'default' };

function showStatus(s) {
  status = { ...status, ...s };
  R.home.path = status.home || '';
  $('bar').hidden = false;
  const name = R.short(status.cwd).split('/').filter(Boolean).pop() || R.short(status.cwd) || '~';
  $('cwd-name').textContent = name;
  $('cwd').title = `Dossier de travail : ${status.cwd}`;
  const sel = $('mode');
  sel.replaceChildren(...status.modes.map((m) => {
    const o = R.el('option', null, m.label);
    o.value = m.id;
    return o;
  }));
  sel.value = status.mode;
  sel.className = `chip mode-${status.mode}`;
  if (Array.isArray(s.emotions) && s.emotions.length) {
    const keys = s.emotions.map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    emotionRe = new RegExp(`\\[(?:${keys.join('|')})\\]\\s?`, 'gi');
  }
  if (typeof s.busy === 'boolean') setBusy(s.busy);
}

$('mode').addEventListener('change', (e) => window.aiko.code({ cmd: 'set_mode', mode: e.target.value }));

function dirsMenu() {
  const m = $('dirs');
  if (!m.hidden) { m.hidden = true; return; }
  const items = [];
  const item = (ico, label, title, fn, cls = '') => {
    const b = R.el('button', `menu-item ${cls}`);
    b.append(I.icon(ico), R.el('span', null, label));
    b.type = 'button';
    b.title = title || '';
    b.addEventListener('click', () => { m.hidden = true; fn(); });
    items.push(b);
  };
  item('map-pin', R.short(status.cwd), 'Dossier actuel', () => {}, 'current');
  for (const d of status.recent || []) {
    item('folder', R.short(d), d, () => window.aiko.code({ cmd: 'set_cwd', path: d }));
  }
  item('folder-open', 'Parcourir…', 'Choisir un autre dossier', async () => {
    const p = await window.aiko.pickDir(status.cwd);
    if (p) window.aiko.code({ cmd: 'set_cwd', path: p });
  });
  item('plus', 'Nouvelle conversation', 'Oublier la conversation de ce dossier', () => window.aiko.code({ cmd: 'new_conversation' }), 'danger');
  m.replaceChildren(...items);
  m.hidden = false;
}
$('cwd').addEventListener('click', dirsMenu);

// --------------------------------------------------------- canal « code »
window.aiko.onCode((ev) => {
  switch (ev.t) {
    case 'connected':
      if (!live) { live = true; log.replaceChildren(); tools.clear(); endSegment(); }
      break;
    case 'disconnected':
      live = false;
      $('bar').hidden = true;
      $('perms').replaceChildren();
      note('Serveur déconnecté, affichage simple.', 'warn');
      break;
    case 'status': showStatus(ev); break;
    case 'clear':
      log.replaceChildren(); tools.clear(); endSegment();
      $('perms').replaceChildren();
      break;
    case 'user':
      endSegment();
      add(R.el('div', 'msg me', ev.text));
      scroll(true);
      setBusy(true);
      break;
    case 'block': endSegment(); break;
    case 'text': append('text', ev.text || ''); break;
    case 'thinking': append('thinking', ev.text || ''); break;
    case 'tool': {
      endSegment();
      const card = add(R.toolCard(ev));
      if (ev.id) tools.set(ev.id, card);
      break;
    }
    case 'tool_result': R.toolResult(tools.get(ev.id), ev); break;
    case 'permission': {
      const card = permissionCard(ev);
      $('perms').append(card);
      card.scrollIntoView({ block: 'nearest' });
      break;
    }
    case 'permission_done': {
      $('perms').querySelector(`[data-id="${CSS.escape(ev.id)}"]`)?.remove();
      const [label, cls] = DECISIONS[ev.decision] || [ev.decision, ''];
      note(`${label}`, `decision ${cls}`);
      break;
    }
    case 'done':
      endSegment();
      setBusy(false);
      if (ev.is_error) note(`Erreur : ${ev.text}`, 'warn');
      break;
    case 'error': note(ev.text, 'warn'); break;
    case 'init': break;
    default: break;
  }
});

// ------------------------------------------- état de l'avatar (voix, micro)
let fallback = null;
let micShown = false;
window.aiko.onState((s) => {
  aiState = s.aiState;
  showState();
  $('mic').classList.toggle('on', !!s.micOn);
  if (micShown !== !!s.micOn) {
    micShown = !!s.micOn;
    I.set($('mic'), micShown ? 'mic' : 'mic-off');
  }
  if (live) return;
  // Sans le canal code : dernière réplique d'Aiko, comme avant.
  if (!fallback || !fallback.isConnected) fallback = add(R.el('div', 'msg ai'));
  fallback.textContent = s.lastAI || '…';
  scroll(true);
});

$('text').focus();
