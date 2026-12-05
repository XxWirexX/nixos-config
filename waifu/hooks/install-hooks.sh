#!/usr/bin/env bash
# Ajoute les hooks Stop et Notification de la waifu dans ~/.claude/settings.json,
# sans toucher au reste (copie de sauvegarde à côté). Relançable sans doublon.
set -euo pipefail
settings="$HOME/.claude/settings.json"
hook="${1:-$(command -v waifu-notify || true)}"
[[ -n "$hook" ]] || { echo "waifu-notify introuvable dans le PATH" >&2; exit 1; }
mkdir -p "$(dirname "$settings")"
[[ -f "$settings" ]] || echo '{}' >"$settings"
cp "$settings" "$settings.bak-waifu-$(date +%Y%m%d%H%M%S)"

tmp="$(mktemp)"
# shellcheck disable=SC2016 # $ev et $cmd sont des variables jq
jq --arg cmd "$hook" '
  def add($ev):
    .hooks[$ev] = (
      ((.hooks[$ev] // []) | map(select(any(.hooks[]?; .command | test("waifu-notify")) | not)))
      + [{"hooks": [{"type": "command", "command": $cmd, "timeout": 10}]}]
    );
  .hooks //= {} | add("Stop") | add("Notification")
' "$settings" >"$tmp"
mv "$tmp" "$settings"
echo "Hooks waifu installés dans $settings"
