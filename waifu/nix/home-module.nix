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
    olv-desktop = inputs.waifu-olv-desktop;
    src = ../.;
  };
  inherit (lib) mkEnableOption mkOption mkIf types optional optionals;
  # Titre fixe de la fenêtre bulle (doit rester celui de waifu-bubble.ts).
  bubbleTitle = "Aiko-bulle";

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

    desktop = {
      enable = mkOption {
        type = types.bool;
        default = true;
        description = ''
          Client bureau (Electron) : l'avatar dans sa propre fenêtre, ou en mode
          « pet » transparent par-dessus le bureau (menu de l'icône de la barre).
          Commande : waifu-desktop (waifu-desktop-toggle pour changer de mode).
        '';
      };
      autoStart = mkOption {
        type = types.bool;
        default = true;
        description = "Ouvrir le client bureau avec la session graphique (après le serveur).";
      };
      petSize = mkOption {
        type = types.nullOr (types.strMatching "[0-9]+x[0-9]+");
        default = null;
        example = "420x640";
        description = ''
          Taille (LxH) de la fenêtre en mode « pet ». null = tout l'écran, pour
          pouvoir placer l'avatar et la bulle où tu veux (mode édition).
        '';
      };
      bubble = {
        enable = mkOption {
          type = types.bool;
          default = true;
          description = ''
            Bulle de chat dans sa propre petite fenêtre (toujours cliquable),
            l'avatar restant en clics traversants. false = bulle d'origine,
            dessinée dans la fenêtre de l'avatar.
          '';
        };
        dir = mkOption {
          type = types.either types.path types.str;
          default = ../bubble;
          example = "/home/wire/nixos-config/waifu/bubble";
          description = ''
            Dossier de l'interface de la bulle (bubble.html, bubble.css,
            bubble.js, preload.js). Mets le chemin de ton clone pour la
            retoucher sans rebuild : `systemctl --user restart waifu-desktop` suffit.
          '';
        };
        size = mkOption {
          type = types.strMatching "[0-9]+x[0-9]+";
          default = "460x520";
          description = "Taille (LxH) de la fenêtre bulle.";
        };
        position = mkOption {
          type = types.str;
          default = "monitor_w-window_w-40 monitor_h-window_h-80";
          description = ''
            Position de départ (règle Hyprland `move`, « x y », sans espace
            dans chaque expression).
          '';
        };
      };
      startMode = mkOption {
        type = types.enum [ "pet" "window" ];
        default = "pet";
        description = ''
          Mode au démarrage : « pet » = avatar transparent par-dessus le bureau,
          « window » = fenêtre classique. Bascule : waifu-desktop-toggle
          (Super+Shift+A avec les règles Hyprland) ou clic droit sur l'avatar.
        '';
      };
    };

    models = mkOption {
      default = { };
      description = ''
        Modèles Live2D personnels, gardés hors du dépôt (licence) : waifu-setup
        copie `path` dans live2d-models/<nom>/, génère un <nom>.model3.json
        (expressions, mouvement d'attente, lip sync) et l'ajoute à model_dict.json.
        Relance waifu-setup après avoir changé un modèle.
      '';
      type = types.attrsOf (types.submodule {
        options = {
          path = mkOption {
            type = types.str;
            description = "Dossier du modèle (celui qui contient le .model3.json).";
          };
          model3 = mkOption { type = types.str; description = "Nom du .model3.json d'origine."; };
          description = mkOption { type = types.str; default = ""; };
          expressions = mkOption {
            type = types.listOf types.str;
            default = [ ];
            description = ''
              Fichiers .exp3.json, dans l'ordre des index de emotionMap.
              "" = expression neutre (générée, vide).
            '';
          };
          emotionMap = mkOption {
            type = types.attrsOf types.int;
            default = { };
            description = "Balise d'émotion ([joy]…) -> index dans expressions.";
          };
          expressionParams = mkOption {
            type = types.listOf (types.submodule {
              options = {
                Id = mkOption { type = types.str; };
                Value = mkOption { type = types.float; };
                Blend = mkOption { type = types.enum [ "Add" "Multiply" "Overwrite" ]; default = "Add"; };
              };
            });
            default = [ ];
            example = [ { Id = "ParamWatermarkOFF"; Value = 1.0; } ];
            description = "Paramètres ajoutés à toutes les expressions (gardés quelle que soit l'émotion).";
          };
          idleMotions = mkOption { type = types.listOf types.str; default = [ ]; };
          lipSync = mkOption {
            type = types.listOf types.str;
            default = [ "ParamMouthOpenY" ];
            description = "Paramètres que la voix fait bouger (bouche).";
          };
          kScale = mkOption { type = types.float; default = 0.5; description = "Taille de l'avatar."; };
          initialXshift = mkOption { type = types.int; default = 0; };
          initialYshift = mkOption { type = types.int; default = 0; };
        };
      });
    };

    defaultModel = mkOption {
      type = types.nullOr types.str;
      default = null;
      example = "teto";
      description = ''
        Modèle Live2D d'Aiko (nom dans model_dict.json : mao_pro ou un de
        services.waifu.models). Appliqué à conf.yaml par waifu-setup ; s'il n'est
        pas installé (dossier absent), le modèle actuel est gardé.
      '';
    };

    hyprland.enable = mkOption {
      type = types.bool;
      default = cfg.desktop.enable;
      description = ''
        Écrire les règles de fenêtre Hyprland (Lua, >= 0.55) du client bureau dans
        ~/.config/waifu/hyprland.lua. Ta config Hyprland vient d'Impasto
        (~/.config/hypr est un lien vers le clone) : ajoute-y toi-même
        `pcall(dofile, "${config.xdg.configHome}/waifu/hyprland.lua")` (dofile : require lirait le « . » de .config comme un séparateur).
      '';
    };
  };

  config = mkIf cfg.enable {
    home.packages =
      [ pkgsWaifu.waifu-setup pkgsWaifu.waifu-server pkgsWaifu.waifu-fhs ]
      ++ optional cfg.hooks.enable pkgsWaifu.waifu-notify
      ++ optional cfg.hooks.enable pkgsWaifu.waifu-install-hooks
      ++ lib.optionals cfg.desktop.enable [
        pkgsWaifu.waifu-desktop pkgsWaifu.waifu-desktop-toggle pkgsWaifu.waifu-desktop-clicks pkgsWaifu.waifu-desktop-bubble
      ];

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

    # Attend que le serveur réponde (le premier démarrage charge Whisper, ~1 min).
    systemd.user.services.waifu-desktop = mkIf (cfg.desktop.enable && cfg.desktop.autoStart) {
      Unit = {
        Description = "Aiko — avatar sur le bureau (client Electron)";
        After = [ "waifu.service" "graphical-session.target" ];
        BindsTo = [ "waifu.service" ];
        PartOf = [ "graphical-session.target" ];
      };
      Service = {
        ExecStartPre = toString (pkgs.writeShellScript "waifu-wait-server" ''
          rm -f "''${XDG_RUNTIME_DIR:-/tmp}/waifu-clicks"
          for _ in $(seq 180); do
            ${pkgs.curl}/bin/curl -fs -o /dev/null http://127.0.0.1:12393/ && exit 0
            sleep 1
          done
          exit 1
        '');
        ExecStart = "${pkgsWaifu.waifu-desktop}/bin/waifu-desktop";
        Environment = [
          "WAIFU_START_MODE=${cfg.desktop.startMode}"
          # Hyprland ignore la zone de clic (input region) des fenêtres :
          # le passage des clics est géré côté Hyprland par no_focus (voir
          # waifu/hyprland.lua). Electron garde donc toute sa surface cliquable.
          "WAIFU_CLICK_THROUGH=0"
          # Le client repasse en clics traversants après un glisser du perso.
          "WAIFU_CLICKS_CMD=${pkgsWaifu.waifu-desktop-clicks}/bin/waifu-desktop-clicks"
        ] ++ optionals cfg.desktop.bubble.enable [
          "WAIFU_BUBBLE_DIR=${cfg.desktop.bubble.dir}"
          "WAIFU_BUBBLE_SIZE=${cfg.desktop.bubble.size}"
        ] ++ optional (!cfg.desktop.bubble.enable) "WAIFU_BUBBLE=0"
        ++ optional (cfg.desktop.petSize != null) "WAIFU_PET_SIZE=${cfg.desktop.petSize}";
        TimeoutStartSec = 200;
        # Arrêt : SIGTERM au seul processus principal, qui ferme lui-même ses
        # processus GPU/rendu. Avec le défaut (tout le groupe d'un coup), le
        # processus GPU mourait avant le principal : « GPU process isn't
        # usable » puis plantage (SIGTRAP) à chaque arrêt ou redémarrage.
        KillMode = "mixed";
        Restart = "on-failure";
        RestartSec = 5;
      };
      Install.WantedBy = [ "waifu.service" ];
    };

    # Règles Hyprland (syntaxe Lua, Hyprland >= 0.55). En mode « pet » le client
    # prend tout l'écran en transparent ; en mode fenêtre il fait 900x670.
    # Vérifie la classe avec `hyprctl clients` si les règles ne s'appliquent pas.
    xdg.configFile."waifu/models.json".text = builtins.toJSON {
      default = cfg.defaultModel;
      models = cfg.models;
    };

    xdg.configFile."waifu/hyprland.lua" = mkIf cfg.hyprland.enable {
      text = ''
        -- Aiko (waifu) : règles générées par nixos-config/waifu, ne pas modifier ici.
        local waifu = {
          float = true,
          pin = true,
          border_size = 0,
          rounding = 0,
          no_shadow = true,
          no_blur = true,
          no_dim = true,
          no_anim = true,
          decorate = false,
          -- ne vole pas le focus à l'ouverture ; collée en haut à gauche
          no_initial_focus = true,
          -- clics traversants : Hyprland ignore la fenêtre pour la souris et le
          -- clavier (il ne tient pas compte de la zone de clic d'Electron).
          -- Super+Shift+Z l'enlève/le remet (mode édition).
          no_focus = true,
          move = "0 0",
        }
        local function rule(name, match)
          local r = { name = name, match = match }
          for k, v in pairs(waifu) do r[k] = v end
          hl.window_rule(r)
        end
        -- Avatar : reconnu à son titre (la bulle a la même classe, waifu-desktop).
        rule("waifu-desktop-avatar", { title = "^Open-LLM-Vtuber$" })

        -- Bulle de chat : petite fenêtre à part, toujours cliquable (pas de
        -- no_focus), glissable par sa barre du haut. Placée en bas à droite.
        hl.window_rule({
          name = "waifu-desktop-bubble",
          match = { title = "^${bubbleTitle}$" },
          float = true,
          pin = true,
          border_size = 0,
          rounding = 0,
          no_shadow = true,
          no_blur = true,
          no_dim = true,
          no_anim = true,
          decorate = false,
          no_initial_focus = true,
          move = "${cfg.desktop.bubble.position}",
        })
        -- Super+Shift+A : basculer l'avatar entre mode pet (bureau) et fenêtre
        hl.bind("SUPER + SHIFT + A", hl.dsp.exec_cmd("${pkgsWaifu.waifu-desktop-toggle}/bin/waifu-desktop-toggle"))
        -- Super+Shift+Z : alterner clics traversants / édition
        -- (édition = cliquer, glisser l'avatar et la bulle, écrire dans le chat ;
        -- la fenêtre transparente capte alors tous les clics de l'écran)
        hl.bind("SUPER + SHIFT + Z", hl.dsp.exec_cmd("${pkgsWaifu.waifu-desktop-clicks}/bin/waifu-desktop-clicks"))
        -- Super+Shift+X : afficher / masquer la bulle de chat
        hl.bind("SUPER + SHIFT + X", hl.dsp.exec_cmd("${pkgsWaifu.waifu-desktop-bubble}/bin/waifu-desktop-bubble"))
      '';
    };
  };
}
