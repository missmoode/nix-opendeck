{
  inputs,
  pkgs,
  final ? pkgs,
  lib ? pkgs.lib,
  pluginLib ? null,
}:
let
  # Temporary Nix 2.35 compatibility fix for delegated update scripts.
  # Remove alongside the CI nix-update override once nix-update >= 1.17.0
  # reaches nixos-unstable and the flake's nixpkgs input is updated.
  nix-update = final.nix-update.overridePythonAttrs (old: {
    postPatch = (old.postPatch or "") + ''
      substituteInPlace nix_update/options.py \
        --replace-fail '["nix", "flake", "metadata", "--json"]' \
          '["nix", "flake", "archive", "--json"]'
    '';
  });

  nix-update-script = final.nix-update-script.override { inherit nix-update; };

  denoPkgs = import inputs.deno-nixpkgs {
    system = pkgs.stdenv.buildPlatform.system;
  };

  buildTools = {
    deno = denoPkgs.deno;
  };

  plugins = import ./plugins {
    pkgs = final;

    inherit buildTools;
    pluginLib =
      if pluginLib == null then
        (import ../lib/plugins) (final // { inherit nix-update-script; })
      else
        pluginLib;
  };

  # The only OpenDeck package requiring Rust/Tauri compilation.
  opendeck-core = final.callPackage ./opendeck {
    deno = denoPkgs.deno;
    inherit nix-update-script;
  };

  # Provide the core as a default while allowing callers to override it.
  wrapOpenDeckImpl = final.callPackage ./wrapOpenDeck.nix { };

  wrapOpenDeck =
    args:
    wrapOpenDeckImpl (
      {
        package = opendeck-core;
      }
      // args
    );

  allPlugins = lib.collect lib.isDerivation plugins;

  opendeck = wrapOpenDeck {
    pname = "opendeck";

    plugins = [
      plugins.nekename.starterpack
    ];
  };

  opendeck-with-plugins = wrapOpenDeck {
    pname = "opendeck-with-plugins";

    plugins = lib.filter (plugin: plugin.requiredCommands == [ ] && !(plugin ? udev)) allPlugins;
  };

  opendeck-udev-rules = opendeck-core.udev;
in
{
  packages = {
    inherit
      opendeck
      opendeck-core
      opendeck-with-plugins
      ;

    default = opendeck;
  }
  // lib.optionalAttrs pkgs.stdenv.hostPlatform.isLinux {
    inherit opendeck-udev-rules;
  };

  legacyPackages = {
    inherit wrapOpenDeck;

    opendeck-plugins = lib.recurseIntoAttrs (
      lib.mapAttrs (_: ownerPlugins: lib.recurseIntoAttrs ownerPlugins) plugins
    );
  };

  overlayAttrs = {
    inherit
      opendeck
      opendeck-core
      opendeck-with-plugins
      wrapOpenDeck
      ;

    opendeck-plugins = plugins;
  }
  // lib.optionalAttrs pkgs.stdenv.hostPlatform.isLinux {
    inherit opendeck-udev-rules;
  };
}
