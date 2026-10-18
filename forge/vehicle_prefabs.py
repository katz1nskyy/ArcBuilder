"""Road-sized variants of local cars, with explicit lossy scale/yaw metadata."""
import math
from dataclasses import replace

import numpy as np

from .prefab_formats import rotate_prefab


def road_vehicle(prefab, record, metres_per_block, heading):
    height, depth, width = prefab.blocks.shape
    short = min(width, depth)
    # Many showcase cars are authored at 2+ blocks/metre. A passenger car is
    # about 2 m wide; never put a 5-metre-wide display build across two lanes.
    factor = min(1, 2 / short) / metres_per_block
    shape = tuple(max(1, round(size * factor)) for size in prefab.blocks.shape)
    if max(shape[1:]) < 2:
        raise ValueError('vehicle_below_two_blocks_at_selected_scale')
    scaled = shape != prefab.blocks.shape
    asset = prefab
    if scaled:
        result = np.zeros(shape, np.uint16)
        for y,z,x in np.ndindex(shape):
            ranges = [(int(i*old/new), max(int(i*old/new)+1, math.ceil((i+1)*old/new)))
                      for i,old,new in zip((y,z,x),prefab.blocks.shape,shape)]
            sample = prefab.blocks[tuple(slice(a,b) for a,b in ranges)]
            values, counts = np.unique(sample[sample!=0], return_counts=True)
            if len(values):result[y,z,x] = values[np.argmax(counts)]
        # Item frames, sign text and block-entity decorations have fixed native
        # sizes and cannot be safely compressed onto the smaller body.
        asset = replace(prefab, blocks=result, block_entities=[], entities=[])
    angle = (heading - (90 if record.get('forward_axis')=='z' else 0)) % 360
    quarter = round(angle / 90) % 4
    asset = rotate_prefab(asset,quarter)
    residual = (angle-quarter*90+180)%360-180
    rotated = abs(residual)>0.01
    if rotated:
        h,d,w=asset.blocks.shape;theta=math.radians(residual);c,s=math.cos(theta),math.sin(theta)
        target_w=math.ceil(abs(w*c)+abs(d*s)-1e-9);target_d=math.ceil(abs(d*c)+abs(w*s)-1e-9)
        z,x=np.indices((target_d,target_w));tx=x+.5-target_w/2;tz=z+.5-target_d/2
        sx=np.floor(tx*c+tz*s+w/2).astype(int);sz=np.floor(-tx*s+tz*c+d/2).astype(int)
        valid=(sx>=0)&(sx<w)&(sz>=0)&(sz<d)
        result=np.zeros((h,target_d,target_w),np.uint16)
        result[:,valid]=asset.blocks[:,sz[valid],sx[valid]]
        asset=replace(asset,blocks=result,block_entities=[],entities=[])
    return asset, {'resampled':scaled or rotated,'scale_factor':factor,'yaw_degrees':round(angle,2),
                   'original_dimensions':[width,height,depth],
                   'omitted_fixed_size_entities':len(prefab.entities) if scaled or rotated else 0,
                   'omitted_block_entity_details':len(prefab.block_entities) if scaled or rotated else 0}
