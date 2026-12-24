"""Reconcile approved product releases, keeping the last snapshot on network errors."""
import base64, json, os, subprocess, tempfile, time, urllib.request, zipfile
import re
from pathlib import Path
from package import GAMES, TAG, OPENSSL, sha, sign

def check(value):
    if not value:
        raise ValueError('Invalid release data')

def read(url,limit=8<<20):
    request = urllib.request.Request(url)
    # GitHub-hosted runners share anonymous API quotas. Never send this
    # credential to a redirect, a release download or the client.
    if url.startswith('https://api.github.com/repos/') and os.getenv('GH_TOKEN'):
        request.add_unredirected_header('Authorization', 'Bearer ' + os.environ['GH_TOKEN'])
    with urllib.request.urlopen(request,timeout=90) as r:
        data=r.read(limit+1)
    check(len(data)<=limit)
    return data

def verify(identity, env, kind):
    check(env['kind']==kind and env['keyId']==identity)
    data=base64.b64decode(env['payload'],validate=True)
    with tempfile.TemporaryDirectory() as td:
        msg,sig=Path(td)/'message',Path(td)/'signature'
        msg.write_bytes(kind.encode()+b'\0'+data)
        sig.write_bytes(base64.b64decode(env['signature'],validate=True))
        subprocess.run([OPENSSL,'pkeyutl','-verify','-rawin','-pubin','-inkey',identity+'.pub',
                        '-in',msg,'-sigfile',sig],check=True)
    return json.loads(data)

TARGETS = ('darwin-aarch64', 'windows-x86_64')


def valid_origin(value):
    """Match the launcher's canonical DNS authority without resolving it."""
    if not isinstance(value, str) or not value.startswith('wss://'):
        return False
    host = value[6:]
    if '.' not in host or len(host) > 253:
        return False
    labels = host.split('.')
    # URL parsers treat a numeric final label as an IPv4 address or an error.
    if re.fullmatch(r'[0-9]+|0x[0-9a-f]*', labels[-1]):
        return False
    for label in labels:
        if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label):
            return False
        if label.startswith('xn--'):
            try:
                label.encode('ascii').decode('idna')
            except UnicodeError:
                return False
    return True


def registry_fields(identity, game):
    fields = game.copy()
    if 'connect' in fields and not valid_origin(fields['connect']):
        del fields['connect']
        product = identity if re.fullmatch('[a-z0-9-]+', identity) else 'game'
        print(f'::warning::Omitted invalid Connect origin for {product}')
    return fields


def check_targets(targets):
    check(bool(targets) and len(set(targets)) == len(targets) and set(targets) <= set(TARGETS))


def catalog_versions(versions):
    # Older readers require every listed release to include the local target.
    result = {'versions': [r for r in versions if len(r['builds']) == 2]}
    single = [r for r in versions if len(r['builds']) == 1]
    if single:
        result['platformVersions'] = single
    return result


def prior_releases(products):
    return {(p['id'], r['tag']): r for p in products
            for r in p['versions'] + p.get('platformVersions', [])}


def listing(identity,g,r,previous):
    tag=r['tag_name']
    assets={a['name']:a for a in r['assets']}
    if r['draft'] or not TAG.fullmatch(tag) or 'mg-release.json' not in assets:
        return
    base=f"https://github.com/{g['repo']}/releases/download/{tag}/"
    descriptor=json.loads(read(base+'mg-release.json',1<<20))
    data=verify(identity,descriptor,'mg.preview.release.v1')
    check(data['tag']==tag and data['id']==identity)
    # Only the registry can designate an account service.
    data.pop('connect', None)
    check_targets([b['target'] for b in data['builds']])
    row=dict(**data,release=r['id'],beta=r['prerelease'] or '-' in tag,assets=[])
    for b in data['builds']:
        (part,)=b['parts']
        name=part['assetName']
        osname='mac' if b['target']=='darwin-aarch64' else 'windows'
        check(name==f'mg-{identity}-{tag}-{osname}.zip')
        a=assets[name]
        check(a['size']==b['archiveBytes']==part['bytes']<=1<<30)
        check(a['digest']=='sha256:'+b['archiveSha256'])
        row['assets'].append(a['id'])
    if previous:
        check(dict(previous,beta=row['beta'])==row)
    else:
        for b in data['builds']:
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)/'download.zip'
                p.write_bytes(read(base+b['parts'][0]['assetName'],b['archiveBytes']))
                check(sha(p.read_bytes())==b['archiveSha256'])
                with zipfile.ZipFile(p) as z:
                    inv=z.read('inventory.json')
                    check(sha(inv)==b['inventorySha256'])
                    entries=json.loads(inv)['entries']
                    check(len(entries)==b['fileCount']==len(z.namelist())-1)
                    check(b['rootName']+'/'+b['entry'] in [e['path'] for e in entries])
                    for e in entries:
                        path=e['path']
                        check(path.startswith(b['rootName']+'/') and '..' not in path.split('/') and '\\' not in path)
                        check(sha(z.read('payload/'+path))==e['sha256'])
    return row

def reconcile(key):
    dest=Path('docs/preview.json')
    kind='mg.preview.catalog.v1'
    old=verify('catalog',json.loads(dest.read_text()),kind) if dest.exists() else {'games':[],'sequence':0}
    prev=prior_releases(old['games'])
    games=[]
    for identity,g in GAMES.items():
        api='https://api.github.com/repos/'+g['repo']
        check(json.loads(read(api))['id']==g['number'])
        versions=[]
        page=1
        while True:
            rows=json.loads(read(api+f'/releases?per_page=100&page={page}'))
            for r in rows:
                item=listing(identity,g,r,prev.get((identity,r['tag_name'])))
                if item:
                    versions.append(item)
            if len(rows)<100:
                break
            page+=1
        games.append(dict(**registry_fields(identity, g),id=identity,**catalog_versions(versions)))
    if old['games']!=games:
        dest.write_bytes(sign(kind,dict(sequence=max(old['sequence']+1,int(time.time())),games=games),key,'catalog'))

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        key=Path(tmp)/'catalog.pem'
        key.write_text(os.environ.pop('MG_KEY'))
        reconcile(key)
