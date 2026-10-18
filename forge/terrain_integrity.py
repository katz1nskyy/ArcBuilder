"""Detect and repair missing terrain columns, without flattening valid terrain."""
from collections import Counter, deque

import numpy as np
from shapely import Point

from .osm_placement import PAVING, SOILS, SOFT


def terrain_surfaces(blocks, palette):
    names = [state.split('[')[0].removeprefix('minecraft:') for state in palette]
    natural = SOILS | PAVING | {'stone', 'deepslate', 'sandstone', 'red_sandstone', 'tuff', 'calcite',
        'granite', 'diorite', 'terracotta', 'water', 'ice', 'packed_ice', 'blue_ice', 'farmland', 'snow'}
    accepted = np.array([name in natural or name.endswith(('_terracotta', '_concrete', '_concrete_powder', '_ore')) for name in names])
    matches = accepted[blocks]
    heights = np.where(matches.any(axis=0), len(blocks)-1-np.argmax(matches[::-1], axis=0), -1)
    # A concrete roof is not the terrain datum. Prefer actual soil when it is
    # present, including a paved cap at most two blocks above that soil.
    soil = np.array([name in SOILS for name in names])[blocks]
    soil_top = np.where(soil.any(axis=0), len(blocks)-1-np.argmax(soil[::-1], axis=0), -1)
    heights = np.where((soil_top>=0)&(heights>soil_top+2), soil_top, heights)
    # In flat worlds native buildings may replace the entire soil column with
    # an architectural foundation. Structural blocks directly above the base
    # is supported ground, not a hole (and its roof is not the ground datum).
    if len(blocks)>1:
        from .block_mesh import block_boxes
        foundation=np.array([bool(block_boxes(state)) and name not in SOFT and not name.endswith(('_leaves','_sapling'))
                             for state,name in zip(palette,names)])
        heights=np.where((heights<0)&foundation[blocks[1]],1,heights)
    z, x = np.indices(heights.shape)
    return heights.astype(np.int32), blocks[np.maximum(heights, 0), z, x].copy()


def audit_terrain(blocks, palette):
    heights, _ = terrain_surfaces(blocks, palette)
    return {'columns': int(heights.size), 'missing_surface_columns': int((heights < 0).sum())}


def repair_terrain(blocks, palette, layers, changed_columns):
    heights, materials = terrain_surfaces(blocks, palette)
    missing = heights < 0
    report = {'columns': int(missing.size), 'missing_surface_columns_before': int(missing.sum()),
              'repaired_columns': 0, 'filled_blocks': 0, 'missing_surface_columns_after': 0,
              'solid_ground_requested': True}
    if not missing.any():
        return blocks, report
    if missing.all():
        raise ValueError('No reliable terrain surface was generated. Refusing to export an empty map.')
    def state_id(state):
        if state not in palette: palette.append(state)
        return palette.index(state)
    stone, dirt, grass, bedrock, water = map(state_id, ['minecraft:stone', 'minecraft:dirt', 'minecraft:grass_block', 'minecraft:bedrock', 'minecraft:water[level=0]'])
    air = np.array([s.split('[')[0] in {'minecraft:air', 'minecraft:cave_air', 'minecraft:void_air'} for s in palette])
    depth, width = missing.shape
    def neighbours(z, x):
        return [(nz, nx) for nz, nx in ((z-1,x), (z+1,x), (z,x-1), (z,x+1)) if 0 <= nz < depth and 0 <= nx < width]
    queue = deque(); queued = np.zeros_like(missing)
    # Seed only the hole boundary; don't push every valid world column.
    for z, x in np.argwhere(missing):
        if any(heights[nz,nx] >= 0 for nz,nx in neighbours(z,x)):
            queue.append((int(z),int(x))); queued[z,x] = True
    while queue:
        z, x = queue.popleft()
        around = [(nz,nx) for nz,nx in neighbours(z,x) if heights[nz,nx] >= 0]
        height = max(1, int(np.median([heights[nz,nx] for nz,nx in around])))
        chosen = Counter(int(materials[nz,nx]) for nz,nx in around).most_common(1)[0][0]
        point = Point(x+.5,z+.5)
        if layers.water.covers(point):
            chosen = water
        elif layers.road_area.covers(point):
            road = layers.nearest_road(point)
            if road and road['tags'].get('bridge') not in {'yes','viaduct'} and road['tags'].get('tunnel') not in {'yes','building_passage'}:
                chosen = state_id('minecraft:gravel' if road['tags'].get('surface') in {'gravel','unpaved'} else 'minecraft:gray_concrete')
                air = np.array([s.split('[')[0] in {'minecraft:air','minecraft:cave_air','minecraft:void_air'} for s in palette])
        # Use the surrounding surface and fill only air. Existing water, floors,
        # roads, bridges, tunnel structures and buildings are never overwritten.
        if height >= len(blocks): blocks = np.pad(blocks, ((0,height+1-len(blocks)),(0,0),(0,0)))
        column = blocks[:height+1,z,x]; empty = air[column]
        values = np.full(height+1, stone, dtype=np.uint16)
        values[0] = bedrock
        values[max(1,height-1):height] = dirt
        values[height] = chosen if chosen else grass
        column[empty] = values[empty]
        report['filled_blocks'] += int(empty.sum()); report['repaired_columns'] += 1
        heights[z,x] = height; materials[z,x] = values[height]; changed_columns[z,x] = True
        for nz,nx in neighbours(z,x):
            if heights[nz,nx] < 0 and not queued[nz,nx]:
                queued[nz,nx] = True; queue.append((nz,nx))
    report['missing_surface_columns_after'] = audit_terrain(blocks,palette)['missing_surface_columns']
    if report['missing_surface_columns_after']:
        raise ValueError('Terrain coverage verification failed. No incomplete world was exported.')
    return blocks, report
