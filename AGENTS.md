# RealityForge working instructions

- After each completed code change, save locally, commit the relevant files and
  push to `origin` (`https://github.com/katz1nskyy/ArcBuilder.git`). The user has
  explicitly authorized this recurring workflow. Tests do not gate syncing.
- Never stage credentials, `.env` files, personal uploads, runtime downloads,
  generated worlds, logs, caches, temporary files or compiled build artifacts.
- Keep the FastAPI app, browser UI, semantic scene, Java worlds and schematics
  working. The primary OSM generator is the actual upstream Arnis Rust engine.
- Preserve upstream license/attribution and identify engine integration differences.
- Keep user-facing updates short.
