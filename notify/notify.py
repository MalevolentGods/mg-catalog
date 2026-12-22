"""Keep release code and the cross-repository credential in separate jobs."""
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import plugins
from package import GAMES, TAG
from publish import check, check_targets, verify


def ready(repo, tag, release, pending=False):
    check(release['tag_name'] == tag)
    if release['draft']:
        print('Draft release. Wait for publication.')
        return False
    games = {g['repo']: name for name, g in GAMES.items()}
    vst = repo not in games
    identity = ({plugins.repository(i): i for i in plugins.REGISTRY}[repo]
                if vst else games[repo])
    name = 'mg-plugin.json' if vst else 'mg-release.json'
    assets = {a['name']: a for a in release['assets'] if a['state'] == 'uploaded'}
    if pending and name not in assets:
        print('Waiting for the packaging workflow to upload the descriptor.')
        return False
    check(0 < assets[name]['size'] <= 1 << 20)
    raw = subprocess.check_output(['gh', 'api', '-H', 'Accept: application/octet-stream',
                                   f"repos/{repo}/releases/assets/{assets[name]['id']}"])
    data = verify(identity, json.loads(raw), plugins.RELEASE if vst else 'mg.preview.release.v1')
    check((data['id'], data['tag']) == (identity, tag))
    if vst:
        check(assets['mg-vst3-notices.zip']['digest'] == 'sha256:' + data['notices'])
    builds = [row['package'] if vst else row for row in data['builds']]
    check_targets([b['target'] for b in builds])
    for build in builds:
        part, = build['parts']
        asset = assets[part['assetName']]
        check(asset['size'] == build['archiveBytes'] == part['bytes'])
        check(asset['digest'] == 'sha256:' + build['archiveSha256'])
    return True


def dispatch(repo, tag, local):
    target = repo if local else 'MalevolentGods/mg-catalog'
    workflow = 'notify-catalog.yml' if local else 'catalog.yml'
    payload = {'ref': 'main'}
    if local:
        payload['inputs'] = {'tag': tag}
    for attempt in range(4):
        connection = http.client.HTTPSConnection('api.github.com', timeout=30)
        delay = 2 ** (attempt + 1)
        try:
            connection.request('POST', f'/repos/{target}/actions/workflows/{workflow}/dispatches',
                               json.dumps(payload), {
                                   'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
                                   'User-Agent': 'mg-catalog-notifier',
                                   'Content-Type': 'application/json'})
            response = connection.getresponse()
            status = response.status
            if status in (200, 201, 202, 204):
                print(f'{repo} {tag}: GitHub accepted {target}/{workflow}')
                return
            reason = f'HTTP {status}'
            retry = response.getheader('Retry-After')
            exhausted = response.getheader('X-RateLimit-Remaining') == '0'
            if status in (403, 429) and (retry or exhausted or status == 429):
                if retry:
                    delay = int(retry)
                elif exhausted and response.getheader('X-RateLimit-Reset'):
                    delay = max(delay, int(response.getheader('X-RateLimit-Reset')) - int(time.time()) + 1)
                else:
                    delay = 60
            elif status != 408 and status < 500:
                raise RuntimeError(f'{reason}: check workflow name, installation and Actions write permission')
        except (OSError, http.client.HTTPException) as error:
            reason = type(error).__name__
        finally:
            connection.close()
        if attempt == 3 or delay > 120:
            raise RuntimeError(f'{reason}: rerun notification for {repo} {tag} later')
        print(f'{reason}: retrying in {delay}s', flush=True)
        time.sleep(delay)


def main(command):
    os.chdir(ROOT)
    repo, tag = os.environ['GITHUB_REPOSITORY'], os.environ['TAG']
    check(TAG.fullmatch('v' + tag.removeprefix('v')))
    if command == 'check':
        mode = os.environ['MODE']
        check(mode in ('request', 'publish'))
        if mode == 'publish':
            check(os.environ['GITHUB_REF'] == 'refs/heads/main')
            check(os.environ['GITHUB_EVENT_NAME'] == 'workflow_dispatch')
        # gh release view can also find unpublished drafts.
        result = json.loads(subprocess.check_output(
            ['gh', 'release', 'view', tag, '-R', repo, '--json', 'isDraft,databaseId']))
        if result['isDraft']:
            print('Draft release. Wait for publication.')
            return
        info = json.loads(subprocess.check_output(
            ['gh', 'api', f"repos/{repo}/releases/{result['databaseId']}"]))
        if ready(repo, tag, info, os.environ['GITHUB_EVENT_NAME'] == 'release' and repo in
                 {g['repo'] for g in GAMES.values()}):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
                print('ready=true', file=output)
    else:
        check(command in ('request', 'publish'))
        dispatch(repo, tag, command == 'request')


if __name__ == '__main__':
    main(sys.argv[1])
