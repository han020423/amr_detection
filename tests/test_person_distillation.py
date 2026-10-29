"""사람 class 매핑/영역 제한/gradient/학생 추출 검사. 탐지 정확도 평가는 별도이다."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

import torch
from ultralytics import YOLO
from ultralytics.cfg import get_cfg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from person_distillation import (PersonDistillationModel, export_student, feature_loss,
                                 person_id, person_weights, response_loss)


class LossTests(unittest.TestCase):
    def test_names_not_numeric_assumption(self):
        self.assertEqual(person_id({3: "person", 0: "truck"}), 3)
        self.assertEqual(person_id(["cart", "person"]), 1)
        for names in ({0: "truck"}, {0: "person", 1: "person"}):
            with self.assertRaises(ValueError):
                person_id(names)

    def test_mask_uses_person_not_other_classes(self):
        logits = torch.tensor([[[-4., 4., 4.], [10., 10., 10.]]])
        anchors = torch.tensor([[.5, .5], [.6, .5], [.95, .95]])
        batch = {"cls": torch.tensor([[4.]]), "batch_idx": torch.tensor([0.]),
                 "bboxes": torch.tensor([[.5, .5, .4, .4]])}
        weights = person_weights(logits, 0, 4, anchors, batch, .25)
        self.assertEqual(weights[0, 0], 0)  # 다른 클래스의 높은 점수는 영향 없음
        self.assertGreater(weights[0, 1], .9)
        self.assertEqual(weights[0, 2], 0)  # 교사의 person 고신뢰도여도 GT 밖은 제외

    def test_no_person_gt_has_no_distill(self):
        logits = torch.full((2, 80, 3), 5.)
        batch = {"cls": torch.tensor([[2.]]), "batch_idx": torch.tensor([0.]),
                 "bboxes": torch.tensor([[.5, .5, 1., 1.]])}
        weights = person_weights(logits, 0, 4, torch.rand(3, 2), batch, .25)
        self.assertEqual(float(weights.sum()), 0.)

    def test_empty_labels_supported(self):
        batch = {"cls": torch.empty(0, 1), "batch_idx": torch.empty(0), "bboxes": torch.empty(0, 4)}
        weights = person_weights(torch.ones(2, 80, 3), 0, 4, torch.rand(3, 2), batch, .25)
        self.assertEqual(float(weights.sum()), 0.)

    def test_response_same_probability_zero(self):
        student = torch.zeros(2, 5, 4, requires_grad=True)
        teacher = torch.zeros(2, 80, 4)
        loss = response_loss(student, teacher, 4, 0, torch.ones(2, 4))
        self.assertAlmostEqual(float(loss), 0., places=6)

    def test_response_only_student_person_gradient(self):
        student = torch.zeros(1, 5, 4, requires_grad=True)
        teacher = torch.full((1, 80, 4), 3., requires_grad=True)
        loss = response_loss(student, teacher, 4, 0, torch.ones(1, 4))
        loss.backward()
        self.assertIsNone(teacher.grad)
        self.assertGreater(float(student.grad[:, 4].abs().sum()), 0.)
        self.assertEqual(float(student.grad[:, :4].abs().sum()), 0.)

    def test_response_zero_weights_zero_loss_gradient(self):
        student = torch.zeros(1, 5, 4, requires_grad=True)
        loss = response_loss(student, torch.ones(1, 80, 4), 4, 0, torch.zeros(1, 4))
        loss.backward()
        self.assertEqual(float(loss), 0.)
        self.assertEqual(float(student.grad.abs().sum()), 0.)

    def test_feature_equal_direction_zero(self):
        tensor = torch.ones(1, 3, 2, 2)
        loss = feature_loss([tensor], [tensor * 4], torch.ones(1, 4))
        self.assertAlmostEqual(float(loss), 0., places=6)

    def test_feature_mask_excludes_background(self):
        teacher = torch.ones(1, 2, 1, 2)
        student = teacher.clone()
        student[:, :, :, 1] *= -1
        student.requires_grad_()
        loss = feature_loss([student], [teacher], torch.tensor([[1., 0.]]))
        loss.backward()
        self.assertAlmostEqual(float(loss), 0., places=6)
        self.assertEqual(float(student.grad[:, :, :, 1].abs().sum()), 0.)

    def test_feature_shape_mismatch_fails(self):
        with self.assertRaises(ValueError):
            feature_loss([torch.ones(1, 2, 2, 2)], [torch.ones(1, 3, 2, 2)], torch.ones(1, 4))

    def test_extreme_logits_finite(self):
        student = torch.full((1, 5, 2), -100., requires_grad=True)
        teacher = torch.full((1, 80, 2), 100.)
        loss = response_loss(student, teacher, 4, 0, torch.ones(1, 2))
        self.assertTrue(torch.isfinite(loss))
        loss.backward()
        self.assertTrue(torch.isfinite(student.grad).all())


class ActualModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.student = YOLO(str(ROOT / "artifacts/AMR_PT_Depth_Test/epoch22.pt")).model.float()
        cls.student.args = get_cfg(overrides={"imgsz": 64})
        for parameter in cls.student.parameters():
            parameter.requires_grad = True
        cls.teacher = ROOT / "weights/pretrained/yolo11s.pt"

    def test_constructor_preserves_torch_rng(self):
        torch.manual_seed(44)
        before = torch.get_rng_state()
        model = PersonDistillationModel(str(self.teacher), deepcopy(self.student))
        self.assertTrue(torch.equal(before, torch.get_rng_state()))
        self.assertEqual(model.teacher_person_id, 0)
        self.assertEqual(model.student_person_id, 4)
        self.assertFalse(any(p.requires_grad for p in model.teacher_model.parameters()))
        self.assertFalse(model.teacher_model.training)

    def test_actual_loss_student_only_gradient(self):
        model = PersonDistillationModel(str(self.teacher), deepcopy(self.student)).train()
        batch = {"img": torch.zeros(2, 3, 64, 64), "cls": torch.tensor([[4.]]),
                 "bboxes": torch.tensor([[.5, .5, .5, .8]]), "batch_idx": torch.tensor([0.])}
        loss, items = model(batch)
        self.assertEqual(len(loss), 4)
        self.assertIn("dis_loss", items)
        self.assertTrue(torch.isfinite(loss).all())
        loss.sum().backward()
        self.assertFalse(any(p.grad is not None for p in model.teacher_model.parameters()))
        self.assertTrue(any(p.grad is not None and torch.count_nonzero(p.grad) > 0
                            for p in model.student_model.parameters()))

    def test_export_is_plain_detection_model(self):
        model = PersonDistillationModel(str(self.teacher), deepcopy(self.student)).eval()
        model._remove_feature_hooks()
        model.teacher_model = None
        with tempfile.TemporaryDirectory(prefix="person_distill_test_") as directory:
            source, target = Path(directory)/"wrapped.pt", Path(directory)/"student.pt"
            torch.save({"ema": model, "model": None, "train_args": vars(self.student.args)}, source)
            export_student(source, target)
            loaded = YOLO(str(target))
            self.assertFalse(hasattr(loaded.model, "teacher_model"))
            self.assertEqual(loaded.names, self.student.names)
            self.assertEqual(sum(p.numel() for p in loaded.model.parameters()),
                             sum(p.numel() for p in self.student.parameters()))
            self.assertFalse(any(module._forward_hooks for module in loaded.model.modules()))
            with self.assertRaises(FileExistsError):
                export_student(source, target)

    def test_validation_loss_accumulates_like_official_validator(self):
        """실패 원인 재현: train scalar 버퍼에 eval [1]을 더하면 충돌한다.

        preds 제공/미제공 두 검증 경로와 여러 batch 누적을 모두 검사한다.
        교사 forward가 검증 중 실행되면 실패시켜 학습 전용 원칙도 확인한다.
        """
        model = PersonDistillationModel(str(self.teacher), deepcopy(self.student)).train()
        batch = {"img": torch.zeros(2, 3, 64, 64), "cls": torch.tensor([[4.]]),
                 "bboxes": torch.tensor([[.5, .5, .5, .8]]), "batch_idx": torch.tensor([0.])}
        with torch.no_grad():
            _, train_items = model(batch)
            accumulated = {key: torch.zeros_like(value) for key, value in train_items.items()}
            model.eval()
            def reject_teacher(*args):
                raise AssertionError("검증 단계에서 교사를 실행하면 안 됨")
            hook = model.teacher_model.register_forward_pre_hook(reject_teacher)
            try:
                for provided in (False, True):
                    preds = model(batch["img"]) if provided else None
                    losses, items = model.loss(batch, preds)
                    self.assertEqual(losses.shape, torch.Size([4]))
                    self.assertEqual(set(items), set(train_items))
                    for key, value in items.items():
                        self.assertEqual(value.shape, accumulated[key].shape)
                        accumulated[key] += value  # 실제 Validator가 실패했던 연산
                    self.assertEqual(items["dis_loss"].ndim, 0)
                    self.assertEqual(float(items["dis_loss"]), 0.)
                    self.assertTrue(torch.isfinite(losses).all())
            finally:
                hook.remove()


if __name__ == "__main__":
    unittest.main()
