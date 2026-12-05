# Module Home Manager de la waifu, intégré à nixos-config.
# `inputs.waifu-olv` (source d'Open-LLM-VTuber épinglée) vient du flake système
# via home-manager.extraSpecialArgs.
{ config, lib, pkgs, inputs, ... }:
let
  cfg = config.services.waifu;
  pkgsWaifu = import ./packages.nix {
    inherit pkgs;
    olv-src = inputs.waifu-olv;
    olv-web = inputs.waifu-olv-web;
    src = ../.;
  };
  inherit (lib) mkEnableOption mkOption mkIf types optional;

  # Client « desktop pet » d'Open-LLM-VTuber (Electron), depuis son AppImage.
  petPackage =
    if cfg.pet.appImage == null then null
    else pkgs.appimageTools.wrapType2 {
      pname = "olv-pet";
      version = cfg.pet.version;
      src = cfg.pet.appImage;
    };
in
{
  options.services.waifu = {
    enable = mkEnableOption "Aiko, l'assistante waifu de bureau branchée sur Claude Code";

    claudeBin = mkOption {
      type = types.str;
      default = "${pkgs.claude-code}/bin/claude";
      defaultText = lib.literalExpression ''"''${pkgs.claude-code}/bin/claude"'';
      example = "/home/wire/.local/bin/claude";
      description = ''
        Binaire Claude Code utilisé comme cerveau. Il doit être connecté à ton
        compte (lance `claude` une fois et fais /login). Mets le chemin de ton
        installation habituelle pour partager exactement la même version.
      '';
    };

    autoStart = mkOption {
      type = types.bool;
      default = true;
      description = "Démarrer le serveur avec la session graphique.";
    };

    hooks.enable = mkOption {
      type = types.bool;
      default = true;
      description = ''
        Installe la commande waifu-notify (et waifu-install-hooks) pour que la
        waifu annonce la fin des tâches de tes sessions Claude Code interactives.
        Lance `waifu-install-hooks` une fois pour l'ajouter à ~/.claude/settings.json.
      '';
    };

    pet = {
      appImage = mkOption {
        type = types.nullOr types.path;
        default = null;
        example = lib.literalExpression ''
          pkgs.fetchurl {
            url = "https://github.com/Open-LLM-VTuber/Open-LLM-VTuber-Web/releases/download/v1.2.1/<nom-du-fichier>.AppImage";
            hash = lib.fakeHash;
          }
        '';
        description = "AppImage Linux du client Electron (onglet Releases d'Open-LLM-VTuber-Web).";
      };
      version = mkOption { type = types.str; default = "1.2.1"; };
    };

    hyprland = {
      enable = mkOption {
        type = types.bool;
        default = cfg.pet.appImage != null;
        description = ''
          Écrire les règles de fenêtre Hyprland de l'avatar dans
          ~/.config/waifu/hyprland.conf. Ta config Hyprland vient d'Impasto
          (~/.config/hypr est un lien vers le clone) : ajoute toi-même
          `source = ~/.config/waifu/hyprland.conf` dans ta config pour les charger.
        '';
      };
      legacySyntax = mkOption {
        type = types.bool;
        default = false;
        description = "Hyprland < 0.53 : utiliser windowrulev2 au lieu des blocs windowrule.";
      };
    };
  };

  config = mkIf cfg.enable {
    home.packages =
      [ pkgsWaifu.waifu-setup pkgsWaifu.waifu-server pkgsWaifu.waifu-fhs ]
      ++ optional cfg.hooks.enable pkgsWaifu.waifu-notify
      ++ optional cfg.hooks.enable pkgsWaifu.waifu-install-hooks
      ++ optional (petPackage != null) petPackage;

    systemd.user.services.waifu = {
      Unit = {
        Description = "Aiko — serveur Open-LLM-VTuber + Claude Code";
        After = [ "graphical-session.target" "pipewire.service" ];
        PartOf = [ "graphical-session.target" ];
        # Ne démarre pas (sans erreur) tant que waifu-setup n'a pas été lancé.
        # pyvenv.cfg et pas .venv/bin/python : ce dernier est un lien vers
        # /usr/bin/python3.12, qui n'existe que dans l'env FHS (systemd le voit cassé).
        ConditionPathExists = "%h/.local/share/waifu/olv/.venv/pyvenv.cfg";
      };
      Service = {
        ExecStart = "${pkgsWaifu.waifu-server}/bin/waifu-server";
        Environment = [ "WAIFU_CLAUDE_BIN=${cfg.claudeBin}" ];
        Restart = "on-failure";
        RestartSec = 5;
      };
      Install.WantedBy = optional cfg.autoStart "graphical-session.target";
    };

    systemd.user.services.waifu-pet = mkIf (petPackage != null) {
      Unit = {
        Description = "Aiko — avatar (client Electron)";
        After = [ "waifu.service" ];
        Requires = [ "waifu.service" ];
        PartOf = [ "graphical-session.target" ];
      };
      Service = {
        ExecStartPre = "${pkgs.coreutils}/bin/sleep 4";
        ExecStart = "${petPackage}/bin/olv-pet --ozone-platform=wayland --enable-features=WaylandWindowDecorations";
        Restart = "on-failure";
      };
      Install.WantedBy = optional cfg.autoStart "graphical-session.target";
    };

    xdg.configFile."waifu/hyprland.conf" = mkIf cfg.hyprland.enable {
      text =
        if cfg.hyprland.legacySyntax then ''
          # Aiko — Hyprland < 0.53
          windowrulev2 = float, class:^(open-llm-vtuber.*)$
          windowrulev2 = pin, class:^(open-llm-vtuber.*)$
          windowrulev2 = noblur, class:^(open-llm-vtuber.*)$
          windowrulev2 = noshadow, class:^(open-llm-vtuber.*)$
          windowrulev2 = noborder, class:^(open-llm-vtuber.*)$
          windowrulev2 = noanim, class:^(open-llm-vtuber.*)$
          windowrulev2 = noinitialfocus, class:^(open-llm-vtuber.*)$
          windowrulev2 = move 0 0, class:^(open-llm-vtuber.*)$
          windowrulev2 = size 100% 100%, class:^(open-llm-vtuber.*)$
          bind = SUPER SHIFT, A, exec, systemctl --user restart waifu-pet
        '' else ''
          # Aiko — Hyprland >= 0.53. En mode « pet », le client Electron est une
          # fenêtre transparente plein écran ; ces règles la gardent flottante,
          # épinglée sur tous les espaces, sans bordure ni flou.
          # Vérifie la classe avec `hyprctl clients` et ajuste match:class si besoin.
          windowrule {
            name = waifu-pet
            match:class = ^(open-llm-vtuber.*)$
            float = on
            pin = on
            no_blur = on
            no_shadow = on
            border_size = 0
            no_anim = on
            no_initial_focus = on
            move = 0 0
            size = monitor_w monitor_h
          }
          bind = SUPER SHIFT, A, exec, systemctl --user restart waifu-pet
        '';
    };
  };
}
