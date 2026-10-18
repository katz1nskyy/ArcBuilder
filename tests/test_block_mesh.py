import json
import struct

import numpy as np
import pytest

from forge.block_mesh import block_boxes, export_block_mesh, voxel_faces


def test_slab_and_stair_models_preserve_half_and_facing():
    assert block_boxes('minecraft:stone_slab[type=top]')==((0,.5,0,1,1,1),)
    assert block_boxes('minecraft:stone_slab[type=bottom]')==((0,0,0,1,.5,1),)
    north=block_boxes('minecraft:brick_stairs[facing=north,half=bottom]')
    south=block_boxes('minecraft:brick_stairs[facing=south,half=top]')
    assert len(north)==3 and all(b[2]<.5 for b in north[1:])
    assert south[0]==(0,.5,0,1,1,1) and all(b[4]==.5 and b[2]>=.5 for b in south[1:])
    assert len(block_boxes('minecraft:oak_stairs[shape=outer_left]'))==2
    assert len(block_boxes('minecraft:oak_stairs[shape=inner_left]'))==4


def test_walls_fences_and_panes_are_not_full_blocks():
    for state in ['minecraft:oak_fence[north=true]','minecraft:cobblestone_wall[east=low,up=true]','minecraft:glass_pane[south=true]']:
        boxes=block_boxes(state)
        assert len(boxes)>1 and all((b[3]-b[0])*(b[4]-b[1])*(b[5]-b[2])<1 for b in boxes)


def test_greedy_mesh_hides_interior_and_merges_flat_surfaces():
    blocks=np.ones((4,5,6),np.uint16)
    faces=list(voxel_faces(blocks,['minecraft:air','minecraft:stone']))
    assert len(faces)==6
    vertices=np.array([p for _,face in faces for p in face])
    assert vertices.min(axis=0).tolist()==[0,0,0]
    assert vertices.max(axis=0).tolist()==[6,4,5]


def test_binary_mesh_offsets_and_obj_use_actual_generated_positions(tmp_path):
    blocks=np.zeros((3,3,3),np.uint16);blocks[0]=1;blocks[1,1,1]=2
    palette=['minecraft:air','minecraft:stone','minecraft:oak_slab[type=top]']
    original=blocks.copy();header=export_block_mesh(blocks,palette,tmp_path)
    assert np.array_equal(blocks,original)
    raw=(tmp_path/'world-mesh.bin').read_bytes();size=struct.unpack_from('<I',raw)[0]
    info=json.loads(raw[4:4+size]);assert info['format']=='RealityForgeMesh1'
    for material in info['materials']:
        assert 4+size+material['offset']+material['count']*12<=len(raw)
        if material['name']=='oak_slab':
            values=np.frombuffer(raw,dtype='<f4',count=material['count']*3,offset=4+size+material['offset']).reshape(-1,3)
            assert values[:,1].min()==1.5 and values[:,1].max()==2
    assert 'usemtl oak_slab' in (tmp_path/'scene.obj').read_text()
