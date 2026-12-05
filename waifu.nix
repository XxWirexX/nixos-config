# Aiko — assistante waifu de bureau (Open-LLM-VTuber + Claude Code)
# Le code vit dans ./waifu (module, agent, patch, config). Ici : les réglages.
#
# Après le rebuild, une seule fois :
#   waifu-setup                  # clone patché + venv + voix (~5 Go, dans ~/.local/share/waifu)
#   systemctl --user start waifu # puis http://127.0.0.1:12393
#   waifu-install-hooks          # optionnel : annonces vocales de tes sessions claude
{ config, ... }:

{
  imports = [ ./waifu/nix/home-module.nix ];

  services.waifu = {
    enable = true;
    # Cerveau : pkgs.claude-code par défaut, le même que dans home.packages.
    # claudeBin = "/home/wire/.local/bin/claude";

    # Démarre avec la session graphique (ignoré tant que waifu-setup n'a pas tourné).
    autoStart = true;

    # Avatar sur le bureau (client Electron, commande waifu-desktop) : s'ouvre
    # avec le serveur, directement en mode « pet » (transparent sur le bureau).
    # Bascule pet/fenêtre : Super+Shift+A, waifu-desktop-toggle, ou clic droit.
    desktop.enable = true;
    # desktop.autoStart = false;   # pour ne l'ouvrir qu'à la main
    # desktop.startMode = "window"; # pour démarrer en fenêtre classique

    # Skin : Kasane Teto (modèle VTube Studio). Ses fichiers ne sont pas dans ce
    # dépôt public (pas de licence fournie) : dézippe model.zip et place le
    # dossier « VTS Model File/重音テト » ici, puis relance waifu-setup.
    # Sans ce dossier, Aiko garde mao_pro.
    defaultModel = "teto";            # "mao_pro" pour revenir au modèle d'origine
    models.teto = {
      path = "${config.home.homeDirectory}/.local/share/waifu/models/teto";
      model3 = "重音テト.model3.json";
      description = "Kasane Teto (VTube Studio)";
      # Le modèle n'a pas d'expression neutre : "" en génère une vide.
      expressions = [
        ""                                  # 0 neutre
        "Expressions/Star Eye.exp3.json"    # 1 yeux étoilés
        "Expressions/Exp eye.exp3.json"     # 2 yeux plissés
        "Expressions/Cry.exp3.json"         # 3 larmes
        "Expressions/Blush.exp3.json"       # 4 rougit
        "Expressions/Sweat.exp3.json"       # 5 goutte de sueur
        "Expressions/Dizzy.exp3.json"       # 6 yeux en spirale
        "Expressions/Dark Face.exp3.json"   # 7 visage sombre
        "Expressions/Dark Eye.exp3.json"    # 8 yeux noirs
        "Expressions/Love.exp3.json"        # 9 yeux en cœur
      ];
      emotionMap = {
        neutral = 0; joy = 1; smirk = 2; pensive = 2; sadness = 3; shy = 4;
        fear = 5; surprise = 6; anger = 7; disgust = 8; love = 9;
      };
      idleMotions = [ "Motions/IDLE.motion3.json" ];
      lipSync = [ "ParamMouthOpenY" ];
      kScale = 0.3;                         # 0.5 = elle remplit toute la hauteur
      # Le filigrane affiche les conditions du créateur (usage gratuit, non
      # commercial). Son modèle fournit un réglage pour le masquer :
      # expressionParams = [ { Id = "ParamWatermarkOFF"; Value = 1.0; } ];
    };
  };
}
