{
  lib,
  fetchFromGitHub,
  stdenv,

  mkRustOpenDeckPlugin,
}:

mkRustOpenDeckPlugin (finalAttrs: {
  pname = "opendeck-gdwhisper-tikclock";
  version = "1.1.1";

  src = fetchFromGitHub {
    owner = "GDWhisper";
    repo = "opendeck-tikclock";
    tag = "v${finalAttrs.version}";
    hash = "sha256-p8PcQvo9M1PsaGpB9Dlq5CH9gsgSxQVNUSp9qmT18mY=";
  };

  pluginId = "com.gdwhisper.tikclock.sdPlugin";
  binaryName = "tikclock";

  # The upstream repository keeps the complete plugin bundle here:
  # manifest.json, propertyInspector/, icons/, etc.
  assetsDir = "com.gdwhisper.tikclock.sdPlugin";

  # The manifest expects the platform-specific binary at this exact path.
  binaryInstallPath = "bin/tikclock-${stdenv.hostPlatform.rust.rustcTarget}";

  cargoHash = "sha256-ruKB6JQlWpbZrEsaos58yB/o19O4uNzBH4DSHchWdvQ=";

  licenseFiles = [
    "LICENSE"
  ];

  meta = {
    description = "Digital clock plugin for OpenDeck";
    homepage = "https://github.com/GDWhisper/opendeck-tikclock";
    license = lib.licenses.mit;
    platforms = lib.platforms.linux ++ [ "aarch64-darwin" ];
  };
})
