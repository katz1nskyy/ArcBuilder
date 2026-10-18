"""Complete OSM inputs for Arnis; never apply the legacy feature whitelist."""
import copy
import hashlib
import json
import time
from pathlib import Path

import httpx

from .geography import HEADERS, OVERPASS, bbox_dimensions, validate_bbox

QUERY_VERSION = "arnis-3.3.0-full-v1"


def arnis_query(bbox):
    """Selectors/recursion copied from upstream retrieve_data.rs at the pinned commit."""
    w,s,e,n=bbox
    return f'''[out:json][timeout:60][bbox:{s},{w},{n},{e}];(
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


def fetch_arnis_osm(bbox, cache: Path):
    validate_bbox(bbox);cache.mkdir(parents=True,exist_ok=True)
    key=hashlib.sha256(json.dumps([QUERY_VERSION,bbox]).encode()).hexdigest()[:24]
    path=cache/f'osm-{key}.json'
    if path.is_file() and time.time()-path.stat().st_mtime<86400:
        return json.loads(path.read_text(encoding='utf8'))
    errors=[]
    with httpx.Client(headers=HEADERS,timeout=75,follow_redirects=False) as client:
        for endpoint in OVERPASS:
            try:
                with client.stream('POST',endpoint,data={'data':arnis_query(bbox)}) as response:
                    response.raise_for_status();raw=bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw)>96*1024*1024:raise ValueError('OSM response exceeds96MB')
                data=json.loads(raw)
                if data.get('remark') or not isinstance(data.get('elements'),list):raise ValueError('OSM response incomplete')
                data.update(query_version=QUERY_VERSION,realityforge_source='OpenStreetMap contributors (ODbL), full Arnis query / Overpass')
                path.write_text(json.dumps(data),encoding='utf8');return data
            except (httpx.HTTPError,ValueError) as exc:errors.append(type(exc).__name__)
        if max(bbox_dimensions(bbox))<=251:
            w,s,e,n=bbox
            try:
                response=client.get('https://api.openstreetmap.org/api/0.6/map.json',params={'bbox':f'{w},{s},{e},{n}'})
                response.raise_for_status();data=response.json()
                if not isinstance(data.get('elements'),list):raise ValueError('OSM response incomplete')
                data.update(query_version=QUERY_VERSION,realityforge_source='OpenStreetMap contributors (ODbL), unfiltered small-area OSM API fallback')
                path.write_text(json.dumps(data),encoding='utf8');return data
            except (httpx.HTTPError,ValueError) as exc:errors.append(type(exc).__name__)
    raise RuntimeError('Full OSM data unavailable for Arnis ('+', '.join(errors)+'). Try again or use the synthetic demo.')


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
