# Arnis engine provenance

RealityForge uses the actual, unmodified Arnis 3.3.0 Rust command-line engine.
The upstream source is pinned as the `arnis` Git submodule at
`c96872e0fa21573402d1b731ea87f796e8caa1d2` (release `v3.3.0`).

Source: https://github.com/louis-e/arnis

Windows runs the official release executable, downloaded into ignored `data/`
and verified against its GitHub release SHA-256. No Rust algorithms are imitated
or rewritten. Other platforms can compile the pinned source with
`cargo build --release --no-default-features` or configure an Arnis executable.

The user-supplied main-branch ZIP was studied. Main may contain changes newer
than this stable release; they are not claimed to be in the pinned executable.

Arnis is copyright 2022–2026 Louis Erbkamm and contributors, Apache-2.0.
Preserve `arnis/LICENSE`, `arnis/NOTICE`, and the upstream credits in
`arnis/src/gui/js/license.js`. Third-party data and bundled artwork retain their
individual attribution/licenses. Arnis source is stored without modifications.
