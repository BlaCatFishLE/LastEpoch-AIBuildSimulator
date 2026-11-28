"""Exercise the public editor/timeline with fresh builds and no user workspace."""

from argparse import ArgumentParser
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@contextmanager
def editor(root, storage):
    with socket.socket() as socket_reservation:
        socket_reservation.bind(('127.0.0.1', 0))
        port = socket_reservation.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    env = dict(os.environ)
    env.pop('LE_SKILLTIMELINE_ROOT', None)
    with subprocess.Popen([sys.executable, '-B', str(root/'tools/bd_editor/service.py'),
                           '--port', str(port), '--storage', str(storage)], cwd=root, env=env) as process:
        try:
            for _ in range(120):
                if process.poll() is not None:
                    raise RuntimeError('Editor exited during startup')
                try:
                    with urlopen(url+'/', timeout=2) as response:
                        page = response.read().decode()
                    break
                except URLError:
                    time.sleep(0.2)
            else:
                raise TimeoutError('Editor did not respond')
            token = re.search(r'name="le-editor-token" content="([^"]+)', page)[1]

            def request(path, document=None, *, html=False):
                post = document is not None
                headers = {'Content-Type': 'application/json', 'X-LE-Editor': token} if post else {}
                req = Request(url+path, data=json.dumps(document).encode() if post else None, headers=headers)
                try:
                    with urlopen(req, timeout=60) as response:
                        content = response.read().decode()
                except HTTPError as exc:
                    raise RuntimeError(f'{path}: {exc.read().decode()}') from exc
                return content if html else json.loads(content)

            yield request
        finally:
            process.terminate()
            process.wait(timeout=10)


def calculate(request, catalog, storage, skill):
    tree = next(row for row in catalog['trees'] if row['tree_kind']=='skill' and row['source_tree_id']==skill)
    character = next(row for row in catalog['classes'] if row['entity_id']==tree['class_entity_id'])
    mastery = {'bh2': 'Sorcerer', 'fr11mv': 'Spellblade'}[skill]
    config = request('/api/new', dict(name='Synthetic '+tree['name'], class_id=character['id'],
                                      mastery=character['masteries'].index(mastery), level=100))
    spec = config['build_spec']
    def nodes_for(tree_id, selected):
        rows = request('/api/tree?'+urlencode({'id': tree_id}))['nodes']
        nodes = [dict(node_id=str(row['node_index']), points=1, status='resolved',
                      ref=dict(entity_id=row['entity_id'], kind='node', name=row['name']),
                      node_type=row['node_type'], max_points=row['max_points'], node_index=row['node_index'])
                 for row in rows if row['node_index'] in selected]
        assert len(nodes)==len(selected)
        return nodes

    nodes = nodes_for(tree['entity_id'], {'bh2': {4, 6, 9}, 'fr11mv': {3, 12, 16, 18}}[skill])
    spec['specializations'] = [dict(slot_number=0, tree=dict(entity_id=tree['entity_id'], name=tree['name'], kind='tree'),
                                    tree_entity_id=tree['entity_id'], tree_source_id=tree['source_tree_id'],
                                    owner_skill=dict(entity_id=tree['owner_entity_id'], name=tree['name'], kind='skill'),
                                    source_level=20, nodes=nodes, points_total=len(nodes), node_entries=len(nodes), status='resolved')]
    if skill=='fr11mv':
        passive = spec['passive_tree']
        passive['nodes'] = nodes_for(passive['tree']['entity_id'], {51, 71, 74})
        gear_context = dict(level=100, class_id=character['id'], mastery=character['masteries'].index(mastery), legacy=True)
        for slot, unique in (('weapon1', 438), ('feet', 443)):
            item = request('/api/make-item', dict(definition=f'item:letools:uniqueList.uniques:{unique}',
                           slot=slot, ir=[128]*8, ur=[128]*8, **gear_context))
            spec['equipment']['slots'].append(dict(slot=slot, instance=item))
        blades = request('/api/items?'+urlencode(dict(slot='weapon2', q='Katana', kind='base',
                                                      **dict(gear_context, legacy='true'))))
        blade = next(item for item in blades if item['name']=='Katana')
        item = request('/api/make-item', dict(definition=blade['id'], slot='weapon2', ir=[128]*8,
                      affixes=[dict(id=77, tier=6, roll=128, channel='normal')], **gear_context))
        spec['equipment']['slots'].append(dict(slot='weapon2', instance=item))
    config = request('/api/import', dict(document=spec, name='Imported synthetic '+tree['name']))
    config['conditions']['main_skill'] = skill
    config = request('/api/save', config)
    started = request('/api/calculate', dict(id=config['id'], version=config['version'],
                                           client_session_id='release-smoke', client_edit_revision=1))
    keys = dict(id=config['id'], evaluation=started['evaluation_id'])
    query = '?'+urlencode(keys)
    for _ in range(240):
        status = request('/api/calculation'+query)
        if status['status'] not in ('queued', 'running'):
            break
        time.sleep(0.25)
    if status['status'] != 'completed':
        directory = storage / config['id'] / 'evaluations' / keys['evaluation']
        diagnostic = next((file.read_text(encoding='utf-8') for file in
                           (directory/'failure.json', directory/'plan-diagnostics.json') if file.is_file()), '')
        raise AssertionError(f"{skill}: {status['status']}: {status['message']} {diagnostic[:2600]}")
    assert math.isfinite(status['dps']) and status['dps'] > 0, status
    return keys, query, status


def check(root):
    scratch = root/'.scratch'
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='timeline-smoke-', dir=scratch) as directory:
        storage = Path(directory)
        with editor(root, storage) as request:
            catalog = request('/api/bootstrap')
            for skill in ('bh2', 'fr11mv'):
                keys, query, status = calculate(request, catalog, storage, skill)
                report = request(status['report_url'], html=True)
                assert 'id="tab-timeline-mode"' in report
                assert '/timeline-assets/app.js' in request('/timeline'+query, html=True)
                assert 'after_skill' in request('/timeline-assets/app.js', html=True)
                document = request('/api/timeline/bootstrap'+query)
                document['settings'].update(stop_cast_s=15, observe_until_s=18)
                for track in document['tracks']:
                    if track.get('auto'):
                        track['auto']['end_s'] = 15
                if skill == 'fr11mv':
                    document['tracks'] = [track for track in document['tracks'] if track['skill_id'] not in ('sb44eQ','fw3d')]
                    document['tracks'].extend([dict(skill_id='sb44eQ', manual_times_s=[0]),
                                               dict(skill_id='fw3d', manual_times_s=[], auto=dict(mode='after_skill', after_skill_id='sb44eQ'))])
                payload = dict(keys, document=document)
                result = request('/api/timeline/simulate', payload)
                damage = result['summary']['observed_damage']
                assert damage > 0 and result['curves']['sample_times_s']
                if skill == 'fr11mv':
                    prereq = next(cast for cast in result['casts'] if cast['skill_id']=='sb44eQ')
                    assert any(cast['skill_id']=='fw3d' and cast.get('followed_cast_id')==prereq['cast_id']
                               and cast['start_s']==prereq['activation_s'] for cast in result['casts'])
                saved = request('/api/timeline/save', payload)
                shown = request('/api/calculation'+query)['timeline']
                assert saved['run_id']==shown['run_id'] and shown['damage']==damage and not shown['stale']
                reopened = request('/api/timeline/bootstrap'+query)
                assert reopened['tracks']==document['tracks']
                print(skill, 'report → schedule → simulate → save → reopen passed', flush=True)


def check_report_gate(root):
    from copy import deepcopy
    from types import SimpleNamespace

    sys.path[:0] = [str(root/'tools/bd_editor'), str(root/'tools/phase3/src')]
    from timeline import timeline_available
    from le_calc.plan_v4 import render_report_v6

    # An ordinary report retains its overview when the editor does not attach a timeline URL.
    result = dict(schema='le-dps-result-v6', subject=dict(main_ability_id='v01cv'), report_details={})
    workspace = SimpleNamespace(root=root)
    assert not timeline_available(workspace, {}, result)
    assert 'id="tab-timeline-mode"' not in render_report_v6(deepcopy(result), {'read_only': True})
    print('unsupported main skill: timeline gate closed; ordinary report renders', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    root = parser.parse_args().root.resolve()
    check(root)
    check_report_gate(root)
