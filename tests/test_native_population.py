import math
import json
from pathlib import Path

import nbtlib as n
import numpy as np
import pytest
from shapely import LineString, Point, box, contains_xy

from forge.anvil_patch import patch_java_volume
from forge.anvil_reader import read_java_volume, write_world_schematic
from forge.block_mesh import entity_faces
from forge.minecraft import write_java_world, write_schematic
from forge.osm_placement import PlacementMap, apply_prefabs
from forge.prefab_catalog import import_prefabs
from forge.world_population import add_pedestrians
from forge.prefab_formats import Prefab, read_prefab, rotate_prefab
from forge.vehicle_prefabs import road_vehicle
from forge.native_cars import remove_stock_cars


def feature(identifier,geometry,**tags):
    return {'id':identifier,'geometry':geometry,'tags':tags,'element':{}}


def car_library(tmp_path):
    source=tmp_path/'input';(source/'Cars').mkdir(parents=True)
    blocks=np.ones((3,8,4),np.uint16);blocks[0]=2
    write_schematic(source/'Cars/car.schem',blocks,['minecraft:air','minecraft:red_concrete','minecraft:black_concrete'])
    library=tmp_path/'library';import_prefabs(source,library)
    return library


@pytest.mark.parametrize('scale,angle',[(1,0),(2,0),(1,15),(1,90)])
def test_original_cars_fit_road_surfaces_without_resampling(tmp_path,scale,angle):
    library=car_library(tmp_path)
    end=(12+90*math.cos(math.radians(angle)),18+90*math.sin(math.radians(angle)))
    road=feature('street',LineString([(12,18),end]),highway='residential',width='8')
    layers=PlacementMap([road,feature('house',box(10,55,25,70),building='house')],scale)
    blocks=np.zeros((12,100,120),np.uint16);blocks[:3]=1
    z,x=np.indices(blocks.shape[1:]);paved=contains_xy(layers.road_area,x+.5,z+.5);blocks[2,paved]=2
    palette=['minecraft:air','minecraft:grass_block','minecraft:gray_concrete'];native={'origin':[0,60,0]}
    result,report,_,_=apply_prefabs(blocks,palette,native,layers,[-79.4,43.65,-79.399,43.651],np.zeros((100,120),bool),catalog_root=library)
    placements=report['placements']
    assert 1<=len(placements)<=4, report
    assert all(p['placement'] in {'traffic','curb'} for p in placements)
    assert all(not p['resampled'] and p['scale_factor']==1 for p in placements)
    assert all(p['road_alignment_error_degrees']<=20 for p in placements)
    assert all(sorted(p['dimensions'])==[3,4,8] for p in placements)
    original=read_prefab(next((library/'converted').glob('*.schem')))
    for placement in placements:
        x,y,z=placement['position'];w,h,d=placement['dimensions']
        expected=rotate_prefab(original,placement['rotation_turns'])
        actual=np.array(palette)[result[y:y+h,z:z+d,x:x+w]]
        np.testing.assert_array_equal(actual,np.array(expected.palette)[expected.blocks])
        for cz,cx in np.argwhere((result[y:y+h,z:z+d,x:x+w]!=0).any(axis=0)):
            assert layers.road_area.covers(Point(x+cx+.5,z+cz+.5))
            assert result[2,z+cz,x+cx]==2
        assert not layers.building_area.intersects(box(x,z,x+w,z+d))


@pytest.mark.parametrize('scale',[1,2])
def test_armour_stands_roundtrip_java_1214_and_schematic_with_modern_outfits(tmp_path,scale):
    blocks=np.zeros((8,80,80),np.uint16);blocks[:3]=1;blocks[2,:,30:36]=2
    palette=['minecraft:air','minecraft:grass_block','minecraft:gray_concrete']
    world=write_java_world(write_schematic(tmp_path/'base.schem',blocks,palette),tmp_path/'world')
    level=n.load(world/'level.dat');level['Data']['DataVersion']=n.Int(4189);level['Data']['Version']['Name']=n.String('1.21.4');level.save(world/'level.dat')
    volume,states,native=read_java_volume(world,(0,0,80,80))
    layers=PlacementMap([feature('park',box(2,2,28,78),leisure='park'),
        feature('walk',LineString([(42,2),(42,78)]),highway='footway',width='4'),
        feature('house',box(12,12,22,25),building='house'),
        feature('road',LineString([(33,0),(33,80)]),highway='residential',width=str(6*scale))],scale)
    bbox=[-79.4,43.65,-79.399,43.651];prefabs={'placements':[]}
    people,tags,report=add_pedestrians(volume,states,native,layers,bbox,prefabs)
    again,again_tags,again_report=add_pedestrians(volume,states,native,layers,bbox,prefabs)
    assert people==again and tags==again_tags and report==again_report
    assert 1<=len(people)<=report['walkable_area_m2']/400
    assert report['by_location'].get('sidewalk',0)+report['by_location'].get('path',0)>0
    for person,tag in zip(people,tags):
        point=Point(person['center']);assert not layers.road_area.intersects(point) and not layers.building_area.intersects(point)
        assert bool(tag['Small']) == (scale==2)
        assert len(tag['ArmorItems'])==4
        assert all(int(item['count'])==1 and 'minecraft:dyed_color' in item['components'] for item in tag['ArmorItems'])
        assert float(tag['Pos'][1])==native['origin'][1]+3
    patch_java_volume(world,volume,states,native,np.zeros((80,80),bool),added_entities=tags)
    _,_,final=read_java_volume(world,(0,0,80,80))
    assert len(final['entities'])==len(people)
    output=tmp_path/'people.schem';write_world_schematic(output,volume,states,final)
    decoded=n.load(output);assert int(decoded['DataVersion'])==4189
    assert len(decoded['Entities'])==len(people)
    assert decoded['Entities'][0]['ArmorItems']==final['entities'][0]['ArmorItems']
    assert len(list(entity_faces(final['entities'],native['origin'],(80,3,80))))>0


def test_exact_car_rotation_retains_decoration_nbt_at_reduced_scale():
    blocks=np.ones((3,8,4),np.uint16)
    entity=n.Compound({'id':n.String('minecraft:item_frame'),'Pos':n.List[n.Double]([1.5,1.5,.5]),
                       'Facing':n.Byte(2),'TileX':n.Int(1),'TileY':n.Int(1),'TileZ':n.Int(0)})
    be=n.Compound({'id':n.String('minecraft:sign'),'x':n.Int(1),'y':n.Int(1),'z':n.Int(1),
                   'front_text':n.Compound({'messages':n.List[n.String](['"TAXI"']*4)})})
    prefab=Prefab(blocks,['minecraft:air','minecraft:quartz_stairs[facing=north,half=top]'],
                  block_entities=[be],entities=[entity])
    for scale in (.5,1,2,3):
        actual,metadata=road_vehicle(prefab,{'forward_axis':'z'},scale,180)
        expected=rotate_prefab(prefab,1)
        np.testing.assert_array_equal(actual.blocks,expected.blocks)
        assert actual.palette==expected.palette
        assert actual.entities==expected.entities and actual.block_entities==expected.block_entities
        assert not metadata['resampled'] and metadata['omitted_fixed_size_entities']==0
    with pytest.raises(ValueError,match='road_angle_incompatible'):
        road_vehicle(prefab,{'forward_axis':'z'},2,35)


def test_stock_car_removal_requires_complete_match_and_preserves_ground():
    masks=json.loads((Path(__file__).parents[1]/'third_party/arnis-notices/native-car-masks.json').read_text())
    model=masks['cars'][0];h,d,w=model['shape'];palette=['minecraft:air','minecraft:gray_concrete']
    palette+=model['palette'][1:]
    blocks=np.zeros((h+5,40,40),np.uint16);blocks[:3]=1
    for y,z,x,index in model['voxels']:blocks[y+3,z+5,x+5]=index+1
    # An incomplete lookalike must remain untouched.
    for y,z,x,index in model['voxels'][:-1]:blocks[y+3,z+20,x+20]=index+1
    incomplete=blocks[:,20:20+d,20:20+w].copy()
    layers=PlacementMap([feature('lot',box(0,0,40,40),amenity='parking')],1)
    changed=np.zeros((40,40),bool)
    report=remove_stock_cars(blocks,palette,layers,changed)
    assert report['removed']==1 and report['blocks_removed']==len(model['voxels'])
    assert np.all(blocks[2]==1) and not blocks[3:,5:5+d,5:5+w].any()
    np.testing.assert_array_equal(blocks[:,20:20+d,20:20+w],incomplete)


def test_car_is_skipped_when_original_cannot_fit_narrow_road(tmp_path):
    library=car_library(tmp_path)
    layers=PlacementMap([feature('road',LineString([(5,20),(115,20)]),highway='residential',width='6')],2)
    blocks=np.zeros((10,40,120),np.uint16);blocks[:3]=1;blocks[2,19:22]=2
    result,report,_,_=apply_prefabs(blocks.copy(),['minecraft:air','minecraft:grass_block','minecraft:gray_concrete'],
        {'origin':[0,0,0]},layers,[0,0,.001,.001],np.zeros((40,120),bool),catalog_root=library)
    assert report['placed']==0
    np.testing.assert_array_equal(result,blocks)
