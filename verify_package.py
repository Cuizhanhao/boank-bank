"""Verify the package manifest without opening or modifying runtime databases."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath


def verify(root):
    root=Path(root).resolve();manifest=json.loads((root/'FILES.json').read_text(encoding='utf-8'))
    if manifest.get('format')!='boanke-files-v1' or not isinstance(manifest.get('files'),list):
        raise ValueError('Invalid manifest format')
    failures=[];seen=set()
    for entry in manifest['files']:
        name=entry['path'];relative=PurePosixPath(name)
        if name in seen or '\\' in name or relative.is_absolute() or '..' in relative.parts:
            raise ValueError('Unsafe or duplicate manifest path')
        seen.add(name);path=(root/name).resolve()
        if not path.is_relative_to(root):raise ValueError('Manifest target outside package')
        if not path.is_file():failures.append({'path':name,'reason':'missing'});continue
        content=path.read_bytes()
        if len(content)!=entry['bytes'] or hashlib.sha256(content).hexdigest()!=entry['sha256']:
            failures.append({'path':name,'reason':'changed'})
    return {'ok':not failures,'checked_files':len(seen),'failures':failures,'scope':'listed package files; runtime .env/data and later unlisted files are not verified'}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parent);args=parser.parse_args()
    try:result=verify(args.root)
    except (OSError,ValueError,KeyError,TypeError) as exc:
        result={'ok':False,'message':str(exc)}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result['ok'] else 1)
