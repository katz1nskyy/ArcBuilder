# Terrain continuity and native population — 2026-10-18

Actual Arnis 3.3.0 remains the primary engine. Solid underground fill is now
mandatory; missing terrain columns/chunks are repaired before exports. Final
Java readback must have no missing ground columns inside the selected box.
Valid terrain and water are preserved. Concrete roofs do not become repair
elevation references when soil exists beneath them.

The previous preview silently stopped at two million triangles. The saved
500 m Rexdale example hit that limit; the updated full-scale mesh contains
2,418,406 triangles without truncation. This preview defect was separate from
Minecraft output. The old thin ground shell is now filled by the native engine.
The saved example did not contain fully missing ground columns, so no claim is
made that a measured count of its original Java chunks was missing.

Regenerated the same real OSM neighbourhood, including terrain and interiors:

| Blocks/metre | Checked ground columns | Missing columns | Custom cars | On roads/curbs | Added pedestrians | Complete preview triangles |
| --- | --- | --- | --- | --- | --- | --- |
| 0.5 (default) | 62,500 | 0 | 36 | 4 | 99 | 586,596 |
| 1 | 250,000 | 0 | 45 | 19 | 98 | 2,418,406 |

Every final Java block state matched its schematic in both runs. Previously,
the 0.5 blocks/metre setting skipped custom cars and added no pedestrians.
The synthetic cached demo was also regenerated, with 11 added pedestrians.

139 automated tests passed. New tests delete complete chunk/region records and
restore 256/1,056 missing columns, verify Java and schematic readback, road/water
preservation, roof-height isolation, diagonal car placement, repeatable people,
small armour stands, modern dyed equipment NBT and separate entity regions.

Cars are derived from the private local prefabs, with recorded lossy resizing
and voxel rotation. Fixed-size artwork and sign text are omitted when adapting
them. Density, intersections, actual paving, terrain support and collision
checks restrict placement. Pedestrians use dyed armour stands rather than
player skins, avoiding an NPC mod/plugin or skin-download dependency.

Full Minecraft client loading and every possible location remain unverified.
World, schematic and entity structure/readback were tested directly. Coverage
applies to the selected area; geography outside the selection is not generated.
