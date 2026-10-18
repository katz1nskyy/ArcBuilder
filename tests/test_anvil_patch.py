import struct

import nbtlib as n
import numpy as np

from forge.anvil_patch import patch_java_volume, promotional_frame, remove_promotions
from forge.anvil_reader import read_java_volume, region_chunks, write_world_schematic
from forge.minecraft import write_java_world, write_schematic


def record(path,slot):
    data=path.read_bytes();value=struct.unpack_from('>I',data,slot*4)[0]
    return data[(value>>8)*4096:((value>>8)+(value&255))*4096]


def test_patch_preserves_other_chunk_records_and_roundtrips_entity_anchors(tmp_path):
    blocks=np.zeros((8,32,32),np.uint16);blocks[0]=1;blocks[7,31,31]=2
    path=write_schematic(tmp_path/'source.schem',blocks,['minecraft:air','minecraft:grass_block','minecraft:stone'])
    world=write_java_world(path,tmp_path/'world');region=world/'region/r.0.0.mca';untouched=record(region,33)
    volume,palette,native=read_java_volume(world,(0,0,32,32));palette.append('minecraft:oak_sign[rotation=4]');volume[1,2,2]=len(palette)-1
    changed=np.zeros((32,32),bool);changed[2,2]=True
    be=n.Compound({'id':n.String('minecraft:sign'),'x':n.Int(2),'y':n.Int(61),'z':n.Int(2),
        'front_text':n.Compound({'messages':n.List[n.String](['"Bus stop"']*4)})})
    frame=n.Compound({'id':n.String('minecraft:item_frame'),'Pos':n.List[n.Double]([2.5,61.5,2.03125]),
        'TileX':n.Int(2),'TileY':n.Int(61),'TileZ':n.Int(2),'block_pos':n.IntArray([2,61,2]),'Facing':n.Byte(2),
        'Item':n.Compound({'id':n.String('minecraft:sea_lantern'),'count':n.Int(1)})})
    patch_java_volume(world,volume,palette,native,changed,added_block_entities=[be],added_entities=[frame])
    assert record(region,33)==untouched
    actual,states,native=read_java_volume(world,(0,0,32,32))
    assert str(native['block_entities'][0]['front_text']['messages'][0])=='"Bus stop"'
    assert len(native['entities'])==1 and list(native['entities'][0]['block_pos'])==[2,61,2]
    assert states[int(actual[1,2,2])]=='minecraft:oak_sign[rotation=4]'
    target=tmp_path/'final.schem';write_world_schematic(target,actual,states,native)
    exported=n.load(target)['Entities'][0]
    assert list(exported['Pos'])==[2.5,1.5,2.03125] and list(exported['block_pos'])==[2,1,2]
    chunk=next(chunk for cx,cz,chunk in region_chunks(region) if (cx,cz)==(0,0))
    assert int(chunk['isLightOn'])==0 and len(chunk['Heightmaps']['WORLD_SURFACE'])==37


def test_promotion_cleanup_removes_only_arnis_map_zero_and_keeps_other_maps(tmp_path):
    source=np.ones((4,16,16),np.uint16);source[1:]=0
    world=write_java_world(write_schematic(tmp_path/'base.schem',source,['minecraft:air','minecraft:grass_block']),tmp_path/'world')
    blocks,palette,native=read_java_volume(world,(0,0,16,16));blocks=np.pad(blocks,((0,3),(0,0),(0,0)))
    palette.append('minecraft:smooth_stone');blocks[2,5,2]=2
    frames=[]
    for identifier,x in ((0,2),(1,7)):
        frames.append(n.Compound({'id':n.String('minecraft:item_frame'),'Pos':n.List[n.Double]([x+.5,62.5,4.03125]),
            'TileX':n.Int(x),'TileY':n.Int(62),'TileZ':n.Int(4),
            'Item':n.Compound({'id':n.String('minecraft:filled_map'),'components':n.Compound({'minecraft:map_id':n.Int(identifier)})})}))
    changed=np.zeros((16,16),bool);changed[5,2]=True
    patch_java_volume(world,blocks,palette,native,changed,added_entities=frames)
    (world/'data').mkdir();(world/'data/map_0.dat').write_bytes(b'promo');(world/'data/map_1.dat').write_bytes(b'road sign');(world/'icon.png').write_bytes(b'icon')
    blocks,palette,native=read_java_volume(world,(0,0,16,16));changed[:]=False
    result=remove_promotions(world,blocks,palette,native,changed)
    patch_java_volume(world,blocks,palette,native,changed,remove_entity=promotional_frame)
    _,_,native=read_java_volume(world,(0,0,16,16))
    assert not (world/'icon.png').exists() and not (world/'data/map_0.dat').exists()
    assert (world/'data/map_1.dat').read_bytes()==b'road sign'
    assert len(native['entities'])==1 and not promotional_frame(native['entities'][0])
    assert len(result['removed_files'])==2
