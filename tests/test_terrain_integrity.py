import struct

import numpy as np
import pytest
from shapely import LineString, box

from forge.anvil_patch import patch_java_volume
from forge.anvil_reader import read_java_volume, region_chunks, write_world_schematic
from forge.arnis_backend import command
from forge.minecraft import read_schematic, write_java_world, write_schematic
from forge.osm_placement import PlacementMap
from forge.terrain_integrity import audit_terrain, repair_terrain


def layers():
    return PlacementMap([{'id':'road','geometry':LineString([(0,20),(600,20)]),
                         'tags':{'highway':'residential','width':'6'},'element':{}}], 2)


def test_repair_rectangular_holes_keeps_valid_ground_water_and_structures():
    palette=['minecraft:air','minecraft:bedrock','minecraft:dirt','minecraft:grass_block','minecraft:water[level=0]','minecraft:oak_planks']
    blocks=np.zeros((12,40,40),np.uint16);blocks[0]=1;blocks[1:3]=2;blocks[3]=3
    blocks[3,5:9,5:9]=4;blocks[6,18,18]=5
    blocks[1:4,16:24,16:24]=0
    before=blocks.copy();changed=np.zeros((40,40),bool)
    result,report=repair_terrain(blocks,palette,layers(),changed)
    assert report['missing_surface_columns_before']==report['repaired_columns']==64
    assert audit_terrain(result,palette)['missing_surface_columns']==0
    np.testing.assert_array_equal(result[:,~changed],before[:,~changed])
    assert result[6,18,18]==5 and (result[3,5:9,5:9]==4).all()
    assert palette[int(result[3,20,20])]=='minecraft:gray_concrete'
    assert not (result[1:4,16:24,16:24]==0).any()


@pytest.mark.parametrize('whole_region',[False,True])
def test_missing_chunk_and_region_are_recreated_in_java_and_schematic(tmp_path,whole_region):
    width=545 if whole_region else 48
    blocks=np.ones((5,32,width),np.uint16);blocks[0]=2;blocks[4]=0
    world=write_java_world(write_schematic(tmp_path/'base.schem',blocks,
        ['minecraft:air','minecraft:grass_block','minecraft:bedrock']),tmp_path/'world')
    if whole_region:
        (world/'region/r.1.0.mca').unlink();expected=(545-512)*32
    else:
        path=world/'region/r.0.0.mca';data=bytearray(path.read_bytes())
        struct.pack_into('>I',data,4,0);path.write_bytes(data);expected=16*16
    volume,palette,native=read_java_volume(world,(0,0,width,32))
    assert audit_terrain(volume,palette)['missing_surface_columns']==expected
    changed=np.zeros((32,width),bool)
    volume,report=repair_terrain(volume,palette,layers(),changed)
    patch=patch_java_volume(world,volume,palette,native,changed)
    assert patch['created_terrain_chunks'] == (6 if whole_region else 1)
    actual,states,final=read_java_volume(world,(0,0,width,32))
    assert audit_terrain(actual,states)['missing_surface_columns']==0
    np.testing.assert_array_equal(np.asarray(states)[actual],np.asarray(palette)[volume])
    target=tmp_path/'repaired.schem';write_world_schematic(target,actual,states,final)
    decoded,spalette,_=read_schematic(target)
    np.testing.assert_array_equal(np.asarray(spalette)[decoded],np.asarray(states)[actual])
    assert all(str(chunk['Status'])=='minecraft:full' for path in (world/'region').glob('*.mca') for _,_,chunk in region_chunks(path))


def test_native_engine_always_fills_ground_even_with_old_false_setting(tmp_path):
    for scale in (1,2,3,8):
        args=command(tmp_path/'arnis',{'bbox':[0,0,.001,.001],'meters_per_block':scale,
            'arnis':{'fillground':False}},tmp_path,tmp_path/'osm.json')
        assert args.count('--fillground')==1


def test_hole_is_not_rebuilt_at_the_height_of_an_adjacent_concrete_roof():
    palette=['minecraft:air','minecraft:bedrock','minecraft:grass_block','minecraft:white_concrete']
    blocks=np.zeros((30,20,20),np.uint16);blocks[0]=1;blocks[1:4]=2
    blocks[25,5:15,5:15]=3
    blocks[25,9:11,9:11]=0
    blocks[1:4,9:11,9:11]=0
    result,report=repair_terrain(blocks,palette,layers(),np.zeros((20,20),bool))
    assert report['repaired_columns']==4
    assert (result[4:25,9:11,9:11]==0).all()
    assert (result[3,9:11,9:11]!=0).all() and result[25,5,5]==3


@pytest.mark.parametrize('material',['deepslate_bricks','chiseled_stone_bricks','nether_bricks',
    'smooth_sandstone_stairs[facing=east,half=top]','sandstone_wall[up=true]','warped_slab[type=top]'])
def test_supported_architectural_foundations_are_not_false_terrain_holes(material):
    palette=['minecraft:air','minecraft:bedrock','minecraft:grass_block','minecraft:'+material]
    blocks=np.zeros((10,20,20),np.uint16);blocks[0]=1;blocks[1:3]=2;blocks[1:8,4:10,4:10]=3
    before=blocks.copy();changed=np.zeros((20,20),bool)
    result,report=repair_terrain(blocks,palette,layers(),changed)
    assert report['missing_surface_columns_before']==0 and not changed.any()
    np.testing.assert_array_equal(result,before)
