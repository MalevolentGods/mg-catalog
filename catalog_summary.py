"""Render publication and deployment evidence from committed, verified catalogs."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from publish import verify

FEEDS = {
    'games': ('preview.json', 'mg.preview.catalog.v1'),
    'plugins': ('plugins.json', 'mg.preview.plugins.v1'),
}
RECOVERY = {
    'fetch': 'Check main access and retry from the latest commit.',
    'scan': 'Inspect feed verification and signing, then retry.',
    'commit': 'Check the checkout and Git commit step, then retry.',
    'push': 'Check main policies and competing changes, then retry from main.',
}


def revision(value):
    if value and re.fullmatch('[0-9a-f]{40}', value):
        return value
    return ''


def label(value):
    # Emit only constrained tokens. Never interpolate arbitrary registry text,
    # response bodies, hold reasons, exception strings or account endpoints.
    if isinstance(value, str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,127}', value):
        return f'`{value}`'
    return '(invalid label)'


def snapshot(sha, feed):
    name, kind = FEEDS[feed]
    if not revision(sha):
        raise ValueError('Missing commit')
    blob = subprocess.check_output(['git', 'show', f'{sha}:docs/{name}'])
    return verify('catalog', json.loads(blob), kind)


def products(payload, feed):
    rows = payload[feed] + payload.get('additionalPlugins', [])
    return {p['id']: p for p in rows}


def builds(product):
    result = {}
    for version in product.get('versions', []) + product.get('platformVersions', []):
        for build in version['builds']:
            package = build.get('package', build)
            result[version['tag'], package['target']] = (
                package, build.get('hold', ''), build.get('results', []), version.get('beta', False))
    return result


def describe(build):
    if not build:
        return 'absent'
    package = build[0]
    digest = package['archiveSha256']
    if not re.fullmatch('[0-9a-f]{64}', digest):
        raise ValueError('Invalid digest')
    return f"{int(package['archiveBytes']):,} bytes, SHA256 `{digest}`"


def change(old, new):
    if not old:
        return 'added'
    if not new:
        return 'removed'
    return 'changed'


def differences(feed, before, after):
    previous, current = products(before, feed), products(after, feed)
    for identity in sorted(previous.keys() | current.keys()):
        old, new = previous.get(identity, {}), current.get(identity, {})
        if old == new:
            continue
        prefix = label(identity)
        if not old or not new:
            yield f'{prefix} registration {change(old, new)}'
        if old.get('connect') != new.get('connect'):
            yield f"{prefix} Connect origin {change(old.get('connect'), new.get('connect'))}"
        ignored = {'versions', 'platformVersions', 'connect'}
        if old and new and any(old.get(k) != new.get(k) for k in (old.keys() | new.keys()) - ignored):
            yield f'{prefix} registry metadata changed'
        a, b = builds(old), builds(new)
        for key in sorted(a.keys() | b.keys()):
            left, right = a.get(key), b.get(key)
            if left == right:
                continue
            action = 'added' if not left else 'withdrawn' if not right else 'changed'
            info = describe(left) if left and right and left[0] == right[0] else (
                f'{describe(left)} → {describe(right)}')
            for index, field in [(1, 'hold'), (2, 'host evidence'), (3, 'prerelease')]:
                x, y = left and left[index], right and right[index]
                if (x or y) and x != y:
                    info += f', {field} {change(x, y)}'
            yield f'{prefix} {label(key[0])} {label(key[1])} {action} · {info}'


def publication(data):
    base = revision(data.get('base'))
    candidate = revision(data.get('candidate'))
    pushed = revision(data.get('pushed'))
    stage = data.get('stage')
    yield '## Catalog publication'
    yield f"Base {label(base) if base else 'unknown'} · Confirmed push {label(pushed) if pushed else 'none'}"
    if stage != 'complete':
        if stage in RECOVERY:
            yield f'**Failed at {stage}.** {RECOVERY[stage]}'
        else:
            yield '**Publication result unavailable.** Check checkout and reconciliation.'
    if candidate and not pushed:
        yield f'Discovered in {label(candidate)} only. No confirmed publication of these changes.'
    for feed in FEEDS:
        yield f'### {feed.title()}'
        status = data.get(feed)
        if status == 'retained':
            yield '**Retained after scan failure.** Check release verification and signing, then retry.'
        elif status != 'verified':
            yield '**Scan incomplete.** Check the publisher log.'
        if not base:
            continue
        try:
            before = snapshot(base, feed)
            after_sha = pushed or candidate or base
            after = snapshot(after_sha, feed) if after_sha != base else before
            old, new = int(before['sequence']), int(after['sequence'])
            if after != before:
                outcome = 'Published' if pushed else 'Discovered only'
            elif status == 'verified' and stage == 'complete':
                outcome = 'Unchanged'
            else:
                outcome = 'Last committed'
            yield f'**{outcome}** · signed sequence {old} → {new} · signatures verified'
            for row in differences(feed, before, after):
                yield '- ' + row
        except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
            yield 'Snapshot comparison unavailable. Check the commit and catalog signatures.'
            print('::warning::Unable to verify a catalog summary snapshot.')


def deployment(env):
    yield '## Pages deployment'
    sha = revision(env.get('DEPLOY_SHA'))
    if not sha:
        yield '**Checkout or staging failed.** Check main and the committed docs tree.'
        return
    for key, stage, action in [
        ('UPLOAD', 'artifact upload', 'Check the staged site and artifact service.'),
        ('VISIBILITY', 'artifact visibility', 'Check the run artifact list and retry.'),
        ('DEPLOYMENT', 'Pages deployment', 'Check Pages permissions and retry the deployment.'),
    ]:
        if env.get(key) != 'success':
            yield f'**Failed at {stage}.** Source {label(sha)} was not confirmed deployed. {action}'
            return
    yield f'**Deployed** {label(sha)}'
    for feed in FEEDS:
        try:
            sequence = int(snapshot(sha, feed)['sequence'])
            yield f'- {feed.title()} · signed sequence {sequence} verified'
        except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
            yield f'- {feed.title()} · sequence unverified. Check the deployed signature.'
            print('::warning::Unable to verify a deployed catalog summary snapshot.')


def write_summary(lines, path, limit=900000):
    remaining = limit
    with Path(path).open('a', encoding='utf-8') as report:
        for line in lines:
            remaining -= len(line.encode()) + 2
            if remaining < 0:
                report.write('\nReport truncated. Check the signed commits for remaining changes.\n')
                print('::warning::Catalog summary truncated.')
                break
            report.write(line + ('\n' if line.startswith('- ') else '\n\n'))


if __name__ == '__main__':
    if sys.argv[1] == 'publish':
        lines = publication(json.loads(os.environ['PUBLICATION']))
    else:
        lines = deployment(os.environ)
    write_summary(lines, os.environ['GITHUB_STEP_SUMMARY'])
