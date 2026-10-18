from pathlib import Path

from forge.arnis_backend import arnis_dimensions, command
from forge.arnis_osm import arnis_query, normalized_osm
from forge.geography import centered_bbox, demo_osm


def test_actual_cli_receives_lat_lon_order_and_reciprocal_scale(tmp_path):
    bbox=[-79.4,43.65,-79.39,43.66]
    args=command(Path('arnis.exe'),{'bbox':bbox,'meters_per_block':4,'terrain':True,'arnis':{'interior':True}},tmp_path,tmp_path/'osm.json')
    assert args[args.index('--bbox')+1]=='43.65,-79.4,43.66,-79.39'
    assert args[args.index('--scale')+1]=='0.25'
    assert args[args.index('--mode')+1]=='geo-terrain'
    assert '--interior=true' in args
    assert '--overture=true' in args and '--mapillary-facades=false' not in args
    assert args[args.index('--mapillary-facade-mode')+1]=='blocks'
    assert '--bedrock' not in args and '--luanti' not in args


def test_geometry_only_inputs_have_stable_referenced_nodes_and_closed_rings():
    data=demo_osm(centered_bbox(43.65,-79.38,100))
    a=normalized_osm(data);b=normalized_osm(data)
    assert a==b
    nodes={e['id'] for e in a['elements'] if e['type']=='node'}
    for e in a['elements']:
        if e['type']=='way':
            assert all(n in nodes for n in e['nodes'])
            if e['geometry'][0]==e['geometry'][-1]:assert e['nodes'][0]==e['nodes'][-1]
    assert 'nodes' not in next(e for e in data['elements'] if e['type']=='way')


def test_full_osm_query_keeps_building_parts_and_nonlegacy_features():
    query=arnis_query([-79.4,43.65,-79.39,43.66])
    for tag in ['building:part','power','railway','bridge','entrance','man_made','shop','aeroway']:
        assert f'"{tag}"' in query
    assert 'node(w.waysinbbox)' in query and 'way(r.relsinbbox)' in query


def test_geographic_dimensions_match_upstream_haversine_scaling():
    bbox=centered_bbox(43.65,-79.38,5000)
    w,d=arnis_dimensions(bbox,8)
    assert w==d==625


def test_api_and_pipeline_default_to_actual_arnis(monkeypatch,tmp_path):
    from forge.app import GenerationRequest
    from forge import arnis_backend,pipeline
    assert GenerationRequest(bbox=centered_bbox(43.65,-79.38,64)).engine=='arnis'
    calls=[]
    monkeypatch.setattr(arnis_backend,'generate_arnis',lambda *args:calls.append(args) or {'engine':'Arnis'})
    assert pipeline.generate({'bbox':centered_bbox(43.65,-79.38,64)},tmp_path,tmp_path)=={'engine':'Arnis'}
    assert len(calls)==1
