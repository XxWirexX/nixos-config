// Logique de la bulle. window.aiko vient de preload.js.
const $ = (id) => document.getElementById(id);
const STATES = {
  idle: '',
  'thinking-speaking': 'réfléchit / parle…',
  listening: 'écoute…',
  waiting: '',
  interrupted: 'interrompue',
  loading: 'chargement…',
};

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
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') window.aiko.interrupt();
});

window.aiko.onState((s) => {
  const reply = $('reply');
  reply.textContent = s.lastAI || '…';
  reply.scrollTop = reply.scrollHeight;
  $('state').textContent = STATES[s.aiState] ?? '';
  $('mic').classList.toggle('on', !!s.micOn);
});

$('text').focus();
