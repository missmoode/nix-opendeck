{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.programs.opendeck;
  desktopEntry = pkgs.makeDesktopItem {
    name = "opendeck-nix";
    desktopName = "OpenDeck";
    exec = "${cfg.package}/bin/opendeck --hide";
    icon = "opendeck";
    terminal = false;
  };
in
{
  options.programs.opendeck.autostart.enable =
    lib.mkEnableOption "Home Manager-managed OpenDeck autostart at graphical login";

  config = lib.mkIf (cfg.enable && cfg.autostart.enable) (
    lib.mkMerge [
      {
        programs.opendeck.settings.autolaunch = false;
        assertions = [
          {
            assertion = cfg.settings.autolaunch == false;
            message = "programs.opendeck.autostart.enable requires settings.autolaunch = false; do not enable both autostart mechanisms.";
          }
        ];
      }
      (lib.mkIf pkgs.stdenv.hostPlatform.isLinux {
        assertions = [
          {
            assertion = config.xdg.autostart.enable;
            message = "programs.opendeck.autostart.enable requires xdg.autostart.enable = true on Linux.";
          }
        ];
        xdg.autostart.entries = [ "${desktopEntry}/share/applications/opendeck-nix.desktop" ];
      })
      (lib.mkIf pkgs.stdenv.hostPlatform.isDarwin {
        launchd.enable = true;
        launchd.agents.opendeck = {
          enable = true;
          config = {
            ProgramArguments = [
              "/usr/bin/open"
              "-g"
              "${cfg.package}/Applications/OpenDeck.app"
              "--args"
              "--hide"
            ];
            RunAtLoad = true;
            KeepAlive = false;
            LimitLoadToSessionType = "Aqua";
          };
        };
      })
    ]
  );
}
