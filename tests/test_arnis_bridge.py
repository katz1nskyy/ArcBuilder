import io
from pathlib import Path

import nbtlib
import numpy as np
import pytest
from nbtlib import Compound, Double, Int, List, String

from forge.anvil_reader import read_java_volume, unpack_states, write_world_schematic
from forge.minecraft import _pack_longs, read_schematic, write_java_world, write_schematic


def test_native_world_blocks_and_architectural_properties_roundtrip(tmp_path):
    palette=['minecraft:air','minecraft:grass_block'] + [f'minecraft:oak_stairs[facing={direction},half={half}]' for half in ['top','bottom'] for direction in ['north','south','east','west']]
    palette+=['minecraft:oak_slab[type=top]','minecraft:glass_pane[north=true,south=true]','minecraft:cobblestone_wall[east=low,up=true]']
    blocks=np.zeros((9,20,33),np.uint16);blocks[0]=1
    for index in range(2,len(palette)):blocks[1+(index%7),index%20,(index*3)%33]=index
    source=tmp_path/'source.schem';write_schematic(source,blocks,palette)
    world=write_java_world(source,tmp_path/'world','Native fixture')
    actual,states,native=read_java_volume(world,(0,0,33,20))
    # Compare state strings, independent of each chunk's palette remapping.
    expected=np.asarray(palette)[blocks]
    np.testing.assert_array_equal(np.asarray(states)[actual],expected[:actual.shape[0]])
    target=tmp_path/'native.schem';write_world_schematic(target,actual,states,native)
    reread,repalette,_=read_schematic(target)
    assert repalette==states and np.array_equal(reread,actual)


def test_padded_five_bit_section_indices():
    palette=[Compound({'Name':String(f'minecraft:test_{i}')}) for i in range(19)]
    values=np.arange(4096,dtype=np.uint16)%19
    result,states=unpack_states({'palette':palette,'data':_pack_longs(values,5)})
    np.testing.assert_array_equal(result.ravel(),values)
    assert len(states)==19


def test_schematic_preserves_native_version_and_generic_entity_nbt(tmp_path):
    native={'origin':[-16,-4,-16],'data_version':4189,
        'block_entities':[Compound({'id':String('minecraft:sign'),'x':Int(-15),'y':Int(-3),'z':Int(-14),'front_text':Compound({'color':String('blue')})})],
        'entities':[Compound({'id':String('minecraft:item_display'),'Pos':List[Double]([-14.5,-2,-13.5]),'Tags':List[String](['arnis-sign'])})]}
    blocks=np.zeros((8,8,8),np.uint16)
    p=tmp_path/'native.schem';counts=write_world_schematic(p,blocks,['minecraft:air'],native)
    root=nbtlib.load(p)
    assert int(root['DataVersion'])==4189
    assert counts=={'block_entities':1,'entities':1}
    sign=root['BlockEntities'][0]
    assert list(sign['Pos'])==[1,1,2] and str(sign['Id'])=='minecraft:sign'
    assert str(sign['front_text']['color'])=='blue'
    assert list(root['Entities'][0]['Pos'])==[1.5,2,2.5]
    assert str(root['Entities'][0]['Id'])=='minecraft:item_display'
    assert str(root['Entities'][0]['Tags'][0])=='arnis-sign'


def test_truncated_palette_packing_is_rejected():
    with pytest.raises(ValueError,match='Truncated'):
        unpack_states({'palette':[Compound({'Name':String('minecraft:air')}),Compound({'Name':String('minecraft:stone')})],'data':[]})


def test_hanging_entity_anchors_shift_with_schematic_origin(tmp_path):
    tag=Compound({'id':String('minecraft:item_frame'),'Pos':List[Double]([-15.5,-2.5,-14.5]),
        'TileX':Int(-16),'TileY':Int(-3),'TileZ':Int(-15),'block_pos':nbtlib.IntArray([-16,-3,-15])})
    native={'origin':[-16,-4,-16],'data_version':4189,'entities':[tag]}
    p=tmp_path/'hanging.schem';write_world_schematic(p,np.zeros((8,8,8),np.uint16),['minecraft:air'],native)
    frame=nbtlib.load(p)['Entities'][0]
    assert list(frame['Pos'])==[.5,1.5,1.5]
    assert [int(frame[k]) for k in ('TileX','TileY','TileZ')]==[0,1,1]
    assert list(frame['block_pos'])==[0,1,1]
    assert int(tag['TileY'])==-3  # Native world entity was never modified.
