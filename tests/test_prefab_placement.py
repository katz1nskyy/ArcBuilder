import numpy as np
from shapely import LineString, Point, box

from forge.anvil_patch import patch_java_volume
from forge.anvil_reader import read_java_volume, write_world_schematic
from forge.minecraft import read_schematic, write_java_world, write_schematic
from forge.osm_placement import PlacementMap, apply_prefabs, preserve_building_gaps
from forge.prefab_catalog import import_prefabs


def feature(identifier,geometry,**tags):
    return {'id':identifier,'geometry':geometry,'tags':tags,'element':{}}


def sample_library(tmp_path):
    source=tmp_path/'input';(source/'Cars').mkdir(parents=True);(source/'Streets').mkdir()
    blocks=np.ones((2,5,2),np.uint16);blocks[1]=2
    write_schematic(source/'Cars/car.schem',blocks,['minecraft:air','minecraft:black_concrete','minecraft:quartz_stairs[facing=north,half=bottom,shape=straight]'])
    lamp=np.ones((4,1,1),np.uint16);lamp[3]=2
    write_schematic(source/'Streets/townlight.schem',lamp,['minecraft:air','minecraft:iron_bars','minecraft:stone_slab[type=top]'])
    library=tmp_path/'library';import_prefabs(source,library)
    return library


def test_placements_are_deterministic_and_roundtrip_through_final_java_and_schematic(tmp_path):
    library=sample_library(tmp_path)
    palette=['minecraft:air','minecraft:grass_block','minecraft:gray_concrete']
    source=np.ones((1,64,64),np.uint16);source[:,36:44,:]=2
    schematic=write_schematic(tmp_path/'source.schem',source,palette)
    world=write_java_world(schematic,tmp_path/'world')
    blocks,states,native=read_java_volume(world,(0,0,64,64))
    features=[feature('parking',box(5,5,27,27),amenity='parking'),
              feature('road',LineString([(0,40),(64,40)]),highway='residential',width='8'),
              feature('lamp',Point(20,46),highway='street_lamp'),
              feature('house',box(42,5,55,20),building='house')]
    layers=PlacementMap(features,1);changed=np.zeros((64,64),bool)
    result,report,bes,entities=apply_prefabs(blocks.copy(),list(states),native,layers,[-79.4,43.65,-79.399,43.651],changed,catalog_root=library)
    result2,report2,_,_=apply_prefabs(blocks.copy(),list(states),native,layers,[-79.4,43.65,-79.399,43.651],np.zeros_like(changed),catalog_root=library)
    assert report==report2 and np.array_equal(result,result2)
    assert report['by_kind']['vehicle']>=1 and report['by_kind']['street_lamp']==1
    for placement in report['placements']:
        x,y,z=placement['position'];w,h,d=placement['dimensions'];footprint=box(x,z,x+w,z+d)
        assert not layers.building_area.intersects(footprint)
        assert not layers.intersections.intersects(footprint)
        if placement['kind']=='vehicle' and placement['osm_feature']=='OSM parking':assert layers.parking.covers(footprint)
        assert placement['resampled'] is False
    final_palette=list(states)
    # Each run adds the same canonical states in the same order.
    result,report,bes,entities=apply_prefabs(blocks,final_palette,native,layers,[-79.4,43.65,-79.399,43.651],changed,catalog_root=library)
    patch_java_volume(world,result,final_palette,native,changed,added_block_entities=bes,added_entities=entities)
    actual,actual_palette,final_native=read_java_volume(world,(0,0,64,64))
    np.testing.assert_array_equal(np.array(actual_palette)[actual],np.array(final_palette)[result])
    export=tmp_path/'final.schem';write_world_schematic(export,actual,actual_palette,final_native)
    decoded,palette,_=read_schematic(export)
    np.testing.assert_array_equal(np.array(palette)[decoded],np.array(actual_palette)[actual])
    assert any('stairs' in state for state in palette) and any('slab' in state for state in palette)


def test_false_roof_bridges_are_removed_without_cutting_shared_walls():
    blocks=np.zeros((12,40,40),np.uint16);blocks[0]=1
    blocks[1:7,5:15,5:14]=2;blocks[1:7,5:15,17:26]=2
    blocks[7,5:15,5:26]=3  # Bad roof bridge over the real 3-metre gap.
    layers=PlacementMap([feature('a',box(5,5,14,15),building='house'),feature('b',box(17,5,26,15),building='house')],1)
    palette=['minecraft:air','minecraft:grass_block','minecraft:bricks','minecraft:brick_stairs[facing=east]']
    changed=np.zeros((40,40),bool);report=preserve_building_gaps(blocks,palette,layers,changed)
    assert report['gap_columns_restored']>0 and report['overhang_blocks_removed']>0
    assert blocks[7,10,15]==0
    assert blocks[3,10,10]==2 and blocks[3,10,20]==2
    connected=PlacementMap([feature('a',box(5,5,14,15),building='house'),feature('b',box(14,5,23,15),building='terrace')],1)
    before=blocks.copy();report=preserve_building_gaps(blocks,palette,connected,changed)
    assert report['connected_pairs_preserved']==1 and np.array_equal(blocks,before)


def test_coarse_scales_skip_detailed_non_vehicle_prefabs(tmp_path):
    library=sample_library(tmp_path);blocks=np.ones((2,32,32),np.uint16)
    for scale in (2,3):
        features=[feature('lamp',Point(8,8),highway='street_lamp')]
        result,report,_,_=apply_prefabs(blocks.copy(),['minecraft:air','minecraft:grass_block'],{'origin':[0,0,0]},PlacementMap(features,scale),[0,0,.01,.01],np.zeros((32,32),bool),catalog_root=library)
        assert np.array_equal(result,blocks) and report['placed']==0
        assert 'detailed_non_vehicle_requires_1_m_per_block' in report['skipped']
