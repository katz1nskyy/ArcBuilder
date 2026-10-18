# RealityForge

RealityForge keeps its Python FastAPI application and browser interface, and now uses the **actual Arnis 3.3.0 Rust generator** as its primary OSM-to-Minecraft engine. It runs the official unmodified executable, not a Python imitation.

## Start on Windows, macOS or Linux

Install Python 3.11+, then run `python start.py` (Windows) or `python3 start.py` (macOS/Linux). `npm run dev` also works if Node is installed; Windows users can double-click `start.bat`. Open http://127.0.0.1:8000/ and keep the server running. The launcher installs dependencies into its own local environment. The first generation downloads and verifies the official Arnis release for Windows, macOS (Intel/Apple Silicon), or Linux x86-64. Other architectures need an Arnis CLI build. Internet and Python are required; Rust is not needed for supported official binaries. Do not share `.venv/` or `data/venv/`; virtual environments are rebuilt on the recipient’s computer.

Select **Arnis Rust · Java 1.21.4**, choose an area, optionally enable terrain and building interiors, then generate. Downloads include the native Java world ZIP, an exact-block-state `.schem`, actual-block OBJ/MTL, `scene.json` and a generation report. The browser renders actual Arnis-generated blocks with stair/slab/wall/fence/pane shapes.

Use **Search address or place** above the map to find an address, landmark or city. Press Enter or Search, then choose a match to move the pin; the selected area width stays the same. Searches require internet access and use [Photon](https://github.com/komoot/photon) with OpenStreetMap data. Requests are submitted only on demand, limited to one per second and cached locally in memory for one hour. For a private Photon server, set `REALITYFORGE_GEOCODER_URL` to its `/api/` endpoint before starting RealityForge. Search coverage depends on OpenStreetMap; coordinates and Google Maps coordinate links remain available.

The larger map has an **Expand map** control; press Escape or the close button to return. The interface uses plain labels and larger controls while preserving the 3D viewer. **Geographic detail** selects the primary Rust backend; **Photo styling** selects the existing Python backend. Engine branding is removed from the main interface; required notices remain in the source and world exports.

```powershell
npm run dev
.\.venv\Scripts\python.exe -m forge generate --engine arnis --terrain --interior --bbox=-79.3847,43.6521,-79.3817,43.6543 --name "My neighbourhood" --output data\my-arnis-world
.\.venv\Scripts\python.exe -m pytest -q
```

Bounding boxes use **west,south,east,north**. RealityForge translates to Arnis's **south,west,north,east** CLI order and converts metres/block to its reciprocal blocks/metre. Runtime artifacts, downloads, logs, map caches, uploads and generated worlds stay in ignored `data/`.

Map retrieval recovers automatically using both Overpass mirrors, bounded retries, four smaller Overpass queries for overloaded large areas, and a single small-area OSM API backup. Complete cached areas can cover a smaller selection; saved older data remains usable during outages. Corrupt caches and incomplete node references are rejected. Recovery has a 90-second network budget. If only some tiles are available, coverage is labelled partial; if every source fails with no suitable cache, the actual native generator continues with clearly labelled terrain-only output. No invented streets/buildings stand in for unavailable data, and fallback output never replaces a valid map cache. Both generation backends share this recovery path.

Each build step has its own animated loading bar and elapsed timer. The overall elapsed time and remaining-time range update while generation runs. Estimates use similar successful builds on this computer, matching backend, source, area and generation settings; measured phase durations improve subsequent estimates. Earlier saved total runtimes provide initial calibration. Slow stages explicitly revise the range rather than counting down to a false zero. Network delays, scene density, first-time engine downloads and machine load prevent an exact guaranteed finish time. Local timing history stays in ignored `data/generation-timings.json`; failed builds do not calibrate successful runtimes. Reduced-motion browser preferences disable shimmer animation.

The default is now **Half size: 0.5 blocks per real metre (2 m/block)**, half the horizontal and tagged-building size of the former 1:1 default. A 100 m coordinate span becomes 50 blocks; inclusive endpoint columns can add one column to the exported dimensions. Select **1:1** for 1 block/metre, or **Double size** for 2 blocks/metre (0.5 m/block). Two blocks/metre makes a build larger, not smaller. The block-count summary uses the native engine's geographic projection, and reports any automatic fitting to the 1024-block limit. Explicit saved `meters_per_block` values keep their existing meaning; the CLI's `--scale` also remains metres/block (`--scale 2` is half size).

Reduced builds lose fine details. Native regional trees/props remain available. Local cars preserve their original block dimensions, stairs, slabs, sign text and decorative entities, using lossless quarter-turn rotations only. They are never shrunk or re-voxelized. Large display-scale cars cannot fit narrow streets at reduced world scale; these placements are skipped. Other authored prefabs remain 1:1 only. Upstream minimum feature sizes and terrain-height compression do not always scale proportionally. Generated scenes, schematics and world reports record both unit directions and a 100 m reference distance. The preview frames each world to fit, so its apparent screen size is not a physical scale measurement.

## Actual engine and pipeline

```text
Complete OSM tags + referenced nodes/ways/relations
  -> unmodified Arnis Rust CLI
  -> native Java 1.21.4 Anvil world  -> conservative spacing corrections + optional local prefab layer
  -> read original block states and NBT
  -> Sponge v2 .schem + actual-block OBJ/MTL + browser mesh
  -> world ZIP + semantic scene + provenance report
```

Buildings/parts, roof geometry, facades, roads/intersections, bridges, railways, water, terrain, land cover, vegetation and geographic decorations are generated by Arnis itself. The old whitelist no longer strips building parts, entrances, power, railway, bridge or other upstream feature tags. Complete OSM is cached separately from the Python renderer's older cache.

The source is pinned at `third_party/arnis`, Git commit **c96872e0fa21573402d1b731ea87f796e8caa1d2**, official tag **v3.3.0**. No upstream source was modified. Windows SHA-256: `e4f6f8c9e07e7b8b99a7ec7f5e7c9f8790a79ff9edc2b3003b18e2dd37855a78`.

## Differences from other Arnis runs

- The supplied main-branch ZIP is newer than the stable release and differs in 44 Rust files. This integration pins the official 3.3.0 release; it does not claim those later main-branch changes.
- The primary native world targets **Java 1.21.4**, DataVersion 4189. Do not open it in 1.20.4. Arnis uses its normal build-height behavior; experimental tall-world packs are not enabled.
- Overture augmentation is enabled automatically. Native OSM-priority deduplication and additive height/floor enrichment are retained. Mapillary facades are enabled automatically when backend credentials are configured, with normal procedural buildings when imagery is unavailable. The checkbox selects upstream `geo-terrain` versus `geo-only`; interiors are optional. Other engine algorithms and built-in assets remain upstream behavior.
- Default ground elevation and geographic projection follow Arnis. Complete OSM is supplied through its supported `--file` path, using the upstream feature query. The request timeout is 60 seconds rather than upstream 360 seconds; a bounded unfiltered OSM API fallback exists for 250 m areas. Incomplete data or public-source failures can still affect results.
- The native Java ZIP retains Arnis's biomes, lighting, scheduled ticks, maps, resource packs, datapacks and entity artwork. The schematic preserves selected-area block states and NBT, including relative hanging-entity anchors, but cannot embed map-data files or resource packs; map-based signs need the native world/resources to appear correctly.
- Native architecture and regional trees remain Arnis-generated. RealityForge removes advertising maps/thumbnails, restores whole empty cells between genuinely detached footprints when safe, and adds compatible local prefabs. Only affected chunks are patched; their heightmaps are rebuilt and lighting recalculates on load. Connected buildings are preserved.
- `scene.json` remains a semantic compatibility index with engine provenance, native origin, photo/annotation records and a pointer to actual preview geometry. Its semantic object meshes are approximate; **the native world is authoritative**.
- Browser/OBJ materials are flat colours derived from Arnis's map palette. Special block/entity visuals are approximations. All original Minecraft states remain in the world/schematic. Browser meshes now retain the complete generated geometry; the former two-million-triangle cutoff could leave rectangular missing patches in the preview.
- Solid underground fill is always enabled. A terrain coverage pass repairs missing surface columns using neighbouring elevations and mapped road/water materials, including missing Anvil chunks or regions. Valid surfaces, water and structures are preserved. The final Java world is read back and checked before schematic/preview export; `terrain_integrity` records the results. Coverage applies inside the selected bounding box.
- **Upstream Arnis skips OSM objects below 0.3 blocks/metre. At 4 or 8 m/block it generates terrain and land cover only.** Use 1 or 2 m/block in a smaller area for buildings and roads. A 5 km selection still fits the overview controls, with this explicit upstream restriction.
- Actual Minecraft client/server loading has not been verified. Native binary structure, exact schematic readback, browser generation and downloads were verified; see `ARNIS_VALIDATION.md`.

## Existing photo and scene functionality

Photo upload/crop/metadata controls, annotations, Google Maps coordinate parsing, `scene.json`, downloads and installation remain available. **Python compatibility · 1.20.4** retains the previous photo-material styling and manual asset edits. Those edits are not painted over native Arnis output in the geographic backend. See `PYTHON_COMPATIBILITY.md` for that backend's guide.

Synthetic demos remain clearly labelled. The prepared Arnis demo can preview offline from local artifacts; creating a fresh Arnis world may request public terrain/land-cover data. The Python demo remains fully offline after dependencies are installed.

## Source builds and portability

```powershell
git submodule update --init --recursive
cd third_party/arnis
cargo build --release --no-default-features
```

Official Windows, macOS universal and Linux x86-64 binaries download automatically. For another architecture, build the CLI above and set `REALITYFORGE_ARNIS_BINARY` to it. Overrides are identified as unverified in reports and must support the 3.3.0 CLI. Native Linux/macOS execution has not been tested from this Windows workstation.## Local prefabs and sharingImport a ZIP or folder with `python -m forge import-prefabs "path/to/prefabs.zip"` after dependencies are installed. The local library lives in `data/prefabs/` with relative paths, supports Sponge v1/v2/v3, MCEdit Alpha `.schematic.gz`, and Java structure `.nbt`, and excludes complete Minecraft saves. Unsupported future blocks, active command blocks, oversized builds and ambiguous showcases are recorded as skips. User assets are not published to GitHub.Arnis already bundles paleozoey's regional tree packs and selects them using geographic realms, ecoregions, climate and habitat. Those trees remain enabled. Custom vegetation supplements mapped green areas; vehicles use mapped parking or sparse traffic lanes, transit uses stops/tracks, street furniture uses sidewalks, and boats require mapped marina water. Other builds retain full blocks/states with quarter-turn rotations. Cars use the exact local schematic blocks and decorations, with quarter-turn rotations on roads within 20 degrees of alignment. Recognizable complete stock Arnis cars in mapped parking are removed by template fingerprints without disabling other native props. Occupied cells must lie on mapped road/parking cells and actual paving, clear of intersections, buildings, existing native structures and other additions. Road opportunities are offered before parking; counts and rejected placements are recorded. Cars that cannot fit safely are skipped; no procedural replacement cars are added. At 2–3 m/block narrow gaps and facade details are inherently lost; detailed non-vehicle assets are skipped. Sparse pedestrians use dyed leather armour stands, with small stands at reduced world scale. Placement requires clear, supported sidewalks, paths or park ground, at most one per 400 square metres of mapped walkable area and 300 additions. Sidewalk/path opportunities share priority with parks; pedestrians face along nearby walking routes in static walking poses, without autonomous movement. Player skins are not imported; no NPC mod/plugin is required. Item components follow the [Mojang 1.20.5 format](https://www.minecraft.net/en-us/article/minecraft-java-edition-1-20-5), targeting the native Java 1.21.4 output.To share privately, run `python scripts/package_portable.py --output ../RealityForge-portable.zip`. Send that ZIP; your friend extracts it and runs `python start.py` or `python3 start.py`. The package includes the local converted prefab library and cached preview, and omits virtual environments, personal photos, generated worlds, engine downloads and caches. Python 3.11+ and internet access are required for first setup. Prefab redistribution rights were not supplied; assets remain a local/private collection.

## Git synchronization

Completed RealityForge code changes are committed and pushed to `katz1nskyy/ArcBuilder` as authorized by the user. Secrets, personal uploads, runtime downloads, generated worlds and temporary files are excluded. Tests are run for validation, but passing tests are not required before synchronization.

## Credits

Arnis © 2022–2026 Louis Erbkamm and contributors, Apache-2.0: https://github.com/louis-e/arnis. Preserve the pinned upstream LICENSE/NOTICE and third-party credits. Standalone notices are in `third_party/arnis-notices/` and accompany generated worlds.

Geography: © OpenStreetMap contributors, ODbL. Elevation, ESA WorldCover, canopy height, ecoregions, built-in artwork and other upstream dependencies retain the credits in `third_party/arnis-notices/CREDITS.html`. See `THIRD_PARTY.md`.

Not an official Minecraft product. Not approved by or associated with Mojang or Microsoft.

## Backend Mapillary configuration

Copy `.env.example` to `.env` beside `start.py`, then replace the placeholder:

```dotenv
MAPILLARY_TOKEN=PASTE_YOUR_MAPILLARY_ACCESS_TOKEN_HERE
```

The process environment takes precedence over `.env`. The token is passed only in the native child environment, never in arguments, browser requests, job metadata or frontend code. Native log output is redacted before it is saved; exports are checked for unexpected credential content. `.env` is ignored and excluded from portable ZIPs. Restart with Ctrl+C followed by `npm run dev` (or `python start.py`). Every geographic generation attempts Overture and, when configured, Mapillary. Python compatibility mode retains its existing separate implementation.

Choose **Minecraft blocks** for portable `.schem` facade materials, or **Photo panels + blocks** for actual photographs in the Java world. Photo panels require its bundled resource pack; standalone schematics do not bundle resource-pack textures, and the browser approximates them. Native confidence/visibility gates retain procedural facades where imagery is missing, unsuitable, or fetching fails. Large cold-cache Mapillary areas may be skipped by the native engine. At one block/metre the engine primarily applies facade colours; photo-derived window/door classes require two blocks/metre.

Reports record source availability, extra footprints, enriched OSM heights and matched facades. Native Overture deduplication uses source IDs and centroid/bounding-box checks; it is not an exact polygon non-overlap guarantee. Generated world and schematic metadata retain [Overture attribution](https://docs.overturemaps.org/attribution/) and any photographer/image credits required by [Mapillary's imagery licence](https://help.mapillary.com/hc/en-us/articles/115001770409-CC-BY-SA-license-for-open-data). Street-photo matching has not been verified live without a configured local credential.
