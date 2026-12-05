# Bulle de chat d'Aiko

Petite fenêtre à part (titre `Aiko-bulle`), toujours cliquable. L'avatar, lui,
laisse passer les clics. Le client Electron charge ce dossier depuis
`WAIFU_BUBBLE_DIR` (option `services.waifu.desktop.bubble.dir`).

- `bubble.html` : structure. La zone `.drag` (barre du haut) déplace la fenêtre.
- `bubble.css` : apparence. Couleurs dans `:root`.
- `bubble.js` : logique.
- `render.js` : rendu des messages de Claude Code (Markdown, blocs de code,
  diffs colorés, cartes d'outils, réflexion repliée). Rien n'est injecté en HTML.
- `preload.js` : API `window.aiko`, à ne pas modifier sans changer le client :
  - `send(texte)` : envoyer un message ;
  - `mic()` : couper / ouvrir le micro ;
  - `interrupt()` : interrompre Aiko ;
  - `hide()` : masquer la bulle ;
  - `moveAvatar()` : rendre le perso attrapable (il repasse en clics traversants dès qu'on le lâche) ;
  - `onState(cb)` : reçoit `{ lastAI, lastHuman, aiState, micOn }` à chaque changement ;
  - `onCode(cb)` : événements de Claude Code (`{ t: 'text' | 'tool' | 'permission' | … }`,
    liste dans `agent/code_hub.py`) ;
  - `code(cmd)` : commande vers Claude Code (`permission`, `set_mode`, `set_cwd`,
    `new_conversation`) ;
  - `pickDir(départ)` : sélecteur de dossier natif, renvoie le chemin ou `null`.

## Claude Code dans la bulle

- **Permissions** : quand Claude veut modifier un fichier ou lancer une commande,
  une carte montre le diff ou la commande avec **Accepter / Toujours / Refuser**.
  Aiko dit « J'ai besoin de ton accord, regarde la bulle. ». Sans réponse en
  10 minutes, c'est refusé. Bulle fermée (client arrêté) = refus immédiat.
- **Niveau** (menu à côté du dossier) : *Lecture seule (plan)*, *Tout demander*,
  *Modifs auto, commandes à valider*. Gardé entre deux redémarrages.
- **Dossier de travail** (📁) : dossiers récents, *Parcourir…* (sélecteur natif),
  *Nouvelle conversation*. Chaque dossier garde sa propre conversation.
- **Voix** : Aiko ne lit que la conversation ; les blocs de code restent dans la
  bulle (« Je t'ai mis le code dans la bulle. »).

Après un `rebuild` : `systemctl --user restart waifu waifu-desktop` (le service
serveur s'appelle `waifu` ; il recopie le nouveau code à chaque démarrage).
Diagnostic : `journalctl --user -u waifu -b | grep -E '\[bulle\]|permissions'`.

Le serveur publie tout ça sur une socket Unix (`$XDG_RUNTIME_DIR/waifu/code.sock`,
droits 0600) que seul le processus principal d'Electron lit : une page web ne
peut pas valider une commande à ta place.

Pour retoucher sans rebuild, pointe l'option vers ton clone :

```nix
services.waifu.desktop.bubble.dir = "/home/wire/nixos-config/waifu/bubble";
```

Ensuite, après chaque modification : `systemctl --user restart waifu-desktop`.
Raccourci Super+Shift+X : afficher / masquer la bulle.
