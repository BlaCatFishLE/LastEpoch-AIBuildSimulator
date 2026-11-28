from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from skilltimeline.le_bridge import freeze_configuration, inspect_project


class LEBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.document = dict(name='当前配置', version=7, conditions=dict(main_skill='alpha'),
                             build_spec=dict(specializations=[dict(tree=dict(entity_id='tree:skill:alpha', name='Alpha'))]))
        self.path = self.root / 'data/editor-workspace/current/current.json'
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps(self.document, ensure_ascii=False), encoding='utf-8')

    def test_inventory_only_exposes_undeleted_current_choices(self):
        deleted = self.root / 'data/editor-workspace/deleted/current.json'
        deleted.parent.mkdir(parents=True)
        deleted.write_text(json.dumps(dict(self.document, deleted_at='2026-11-15')), encoding='utf-8')
        rows = inspect_project(self.root)['configurations']
        self.assertEqual([r['config_id'] for r in rows], ['current'])
        self.assertEqual(rows[0]['configured_main_skill'], 'alpha')
        self.assertEqual(rows[0]['skills'][0]['skill_id'], 'alpha')

    def test_frozen_bytes_survive_source_edits_and_cannot_be_overwritten(self):
        original = self.path.read_bytes()
        output = self.root / 'pilot'
        request = freeze_configuration(self.root, 'current', 'alpha', output)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(request['source_sha256'], sha256(original).hexdigest())
        self.path.write_text(json.dumps(dict(self.document, version=8)), encoding='utf-8')
        self.assertEqual((output / 'config.json').read_bytes(), original)
        self.assertFalse(request['calculation_completed'])
        with self.assertRaises(FileExistsError):
            freeze_configuration(self.root, 'current', 'alpha', output)
        self.assertEqual((output / 'config.json').read_bytes(), original)

    def test_absent_skill_does_not_freeze_an_unrelated_input(self):
        output = self.root / 'pilot'
        with self.assertRaisesRegex(ValueError, '专精'):
            freeze_configuration(self.root, 'current', 'other', output)
        self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
