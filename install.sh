#!/usr/bin/env bash
# kymoFLARE v0.1-beta | clean user-space installer for Ubuntu.
set -Eeuo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
DEST="${KYMOFLARE_INSTALL_DIR:-$HOME/kymoFLARE}"
DESKTOP=1
SKIP_DEPS=0
for arg in "$@"; do
    case "$arg" in
        --no-desktop) DESKTOP=0 ;;
        --skip-deps) SKIP_DEPS=1 ;; # only for offline/test environments with existing deps
        --help|-h)
            echo 'Usage: ./install.sh [--no-desktop] [--skip-deps]'
            echo 'Default destination: ~/kymoFLARE (override KYMOFLARE_INSTALL_DIR).'
            exit 0 ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done
if [[ -L "$DEST" ]]; then echo 'Refusing symlink as installation root' >&2; exit 1; fi
if [[ "$SRC" == "$DEST" || "$SRC" == "$DEST/"* ]]; then
    echo 'Run installer from a separate source directory, not inside installation.' >&2; exit 1
fi
python3 - <<'PY'
import sys
if sys.version_info<(3,11):raise SystemExit('Python 3.11+ required')
print('Python:',sys.version.split()[0])
PY
for file in "$SRC/flamefront/gui.py" "$SRC/requirements.txt" "$SRC/flamefront/branding/icons/kymoflare.svg"; do
    [[ -f "$file" ]] || { echo "Missing source: $file" >&2; exit 1; }
done
mkdir -p "$DEST/workspace" "$DEST/backups"
if [[ ! -x "$DEST/.venv/bin/python" ]]; then
    echo '[1/5] Creating isolated Python environment...'
    python3 -m venv "$DEST/.venv" || {
        echo 'Install python3-venv with: sudo apt install python3-venv' >&2
        exit 1
    }
fi
if [[ "$SKIP_DEPS" == 0 ]]; then
    echo '[2/5] Installing application dependencies in .venv...'
    "$DEST/.venv/bin/python" -m pip install -r "$SRC/requirements.txt" || {
      echo 'Dependency installation failed. Source application was not replaced.' >&2
      exit 1
    }
else
    echo '[2/5] Dependencies skipped at user request; use only if already installed.'
fi

echo '[3/5] Installing source with reversible backup...'
python3 - "$SRC" "$DEST" <<'PY'
from pathlib import Path
from datetime import datetime,timezone
import sys,shutil,uuid
src,dst=(Path(x).resolve() for x in sys.argv[1:])
stage=dst/('.app_staging_'+uuid.uuid4().hex[:10]); app=dst/'app'
backup=None
try:
    stage.mkdir(parents=True)
    for name in ['flamefront','scripts','examples']:
        shutil.copytree(src/name,stage/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name in ['LICENSE','README.md','NOTICE.md','CITATION.cff','requirements.txt','pyproject.toml','CHANGELOG.md']:
        shutil.copy2(src/name,stage/name)
    if app.exists():
        backup=dst/'backups'/('app_'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'_'+uuid.uuid4().hex[:5])
        app.rename(backup)
        print('  Previous code saved at:',backup)
    stage.rename(app)
    print('  Installed code at:',app)
except Exception:
    if stage.exists():shutil.rmtree(stage)
    if backup is not None and backup.exists() and not app.exists():backup.rename(app)
    raise
PY

echo '[4/5] Creating launcher...'
cat > "$DEST/iniciar.sh" <<'LAUNCH'
#!/usr/bin/env bash
set -Eeuo pipefail
BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
export KYMOFLARE_HOME="$BASE"
cd "$BASE/app"
exec "$BASE/.venv/bin/python" -m flamefront "$@"
LAUNCH
chmod +x "$DEST/iniciar.sh"

if [[ "$DESKTOP" == 1 ]]; then
    echo '[5/5] Registering desktop entry and themed icons...'
    DESKTOP_DIR="$HOME/.local/share/applications"
    mkdir -p "$DESKTOP_DIR"
    for size in 16 24 32 48 64 96 128 256 512; do
        icon="$DEST/app/flamefront/branding/icons/kymoflare_${size}.png"
        if [[ -f "$icon" ]]; then
            icon_dir="$HOME/.local/share/icons/hicolor/${size}x${size}/apps"
            mkdir -p "$icon_dir"
            cp -f "$icon" "$icon_dir/kymoflare.png"
        fi
    done
    mkdir -p "$HOME/.local/share/icons/hicolor/scalable/apps"
    cp -f "$DEST/app/flamefront/branding/icons/kymoflare.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/kymoflare.svg"
    cat > "$DESKTOP_DIR/kymoflare.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=kymoFLARE
GenericName=Optical flame-front video analysis
Comment=Interactive optical tracking, segmentation and kymograms
Exec="$DEST/iniciar.sh"
TryExec=$DEST/iniciar.sh
Icon=kymoflare
Terminal=false
Categories=Science;Education;Video;Graphics;
StartupNotify=true
StartupWMClass=kymoflare
EOF
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true
    fi
else
    echo '[5/5] Desktop shortcut skipped.'
fi
printf '\nInstalled: %s\nWorkspace (preserved): %s\nLaunch: %s/iniciar.sh\n' "$DEST" "$DEST/workspace" "$DEST"
echo 'To check GUI: QT_QPA_PLATFORM=offscreen .../.venv/bin/python .../app/scripts/check_qt_gui_v05.py'
echo 'No originals, experimental projects or historical runs were deleted.'
