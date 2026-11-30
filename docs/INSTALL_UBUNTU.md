# Ubuntu — instalación y diagnóstico de la beta pública

## Requirements

- Ubuntu Desktop or another Linux environment with working graphical Qt support.
- Python >=3.11 with `venv` and `pip`.
- Network access to PyPI for the **first** dependency installation.
- User account write permissions in `~/kymoFLARE` and `~/.local/share/applications`.

## Fresh install

```bash
sudo apt install python3-venv python3-pip
cd /path/to/extracted/kymoFLARE-v0.1-beta
./install.sh
~/kymoFLARE/iniciar.sh
```

The installer is **per-user**: no `sudo` is used by the installer. All Python modules are installed in `~/kymoFLARE/.venv`. The application source is copied to `~/kymoFLARE/app`; the workspace is left untouched on subsequent installs.

The installer creates `~/.local/share/applications/kymoflare.desktop` and hicolor PNG/SVG icons. The Qt GUI calls `setDesktopFileName('kymoflare')` so that Ubuntu can match the window with this launcher.

## Verify

```bash
~/kymoFLARE/.venv/bin/python -m pip check
cd ~/kymoFLARE/app
QT_QPA_PLATFORM=offscreen ~/kymoFLARE/.venv/bin/python scripts/verify_installation.py
~/kymoFLARE/.venv/bin/python -m flamefront.cli --help
```

A Qt offscreen test passing does not replace checking **the real graphical window** in the desktop session.

## Update existing installations

Close kymoFLARE and run `./install.sh` from the extracted new public source. The installer stores previous **program code** under `~/kymoFLARE/backups/` and replaces only `app`; `workspace/` and scientific run files are never deleted. It does not automatically rewrite historical campaign data. Test with a copy of older campaigns before editing them.

## Troubleshooting

- **Missing `venv`**: `sudo apt install python3-venv`.
- **No module named PySide6**: reinstall in its venv by rerunning the installer while online.
- **Qt Wayland / xcb error**: check Ubuntu graphical drivers and Qt system plugins. Try launching from the terminal to read the error. Do not mix `opencv-python` with `opencv-python-headless` inside the same venv.
- **Wrong dock icon**: close all kymoFLARE instances and launch using the new menu item. Remove stale favorites and pin the new one.
- **Video disconnected**: use the application's relink action and select the **same original bytes**; the saved SHA-256 must match.
- **Installation interrupted**: previous app code is backed up and the workspace is separate. Do not manually delete your workspace.

## Files intentionally NOT installed

Old development installers/patches, previous run archives and real experiment material are **not** part of this public release. Synthetic demonstration material is retained solely for testing and familiarization.
