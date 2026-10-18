"""Patch newly generated Arnis regions while retaining native world metadata."""
from __future__ import annotations

import copy
import io
import json
import math
import struct
import time
import uuid
import zlib
from pathlib import Path

import nbtlib as n
import numpy as np

from .anvil_reader import AIR, region_chunks, unpack_states
from .minecraft import _pack_longs, _state_tag


def rewrite_region(path, updates):
    """Atomically replace selected chunk records; copy all other records verbatim."""
    path=Path(path);original=path.read_bytes() if path.is_file() else bytes(8192)
    header=bytearray(original[:8192]);records={}
    for slot in range(1024):
        location=struct.unpack_from('>I',original,slot*4)[0]
        if location:
            sector,count=location>>8,location&255
            records[slot]=original[sector*4096:(sector+count)*4096]
    for (cx,cz),tag in updates.items():
        stream=io.BytesIO();n.File(tag).write(stream);data=zlib.compress(stream.getvalue(),6)
        payload=struct.pack('>I',len(data)+1)+b'\x02'+data
        if len(payload)>255*4096:raise ValueError('Patched chunk exceeds Anvil sector capacity')
        slot=cx%32+32*(cz%32);records[slot]=payload+bytes((-len(payload))%4096)
        struct.pack_into('>I',header,4096+slot*4,int(time.time()))
    temporary=path.with_suffix('.tmp');path.parent.mkdir(parents=True,exist_ok=True)
    with temporary.open('wb') as stream:
        stream.write(header);sector=2
        for slot,data in sorted(records.items()):
            struct.pack_into('>I',header,slot*4,(sector<<8)|(len(data)//4096))
            stream.write(data);sector+=len(data)//4096
        stream.seek(0);stream.write(header)
    temporary.replace(path)


def _dimension_limits(world, level):
    dimension=level.get('WorldGenSettings',{}).get('dimensions',{}).get('minecraft:overworld',{}).get('type')
    if isinstance(dimension,dict):return int(dimension['min_y']),int(dimension['height'])
    if str(dimension).startswith('arnis'):
        for path in (world/'datapacks').rglob('*.json'):
            if 'dimension_type' in path.parts:
                data=json.loads(path.read_text())
                if 'min_y' in data and 'height' in data:return data['min_y'],data['height']
    return -64,384


def _heightmaps(chunk,min_y,height):
    maps={key:np.zeros((16,16),np.uint32) for key in ('WORLD_SURFACE','OCEAN_FLOOR','MOTION_BLOCKING','MOTION_BLOCKING_NO_LEAVES')}
    for section in chunk.get('sections',[]):
        if 'block_states' not in section:continue
        values,palette=unpack_states(section['block_states']);names=[s.split('[')[0] for s in palette]
        air=np.array([name in AIR for name in names]);fluid=np.array([name in {'minecraft:water','minecraft:lava'} for name in names])
        leaves=np.array([name.endswith('_leaves') for name in names])
        plants=np.array([name in {'minecraft:short_grass','minecraft:tall_grass','minecraft:fern','minecraft:large_fern','minecraft:light','minecraft:structure_void'} or name.endswith(('_sapling','_tulip','_torch')) for name in names])
        for key,accept in [('WORLD_SURFACE',~air),('OCEAN_FLOOR',~air&~fluid&~plants),('MOTION_BLOCKING',~air&~plants),('MOTION_BLOCKING_NO_LEAVES',~air&~plants&~leaves)]:
            matches=accept[values];tops=15-np.argmax(matches[::-1],axis=0)
            heights=np.where(matches.any(axis=0),int(section['Y'])*16+tops+1-min_y,0)
            maps[key]=np.maximum(maps[key],heights)
    chunk['Heightmaps']=n.Compound({key:_pack_longs(np.clip(values,0,height),max(1,height.bit_length())) for key,values in maps.items()})


def patch_java_volume(world,blocks,palette,native,changed_columns,removed_block_entities=(),added_block_entities=(),added_entities=(),remove_entity=None):
    """Apply the final export volume back into existing chunks, not a new world.

    Unchanged chunk records, terrain biomes, dimension packs, version and native
    entities survive. Changed chunks have heightmaps rebuilt and lighting reset.
    """
    world=Path(world);x0,y0,z0=native['origin'];height,depth,width=blocks.shape
    changed_chunks={(int(x+x0)//16,int(z+z0)//16) for z,x in np.argwhere(changed_columns)}
    remove_be=set(map(tuple,removed_block_entities));add_bes={}
    for original in added_block_entities:
        tag=copy.deepcopy(original);key=tuple(int(tag[k]) for k in ('x','y','z'))
        remove_be.add(key);add_bes.setdefault((key[0]//16,key[2]//16),[]).append(tag);changed_chunks.add((key[0]//16,key[2]//16))
    min_y,world_height=_dimension_limits(world,native['level'])
    state_tags=[_state_tag(state) for state in palette]
    touched=0;created=0
    region_paths=set((world/'region').glob('r.*.*.mca'))
    region_paths.update(world/'region'/f'r.{cx//32}.{cz//32}.mca' for cx,cz in changed_chunks)
    for region in sorted(region_paths):
        updates={}
        chunks={(cx,cz):chunk for cx,cz,chunk in region_chunks(region)} if region.is_file() else {}
        rx,rz=map(int,region.stem.split('.')[1:])
        for cx,cz in sorted(changed_chunks):
            if (cx//32,cz//32)!=(rx,rz) or (cx,cz) in chunks:continue
            chunks[cx,cz]=n.Compound({'DataVersion':n.Int(native['data_version']),
                'xPos':n.Int(cx),'zPos':n.Int(cz),'yPos':n.Int(min_y//16),'Status':n.String('minecraft:full'),
                'LastUpdate':n.Long(0),'InhabitedTime':n.Long(0),'sections':n.List[n.Compound]([]),
                'block_entities':n.List[n.Compound]([]),'block_ticks':n.List[n.Compound]([]),'fluid_ticks':n.List[n.Compound]([]),
                'PostProcessing':n.List[n.List[n.Short]]([n.List[n.Short]([]) for _ in range(world_height//16)]),
                'structures':n.Compound({'starts':n.Compound({}),'References':n.Compound({})})})
            created+=1
        for (cx,cz),chunk in sorted(chunks.items()):
            changed=False
            if (cx,cz) in changed_chunks:
                ax,az=max(x0,cx*16),max(z0,cz*16);bx,bz=min(x0+width,cx*16+16),min(z0+depth,cz*16+16)
                sections={int(s['Y']):s for s in chunk.get('sections',[])}
                for sy in range(y0//16,(y0+height-1)//16+1):
                    section=sections.get(sy)
                    if section is not None and 'block_states' in section:
                        values,local=unpack_states(section['block_states'])
                    else:values=np.zeros((16,16,16),np.uint16);local=['minecraft:air']
                    # Combine native outside-bbox states with this export's IDs.
                    combined=list(palette)
                    remap=[]
                    for state in local:
                        if state not in combined:combined.append(state)
                        remap.append(combined.index(state))
                    values=np.array(remap,np.uint16)[values]
                    ay,by=max(y0,sy*16),min(y0+height,sy*16+16)
                    values[ay-sy*16:by-sy*16,az-cz*16:bz-cz*16,ax-cx*16:bx-cx*16] = blocks[ay-y0:by-y0,az-z0:bz-z0,ax-x0:bx-x0]
                    unique,inverse=np.unique(values,return_inverse=True)
                    tags=[state_tags[int(i)] if i<len(palette) else _state_tag(combined[int(i)]) for i in unique]
                    states=n.Compound({'palette':n.List[n.Compound](tags)})
                    if len(unique)>1:states['data']=_pack_longs(inverse,max(4,(len(unique)-1).bit_length()))
                    if section is None:
                        section=n.Compound({'Y':n.Byte(sy),'biomes':n.Compound({'palette':n.List[n.String](['minecraft:plains'])})});sections[sy]=section
                    section['block_states']=states
                chunk['sections']=n.List[n.Compound]([sections[sy] for sy in sorted(sections)])
                for section in chunk['sections']:
                    section.pop('BlockLight',None);section.pop('SkyLight',None)
                chunk['isLightOn']=n.Byte(0)
                chunk['block_entities']=n.List[n.Compound]([tag for tag in chunk.get('block_entities',[]) if tuple(int(tag.get(k,0)) for k in ('x','y','z')) not in remove_be]+add_bes.get((cx,cz),[]))
                _heightmaps(chunk,min_y,world_height);changed=True;touched+=1
            if remove_entity:
                for key in ('entities','Entities'):
                    if key in chunk:
                        filtered=[tag for tag in chunk[key] if not remove_entity(tag)]
                        if len(filtered)!=len(chunk[key]):chunk[key]=n.List[n.Compound](filtered);changed=True
            if changed:updates[cx,cz]=chunk
        if updates:rewrite_region(region,updates)
    # Separate entity regions are required for modern Java entities.
    regions={}
    for index,original in enumerate(added_entities):
        tag=copy.deepcopy(original)
        if 'Pos' not in tag or str(tag.get('id','')) not in {'minecraft:armor_stand','minecraft:item_frame','minecraft:glow_item_frame','minecraft:painting','minecraft:item_display','minecraft:block_display','minecraft:text_display'}:continue
        pos=list(map(float,tag['Pos']));cx,cz=math.floor(pos[0]/16),math.floor(pos[2]/16)
        identity=uuid.uuid5(uuid.NAMESPACE_URL,json.dumps([pos,str(tag.get('id')),index],separators=(',',':')))
        tag['UUID']=n.IntArray(struct.unpack('>4i',identity.bytes))
        regions.setdefault((cx//32,cz//32),{}).setdefault((cx,cz),[]).append(tag)
    existing=set((world/'entities').glob('r.*.*.mca'))
    existing.update(world/'entities'/f'r.{rx}.{rz}.mca' for rx,rz in regions)
    for path in sorted(existing):
        rx,rz=map(int,path.stem.split('.')[1:]);additions=regions.get((rx,rz),{});updates={}
        chunks={(cx,cz):chunk for cx,cz,chunk in region_chunks(path)} if path.is_file() else {}
        for key in chunks.keys()|additions.keys():
            chunk=chunks.get(key,n.Compound({'DataVersion':n.Int(native['data_version']),'Position':n.IntArray(key),'Entities':n.List[n.Compound]([])}))
            original=list(chunk.get('Entities',[]));tags=[tag for tag in original if not remove_entity or not remove_entity(tag)]+additions.get(key,[])
            if len(tags)!=len(original) or key in additions:
                chunk['Entities']=n.List[n.Compound](tags);updates[key]=chunk
        if updates:rewrite_region(path,updates)
    return {'modified_chunks':touched,'created_terrain_chunks':created,'prefab_block_entities':len(added_block_entities),'prefab_entities':sum(len(tags) for chunks in regions.values() for tags in chunks.values())}


def promotional_frame(tag):
    if str(tag.get('id','')) not in {'minecraft:item_frame','minecraft:glow_item_frame'}:return False
    item=tag.get('Item',{});components=item.get('components',{})
    return str(item.get('id',''))=='minecraft:filled_map' and int(components.get('minecraft:map_id',-1))==0


def remove_promotions(world,blocks,palette,native,changed_columns):
    """With --map-item=false Arnis's map zero is only its advertising image."""
    removed=[];x0,y0,z0=native['origin'];removed_be=[]
    for tag in native.get('entities',[]):
        if not promotional_frame(tag):continue
        if all(k in tag for k in ('TileX','TileY','TileZ')):
            x,y,z=[int(tag[k]) for k in ('TileX','TileY','TileZ')];x-=x0;y-=y0;z=z-z0+1
            if 0<=x<blocks.shape[2] and 0<=y<blocks.shape[0] and 0<=z<blocks.shape[1]:
                if palette[int(blocks[y,z,x])].split('[')[0]=='minecraft:smooth_stone':blocks[y,z,x]=0;changed_columns[z,x]=True
    for relative in ('icon.png','data/map_0.dat'):
        path=Path(world)/relative
        if path.is_file():path.unlink();removed.append(relative)
    native['entities']=[tag for tag in native.get('entities',[]) if not promotional_frame(tag)]
    return {'removed_files':removed,'spawn_promotion_removed':True}
