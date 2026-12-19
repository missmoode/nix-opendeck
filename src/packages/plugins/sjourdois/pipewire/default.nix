{
  lib,
  fetchFromGitHub,
  pkg-config,
  pipewire,
  clangStdenv,
  rustPlatform,

  mkRustOpenDeckPlugin,
}:
mkRustOpenDeckPlugin (finalAttrs: {
  pname = "opendeck-sjourdois-pipewire";
  version = "0.7.0";

  src = fetchFromGitHub {
    owner = "sjourdois";
    repo = "opendeck-pipewire";
    tag = "v${finalAttrs.version}";
    hash = "sha256-xmWl6ejVt2RQeYMBe2XPvFKqQkbhkQ81yGrRB/zea3g=";
  };

  pluginId = "fr.jourdois.pipewire.sdPlugin";
  binaryName = "opendeck-pipewire";
  binaryInstallPath = "${clangStdenv.hostPlatform.rust.rustcTarget}/bin/${finalAttrs.binaryName}";

  cargoHash = "sha256-JZnMmElOMNpe81gRqPSuLUwWsb+Fdmi7bQN3mgJ2OA4=";

  stdenv = clangStdenv;

  nativeBuildInputs = [
    pkg-config
    rustPlatform.bindgenHook
  ];

  buildInputs = [
    pipewire
  ];

  licenseFiles = [ "LICENSE" ];

  meta = {
    description = "PipeWire / WirePlumber audio control plugin for OpenDeck";
    homepage = "https://github.com/sjourdois/opendeck-pipewire";
    license = lib.licenses.gpl3Plus;
    platforms = lib.platforms.linux;
  };
})
