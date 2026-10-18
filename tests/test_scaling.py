import json
import math
from pathlib import Path
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from forge.app import GenerationRequest, app
from forge.arnis_backend import command
from forge.geography import centered_bbox
from forge.osm_placement import projection
from forge.scaling import DEFAULT_METERS_PER_BLOCK, METERS_PER_BLOCK, arnis_dimensions, scale_metadata


def metric_bbox(width, depth):
    """Inverse spherical distance, deliberately avoiding integer-metre boundaries."""
    north = math.degrees(depth / 6_371_000)
    east = math.degrees(2 * math.asin(math.sin(width / (2 * 6_371_000)) / math.cos(math.radians(north / 2))))
    return [0, 0, east, north]


@pytest.mark.parametrize('metres,span,cli_scale', [(2, 50, 0.5), (1, 100, 1), (0.5, 200, 2)])
def test_measured_100_metre_span_scales_in_the_correct_direction(tmp_path, metres, span, cli_scale):
    bbox = metric_bbox(100.25, 50.25)
    transform = projection(bbox, metres)
    west, south, east, north = bbox
    assert transform(west, north) == (0, 0)
    assert transform(east, north)[0] == span
    assert arnis_dimensions(bbox, metres) == (span + 1, int(50 / metres) + 1)
    args = command(Path('arnis'), {'bbox': bbox, 'meters_per_block': metres}, tmp_path, tmp_path/'osm.json')
    assert float(args[args.index('--scale')+1]) == cli_scale
    assert scale_metadata(bbox, metres)['reference_distance_blocks'] == span


def test_smaller_default_and_existing_explicit_units_are_preserved(tmp_path):
    bbox = metric_bbox(100.25, 50.25)
    assert DEFAULT_METERS_PER_BLOCK == GenerationRequest(bbox=bbox).meters_per_block == 2
    for metres in METERS_PER_BLOCK:
        assert GenerationRequest(bbox=bbox, meters_per_block=metres).meters_per_block == metres
    args = command(Path('arnis'), {'bbox': bbox}, tmp_path, tmp_path/'osm.json')
    assert args[args.index('--scale')+1] == '0.5'


def test_oversized_high_detail_request_is_rejected_before_starting_a_job():
    with TestClient(app) as client:
        response = client.post('/api/generate', json={'bbox': centered_bbox(43.65, -79.38, 1000), 'meters_per_block': 0.5})
    assert response.status_code == 422
    assert '1024 blocks' in response.text


def test_fresh_install_demo_uses_the_smaller_default(tmp_path, monkeypatch):
    from forge import app as module
    monkeypatch.setattr(module, 'DATA', tmp_path)
    scene = module.demo()['scene']
    assert scene['meters_per_block'] == 2
    assert scene['blocks_per_meter'] == 0.5
    assert scene['bounds']['width'] == scene['bounds']['depth'] == 125


def test_browser_dimensions_and_fitting_match_native_units():
    if not shutil.which('node'):
        pytest.skip('Node is optional for running RealityForge')
    source = (Path(__file__).resolve().parents[1]/'web/scaling.js').read_text(encoding='utf8')
    boxes = [centered_bbox(lat, 0, width) for lat in (0, 43.65, 80) for width in (250, 1024, 5000)]
    cases = [{'bbox': bbox, 'scale': scale} for bbox in boxes for scale in METERS_PER_BLOCK]
    script = 'const mod=await import("data:text/javascript;base64,"+Buffer.from('+json.dumps(source)+').toString("base64"));\n'
    script += 'console.log(JSON.stringify({default:mod.DEFAULT_METERS_PER_BLOCK,results:'+json.dumps(cases)+'.map(c=>({dimensions:mod.blockDimensions(c.bbox,c.scale),fit:mod.fitScale(c.bbox,c.scale)}))}));'
    result = json.loads(subprocess.run(['node', '--input-type=module', '-'], input=script, text=True, capture_output=True, check=True).stdout)
    assert result['default'] == DEFAULT_METERS_PER_BLOCK
    for case, actual in zip(cases, result['results']):
        assert actual['dimensions'] == list(arnis_dimensions(case['bbox'], case['scale']))
        expected_fit = next((scale for scale in METERS_PER_BLOCK if scale >= case['scale'] and max(arnis_dimensions(case['bbox'], scale)) <= 1024), 8)
        assert actual['fit'] == expected_fit
