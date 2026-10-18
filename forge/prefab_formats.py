"""Lossless Java block-state imports: Sponge v1/2/3, MCEdit Alpha, structure NBT.

Assets remain local user data. The reader never executes archive content or loads
Minecraft save directories as schematics. Arrays use Minecraft's YZX order.
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import io
import json
import math
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import nbtlib
import numpy as np

from .anvil_reader import block_state
from .minecraft import _decode_varints

ROOT = Path(__file__).resolve().parents[1]
AIR = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air", "minecraft:structure_void", "minecraft:barrier"}
MAX_BYTES = 96 * 1024 * 1024
MAX_BLOCKS = 16_000_000
EXTENSIONS = (".schem", ".schematic", ".schematic.gz", ".nbt", ".nbt.gz")


@dataclass
class Prefab:
    blocks: np.ndarray
    palette: list[str]
    metadata: dict = field(default_factory=dict)
    block_entities: list = field(default_factory=list)
    entities: list = field(default_factory=list)


@lru_cache(maxsize=1)
def registry():
    return json.loads((ROOT / "third_party/minecraft-data/java-1.21.4-blocks.json").read_text())


def canonical_state(state):
    name, _, props = state.partition("[")
    name = {"minecraft:grass": "minecraft:short_grass", "minecraft:sign": "minecraft:oak_sign",
            "minecraft:wall_sign": "minecraft:oak_wall_sign", "minecraft:grass_path": "minecraft:dirt_path"}.get(name, name)
    if name in AIR:
        return "minecraft:air"
    properties = dict(p.split("=", 1) for p in props.rstrip("]").split(",") if "=" in p)
    if name == "minecraft:cauldron" and "level" in properties:
        level = properties.pop("level")
        if level != "0":name = "minecraft:water_cauldron";properties["level"] = level
    if name.endswith("_wall"):
        for direction in ("north", "south", "east", "west"):
            if properties.get(direction) in {"true", "false"}:properties[direction] = "low" if properties[direction] == "true" else "none"
    if name in {"minecraft:command_block", "minecraft:chain_command_block", "minecraft:repeating_command_block", "minecraft:structure_block", "minecraft:jigsaw"}:
        raise ValueError("Active command/structure blocks are not eligible decoration assets")
    valid = registry().get(name.removeprefix("minecraft:"))
    if valid is None or any(k not in valid or v not in valid[k] for k, v in properties.items()):
        raise ValueError(f"Block state is not compatible with Java 1.21.4: {state}")
    if name.endswith("_leaves"):
        properties["persistent"] = "true"
    return name + ("[" + ",".join(f"{k}={v}" for k, v in sorted(properties.items())) + "]" if properties else "")


def _shape(values):
    shape = tuple(map(int, values))
    if len(shape) != 3 or min(shape) < 1 or max(shape) > 2048 or math.prod(shape) > MAX_BLOCKS:
        raise ValueError("Invalid or oversized prefab dimensions")
    return shape


def _local_block_entity(original, position=None):
    tag = copy.deepcopy(original)
    if position is None:
        position = list(map(int, tag.pop("Pos"))) if "Pos" in tag else [int(tag.get(k, 0)) for k in ("x", "y", "z")]
    identifier = str(tag.pop("Id", tag.get("id", "")))
    if isinstance(tag.get("Data"), dict):
        data = tag.pop("Data");tag.update(data)
    identifier = {"Sign":"minecraft:sign", "Skull":"minecraft:skull", "Chest":"minecraft:chest", "Trap":"minecraft:dispenser",
                  "Cauldron":"minecraft:brewing_stand", "Furnace":"minecraft:furnace", "FlowerPot":"minecraft:flower_pot"}.get(identifier, identifier)
    tag["id"] = nbtlib.String(identifier)
    if any(f"Text{i}" in tag for i in range(1,5)):
        messages = [str(tag.pop(f"Text{i}", nbtlib.String('""'))) for i in range(1,5)]
        tag["front_text"] = nbtlib.Compound({"messages":nbtlib.List[nbtlib.String](messages),"color":nbtlib.String("black"),"has_glowing_text":nbtlib.Byte(0)})
        tag["back_text"] = nbtlib.Compound({"messages":nbtlib.List[nbtlib.String](['""']*4),"color":nbtlib.String("black"),"has_glowing_text":nbtlib.Byte(0)})
    for side in ('front_text','back_text'):
        if side in tag and 'messages' in tag[side]:
            messages=[]
            for value in tag[side]['messages']:
                if isinstance(value,str):
                    text=str(value)
                    try:json.loads(text)
                    except ValueError:text=json.dumps(text)
                else:text=json.dumps(value.unpack() if hasattr(value,'unpack') else value)
                messages.append(text)
            tag[side]['messages']=nbtlib.List[nbtlib.String](messages)
    for k, v in zip(("x", "y", "z"), position):
        tag[k] = nbtlib.Int(v)
    return tag


def read_prefab(path: Path | str) -> Prefab:
    path = Path(path)
    if path.is_dir() or path.name in {"level.dat", "level.dat_old"}:
        raise ValueError("A Minecraft save folder is not a prefab")
    if not path.name.lower().endswith(EXTENSIONS) or path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Select a schematic/structure NBT file under 16 MB")
    return decode_prefab(path.read_bytes(), path.name)


def decode_prefab(raw: bytes, filename="prefab") -> Prefab:
    if raw[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            data = stream.read(MAX_BYTES + 1)
    else:
        data = raw
    if len(data) > MAX_BYTES:
        raise ValueError("Prefab expands beyond the 96 MB NBT limit")
    root = nbtlib.File.parse(io.BytesIO(data))
    root = root.get("Schematic", root)
    entities, block_entities = [], []
    version = int(root.get("Version", 0))
    if "size" in root and "palette" in root and "blocks" in root:
        width, height, depth = _shape(root["size"])
        palette = [block_state(p) for p in root["palette"]]
        blocks = np.zeros((height, depth, width), np.uint16)
        # Structure NBT may use palette zero for stone, not air.
        blocks.fill(len(palette));palette.append("minecraft:air")
        for entry in root["blocks"]:
            x, y, z = map(int, entry["pos"]);index = int(entry["state"])
            if not (0 <= x < width and 0 <= y < height and 0 <= z < depth and 0 <= index < len(palette)-1):
                raise ValueError("Structure NBT block position/state is out of bounds")
            blocks[y, z, x] = index
            if "nbt" in entry:
                block_entities.append(_local_block_entity(entry["nbt"], [x, y, z]))
        for entry in root.get("entities", []):
            tag = copy.deepcopy(entry.get("nbt", {}))
            if "pos" in entry:tag["Pos"] = nbtlib.List[nbtlib.Double](entry["pos"])
            entities.append(tag)
        fmt = "Java structure NBT"
    else:
        height, depth, width = _shape(int(root.get(k, 0)) & 65535 for k in ("Height", "Length", "Width"))
        if version in (1, 2, 3):
            container = root["Blocks"] if version == 3 else root
            mapping = container.get("Palette", {})
            if not mapping or len(mapping) > 65535:
                raise ValueError("Missing or oversized Sponge palette")
            ids = [int(v) for v in mapping.values()]
            if min(ids) < 0 or max(ids) >= 65535 or len(set(ids)) != len(ids):
                raise ValueError("Invalid Sponge palette indices")
            palette = ["minecraft:air"] * (max(ids) + 1)
            for state, index in mapping.items():palette[int(index)] = str(state)
            blocks = _decode_varints(container["Data" if version == 3 else "BlockData"], height*depth*width).reshape((height, depth, width))
            if not np.isin(blocks, ids).all():raise ValueError("Missing Sponge palette entry")
            block_entities = [_local_block_entity(t) for t in container.get("BlockEntities", root.get("TileEntities", []))]
            entities = copy.deepcopy(list(root.get("Entities", [])))
            fmt = f"Sponge v{version}"
        elif str(root.get("Materials", "")) == "Alpha" and "Blocks" in root and "Data" in root:
            ids = np.asarray(root["Blocks"], np.uint8).astype(np.uint16)
            meta = np.asarray(root["Data"], np.uint8)
            if len(ids) != height*depth*width or len(meta) != len(ids):raise ValueError("Truncated MCEdit blocks")
            if "AddBlocks" in root:
                extra = np.asarray(root["AddBlocks"], np.uint8)
                if len(extra) < (len(ids)+1)//2:raise ValueError("Truncated MCEdit AddBlocks")
                ids |= ((extra[np.arange(len(ids))//2] >> ((np.arange(len(ids))%2)*4)) & 15).astype(np.uint16) << 8
            legacy = json.loads((ROOT / "third_party/minecraft-data/legacy-blocks.json").read_text())
            combined = ids*16 + (meta & 15)
            unique, inverse = np.unique(combined, return_inverse=True)
            palette = []
            for value in unique:
                state = "minecraft:air" if int(value)//16 == 0 else legacy.get(f"{int(value)//16}:{int(value)%16}")
                if state is None:raise ValueError(f"Unknown MCEdit block ID/data: {int(value)//16}:{int(value)%16}")
                palette.append(state)
            blocks = inverse.astype(np.uint16).reshape((height, depth, width))
            block_entities = [_local_block_entity(t) for t in root.get("TileEntities", [])]
            entities = copy.deepcopy(list(root.get("Entities", [])))
            fmt = "MCEdit Alpha (numeric IDs converted)"
        else:
            raise ValueError("Not a supported Java schematic or structure NBT")
    # Validate only used entries: WorldEdit often leaves unused future states.
    lookup = np.zeros(len(palette), np.uint16);normalized = ["minecraft:air"]
    for i in np.unique(blocks):
        state = canonical_state(palette[int(i)])
        if state not in normalized:normalized.append(state)
        lookup[int(i)] = normalized.index(state)
    blocks = lookup[blocks]
    if not blocks.any():raise ValueError("Prefab is empty")
    ys, zs, xs = np.nonzero(blocks)
    low=[int(xs.min()),int(ys.min()),int(zs.min())];high=[int(xs.max())+1,int(ys.max())+1,int(zs.max())+1]
    original_bounds=[blocks.shape[2],blocks.shape[0],blocks.shape[1]]
    # Frames/headlights/wheels often sit in an air margin outside the body.
    # Keep that margin instead of trimming their entities out of the asset.
    for tag in entities:
        pos=tag.get('Pos',[])
        if len(pos)==3:
            for i,value in enumerate(pos):
                value=float(value)
                if math.isfinite(value) and 0<=value<original_bounds[i]:
                    low[i]=min(low[i],math.floor(value));high[i]=max(high[i],math.floor(value)+1)
    offset=low
    blocks = blocks[low[1]:high[1],low[2]:high[2],low[0]:high[0]].copy()
    for tag in block_entities:
        for i, key in enumerate(("x", "y", "z")):tag[key] = nbtlib.Int(int(tag[key])-offset[i])
    block_entities = [tag for tag in block_entities if all(0<=int(tag[k])<bound for k,bound in zip(("x","y","z"),(blocks.shape[2],blocks.shape[0],blocks.shape[1]))) and blocks[int(tag['y']),int(tag['z']),int(tag['x'])]!=0]
    for tag in entities:
        if "Id" in tag:tag["id"] = tag.pop("Id")
        local_pos=list(map(float,tag.get('Pos',[])))
        if isinstance(tag.get("Data"), dict):
            data=tag.pop('Data');world_pos=list(map(float,data.get('Pos',[])));tag.update(data)
            if len(local_pos)==3:
                if len(world_pos)==3:
                    delta=[math.floor(a)-math.floor(b) for a,b in zip(local_pos,world_pos)]
                    for keys in (('TileX','TileY','TileZ'),):
                        for i,key in enumerate(keys):
                            if key in tag:tag[key]=nbtlib.Int(int(tag[key])+delta[i])
                    if 'block_pos' in tag:tag['block_pos']=nbtlib.IntArray([int(v)+delta[i] for i,v in enumerate(tag['block_pos'])])
                tag['Pos']=nbtlib.List[nbtlib.Double](local_pos)
        if 'id' in tag:tag['id']=nbtlib.String({'ItemFrame':'minecraft:item_frame','ArmorStand':'minecraft:armor_stand','Painting':'minecraft:painting'}.get(str(tag['id']),str(tag['id'])))
        if "Pos" in tag:tag["Pos"] = nbtlib.List[nbtlib.Double]([float(v)-offset[i] for i,v in enumerate(tag["Pos"])])
        for i,key in enumerate(('TileX','TileY','TileZ')):
            if key in tag:tag[key]=nbtlib.Int(int(tag[key])-offset[i])
        if 'block_pos' in tag:tag['block_pos']=nbtlib.IntArray([int(v)-offset[i] for i,v in enumerate(tag['block_pos'])])
        if str(tag.get('id','')) in {'minecraft:item_frame','minecraft:glow_item_frame','minecraft:painting'} and 'block_pos' in tag:
            for key,value in zip(('TileX','TileY','TileZ'),tag['block_pos']):tag[key]=nbtlib.Int(value)
        if 'Item' in tag:
            item=tag['Item'];name=str(item.get('id',''));damage=int(item.pop('Damage',0))
            if 'Count' in item:item['count']=nbtlib.Int(int(item.pop('Count')))
            colors=('white','orange','magenta','light_blue','yellow','lime','pink','gray','light_gray','cyan','purple','blue','brown','green','red','black')
            if name in {'minecraft:stained_glass','minecraft:stained_glass_pane','minecraft:wool','minecraft:carpet','minecraft:stained_hardened_clay'}:
                suffix={'minecraft:stained_hardened_clay':'terracotta'}.get(name,name.removeprefix('minecraft:'))
                item['id']=nbtlib.String('minecraft:'+colors[damage%16]+'_'+suffix)
            elif name=='minecraft:firework_charge':item['id']=nbtlib.String('minecraft:firework_star')
    metadata = {"filename": filename, "format": fmt, "data_version": int(root.get("DataVersion", 0)),
                "sha256": hashlib.sha256(raw).hexdigest(), "trim_offset": offset,
                "dimensions": [blocks.shape[2], blocks.shape[0], blocks.shape[1]],
                "author": str(root.get("Metadata", {}).get("Author", "Unknown")),
                "compatibility": "Block states validated against Java 1.21.4; no resampling"}
    return Prefab(blocks, normalized, metadata, block_entities, entities)


def rotate_state(state, turns):
    turns %= 4
    name, _, values = state.partition("[")
    props = dict(p.split("=", 1) for p in values.rstrip("]").split(",") if "=" in p)
    directions = ["north", "east", "south", "west"]
    def direction(value):return directions[(directions.index(value)+turns)%4] if value in directions else value
    rotated = {direction(k): "_".join(direction(token) for token in v.split('_')) if k in {"facing", "orientation"} else v for k,v in props.items()}
    if turns % 2 and props.get("axis") in {"x", "z"}:rotated["axis"] = "z" if props["axis"] == "x" else "x"
    if "rotation" in props:rotated["rotation"] = str((int(props["rotation"])+turns*4)%16)
    if "shape" in props and (name.endswith("rail")):
        shape = props["shape"]
        if shape.startswith("ascending_"):shape = "ascending_"+direction(shape.removeprefix("ascending_"))
        else:
            pair = {direction(d) for d in shape.split("_")}
            shape = next((s for s in ["north_south","east_west","south_east","south_west","north_west","north_east"] if set(s.split("_")) == pair),shape)
        rotated["shape"] = shape
    return name + ("["+",".join(f"{k}={v}" for k,v in sorted(rotated.items()))+"]" if rotated else "")


def rotate_prefab(prefab: Prefab, turns: int) -> Prefab:
    turns %= 4
    width, depth = prefab.blocks.shape[2], prefab.blocks.shape[1]
    # Integer coordinates transform around block indices; continuous entity
    # coordinates transform around cell boundaries instead.
    def point(pos):
        x,y,z = map(float,pos);w,d = width,depth
        for _ in range(turns):x,z = d-z,x;w,d = d,w
        return [x,y,z]
    bes = copy.deepcopy(prefab.block_entities);entities = copy.deepcopy(prefab.entities)
    for tag in bes:
        x,y,z = map(int,[tag[k] for k in ("x","y","z")]);w,d=width,depth
        for _ in range(turns):x,z=d-1-z,x;w,d=d,w
        for k,v in zip(("x","y","z"),(x,y,z)):tag[k]=nbtlib.Int(v)
        if "Rot" in tag:tag["Rot"] = nbtlib.Byte((int(tag["Rot"])+4*turns)%16)
    for tag in entities:
        if "Pos" in tag:tag["Pos"] = nbtlib.List[nbtlib.Double](point(tag["Pos"]))
        if "Rotation" in tag:tag["Rotation"][0] = nbtlib.Float((float(tag["Rotation"][0])+90*turns)%360)
        # Hanging artwork needs block anchors as well as its position.
        if all(k in tag for k in ("TileX","TileY","TileZ")):
            x,y,z=map(int,[tag[k] for k in ("TileX","TileY","TileZ")]);w,d=width,depth
            for _ in range(turns):x,z=d-1-z,x;w,d=d,w
            for k,v in zip(("TileX","TileY","TileZ"),(x,y,z)):tag[k]=nbtlib.Int(v)
        if 'block_pos' in tag and len(tag['block_pos'])==3:
            x,y,z=map(int,tag['block_pos']);w,d=width,depth
            for _ in range(turns):x,z=d-1-z,x;w,d=d,w
            tag['block_pos']=nbtlib.IntArray([x,y,z])
        if "Facing" in tag:
            value=int(tag["Facing"])
            if value in (2,5,3,4):tag["Facing"] = nbtlib.Byte((2,5,3,4)[((2,5,3,4).index(value)+turns)%4])
    return replace(prefab, blocks=np.rot90(prefab.blocks, -turns, axes=(1,2)).copy(),
                   palette=[rotate_state(s, turns) for s in prefab.palette], block_entities=bes, entities=entities)
