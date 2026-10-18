# Sources and licences

RealityForge includes a Python application and integrates the actual upstream Arnis Rust engine, https://github.com/louis-e/arnis and https://arnismc.com/. Arnis is copyright Louis Erbkamm and contributors, Apache-2.0. The unmodified Arnis source is pinned as a Git submodule. Official runtime downloads are not committed. Standalone upstream LICENSE, NOTICE, credits and map-renderer colours are preserved under third_party/arnis-notices; generated worlds retain the required attribution.

Live geographic data is © OpenStreetMap contributors, available under the Open Database Licence: https://www.openstreetmap.org/copyright. Keep the generation report/attribution with shared worlds. The offline demonstration is original synthetic fixture data.

Optional elevation uses Mapzen/AWS Terrain Tiles. Underlying dataset credits and licence details: https://github.com/tilezen/joerd/blob/master/docs/attribution.md. Terrarium encoding: https://github.com/tilezen/joerd/blob/master/docs/formats.md. Source tile URLs use the public elevation-tiles-prod bucket.

Leaflet 1.9.4 is BSD-2-Clause, https://github.com/Leaflet/Leaflet. Three.js 0.170.0 is MIT, https://github.com/mrdoob/three.js. Their vendored files and full licences are under web/vendor/.

Python packages are installed, not copied into the source archive. Their distributions contain their own licence notices. Exact installed dependency versions are pinned in requirements-lock.txt.

Minecraft is a trademark of Mojang/Microsoft. RealityForge does not distribute Minecraft game files or textures. All exported hand-built assets use standard block identifiers.

Technical format reference: Sponge Schematic Specification v2, https://github.com/SpongePowered/Schematic-Specification/blob/master/versions/schematic-2.md.

The public Toronto OSM fixture in tests/fixtures/toronto-osm.json is © OpenStreetMap contributors, ODbL, fetched for the bounded City Hall validation area.

User-supplied local references: free-treebundle-5-trees.zip (five individual Sponge v3 oak-style trees) and sampletree.schem (Sponge v2 display/collection). The bundle includes no licence document; original references are not redistributed in source. The optional gitignored local configuration points to the supplied ZIP. Generated local examples may include resized geometry. Source DataVersion3955 is not treated as proof of Java1.20.4 compatibility; imported states are limited to supported tree block names.

Removal-only stock-car fingerprints in third_party/arnis-notices/native-car-masks.json are derived from the pinned Arnis car schematics and its block-name substitutions. Upstream asset credits and licences remain in that directory; these fingerprints do not contain the user-supplied car collection.

Overture building augmentation: Overture Maps Foundation and OpenStreetMap contributors, ODbL; see https://docs.overturemaps.org/attribution/. Mapillary imagery and adapted photo facades: CC BY-SA 4.0; preserve per-image photographer credits in SOURCE_ATTRIBUTION.txt and report/schematic metadata. Block mode reinterprets colours/openings; photo mode reprojects and crops source photographs. Full Java exports retain the resource pack. See https://help.mapillary.com/hc/en-us/articles/115001770409-CC-BY-SA-license-for-open-data.
