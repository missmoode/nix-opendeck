{
  lib,
  fetchFromGitHub,
  jq,

  mkNpmOpenDeckPlugin,
}:

mkNpmOpenDeckPlugin (finalAttrs: {
  pname = "opendeck-cgiesche-homeassistant";
  version = "3.9.0";

  src = fetchFromGitHub {
    owner = "cgiesche";
    repo = "streamdeck-homeassistant";
    tag = finalAttrs.version;
    hash = "sha256-029V9I8q1DiMRjgkvlOJFFcaRbr8jGJraEZsG1iTwCI=";
  };

  pluginId = "de.perdoctus.streamdeck.homeassistant.sdPlugin";
  pluginDir = "build/de.perdoctus.streamdeck.homeassistant.sdPlugin";

  npmDepsHash = "sha256-4aRkoZx4jjK9cBPOjB2/Rl3g1pXCfpjiOPyZQ6lzpd8=";

  licenseFiles = [
    "LICENSE"
  ];

  nativeBuildInputs = [ jq ];

  postInstall = ''
    jq --arg version "${finalAttrs.version}" \
      '.Version = $version' \
      "$plugin/manifest.json" > "$plugin/manifest.json.tmp"

    mv "$plugin/manifest.json.tmp" "$plugin/manifest.json"
  '';

  meta = {
    description = "Home Assistant plugin for Elgato Stream Deck";
    homepage = "https://github.com/cgiesche/streamdeck-homeassistant";
    license = lib.licenses.mit;
    platforms = lib.platforms.linux ++ [ "aarch64-darwin" ];
  };
})
