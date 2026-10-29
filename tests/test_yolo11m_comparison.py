"""모델 크기 비교에서 학습률·배치·증강 등이 함께 바뀌지 않는지 검사한다."""
import sys
import copy
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from compare_yolo11m_v1 import training_args, resolve, check_finite_loss, validate_resume_checkpoint, completed_epochs, convert, controlled_change


class MatchedTrainingTests(unittest.TestCase):
    def setUp(self):
        self.config = yaml.safe_load((ROOT/'configs/yolo11m_comparison_v1.yaml').read_text(encoding='utf-8'))

    def test_only_model_and_output_location_change(self):
        original = yaml.safe_load(resolve(self.config['baseline_args']).read_text(encoding='utf-8'))
        actual = training_args(self.config)
        for key, value in original.items():
            if key not in ('model','mode','save_dir','project','name'):
                self.assertEqual(actual[key], value, key)
        self.assertEqual(actual['project'], str(resolve(self.config['output'])))
        self.assertEqual(actual['name'], self.config['run_name'])
        self.assertNotIn('model', actual)

    def test_new_initial_model_is_not_trained_11s(self):
        self.assertEqual(resolve(self.config['initial_weight']).name, 'yolo11m.pt')
        self.assertFalse(training_args(self.config)['resume'])
        self.assertEqual((training_args(self.config)['batch'], training_args(self.config)['seed']), (32,42))

    def test_int8_is_explicitly_deferred(self):
        self.assertTrue(self.config['defer_int8'])
        with self.assertRaisesRegex(RuntimeError, 'INT8 변환 보류'):
            convert(self.config)


class ResumeRegressionTests(unittest.TestCase):
    """1 epoch 뒤 실제로 발생했던 dict 손실 오류와 잘못된 resume를 재현한다."""

    def test_loss_accepts_current_dict_and_previous_tensor(self):
        import torch
        check_finite_loss({'box_loss': torch.tensor(1.2), 'cls_loss': torch.tensor(.8), 'dfl_loss': torch.tensor(1.1)})
        check_finite_loss(torch.tensor([1.2, .8, 1.1]))
        check_finite_loss([1.2, .8, 1.1])

    def test_invalid_loss_is_not_hidden(self):
        import torch
        for loss in ({'box_loss': torch.tensor(float('nan'))}, torch.tensor(float('inf')), {}, None):
            with self.subTest(loss=loss), self.assertRaises(RuntimeError):
                check_finite_loss(loss)

    def checkpoint(self):
        import torch
        expected = {'epochs': 30, 'batch': 32, 'seed': 42, 'resume': False}
        checkpoint = dict(epoch=0, optimizer={'state': {0: {'step': 849}}, 'param_groups': [{}]},
            ema=SimpleNamespace(yaml={'scale': 'm'}, names=list(range(5)), state_dict=lambda: {'weight': torch.tensor(1.)}),
            updates=849, scaler={'scale': 512.}, train_args=dict(expected, save_dir=str(ROOT/'runs/test_resume')))
        return checkpoint, expected, ROOT/'runs/test_resume'

    def test_resume_keeps_total_schedule_and_completed_epoch(self):
        checkpoint, expected, run = self.checkpoint()
        self.assertEqual(validate_resume_checkpoint(checkpoint, expected, run), 1)
        self.assertEqual(expected['epochs'], 30)

    def test_resume_rejects_missing_state_or_changed_training(self):
        original, expected, run = self.checkpoint()
        for key, value in (('optimizer', None), ('ema', None), ('scaler', None), ('epoch', -1), ('epoch', 29)):
            checkpoint = copy.deepcopy(original)
            checkpoint[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(RuntimeError):
                validate_resume_checkpoint(checkpoint, expected, run)
        changed = copy.deepcopy(original)
        changed['train_args']['batch'] = 16
        with self.assertRaisesRegex(RuntimeError, 'batch'):
            validate_resume_checkpoint(changed, expected, run)

    def test_csv_count_wins_over_stale_callback_state(self):
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            self.assertEqual(completed_epochs(run), 0)
            (run/'results.csv').write_text('epoch,time\n1,531.896\n', encoding='utf-8')
            self.assertEqual(completed_epochs(run), 1)


class WarmupAblationTests(unittest.TestCase):
    """새 실험이 기존 모델의 누적 학습이나 다중 옵션 변경이 되지 않게 검사한다."""

    def setUp(self):
        self.config = yaml.safe_load((ROOT/'configs/yolo11m_warmup0_v1.yaml').read_text(encoding='utf-8'))

    def test_only_bias_warmup_changes_against_actual_11m(self):
        args = training_args(self.config)
        self.assertEqual(controlled_change(self.config, args), {'warmup_bias_lr': {'before': .1, 'after': 0.}})
        self.assertEqual((args['lr0'],args['epochs'],args['batch'],args['imgsz'],args['seed']), (.0005,30,32,640,42))

    def test_fresh_coco_and_separate_outputs(self):
        old = yaml.safe_load((ROOT/'configs/yolo11m_comparison_v1.yaml').read_text(encoding='utf-8'))
        self.assertEqual(self.config['initial_weight'], old['initial_weight'])
        self.assertFalse(training_args(self.config)['resume'])
        for key in ('output','run_name','report_dir','artifact_dir'):
            self.assertNotEqual(self.config[key], old[key])
        self.assertTrue(self.config['defer_int8'])
        self.assertNotEqual(self.config['report_marker'], 'YOLO11M_COMPARISON_V1')

    def test_additional_override_is_rejected(self):
        self.config['training_overrides']['lr0'] = .001
        with self.assertRaises(ValueError):
            training_args(self.config)

    def test_unapproved_schedule_change_is_rejected(self):
        args = training_args(self.config)
        args['epochs'] = 60
        with self.assertRaises(ValueError):
            controlled_change(self.config, args)


if __name__ == '__main__':
    unittest.main()
