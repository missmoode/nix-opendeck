{ defaultPackage }:
{ ... }:
{
  imports = [
    (import ./options.nix { inherit defaultPackage; })
    ./autostart.nix
    ./settings.nix
    ./activation.nix
  ];
}
