# Scale validation — 2026-10-18

The default now halves world size using 2 metres/block (0.5 blocks/metre).
Explicit 1 metre/block retains its physical meaning. The new 0.5 metre/block
preset provides 2 blocks/metre, doubling size instead.

Actual unmodified Arnis 3.3.0 generations using one measured synthetic OSM fixture:

| Setting | Coordinate span | Exported X × Z | Tagged 12 m flat-roof building above ground |
| --- | --- | --- | --- |
| Former default, 1:1 | 160 × 120 blocks | 161 × 121 | 13 blocks |
| New default, half size | 80 × 60 blocks | 81 × 61 | 7 blocks |
| Double size, 2 blocks/m | 320 × 240 blocks | 321 × 241 | 25 blocks |

Inclusive endpoints add one column; the roof adds one block to tagged height.
Every final Java block state matched the exported schematic in these three runs.
The same Toronto OSM input shrank from 242 × 245 to 121 × 123 columns.
The cached Forge Gardens demo was regenerated at half size.

Automated tests cover measured distances, reciprocal CLI units, existing explicit
scale values, the smaller API default, fresh-install demo, early rejection of an
oversized request, and browser/native dimension and fitting agreement across
latitudes and all supported scales. Full suite: **128 passed**.

Reduced resolution cannot retain narrow gaps or every architectural detail.
The later continuity update adds road-sized car variants at reduced scales;
other custom authored prefabs remain 1:1 only. Native regional vegetation/props
remain available. Upstream feature minima and elevation compression can prevent exact
proportional vertical scaling. Camera auto-framing does not measure physical size.
Actual Minecraft client loading remains unverified.
