{
  description = "LLM Control Center (llm-cc) - Native GTK3 Control Center for local llama.cpp models";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forAllSystems (pkgs: rec {
        llm-cc = pkgs.callPackage ./packaging/nix/default.nix {
          src = self;
          version = "2.0.2";
        };
        default = llm-cc;
      });

      apps = forAllSystems (pkgs: {
        default = {
          type = "app";
          program = "${self.packages.${pkgs.stdenv.hostPlatform.system}.default}/bin/llm-cc";
        };
      });

      overlays.default = final: prev: {
        llm-cc = final.callPackage ./packaging/nix/default.nix {
          src = self;
          version = "2.0.2";
        };
      };

      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell {
          packages = [
            (pkgs.python3.withPackages (ps: [ ps.pygobject3 ]))
            pkgs.gtk3
            pkgs.gobject-introspection
          ];
        };
      });
    };
}
