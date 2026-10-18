import gzip
import json
import zipfile
from pathlib import Path
from urllib.parse import quote

import nbtlib as n
import pytest

from forge import arnis_backend
from forge.backend_config import arnis_environment, guard_secret_artifacts, redact_engine_output, PLACEHOLDER
from forge.generation_sources import source_summary, attribution

DUMMY='MLY|test-only-secret-not-a-real-credential-0123456789'


def test_dotenv_is_local_literal_and_process_environment_wins(tmp_path,monkeypatch):
    monkeypatch.delenv('MAPILLARY_TOKEN',raising=False)
    local=tmp_path/'.env';local.write_text(f'export MAPILLARY_TOKEN="{DUMMY}"\nUNRELATED=do-not-load\n')
    assert arnis_environment(local)['MAPILLARY_TOKEN']==DUMMY
    assert 'MAPILLARY_TOKEN' not in __import__('os').environ
    assert 'UNRELATED' not in arnis_environment(local)
    monkeypatch.setenv('MAPILLARY_TOKEN','environment-wins')
    assert arnis_environment(local)['MAPILLARY_TOKEN']=='environment-wins'
    monkeypatch.delenv('MAPILLARY_TOKEN')
    local.write_text('MAPILLARY_TOKEN=${NOT_INTERPOLATED}')
    assert arnis_environment(local)['MAPILLARY_TOKEN']=='${NOT_INTERPOLATED}'
    for text in ('',f'MAPILLARY_TOKEN={PLACEHOLDER}','MAPILLARY_TOKEN='):
        local.write_text(text);assert 'MAPILLARY_TOKEN' not in arnis_environment(local)


def test_native_environment_receives_secret_but_logs_arguments_and_progress_do_not(tmp_path,monkeypatch):
    monkeypatch.setenv('MAPILLARY_TOKEN',DUMMY)
    captured={};messages=[]
    class Process:
        def __init__(self,args,**kwargs):
            captured.update(args=args,env=kwargs['env'])
            output=Path(args[args.index('--output-dir')+1])/'Native world';output.mkdir()
            n.File({'Data':n.Compound({'LevelName':n.String('Native')})},gzipped=True).save(output/'level.dat')
            self.stdout=[f'[1/7] sample {DUMMY}\n',f'https://example.test/?access_token={quote(DUMMY,safe="")}\n']
        def __enter__(self):return self
        def __exit__(self,*args):return False
        def wait(self):return 0
        def kill(self):pass
    monkeypatch.setattr(arnis_backend,'runtime_binary',lambda p:tmp_path/'arnis.exe')
    monkeypatch.setattr(arnis_backend,'runtime_provenance',lambda p:{'test':True})
    monkeypatch.setattr(arnis_backend.subprocess,'Popen',Process)
    world,engine,args=arnis_backend.run_generator({'bbox':[0,0,.001,.001]},tmp_path,{'elements':[]},lambda *m:messages.append(m))
    assert captured['env']['MAPILLARY_TOKEN']==DUMMY
    assert '--overture=true' in args and '--mapillary-facades=true' in args
    assert DUMMY not in json.dumps(args)+repr(messages)+(tmp_path/'arnis.log').read_text()
    assert quote(DUMMY,safe='') not in (tmp_path/'arnis.log').read_text()
    assert not any(arg.startswith('--mapillary-token') for arg in args)
    guard_secret_artifacts(world,DUMMY)


@pytest.mark.parametrize('mode',['blocks','photos'])
def test_both_facade_modes_enable_sources_without_browser_credentials(tmp_path,mode):
    args=arnis_backend.command(Path('arnis'),{'bbox':[0,0,.001,.001],'arnis':{'facade_mode':mode}},tmp_path,tmp_path/'osm.json',True)
    assert '--overture=true' in args and '--mapillary-facades=true' in args
    assert args[args.index('--mapillary-facade-mode')+1]==mode
    missing=arnis_backend.command(Path('arnis'),{'bbox':[0,0,.001,.001]},tmp_path,tmp_path/'osm.json',False)
    assert not any(a.startswith('--mapillary-facades=') for a in missing)
    from forge.app import GenerationRequest
    assert GenerationRequest(bbox=[0,0,.001,.001]).arnis.facade_mode=='blocks'
    assert 'mapillary_token' not in GenerationRequest.model_fields


@pytest.mark.parametrize('kind',['text','gzip','zip'])
def test_export_guard_rejects_credentials_even_inside_compressed_artifacts(tmp_path,kind):
    if kind=='text':(tmp_path/'metadata.json').write_text(DUMMY)
    elif kind=='gzip':
        with gzip.open(tmp_path/'world.schem','wb') as f:f.write(DUMMY.encode())
    else:
        with zipfile.ZipFile(tmp_path/'resources.zip','w') as z:z.writestr('model.json',DUMMY)
    with pytest.raises(RuntimeError,match='export stopped') as error:guard_secret_artifacts(tmp_path,DUMMY)
    assert DUMMY not in str(error.value)


def test_source_results_and_photographer_credits_follow_native_log():
    log='''Using Overture release 2026-09-23.1 (vector tiles)
Filled heights on 3 OSM buildings from Overture Maps
Added 2 buildings from Overture Maps
Facade textures: 12 walls on 4 buildings loaded, 4 buildings matched in this area, 200 wall columns
Residential street (https://www.mapillary.com/app/?pKey=123) by mapper (https://www.mapillary.com/app/user/mapper), licensed under CC-BY-SA'''
    args=['--overture=true','--mapillary-facades=true','--mapillary-facade-mode','photos']
    result=source_summary(log,args)
    assert result['overture']['added_buildings']==2 and result['overture']['osm_heights_enriched']==3
    assert result['overture']['status']=='used'
    assert result['mapillary']['status']=='used' and result['mapillary']['matched_buildings']==4
    assert any('by mapper' in credit for credit in attribution(result))
    assert source_summary('No imagery',args)['mapillary']['status']=='no_usable_imagery'
    assert source_summary('',args[:1]+args[-2:])['mapillary']['status']=='unconfigured'
    assert source_summary('Filled heights on 27 OSM buildings from Overture Maps',args)['overture']['status']=='used'


def test_redaction_removes_query_and_direct_credential_values():
    for value in (DUMMY,quote(DUMMY,safe='')):
        assert value not in redact_engine_output('Access_token='+value+' &other=ok',DUMMY)
