"""Run the unmodified Arnis Rust generator behind RealityForge's application."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import nbtlib
import numpy as np
from PIL import Image, ImageColor

from .anvil_reader import read_java_volume, write_world_schematic
from .arnis_osm import fetch_arnis_osm, normalized_osm
from .arnis_runtime import ROOT, runtime_binary, runtime_provenance
from .geography import demo_osm, validate_bbox
from .scene import build_scene
from .block_mesh import export_block_mesh
from .block_mesh import block_color
from .anvil_patch import patch_java_volume, promotional_frame, remove_promotions
from .osm_placement import PlacementMap, apply_prefabs, osm_features, preserve_building_gaps
from .scaling import DEFAULT_METERS_PER_BLOCK, arnis_dimensions, scale_metadata, validate_scale
from .terrain_integrity import audit_terrain, repair_terrain
from .world_population import add_pedestrians
from .backend_config import arnis_environment, redact_engine_output, guard_secret_artifacts
from .generation_sources import source_summary, attribution


def command(binary, request, output, osm_path, mapillary_enabled=None):
    w,s,e,n=request['bbox'];options=request.get('arnis',{}) or {}
    mode=options.get('facade_mode','blocks')
    if mode not in {'blocks','photos'}:raise ValueError('Unsupported facade mode')
    if mapillary_enabled is None:mapillary_enabled=bool(arnis_environment().get('MAPILLARY_TOKEN'))
    args=[str(binary),'--file',str(osm_path.resolve()),'--bbox',f'{s},{w},{n},{e}',
          '--output-dir',str(output.resolve()),'--scale',str(1/float(request.get('meters_per_block',DEFAULT_METERS_PER_BLOCK))),
          '--mode','geo-terrain' if request.get('terrain') else 'geo-only',
          '--overture=true','--overture-source','auto','--mapillary-facade-mode',mode,'--map-preview',
          '--map-item=false','--fillground','--signage','full',
          '--interior='+str(bool(options.get('interior',False))).lower()]
    # Without credentials, omit the explicit switch: Arnis auto-disables imagery
    # rather than rejecting the job. Never put the credential in argv.
    if mapillary_enabled:args+=['--mapillary-facades=true']
    if options.get('ground_level') is not None:args+=['--ground-level',str(options['ground_level'])]
    if options.get('max_tree_size'):args+=['--max-tree-size',options['max_tree_size']]
    if request.get('source')=='demo':
        args+=['--canopy-height=false']
    return args


def run_generator(request, output, osm, progress):
    binary=runtime_binary(progress)
    osm_path=output/'osm.json';osm_path.write_text(json.dumps(normalized_osm(osm)),encoding='utf8')
    worlds=output/'arnis-output';worlds.mkdir(exist_ok=True)
    env=arnis_environment();token=env.get('MAPILLARY_TOKEN','')
    args=command(binary,request,worlds,osm_path,mapillary_enabled=bool(token))
    progress(20,'model','Generating OSM + Overture buildings; '+('matching Mapillary imagery' if token else 'Mapillary unavailable until configured locally'))
    start=time.monotonic();last=20
    with (output/'arnis.log').open('w',encoding='utf8') as log:
        with subprocess.Popen(args,cwd=output,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
            text=True,encoding='utf8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as process:
            watchdog=threading.Timer(3600,process.kill);watchdog.daemon=True;watchdog.start()
            try:
                for line in process.stdout:
                    line=redact_engine_output(line,token)
                    log.write(line);log.flush()
                    clean=re.sub(r'\x1b\[[0-9;]*m','',line).strip()
                    if match:=re.search(r'\[([1-7])/7\]',clean):
                        last=max(last,20+int(match[1])*7)
                        progress(last,'world' if int(match[1])>=6 else 'model',clean[:180])
            finally:watchdog.cancel()
            if time.monotonic()-start>=3600:raise RuntimeError('Arnis exceeded the one-hour generation limit; reduce the selected area.')
            if process.wait()!=0:
                raise RuntimeError('Arnis generation failed; see the local job arnis.log for details. No simplified substitute was generated.')
    candidates=list(worlds.glob('*/level.dat'))
    if len(candidates)!=1:raise RuntimeError('Arnis did not produce exactly one Java world')
    source=candidates[0].parent;world=output/'RealityForge'
    if world.exists():raise ValueError('Output world already exists; choose a fresh output directory')
    # Both paths are resolved under this fresh job; never move an existing save.
    root=output.resolve()
    if not source.resolve().is_relative_to(root) or not world.resolve().is_relative_to(root):raise ValueError('Invalid generated world path')
    guard_secret_artifacts(source,token)
    source.rename(world)
    level_path=world/'level.dat';level=nbtlib.load(level_path)
    level['Data']['LevelName']=nbtlib.String(request.get('name','RealityForge'))
    level.save(level_path)
    return world,runtime_provenance(binary),args[1:]


def generate_arnis(request, output: Path, cache: Path, progress=lambda *args:None):
    request={'meters_per_block':DEFAULT_METERS_PER_BLOCK,**request}
    validate_scale(request['bbox'],request['meters_per_block'])
    start=time.perf_counter();output=Path(output).resolve();output.mkdir(parents=True,exist_ok=True)
    bbox=validate_bbox(request['bbox']);demo=request.get('source')=='demo'
    progress(8,'geography','Loading complete OSM tags, building parts, relations and referenced nodes')
    osm=request.get('osm_data') or (demo_osm(bbox) if demo else fetch_arnis_osm(bbox,cache,progress))
    osm.setdefault('realityforge_source','Provided complete OSM fixture')
    world,engine,args=run_generator(request,output,osm,progress)
    engine_log=(output/'arnis.log').read_text(encoding='utf8')
    sources=source_summary(engine_log,args);source_credits=attribution(sources)
    progress(73,'schematic','Reading exact Arnis blocks and block states from Java regions')
    width,depth=arnis_dimensions(bbox,request.get('meters_per_block',1))
    metadata_path=world/'metadata.json'
    frame=json.loads(metadata_path.read_text()) if metadata_path.is_file() else {}
    x0,z0=frame.get('minMcX',0),frame.get('minMcZ',0)
    width,depth=frame.get('maxMcX',width-1)-x0+1,frame.get('maxMcZ',depth-1)-z0+1
    blocks,palette,native=read_java_volume(world,(x0,z0,x0+width,z0+depth))
    before_frequencies=np.bincount(blocks.ravel(),minlength=len(palette))
    native_baseline={'non_air_blocks':sum(int(before_frequencies[i]) for i,state in enumerate(palette) if state.split('[')[0] not in {'minecraft:air','minecraft:cave_air','minecraft:void_air'}),
        'used_block_states':int(np.count_nonzero(before_frequencies)),'custom_prefabs':0,
        'spawn_promotional_frames':sum(promotional_frame(tag) for tag in native.get('entities',[]))}
    changed_columns=np.zeros((depth,width),dtype=bool)
    promotions=remove_promotions(world,blocks,palette,native,changed_columns)
    layers=PlacementMap(osm_features(osm,bbox,request.get('meters_per_block',1)),request.get('meters_per_block',1))
    spacing=preserve_building_gaps(blocks,palette,layers,changed_columns)
    blocks,terrain_integrity=repair_terrain(blocks,palette,layers,changed_columns)
    progress(75,'model','Placing compatible local prefabs on mapped surfaces; preserving native regional trees')
    blocks,prefabs,block_entities,entities=apply_prefabs(blocks,palette,native,layers,bbox,changed_columns,request.get('prefabs',True))
    people,pedestrian_entities,population=add_pedestrians(blocks,palette,native,layers,bbox,prefabs)
    entities+=pedestrian_entities
    patched=patch_java_volume(world,blocks,palette,native,changed_columns,added_block_entities=block_entities,
                             added_entities=entities,remove_entity=promotional_frame)
    del blocks,palette,native
    # Exports and browser mesh always read the final world, including the layer.
    blocks,palette,native=read_java_volume(world,(x0,z0,x0+width,z0+depth))
    terrain_integrity['java_readback']=audit_terrain(blocks,palette)
    if terrain_integrity['java_readback']['missing_surface_columns']:
        raise RuntimeError('Final Java world has incomplete terrain. Export was stopped.')
    scale_info=scale_metadata(bbox,request['meters_per_block'])
    counts=write_world_schematic(output/'realityforge.schem',blocks,palette,native,{'name':request.get('name','RealityForge'),'engine':engine,'bbox':bbox,'scale':scale_info,'data_sources':sources,'attribution':source_credits})
    scene=build_scene(osm,bbox,request.get('meters_per_block',1),request.get('photos',[]),annotations=request.get('annotations',[]),enrich=False)
    scene.update(name=request.get('name','RealityForge'),source='demo' if demo else 'live',engine=engine,
        data_attribution=osm['realityforge_source'],native_origin=native['origin'],
        bounds={'width':width,'depth':depth,'height':int(blocks.shape[0])},target_version=native['version'],
        scale=scale_info,blocks_per_meter=scale_info['blocks_per_meter'])
    scene['semantic_stats']=dict(scene['stats'])
    scene['annotations']=request.get('annotations',[])
    scene['photo_selections']=request.get('photos',[])
    scene['prefabs']=prefabs
    scene['building_spacing']=spacing
    scene['terrain_integrity']=terrain_integrity
    scene['population']=population
    scene['map_data_status']=osm.get('osm_retrieval',{'status':'provided','complete':True,'warnings':[]})
    scene['data_sources']=sources
    scene['objects'].extend(people)
    for entry in prefabs['placements']:
        x,y,z=entry['position'];pw,ph,pd=entry['dimensions']
        scene['objects'].append({**entry,'center':[x+pw/2,z+pd/2],'base_y':y,'height':ph,
            'geometry':{'type':'Point','coordinates':[x+pw/2,z+pd/2]},'materials':{},'rendered_in_native_mesh':True})
    scene['limitations']=["Arnis is the primary generator. RealityForge applies conservative gap corrections and an OSM-guided prefab layer; the browser and schematic read the final Java world.",
        "Photo and annotation controls/data remain available. Their Python styling is preserved in the compatibility scene, not painted over the Arnis world; select the Python compatibility backend to apply those edits.",
        "Arnis 3.3.0 is pinned to the official release; later main-branch changes are not included.",
        "Native Overture augmentation is enabled. Mapillary runs when configured locally; absent or unsuitable imagery retains procedural facades. Explicit OSM material/colour tags retain upstream priority.",
        "Schematic exports preserve selected-area block states and entity NBT. Native world biomes, lighting, scheduled ticks, maps, resource packs and datapacks remain in the Java-world export.",
        "Minecraft client loading has not been verified."]
    scene['limitations'].append('Prefab placements are semantic estimates, not evidence that a specific vehicle or decoration existed there. Original car dimensions and details are retained at every supported scale; unsuitable assets are skipped.')
    scene['limitations'].append('Cars use the original local schematics without resizing or arbitrary-angle voxel rotation. Blocks, states and decorative NBT are retained. Complete stock Arnis cars are removed by fingerprints in mapped parking; other native props stay enabled. Only roads within 20 degrees of a quarter-turn and wide enough for the original car can accept it. Other detailed prefabs require 1 m/block.')
    scene['limitations'].append('Pedestrians are sparse decorative armour stands with dyed outfits, not skinned Steve/Alex NPCs. Small stands are used at reduced world scale; the preview approximates their armour and poses.')
    scene['limitations'].extend(scene['map_data_status'].get('warnings',[]))
    if sources['mapillary']['status']!='used':
        scene['limitations'].append('Mapillary: '+sources['mapillary']['status'].replace('_',' ')+'. Procedural building facades retained.')
    if sources['mapillary']['mode']=='photos':
        scene['limitations'].append('Photo panels need the resource pack in the Java-world ZIP; a standalone .schem cannot bundle that pack. The browser approximates photo panels. Choose block facades for self-contained schematic materials.')
    if request['meters_per_block']>1:
        scene['limitations'].append('At 2–3 m/block narrow alleys, windows and doors cannot retain metre-scale detail. Sub-block gaps are reported, not artificially widened.')
    scene['objects_enabled']=1/float(request.get('meters_per_block',1))>=.3
    if not scene['objects_enabled']:
        scene['limitations'].append('Upstream Arnis skips OSM objects below 0.3 blocks/metre: 4 and 8 m/block produce terrain/land cover only. Use 1 or 2 m/block for buildings and roads.')
    if demo:scene['limitations'].append('Synthetic demonstration geometry; not a reconstruction of the selected coordinates. Arnis may use geographic land cover at the anchor location.')
    frequencies=np.bincount(blocks.ravel(),minlength=len(palette))
    state_counts={state:int(frequencies[i]) for i,state in enumerate(palette) if frequencies[i]}
    non_air=sum(count for state,count in state_counts.items() if state.split('[')[0] not in {'minecraft:air','minecraft:cave_air','minecraft:void_air'})
    categories={key:sum(v for k,v in state_counts.items() if key in k.split('[')[0]) for key in ('stairs','slab','wall','fence','pane','water','leaves')}
    # Semantic counts are an index, not measurements of Arnis-generated traffic.
    vehicles=sum(prefabs['by_kind'].get(k,0) for k in ('vehicle','bus','streetcar'))
    scene['stats'].update(non_air_blocks=non_air,palette_size=len(state_counts),architectural_blocks=categories,
        objects=len(scene['objects']),custom_trees=prefabs['by_kind'].get('tree',0),
        person=len(people),pedestrians=len(people),vehicle=vehicles,vehicles=vehicles,prefabs_placed=prefabs['placed'],
        vehicle_count_method='Custom additions only; native Arnis vehicles are not counted',photo_dressed_buildings=0,photos_used=0,
        mapillary_facade_buildings=sources['mapillary']['matched_buildings'],overture_added_buildings=sources['overture']['added_buildings'],
        tree_count_method='OSM point trees; Arnis may generate additional vegetation')
    if not scene['objects_enabled']:scene['stats'].update(building=0,road=0)
    progress(80,'preview','Building the complete 3D preview and model export')
    mesh=export_block_mesh(blocks,palette,output,entities=native.get('entities',[]),origin=native['origin'])
    scene['render_mesh']={'file':'world-mesh.bin','format':mesh['format'],'triangles':mesh['triangles'],'limited':mesh['preview_limited']}
    scene['limitations'].append('Browser/OBJ previews read the final blocks and item-frame positions. Materials, special models and framed artwork use flat-colour approximations; resource-pack textures and other entity artwork remain in the native world.')
    if mesh['preview_limited']:scene['limitations'].append('Browser mesh is limited to two million triangles; full OBJ and Minecraft exports retain all generated blocks.')
    engine_log=(output/'arnis.log').read_text(encoding='utf8')
    realm=re.search(r'Region tree pack loaded: realm (\S+) - (\d+) regional trees \((\d+) communities\)',engine_log)
    ecoregion=re.search(r'ecoregion: (.+)',engine_log)
    scene['tree_packs']={'source':'Arnis embedded regional packs by paleozoey','automatic':True,
        'realm':realm[1] if realm else None,'regional_variants':int(realm[2]) if realm else None,
        'communities':int(realm[3]) if realm else None,'ecoregion':ecoregion[1].strip() if ecoregion else None}
    elevation_failed='Elevation unavailable' in engine_log or 'Terrain fetch failed' in engine_log
    scene['terrain_status']={'requested':bool(request.get('terrain')),'elevation_fallback':elevation_failed,
        'source':'Mapterhorn' if 'Using Mapterhorn' in engine_log else 'AWS Terrain Tiles' if 'AWS' in engine_log else 'flat' if not request.get('terrain') or elevation_failed else 'Arnis elevation provider'}
    for line in engine_log.splitlines():
        if any(term in line.lower() for term in ('warning:','unavailable','fetch failed','fallback','compressed to fit')):
            scene['limitations'].append('Arnis: '+line[:240])
    # Regenerate the map from final blocks so prefabs/gap corrections appear.
    occupied=np.array([s.split('[')[0] not in {'minecraft:air','minecraft:cave_air','minecraft:void_air'} for s in palette])[blocks]
    top=blocks.shape[0]-1-np.argmax(occupied[::-1],axis=0)
    colors=np.array([ImageColor.getrgb(block_color(s.removeprefix('minecraft:').split('[')[0])) for s in palette],np.uint8)
    zz,xx=np.indices(top.shape);rgb=colors[blocks[top,zz,xx]]
    rgb[~occupied.any(axis=0)]=[24,32,35]
    Image.fromarray(rgb).save(output/'map-preview.png');scene['map_preview']='map-preview.png'
    shutil.copy2(output/'map-preview.png',world/'map-preview.png')
    if (world/'arnis_world_map.png').is_file():(world/'arnis_world_map.png').unlink()
    (output/'scene.json').write_text(json.dumps(scene,indent=2),encoding='utf8')
    report={'name':scene['name'],'edition':'Minecraft Java','target_version':native['version'],'data_version':native['data_version'],
        'engine':engine,'pipeline':'complete OSM -> actual Arnis Rust engine -> OSM-guided prefab/gap layer -> final Java Anvil -> exact-state Sponge schematic and preview',
        'bbox':bbox,'meters_per_block':request['meters_per_block'],'blocks_per_meter':scale_info['blocks_per_meter'],'scale':scale_info,'source':scene['data_attribution'],
        'bounds':scene['bounds'],'map_data_status':scene['map_data_status'],'data_sources':sources,'terrain':scene['terrain_status'],'statistics':scene['stats'],'schematic_entities':counts,'block_state_counts':state_counts,
        'prefabs':prefabs,'population':population,'tree_packs':scene['tree_packs'],'building_spacing':spacing,'terrain_integrity':terrain_integrity,'world_patch':patched,'promotion_cleanup':promotions,
        'before_after':{'native_before_layer':native_baseline,'final_after_layer':{'non_air_blocks':non_air,'used_block_states':len(state_counts),
            'custom_prefabs':prefabs['placed'],'spawn_promotional_frames':sum(promotional_frame(tag) for tag in native.get('entities',[]))}},
        'limitations':scene['limitations'],'elapsed_seconds':round(time.perf_counter()-start,2),
        'attribution':['Arnis ©2022–2026 Louis Erbkamm and contributors, Apache-2.0. '+engine['repository'],
            'OpenStreetMap contributors, ODbL: https://www.openstreetmap.org/copyright',
            'Regional schematic trees by paleozoey: https://www.planetminecraft.com/member/paleozoey/',
            'Custom prefabs are user-supplied local assets. Their source authors are recorded in data/prefabs/catalog.json; redistribution rights were not supplied.',
            'Upstream Arnis third-party data and artwork credits are included in ARNIS_CREDITS.html.'],
        'import':f"Unzip RealityForge-world.zip and copy the RealityForge folder into Minecraft Java saves. Open in Java {native['version']} or a compatible newer release."}
    report['attribution'].extend(source_credits)
    (world/'SOURCE_ATTRIBUTION.txt').write_text('\n'.join(source_credits),encoding='utf8')
    text=json.dumps(report,indent=2);(output/'report.json').write_text(text,encoding='utf8')
    (world/'REALITYFORGE_REPORT.json').write_text(text,encoding='utf8')
    (world/'README.txt').write_text(report['import']+'\n\n'+'\n'.join(report['limitations']),encoding='utf8')
    upstream=ROOT/'third_party/arnis-notices'
    for filename in ('LICENSE','NOTICE'):
        if (upstream/filename).exists():shutil.copy2(upstream/filename,world/f'ARNIS_{filename}')
    credits=upstream/'CREDITS.html'
    if credits.exists():shutil.copy2(credits,world/'ARNIS_CREDITS.html')
    (world/'PREFAB_CREDITS.json').write_text(json.dumps(prefabs['credits'],indent=2),encoding='utf8')
    guard_secret_artifacts(output,arnis_environment().get('MAPILLARY_TOKEN',''))
    progress(94,'package','Packaging the actual Arnis Java world and exact-state schematic')
    shutil.make_archive(str(output/'RealityForge-world'),'zip',root_dir=output,base_dir='RealityForge')
    return {'scene':scene,'stats':scene['stats'],'report':report}
