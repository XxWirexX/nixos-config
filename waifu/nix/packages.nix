{ pkgs, olv-src, olv-web, olv-desktop, src }:
let
  inherit (pkgs) lib;

  # Arbre Open-LLM-VTuber patché : agent claude_code_agent + config par défaut.
  olv-tree = pkgs.runCommand "open-llm-vtuber-claude" { nativeBuildInputs = [ pkgs.patch ]; } ''
    cp -r ${olv-src} $out
    chmod -R u+w $out
    # Interface web : sous-module git, fourni à part.
    rm -rf $out/frontend
    cp -r ${olv-web} $out/frontend
    chmod -R u+w $out/frontend
    cd $out
    patch -p1 < ${src}/patches/olv-claude-code-agent.patch
    cp ${src}/agent/claude_session.py ${src}/agent/claude_code_agent.py ${src}/agent/code_hub.py \
       src/open_llm_vtuber/agent/agents/
    cp ${src}/config/conf.yaml conf.waifu.yaml
    # Repli CPU de Whisper : WAIFU_ASR_DEVICE (posé par waifu-server) écrase le
    # device de conf.yaml quand les bibliothèques CUDA ne se chargent pas.
    substituteInPlace src/open_llm_vtuber/asr/faster_whisper_asr.py \
      --replace-fail "import numpy as np" "import os
import numpy as np" \
      --replace-fail "device=device," 'device=os.environ.get("WAIFU_ASR_DEVICE") or device,'
  '';

  # Environnement FHS : les roues pip (torch, ctranslate2, onnxruntime) attendent
  # un Linux « classique ». libcuda vient du pilote NVIDIA de NixOS
  # (/run/opengl-driver) ; cuBLAS et cuDNN viennent des roues pip nvidia-*-cu12,
  # alignées sur ce que CTranslate2 (faster-whisper) attend.
  waifu-fhs = pkgs.buildFHSEnv {
    name = "waifu-fhs";
    targetPkgs = p: with p; [
      python312 uv git curl rsync jq
      ffmpeg portaudio libsndfile alsa-lib pipewire libpulseaudio
      stdenv.cc.cc.lib zlib glib libGL espeak-ng
      nodejs # pour les serveurs MCP lancés via npx
    ];
    profile = ''
      export LD_LIBRARY_PATH=/run/opengl-driver/lib''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
      export UV_PYTHON_DOWNLOADS=never
      export UV_PYTHON=/usr/bin/python3.12
    '';
    runScript = "bash";
  };

  # Code à jour, sans écraser la config, les modèles, l'historique ni le venv.
  # -rlpt et pas -a : dans l'env FHS, garder le groupe du store (chgrp) échoue.
  # Fait par waifu-setup ET à chaque démarrage du serveur : après un rebuild,
  # un simple redémarrage du service suffit à prendre le nouveau code.
  syncCode = ''
    rsync -rlpt --chmod=u+w --delete \
      --exclude conf.yaml --exclude models/ --exclude cache/ \
      --exclude chat_history/ --exclude .venv/ --exclude logs/ \
      ${olv-tree}/ "$STATE/"
    [ -f "$STATE/conf.yaml" ] || cp "$STATE/conf.waifu.yaml" "$STATE/conf.yaml"
    # Modèles Live2D personnels (option services.waifu.models), hors dépôt.
    # Juste après la synchro : le --delete ci-dessus efface live2d-models/<nom>
    # et remet le model_dict.json d'origine, il faut les réinstaller à chaque fois.
    if [ -f "$HOME/.config/waifu/models.json" ]; then
      python3 ${src}/nix/install_models.py "$STATE" "$HOME/.config/waifu/models.json" \
        || echo "[modèles] installation échouée, on continue avec le modèle d'origine" >&2
    fi
  '';

  setupInner = pkgs.writeText "waifu-setup-inner.sh" ''
    set -euo pipefail
    STATE="$HOME/.local/share/waifu/olv"
    mkdir -p "$STATE" "$HOME/.config/waifu"
    ${syncCode}
    [ -f "$HOME/.config/waifu/voice-rules.md" ] || \
      install -m644 ${src}/persona/voice-rules.md "$HOME/.config/waifu/voice-rules.md"
    # Voix française Piper (siwis, féminine), une seule fois.
    V="$STATE/models/piper"; mkdir -p "$V"
    base=https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/medium
    for f in fr_FR-siwis-medium.onnx fr_FR-siwis-medium.onnx.json; do
      [ -f "$V/$f" ] || curl -fL --retry 3 -o "$V/$f" "$base/$f"
    done

    cd "$STATE"
    uv sync --frozen
    # Extras absents de pyproject : Whisper (GPU) et Piper.
    uv pip install --python .venv/bin/python \
      faster-whisper piper-tts nvidia-cublas-cu12 'nvidia-cudnn-cu12==9.*'
    echo "Installé dans $STATE. Lance : waifu-server (ou systemctl --user start waifu)"
  '';

  serverInner = pkgs.writeText "waifu-server-inner.sh" ''
    set -euo pipefail
    STATE="$HOME/.local/share/waifu/olv"
    [ -d "$STATE/.venv" ] || { echo "Lance waifu-setup d'abord" >&2; exit 1; }
    ${syncCode}
    echo "waifu : code ${olv-tree}" >&2
    cd "$STATE"
    # cuBLAS/cuDNN : roues pip nvidia-*-cu12 (nvidia/<lib>/lib dans le venv).
    # libcuda : pilote NixOS. Explicite ici, le profil FHS n'est pas lu en non interactif.
    nv_libs=""
    for d in .venv/lib/python3.12/site-packages/nvidia/*/lib; do
      if [ -d "$d" ]; then nv_libs="$nv_libs$PWD/$d:"; fi
    done
    export LD_LIBRARY_PATH="$nv_libs/run/opengl-driver/lib''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    if ! .venv/bin/python -c 'import ctypes
    for l in ("libcuda.so.1", "libcublas.so.12", "libcudnn_ops.so.9"): ctypes.CDLL(l)' 2>/dev/null; then
      echo "waifu : CUDA indisponible (libcuda/cuBLAS/cuDNN), Whisper passe sur CPU" >&2
      export WAIFU_ASR_DEVICE=cpu
    fi
    # .venv/bin/python et pas `uv run` : uv run retirerait les extras.
    exec .venv/bin/python run_server.py
  '';

  waifu-setup = pkgs.writeShellScriptBin "waifu-setup" ''
    exec ${waifu-fhs}/bin/waifu-fhs ${setupInner}
  '';

  waifu-server = pkgs.writeShellScriptBin "waifu-server" ''
    export WAIFU_SESSION=1
    export WAIFU_CLAUDE_BIN="''${WAIFU_CLAUDE_BIN:-${pkgs.claude-code}/bin/claude}"
    exec ${waifu-fhs}/bin/waifu-fhs ${serverInner}
  '';

  waifu-notify = pkgs.writeShellApplication {
    name = "waifu-notify";
    runtimeInputs = [ pkgs.jq pkgs.piper-tts pkgs.pipewire pkgs.libnotify pkgs.coreutils ];
    text = builtins.readFile "${src}/hooks/waifu-notify.sh";
  };

  waifu-install-hooks = pkgs.writeShellApplication {
    name = "waifu-install-hooks";
    runtimeInputs = [ pkgs.jq pkgs.coreutils ];
    text = builtins.readFile "${src}/hooks/install-hooks.sh";
  };
  # Client bureau d'Open-LLM-VTuber (Electron) : avatar transparent sur le bureau
  # (mode « pet », clic droit / icône de la barre pour changer de mode).
  # Lancé avec l'Electron de nixpkgs, en Wayland natif.
  waifu-desktop = pkgs.buildNpmPackage {
    pname = "waifu-desktop";
    version = "1.2.1";
    src = olv-desktop;
    npmDepsHash = "sha256-mhSbqHInLPK/z7eX27NP56E8VxwH82Y0SZvb4SfleBU=";
    # Démarrage en mode pet (WAIFU_START_MODE=pet) + bascule par SIGUSR2.
    patches = [ "${src}/patches/olv-desktop-pet.patch" ];
    makeCacheWritable = true;
    # postinstall = electron-builder install-app-deps : inutile ici (pas de module natif).
    npmFlags = [ "--ignore-scripts" ];
    env.ELECTRON_SKIP_BINARY_DOWNLOAD = "1";
    # app_id Wayland = desktopName : sert aux règles Hyprland et à l'icône.
    postPatch = ''
      ${pkgs.jq}/bin/jq '.desktopName = "waifu-desktop.desktop"' package.json > package.json.new
      mv package.json.new package.json
    '';
    nativeBuildInputs = [ pkgs.makeWrapper ];
    installPhase = ''
      runHook preInstall
      npm prune --omit=dev --ignore-scripts
      app=$out/share/waifu-desktop
      mkdir -p $app $out/bin $out/share/applications $out/share/icons/hicolor/512x512/apps
      cp -r out node_modules package.json resources $app/
      cp resources/icon.png $out/share/icons/hicolor/512x512/apps/waifu-desktop.png
      makeWrapper ${pkgs.electron}/bin/electron $out/bin/waifu-desktop \
        --add-flags $app \
        --add-flags "--ozone-platform-hint=auto --enable-features=WaylandWindowDecorations --enable-wayland-ime"
      # Lanceur du menu : si le service waifu-desktop existe, on le démarre
      # (ou on montre la fenêtre déjà ouverte) au lieu d'ouvrir une 2e instance
      # Electron sans la config du service.
      cat > $out/bin/waifu-desktop-launch <<EOD
    #!${pkgs.runtimeShell}
    if systemctl --user cat waifu-desktop.service >/dev/null 2>&1; then
      if systemctl --user is-active --quiet waifu-desktop.service; then
        exec $out/bin/waifu-desktop
      fi
      exec systemctl --user start waifu-desktop.service
    fi
    exec $out/bin/waifu-desktop "\$@"
    EOD
      chmod +x $out/bin/waifu-desktop-launch
      cat > $out/share/applications/waifu-desktop.desktop <<EOD
    [Desktop Entry]
    Type=Application
    Name=Aiko
    Comment=Assistante waifu (Claude Code) sur le bureau
    Exec=$out/bin/waifu-desktop-launch
    Icon=waifu-desktop
    Categories=Utility;
    EOD
      runHook postInstall
    '';
  };
  # Bascule pet <-> fenêtre du client lancé par le service (sans barre système).
  # Mode fenêtre ou pet : on repasse en mode édition (une fenêtre doit être cliquable).
  waifu-desktop-toggle = pkgs.writeShellScriptBin "waifu-desktop-toggle" ''
    ${waifu-desktop-clicks}/bin/waifu-desktop-clicks edit >/dev/null 2>&1 || true
    exec systemctl --user kill --signal=SIGUSR2 --kill-whom=main waifu-desktop.service
  '';
  # Mode pet : alterne clics traversants <-> édition (déplacer avatar et bulle).
  # Hyprland choisit la fenêtre sous la souris d'après son rectangle entier et
  # ignore la zone de clic Wayland : on bascule donc la propriété no_focus de la
  # fenêtre (hyprctl, config Lua >= 0.55). État gardé dans $XDG_RUNTIME_DIR.
  # `waifu-desktop-clicks edit|through` force un mode.
  waifu-desktop-clicks = pkgs.writeShellScriptBin "waifu-desktop-clicks" ''
    # Lancé aussi par le client (service systemd) : PATH et instance Hyprland
    # peuvent manquer dans cet environnement.
    command -v hyprctl >/dev/null || PATH="$PATH:/run/current-system/sw/bin:/etc/profiles/per-user/$USER/bin"
    if [ -z "''${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then
      d=$(ls -td "''${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"/hypr/*/ 2>/dev/null | head -n1)
      [ -n "$d" ] && export HYPRLAND_INSTANCE_SIGNATURE="$(basename "$d")"
    fi
    state="''${XDG_RUNTIME_DIR:-/tmp}/waifu-clicks"
    case "''${1:-}" in
      edit|through) mode="$1" ;;
      *) if [ "$(cat "$state" 2>/dev/null)" = edit ]; then mode=through; else mode=edit; fi ;;
    esac
    if [ "$mode" = edit ]; then val=0; msg="Aiko : attrape-la et glisse-la, elle laisse repasser les clics quand tu la lâches"
    else val=1; msg="Aiko : clics traversants"; fi
    # l'avatar seulement (la bulle a la même classe mais un autre titre)
    sel='title:^(Open-LLM-Vtuber)$'
    out=$(hyprctl dispatch "hl.dsp.window.set_prop({ prop = \"no_focus\", value = \"$val\", window = \"$sel\" })" 2>&1)
    echo "$mode" > "$state"
    echo "$out"
    hyprctl notify 1 3000 "rgb(ff88cc)" "$msg" >/dev/null 2>&1 || true
  '';
  # Affiche / masque la bulle de chat (fenêtre séparée) du client lancé par le service.
  waifu-desktop-bubble = pkgs.writeShellScriptBin "waifu-desktop-bubble" ''
    exec systemctl --user kill --signal=SIGWINCH --kill-whom=main waifu-desktop.service
  '';
in
{
  inherit waifu-desktop-bubble waifu-desktop waifu-desktop-toggle waifu-desktop-clicks olv-tree waifu-fhs waifu-setup waifu-server waifu-notify waifu-install-hooks;
}
