"""Rebuild removal-only fingerprints from the pinned Arnis source and assets."""
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from forge.prefab_formats import read_prefab


def build():
    root=ROOT/'third_party/arnis'
    source=(root/'src/structures/schematic.rs').read_text().split('fn map_structure_block')[1].split('Some(BlockWithProperties')[0]
    definitions=(root/'src/block_definitions.rs').read_text()
    constants=dict(re.findall(r'pub const (\w+): Block = Block::new\((\d+)\)',definitions))
    names=dict(re.findall(r'(\d+) => "([\w]+)"',definitions))
    lookup={}
    for arm,constant in re.findall(r'((?:"[\w]+"\s*\|?\s*)+) => (\w+)',source):
        for name in re.findall(r'"([\w]+)"',arm):
            if constant in constants and constants[constant] in names:
                lookup[name]='minecraft:'+names[constants[constant]]
    masks=[]
    for path in sorted((root/'assets/structures').glob('car*.schem')):
        prefab=read_prefab(path);palette=['minecraft:air'];remap=[]
        for state in prefab.palette:
            name=lookup.get(state.split('[')[0].removeprefix('minecraft:'),'minecraft:air')
            if name not in palette:palette.append(name)
            remap.append(palette.index(name))
        voxels=np.array(remap)[prefab.blocks]
        masks.append({'name':path.name,'shape':list(voxels.shape),'palette':palette,
                      'voxels':[[int(y),int(z),int(x),int(voxels[y,z,x])] for y,z,x in np.argwhere(voxels!=0)]})
    output=ROOT/'third_party/arnis-notices/native-car-masks.json'
    output.write_text(json.dumps({'source':'Arnis 3.3.0 bundled car assets; removal fingerprints only. See upstream credits and licence.',
                                 'cars':masks},separators=(',',':')),encoding='utf8')
    print(output)


if __name__=='__main__':build()
