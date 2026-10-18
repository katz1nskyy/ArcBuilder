"""Read actual Arnis Anvil output without changing its blocks or properties."""
from __future__ import annotations

import copy
import gzip
import io
import json
import math
import struct
import time
import zlib
from pathlib import Path

import nbtlib
import numpy as np
from nbtlib import ByteArray, Compound, Int, IntArray, List, Long, String

from .minecraft import _encode_varints, _unsigned_short

AIR = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}


def region_chunks(path: Path):
    """Decode modern region records, including external .mcc chunk streams."""
    with Path(path).open("rb") as stream:
        locations = stream.read(4096)
        if len(locations) != 4096:
            raise ValueError(f"Truncated region header: {path.name}")
        rx, rz = map(int, path.stem.split(".")[1:])
        for index in range(1024):
            location = struct.unpack_from(">I", locations, index * 4)[0]
            sector, count = location >> 8, location & 255
            if not sector:
                continue
            if sector < 2 or not count:
                raise ValueError("Invalid Anvil sector location")
            stream.seek(sector * 4096)
            header = stream.read(5)
            if len(header) != 5:
                raise ValueError("Truncated Anvil record")
            size, compression = struct.unpack(">IB", header)
            cx, cz = rx * 32 + index % 32, rz * 32 + index // 32
            if compression & 128:
                data = (path.parent / f"c.{cx}.{cz}.mcc").read_bytes()
            else:
                if size < 1 or size + 4 > count * 4096:
                    raise ValueError("Invalid Anvil chunk length")
                data = stream.read(size - 1)
                if len(data) != size - 1:
                    raise ValueError("Truncated Anvil chunk")
            compression &= 127
            if compression == 1:
                data = gzip.decompress(data)
            elif compression == 2:
                data = zlib.decompress(data)
            elif compression != 3:
                raise ValueError(f"Unsupported Anvil compression {compression}")
            root = nbtlib.File.parse(io.BytesIO(data))
            yield cx, cz, root.get("Level", root)


def block_state(tag) -> str:
    name = str(tag["Name"])
    properties = tag.get("Properties", {})
    return name + ("[" + ",".join(f"{k}={properties[k]}" for k in sorted(properties)) + "]" if properties else "")


def unpack_states(states: dict) -> tuple[np.ndarray, list[str]]:
    palette = [block_state(p) for p in states["palette"]]
    if len(palette) == 1:
        return np.zeros((16, 16, 16), dtype=np.uint16), palette
    bits = max(4, (len(palette) - 1).bit_length())
    words = np.asarray(states.get("data", []), dtype=np.int64).view(np.uint64)
    per_word = 64 // bits
    indices = np.arange(4096, dtype=np.uint64)
    if len(words) < math.ceil(4096 / per_word):
        raise ValueError("Truncated Anvil block-state array")
    values = ((words[indices // per_word] >> ((indices % per_word) * bits)) & ((1 << bits) - 1)).astype(np.uint16)
    if int(values.max()) >= len(palette):
        raise ValueError("Anvil block-state ID exceeds its palette")
    return values.reshape((16, 16, 16)), palette


def read_java_volume(world: Path, xz_bounds=None, max_blocks=250_000_000):
    """Return exact YZX blocks, palette, absolute origin and native NBT extras.

    Only the selected area is exported; untouched chunks beyond Arnis's selected
    patch remain in the native world. Y is trimmed to actual non-air contents.
    """
    world = Path(world)
    level = nbtlib.load(world / "level.dat")["Data"]
    chunks = []
    min_y, max_y = 1_000_000, -1_000_000
    palette = ["minecraft:air"]
    palette_ids = {palette[0]: 0}
    block_entities, entities = [], []
    discovered = []
    for region in sorted((world / "region").glob("r.*.*.mca")):
        for cx, cz, chunk in region_chunks(region):
            if xz_bounds:
                x0, z0, x1, z1 = xz_bounds
                if cx * 16 >= x1 or (cx + 1) * 16 <= x0 or cz * 16 >= z1 or (cz + 1) * 16 <= z0:
                    continue
            sections = []
            for section in chunk.get("sections", chunk.get("Sections", [])):
                states = section.get("block_states")
                if not states or not states.get("palette"):
                    continue
                values, local_palette = unpack_states(states)
                lookup = []
                for state in local_palette:
                    if state not in palette_ids:
                        if len(palette) >= 65536:
                            raise ValueError("World uses more than 65536 block states")
                        palette_ids[state] = len(palette)
                        palette.append(state)
                    lookup.append(palette_ids[state])
                values = np.asarray(lookup, dtype=np.uint16)[values]
                air_ids = [palette_ids[s] for s in AIR if s in palette_ids]
                selected = values
                if xz_bounds:
                    selected = values[:,max(0,z0-cz*16):min(16,z1-cz*16),max(0,x0-cx*16):min(16,x1-cx*16)]
                occupied = ~np.isin(selected, air_ids)
                if not occupied.any():
                    continue
                y = int(section["Y"]) * 16
                ys = np.where(occupied)[0]
                min_y, max_y = min(min_y, y + int(ys.min())), max(max_y, y + int(ys.max()))
                sections.append((y, values))
            if sections:
                chunks.append((cx, cz, sections))
                discovered.append((cx * 16, cz * 16))
            block_entities.extend(copy.deepcopy(chunk.get("block_entities", chunk.get("TileEntities", []))))
            entities.extend(copy.deepcopy(chunk.get("entities", chunk.get("Entities", []))))
    if not chunks:
        raise ValueError("Arnis generated no non-air blocks in the selected area")
    if not xz_bounds:
        x0 = min(p[0] for p in discovered);z0 = min(p[1] for p in discovered)
        x1 = max(p[0] for p in discovered) + 16;z1 = max(p[1] for p in discovered) + 16
    width, depth, height = x1 - x0, z1 - z0, max_y - min_y + 1
    if min(width, depth, height) < 1 or width * depth * height > max_blocks:
        raise ValueError("The native Arnis world was generated, but its schematic volume is too large. Use a coarser scale or a smaller bounding box.")
    blocks = np.zeros((height, depth, width), dtype=np.uint16)
    for cx, cz, sections in chunks:
        ax, az = max(x0, cx * 16), max(z0, cz * 16)
        bx, bz = min(x1, cx * 16 + 16), min(z1, cz * 16 + 16)
        for y, values in sections:
            ay, by = max(min_y, y), min(max_y + 1, y + 16)
            blocks[ay-min_y:by-min_y, az-z0:bz-z0, ax-x0:bx-x0] = values[ay-y:by-y, az-cz*16:bz-cz*16, ax-cx*16:bx-cx*16]
    for region in sorted((world / "entities").glob("r.*.*.mca")):
        for _, _, chunk in region_chunks(region):
            entities.extend(copy.deepcopy(chunk.get("Entities", [])))
    native = {"data_version": int(level["DataVersion"]), "version": str(level.get("Version", {}).get("Name", "unknown")),
              "origin": [x0, min_y, z0], "block_entities": block_entities, "entities": entities,
              "chunks": len(chunks), "level": level}
    return blocks, palette, native


def write_world_schematic(path: Path, blocks, palette, native, metadata=None):
    """Sponge v2 using native states/entities, never a second procedural renderer."""
    height, depth, width = blocks.shape
    if max(blocks.shape) > 65535:
        raise ValueError("Schematic dimensions exceed Sponge v2 limits")
    origin = native["origin"]
    block_entities, entities = [], []
    for original in native.get("block_entities", []):
        tag = copy.deepcopy(original)
        pos = [int(tag.pop(k, 0)) - origin[i] for i, k in enumerate(("x", "y", "z"))]
        if not all(0 <= p < bound for p, bound in zip(pos, (width, height, depth))):
            continue
        tag["Id"] = tag.pop("id", tag.get("Id", String("")))
        tag["Pos"] = IntArray(pos)
        block_entities.append(Compound(tag))
    seen = set()
    def local_entity(tag):
        # Hanging entities keep both position and block anchors. Moving only Pos
        # leaves item frames attached to their old absolute Y after a paste.
        if "Pos" in tag:tag["Pos"]=List[nbtlib.Double]([float(v)-origin[i] for i,v in enumerate(tag["Pos"])])
        for keys in (("TileX","TileY","TileZ"),("SleepingX","SleepingY","SleepingZ")):
            for i,key in enumerate(keys):
                if key in tag:tag[key]=Int(int(tag[key])-origin[i])
        if "block_pos" in tag and len(tag["block_pos"])==3:
            tag["block_pos"]=IntArray([int(v)-origin[i] for i,v in enumerate(tag["block_pos"])])
        for passenger in tag.get("Passengers",[]):local_entity(passenger)
    for original in native.get("entities", []):
        tag = copy.deepcopy(original)
        if "Pos" not in tag:
            continue
        pos = [float(v) - origin[i] for i, v in enumerate(tag["Pos"])]
        if not all(0 <= p < bound for p, bound in zip(pos, (width, height + 1, depth))):
            continue
        identity = str(tag.get("UUID", tag))
        if identity in seen:
            continue
        seen.add(identity)
        local_entity(tag)
        tag["Id"] = tag.pop("id", tag.get("Id", String("")))
        entities.append(Compound(tag))
    info = {**(metadata or {}), "world_origin": origin, "data_version": native["data_version"]}
    root = nbtlib.File({"Version": Int(2), "DataVersion": Int(native["data_version"]),
        "Width": _unsigned_short(width), "Height": _unsigned_short(height), "Length": _unsigned_short(depth),
        "Offset": IntArray([0, 0, 0]), "PaletteMax": Int(len(palette)),
        "Palette": Compound({state: Int(i) for i, state in enumerate(palette)}),
        "BlockData": ByteArray(_encode_varints(blocks)),
        "BlockEntities": List[Compound](block_entities), "Entities": List[Compound](entities),
        "Metadata": Compound({"Name": String(str(info.get("name", "RealityForge"))),
            "Author": String("RealityForge / Arnis"), "Date": Long(int(time.time()*1000)),
            "RealityForge": String(json.dumps(info, separators=(",", ":")))})},
        root_name="Schematic", gzipped=True)
    root.save(path)
    return {"block_entities": len(block_entities), "entities": len(entities)}
