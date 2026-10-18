"""Sparse, deterministic pedestrians over the final native world surfaces."""
import hashlib
import math

import nbtlib as n
import numpy as np
from shapely import Point, box

from .minecraft import _entity_tag, scene_entities
from .osm_placement import SOFT, _grid, ground_heights, union
from .population import make_person


def add_pedestrians(blocks, palette, native, layers, bbox, prefab_report):
    scale=layers.scale;report={'placed':0,'limit':0,'walkable_area_m2':0,
        'appearance':'Dyed leather armour stands; no player skins or NPC plugin required.'}
    if scale>=4:return [],[],report
    depth,width=blocks.shape[1:];x0,y0,z0=native['origin']
    occupied=union(box(*[entry['position'][0],entry['position'][2],entry['position'][0]+entry['dimensions'][0],entry['position'][2]+entry['dimensions'][2]]) for entry in prefab_report['placements'])
    walkable=layers.walk_area.union(layers.parks).intersection(box(0,0,width,depth))
    walkable=walkable.difference(layers.road_area).difference(layers.water).difference(layers.building_area.buffer(.4)).difference(occupied.buffer(.75))
    area=walkable.area*scale**2;limit=min(120,int(area//800))
    report.update(limit=limit,walkable_area_m2=round(area,2))
    if not limit:return [],[],report
    heights=ground_heights(blocks,palette)
    soft=np.array([s.removeprefix('minecraft:').split('[')[0] in SOFT for s in palette])
    candidates=list(_grid(walkable,max(1,4/scale)))
    seed=lambda value: hashlib.sha256(repr([bbox,value]).encode()).hexdigest()
    candidates.sort(key=lambda point:seed((point.x,point.y)))
    prior=[(float(tag['Pos'][0])-x0,float(tag['Pos'][2])-z0) for tag in native.get('entities',[]) if 'Pos' in tag]
    people=[];tags=[];small=scale>=2;size=.5 if small else 1
    stub={'bbox':bbox,'terrain':{'kind':'flat','heights':[[0]]},'bounds':{'width':width,'depth':depth},'materials':{}}
    for point in candidates:
        if len(people)>=limit:break
        x,z=math.floor(point.x),math.floor(point.y);point=Point(x+.5,z+.5)
        if not (0<=x<width and 0<=z<depth) or not walkable.covers(point.buffer(.3*size)):continue
        base=int(heights[z,x])+1;head=base+math.ceil(1.98*size)
        if base<=0 or not soft[blocks[base:min(len(blocks),head),z,x]].all():continue
        if any(math.hypot(point.x-px,point.y-pz)<max(1.5,6/scale) for px,pz in prior):continue
        identity=seed((x,z));heading=int(identity[:8],16)%360
        person=make_person(stub,[point.x,point.y],heading,'pedestrian/'+identity[:16],source='osm_population_estimate')
        person.update(base_y=base,height=1.975*size,entity_small=small,rendered_in_native_mesh=True)
        person.pop('parts',None)
        tag=_entity_tag(scene_entities({'bbox':bbox,'objects':[person]})[0],len(tags))
        tag['id']=tag.pop('Id')
        tag['Pos']=n.List[n.Double]([point.x+x0,base+y0,point.y+z0])
        # Java 1.21.4 uses item components, unlike the 1.20.4 compatibility
        # writer. See Mojang's 1.20.5 item-stack/component format change.
        for item in tag['ArmorItems']:
            colour=int(item.pop('tag')['display']['color']);item.pop('Count',None)
            item['count']=n.Int(1)
            item['components']=n.Compound({'minecraft:dyed_color':n.Compound({'rgb':n.Int(colour)})})
        people.append(person);tags.append(tag);prior.append((point.x,point.y))
    report['placed']=len(people)
    return people,tags,report
