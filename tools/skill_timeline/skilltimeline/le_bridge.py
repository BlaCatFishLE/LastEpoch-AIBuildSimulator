"""Read current LE editor choices and freeze explicitly selected pilot inputs.

This module does not evaluate damage or infer game mechanics.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys


def _configurations(root):
    for path in sorted((Path(root) / 'data/editor-workspace').glob('*/current.json')):
        raw = path.read_bytes()
        document = json.loads(raw.decode('utf-8-sig'))
        if not document.get('deleted_at'):
            yield path, raw, document


def _skills(document):
    result = []
    for specialization in document.get('build_spec', {}).get('specializations', []):
        tree = specialization.get('tree', {})
        entity_id = tree.get('entity_id', '')
        result.append(dict(skill_id=entity_id.rsplit(':', 1)[-1], name=tree.get('name'), tree_ref=entity_id))
    return result


def inspect_project(root):
    """Return current, undeleted editor choices without selecting a skill."""
    return dict(schema='skilltimeline-le-candidates-v1', configurations=[
        dict(config_id=path.parent.name, name=d.get('name'), version=d.get('version'),
             source_sha256=sha256(raw).hexdigest(),
             configured_main_skill=(d.get('conditions') or {}).get('main_skill'),
             conditions=d.get('conditions'), skills=_skills(d))
        for path, raw, d in _configurations(root)])


def freeze_configuration(root, config_id, skill_id, output):
    """Copy the chosen current input; never reuse a historical evaluation by default."""
    chosen = next((entry for entry in _configurations(root) if entry[0].parent.name == config_id), None)
    if chosen is None:
        raise ValueError('找不到该未删除配置，请先运行 inspect-le')
    path, raw, document = chosen
    skill = next((s for s in _skills(document) if s['skill_id'] == skill_id), None)
    if skill is None:
        raise ValueError('所选主技能不在该构筑的专精列表中')
    request = dict(schema='skilltimeline-le-pilot-request-v1', config_id=config_id,
                   config_version=document.get('version'), config_name=document.get('name'),
                   main_skill=skill, source_ref=path.relative_to(Path(root)).as_posix(),
                   source_sha256=sha256(raw).hexdigest(), frozen_config_ref='config.json',
                   configured_main_skill=(document.get('conditions') or {}).get('main_skill'),
                   status='input_frozen', calculation_completed=False)
    output = Path(output)
    # Each pilot gets a new directory; existing frozen inputs remain immutable.
    output.mkdir(parents=True, exist_ok=False)
    (output / 'config.json').write_bytes(raw)
    (output / 'request.json').write_text(json.dumps(request, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return request


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='读取与冻结真实接入所选配置；不计算伤害')
    sub = parser.add_subparsers(dest='command', required=True)
    inspect = sub.add_parser('inspect-le')
    inspect.add_argument('--root', type=Path, required=True)
    freeze = sub.add_parser('freeze-le')
    freeze.add_argument('--root', type=Path, required=True)
    freeze.add_argument('--config', required=True)
    freeze.add_argument('--skill', required=True)
    freeze.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'inspect-le':
            result = inspect_project(args.root)
        else:
            result = freeze_configuration(args.root, args.config, args.skill, args.out)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, ValueError) as error:
        print(json.dumps(dict(error=str(error)), ensure_ascii=False), file=sys.stderr)
        return 2
    return 0
