import gzip
import io
import zipfile

import nbtlib as n
import numpy as np
import pytest

from forge.minecraft import write_schematic
from forge.prefab_catalog import import_prefabs, load_catalog
from forge.prefab_formats import decode_prefab, read_prefab, rotate_prefab, rotate_state


def test_sponge_import_rotation_retains_stairs_slabs_and_block_entities(tmp_path):
    blocks=np.zeros((4,5,7),np.uint16);blocks[0,1:4,1:6]=1;blocks[1,1,1]=2;blocks[2,3,5]=3
    palette=['minecraft:air','minecraft:oak_slab[type=top]','minecraft:brick_stairs[facing=north,half=top,shape=inner_left]','minecraft:oak_fence[north=true,east=false]']
    path=write_schematic(tmp_path/'tree.schem',blocks,palette)
    asset=read_prefab(path)
    assert asset.metadata['dimensions']==[5,3,3]
    rotated=rotate_prefab(asset,1)
    assert rotated.blocks.shape==(3,5,3)
    assert any('facing=east' in s and 'shape=inner_left' in s for s in rotated.palette)
    full=rotate_prefab(rotated,3)
    np.testing.assert_array_equal(np.array(full.palette)[full.blocks],np.array(asset.palette)[asset.blocks])


def test_legacy_mcedit_numeric_ids_convert_orientation_and_colours():
    root=n.File({'Width':n.Short(3),'Height':n.Short(1),'Length':n.Short(1),'Materials':n.String('Alpha'),
                 'Blocks':n.ByteArray([53,44,35]),'Data':n.ByteArray([0,8,14])})
    stream=io.BytesIO();root.write(stream)
    asset=decode_prefab(gzip.compress(stream.getvalue()))
    states=np.array(asset.palette)[asset.blocks].ravel().tolist()
    assert 'oak_stairs' in states[0] and 'facing=east' in states[0]
    assert 'type=top' in states[1] and states[2]=='minecraft:red_wool'


def test_structure_nbt_palette_zero_is_not_air_and_entities_rotate():
    root=n.File({'size':n.List[n.Int]([2,2,3]),'palette':n.List[n.Compound]([n.Compound({'Name':n.String('minecraft:stone')})]),
        'blocks':n.List[n.Compound]([n.Compound({'pos':n.List[n.Int]([0,0,0]),'state':n.Int(0)}),
                                    n.Compound({'pos':n.List[n.Int]([1,1,2]),'state':n.Int(0)})])})
    stream=io.BytesIO();root.write(stream);asset=decode_prefab(stream.getvalue())
    assert np.count_nonzero(asset.blocks)==2
    asset.block_entities=[n.Compound({'id':n.String('minecraft:sign'),'x':n.Int(1),'y':n.Int(1),'z':n.Int(2)})]
    result=rotate_prefab(asset,1)
    assert [int(result.block_entities[0][k]) for k in ('x','y','z')]==[0,1,1]
    assert rotate_state('minecraft:rail[shape=ascending_north]',1)=='minecraft:rail[shape=ascending_east]'


def test_zip_import_excludes_worlds_and_unsafe_paths_and_uses_relative_catalog(tmp_path):
    blocks=np.ones((4,3,3),np.uint16)
    path=write_schematic(tmp_path/'townlight.schem',blocks,['minecraft:air','minecraft:stone'])
    archive=tmp_path/'assets.zip'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('Streets/townlight.schem',path.read_bytes())
        z.writestr('World/level.dat',b'not a schematic')
        z.writestr('World/tree.nbt',b'not imported')
        z.writestr('../evil.schem',b'not extracted')
    library=tmp_path/'portable/data/prefabs';result=import_prefabs(archive,library)
    assert len(result['assets'])==1
    assert len(result['skipped'])==2
    assert not (tmp_path/'evil.schem').exists()
    assert not any(str(tmp_path) in str(a) for a in result['assets'])
    assert load_catalog(library)==result
    # Moving the entire library preserves every asset reference.
    library.rename(tmp_path/'relocated')
    assert read_prefab(tmp_path/'relocated'/load_catalog(tmp_path/'relocated')['assets'][0]['path']).blocks.shape==blocks.shape


def test_future_blocks_and_active_command_blocks_are_not_silently_substituted(tmp_path):
    for state in ('minecraft:bamboo_shelf','minecraft:command_block'):
        path=write_schematic(tmp_path/'bad.schem',np.ones((1,1,1),np.uint16),['minecraft:air',state])
        with pytest.raises(ValueError):read_prefab(path)


def test_sponge_v3_entity_local_position_wins_over_original_world_data():
    entity=n.Compound({'Id':n.String('minecraft:item_frame'),'Pos':n.List[n.Double]([1.5,1.5,1.03125]),
        'Data':n.Compound({'Pos':n.List[n.Double]([-98.5,-28.5,-698.96875]),'block_pos':n.IntArray([-99,-29,-699]),'Facing':n.Byte(3)})})
    root=n.File({'Schematic':n.Compound({'Version':n.Int(3),'Width':n.Short(3),'Height':n.Short(3),'Length':n.Short(3),
        'Blocks':n.Compound({'Palette':n.Compound({'minecraft:stone':n.Int(0)}),'Data':n.ByteArray([0]*27)}),
        'Entities':n.List[n.Compound]([entity])})})
    stream=io.BytesIO();root.write(stream);asset=decode_prefab(gzip.compress(stream.getvalue()))
    assert list(asset.entities[0]['Pos'])==[1.5,1.5,1.03125]
    assert list(asset.entities[0]['block_pos'])==[1,1,1]
    rotated=rotate_prefab(asset,1)
    assert list(rotated.entities[0]['block_pos'])==[1,1,1]
    assert list(rotated.entities[0]['Pos'])==[1.96875,1.5,1.5]
