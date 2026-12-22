"""Portable preview packages. Never execute the input game."""
import base64, hashlib, json, os, re, subprocess, tempfile, zipfile
from pathlib import Path
from fnmatch import fnmatchcase

HERE = Path(__file__).resolve().parent
GAMES = json.loads((HERE/'games.json').read_text())
TAG = re.compile(r'v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?')
OPENSSL = os.getenv('OPENSSL','openssl')

def sha(data):
    return hashlib.sha256(data).hexdigest()

def encode(data):
    return json.dumps(data, sort_keys=True, separators=(',',':')).encode()

def sign(kind, data, key, identity):
    payload = encode(data)
    with tempfile.TemporaryDirectory() as td:
        msg = Path(td)/'message'
        msg.write_bytes(kind.encode()+b'\0'+payload)
        signature = subprocess.check_output([OPENSSL,'pkeyutl','-sign','-inkey',key,'-rawin','-in',msg])
    return encode(dict(kind=kind,keyId=identity,payload=base64.b64encode(payload).decode(),
                       signature=base64.b64encode(signature).decode()))

def sources(folder, patterns):
    """A missing target is optional. An ambiguous target is a packaging error."""
    selected = {}
    for path in folder.iterdir():
        name = path.name.lower()
        if name.startswith('mg-') or 'source' in name or not path.is_file():
            continue
        for target, globs in patterns.items():
            if any(fnmatchcase(name, pattern.lower()) for pattern in globs):
                if target in selected or path in selected.values():
                    raise ValueError(f'Ambiguous {target} archive: {path.name}')
                selected[target] = path
    if not selected:
        raise ValueError('No supported release archives')
    print('Packaging:', ', '.join(sorted(selected)), flush=True)
    return selected


def package(folder, out, game, mac):
    root = game['name'] + ('.app' if mac else '')
    if not mac and not game.get('exe'):
        raise ValueError('Windows games require an exe in games.json')
    entry = 'Contents/MacOS/'+game['name'] if mac else game['exe']
    src = folder/root if mac else folder
    if not (src/entry).is_file() or src.is_symlink():
        raise ValueError(entry)
    entries = []
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for path in sorted(src.rglob('*')):
            if path.is_symlink():
                raise ValueError(path)
            if path.is_dir() or path.name == '.DS_Store':
                continue
            name = root+'/'+path.relative_to(src).as_posix()
            data = path.read_bytes()
            executable = mac and bool(path.stat().st_mode & 0o111)
            info = zipfile.ZipInfo('payload/'+name)
            info.create_system = 3
            info.external_attr = (0o100755 if executable else 0o100644)<<16
            z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=5)
            entries.append(dict(path=name,type='file',size=len(data),sha256=sha(data),executable=executable))
        inventory = encode(dict(entries=entries))
        z.writestr('inventory.json',inventory)
    digest = sha(out.read_bytes())
    size = out.stat().st_size
    return dict(rootName=root,entry=entry,target='darwin-aarch64' if mac else 'windows-x86_64',
                minOS='14.0' if mac else '11.0',archiveBytes=size,archiveSha256=digest,
                unpackedBytes=sum(x['size'] for x in entries),fileCount=len(entries),
                inventorySha256=sha(inventory),parts=[dict(index=0,assetName=out.name,bytes=size,sha256=digest)])

def release(identity,tag,mac,win,out,key):
    if not TAG.fullmatch(tag):
        raise ValueError(tag)
    out.mkdir(parents=True,exist_ok=True)
    game = GAMES[identity]
    builds = [package(folder,out/f'mg-{identity}-{tag}-{osname}.zip',game,osname=='mac')
              for folder,osname in [(mac,'mac'),(win,'windows')] if folder is not None]
    if not builds:
        raise ValueError('No game builds')
    data = dict(id=identity,tag=tag,builds=builds)
    (out/'mg-release.json').write_bytes(sign('mg.preview.release.v1',data,key,identity))
    print(identity,tag,flush=True)
