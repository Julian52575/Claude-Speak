{
  description = "Claude-Speak: Claude Code reads its replies aloud with Kokoro TTS";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
      serverEnv = pkgs: pkgs.python3.withPackages (ps: [
        ps.kokoro
        ps.soundfile
        # misaki's English phonemizer needs it, and would try to pip install it.
        ps.spacy-models.en_core_web_sm
      ]);
    in {
      # The Python the TTS server runs with; the plugin builds it on first use.
      packages = forAll (pkgs: rec {
        server-env = serverEnv pkgs;
        default = server-env;
      });

      devShells = forAll (pkgs: {
        default = pkgs.mkShell {
          packages = [
            (serverEnv pkgs)
            pkgs.typescript
            pkgs.ruff
          ];
          shellHook = ''
            export CLAUDE_SPEAK_DEV=1
          '';
        };
      });
    };
}
