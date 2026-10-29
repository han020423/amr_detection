"""새26m 실험의 데이터/옵션 고정, 계열 확인, 보고서 격리를 검사한다."""
import copy
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import torch
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import compare_yolo11m_v1 as runner


class Yolo26mTests(unittest.TestCase):
    def setUp(self):
        self.config = yaml.safe_load((ROOT/'configs/yolo26m_comparison_v1.yaml').read_text(encoding='utf-8'))

    def test_actual_11s_options_are_preserved(self):
        source = yaml.safe_load(runner.resolve(self.config['baseline_args']).read_text(encoding='utf-8'))
        actual = runner.training_args(self.config)
        for key, value in source.items():
            if key not in ('model', 'mode', 'save_dir', 'project', 'name'):
                self.assertEqual(actual[key], value, key)
        self.assertEqual((actual['epochs'],actual['batch'],actual['imgsz'],actual['seed']), (30,32,640,42))
        self.assertEqual((actual['lr0'],actual['optimizer'],actual['warmup_bias_lr']), (.0005,'AdamW',.1))
        self.assertFalse(actual['resume'])

    def test_new_coco_weight_and_outputs(self):
        self.assertEqual(self.config['initial_weight'], 'weights/pretrained/yolo26m.pt')
        self.assertEqual(self.config['model_family'], 'yolo26')
        self.assertEqual(self.config['model_name'], 'yolo26m')
        for config_file in ('yolo11m_comparison_v1.yaml', 'yolo11m_warmup0_v1.yaml'):
            old = yaml.safe_load((ROOT/'configs'/config_file).read_text(encoding='utf-8'))
            for key in ('output','run_name','report_dir','artifact_dir'):
                self.assertNotEqual(self.config[key], old[key])
        self.assertTrue(self.config['defer_int8'])
        with self.assertRaises(RuntimeError):
            runner.convert(self.config)

    def test_no_hyperparameter_sweep_is_silently_added(self):
        bad = copy.deepcopy(self.config)
        bad['training_overrides'] = {'lr0': .001}
        with self.assertRaises(ValueError):
            runner.training_args(bad)

    def test_resume_rejects_wrong_model_family(self):
        expected = {'epochs':30,'batch':32,'resume':False}
        run = ROOT/'runs/test26m_resume'
        ema = SimpleNamespace(yaml={'scale':'m','yaml_file':'yolo26m.yaml'}, names=list(range(5)),
                              state_dict=lambda: {'weight':torch.tensor(1.)})
        checkpoint = dict(epoch=0, optimizer={'state':{0:{'step':1}},'param_groups':[{}]},
                          ema=ema, updates=1, scaler={'scale':512.},
                          train_args=dict(expected, save_dir=str(run)))
        self.assertEqual(runner.validate_resume_checkpoint(checkpoint,expected,run,'yolo26'),1)
        with self.assertRaises(RuntimeError):
            runner.validate_resume_checkpoint(checkpoint,expected,run,'yolo11')

    def test_report_uses_26m_and_preserves_existing_block(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'reports').mkdir()
            report = root/'reports/project_report.md'
            original = '<!-- YOLO11M_COMPARISON_V1_START -->\noriginal\n<!-- YOLO11M_COMPARISON_V1_END -->\n'
            report.write_text(original,encoding='utf-8')
            config = copy.deepcopy(self.config)
            config['output'] = str(root/'runs')
            config['report_dir'] = str(root/'reports/new26m')
            with patch.object(runner,'ROOT',root):
                runner.write_report(config)
            content = report.read_text(encoding='utf-8')
            self.assertIn(original.strip(),content)
            self.assertIn('YOLO26M_COMPARISON_V1_START',content)
            self.assertIn('COCO YOLO26m',content)
            self.assertIn('YOLO26m',(Path(config['report_dir'])/'결과.txt').read_text(encoding='utf-8'))

    def test_dual_training_head_does_not_require_end2end_inference_flag(self):
        head = SimpleNamespace(one2one_cv2=object(), one2one_cv3=object(), reg_max=1)
        actual = SimpleNamespace(yaml={'yaml_file':'yolo26m.yaml','scale':'m','end2end':True},
                                 names=runner.baseline.NAMES, model=[head], end2end=False)
        result = runner.verify_model_structure(actual,self.config)
        self.assertTrue(result['dual_head'])
        self.assertFalse(result['inference_end2end'])
        head.one2one_cv2 = None
        with self.assertRaises(RuntimeError):
            runner.verify_model_structure(actual,self.config)


if __name__ == '__main__':
    unittest.main()
