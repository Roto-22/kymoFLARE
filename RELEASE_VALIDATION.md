# v0.1-beta — Release verification

Validated in the packaging environment on 2026-11-29/30:

- **92 automated tests passed** (`python -m pytest -q`) covering optical segmentation, temporal tracking, data integrity, linked video references, campaign management, and export.
- All Python sources compile (`python -m compileall`).
- Installer and shell launchers pass Bash syntax checks.
- A standard Python wheel builds successfully (`kymoflare-0.1.0b0`) and includes the SVG/PNG icons and Qt stylesheet.
- Clean user-space installation simulated under a new `$HOME` using `--skip-deps`; verified install layout, desktop entry, icon files, workspace preservation and repeated installation backups.
- A synthetic (non-experimental) video is processed end-to-end; CSV/run manifest and kymogram are generated.

**NOT yet validated here:** real graphical/interactive PySide6 behavior on Ubuntu, because PySide6 could not be installed in this build environment; real installer dependency downloads, because the simulated installer used `--skip-deps`; external independent scientific validation. Test on a real Ubuntu desktop before claiming stable release.

**Versioning:** GitHub tag `v0.1-beta`; Python package version `0.1.0b0` (PEP 440 spelling of the public beta).
