{
  description = "Claude-Speak: Claude Code reads its replies aloud with Kokoro TTS";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
      # misaki's Chinese and Japanese phonemizers need these; nixpkgs lacks them.
      pypi = ps: rec {
        proces = ps.buildPythonPackage rec {
          pname = "proces";
          version = "0.1.7";
          pyproject = true;
          build-system = [ ps.setuptools ];
          src = ps.fetchPypi {
            inherit pname version;
            hash = "sha256-cKBdnpc91oX3qQksWL5pWoGBpBHWN5bCEyMv0/3EN3U=";
          };
        };
        cn2an = ps.buildPythonPackage rec {
          pname = "cn2an";
          version = "0.5.24";
          pyproject = true;
          build-system = [ ps.setuptools ];
          dependencies = [ proces ];
          src = ps.fetchPypi {
            inherit pname version;
            hash = "sha256-wnbPxLPJ51ghSEHeWXUC6xeN5QuNomM+00VWT5BwXw4=";
          };
        };
        # Kokoro v1.1's Chinese phonemizer (misaki ZHFrontend) imports it.
        pypinyin-dict = ps.buildPythonPackage rec {
          pname = "pypinyin_dict";
          version = "0.9.0";
          pyproject = true;
          build-system = [ ps.setuptools ];
          dependencies = [ ps.pypinyin ];
          src = ps.fetchPypi {
            inherit pname version;
            hash = "sha256-jEkTlrqhVnMR8ux1nLwVRjjzvO/ccR005T43PjpCn6U=";
          };
        };
        mojimoji = ps.buildPythonPackage rec {
          pname = "mojimoji";
          version = "0.0.13";
          pyproject = true;
          build-system = [ ps.setuptools ps.cython ];
          src = ps.fetchPypi {
            inherit pname version;
            hash = "sha256-Dm0vuiLMi/Eypb3zqWQpbZKHphjQloGhKGjw/VGOQjA=";
          };
        };
      };
      python = pkgs: pkgs.python3.withPackages (ps: let extra = pypi ps; in [
        ps.kokoro
        ps.soundfile
        # misaki's English phonemizer needs it, and would try to pip install it.
        ps.spacy-models.en_core_web_sm
        # Chinese (lang z).
        ps.jieba
        ps.pypinyin
        ps.ordered-set
        extra.cn2an
        extra.pypinyin-dict
        # Japanese (lang j): cutlet with fugashi and the small UniDic.
        ps.pyopenjtalk
        ps.fugashi
        ps.unidic-lite
        ps.jaconv
        extra.mojimoji
      ]);
      # bin/python for the server, and bin/paplay for its Linux audio player.
      serverEnv = pkgs: pkgs.buildEnv {
        name = "claude-speak-server-env";
        paths = [ (python pkgs) pkgs.pulseaudio ];
        pathsToLink = [ "/bin" ];
      };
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
