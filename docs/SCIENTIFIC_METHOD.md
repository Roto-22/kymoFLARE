# Scientific methodology and interpretation boundaries

## Data model

1. **Primary:** original externally stored video, immutable hash, frame rate metadata and geometric calibration.
2. **Observation:** color masks, connected luminous candidates and their image coordinates.
3. **Tracking:** an optically selected component track with explicit gaps, resets and segment labels.
4. **Annotations:** manual anchor selection, censored intervals and parameter-change events. These edits are separate from observations.
5. **Analysis:** independently chosen continuous sections and their local/global trends (not automatically interpreted as chemical regression).

The software must **never silently connect distinct segments** or fill missing observations. A high optical gradient is a useful candidate but does not guarantee a chemical front.

## Recommended checks before reporting a number

- Inspect early, middle and late frames with the full-height material axis overlay.
- Compare RGB, HSV and hybrid masks at **identical positions and times**.
- Distinguish detached sparks, reflections, secondary ignition and continuous surface progression.
- Confirm that initial igniter luminosity is not being treated as a propagating front.
- Audit the calibrator marks, changes of camera scale, focus and perspective.
- Report fit interval(s), minimum accepted points, number of excluded frames, and segmentation parameters.
- Present alternative regimes when they exist; do not choose the slowest section *only because it yields agreement*.
- Separate analytical robustness (threshold / window variation), repeatability between experimental trials, and systematic calibration errors.

## Limitations

kymoFLARE is a **measurement-assistance tool**. Thresholding, camera exposure and compression can affect apparent positions. In particulate combustion, hot particles can create real secondary ignition spots that **must not** automatically be mapped to a continuous original front. Conditions including powder packing, mass per unit length and ignition geometry require separate experimental records to support physical causal interpretation.

Synthetic example imagery is not experimental validation. Peer-reviewed characterization or independent measurement of chemical propagation is outside the scope of this beta.
