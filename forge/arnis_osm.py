"""Complete OSM inputs for Arnis; never apply the legacy feature whitelist."""
import copy
import hashlib
import json
import time
import tempfile
from pathlib import Path

import httpx

from .geography import HEADERS, OVERPASS, bbox_dimensions, validate_bbox

QUERY_VERSION = "arnis-3.3.0-full-v1"


def arnis_query(bbox, timeout=20):
    """Selectors/recursion copied from upstream retrieve_data.rs at the pinned commit."""
    w,s,e,n=bbox
    return f'''[out:json][timeout:{timeout}][bbox:{s},{w},{n},{e}];(
    nwr["building"];nwr["building:part"];relation["type"="building"];
    nwr["highway"];nwr["landuse"]["landuse"!="salt_pond"];
    nwr["natural"]["natural"!="coastline"]["natural"!="bay"]["natural"!="strait"];
    nwr["leisure"];nwr["water"]["water"!="bay"]["water"!="ocean"]["water"!="sea"]["tidal"!="yes"];
    nwr["waterway"]["waterway"!="tidal_channel"];nwr["amenity"];nwr["tourism"];
    nwr["bridge"];nwr["railway"];nwr["roller_coaster"];nwr["barrier"];
    nwr["entrance"];nwr["door"];nwr["power"];nwr["historic"];nwr["emergency"];
    nwr["advertising"];nwr["man_made"];nwr["aeroway"];nwr["3dmr"];nwr["shop"];nwr["office"];
    way["place"]["place"!~"^(ocean|sea|bay|strait|sound|fjord)$"];way;
    )->.relsinbbox;(way(r.relsinbbox);)->.waysinbbox;
    (node(w.waysinbbox);node(w.relsinbbox);)->.nodesinbbox;
    .relsinbbox out body;.waysinbbox out body;.nodesinbbox out skel qt;'''


def _cache_path(cache, bbox):
    key=hashlib.sha256(json.dumps([QUERY_VERSION,bbox]).encode()).hexdigest()[:24]
    return cache/f'osm-{key}.json'


def _valid(data):
    if not isinstance(data,dict) or data.get('remark') or not isinstance(data.get('elements'),list):
        raise ValueError('Map service returned incomplete data')
    retrieval=data.get('osm_retrieval') or {}
    if not isinstance(retrieval,dict) or not retrieval.get('complete',True):raise ValueError('Incomplete cached area')
    if any(not isinstance(e,dict) or e.get('type') not in {'node','way','relation'} or not isinstance(e.get('id'),int) for e in data['elements']):
        raise ValueError('Invalid map elements')
    nodes={e['id'] for e in data['elements'] if e['type']=='node'}
    if any(e.get('nodes') and any(ref not in nodes for ref in e['nodes']) for e in data['elements'] if e['type']=='way'):
        raise ValueError('Map response omitted referenced street/building nodes')
    return data


def _load(path):
    try:return _valid(json.loads(path.read_text(encoding='utf8')))
    except (OSError,ValueError,TypeError,KeyError):return None


def _atomic_json(path, data):
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=path.parent,suffix='.tmp',delete=False) as stream:
        json.dump(data,stream);temporary=Path(stream.name)
    temporary.replace(path)


def _store(cache,bbox,data,source):
    data.update(query_version=QUERY_VERSION,query_bbox=bbox,downloaded_at=time.time(),
        realityforge_source='OpenStreetMap contributors (ODbL), '+source,
        osm_retrieval={'status':'live','complete':True,'warnings':[]})
    path=_cache_path(cache,bbox)
    try:
        _atomic_json(path,data)
        _atomic_json(path.with_suffix('.meta.json'),{'bbox':bbox,'query_version':QUERY_VERSION,'timestamp':data['downloaded_at']})
    except OSError:pass # A cache write failure must not discard valid downloaded data.
    return data


def _covering_cache(cache,bbox,max_age=None):
    candidates=[]
    for meta in cache.glob('osm-*.meta.json'):
        try:
            info=json.loads(meta.read_text(encoding='utf8'));b=validate_bbox(info['bbox'])
            if info['query_version']!=QUERY_VERSION:continue
            candidates.append((b,meta.with_name(meta.name.replace('.meta.json','.json')),float(info['timestamp'])))
        except (OSError,ValueError,KeyError,TypeError):continue
    # Older job outputs predate cache sidecars. Only complete, real OSM inputs
    # qualify; demo fixtures and compatibility feature subsets never qualify.
    jobs=cache.parent/'jobs'
    if jobs.is_dir():
        for report in sorted(jobs.glob('*/report.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:60]:
            try:
                info=json.loads(report.read_text(encoding='utf8'))
                if 'OpenStreetMap contributors' in info.get('source',''):
                    candidates.append((validate_bbox(info['bbox']),report.parent/'osm.json',report.stat().st_mtime))
            except (OSError,ValueError,KeyError,TypeError):continue
    for b,path,stamp in sorted(candidates,key=lambda item:(item[0][2]-item[0][0])*(item[0][3]-item[0][1])):
        if max_age is not None and time.time()-stamp>max_age:continue
        if b[0]<=bbox[0] and b[1]<=bbox[1] and b[2]>=bbox[2] and b[3]>=bbox[3]:
            data=_load(path)
            if data and data.get('query_version')==QUERY_VERSION:return data,stamp
    return None


def fetch_arnis_osm(bbox, cache: Path, progress=lambda *args:None):
    """Bounded recovery: mirrors, retries, smaller queries, cache, then terrain.

    Missing live map data is never replaced by invented streets/buildings.
    The editing API is used only for one small area, never tiled or bulk-read.
    """
    validate_bbox(bbox);cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    path=_cache_path(cache,bbox);cached=_load(path)
    if cached and time.time()-path.stat().st_mtime<86400:
        cached['osm_retrieval']={'status':'cache','complete':True,'warnings':[]}
        progress(12,'geography','Using saved map data for this area');return cached
    cover=_covering_cache(cache,bbox,86400)
    if cover:
        data,_=cover;data['osm_retrieval']={'status':'covering_cache','complete':True,'warnings':[]}
        progress(12,'geography','Using saved map data covering this area');return data
    deadline=time.monotonic()+90;errors=[];can_tile=False
    def request(client,method,url,**kwargs):
        remaining=deadline-time.monotonic()
        if remaining<=0:raise httpx.TimeoutException('Map recovery time budget reached')
        with client.stream(method,url,timeout=min(25,remaining),**kwargs) as response:
            response.raise_for_status();raw=bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw)>96*1024*1024:raise ValueError('Map response exceeds 96 MB')
                if time.monotonic()>deadline:raise httpx.TimeoutException('Map recovery time budget reached')
        return _valid(json.loads(raw))
    with httpx.Client(headers=HEADERS,timeout=25,follow_redirects=False) as client:
        for i,endpoint in enumerate(OVERPASS):
            progress(9+i*2,'geography',f'Requesting map service {i+1}/{len(OVERPASS)}; backups are automatic')
            try:return _store(cache,bbox,request(client,'POST',endpoint,data={'data':arnis_query(bbox)}),'full map query')
            except (httpx.HTTPError,ValueError) as exc:
                errors.append(type(exc).__name__)
                can_tile|=isinstance(exc,(httpx.HTTPStatusError,httpx.ReadTimeout,ValueError))
        cover=(cached,path.stat().st_mtime) if cached else _covering_cache(cache,bbox)
        if cover:
            data,stamp=cover;age=max(1,round((time.time()-stamp)/86400))
            warning=f'Map services unavailable; using saved map data approximately {age} day(s) old.'
            data['osm_retrieval']={'status':'stale_cache','complete':True,'age_days':age,'warnings':[warning]}
            progress(17,'geography',warning);return data
        # Timeout/overload: four smaller full queries can succeed where one
        # dense query fails. Keep every tile's complete node references.
        if can_tile and time.monotonic()<deadline-5 and max(bbox_dimensions(bbox))>251:
            w,s,e,n=bbox;mx=(w+e)/2;my=(s+n)/2
            tiles=[[w,s,mx,my],[mx,s,e,my],[w,my,mx,n],[mx,my,e,n]];parts=[]
            for i,tile in enumerate(tiles):
                for endpoint in OVERPASS:
                    if time.monotonic()>=deadline-1:break
                    progress(12+i,'geography',f'Recovering smaller map tile {i+1}/4')
                    try:
                        data=request(client,'POST',endpoint,data={'data':arnis_query(tile,10)})
                        parts.append(_store(cache,tile,data,'full smaller-area query'));break
                    except (httpx.HTTPError,ValueError) as exc:errors.append(type(exc).__name__)
            if parts:
                merged={}
                for data in parts:
                    for element in data['elements']:merged[element['type'],element['id']]=element
                data={'elements':list(merged.values())}
                if len(parts)==4:return _store(cache,bbox,data,'four complete map tiles')
                warning=f'Only {len(parts)}/4 map tiles were available; unverified areas contain terrain without mapped buildings or roads.'
                data.update(query_version=QUERY_VERSION,realityforge_source='Partial OpenStreetMap data; unavailable areas use terrain only',
                    osm_retrieval={'status':'partial','complete':False,'tiles_available':len(parts),'warnings':[warning]})
                progress(18,'geography',warning);return data
        for i,endpoint in enumerate(OVERPASS):
            if time.monotonic()>=deadline-1:break
            progress(16,'geography',f'Retrying map service {i+1}; generation will continue if unavailable')
            try:return _store(cache,bbox,request(client,'POST',endpoint,data={'data':arnis_query(bbox)}),'retried full map query')
            except (httpx.HTTPError,ValueError) as exc:errors.append(type(exc).__name__)
        if max(bbox_dimensions(bbox))<=251 and time.monotonic()<deadline-1:
            progress(17,'geography','Trying the small-area map backup')
            try:
                data=request(client,'GET','https://api.openstreetmap.org/api/0.6/map.json',params={'bbox':','.join(map(str,bbox))})
                return _store(cache,bbox,data,'unfiltered small-area API backup')
            except (httpx.HTTPError,ValueError) as exc:errors.append(type(exc).__name__)
    warning='Map services are unreachable and no saved data covers this area. Generating terrain only; real streets and buildings are unavailable. Retry later to include them.'
    progress(18,'geography',warning)
    return {'elements':[],'realityforge_source':'Terrain-only fallback; no OpenStreetMap data available',
        'osm_retrieval':{'status':'unavailable','complete':False,'warnings':[warning],'attempt_errors':errors}}


def normalized_osm(data):
    """Convert geometry-only fixtures/Overpass geometries into real node references.

    Arnis's parser reads nodes, not inline way geometry. Existing real IDs and
    tags are retained; stable synthetic IDs are used only where references lack.
    """
    result=copy.deepcopy(data)
    elements={(e['type'],e['id']):e for e in result.get('elements',[])}
    coords={(float(e['lon']),float(e['lat'])):e['id'] for e in elements.values() if e['type']=='node' and 'lat' in e}
    def node(point):
        key=(float(point['lon']),float(point['lat']))
        if key not in coords:
            identifier=(1<<60)+int.from_bytes(hashlib.sha256(repr(key).encode()).digest()[:7],'big')
            while ('node',identifier) in elements:identifier+=1
            coords[key]=identifier;elements['node',identifier]={'type':'node','id':identifier,'lon':key[0],'lat':key[1]}
        return coords[key]
    for element in list(elements.values()):
        if element['type']=='relation':
            for member in element.get('members',[]):
                if member['type']=='way' and member.get('geometry') and ('way',member['ref']) not in elements:
                    elements['way',member['ref']]={'type':'way','id':member['ref'],'nodes':[node(p) for p in member['geometry'] if p and 'lat' in p]}
        if element['type']=='way' and element.get('geometry'):
            if not element.get('nodes') or any(('node',n) not in elements for n in element['nodes']):
                element['nodes']=[node(p) for p in element['geometry'] if p and 'lat' in p]
    result['elements']=list(elements.values())
    return result
