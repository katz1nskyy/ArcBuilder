"""Remove fully matched stock cars without disabling Arnis's other 3D props."""
import json
from pathlib import Path

import numpy as np
from shapely import contains_xy


def remove_stock_cars(blocks,palette,layers,changed_columns,enabled=True):
    report={'removed':0,'blocks_removed':0,'by_model':{},'enabled':enabled,
            'method':'Complete stock-car fingerprints in mapped parking; other native structures retained'}
    if not enabled or layers.parking.is_empty:return report
    path=Path(__file__).resolve().parents[1]/'third_party/arnis-notices/native-car-masks.json'
    masks=json.loads(path.read_text())['cars']
    names=[];remap=[]
    for state in palette:
        name=state.split('[')[0]
        if name not in names:names.append(name)
        remap.append(names.index(name))
    volume=np.array(remap,np.uint16)[blocks]
    frequencies=np.bincount(volume.ravel(),minlength=len(names))
    z,x=np.indices(blocks.shape[1:]);parking=contains_xy(layers.parking,x+.5,z+.5)
    # A roof or wall cannot be removed on a partial resemblance: every voxel
    # in the supported upstream fingerprint must match, within mapped parking.
    for model in masks:
        if any(name not in names for name in model['palette'][1:]):continue
        template=np.zeros(model['shape'],np.uint16)
        for y,z,x,index in model['voxels']:template[y,z,x]=names.index(model['palette'][index])
        for turns in range(4):
            rotated=np.rot90(template,-turns,axes=(1,2));ys,zs,xs=np.where(rotated!=0)
            expected=rotated[ys,zs,xs];anchor=int(np.argmin(frequencies[expected]))
            ay,az,ax=int(ys[anchor]),int(zs[anchor]),int(xs[anchor])
            locations=np.argwhere((volume==expected[anchor]) & parking[None,:,:])
            h,d,w=rotated.shape
            for py,pz,px in locations:
                y,z,x=int(py-ay),int(pz-az),int(px-ax)
                if min(y,z,x)<0 or y+h>len(blocks) or z+d>blocks.shape[1] or x+w>blocks.shape[2]:continue
                if not parking[z+zs,x+xs].all():continue
                if not np.array_equal(volume[y+ys,z+zs,x+xs],expected):continue
                blocks[y+ys,z+zs,x+xs]=0;volume[y+ys,z+zs,x+xs]=0
                changed_columns[z+zs,x+xs]=True
                report['removed']+=1;report['blocks_removed']+=len(ys)
                report['by_model'][model['name']]=report['by_model'].get(model['name'],0)+1
    return report
