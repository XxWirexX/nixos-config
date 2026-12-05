#!/usr/bin/env bash
# Hook Claude Code : la waifu annonce à voix haute la fin d'une tâche ou une
# demande d'attention dans tes sessions `claude` interactives.
# Branché sur les événements Stop et Notification (voir waifu-install-hooks).
# Dépendances (fournies par Nix) : jq, piper, pw-play, notify-send.
set -euo pipefail

# Pas d'écho pour la session de la waifu elle-même.
[[ "${WAIFU_SESSION:-}" == "1" ]] && exit 0

VOICE="${WAIFU_PIPER_VOICE:-$HOME/.local/share/waifu/olv/models/piper/fr_FR-siwis-medium.onnx}"
input="$(cat)"
event="$(jq -r '.hook_event_name // empty' <<<"$input")"
cwd="$(jq -r '.cwd // empty' <<<"$input")"
project="$(basename "${cwd:-?}")"

case "$event" in
  Stop)
    # Pas d'annonce si un hook Stop a déjà relancé Claude (évite les boucles).
    [[ "$(jq -r '.stop_hook_active // false' <<<"$input")" == "true" ]] && exit 0
    text="C'est bon, j'ai fini sur ${project}."
    ;;
  Notification)
    msg="$(jq -r '.message // empty' <<<"$input")"
    if [[ "$msg" == *permission* ]]; then
      text="Claude a besoin de ton accord sur ${project}."
    else
      text="Hé, Claude t'attend sur ${project}."
    fi
    ;;
  *) exit 0 ;;
esac

notify-send -a "Aiko" "Claude Code · ${project}" "$text" 2>/dev/null || true

if [[ -f "$VOICE" ]]; then
  # En arrière-plan : un hook ne doit jamais bloquer Claude Code.
  (
    tmp="$(mktemp --suffix=.wav)"
    printf '%s' "$text" | piper -m "$VOICE" -f "$tmp" >/dev/null 2>&1 \
      && pw-play "$tmp" >/dev/null 2>&1
    rm -f "$tmp"
  ) </dev/null >/dev/null 2>&1 &
  disown
fi
exit 0
