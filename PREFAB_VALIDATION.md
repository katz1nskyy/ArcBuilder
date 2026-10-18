# Prefab and portability validation — 2026-10-18

Historical results before the car-scale and terrain-continuity update. See
[current validation](CONTINUITY_VALIDATION.md) for adapted road cars, people,
complete previews and final terrain checks.

Arnis 3.3.0 remains the primary generator. Its regional schematic models match
the supplied tree-pack models; geographic realm, climate, ecoregion and habitat
selection remain upstream. Toronto selects `ena` / Southern Great Lakes forests:
400 regional variants across 13 communities, plus the upstream vanilla mix.

## Same-run Toronto comparison

| Measurement | Native output before layer | Final world |
| --- | ---: | ---: |
| Non-air blocks | 759,063 | 759,438 |
| Used block states | 376 | 427 |
| Custom prefab additions | 0 | 5 |
| Spawn advertising frames | 1 | 0 |

The five additions are one streetlight, one bus and three trees. The spacing pass
restores six whole gap columns / removes 118 spill blocks while preserving 125
touching or overlapping building pairs, including connected building parts.
Six nearby sub-block gaps are reported as resolution limitations. No footprints
are moved or artificially separated. Native roof/facade/interior rendering is
retained, with full upstream geographic signage enabled.

`data/prefab-toronto-final/report.json` records the same-run comparison, placements,
rejection reasons, native version and source attribution. Its final Java block
volume was read back and compared exactly with the schematic export.

## Validation neighbourhood and formats

The original synthetic fixture `tests/fixtures/prefab-neighborhood-osm.json` was
generated through the actual Rust CLI at 1, 2 and 3 m/block. All three final Java
volumes matched their exported schematic block states exactly. At 1 m/block:
33 additions — 23 vehicles, two lights, two boats, four trees and two shrubs.
At 2–3 m/block, authored prefabs are explicitly skipped to retain native detail
instead of damaging their stairs/slabs or enlarging them against the map.

The local collection yields 93 compatible assets/components. Twelve source files
are excluded: a complete Minecraft save, oversized/ambiguous showcases, unsupported
future blocks, or unmapped legacy data. Each reason is in `data/prefabs/catalog.json`.
Sponge v1/v2/v3, MCEdit Alpha and structure NBT imports preserve supported states,
quarter-turn orientation, block entities and decorative entity anchors. Regression
tests cover Sponge v3 local-vs-original positions, Java entity-region readback,
schematic entity anchors, collisions, deterministic placement, shared walls,
unmodified chunk records, promotional-map removal and preview partial models.

## Portable delivery

121 automated tests pass. The ZIP was extracted into a different directory with
spaces; the standard-library launcher created a fresh environment, installed
dependencies, downloaded/verified its own official Arnis executable and generated
a Java world using the relocated 93-asset library. No original Downloads paths
or virtual environments are required. Official Linux/macOS archives and hashes
were verified; their native execution is untested here. Linux architectures
without an official binary require a compatible Rust build.

Minecraft client loading remains unverified. Browser/OBJ positions come from
the final world; materials, some special models and framed artwork are flat-colour
approximations. Detailed prefabs use lossless quarter-turn rotations and 1 m/block;
unsafe placements retain native/procedural output. Custom assets stay local and
in the private sharing ZIP, not in GitHub. Required upstream notices remain.
