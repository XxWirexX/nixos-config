# Aiko — assistante waifu de bureau (Open-LLM-VTuber + Claude Code)
# Le code vit dans ./waifu (module, agent, patch, config). Ici : les réglages.
#
# Après le rebuild, une seule fois :
#   waifu-setup                  # clone patché + venv + voix (~5 Go, dans ~/.local/share/waifu)
#   systemctl --user start waifu # puis http://127.0.0.1:12393
#   waifu-install-hooks          # optionnel : annonces vocales de tes sessions claude
{ ... }:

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
  };
}
