"""Read timing facts only for the dataset bound to the editor."""
from functools import lru_cache
import json


@lru_cache(maxsize=4)
def _load(path, modified_ns, dataset_id):
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema') != 'le-skill-timing-v1' or data['dataset']['dataset_id'] != dataset_id:
        return {}
    return {row['source_skill_id']: row for row in data['skills']}


def skill_timings(workspace):
    path = workspace.root/'tools/phase3/rules/skill-timing-v1.json'
    if not path.is_file():
        return {}
    return _load(path, path.stat().st_mtime_ns, workspace.catalog.dataset_id)
