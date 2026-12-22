import os, subprocess, tempfile
from pathlib import Path
from package import GAMES, TAG, release

def main():
    repo = os.environ['GITHUB_REPOSITORY']
    tag = os.environ['GITHUB_REF_NAME']
    identity = next(i for i,g in GAMES.items() if g['repo']==repo)
    if not TAG.fullmatch(tag) or os.environ['GITHUB_REF_TYPE'] != 'tag':
        raise ValueError(tag)
    key = os.environ.pop('MG_KEY')
    def run(*args):
        subprocess.run(args,check=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        win, mac, out = root/'windows',root/'mac',root/'out'
        win.mkdir()
        mac.mkdir()
        pattern = '*Windows*x64*.zip'
        run('gh','release','download',tag,'-R',repo,'-D',tmp,'-p',pattern,'-p','*macOS*.dmg','-p','*macOS*.zip')
        def source(glob):
            (path,) = [p for p in root.glob(glob) if not p.name.startswith('mg-')]
            return path
        run('ditto','-x','-k',source(pattern),win)
        image = source('*macOS*')
        mounted = image.suffix=='.dmg'
        if mounted:
            run('hdiutil','attach','-readonly','-nobrowse','-mountpoint',mac,image)
        else:
            run('ditto','-x','-k',image,mac)
        try:
            pem = root/'product.pem'
            pem.write_text(key)
            release(identity,tag,mac,win,out,pem)
        finally:
            if mounted:
                run('hdiutil','detach',mac)
        run('gh','release','upload',tag,'-R',repo,*out.glob('*.zip'))
        run('gh','release','upload',tag,'-R',repo,out/'mg-release.json')

if __name__=='__main__':
    main()
