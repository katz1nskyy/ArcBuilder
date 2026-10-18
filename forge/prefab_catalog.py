"""Portable, local-only prefab library; no machine-specific paths in its index."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import zipfile

import numpy as np

from .anvil_reader import write_world_schematic
from .prefab_formats import EXTENSIONS, Prefab, ROOT, decode_prefab, read_prefab

DEFAULT_LIBRARY = ROOT / "data/prefabs"


def library_root():
    return Path(os.environ.get("REALITYFORGE_PREFABS", DEFAULT_LIBRARY)).expanduser().resolve()


def classification(name):
    name = name.lower().replace("\\", "/")
    if any(word in name for word in ("fantasy", "shop", "generalstore", "grimme", "citypathway")):
        return None, "Architectural/showcase build: not an automatic street decoration"
    if "busstop" in name or "bus-stop" in name:return "bus_stop", None
    if "streetcar" in name:return "streetcar", None
    if "bus" in name and "bush" not in name:return "bus", None
    if "/cars/" in "/"+name or name.endswith("cc850.nbt"):return "vehicle", None
    if "dock" in name or "pier" in name:return "dock", None
    if "boat" in name or "backcove" in name or "msbrimil" in name:return "boat", None
    if "lamp" in name or "townlight" in name:return "street_lamp", None
    if "fountain" in name:return "fountain", None
    if "garden" in name:return "garden", None
    if "bush" in name:return "shrub", None
    if "tree" in name:return "tree", None
    return None, "No reliable semantic category; upstream procedural generation is retained"


def _components(prefab):
    # Display collections share a ground mat: remove only ordinary exhibit soil
    # before splitting actual connected builds. Never split ordinary assets.
    blocks = prefab.blocks.copy()
    soil = [i for i,s in enumerate(prefab.palette) if s.split("[")[0] in {"minecraft:grass_block","minecraft:dirt","minecraft:coarse_dirt","minecraft:podzol"}]
    blocks[np.isin(blocks, soil)] = 0
    remaining = set(map(tuple, np.argwhere(blocks != 0)))
    while remaining:
        start = min(remaining);remaining.remove(start);stack=[start];component=[start]
        while stack:
            y,z,x=stack.pop()
            for p in ((y-1,z,x),(y+1,z,x),(y,z-1,x),(y,z+1,x),(y,z,x-1),(y,z,x+1)):
                if p in remaining:remaining.remove(p);stack.append(p);component.append(p)
        if len(component)<8:continue
        points=np.array(component);lo=points.min(axis=0);hi=points.max(axis=0)+1
        if hi[0]-lo[0]<2:continue
        cropped=np.zeros(tuple(hi-lo),np.uint16)
        local=points-lo;cropped[tuple(local.T)] = blocks[tuple(points.T)]
        offset=[int(lo[2]),int(lo[0]),int(lo[1])]
        bes=[]
        for original in prefab.block_entities:
            position=[int(original[k])-offset[i] for i,k in enumerate(("x","y","z"))]
            if all(0<=v<n for v,n in zip(position,(cropped.shape[2],cropped.shape[0],cropped.shape[1]))):
                tag=copy.deepcopy(original)
                for k,v in zip(("x","y","z"),position):tag[k]=type(tag[k])(v)
                bes.append(tag)
        # Collection-wide entities cannot safely be assigned to a component.
        yield Prefab(cropped,prefab.palette,{**prefab.metadata,"collection_component":offset},bes,[])


def _eligible(asset, kind):
    h,d,w=asset.blocks.shape;short,long=sorted((w,d))
    limits={"vehicle":(5,12,5),"bus":(7,22,8),"streetcar":(5,24,7),"boat":(20,80,40),
            "dock":(30,40,20),"street_lamp":(7,7,14),"bus_stop":(7,12,8),
            "tree":(20,22,28),"shrub":(8,8,5),"garden":(40,40,12),"fountain":(16,16,10)}
    a,b,c=limits[kind]
    if short>a or long>b or h>c:return "Oversized or unsplit display collection; no destructive rescaling"
    if kind in {"tree", "street_lamp"} and h<3:return "Disconnected decorative fragment, not a complete supported build"
    if kind=="tree":
        names=[asset.palette[int(i)] for i in np.unique(asset.blocks)]
        if not any("fence" in n or "log" in n or "wood" in n for n in names):return "No recognizable tree trunk"
    return None


def import_prefabs(source: Path | str, destination: Path | None=None):
    source=Path(source).expanduser().resolve();destination=Path(destination or library_root()).resolve()
    destination.mkdir(parents=True,exist_ok=True)
    records=[];skipped=[]
    def accept(name, raw):
        kind,reason=classification(name)
        if reason:skipped.append({"file":name,"reason":reason});return
        try:
            asset=decode_prefab(raw,name)
            collection=any(s in name.lower() for s in ("bundle", "lamps.schem", "primpinetree", "cherry-trees", "thin-trees"))
            assets=list(_components(asset)) if collection else [asset]
            added=0
            for component_index,part in enumerate(assets):
                reason=_eligible(part,kind)
                if reason:continue
                identity=hashlib.sha256(raw+str(component_index).encode()).hexdigest()[:20]
                relative=f"converted/{identity}.schem";path=destination/relative;path.parent.mkdir(exist_ok=True)
                native={"origin":[0,0,0],"data_version":4189,"block_entities":part.block_entities,"entities":part.entities}
                write_world_schematic(path,part.blocks,part.palette,native,{"name":name})
                short,long=sorted(part.blocks.shape[1:])
                records.append({"id":identity,"path":relative,"kind":kind,"name":name,
                    "dimensions":[part.blocks.shape[2],part.blocks.shape[0],part.blocks.shape[1]],
                    "forward_axis":"x" if part.blocks.shape[2]>part.blocks.shape[1] else "z",
                    "species":"pine" if "pine" in name.lower() else "cherry" if "cherry" in name.lower() else "oak" if "oak" in name.lower() else "auto",
                    "source":part.metadata,"units_m_per_block":1,"license":"User-supplied local asset; redistribution rights not supplied"})
                added+=1
            if not added:skipped.append({"file":name,"reason":reason or "No independently placeable component"})
        except (ValueError,OSError,EOFError,KeyError,TypeError,IndexError,OverflowError) as exc:
            skipped.append({"file":name,"reason":str(exc)[:220]})
    if source.is_dir():
        worlds=[p.parent for p in source.rglob("level.dat")]
        for world in worlds:skipped.append({"file":str(world.relative_to(source)),"reason":"Minecraft save folder excluded (not a schematic)"})
        for path in sorted(source.rglob("*")):
            if path.is_file() and path.name.lower().endswith(EXTENSIONS) and not any(path.is_relative_to(w) for w in worlds):
                if path.stat().st_size>16*1024*1024:skipped.append({"file":path.name,"reason":"Source exceeds 16 MB"});continue
                accept(path.relative_to(source).as_posix(),path.read_bytes())
    elif zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as archive:
            if len(archive.infolist())>5000 or sum(i.file_size for i in archive.infolist())>256*1024*1024:
                raise ValueError("Prefab ZIP exceeds the 5000-entry / 256 MB limit")
            worlds=[str(PurePosixPath(i.filename).parent)+"/" for i in archive.infolist() if PurePosixPath(i.filename).name=="level.dat"]
            for world in worlds:skipped.append({"file":world,"reason":"Minecraft save folder excluded (not a schematic)"})
            for info in sorted(archive.infolist(),key=lambda i:i.filename):
                name=info.filename.replace("\\","/");parts=PurePosixPath(name)
                if info.is_dir() or not name.lower().endswith(EXTENSIONS):continue
                if parts.is_absolute() or ".." in parts.parts or ":" in name or info.file_size>16*1024*1024:
                    skipped.append({"file":name,"reason":"Unsafe or oversized archive entry"});continue
                if any(name.startswith(w) for w in worlds):continue
                accept(name,archive.read(info))
    else:
        accept(source.name,source.read_bytes())
    index={"version":1,"assets":records,"skipped":skipped,"tree_source":"Arnis embedded regional packs (automatic ecoregion/climate selection)"}
    (destination/"catalog.json").write_text(json.dumps(index,indent=2),encoding="utf8")
    return index


def load_catalog(root=None):
    root=Path(root or library_root()).resolve();path=root/"catalog.json"
    if not path.is_file():return {"version":1,"assets":[],"skipped":[]}
    data=json.loads(path.read_text(encoding="utf8"))
    if data.get("version")!=1 or len(data.get("assets",[]))>1000:raise ValueError("Invalid prefab catalog")
    for asset in data["assets"]:
        path=(root/asset["path"]).resolve()
        if not path.is_relative_to(root):raise ValueError("Prefab path must remain inside its portable library")
    return data
