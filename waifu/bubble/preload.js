// Pont entre la page de la bulle et le client Electron (ne rien mettre d'autre ici).
// API exposée à bubble.js : window.aiko.{send, mic, interrupt, hide, moveAvatar, onState,
// onCode, code, pickDir}
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('aiko', {
  send: (text) => ipcRenderer.send('waifu-bubble-send', String(text)),
  mic: () => ipcRenderer.send('waifu-bubble-mic'),
  interrupt: () => ipcRenderer.send('waifu-bubble-interrupt'),
  hide: () => ipcRenderer.send('waifu-bubble-hide'),
  // Mode « déplacer Aiko » : le perso devient attrapable jusqu'au prochain lâcher.
  moveAvatar: () => ipcRenderer.send('waifu-avatar-move'),
  // état : { lastAI, lastHuman, aiState, micOn }
  onState: (cb) => {
    ipcRenderer.on('waifu-bubble-state', (_e, state) => cb(state));
    ipcRenderer.send('waifu-bubble-ready');
  },
  // Canal « code » (code_hub.py) : un objet { t: ... } par événement.
  onCode: (cb) => {
    ipcRenderer.on('waifu-code-event', (_e, line) => {
      try { cb(JSON.parse(line)); } catch (err) { /* ligne illisible : ignorée */ }
    });
    ipcRenderer.send('waifu-code-ready');
  },
  // Commande vers Claude Code : { cmd: 'permission' | 'set_mode' | 'set_cwd' | 'new_conversation', ... }
  code: (cmd) => ipcRenderer.send('waifu-code-cmd', JSON.parse(JSON.stringify(cmd))),
  // Sélecteur de dossier natif ; renvoie le chemin choisi ou null.
  pickDir: (start) => ipcRenderer.invoke('waifu-pick-dir', start ? String(start) : undefined),
});
