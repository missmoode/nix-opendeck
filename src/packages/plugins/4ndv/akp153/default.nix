{
  lib,
  fetchFromGitHub,
  stdenv,
  nix-update-script,

  mkRustOpenDeckPlugin,
}:

mkRustOpenDeckPlugin (finalAttrs: {
  pname = "opendeck-4ndv-akp153";
  version = "0.12.1";

  src = fetchFromGitHub {
    owner = "4ndv";
    repo = "opendeck-akp153";
    tag = "v${finalAttrs.version}";
    hash = "sha256-YGElrMbhvhd+LJEX4pduPhzH9XIAl6AHTUVTKatBX6g=";
  };

  cargoHash = "sha256-yFXAu3H7liV8qDn1Va3sdSyZXmYuwYNDUe64TG2TExs=";

  pluginId = "st.lynx.plugins.opendeck-akp153.sdPlugin";
  binaryName = "opendeck-akp153";

  # Upstream uses fixed platform filenames rather than target triples.
  binaryInstallPath =
    if stdenv.hostPlatform.isDarwin then "opendeck-akp153-mac" else "opendeck-akp153-linux";

  assetsDir = null;

  postInstall = ''
    install -Dm644 manifest.json "$plugin/manifest.json"

    mkdir -p "$plugin/assets"
    cp -a assets/. "$plugin/assets/"
  '';

  udevRules = {
    "40-opendeck-akp153.rules" = "${finalAttrs.src}/40-opendeck-akp153.rules";
  };

  licenseFiles = [ "LICENSE" ];

  meta = {
    description = "Ajazz AKP153 and Mirabox HSV293S-family device support for OpenDeck";
    homepage = "https://github.com/4ndv/opendeck-akp153";
    license = lib.licenses.gpl3Only;
    platforms = lib.platforms.linux ++ [ "aarch64-darwin" ];
  };

  passthru.updateScript = nix-update-script {
    extraArgs = [
      "--flake"
      "--use-github-releases"
    ];
  };
})
