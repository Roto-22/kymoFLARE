<div align="center">
  <img src="flamefront/branding/icons/kymoflare_256.png" alt="kymoFLARE logo" width="150" />

  # kymoFLARE

  **Optical flame-front tracking · Color segmentation · Kymographic analysis**

  **First public beta: `v0.1-beta`** · Python / OpenCV / Qt · Ubuntu · [MIT License](LICENSE)
</div>

> [!IMPORTANT]
> **Scientific preview.** kymoFLARE measures *apparent optical luminous fronts*, not an intrinsic chemical reaction-front speed. Segmentation may confuse reflections, detached incandescent particles, or secondary ignition. Always inspect frames and document exclusions before interpreting slopes.

## What it does

kymoFLARE is a desktop application for reviewing recorded videos of luminous propagation and managing related optical datasets. It offers:

- Interactive RGB, HSV and hybrid segmentation, sample selection, and foreground/background color references.
- ROI, material axis and ruler calibration, plus image zoom, video navigation and continuous playback.
- Temporal tracking **with segmented/restarted tracks**; missing intervals are **not interpolated automatically**.
- Auditable corrections, exclusions, candidate components, kymograms and plots.
- Campaign → specimen → video → run explorer, reusable configuration scopes and centralized CSV export.
- **No permanent video duplication**: projects reference originals by path and SHA-256; lost videos may be relinked when hashes match.
- Original runs are not overwritten: a new processing attempt creates a new run directory.

## Preview (synthetic data only)

![Kymogram of an artificial luminous front](docs/images/kymogram_synthetic.png)

*Demonstration generated from artificial video, not a measurement of experimental combustion.*

## Install on Ubuntu (fresh computer)

Requires Python **3.11 or newer** and an internet connection for the initial Python package installation. Git is optional for downloading the source ZIP, but needed to clone the repository.

```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip

# From the repository folder or extracted GitHub Source code ZIP:
chmod +x install.sh
./install.sh

# Launch from any folder:
~/kymoFLARE/iniciar.sh
```

The installer creates `~/kymoFLARE/app`, `~/kymoFLARE/.venv` and `~/kymoFLARE/workspace` and registers **kymoFLARE** in the Ubuntu app launcher. It does **not** run `sudo`, delete historic projects, copy experimental videos, or install global Python packages. You can choose a different destination with `KYMOFLARE_INSTALL_DIR="$HOME/Somewhere" ./install.sh`.

For detailed setup and troubleshooting see [docs/INSTALL_UBUNTU.md](docs/INSTALL_UBUNTU.md).

## Quick start

1. Open **kymoFLARE** from the app menu. Create or open a campaign and add a specimen and video.
2. The video stays in its original location. Verify the selected video and calibrate the ROI, material axis, scale and direction.
3. In **Color**, compare RGB/HSV/hybrid masks at the same frame, tune the thresholds, and inspect several representative moments.
4. Review the connected components and any detached luminous spots. Use manual corrections or exclusions for ambiguous passages.
5. Process and inspect a run. Its CSV files, plots, run configuration and SHA-256 manifest remain together.
6. Export campaign-level CSV tables when needed for a separate scientific analysis; exports do not alter the sealed run data.

A short **synthetic, non-experimental video** is included at [`examples/demo_sintetico.mp4`](examples/demo_sintetico.mp4). It is not a combustion validation dataset.

## Data and privacy

Each video is referenced externally. The application reads it locally; it does not upload it anywhere. If an original video is removed, the project can still retain its historical results, but the video must be relinked to open/play/reprocess it. All cases should be backed up together with their original video files if moving between computers.

```text
~/kymoFLARE/
├── app/                # program source and branding
├── .venv/              # isolated Python dependencies
├── iniciar.sh
└── workspace/
    └── MyCampaign/
        ├── campaign.json
        ├── projects/    # linked-video projects, corrections and runs
        └── exports/     # combined tables for other tools
```

**Do not commit `workspace/`, video files, private datasets, personal paths or access tokens into Git.** The provided `.gitignore` helps, but does not replace a manual `git status` inspection.

## Command line and tests

After installation:

```bash
cd ~/kymoFLARE/app
~/kymoFLARE/.venv/bin/python -m flamefront.cli --help
~/kymoFLARE/.venv/bin/python -m flamefront.cli init --video /absolute/path/to/video.mp4 --project /absolute/path/to/project
~/kymoFLARE/.venv/bin/python -m flamefront.cli verify --project /absolute/path/to/project
```

The GUI and tracking implementation is currently a **beta**. To run tests from a development checkout, install `requirements-dev.txt` in an isolated environment and use `python -m pytest -q`. The Qt smoke test additionally requires a functional PySide6 installation and an offscreen-capable Qt platform.

## Scientific validity

Optical thresholding is not a direct chemical kinetics measurement. Detached particles can cause false front jumps; selecting slower tracts retrospectively can also bias the result. The default software **does not** enforce a "lower is better" slope choice. Users must report calibration, frame rate, objective selection, corrections, censored intervals and uncertainties. See [docs/SCIENTIFIC_METHOD.md](docs/SCIENTIFIC_METHOD.md).

## License and attribution

Copyright © 2026 **Roberto Muñoz**. Source code and included original assets are distributed under **MIT** ([full license](LICENSE)). You may use, modify and redistribute the software (including commercially), provided the copyright and license notice are retained. Academic citation is requested via [`CITATION.cff`](CITATION.cff) but is not an extra mandatory condition of MIT. Dependencies have their own licenses; see [NOTICE.md](NOTICE.md).

## Status

This is the **first public beta**, not a claim of external validation or a final experimental pipeline. The software is still under active development and must be validated with representative recordings.

For problems or improvements, open a GitHub Issue with an anonymized reproduction or synthetic example—never include private experimental videos without permission.
