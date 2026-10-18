"""Preview/OBJ meshes from actual generated blocks, including architectural shapes.

This module never generates Minecraft blocks. Arnis remains their sole renderer.
Flat preview colours are derived from upstream's attributed map-renderer palette.
"""
from __future__ import annotations

import json
import math
import re
import struct
import itertools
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
    if name=='lily_pad':return ((0,.015625,0,1,.03125,1),)
    if name in {'vine','glow_lichen','sculk_vein'}:
        faces={'north':(0,0,0,1,1,.03125),'south':(0,0,.96875,1,1,1),
            'west':(0,0,0,.03125,1,1),'east':(.96875,0,0,1,1,1),
            'up':(0,.96875,0,1,1,1),'down':(0,0,0,1,.03125,1)}
        return tuple(bounds for key,bounds in faces.items() if p.get(key)=='true')
    if name.endswith('_button'):
        thickness=.0625 if p.get('powered')=='true' else .125
        if p.get('face')=='floor':return ((.3125,0,.375,.6875,thickness,.625),)
        if p.get('face')=='ceiling':return ((.3125,1-thickness,.375,.6875,1,.625),)
        return ({'north':(.3125,.375,1-thickness,.6875,.625,1),'south':(.3125,.375,0,.6875,.625,thickness),
            'east':(0,.375,.3125,thickness,.625,.6875),'west':(1-thickness,.375,.3125,1,.625,.6875)}.get(p.get('facing','north')),)
    if name.endswith(('_head','_skull')):
        if '_wall_' in name:
            return ({'north':(.25,.25,.5,.75,.75,1),'south':(.25,.25,0,.75,.75,.5),
                'east':(0,.25,.25,.5,.75,.75),'west':(.5,.25,.25,1,.75,.75)}.get(p.get('facing','north')),)
        return ((.25,0,.25,.75,.5,.75),)
    if name in {'lantern','soul_lantern'}:
        shift=.1875 if p.get('hanging')=='true' else 0
        return ((.3125,shift,.3125,.6875,.4375+shift,.6875),(.375,.4375+shift,.375,.625,.5+shift,.625),(.4375,.5+shift,.4375,.5625,.625+shift,.5625))
    if name=='chain' or name=='end_rod':
        a,b=(.40625,.59375) if name=='chain' else (.4375,.5625)
        axis=p.get('axis') or ('x' if p.get('facing') in {'east','west'} else 'z' if p.get('facing') in {'north','south'} else 'y')
        return ((0,a,a,1,b,b),) if axis=='x' else ((a,a,0,b,b,1),) if axis=='z' else ((a,0,a,b,1,b),)
    if name=='flower_pot' or name.startswith('potted_'):
        pot=((.3125,0,.3125,.6875,.375,.6875),)
        return pot+((.2,.375,.46,.8,.95,.54),(.46,.375,.2,.54,.95,.8)) if name.startswith('potted_') else pot
    if name in {'cauldron','water_cauldron','lava_cauldron','powder_snow_cauldron'}:
        return ((0,0,0,1,.25,1),(0,.25,0,.125,1,1),(.875,.25,0,1,1,1),(.125,.25,0,.875,1,.125),(.125,.25,.875,.875,1,1))
    if name.endswith(('_wall_sign','_wall_hanging_sign')):
        return ({'north':(0,.25,.875,1,.75,1),'south':(0,.25,0,1,.75,.125),
            'east':(0,.25,0,.125,.75,1),'west':(.875,.25,0,1,.75,1)}.get(p.get('facing','north')),)
    if name=='snow':return ((0,0,0,1,int(p.get('layers',1))/8,1),)
    if name in {'dirt_path','farmland'}:return ((0,0,0,1,.9375,1),)
    if name in {'water','lava'}:return ((0,0,0,1,.875,1),)
    if name.endswith('_trapdoor'):
        if p.get('open')!='true':return ((0,.8125 if p.get('half')=='top' else 0,0,1,1 if p.get('half')=='top' else .1875,1),)
        return ({'north':(0,0,.8125,1,1,1),'south':(0,0,0,1,1,.1875),
            'east':(0,0,0,.1875,1,1),'west':(.8125,0,0,1,1,1)}[p.get('facing','north')],)
    if name.endswith('_door') or name.endswith('_fence_gate'):
        facing=p.get('facing','north');vertical=facing in {'north','south'}
        if p.get('open')=='true':vertical=not vertical
        return ((0,0,.4375,1,1,.625),) if vertical else ((.4375,0,0,.625,1,1),)
    if name.endswith('torch'):return ((.4375,0,.4375,.5625,.75,.5625),)
    if name.endswith('_bed'):return ((0,0,0,1,.5625,1),)
    if name in {'chest','trapped_chest','ender_chest'}:return ((.0625,0,.0625,.9375,.875,.9375),)
    if name.endswith('_pressure_plate'):return ((.0625,0,.0625,.9375,.0625,.9375),)
    if name in {'short_grass','tall_grass','fern','large_fern','dead_bush','dandelion','poppy','blue_orchid','oxeye_daisy','cornflower','wheat','carrots','potatoes','sugar_cane','cobweb'} or name.endswith(('_tulip','_sapling','_mushroom')):
        return ((.1,0,.46,.9,.8,.54),(.46,0,.1,.54,.8,.9))
    return full


def block_color(name):
    if re.fullmatch(r'entity_rgb_[0-9a-f]{6}',name):return '#'+name[-6:]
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


def entity_faces(entities,origin,bounds):
    """Vanilla item-frame positions and flat item/board approximations."""
    for tag in entities:
        if str(tag.get('id',''))=='minecraft:armor_stand':
            yield from armour_stand_faces(tag,origin,bounds)
            continue
        if str(tag.get('id','')) not in {'minecraft:item_frame','minecraft:glow_item_frame'}:continue
        anchor=[int(tag[k]) for k in ('TileX','TileY','TileZ')] if all(k in tag for k in ('TileX','TileY','TileZ')) else list(map(int,tag.get('block_pos',[])))
        if len(anchor)!=3:continue
        x,y,z=[anchor[i]-origin[i] for i in range(3)]
        if not all(0<=v<b for v,b in zip((x,y,z),bounds)):continue
        facing=int(tag.get('Facing',2));thin=.0625
        boxes={2:(.125,.125,1-thin,.875,.875,1),3:(.125,.125,0,.875,.875,thin),
            4:(1-thin,.125,.125,1,.875,.875),5:(0,.125,.125,thin,.875,.875),
            0:(.125,1-thin,.125,.875,1,.875),1:(.125,0,.125,.875,thin,.875)}
        board=boxes.get(facing,boxes[2]);parts=[]
        if not bool(tag.get('Invisible',0)):parts.append(('oak_planks',board))
        item=tag.get('Item',{});name=str(item.get('id','')).removeprefix('minecraft:')
        if name:
            # Frame artwork/resource-pack textures are not in this flat-colour
            # renderer. Preserve geometry/placement and distinguish light items.
            lo=list(board[:3]);hi=list(board[3:]);axis=2 if facing in (2,3) else 0 if facing in (4,5) else 1
            for a in range(3):
                if a!=axis:lo[a]+=.0625;hi[a]-=.0625
            if facing in (2,4,0):lo[axis]-=.03125
            else:hi[axis]+=.03125
            parts.append(('gray_concrete' if name=='firework_star' else 'smooth_stone' if name=='filled_map' else name,tuple(lo+hi)))
        for material,(x0,y0,z0,x1,y1,z1) in parts:
            for axis,lo,hi,row,col,bottom,right in ((0,y+y0,y+y1,z+z0,x+x0,z+z1,x+x1),
                (1,z+z0,z+z1,y+y0,x+x0,y+y1,x+x1),(2,x+x0,x+x1,y+y0,z+z0,y+y1,z+z1)):
                yield material,_face(axis,lo,row,col,bottom,right,-1)
                yield material,_face(axis,hi,row,col,bottom,right,1)


def armour_stand_faces(tag,origin,bounds):
    if 'Pos' not in tag or bool(tag.get('Invisible',0)):return
    x,y,z=[float(v)-origin[i] for i,v in enumerate(tag['Pos'])]
    if not (0<=x<bounds[0] and 0<=z<bounds[2] and 0<=y<=bounds[1]+1):return
    equipment=tag.get('ArmorItems',[]);colours=[]
    for i in range(4):
        item=equipment[i] if i<len(equipment) else {}
        dye=item.get('components',{}).get('minecraft:dyed_color',{})
        colour=int(dye.get('rgb',0x997755)) if isinstance(dye,dict) else int(dye)
        colours.append(f'entity_rgb_{colour:06x}')
    size=.5 if bool(tag.get('Small',0)) else 1
    yaw=math.radians(float(tag.get('Rotation',[0,0])[0]));c,s=math.cos(yaw),math.sin(yaw)
    # Flat-colour armour/pose approximation; the entity NBT is authoritative.
    parts=[(3,(-.23,1.55,-.23,.23,1.98,.23)),(2,(-.27,.9,-.15,.27,1.55,.15)),
           (2,(-.45,.9,-.12,-.28,1.52,.12)),(2,(.28,.9,-.12,.45,1.52,.12)),
           (1,(-.24,.14,-.13,-.02,.9,.13)),(1,(.02,.14,-.13,.24,.9,.13)),
           (0,(-.24,0,-.16,-.02,.16,.16)),(0,(.02,0,-.16,.24,.16,.16))]
    for colour,(a,b,d,e,f,g) in parts:
        for axis,lo,hi,row,col,bottom,right in ((0,b,f,d,a,g,e),(1,d,g,b,a,f,e),(2,a,e,b,d,f,g)):
            for sign,plane in ((-1,lo),(1,hi)):
                points=_face(axis,plane,row,col,bottom,right,sign)
                yield colours[colour],[(x+(px*c-pz*s)*size,y+py*size,z+(px*s+pz*c)*size) for px,py,pz in points]


def export_block_mesh(blocks,palette,output:Path,max_preview_triangles=None,entities=(),origin=(0,0,0)):
    """Full-resolution OBJ plus compact material-batched browser mesh binary."""
    output=Path(output);batches={};faces=0;vertex=0;preview_triangles=0
    with (output/'scene.obj').open('w',encoding='utf8',newline='\n') as obj:
        obj.write('# Exact generated Arnis block positions; partial shapes approximated from block states\nmtllib scene.mtl\n')
        previous=None
        faces_source=itertools.chain(voxel_faces(blocks,palette),entity_faces(entities,origin,(blocks.shape[2],blocks.shape[0],blocks.shape[1])))
        for material,points in faces_source:
            faces+=1
            if material!=previous:obj.write(f'usemtl {material}\n');previous=material
            for point in points:obj.write('v '+' '.join(f'{float(v):g}' for v in point)+'\n')
            obj.write(f'f {vertex+1} {vertex+2} {vertex+3} {vertex+4}\n');vertex+=4
            batch=batches.setdefault(material,array('f'))
            if max_preview_triangles is None or preview_triangles<max_preview_triangles:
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
