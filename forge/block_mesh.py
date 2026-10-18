"""Preview/OBJ meshes from actual generated blocks, including architectural shapes.

This module never generates Minecraft blocks. Arnis remains their sole renderer.
Flat preview colours are derived from upstream's attributed map-renderer palette.
"""
from __future__ import annotations

import json
import re
import struct
from array import array
from functools import lru_cache
from pathlib import Path

import numpy as np

from .assets import BLOCK_COLORS

COLOR_FILE=Path(__file__).resolve().parents[1]/'third_party/arnis-notices/block-colors.json'
UPSTREAM_COLORS=json.loads(COLOR_FILE.read_text()) if COLOR_FILE.is_file() else {}
INVISIBLE={'air','cave_air','void_air','light','structure_void','barrier'}


def state_parts(state):
    name,_,values=state.removeprefix('minecraft:').partition('[')
    properties=dict(p.split('=',1) for p in values.rstrip(']').split(',') if '=' in p)
    return name,properties


@lru_cache(maxsize=4096)
def block_boxes(state):
    """Vanilla-style normalized boxes. Unknown special models stay approximate."""
    name,p=state_parts(state)
    if name in INVISIBLE:return ()
    full=((0.,0.,0.,1.,1.,1.),)
    if name.endswith('_slab'):
        return full if p.get('type')=='double' else ((0,.5,0,1,1,1),) if p.get('type')=='top' else ((0,0,0,1,.5,1),)
    if name.endswith('_stairs'):
        top=p.get('half')=='top';base=(0,.5,0,1,1,1) if top else (0,0,0,1,.5,1)
        facing=p.get('facing','north');halves={'north':{(0,0),(1,0)},'east':{(1,0),(1,1)},'south':{(0,1),(1,1)},'west':{(0,0),(0,1)}}
        step=set(halves.get(facing,halves['north']));shape=p.get('shape','straight')
        directions=['north','east','south','west'];index=directions.index(facing) if facing in directions else 0
        if shape.startswith(('inner_','outer_')):
            side=halves[directions[(index+(-1 if shape.endswith('left') else 1))%4]]
            step=step|side if shape.startswith('inner') else step&side
        return (base,)+tuple((x*.5,0 if top else .5,z*.5,(x+1)*.5,.5 if top else 1,(z+1)*.5) for x,z in sorted(step))
    if name.endswith('_fence') or name.endswith('_wall'):
        wall=name.endswith('_wall');a,b=(.25,.75) if wall else (.375,.625)
        boxes=[(a,0,a,b,1.5,b)] if p.get('up','true')!='false' or not wall else []
        for direction in ('north','south','east','west'):
            connected=p.get(direction,'false')
            if connected not in {'true','low','tall'}:continue
            if wall:
                bounds={'north':(.25,0,0,.75,1.5 if connected=='tall' else 1,.5),'south':(.25,0,.5,.75,1.5 if connected=='tall' else 1,1),
                        'west':(0,0,.25,.5,1.5 if connected=='tall' else 1,.75),'east':(.5,0,.25,1,1.5 if connected=='tall' else 1,.75)}
                boxes.append(bounds[direction])
            else:
                for lo,hi in ((.375,.5625),(.75,.9375)):
                    boxes.append({'north':(.4375,lo,0,.5625,hi,.5),'south':(.4375,lo,.5,.5625,hi,1),
                        'west':(0,lo,.4375,.5,hi,.5625),'east':(.5,lo,.4375,1,hi,.5625)}[direction])
        return tuple(boxes)
    if name.endswith('_pane') or name=='iron_bars':
        boxes=[(.4375,0,.4375,.5625,1,.5625)]
        for direction in ('north','south','east','west'):
            if p.get(direction)!='true':continue
            boxes.append({'north':(.4375,0,0,.5625,1,.5),'south':(.4375,0,.5,.5625,1,1),
                'west':(0,0,.4375,.5,1,.5625),'east':(.5,0,.4375,1,1,.5625)}[direction])
        return tuple(boxes)
    if name.endswith('_carpet'):return ((0,0,0,1,.0625,1),)
    if name=='snow':return ((0,0,0,1,int(p.get('layers',1))/8,1),)
    if name in {'dirt_path','farmland'}:return ((0,0,0,1,.9375,1),)
    if name in {'water','lava'}:return ((0,0,0,1,.875,1),)
    if name.endswith('_trapdoor'):
        if p.get('open')!='true':return ((0,.8125 if p.get('half')=='top' else 0,0,1,1 if p.get('half')=='top' else .1875,1),)
        return ((0,0,0,1,1,.1875),) if p.get('facing','north') in {'north','south'} else ((0,0,0,.1875,1,1),)
    if name.endswith('_door') or name.endswith('_fence_gate'):
        facing=p.get('facing','north');vertical=facing in {'north','south'}
        if p.get('open')=='true':vertical=not vertical
        return ((0,0,.4375,1,1,.625),) if vertical else ((.4375,0,0,.625,1,1),)
    if name.endswith('torch') or name=='end_rod':return ((.4375,0,.4375,.5625,.75,.5625),)
    if name.endswith('_bed'):return ((0,0,0,1,.5625,1),)
    if name in {'chest','trapped_chest','ender_chest'}:return ((.0625,0,.0625,.9375,.875,.9375),)
    if name.endswith('_pressure_plate'):return ((.0625,0,.0625,.9375,.0625,.9375),)
    if name in {'short_grass','tall_grass','fern','large_fern','dead_bush','dandelion','poppy','blue_orchid','oxeye_daisy','cornflower','wheat','carrots','potatoes','sugar_cane','cobweb'} or name.endswith(('_tulip','_sapling','_mushroom')):
        return ((.1,0,.46,.9,.8,.54),(.46,0,.1,.54,.8,.9))
    return full


def block_color(name):
    if name in UPSTREAM_COLORS:return UPSTREAM_COLORS[name]
    if name in BLOCK_COLORS:return BLOCK_COLORS[name]
    for ending in ('_stairs','_slab','_wall'):
        if name.endswith(ending):
            base=name[:-len(ending)]
            for candidate in (base,base+'s',base+'_planks',base+'_block'):
                if candidate in UPSTREAM_COLORS:return UPSTREAM_COLORS[candidate]
    if 'glass' in name:return '#a3c9d1'
    if 'leaves' in name:return '#528344'
    if 'water' in name:return '#3b56a5'
    if any(k in name for k in ('stone','cobble','andesite')):return '#808080'
    if 'dirt' in name or 'mud' in name:return '#8b5a2b'
    if 'sand' in name:return '#dbd3a0'
    if 'grass' in name:return '#567d46'
    if any(k in name for k in ('log','wood','plank','fence')):return '#977748'
    return '#99958e'


def _rectangles(mask):
    mask=mask.copy()
    for row in range(mask.shape[0]):
        while np.any(mask[row]):
            col=int(np.flatnonzero(mask[row])[0]);value=int(mask[row,col]);right=col+1
            while right<mask.shape[1] and mask[row,right]==value:right+=1
            bottom=row+1
            while bottom<mask.shape[0] and np.all(mask[bottom,col:right]==value):bottom+=1
            mask[row:bottom,col:right]=0
            yield value,row,col,bottom,right


def _face(axis,plane,row,col,bottom,right,sign):
    if axis==0:points=[(col,plane,row),(col,plane,bottom),(right,plane,bottom),(right,plane,row)]
    elif axis==1:points=[(col,row,plane),(right,row,plane),(right,bottom,plane),(col,bottom,plane)]
    else:points=[(plane,row,col),(plane,bottom,col),(plane,bottom,right),(plane,row,right)]
    return points if sign>0 else list(reversed(points))


def voxel_faces(blocks,palette):
    """Greedy opaque faces and detailed partial blocks; no exported blocks change."""
    names=[state_parts(s)[0] for s in palette]
    full=np.array([block_boxes(s)==((0.,0.,0.,1.,1.,1.),) for s in palette])
    opaque=full & np.array(['glass' not in n and n not in INVISIBLE for n in names])
    # Full cube faces merge only equal states; partial block faces stay local.
    for axis in range(3):
        for sign in (-1,1):
            neighbour=np.roll(blocks,-sign,axis=axis)
            boundary=[slice(None)]*3;boundary[axis]=-1 if sign>0 else 0;neighbour[tuple(boundary)]=0
            visible=full[blocks] & ~opaque[neighbour]
            visible &= ~((blocks==neighbour) & ~opaque[blocks])
            for plane in range(blocks.shape[axis]):
                section=np.take(blocks,plane,axis=axis)
                mask=np.where(np.take(visible,plane,axis=axis),section,0)
                if not mask.any():continue
                for value,row,col,bottom,right in _rectangles(mask):
                    yield names[value],_face(axis,plane+(sign>0),row,col,bottom,right,sign)
            del neighbour,visible
    special=np.array([bool(block_boxes(s)) and not full[i] for i,s in enumerate(palette)])
    for y,z,x in np.argwhere(special[blocks]):
        state_id=int(blocks[y,z,x]);name=names[state_id]
        for x0,y0,z0,x1,y1,z1 in block_boxes(palette[state_id]):
            for axis,lo,hi,row,col,bottom,right in ((0,y+y0,y+y1,z+z0,x+x0,z+z1,x+x1),
                    (1,z+z0,z+z1,y+y0,x+x0,y+y1,x+x1),(2,x+x0,x+x1,y+y0,z+z0,y+y1,z+z1)):
                for sign,plane in ((-1,lo),(1,hi)):
                    coords=[y,z,x];coords[axis]+=sign
                    flush=(lo==(y,z,x)[axis]) if sign<0 else (hi==(y,z,x)[axis]+1)
                    if flush and all(0<=c<bound for c,bound in zip(coords,blocks.shape)):
                        adjacent=int(blocks[tuple(coords)])
                        if opaque[adjacent] or adjacent==state_id:continue
                    yield name,_face(axis,plane,row,col,bottom,right,sign)


def export_block_mesh(blocks,palette,output:Path,max_preview_triangles=2_000_000):
    """Full-resolution OBJ plus compact material-batched browser mesh binary."""
    output=Path(output);batches={};faces=0;vertex=0;preview_triangles=0
    with (output/'scene.obj').open('w',encoding='utf8',newline='\n') as obj:
        obj.write('# Exact generated Arnis block positions; partial shapes approximated from block states\nmtllib scene.mtl\n')
        previous=None
        for material,points in voxel_faces(blocks,palette):
            faces+=1
            if material!=previous:obj.write(f'usemtl {material}\n');previous=material
            for point in points:obj.write('v '+' '.join(f'{float(v):g}' for v in point)+'\n')
            obj.write(f'f {vertex+1} {vertex+2} {vertex+3} {vertex+4}\n');vertex+=4
            batch=batches.setdefault(material,array('f'))
            if preview_triangles<max_preview_triangles:
                for index in (0,1,2,0,2,3):batch.extend(points[index])
                preview_triangles+=2
    materials=[];offset=0
    with (output/'scene.mtl').open('w',encoding='utf8',newline='\n') as mtl:
        for name,data in batches.items():
            color=block_color(name);opacity=.65 if 'glass' in name else .85 if name=='water' else 1
            mtl.write(f'newmtl {name}\nKd '+' '.join(f'{int(color[i:i+2],16)/255:.4f}' for i in (1,3,5))+f'\nd {opacity}\n\n')
            if data:materials.append({'name':name,'color':color,'opacity':opacity,'offset':offset,'count':len(data)//3})
            offset+=len(data)*4
    header={'format':'RealityForgeMesh1','materials':materials,'triangles':preview_triangles,
            'full_mesh_quads':faces,'preview_limited':preview_triangles<faces*2}
    encoded=json.dumps(header,separators=(',',':')).encode('utf8');encoded+=b' '*((-len(encoded))%4)
    with (output/'world-mesh.bin').open('wb') as stream:
        stream.write(struct.pack('<I',len(encoded)));stream.write(encoded)
        for data in batches.values():data.tofile(stream)
    return header
