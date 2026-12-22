import json, os, subprocess, tempfile
from pathlib import Path
from package import GAMES, TAG, release, sources


def main():
    repo = os.environ['GITHUB_REPOSITORY']
    tag = os.environ['GITHUB_REF_NAME']
    identity = next(i for i,g in GAMES.items() if g['repo']==repo)
    if not TAG.fullmatch(tag) or os.environ['GITHUB_REF_TYPE'] != 'tag':
        raise ValueError(tag)
    key = os.environ.pop('MG_KEY')
    gh = ['gh', 'release']
    info = json.loads(subprocess.check_output(
        gh + ['view', tag, '-R', repo, '--json', 'assets,isDraft']))
    draft_only = os.environ.get('MG_DRAFT_ONLY', 'false')
    if draft_only not in ('true', 'false'):
        raise ValueError('draft-only must be true or false')
    if draft_only == 'true' and not info['isDraft']:
        raise ValueError('Expected an unpublished draft release')
    if info['isDraft'] and draft_only != 'true':
        return
    if any(a['name'] == 'mg-release.json' for a in info['assets']):
        return
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        win, mac, out = root/'windows', root/'mac', root/'out'
        patterns = {'mac': ('*macOS*.dmg', '*macOS*.zip'), 'windows': ('*Windows*x64*.zip',)}
        subprocess.run(gh + ['download', tag, '-R', repo, '-D', tmp] +
                       [a for group in patterns.values() for p in group for a in ('-p', p)], check=True)
        files = sources(root, patterns)
        if 'windows' in files:
            win.mkdir()
            subprocess.run(['ditto','-x','-k',files['windows'],win],check=True)
        mounted = False
        if 'mac' in files:
            mac.mkdir()
            image = files['mac']
            mounted = image.suffix == '.dmg'
            if mounted:
                subprocess.run(['hdiutil','attach','-readonly','-nobrowse','-mountpoint',mac,image],check=True)
            else:
                subprocess.run(['ditto','-x','-k',image,mac],check=True)
        try:
            pem = root/'product.pem'
            pem.write_text(key)
            release(identity,tag,mac if 'mac' in files else None,
                    win if 'windows' in files else None,out,pem)
        finally:
            if mounted:
                subprocess.run(['hdiutil','detach',mac],check=True)
        subprocess.run(gh + ['upload',tag,'-R',repo,*out.glob('*.zip')],check=True)
        subprocess.run(gh + ['upload',tag,'-R',repo,out/'mg-release.json'],check=True)


if __name__=='__main__':
    main()
