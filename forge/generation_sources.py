"""Public, credential-free source results and export attribution."""
import re


def source_summary(log,args):
    log=re.sub(r'\x1b\[[0-9;]*m','',log)
    number=lambda pattern: int(m[1]) if (m:=re.search(pattern,log)) else 0
    overture={'enabled':True,'added_buildings':number(r'Added (\d+) buildings from Overture Maps'),
        'osm_heights_enriched':number(r'Filled heights on (\d+) OSM buildings from Overture Maps'),
        'osm_priority':'Existing OSM footprints and explicit height/floor tags take priority; native source and spatial deduplication retained.'}
    release=re.search(r'Using Overture release ([\d.-]+)',log)
    overture['release']=release[1] if release else None
    overture['status']=('used' if overture['added_buildings'] or overture['osm_heights_enriched'] else
        'available' if release or 'No additional buildings from Overture Maps' in log else
        'unavailable' if re.search(r'(?i)Overture[^\n]*(?:failed|unavailable|could not)',log) else 'requested')
    configured='--mapillary-facades=true' in args
    matched=number(r'Facade textures: \d+ walls on \d+ buildings loaded, (\d+) buildings matched')
    mapillary={'enabled':configured,'mode':args[args.index('--mapillary-facade-mode')+1],
        'matched_buildings':matched,'walls_loaded':number(r'Facade textures: (\d+) walls'),
        'status':'used' if matched else 'unconfigured' if not configured else 'no_usable_imagery',
        'image_credits':[line.strip() for line in log.splitlines() if 'licensed under CC-BY-SA' in line]}
    if configured and any(term in log.lower() for term in ('mapillary facade fetch failed','mapillary facade pipeline failed','invalid oauth','invalid access token')):
        mapillary['status']='unavailable'
    return {'overture':overture,'mapillary':mapillary}


def attribution(sources):
    return [
        'Overture Maps Foundation; buildings include OpenStreetMap contributors, ODbL. https://docs.overturemaps.org/attribution/',
        'Mapillary imagery, when used: CC BY-SA 4.0; retain the image/uploader credits below. https://help.mapillary.com/hc/en-us/articles/115001770409-CC-BY-SA-license-for-open-data',
        'Imagery-derived facades are modified/reprojected into Minecraft blocks or photo panels; CC BY-SA applies to the adapted imagery.',
        *sources['mapillary']['image_credits'],
    ]
