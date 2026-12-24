{
  description = "ScantPaper - GUI to produce PDFs or DjVus from scanned documents";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];

      version = (builtins.fromTOML (builtins.readFile ./pyproject.toml)).project.version;

      perSystem = nixpkgs.lib.genAttrs systems (
        system:
        let
          pkgs = import nixpkgs { inherit system; };
          scantpaper = pkgs.callPackage ./packaging/nix/package.nix {
            inherit version;
            src = self;
          };
        in
        {
          inherit pkgs scantpaper;
        }
      );
    in
    {
      packages = nixpkgs.lib.mapAttrs (_: value: {
        inherit (value) scantpaper;
        default = value.scantpaper;
      }) perSystem;

      checks = nixpkgs.lib.mapAttrs (_: value: {
        inherit (value) scantpaper;
      }) perSystem;

      formatter = nixpkgs.lib.mapAttrs (_: value: value.pkgs.nixfmt) perSystem;
    };
}
