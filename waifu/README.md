# Aiko : waifu de bureau branchée sur Claude Code (NixOS + Hyprland)

Prototype : avatar Live2D + voix (Whisper / Piper, en local) + cerveau Claude Code
(ton abonnement, via le binaire `claude` officiel en mode `-p` stream-json).
Base : [Open-LLM-VTuber](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber) v1.2.1, patché.

## Contenu

| Chemin | Rôle |
| --- | --- |
| `nix/packages.nix` | env FHS (roues pip CUDA), `waifu-setup`, `waifu-server`, hooks |
| `nix/home-module.nix` | `services.waifu` : service systemd utilisateur, règles Hyprland, client pet |
| `agent/claude_session.py` | session Claude Code persistante (stream-json, interruption, reprise) |
| `agent/claude_code_agent.py` | `AgentInterface` d'Open-LLM-VTuber qui utilise la session |
| `patches/olv-claude-code-agent.patch` | enregistre `claude_code_agent` dans la config et la factory |
| `config/conf.yaml` | config OLV : agent Claude Code, Whisper `fr` sur GPU, Piper `fr_FR-siwis` |
| `persona/voice-rules.md` | règles « parle à l'oral » ajoutées au prompt de Claude Code |
| `hooks/` | `waifu-notify` : la waifu annonce la fin des tâches de tes sessions `claude` |
| `tests/` | test de la session avec un faux `claude` (aucun quota consommé) |

## Installation (dans nixos-config)

Tout est déjà branché : l'input `waifu-olv` dans `flake.nix`, le module
`waifu/nix/home-module.nix` importé par `../waifu.nix` (lui-même importé par `home.nix`),
avec `services.waifu.enable = true`.

```bash
rebuild                          # sudo nixos-rebuild switch --flake ~/nixos-config#nixos
claude                           # si pas encore connecté : /login avec ton compte
waifu-setup                      # clone patché dans ~/.local/share/waifu/olv, voix Piper, venv uv (~5 Go)
systemctl --user start waifu
xdg-open http://127.0.0.1:12393  # interface web
waifu-install-hooks              # optionnel : annonces vocales depuis tes sessions claude
```

Logs : `journalctl --user -u waifu -f`. Le service ne démarre pas tant que
`waifu-setup` n'a pas créé le venv.

## Réglages utiles (`~/.local/share/waifu/olv/conf.yaml`)

- `claude_code_agent.cwd` : dossier où vit la session (ses `CLAUDE.md` s'appliquent).
- `model` : `haiku` pour bavarder vite, `sonnet` par défaut, `opus` pour les grosses tâches.
- `permission_mode` / `allowed_tools` : par défaut elle lit et cherche, mais n'écrit rien.
- `resume: false` pour repartir d'une conversation vierge à chaque démarrage.

## Tester sans quota

```bash
cp -r tests agent /tmp/waifu-test && chmod +x /tmp/waifu-test/tests/fake_claude.py
python3 -I /tmp/waifu-test/tests/test_claude_session.py   # Python standard suffit
```

## Limites connues

- Hyprland : le mode pet d'Electron couvre tout l'écran en transparent. Sous Wayland,
  le « clic à travers sauf sur l'avatar » d'Electron est incomplet : la voix marche,
  mais cliquer sur l'avatar peut demander de repasser en mode fenêtre.
- La classe de fenêtre (`open-llm-vtuber…`) est à vérifier avec `hyprctl clients`.
- Client bureau (`waifu-desktop`, Electron construit depuis Open-LLM-VTuber-Web v1.2.1) :
  il s'ouvre avec le serveur. Mode « pet » transparent via le menu de son icône dans la barre.
  Règles Hyprland (Lua) dans `~/.config/waifu/hyprland.lua`, à charger depuis ta config Impasto avec
  `pcall(dofile, "/home/wire/.config/waifu/hyprland.lua")` (déjà fait dans le fork Impasto).
