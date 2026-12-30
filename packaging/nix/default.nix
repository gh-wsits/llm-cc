{ lib
, stdenv
, fetchFromGitHub
, python3
, gtk3
, gobject-introspection
, wrapGAppsHook3
, makeWrapper
, src ? null
, version ? "2.4.0"
}:

let
  pythonEnv = python3.withPackages (ps: [
    ps.pygobject3
  ]);
in
stdenv.mkDerivation rec {
  pname = "llm-cc";
  inherit version;

  src = if src != null then src else fetchFromGitHub {
    owner = "gh-wsits";
    repo = "llm-cc";
    rev = "v${version}";
    hash = lib.fakeHash;
  };

  nativeBuildInputs = [
    gobject-introspection
    wrapGAppsHook3
    makeWrapper
  ];

  buildInputs = [
    gtk3
    pythonEnv
  ];

  dontBuild = true;

  installPhase = ''
    runHook preInstall

    install -d "$out/bin" "$out/share/llm-cc"

    for f in bin/*; do
      [ -f "$f" ] || continue
      n="$(basename "$f")"
      case "$n" in
        *.py) install -m644 "$f" "$out/share/llm-cc/$n" ;;
        *)    install -m755 "$f" "$out/bin/$n" ;;
      esac
    done

    install -m644 ui/llm-cc.ui ui/llm-web.html config/config.example.toml docs/logo.svg "$out/share/llm-cc/"
    install -Dm644 docs/logo.svg "$out/share/icons/hicolor/scalable/apps/llm-cc.svg"
    install -Dm644 share/llm-cc.desktop "$out/share/applications/llm-cc.desktop"
    install -Dm644 share/systemd/llm-web.service "$out/lib/systemd/user/llm-web.service"
    install -Dm644 LICENSE "$out/share/licenses/llm-cc/LICENSE"

    runHook postInstall
  '';

  preFixup = ''
    gappsWrapperArgs+=(
      --prefix PATH : "$out/bin"
      --set LLM_CC_SHARE_DIR "$out/share/llm-cc"
    )
  '';

  meta = with lib; {
    description = "Native GTK3 Control Center for local llama.cpp models and companion AI services";
    homepage = "https://github.com/gh-wsits/llm-cc";
    license = licenses.agpl3Plus;
    platforms = platforms.linux;
    mainProgram = "llm-cc";
  };
}
