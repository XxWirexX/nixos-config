// Pont entre la page de la bulle et le client Electron (ne rien mettre d'autre ici).
// API exposée à bubble.js : window.aiko.{send, mic, interrupt, hide, onState}
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('aiko', {
  send: (text) => ipcRenderer.send('waifu-bubble-send', String(text)),
  mic: () => ipcRenderer.send('waifu-bubble-mic'),
  interrupt: () => ipcRenderer.send('waifu-bubble-interrupt'),
  hide: () => ipcRenderer.send('waifu-bubble-hide'),
  // état : { lastAI, lastHuman, aiState, micOn }
  onState: (cb) => {
    ipcRenderer.on('waifu-bubble-state', (_e, state) => cb(state));
    ipcRenderer.send('waifu-bubble-ready');
  },
});
