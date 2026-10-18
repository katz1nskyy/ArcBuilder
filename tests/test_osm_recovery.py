import copy
import json
import os

import httpx

from forge import arnis_osm as osm
from forge.geography import centered_bbox


DATA={'elements':[{'type':'node','id':1,'lat':43.65,'lon':-79.38},
    {'type':'node','id':2,'lat':43.651,'lon':-79.381},
    {'type':'way','id':3,'nodes':[1,2],'tags':{'highway':'residential'}}]}


def transport(monkeypatch,handler):
    client=httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(osm.httpx,'Client',lambda **kwargs:client)


def test_busy_mirror_recovers_on_backup_and_caches_complete_nodes(tmp_path,monkeypatch):
    calls=[]
    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(429 if len(calls)==1 else 200,json=copy.deepcopy(DATA))
    transport(monkeypatch,handler)
    bbox=centered_bbox(43.65,-79.38,250)
    result=osm.fetch_arnis_osm(bbox,tmp_path)
    assert len(calls)==2 and calls[0]!=calls[1]
    assert result['osm_retrieval']['complete'] and result['elements']==DATA['elements']
    assert osm.fetch_arnis_osm(bbox,tmp_path)['osm_retrieval']['status']=='cache'
    assert len(calls)==2


def test_offline_uses_stale_real_data_without_losing_buildings(tmp_path,monkeypatch):
    bbox=centered_bbox(43.65,-79.38,250)
    path=osm._cache_path(tmp_path,bbox)
    path.write_text(json.dumps(DATA),encoding='utf8');os.utime(path,(1,1))
    def handler(request):raise httpx.ConnectError('Offline',request=request)
    transport(monkeypatch,handler)
    result=osm.fetch_arnis_osm(bbox,tmp_path)
    assert result['osm_retrieval']['status']=='stale_cache'
    assert result['elements']==DATA['elements'] and result['osm_retrieval']['warnings']


def test_covering_cache_works_for_new_pin_inside_saved_area(tmp_path,monkeypatch):
    osm._store(tmp_path,centered_bbox(43.65,-79.38,500),copy.deepcopy(DATA),'full map query')
    def handler(request):raise AssertionError('Saved covering area should avoid a network request')
    transport(monkeypatch,handler)
    result=osm.fetch_arnis_osm(centered_bbox(43.65,-79.38,250),tmp_path)
    assert result['osm_retrieval']['status']=='covering_cache' and result['elements']==DATA['elements']


def test_corrupt_cache_and_total_outage_produce_labelled_terrain_not_fake_streets(tmp_path,monkeypatch):
    bbox=centered_bbox(43.65,-79.38,250);path=osm._cache_path(tmp_path,bbox);path.write_text('{broken')
    calls=[]
    def handler(request):
        calls.append(request)
        raise httpx.ConnectError('Offline',request=request)
    transport(monkeypatch,handler)
    result=osm.fetch_arnis_osm(bbox,tmp_path)
    assert result['elements']==[] and result['osm_retrieval']['status']=='unavailable'
    assert result['osm_retrieval']['warnings'] and not result['osm_retrieval']['complete']
    assert len(calls)==5 # Two mirrors, one retry each, one small-area API call.
    assert path.read_text()=='{broken' # Fallback never poisons the real-data cache.


def test_dense_query_recovers_using_four_complete_tiles_with_deduplicated_ids(tmp_path,monkeypatch):
    count=0
    def handler(request):
        nonlocal count
        count+=1
        return httpx.Response(504 if count<=2 else 200,json=copy.deepcopy(DATA))
    transport(monkeypatch,handler)
    bbox=centered_bbox(43.65,-79.38,1000)
    result=osm.fetch_arnis_osm(bbox,tmp_path)
    assert result['osm_retrieval']['complete'] and result['elements']==DATA['elements']
    assert count==6 and osm._load(osm._cache_path(tmp_path,bbox))


def test_partial_tiles_remain_explicit_and_are_never_cached_as_complete(tmp_path,monkeypatch):
    count=0
    def handler(request):
        nonlocal count
        count+=1
        return httpx.Response(200,json=copy.deepcopy(DATA)) if count==3 else httpx.Response(504)
    transport(monkeypatch,handler)
    bbox=centered_bbox(43.65,-79.38,1000)
    result=osm.fetch_arnis_osm(bbox,tmp_path)
    assert result['osm_retrieval']['status']=='partial' and result['osm_retrieval']['tiles_available']==1
    assert result['osm_retrieval']['warnings'] and not osm._cache_path(tmp_path,bbox).exists()


def test_incomplete_way_references_are_retried_instead_of_becoming_broken_roads(tmp_path,monkeypatch):
    count=0
    def handler(request):
        nonlocal count
        count+=1
        return httpx.Response(200,json={'elements':DATA['elements'][1:] if count==1 else DATA['elements']})
    transport(monkeypatch,handler)
    result=osm.fetch_arnis_osm(centered_bbox(43.65,-79.38,250),tmp_path)
    assert count==2 and result['elements']==DATA['elements']
