{
  lib,
  pkgs,
  homeManager,
  module,
  opendeck,
  core,
  starterpack,
  traditionalModule,
  traditionalOpendeck,
}:

let
  mkConfigurationWith =
    selectedModule: options:
    homeManager.lib.homeManagerConfiguration {
      inherit pkgs;
      modules = [
        selectedModule
        {
          home.username = "test";
          home.homeDirectory = if pkgs.stdenv.hostPlatform.isDarwin then "/Users/test" else "/home/test";
          home.stateVersion = "26.05";
          programs.opendeck = options;
        }
      ];
    };

  mkConfiguration = mkConfigurationWith module;
  mkAutostartConfiguration = mkConfigurationWith {
    imports = [ module ];
    xdg.autostart.enable = lib.mkIf pkgs.stdenv.hostPlatform.isLinux true;
  };
  missingXdgAutostart = mkConfiguration {
    enable = true;
    autostart.enable = true;
  };
  disabledXdgAutostart =
    mkConfigurationWith
      {
        imports = [ module ];
        xdg.autostart.enable = false;
      }
      {
        enable = true;
        autostart.enable = true;
      };
  # A lightweight selected package keeps entry generation independent of OpenDeck builds.
  launcher = pkgs.writeShellScriptBin "opendeck" "exit 0";
  managedAutostart =
    mkConfigurationWith
      {
        imports = [ module ];
        xdg.autostart = lib.mkIf pkgs.stdenv.hostPlatform.isLinux {
          enable = true;
          entries = [ otherDesktop ];
          readOnly = true;
        };
      }
      {
        enable = true;
        autostart.enable = true;
        installPackage = false;
        package = launcher;
      };
  defaultAutostart = mkAutostartConfiguration {
    enable = true;
    autostart.enable = true;
    package = launcher;
  };
  otherDesktop = pkgs.writeText "other.desktop" "[Desktop Entry]\nType=Application\nName=Other\nExec=true\n";
  autostartConfig = managedAutostart.config;
  disabledAutostart = mkConfiguration { autostart.enable = true; };
  nativeAutostart = mkConfiguration {
    enable = true;
    settings.autolaunch = true;
  };
  conflictingAutostart = mkAutostartConfiguration {
    enable = true;
    autostart.enable = true;
    settings.autolaunch = true;
  };
  forcedConflict = mkAutostartConfiguration {
    enable = true;
    autostart.enable = true;
    settings.autolaunch = lib.mkForce true;
  };
  noAutostart =
    configuration:
    configuration.config.xdg.autostart.entries == [ ]
    && !(configuration.config.launchd.agents ? opendeck);
  sortedActivation = homeManager.lib.hm.dag.topoSort autostartConfig.home.activation;
  activationNames = map (entry: entry.name) sortedActivation.result;
  precedes =
    a: b:
    lib.elem a activationNames
    && lib.elem b activationNames
    &&
      lib.lists.findFirstIndex (name: name == a) (-1) activationNames
      < lib.lists.findFirstIndex (name: name == b) (-1) activationNames;
  agent = autostartConfig.launchd.agents.opendeck;
  desktopEntries = autostartConfig.xdg.autostart.entries;
  desktop = lib.findFirst (
    entry: lib.hasSuffix "/opendeck-nix.desktop" (toString entry)
  ) null desktopEntries;

  traditionalEnabled = mkConfigurationWith traditionalModule {
    enable = true;
  };

  disabled = mkConfiguration { enable = false; };
  enabled = mkConfiguration { enable = true; };
  pluginsOnly = mkConfiguration {
    enable = true;
    installPackage = false;
    package = core;
    plugins = [ starterpack ];
  };
  noNotifications = mkConfiguration {
    enable = true;
    reloadOnPluginChanges = false;
  };
  pluginRestart = mkConfiguration {
    enable = true;
    restartOnPluginChanges = true;
  };
  settingsRestart = mkConfiguration {
    enable = true;
    settings.updatecheck = false;
    restartOnSettingsChanges = true;
  };
  managedSettings = mkConfiguration {
    enable = true;
    settings = {
      brightness = 75;
      updatecheck = false;
      sleep_timeout_minutes = 0;
      rotation = 90;
      future_toggle = true;
      future_values = [
        0
        "example"
        false
      ];
      future_object = {
        enabled = true;
      };
    };
  };
  nullSettings = mkConfiguration {
    enable = true;
    settings = {
      updatecheck = null;
      future_toggle = null;
    };
  };

  bundledConflict = mkConfiguration {
    enable = true;
    plugins = [ starterpack ];
  };
  duplicatePlugins = mkConfiguration {
    enable = true;
    package = core;
    plugins = [
      starterpack
      starterpack
    ];
  };
  missingPluginId = mkConfiguration {
    enable = true;
    plugins = [ pkgs.hello ];
  };
  invalidBrightness = mkConfiguration {
    enable = true;
    settings.brightness = "bright";
  };
  invalidRotation = mkConfiguration {
    enable = true;
    settings.rotation = 45;
  };
  invalidFutureValue = mkConfiguration {
    enable = true;
    settings.future = _: 42;
  };

  # Home Manager checks assertions before exposing the evaluated config.
  # Trying to inspect config.assertions directly would throw instead.
  evaluationFails = configuration: !(builtins.tryEval configuration.config.home.packages).success;
  settingsEvaluationFails =
    configuration:
    !(builtins.tryEval (builtins.deepSeq configuration.config.home.activation.opendeck.data true))
    .success;

  activation = pluginsOnly.config.home.activation.opendeck.data;
  settingsActivation = managedSettings.config.home.activation.opendeck.data;
  noNotificationActivation = noNotifications.config.home.activation.opendeck.data;
in
assert lib.assertMsg (
  !(disabled.config.home.activation ? opendeck)
) "Disabled OpenDeck module should not create an activation entry";

assert lib.assertMsg (
  !enabled.config.programs.opendeck.autostart.enable
  && enabled.config.programs.opendeck.settings.autolaunch == null
  && noAutostart enabled
  && noAutostart disabled
  && noAutostart disabledAutostart
  && disabledAutostart.config.programs.opendeck.settings.autolaunch == null
) "Autostart must be opt-in and have no effect when OpenDeck is disabled";

assert lib.assertMsg (
  if pkgs.stdenv.hostPlatform.isLinux then
    evaluationFails missingXdgAutostart && evaluationFails disabledXdgAutostart
  else
    !evaluationFails missingXdgAutostart && !evaluationFails disabledXdgAutostart
) "Managed autostart must require explicit XDG autostart enablement only on Linux";

assert lib.assertMsg (
  !enabled.config.xdg.autostart.enable && !disabledAutostart.config.xdg.autostart.enable
) "OpenDeck must not enable the shared XDG autostart facility";

assert lib.assertMsg (
  autostartConfig.programs.opendeck.settings.autolaunch == false
) "Managed autostart must disable native autostart";
assert lib.assertMsg (
  settingsEvaluationFails conflictingAutostart && evaluationFails forcedConflict
) "Contradictory native autostart must fail, including priority overrides";
assert lib.assertMsg (
  nativeAutostart.config.programs.opendeck.settings.autolaunch && noAutostart nativeAutostart
) "Native autostart must remain independently configurable";
assert lib.assertMsg (
  !(lib.elem launcher autostartConfig.home.packages)
) "Autostart must respect installPackage=false";
assert lib.assertMsg (
  sortedActivation ? result
  && precedes "checkOpenDeck" "writeBoundary"
  && precedes "writeBoundary" "opendeck"
) "Autostart activation DAG must remain acyclic";
assert lib.assertMsg (
  if pkgs.stdenv.hostPlatform.isLinux then
    autostartConfig.xdg.autostart.enable
    && autostartConfig.xdg.autostart.readOnly
    && lib.elem otherDesktop desktopEntries
    && lib.length desktopEntries == 2
    && desktop != null
    && !defaultAutostart.config.xdg.autostart.readOnly
    && !(autostartConfig.systemd.user.services ? opendeck)
  else
    autostartConfig.launchd.enable
    && agent.enable
    && agent.domain == "gui"
    && agent.waitForNixStore
    && agent.config.Label == "org.nix-community.home.opendeck"
    &&
      agent.config.ProgramArguments == [
        "/usr/bin/open"
        "-g"
        "${launcher}/Applications/OpenDeck.app"
        "--args"
        "--hide"
      ]
    && agent.config.RunAtLoad
    && !agent.config.KeepAlive
    && agent.config.LimitLoadToSessionType == "Aqua"
    && precedes "opendeck" "setupLaunchAgents"
) "Platform autostart configuration must use the selected package and graphical session";

assert lib.assertMsg (builtins.any (
  p: p.outPath == opendeck.outPath
) enabled.config.home.packages) "Enabled module should install the default package";

assert lib.assertMsg (lib.any (p: p.outPath == traditionalOpendeck.outPath)
  traditionalEnabled.config.home.packages
) "Traditional Home Manager module should install its default package";

assert lib.assertMsg
  (lib.hasInfix "externally-managed-plugins" traditionalEnabled.config.home.activation.opendeck.data)
  "Traditional Home Manager module should provide plugin activation";

assert lib.assertMsg (
  !builtins.any (p: p.outPath == core.outPath) pluginsOnly.config.home.packages
) "installPackage=false should not install OpenDeck";

assert lib.assertMsg (lib.hasInfix starterpack.pluginId activation)
  "Declared plugins should appear in reconciliation";

assert lib.assertMsg (lib.hasInfix "externally-managed-plugins" activation)
  "Activation must maintain plugin ownership state";

assert lib.assertMsg (lib.hasInfix "settings.json" settingsActivation)
  "Managed settings should be reconciled in the same activation";

assert lib.assertMsg (lib.hasInfix ''"brightness":75'' settingsActivation)
  "Known settings should serialize correctly";

assert lib.assertMsg (lib.hasInfix ''"updatecheck":false'' settingsActivation)
  "Explicit false must not be discarded";

assert lib.assertMsg (lib.hasInfix ''"sleep_timeout_minutes":0'' settingsActivation)
  "Explicit zero must not be discarded";

assert lib.assertMsg (lib.hasInfix ''"future_toggle":true'' settingsActivation)
  "Unknown boolean fields should be accepted";

assert lib.assertMsg (lib.hasInfix ''"future_values":[0,"example",false]'' settingsActivation)
  "Unknown list fields should be accepted";

assert lib.assertMsg (lib.hasInfix ''"future_object":{'' settingsActivation)
  "Unknown JSON objects should be accepted";

assert lib.assertMsg (
  !lib.hasInfix ''"autolaunch":'' settingsActivation
) "Unmanaged known settings must not be written";

assert lib.assertMsg (
  !lib.hasInfix "managedSettings=" nullSettings.config.home.activation.opendeck.data
) "Null-only settings should not generate JSON reconciliation";

assert lib.assertMsg (
  !lib.hasInfix "managedSettings=" enabled.config.home.activation.opendeck.data
) "Empty settings should not generate JSON reconciliation";

assert lib.assertMsg (lib.hasInfix "reloadPlugins=true" activation)
  "Plugin reload must remain enabled by default";

assert lib.assertMsg (lib.hasInfix "restartPlugins=false" activation)
  "Plugin restarts must remain disabled by default";

assert lib.assertMsg (lib.hasInfix "restartSettings=false" activation)
  "Settings restarts must be opt-in";

assert lib.assertMsg (
  !lib.hasInfix "isRunning()" noNotificationActivation
) "No notification options should avoid D-Bus probing";

assert lib.assertMsg
  (lib.hasInfix "restartPlugins=true" pluginRestart.config.home.activation.opendeck.data)
  "Plugin restart setting must be propagated";

assert lib.assertMsg
  (lib.hasInfix "restartSettings=true" settingsRestart.config.home.activation.opendeck.data)
  "Settings restart setting must be propagated";

assert lib.assertMsg (evaluationFails bundledConflict)
  "Bundled plugin conflicts should fail validation";

assert lib.assertMsg (evaluationFails duplicatePlugins)
  "Duplicate plugin IDs should fail validation";

assert lib.assertMsg (evaluationFails missingPluginId)
  "Plugins without pluginId must fail validation";

assert lib.assertMsg (settingsEvaluationFails invalidBrightness)
  "Known settings should be type-checked";

assert lib.assertMsg (settingsEvaluationFails invalidRotation)
  "Rotation must be restricted to supported values";

assert lib.assertMsg (settingsEvaluationFails invalidFutureValue)
  "Unknown settings must still be JSON-compatible";

pkgs.runCommand "opendeck-home-manager-evaluation" { } ''
  ${lib.optionalString pkgs.stdenv.hostPlatform.isLinux ''
    test "$(basename ${desktop})" = opendeck-nix.desktop
    test "$(basename ${desktop})" != OpenDeck.desktop
    grep -Fx 'Exec=${launcher}/bin/opendeck --hide' ${desktop}
    grep -Fx 'Name=OpenDeck' ${desktop}
    grep -Fx 'Icon=opendeck' ${desktop}
    grep -Fx 'Terminal=false' ${desktop}
    grep -Fx 'Type=Application' ${desktop}
  ''}
  ${lib.optionalString pkgs.stdenv.hostPlatform.isDarwin ''
    # Use Home Manager's real generated plist, without building OpenDeck.
    mkdir "$TMPDIR/generation"
    (
      out="$TMPDIR/generation"
      ${autostartConfig.home.extraBuilderCommands}
    )
    ${lib.getExe pkgs.python3} - "$TMPDIR/generation/LaunchAgents/${agent.config.Label}.plist" <<'PYTHON'
    import plistlib
    import sys

    with open(sys.argv[1], "rb") as stream:
        agent = plistlib.load(stream)
    assert agent["Label"] == "org.nix-community.home.opendeck"
    assert agent["RunAtLoad"] is True
    assert agent["KeepAlive"] is False
    assert agent["LimitLoadToSessionType"] == "Aqua"
    assert agent["ProgramArguments"] == [
        "/bin/sh", "-c",
        ${builtins.toJSON (
          "/bin/wait4path /nix/store && exec " + lib.escapeShellArgs agent.config.ProgramArguments
        )}
    ]
    PYTHON
  ''}
  touch "$out"
''
