# Actual Arnis integration validation

Validated on Windows / Python 3.11 on 18 October 2026.

## Engine identity

- Runtime: official, unmodified Arnis 3.3.0 Windows Rust executable.
- Upstream source: `c96872e0fa21573402d1b731ea87f796e8caa1d2`, tag `v3.3.0`, pinned in `third_party/arnis`.
- Executable SHA-256: `e4f6f8c9e07e7b8b99a7ec7f5e7c9f8790a79ff9edc2b3003b18e2dd37855a78`.
- Upstream source was not modified. Native block-region output is retained; only world display-name metadata and report/attribution files change.
- The user-supplied newer main ZIP differs in 44 Rust files. Paths and archive checksum are recorded in `third_party/arnis-main-comparison.json`; those newer changes are not claimed in the stable runtime.

## Toronto comparison

Same bbox: `[-79.3847,43.6521,-79.3817,43.6543]`, approximately 242×245 m, 1 m/block. The native engine supplies its own terrain, land-cover, canopy and architecture algorithms; the new complete OSM query also retrieves building parts and previously filtered feature classes.

| Exported measurement | Previous Python engine | Actual Arnis engine |
|---|---:|---:|
| Used Minecraft block states |59|375|
| Stair blocks |0|13,503|
| Slab blocks |6|13,387|
| Wall blocks |0|2,114|
| Fence blocks |0|2,908|
| Glass-pane blocks |0|6,170|
| Non-air blocks |550,001|759,062|
| Indexed mapped buildings |8|11|
| OSM elements fetched |269|1,981|

The browser shows recognizable curved City Hall towers, the round council chamber, detailed facades, shaped roofs and mapped streets/plazas. This is an actual-block preview of native output, not the older generic semantic building model. Screenshot: `outputs/RealityForge-Arnis-Toronto.png` in the task workspace.

Arnis logs confirmed Mapterhorn elevation data, ESA WorldCover, canopy-height data (mean 6.1 m, tallest 11 m), ecoregion selection, water/bridge land-cover repair, map signs and interiors. Measured terrain relief was 1.9 m. Terrain fallback was not used.

## Completed checks

- **97 automated tests passed**. Existing photo/API/export/launcher tests remain; Python compatibility tests explicitly select that backend.
- New tests cover default Arnis dispatch, CLI coordinate-order and reciprocal-scale conversion, complete OSM selectors, stable geometry-to-node references, Anvil padded palette decoding, architectural state preservation, generic entities/block entities, hanging-entity anchors, slab/stair/fence/wall/pane meshes, face culling and binary mesh boundaries.
- JavaScript syntax check and Git whitespace check passed.
- Final Toronto native-world/schematic comparison: **all 6,462,610 voxel positions match exactly**, including air and block-state properties. Schematic palette/readback also matches the native reader.
- **58 native entities and 721 block entities** were preserved. Item-frame `Pos`, `TileX/Y/Z` and `block_pos` were independently checked against the native origin. Native world entities are never mutated by schematic conversion.
- World ZIP CRC test passed. License, NOTICE, credits and level.dat are included. Requested display name was read back from level.dat.
- Browser end-to-end generation reached 100%, rendered actual Toronto geometry and exposed all downloads. All 8 artifact endpoints returned valid HTTP responses, including binary mesh and native map preview.
- Final 250 m synthetic Arnis demo: 214 used states, 7,329 stairs, 215 slabs, 317,617 non-air blocks; about3.68s on the final cached run.
- Final Toronto run: about10.6s. The full preview has 1,324,712 triangles, below its 2 million limit; no preview geometry was omitted.
- Actual Arnis 5 km overview at 8 m/block completed in approximately11.61s. It follows upstream's below 0.3 blocks/metre restriction: terrain/land cover are generated, while OSM buildings/roads are skipped. This limitation is shown in the UI and report.
- Source/runtime files and each completed code change were committed and pushed to `katz1nskyy/ArcBuilder`; runtime downloads, generated worlds, logs and private uploads were excluded.

## Remaining differences and unverified behavior

1. This is the stable 3.3.0 engine, not the 44 newer main-branch Rust changes in the supplied ZIP.
2. Overture and Mapillary are disabled for the requested OSM-only scope. Interiors/terrain follow the selected controls. Optional experimental tall-world, One World, Voxy and alternate-edition workflows are not exposed by this integration.
3. The complete upstream OSM query runs through a cached Python transport with a 60 s rather than 360 s server timeout, and a bounded unfiltered small-area fallback. Data snapshots, service availability, upstream randomness/parallelism and selected settings can prevent byte-identical output between separate runs.
4. Native target is **Minecraft Java 1.21.4**, DataVersion 4189. No forced downgrade to 1.20.4 was performed.
5. The schematic retains selected-area states and NBT. Native biomes, maps, lighting, scheduled ticks, resource packs and datapacks stay in the Java ZIP. Standalone schematic pastes cannot reproduce map-based sign artwork without the associated map/resource data.
6. Browser/OBJ special models and colours are approximations. The Minecraft exports retain the actual original block states; the preview does not render native entity/resource-pack artwork.
7. `scene.json` remains a semantic compatibility index. Photo and annotation UI/API remain available; choose Python compatibility to apply their original styling rather than modifying native Arnis output.
8. **No Minecraft client/server was launched.** Native structure, generation, binary readback and browser rendering are verified; actual in-game loading remains unverified.

## Local artifacts

- `data/arnis-toronto-final`: validated Arnis Toronto world, schematic, mesh, OBJ/MTL, scene and report.
- `data/arnis-demo-final`: prepared actual-Arnis synthetic demo, also used by the browser's initial preview.
- `data/arnis-five-km`: validated overview at the upstream coarse-scale behavior.
- `data/live-toronto-final`: previous Python output retained for comparison.
