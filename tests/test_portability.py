import io
import tarfile
import zipfile

from forge.arnis_runtime import _binary_member
from scripts import package_portable


def test_official_linux_and_mac_archive_executable_names():
    for name in ('arnis-linux','arnis-mac-universal'):
        stream=io.BytesIO()
        with tarfile.open(fileobj=stream,mode='w:gz') as archive:
            member=tarfile.TarInfo(name);member.size=4;archive.addfile(member,io.BytesIO(b'test'))
        stream.seek(0)
        with tarfile.open(fileobj=stream,mode='r:gz') as archive:
            assert _binary_member(archive).name==name


def test_share_zip_omits_environments_secrets_and_uploads(tmp_path,monkeypatch):
    monkeypatch.setattr(package_portable,'ROOT',tmp_path)
    for name in ('start.py','.env','.env.example','web/app.js','web/.env','web/private.pem','data/uploads/private.jpg','data/venv/python.exe'):
        path=tmp_path/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('must-not-leak' if path.name=='.env' else 'fixture')
    output=package_portable.package(tmp_path/'portable.zip',include_prefabs=False)
    with zipfile.ZipFile(output) as archive:
        names=archive.namelist()
    assert 'realityforge/start.py' in names and 'realityforge/web/app.js' in names
    assert 'realityforge/.env.example' in names
    assert not any(part in name for name in names if not name.endswith('.env.example') for part in ('.env','.pem','uploads','venv'))
    with zipfile.ZipFile(output) as archive:
        assert all(b'must-not-leak' not in archive.read(name) for name in names)
