# Bulle de chat d'Aiko

Petite fenêtre à part (titre `Aiko-bulle`), toujours cliquable. L'avatar, lui,
laisse passer les clics. Le client Electron charge ce dossier depuis
`WAIFU_BUBBLE_DIR` (option `services.waifu.desktop.bubble.dir`).

- `bubble.html` : structure. La zone `.drag` (barre du haut) déplace la fenêtre.
- `bubble.css` : apparence. Couleurs dans `:root`.
- `bubble.js` : logique.
- `preload.js` : API `window.aiko`, à ne pas modifier sans changer le client :
  - `send(texte)` : envoyer un message ;
  - `mic()` : couper / ouvrir le micro ;
  - `interrupt()` : interrompre Aiko ;
  - `hide()` : masquer la bulle ;
  - `onState(cb)` : reçoit `{ lastAI, lastHuman, aiState, micOn }` à chaque changement.

Pour retoucher sans rebuild, pointe l'option vers ton clone :

```nix
services.waifu.desktop.bubble.dir = "/home/wire/nixos-config/waifu/bubble";
```

Ensuite, après chaque modification : `systemctl --user restart waifu-desktop`.
Raccourci Super+Shift+X : afficher / masquer la bulle.
