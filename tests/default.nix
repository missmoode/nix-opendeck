{ self, ... }:

let
  # Test-only Home Manager source, pinned independently of the public flake inputs.
  # Update rev and narHash together when updating the test dependency.
  homeManagerSource =
    (fetchTree {
      type = "github";
      owner = "nix-community";
      repo = "home-manager";
      rev = "8773bc13147634e7cbde7342487fb0ee6b16314c";
      narHash = "sha256-FY7SCS7c+1abJPdoQfHdx0H/oWVH5HOeMYM5kRuYwd4=";
    }).outPath;
in
{
  perSystem =
    {
      config,
      pkgs,
      ...
    }:
    {
      checks =
        (import ./home-manager {
          inherit
            self
            config
            pkgs
            homeManagerSource
            ;
        })
        // (import ./wrap-opendeck {
          inherit config pkgs;
        })
        // {
          traditional-entrypoints = import ./traditional.nix {
            inherit pkgs;
            inherit (pkgs) lib;
          };
        };
    };
}
