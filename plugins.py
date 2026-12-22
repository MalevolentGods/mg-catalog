"""Package registered VST3 releases without loading any plugin code."""
import io, json, os, re, struct, subprocess, tarfile, tempfile, time, uuid, zipfile
from pathlib import Path
from package import HERE, TAG, encode, sha, sign, sources
from publish import TARGETS, catalog_versions, check_targets, prior_releases, read, check, verify

REGISTRY = json.loads((HERE/'plugins.json').read_text())
KIND = 'mg.preview.plugins.v1'
RELEASE = 'mg.preview.plugin.v1'
HOSTS = dict(zip(TARGETS, ['OpenStudio','Ableton Live']))


def repository(identity):
    return f'MalevolentGods/{identity}-vst'


def minimum(module, mac, cid):
    def u32(offset):
        return struct.unpack_from('<I', module, offset)[0]
    uid = uuid.UUID(cid)
    # FUID constructors may materialize the ID at runtime. Only the two
    # DECLARE_UID products expose the complete ID as a data constant.
    if any(cid == REGISTRY.get(name, {}).get('classId') for name in ('polyhedra', 'marbls')):
        check((uid.bytes if mac else uid.bytes_le) in module)
    if not mac:
        check(module[:2] == b'MZ' and module[u32(60):][:6] == b'PE\0\0\x64\x86')
        return '11.0'
    check(u32(0) == 0xfeedfacf and u32(4) == 0x100000c and u32(16) < 4096)
    offset = 32
    for _ in range(u32(16)):
        if u32(offset) == 50 and u32(offset+8) == 1:
            v = u32(offset+12)
            return f'{v>>16}.{(v>>8)&255}.{v&255}'
        offset += u32(offset+4)
    raise ValueError('Missing macOS minimum')


def contents(source):
    if source.suffix == '.zip':
        with zipfile.ZipFile(source) as z:
            check(sum(i.file_size for i in z.infolist()) < 512<<20)
            for i in z.infolist():
                if not i.is_dir():
                    check(i.external_attr >> 16 & 0o170000 in (0,0o100000))
                    yield i.filename, z.read(i)
    else:
        with tarfile.open(source) as t:
            check(sum(i.size for i in t) < 512<<20)
            for i in t:
                if not i.isdir():
                    check(i.isfile())
                    yield i.name.removeprefix('./'), t.extractfile(i).read()


def build(product, source, out, mac, license_text):
    name = product['name']
    root = name+'.vst3'
    binary = root+'/Contents/'+('MacOS/'+name if mac else 'x86_64-win/'+root)
    files = {}
    notices = {'LICENSE':license_text}
    for path, data in contents(source):
        check(not any(x in ('','.','..') for x in path.split('/')) and '\\' not in path)
        if Path(path).name.startswith('._') or path.startswith('__MACOSX/'):
            continue
        if path.endswith('/moduleinfo.json'):
            check(product['classId'].encode() in data.upper())
        if path == root or path.startswith(root+'/'):
            check(path not in files)
            files[path] = data
        elif path.startswith('licenses/') or 'NOTICE' in path or path.startswith('LICENSE'):
            notices[path] = data
    if not mac and name == 'Cumulus' and root in files:
        check(len(files)==1)
        binary = root
    minimum_os = minimum(files[binary], mac, product['classId'])
    entries = []
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for path,data in sorted(files.items()):
            exe = mac and path == binary
            i = zipfile.ZipInfo('payload/'+path)
            i.create_system = 3
            i.external_attr = (0o100755 if exe else 0o100644)<<16
            z.writestr(i,data,compress_type=zipfile.ZIP_DEFLATED)
            entries.append(dict(path=path,type='file',size=len(data),sha256=sha(data),executable=exe))
        inv = encode(dict(entries=entries))
        z.writestr(zipfile.ZipInfo('inventory.json'),inv)
    size = out.stat().st_size
    digest = sha(out.read_bytes())
    package = dict(rootName=root,minOS=minimum_os,classIds=[product['classId']],
                   target=TARGETS[0 if mac else 1],archiveBytes=size,archiveSha256=digest,
                   unpackedBytes=sum(map(len,files.values())),fileCount=len(files),
                   inventorySha256=sha(inv),parts=[dict(index=0,assetName=out.name,bytes=size,sha256=digest)])
    return dict(package=package,inventory=inv.decode()),notices


def pack(identity,tag,folder,out,key,license_text):
    check(TAG.fullmatch('v'+tag.removeprefix('v')))
    out.mkdir(parents=True,exist_ok=True)
    files = sources(folder, {
        'mac': ('*mac*.zip', '*mac*arm64.tar.gz'),
        'windows': ('*windows*.zip',),
    })
    builds = []
    with zipfile.ZipFile(out/'mg-vst3-notices.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
        for target,osname in zip(TARGETS,['mac','windows']):
            if osname not in files:
                continue
            src = files[osname]
            row,notices = build(REGISTRY[identity],src,out/f'mg-{identity}-{tag}-{osname}.zip',
                                osname=='mac',license_text)
            builds.append(row)
            for path,data in notices.items():
                z.writestr(zipfile.ZipInfo(target+'/'+path),data,compress_type=zipfile.ZIP_DEFLATED)
    data = dict(id=identity,tag=tag,builds=builds,notices=sha((out/'mg-vst3-notices.zip').read_bytes()))
    (out/'mg-plugin.json').write_bytes(sign(RELEASE,data,key,identity))
    print(identity,tag,[b['package']['minOS'] for b in builds],flush=True)
    return data


def validate(identity,tag,build,mac,blob):
    product = REGISTRY[identity]
    b = build['package']
    name = product['name']
    root = name+'.vst3'
    exe = root+'/Contents/'+('MacOS/'+name if mac else 'x86_64-win/'+root)
    inv = build['inventory'].encode()
    entries = json.loads(inv)['entries']
    check(len(entries) == b['fileCount'] <= 256 and sha(inv) == b['inventorySha256'])
    check(b['rootName']==root and b['classIds']==[product['classId']])
    check(b['target']==TARGETS[0 if mac else 1] and len(blob)==b['archiveBytes'] and sha(blob)==b['archiveSha256'])
    osname = 'mac' if mac else 'windows'
    check(b['parts']==[dict(index=0,assetName=f'mg-{identity}-{tag}-{osname}.zip',bytes=len(blob),sha256=sha(blob))])
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        check(len(z.infolist())==len(entries)+1 and sum(i.file_size for i in z.infolist())<512<<20)
        check(z.read('inventory.json')==inv)
        paths=set()
        for e in entries:
            path=e['path']
            check(path.startswith(root+'/') or (not mac and identity=='cumulus' and path==root))
            check(not any(x in ('','.','..') for x in path.split('/')) and not re.search(r'[\\:]',path))
            check(path.casefold() not in paths and e['type']=='file')
            paths.add(path.casefold())
            data=z.read('payload/'+path)
            check(sha(data)==e['sha256'] and len(data)==e['size'])
        if root.casefold() in paths:
            check(len(paths)==1)
            exe=root
        check(minimum(z.read('payload/'+exe),mac,product['classId'])==b['minOS'])
        check(sum(e['size'] for e in entries)==b['unpackedBytes'])


def reconcile_plugins(key):
    dest = Path('docs/plugins.json')
    old = verify('catalog',json.loads(dest.read_text()),KIND) if dest.exists() else dict(plugins=[],sequence=0)
    previous = prior_releases(old['plugins'] + old.get('additionalPlugins', []))
    holds = json.loads(Path('holds.json').read_text())
    evidence = json.loads(Path('host-results.json').read_text())
    plugins = []
    additional = []
    for identity,product in REGISTRY.items():
        repo = repository(identity)
        api = 'https://api.github.com/repos/'+repo
        check(json.loads(read(api))['id']==product['number'])
        versions=[]
        page=1
        while True:
            rows=json.loads(read(api+f'/releases?per_page=100&page={page}'))
            for r in rows:
                tag=r['tag_name']
                assets={a['name']:a for a in r['assets']}
                if r['draft'] or 'mg-plugin.json' not in assets:
                    continue
                check(TAG.fullmatch('v'+tag.removeprefix('v')))
                base=f'https://github.com/{repo}/releases/download/{tag}/'
                data=verify(identity,json.loads(read(base+'mg-plugin.json',1<<20)),RELEASE)
                check((identity,tag)==(data['id'],data['tag']))
                check_targets([row['package']['target'] for row in data['builds']])
                check(assets['mg-vst3-notices.zip']['digest']=='sha256:'+data['notices'])
                prior=previous.get((identity,tag))
                prior_builds = {a['package']['target']: a for a in prior['builds']} if prior else {}
                if prior:
                    check(set(prior_builds) == {a['package']['target'] for a in data['builds']})
                for row in data['builds']:
                    b=row['package']
                    mac = b['target'] == TARGETS[0]
                    name=b['parts'][0]['assetName']
                    check(name==f"mg-{identity}-{tag}-{'mac' if mac else 'windows'}.zip")
                    check(assets[name]['digest']=='sha256:'+b['archiveSha256'])
                    check(assets[name]['size']==b['archiveBytes']<=128<<20)
                    if prior:
                        check(prior['release']==r['id'] and prior_builds[b['target']]['package']==b)
                        check(prior_builds[b['target']]['inventory']==row['inventory'])
                    else:
                        validate(identity,tag,row,mac,read(base+name,b['archiveBytes']))
                    row['hold']=holds.get(b['archiveSha256'],'')
                    row['results']=[]
                    for result in evidence:
                        if (result['id'],result['tag'],result['target'])!=(identity,tag,b['target']):
                            continue
                        check(result['archiveSha256']==b['archiveSha256'])
                        check(all(result[k] for k in ('host','hostVersion','os','scope','outcome','reference','reviewer')))
                        check(result['outcome'] in ('pass','fail') and result['scope'] in ('full','smoke'))
                        check(not any(x['host']==result['host'] for x in row['results']))
                        row['results'].append(result)
                versions.append(dict(tag=tag,release=r['id'],builds=data['builds'],beta=r['prerelease'] or '-' in tag))
            if len(rows)<100:
                break
            page+=1
        entry = dict(**product, id=identity, repo=repo, **catalog_versions(versions))
        # Earlier plugin readers reject registrations without a dual-platform build.
        (plugins if entry['versions'] else additional).append(entry)
    if plugins != old['plugins'] or additional != old.get('additionalPlugins', []) or not dest.exists():
        dest.with_suffix('.tmp').write_bytes(sign(KIND,dict(sequence=max(int(time.time()),old['sequence']+1),
                                                             plugins=plugins, additionalPlugins=additional),key,'catalog'))
        dest.with_suffix('.tmp').replace(dest)


def run():
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        key=folder/'key.pem'
        secret=os.environ.pop('MG_KEY')
        key.write_text(secret)
        if os.getenv('MG_PUBLISH_PLUGINS')=='1':
            reconcile_plugins(key)
            return
        repo=os.environ['GITHUB_REPOSITORY']
        tag=os.environ['GITHUB_REF_NAME']
        identity,=[i for i in REGISTRY if repository(i)==repo]
        check(os.environ['GITHUB_REF_TYPE']=='tag' and TAG.fullmatch('v'+tag.removeprefix('v')))
        gh=['gh','release']
        release=json.loads(subprocess.check_output(gh+['view',tag,'-R',repo,'--json','assets,isDraft']))
        if release['isDraft'] or any(a['name']=='mg-plugin.json' for a in release['assets']):
            return
        src=folder/'input'
        out=folder/'out'
        subprocess.run(gh+['download',tag,'-R',repo,'-D',src,'-p','*.zip','-p','*arm64.tar.gz'],check=True)
        license_text=read(f'https://raw.githubusercontent.com/{repo}/{tag}/LICENSE')
        pack(identity,tag,src,out,key,license_text)
        for path in sorted(out.glob('*.zip'))+[out/'mg-plugin.json']:
            existing=next((a for a in release['assets'] if a['name']==path.name),None)
            if existing:
                check(existing['digest']=='sha256:'+sha(path.read_bytes()))
            else:
                subprocess.run(gh+['upload',tag,'-R',repo,path],check=True)


if __name__=='__main__':
    run()
