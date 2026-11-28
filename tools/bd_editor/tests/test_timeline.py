import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from timeline import saved_status,TimelineMode


class SavedTimelineTests(unittest.TestCase):
    def test_changed_build_keeps_schedule_but_rebinds_source_parameters(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);(root/'timeline').mkdir()
            old=dict(skills={'main':{'damage':100}},settings={'stop_cast_s':12},tracks=[{'manual_times_s':[1,4]}],le_buff_windows=[])
            (root/'timeline/current.json').write_text(json.dumps(dict(document_key='old',document=old)),encoding='utf-8')
            workspace=SimpleNamespace(root=root,config_path=lambda _:root)
            mode=TimelineMode(workspace,None)
            provider=SimpleNamespace(base=dict(skills={'main':{'damage':200}},settings={},tracks=[]),result={'report_details':{'loops':[{'windows':[{'window_s':30}]}]}})
            mode.provider=lambda *_:(provider,{'document_key':'new'})
            document=mode.bootstrap('config','evaluation')
            self.assertEqual(document['skills']['main']['damage'],200)
            self.assertEqual(document['settings']['stop_cast_s'],12)
            self.assertEqual(document['tracks'],old['tracks'])

    def test_saved_result_is_bound_to_semantic_build_and_conditions(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);(root/'timeline').mkdir()
            workspace=SimpleNamespace(config_path=lambda _:root)
            self.assertIsNone(saved_status(workspace,'config','a'))
            (root/'timeline/current.json').write_text(json.dumps(dict(document_key='a',summary=dict(damage=100,dps=10))),encoding='utf-8')
            self.assertFalse(saved_status(workspace,'config','a')['stale'])
            self.assertTrue(saved_status(workspace,'config','b')['stale'])
            self.assertEqual(saved_status(workspace,'config','b')['damage'],100)
