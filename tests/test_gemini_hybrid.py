"""실카메라 없이도 두 모델 역할 분리와 기존 깊이/추적 연결을 검증한다.

가짜 모델은 클래스 병합 규칙의 단위 검사에만 사용한다. 실제 PT 추론과
카메라 수신 확인은 이 테스트와 구분하여 별도로 실행/기록한다.
기존 RGB-D/BoT-SORT 전체 회귀 검사도 새 복사본에 연결해 재사용한다.
"""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import torch
from ultralytics.engine.results import Results

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "artifacts/AMR_PT_Depth_Hybrid_Test/detect.py"
SPEC = importlib.util.spec_from_file_location("gemini_hybrid", MODULE_PATH)
detect = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(detect)


class HybridTests(unittest.TestCase):
    def test_modes_and_original_defaults(self):
        args = detect.parse_args([])
        self.assertFalse(args.baseline)
        self.assertEqual((args.conf, args.max_depth, args.device), (.25, 20., "auto"))
        self.assertTrue(detect.parse_args(["--baseline"]).baseline)

    def test_actual_names_decide_person_id(self):
        self.assertEqual(detect.GeminiHybridDetector.find_person({0: "AMR", 7: "person"}), 7)
        for names in ({0: "AMR"}, {0: "person", 4: "person"}):
            with self.assertRaises(ValueError):
                detect.GeminiHybridDetector.find_person(names)

    def test_merge_removes_fine_person_preserves_others_and_inputs(self):
        fine = torch.tensor([[0, 0, 10, 10, .8, 0], [3, 4, 13, 14, .9, 4]])
        coco = torch.tensor([[2, 2, 12, 12, .7, 0], [30, 30, 40, 40, .9, 2]])
        before_fine, before_coco = fine.clone(), coco.clone()
        merged = detect.merge_boxes(fine, coco, 4, 0)
        self.assertTrue(torch.equal(merged[0], fine[0]))
        self.assertEqual(merged[:, 5].tolist(), [0, 4])
        self.assertAlmostEqual(float(merged[1, 4]), .7, places=5)
        self.assertTrue(torch.equal(fine, before_fine))
        self.assertTrue(torch.equal(coco, before_coco))

    def test_empty_person_does_not_restore_fine_person(self):
        fine = torch.tensor([[0, 0, 10, 10, .8, 4]])
        self.assertEqual(detect.merge_boxes(fine, torch.empty((0, 6)), 4, 0).shape, (0, 6))
        self.assertEqual(detect.merge_boxes(torch.empty((0, 6)), torch.empty((0, 6)), 4, 0).shape, (0, 6))

    def test_same_image_options_and_coco_only_filter(self):
        color = np.zeros((128, 128, 3), dtype=np.uint8)
        calls = []
        def branch(label, names, rows):
            def predict(image, **options):
                calls.append((label, image, options))
                return [Results(orig_img=image, path="camera", names=names,
                                boxes=torch.tensor(rows, dtype=torch.float32))]
            return SimpleNamespace(names=names, predict=predict)
        model = detect.GeminiHybridDetector(
            branch("fine", detect.EXPECTED_CLASSES, [[5, 5, 60, 100, .9, 4], [1, 1, 80, 80, .8, 0]]),
            branch("coco", {7: "person", 0: "other"}, [[10, 20, 70, 100, .95, 7]]))
        result = model.predict(color, conf=.1, imgsz=640, rect=False, device="cpu")[0]
        self.assertTrue(all(call[1] is color for call in calls))
        self.assertNotIn("classes", calls[0][2])
        self.assertEqual(calls[1][2]["classes"], [7])
        self.assertEqual(calls[0][2]["conf"], calls[1][2]["conf"])
        self.assertEqual(result.names, detect.EXPECTED_CLASSES)
        self.assertEqual(result.boxes.cls.tolist(), [0, 4])
        args = detect.parse_args([])
        items = detect.collect_detections(result, color, np.full((128, 128), 2.), args,
                                          None, detect.new_tracking_state(), 100000)
        self.assertEqual([item["detector_source"] for item in items], ["FT", "COCO"])
        self.assertEqual(items[1]["depth"]["z_m"], 2.)

    def test_baseline_does_not_load_coco(self):
        fake = SimpleNamespace(task="detect", names=detect.EXPECTED_CLASSES)
        with patch.object(detect, "YOLO", return_value=fake) as load:
            self.assertIs(detect.load_model(baseline=True), fake)
        self.assertEqual(load.call_count, 1)

    def test_missing_coco_fails_instead_of_silent_baseline(self):
        fake = SimpleNamespace(task="detect", names=detect.EXPECTED_CLASSES)
        with patch.object(detect, "YOLO", return_value=fake), \
             patch.object(detect, "COCO_WEIGHT", MODULE_PATH.parent / "absent.pt"):
            with self.assertRaises(FileNotFoundError):
                detect.load_model()


def load_tests(loader, tests, pattern):
    """기존 테스트를 수정하지 않고 새 복사본에도 같은 거리/추적 검사를 적용한다."""
    spec = importlib.util.spec_from_file_location("hybrid_depth_regression", ROOT / "tests/test_gemini_depth_detect.py")
    regression = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(regression)
    regression.detect = detect
    regression.MODULE_PATH = MODULE_PATH
    tests.addTests(loader.loadTestsFromModule(regression))
    return tests


if __name__ == "__main__":
    unittest.main()
