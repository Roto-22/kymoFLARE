# Campaign files and portability

- `campaign.json`: specimen/case index (schema 2). Entries reference **project-relative** locations; do not modify run-level data.
- `projects/.../project.json`: original video location hints, metadata and SHA-256 (schema 2 for linked sources).
- `config.json`: currently selected geometric/color/tracking configuration.
- `annotations/overrides.json` and `events.jsonl`: human decisions and traceable events.
- `runs/<run_id>/`: snapshots, candidate tables, position tables, segments, kymograms and SHA-256 manifest. **Never rewrite sealed runs.**
- `exports/<export_id>/`: copies of campaign-level tables for independent processing; the source of truth remains inside each run.

## Moving a campaign

Moving a campaign folder does not automatically move videos. Transfer the originals separately. The application first tries relative paths and then absolute hints; if a path is no longer valid, relink a matching SHA-256 video. An offline project may still display historical results but cannot reread the video.

## Version control

Commit the **source repository** to GitHub, not campaign folders or `~/.venv`. For a research deposition, export the relevant anonymized dataset in a separate repository/Zenodo archive with its own access permissions and research consent.
