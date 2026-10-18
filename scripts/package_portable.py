"""Build a shareable ZIP without environments, logs, secrets or caches."""
from pathlib import Path
import argparse
import zipfile

ROOT=Path(__file__).resolve().parents[1]
SOURCE_FOLDERS=('forge','web','scripts','tests','third_party/arnis-notices','third_party/minecraft-data')
ROOT_FILES=('start.py','start.bat','start.sh','package.json','requirements.txt','requirements-lock.txt',
            'README.md','LICENSE','THIRD_PARTY.md','.gitmodules','.gitignore','.env.example','ARNIS_VALIDATION.md','PREFAB_VALIDATION.md','SCALE_VALIDATION.md','CONTINUITY_VALIDATION.md')


def package(output,include_prefabs=True):
    output=Path(output).resolve();output.parent.mkdir(parents=True,exist_ok=True)
    files=[]
    for name in ROOT_FILES:
        path=ROOT/name
        if path.is_file():files.append(path)
    for folder in SOURCE_FOLDERS:
        for path in (ROOT/folder).rglob('*'):
            if path.is_file() and not any(p in {'__pycache__','.pytest_cache','.git','node_modules'} for p in path.parts) and not path.name.endswith(('.pyc','.tmp','.log','.key','.pem')) and not path.name.startswith('.env'):
                files.append(path)
    if include_prefabs:
        from sys import path as python_path
        python_path.insert(0,str(ROOT))
        from forge.prefab_catalog import library_root,load_catalog
        library=library_root();catalog=load_catalog(library)
        if catalog['assets']:
            for asset in catalog['assets']:files.append(library/asset['path'])
            files.append(library/'catalog.json')
    demo=ROOT/'data/arnis-demo-final'
    for name in ('scene.json','world-mesh.bin','map-preview.png'):
        if (demo/name).is_file():files.append(demo/name)
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for path in sorted(set(files)):
            if include_prefabs and 'library' in locals() and path.is_relative_to(library):relative=Path('data/prefabs')/path.relative_to(library)
            else:relative=path.relative_to(ROOT)
            archive.write(path,(Path('realityforge')/relative).as_posix())
        archive.writestr('realityforge/data/.gitkeep','')
    return output


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--without-prefabs',action='store_true')
    args=parser.parse_args()
    print(package(args.output,not args.without_prefabs))
