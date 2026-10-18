"""Conservative OSM-guided additions over the actual Arnis block volume."""
from __future__ import annotations

import copy
import hashlib
import math
from collections import Counter
from pathlib import Path

import nbtlib as n
import numpy as np
from shapely import LineString, Point, Polygon, STRtree, box, contains_xy, prepare
from shapely.ops import polygonize, unary_union
from shapely.affinity import translate

from .arnis_osm import normalized_osm
from .prefab_catalog import library_root, load_catalog
from .prefab_formats import read_prefab, rotate_prefab
from .scaling import arnis_spans
from .vehicle_prefabs import road_vehicle
from .native_cars import remove_stock_cars

EMPTY=Polygon()
SOILS={'grass_block','dirt','coarse_dirt','podzol','mycelium','sand','red_sand','gravel','mud','clay','snow_block','moss_block','dirt_path'}
PAVING={'stone','smooth_stone','stone_bricks','cobblestone','andesite','polished_andesite','black_concrete','gray_concrete','light_gray_concrete','white_concrete','yellow_concrete','bricks','deepslate_tiles','quartz_block','smooth_quartz','white_wool','yellow_wool'}
SOFT={'air','cave_air','void_air','short_grass','tall_grass','fern','large_fern','dead_bush','dandelion','poppy','blue_orchid','oxeye_daisy','cornflower','snow'}


def projection(bbox,scale):
    w,s,e,north=bbox
    sx,sz=arnis_spans(bbox,scale)
    return lambda lon,lat:((lon-w)/(e-w)*sx,(north-lat)/(north-s)*sz)


def osm_features(osm,bbox,scale):
    data=normalized_osm(osm)['elements'];nodes={e['id']:e for e in data if e['type']=='node'}
    ways={e['id']:e for e in data if e['type']=='way'};project=projection(bbox,scale)
    def coords(way):
        return [project(nodes[i]['lon'],nodes[i]['lat']) for i in way.get('nodes',[]) if i in nodes and 'lon' in nodes[i] and 'lat' in nodes[i]]
    result=[]
    for el in data:
        tags=el.get('tags',{})
        if not tags:continue
        geom=None
        if el['type']=='node' and 'lon' in el and 'lat' in el:geom=Point(project(el['lon'],el['lat']))
        elif el['type']=='way':
            points=coords(el)
            if len(points)<2:continue
            area=len(points)>=4 and points[0]==points[-1] and (tags.get('area')=='yes' or any(k in tags for k in ('building','building:part','landuse','leisure','natural','water','amenity')))
            geom=Polygon(points).buffer(0) if area else LineString(points)
        elif el['type']=='relation' and tags.get('type')=='multipolygon':
            rings={'outer':[],'inner':[]}
            for member in el.get('members',[]):
                way=ways.get(member.get('ref'))
                if way:
                    points=coords(way)
                    if len(points)>=2:rings['inner' if member.get('role')=='inner' else 'outer'].append(LineString(points))
            outer=unary_union(list(polygonize(unary_union(rings['outer'])))) if rings['outer'] else EMPTY
            inner=unary_union(list(polygonize(unary_union(rings['inner'])))) if rings['inner'] else EMPTY
            geom=outer.difference(inner)
        if geom is not None and not geom.is_empty:
            result.append({'id':f"{el['type']}/{el['id']}",'geometry':geom,'tags':tags,'element':el})
    return result


def union(geometries):
    return unary_union(list(geometries))


def numeric(value,default):
    try:return float(str(value).split()[0])
    except (ValueError,TypeError):return default


class PlacementMap:
    def __init__(self,features,scale):
        self.features=features;self.scale=scale
        self.buildings=[f for f in features if (f['tags'].get('building') not in {None,'no'} or f['tags'].get('building:part') not in {None,'no'}) and f['geometry'].geom_type in {'Polygon','MultiPolygon'}]
        self.building_area=union(f['geometry'] for f in self.buildings)
        self.roads=[];road_shapes=[];walk_shapes=[];water_shapes=[];parking=[];parks=[];marinas=[];piers=[];tram=[]
        junctions={}
        for feature in features:
            t,g=feature['tags'],feature['geometry'];highway=t.get('highway')
            if highway and g.geom_type=='LineString':
                if highway in {'footway','path','pedestrian','cycleway','steps','bridleway'}:
                    walk_shapes.append(g.buffer(numeric(t.get('width'),2)/scale/2))
                elif highway not in {'construction','proposed','street_lamp','bus_stop','crossing','traffic_signals','platform'}:
                    width=numeric(t.get('width'),numeric(t.get('lanes'),2)*3.0 if highway not in {'service','living_street'} else 4)/scale
                    road={**feature,'width':max(2/scale,width)};self.roads.append(road);road_shapes.append(g.buffer(road['width']/2,cap_style=2))
                    if highway not in {'motorway','motorway_link','trunk','trunk_link'} and t.get('sidewalk') not in {'no','none'}:
                        walk_shapes.append(g.buffer(road['width']/2+2.5/scale,cap_style=2))
                    coordinates=list(g.coords)
                    for a,b in zip(coordinates,coordinates[1:]):
                        heading=math.atan2(b[1]-a[1],b[0]-a[0])
                        for p in (a,b):junctions.setdefault(tuple(round(v,4) for v in p),[]).append((heading,road['width']))
            if t.get('natural')=='water' or t.get('water') or t.get('landuse')=='reservoir':
                if g.geom_type in {'Polygon','MultiPolygon'}:water_shapes.append(g)
            if t.get('waterway') in {'river','canal','stream'} and g.geom_type=='LineString':water_shapes.append(g.buffer(numeric(t.get('width'),8)/scale/2))
            if t.get('amenity') in {'parking','parking_space'} and t.get('parking') not in {'underground','multi-storey'} and t.get('location')!='underground' and g.geom_type in {'Polygon','MultiPolygon'}:parking.append(g)
            if t.get('leisure') in {'park','garden'} or t.get('landuse') in {'grass','recreation_ground','village_green'}:
                if g.geom_type in {'Polygon','MultiPolygon'}:parks.append(g)
            if t.get('leisure')=='marina':marinas.append(g)
            if t.get('man_made')=='pier':piers.append(g if g.geom_type!='LineString' else g.buffer(numeric(t.get('width'),3)/scale/2))
            if t.get('railway') in {'tram','light_rail'} and g.geom_type=='LineString':tram.append(g.buffer(2/scale,cap_style=2))
        self.road_area=union(road_shapes);self.walk_area=union(walk_shapes).difference(self.road_area).difference(self.building_area)
        self.water=union(water_shapes);self.parking=union(parking);self.parks=union(parks);self.marinas=union(marinas);self.piers=union(piers)
        self.tram_area=union(tram)
        intersections=[]
        for position,headings in junctions.items():
            if any(abs(math.sin(a[0]-b[0]))>.45 for a in headings for b in headings):
                intersections.append(Point(position).buffer(max(5/scale,max(w for _,w in headings))))
        for f in features:
            if f['tags'].get('highway')=='crossing':intersections.append(f['geometry'].buffer(4/scale))
        self.intersections=union(intersections)

    def nearest_road(self,point):
        if not self.roads:return None
        return min(self.roads,key=lambda road:(road['geometry'].distance(point),road['id']))


def ground_heights(blocks,palette):
    names=[s.removeprefix('minecraft:').split('[')[0] for s in palette]
    def top(accepted):
        matches=np.array(accepted)[blocks]
        return np.where(matches.any(axis=0),blocks.shape[0]-1-np.argmax(matches[::-1],axis=0),-1)
    soil=top([name in SOILS for name in names]);rock=top([name in PAVING or name in {'bedrock','water'} for name in names])
    # Ignore grey vehicle roofs or stone architecture above the terrain datum.
    support=np.array([name in PAVING or name=='water' or name in SOILS for name in names])
    result=np.where(soil>=0,soil,rock)
    for dy in (1,2):
        y=np.clip(soil+dy,0,blocks.shape[0]-1);z,x=np.indices(soil.shape)
        valid=(soil>=0)&(soil+dy<blocks.shape[0])&support[blocks[y,z,x]]
        result=np.where(valid,np.maximum(result,soil+dy),result)
    return result.astype(np.int32)


def preserve_building_gaps(blocks,palette,layers,changed_columns):
    """Remove only roof/wall spill into whole empty cells between detached OSM buildings.

    Never move footprints or cut shared walls. Sub-block gaps are reported as a
    resolution limitation; they cannot be truthfully represented as a new alley.
    """
    buildings=layers.buildings;stats={'detached_nearby_pairs':0,'connected_pairs_preserved':0,'sub_block_gap_pairs':0,'gap_columns_restored':0,'overhang_blocks_removed':0}
    if layers.scale>=4:return {**stats,'skipped':'Upstream terrain-only scale; no building edits'}
    if len(buildings)<2:return stats
    shapes=[f['geometry'] for f in buildings];tree=STRtree(shapes);corridors=[]
    for i,a in enumerate(shapes):
        for j in sorted(map(int,tree.query(a.buffer(3)))):
            if j<=i:continue
            b=shapes[j];gap=a.distance(b)
            if gap<=.02:stats['connected_pairs_preserved']+=1;continue
            if gap>3:continue
            stats['detached_nearby_pairs']+=1
            if gap<1.01:stats['sub_block_gap_pairs']+=1
            corridors.append(a.buffer(3).intersection(b.buffer(3)).difference(layers.building_area))
    corridor=union(corridors).difference(layers.road_area).difference(layers.water)
    if corridor.is_empty:return stats
    heights=ground_heights(blocks,palette);depth,width=blocks.shape[1:]
    x0,z0,x1,z1=corridor.bounds
    names=[s.removeprefix('minecraft:').split('[')[0] for s in palette]
    removable=np.array([name not in SOFT and name not in SOILS and name not in {'water','lava','bedrock'} and not any(k in name for k in ('leaves','_log','_wood','sapling','flower','grass')) for name in names])
    for z in range(max(0,math.floor(z0)),min(depth,math.ceil(z1))):
        for x in range(max(0,math.floor(x0)),min(width,math.ceil(x1))):
            cell=box(x,z,x+1,z+1)
            if not corridor.covers(cell) or layers.building_area.intersection(cell).area>1e-6:continue
            base=int(heights[z,x])+1
            if base<1:continue
            column=blocks[base:,z,x];mask=removable[column];count=int(mask.sum())
            if count:column[mask]=0;changed_columns[z,x]=True;stats['gap_columns_restored']+=1;stats['overhang_blocks_removed']+=count
    return stats


def _seed(value):return int(hashlib.sha256(str(value).encode()).hexdigest()[:12],16)


def _grid(geometry,spacing):
    if geometry.is_empty:return
    a,b,c,d=geometry.bounds
    for z in np.arange(math.ceil(b/spacing)*spacing+spacing/2,d,spacing):
        for x in np.arange(math.ceil(a/spacing)*spacing+spacing/2,c,spacing):
            if geometry.contains(Point(x,z)):yield Point(float(x),float(z))


def _heading(road,point):
    line=road['geometry'];distance=line.project(point)
    a=line.interpolate(max(0,distance-1));b=line.interpolate(min(line.length,distance+1))
    return math.degrees(math.atan2(b.y-a.y,b.x-a.x))


def _candidates(layers,extent=None):
    scale=layers.scale
    active=lambda geometry:geometry.intersection(extent) if extent is not None else geometry
    for feature in sorted(layers.features,key=lambda f:f['id']):
        t,g=feature['tags'],feature['geometry'];kind=None
        if t.get('highway')=='street_lamp':kind='street_lamp'
        elif t.get('highway')=='bus_stop' or t.get('public_transport')=='platform':kind='bus_stop'
        elif t.get('natural')=='shrub':kind='shrub'
        elif t.get('amenity')=='fountain':kind='fountain'
        if kind:
            point=g.representative_point();road=layers.nearest_road(point)
            yield {'kind':kind,'point':point,'source':feature['id'],'heading':_heading(road,point) if road else 0,'tags':t,'snap':3/scale}
            if kind=='bus_stop' and road and road['geometry'].length>35/scale:
                line=road['geometry'];distance=line.project(point)
                point=line.interpolate(min(line.length-12/scale,max(12/scale,distance+18/scale)))
                yield {'kind':'bus','point':point,'source':feature['id']+' bus route estimate','heading':_heading(road,point),'snap':0,'tags':t,'traffic':True}
        if t.get('railway')=='tram' and g.geom_type=='LineString' and g.length>35/scale:
            yield {'kind':'streetcar','point':g.interpolate(g.length/2),'source':feature['id'],'heading':_heading(feature,g.interpolate(g.length/2)),'snap':0,'tags':t,'traffic':True}
    # Offer street traffic before parking, so parking lots cannot consume all
    # car slots. Offer opportunities every 18 m; density and collision checks
    # decide which fit. Try both lanes and the centre for intact large builds.
    for road in sorted(layers.roads,key=lambda r:r['id']):
        line=road['geometry']
        if extent is not None:
            line=line.intersection(extent)
            if line.is_empty:continue
            # Separate clipped fragments are independent candidates; never
            # interpolate through the gap outside the selected map.
            if line.geom_type!='LineString':
                lines=[g for g in getattr(line,'geoms',[]) if g.geom_type=='LineString']
            else:lines=[line]
        else:lines=[line]
        if road['tags'].get('highway')=='track':continue
        for line in lines:
            for distance in np.arange(8/scale,line.length-5/scale,18/scale):
                point=line.interpolate(distance);heading=_heading(road,point)
                angle=math.radians(heading)
                for offset in (road['width']/4,-road['width']/4,0):
                    lane=Point(point.x-math.sin(angle)*offset,point.y+math.cos(angle)*offset)
                    yield {'kind':'vehicle','point':lane,'source':road['id'],'heading':heading+(180 if offset<0 else 0),
                           'snap':max(2,2/scale),'tags':{},'traffic':True}
            if road['width']*scale>=8 and road['tags'].get('highway') in {'residential','unclassified','tertiary'}:
                for distance in np.arange(70/scale,line.length-20/scale,180/scale):
                    point=line.interpolate(distance);heading=_heading(road,point);angle=math.radians(heading)
                    offset=road['width']/2-1.3/scale
                    point=Point(point.x+math.sin(angle)*offset,point.y-math.cos(angle)*offset)
                    yield {'kind':'vehicle','point':point,'source':road['id']+' curb estimate','heading':heading,'snap':2/scale,'tags':{},'traffic':True,'curb':True}
    for point in _grid(active(layers.parking),15/scale):
        road=layers.nearest_road(point)
        yield {'kind':'vehicle','point':point,'source':'OSM parking','heading':_heading(road,point) if road else 0,'snap':0,'tags':{}}
    # Native Arnis regional trees remain untouched. Custom accent trees/plants
    # are only offered inside mapped parks/gardens, where collision checks pass.
    for i,point in enumerate(_grid(active(layers.parks),30/scale)):
        yield {'kind':'tree' if i%3 else 'shrub','point':point,'source':'OSM park/garden','heading':0,'snap':0,'tags':{}}
    for feature in layers.features:
        if feature['tags'].get('leisure')=='garden' and feature['geometry'].area>500/scale**2:
            yield {'kind':'garden','point':feature['geometry'].representative_point(),'source':feature['id'],'heading':0,'snap':0,'tags':{}}
    if not layers.marinas.is_empty:
        area=active(layers.water.intersection(layers.marinas.buffer(15/scale)))
        for point in _grid(area,45/scale):
            yield {'kind':'boat','point':point,'source':'OSM marina + water','heading':0,'snap':0,'tags':{}}
    for feature in layers.features:
        if feature['tags'].get('man_made')=='pier':
            yield {'kind':'dock','point':feature['geometry'].representative_point(),'source':feature['id'],'heading':0,'snap':0,'tags':{}}


def apply_prefabs(blocks,palette,native,layers,bbox,changed_columns,enabled=True,catalog_root=None):
    try:catalog=load_catalog(catalog_root)
    except (OSError,ValueError,KeyError,TypeError):catalog={'assets':[],'skipped':[{'reason':'Local prefab catalog is unavailable or invalid; native Arnis generation retained'}]}
    root=Path(catalog_root or library_root())
    report={'enabled':enabled,'available':len(catalog['assets']),'placed':0,'by_kind':{},'skipped':{},'placements':[],'rejections':[],'library_skipped':catalog.get('skipped',[]),'credits':[]}
    if not enabled or not catalog['assets']:return blocks,report,[],[]
    if layers.scale>=4:
        report['skipped']={'requires_1_m_per_block':len(catalog['assets'])};return blocks,report,[],[]
    groups={}
    for item in catalog['assets']:groups.setdefault(item['kind'],[]).append(item)
    report['native_cars']=remove_stock_cars(blocks,palette,layers,changed_columns,
        enabled=any((root/item['path']).is_file() for item in groups.get('vehicle',[])))
    surfaces=ground_heights(blocks,palette);names=[s.removeprefix('minecraft:').split('[')[0] for s in palette]
    soft=np.array([name in SOFT or name.endswith(('_tulip','_sapling')) for name in names])
    water=np.array([name=='water' for name in names])
    occupied=[]
    for entity in native.get('entities',[]):
        if 'Pos' in entity:
            ex,ey,ez=map(float,entity['Pos'])
            occupied.append(Point(ex-native['origin'][0],ez-native['origin'][2]).buffer(.6))
    added_bes=[];added_entities=[];skipped=Counter();kinds=Counter();loaded={};footprints={};vehicles={};buffers={}
    building_clearance=layers.building_area.buffer(.35)
    road_clearance=layers.road_area.buffer(.25)
    sidewalk_clearance=layers.walk_area.buffer(.5)
    for geometry in (building_clearance,road_clearance,sidewalk_clearance,layers.water,layers.parks,layers.road_area,layers.parking,layers.intersections):prepare(geometry)
    area=blocks.shape[1]*blocks.shape[2]*layers.scale**2;max_total=min(200,max(6,int(area//1000)))
    extent=box(0,0,blocks.shape[2],blocks.shape[1])
    road_metres=sum(r['geometry'].intersection(extent).length for r in layers.roads)*layers.scale
    traffic_limit=min(100,max(2,int(road_metres/45)))
    vehicle_limit=min(140,max(4,traffic_limit+int(layers.parking.intersection(extent).area*layers.scale**2/500)))
    report.update(vehicle_policy='Original local car schematics; lossless quarter-turns only; no procedural car fallback',
                  traffic_limit=traffic_limit,vehicle_limit=vehicle_limit)
    x0,y0,z0=native['origin'];w,s,e,north=bbox;project=projection(bbox,layers.scale);sx,sz=project(e,s)
    for candidate in _candidates(layers,box(0,0,blocks.shape[2],blocks.shape[1])):
        kind=candidate['kind'];choices=groups.get(kind,[])
        if not (0<=candidate['point'].x<blocks.shape[2] and 0<=candidate['point'].y<blocks.shape[1]):
            skipped['outside_selected_area']+=1;continue
        if layers.scale!=1 and kind!='vehicle':skipped['detailed_non_vehicle_requires_1_m_per_block']+=1;continue
        if not choices:skipped['no_compatible_'+kind]+=1;continue
        if len(report['placements'])>=max_total:skipped['density_limit']+=1;continue
        if candidate.get('traffic') and kinds['traffic']>=traffic_limit:skipped['traffic_density_limit']+=1;continue
        if kind=='vehicle' and kinds[kind]>=vehicle_limit:skipped['vehicle_density_limit']+=1;continue
        if kind=='boat' and kinds[kind]>=8:skipped['boat_density_limit']+=1;continue
        # Keep custom tree accents plausible; Arnis handles full ecoregion mixes.
        if kind=='tree':
            lat=north-(north-s)*candidate['point'].y/sz
            choices=[a for a in choices if a.get('species') not in {'oak','pine'} or 25<=abs(lat)<=68]
            if not choices:skipped['regional_species_mismatch']+=1;continue
        start=_seed((candidate['source'],candidate['point'].x,candidate['point'].y))%len(choices)
        ordered=choices[start:]+choices[:start];placed=False;last_reason='no_safe_fit'
        for record in ordered[:12]:
            if record['id'] not in loaded:
                try:loaded[record['id']]=read_prefab(root/record['path'])
                except (OSError,ValueError,EOFError):last_reason='prefab_file_missing_or_incompatible';continue
            original=loaded[record['id']]
            angle=candidate['heading']
            # Author axes are retained, not guessed from the destination road.
            target=round(angle/90)%4
            error=abs((angle-target*90+180)%360-180)
            if kind in {'vehicle','bus','streetcar'} and error>20:
                last_reason='road_angle_incompatible_with_lossless_90_degree_rotation';continue
            turns=(target-(1 if record.get('forward_axis')=='z' else 0))%4
            if kind not in {'vehicle','bus','streetcar','bus_stop','street_lamp'}:turns=_seed(record['id']+candidate['source'])%4
            transform={'resampled':False}
            if kind=='vehicle':
                try:
                    key=(record['id'],turns)
                    if key not in vehicles:vehicles[key]=road_vehicle(original,record,layers.scale,angle)
                    asset,metadata=vehicles[key]
                    transform={**metadata,'road_alignment_error_degrees':round(error,2)}
                except ValueError as exc:last_reason=str(exc);continue
            else:asset=rotate_prefab(original,turns)
            h,d,width=asset.blocks.shape
            if kind=='vehicle':
                footprint_key=(record['id'],transform['rotation_turns'])
                if footprint_key not in footprints:
                    footprints[footprint_key]=union(box(cx,cz,cx+1,cz+1) for cz,cx in np.argwhere((asset.blocks!=0).any(axis=0)))
                    buffers[footprint_key]=footprints[footprint_key].buffer(1)
                fz,fx=np.where((asset.blocks!=0).any(axis=0))
            offsets=[(0,0)]
            if candidate.get('snap'):
                radius=int(candidate['snap']);offsets += sorted([(dx,dz) for dx in range(-radius,radius+1) for dz in range(-radius,radius+1) if 0<dx*dx+dz*dz<=radius**2],key=lambda p:(p[0]**2+p[1]**2,p))
            for dx,dz in offsets:
                x=round(candidate['point'].x-width/2)+dx;z=round(candidate['point'].y-d/2)+dz
                if x<0 or z<0 or x+width>blocks.shape[2] or z+d>blocks.shape[1]:last_reason='outside_selected_area';continue
                if kind=='vehicle':
                    allowed=layers.road_area if candidate.get('traffic') else layers.parking
                    if not contains_xy(allowed,x+fx+.5,z+fz+.5).all():
                        last_reason='road_parking_or_intersection_clearance';continue
                    footprint=translate(footprints[footprint_key],xoff=x,yoff=z)
                    clearance=translate(buffers[footprint_key],xoff=x,yoff=z)
                else:
                    footprint=box(x,z,x+width,z+d);clearance=footprint.buffer(1)
                if building_clearance.intersects(footprint):last_reason='building_collision';continue
                if any(clearance.intersects(other) for other in occupied):last_reason='prefab_spacing';continue
                if kind in {'vehicle','bus','streetcar'}:
                    allowed=layers.tram_area if kind=='streetcar' else layers.road_area if candidate.get('traffic') else layers.parking
                    if kind=='vehicle':
                        # Roads occupy discrete cells, as does the car. Test
                        # occupied cell centres, then actual paving below;
                        # continuous cell corners falsely reject diagonal roads.
                        fits=True # Occupied-cell check already passed above.
                    else:fits=allowed.covers(footprint)
                    if not fits or layers.intersections.intersects(footprint):last_reason='road_parking_or_intersection_clearance';continue
                elif kind=='boat':
                    if not layers.water.covers(footprint):last_reason='boat_requires_open_mapped_water';continue
                elif kind=='dock':
                    if not layers.piers.covers(footprint):last_reason='dock_does_not_fit_mapped_pier';continue
                else:
                    if road_clearance.intersects(footprint) or layers.water.intersects(footprint):last_reason='road_or_water_clearance';continue
                    if kind in {'tree','garden'} and not layers.parks.covers(footprint):last_reason='vegetation_outside_mapped_green_area';continue
                    if kind in {'street_lamp','bus_stop'} and not sidewalk_clearance.covers(footprint):last_reason='insufficient_sidewalk_space';continue
                surface=surfaces[z:z+d,x:x+width];contacts=asset.blocks[0]!=0
                support=surface[contacts]
                if not support.size or support.min()<0 or support.max()-support.min()>1 or surface.max()-surface.min()>1:
                    last_reason='terrain_not_level_enough';continue
                if kind=='vehicle':
                    zz,xx=np.where((asset.blocks!=0).any(axis=0));tops=blocks[surface[zz,xx],z+zz,x+xx]
                    if not all(names[int(i)] in PAVING or names[int(i)] in {'gravel','gray_concrete_powder'} or names[int(i)].endswith(('_concrete','_terracotta','_wool')) for i in tops):
                        last_reason='vehicle_requires_actual_paved_surface';continue
                base=int(support.max())+1
                if kind=='boat':
                    yy,zz,xx=np.indices((1,d,width));top=blocks[surface,np.arange(z,z+d)[:,None],np.arange(x,x+width)[None,:]]
                    if not water[top].all():last_reason='boat_requires_actual_water_surface';continue
                    own_water=[i for i,state in enumerate(asset.palette) if state.split('[')[0]=='minecraft:water']
                    ys=np.where(np.isin(asset.blocks,own_water))[0]
                    waterline=int(np.median(ys)) if len(ys) else min(2,h//5)
                    base=int(surface.max())-waterline
                if base<0: last_reason='insufficient_water_depth';continue
                if base+h>blocks.shape[0]:
                    if base+h+y0>=320:last_reason='world_height_limit';continue
                    blocks=np.pad(blocks,((0,base+h-blocks.shape[0]),(0,0),(0,0)))
                destination=blocks[base:base+h,z:z+d,x:x+width]
                allowed=soft[destination] | (water[destination] if kind in {'boat','dock'} else False)
                if not allowed.all():last_reason='native_structure_collision';continue
                # Ground contact cannot hang over a one-block slope. Only fill
                # beneath actual support pixels, never under a canopy/window.
                mapping=[]
                for state in asset.palette:
                    if state not in palette:
                        if len(palette)>=65535:raise ValueError('Prefab layer exceeds Java palette capacity')
                        palette.append(state);names.append(state.removeprefix('minecraft:').split('[')[0])
                    mapping.append(palette.index(state))
                soft=np.array([name in SOFT or name.endswith(('_tulip','_sapling')) for name in names]);water=np.array([name=='water' for name in names])
                converted=np.array(mapping,np.uint16)[asset.blocks];mask=asset.blocks!=0
                destination[mask]=converted[mask]
                if kind not in {'boat','dock'}:
                    for cz,cx in np.argwhere(contacts):
                        ground=int(surface[cz,cx])
                        if ground+1<base:blocks[ground+1:base,z+cz,x+cx]=converted[0,cz,cx]
                changed_columns[z:z+d,x:x+width]=True;occupied.append(footprint)
                for original_be in asset.block_entities:
                    tag=copy.deepcopy(original_be)
                    for key,delta in zip(('x','y','z'),(x+x0,base+y0,z+z0)):tag[key]=n.Int(int(tag[key])+delta)
                    added_bes.append(tag)
                for original_entity in asset.entities:
                    tag=copy.deepcopy(original_entity)
                    if 'Pos' not in tag:continue
                    tag['Pos']=n.List[n.Double]([float(v)+delta for v,delta in zip(tag['Pos'],(x+x0,base+y0,z+z0))])
                    for keys in (('TileX','TileY','TileZ'),):
                        for key,delta in zip(keys,(x+x0,base+y0,z+z0)):
                            if key in tag:tag[key]=n.Int(int(tag[key])+delta)
                    if 'block_pos' in tag and len(tag['block_pos'])==3:
                        tag['block_pos']=n.IntArray([int(v)+delta for v,delta in zip(tag['block_pos'],(x+x0,base+y0,z+z0))])
                    added_entities.append(tag)
                entry={'id':f"prefab/{len(report['placements'])}",'asset':record['id'],'name':record['name'],'kind':kind,
                    'source':'osm_prefab_estimate','osm_feature':candidate['source'],'confidence':.65,'position':[x,base,z],
                    'dimensions':[width,h,d],'rotation_degrees':transform.get('yaw_degrees',turns*90),**transform,
                    'placement':'curb' if candidate.get('curb') else 'traffic' if candidate.get('traffic') else 'parking' if kind=='vehicle' else 'mapped_feature',
                    'road_heading_degrees':round(angle,2) if kind in {'vehicle','bus','streetcar'} else None,
                    'lat':north-(north-s)*(z+d/2)/sz,'lon':w+(e-w)*(x+width/2)/sx,'blocks':int(mask.sum())}
                report['placements'].append(entry);kinds[kind]+=1
                credit={'asset':record['id'],'name':record['name'],'author':record.get('source',{}).get('author','Unknown'),'license':record.get('license','User-supplied local asset')}
                if credit not in report['credits']:report['credits'].append(credit)
                if candidate.get('traffic'):kinds['traffic']+=1
                placed=True;break
            if placed:break
        if not placed:
            skipped[last_reason]+=1
            if len(report['rejections'])<250:
                report['rejections'].append({'kind':kind,'source':candidate['source'],'placement':'road' if candidate.get('traffic') else 'parking' if kind=='vehicle' else 'mapped_feature',
                    'position':[round(candidate['point'].x,2),round(candidate['point'].y,2)],'reason':last_reason})
    report.update(placed=len(report['placements']),by_kind=dict(kinds),skipped=dict(skipped))
    return blocks,report,added_bes,added_entities
