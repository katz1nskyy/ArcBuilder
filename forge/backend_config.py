"""Backend-only credentials. Never include this environment in job metadata."""
import os
import re
from pathlib import Path
from urllib.parse import quote, quote_plus
import gzip
import zipfile

from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[1]
PLACEHOLDER='PASTE_YOUR_MAPILLARY_ACCESS_TOKEN_HERE'


def arnis_environment(env_file=None):
    env=dict(os.environ)
    # No interpolation/evaluation and no global environment mutation. An
    # explicitly configured process environment takes precedence over .env.
    local=dotenv_values(env_file or ROOT/'.env',interpolate=False)
    value=env.get('MAPILLARY_TOKEN',local.get('MAPILLARY_TOKEN'))
    token=(value or '').strip()
    if token and token!=PLACEHOLDER:
        env['MAPILLARY_TOKEN']=token
    else:
        env.pop('MAPILLARY_TOKEN',None)
    return env


def secret_variants(token):
    if not token:return []
    return sorted({token,quote(token,safe=''),quote_plus(token,safe='')},key=len,reverse=True)


def redact_engine_output(text,token):
    for value in secret_variants(token):text=text.replace(value,'[REDACTED]')
    # Also strip credential query/header values if an upstream error includes
    # a URL or configuration line, before writing logs or progress messages.
    return re.sub(r'(?i)((?:access_token|mapillary_token|authorization)[\s"\x27:=]+)[^\s&"\x27<>]+',
                  r'\1[REDACTED]',text)


def guard_secret_artifacts(folder,token):
    """Fail closed if a native export unexpectedly contains the credential."""
    needles=[v.encode() for v in secret_variants(token)]
    if not needles:return
    overlap=max(map(len,needles))-1
    def check(stream):
        tail=b''
        while chunk:=stream.read(1024*1024):
            data=tail+chunk
            if any(value in data for value in needles):
                raise RuntimeError('Native output contained a credential; export stopped. No world was packaged.')
            tail=data[-overlap:] if overlap else b''
    for path in Path(folder).rglob('*'):
        if not path.is_file():continue
        with path.open('rb') as stream:check(stream)
        if path.suffix=='.zip':
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    with archive.open(name) as stream:check(stream)
        else:
            with path.open('rb') as stream:compressed=stream.read(2)==b'\x1f\x8b'
            if compressed:
                with gzip.open(path,'rb') as stream:check(stream)
