"""Hailo raw head의 DFL 거리와 sigmoid 복원 기본식을 검사한다."""

from pathlib import Path
import json
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from evaluate_hailo_yolo import decode_heads, json_numpy, metric_update, save_report


class DecoderTests(unittest.TestCase):
    """실제 3개 stride·5개 클래스 구조의 간단한 수치 경계 사례를 확인한다."""

    def test_uniform_bins_and_zero_logits(self):
        """균등한 16-bin 분포의 거리는 7.5, logit 0의 확률은 0.5이다."""
        values, heads = [], []
        for stride, size in ((8, 80), (16, 40), (32, 20)):
            values.extend((np.zeros((1, 64, size, size), np.float32), np.zeros((1, 5, size, size), np.float32)))
            heads.extend(({"kind": "box_distribution", "stride": stride}, {"kind": "class_logits", "stride": stride}))
        output = decode_heads(values, heads, 16, 5)
        self.assertEqual(output.shape, (1, 9, 8400))
        np.testing.assert_allclose(output[0, :4, 0], [4, 4, 120, 120])
        np.testing.assert_allclose(output[0, :4, 6400], [8, 8, 240, 240])
        np.testing.assert_allclose(output[0, :4, 8000], [16, 16, 480, 480])
        np.testing.assert_allclose(output[:, 4:], 0.5)

    def test_empty_frame_and_perfect_match(self):
        """빈 장면과 정확히 일치하는 bbox가 기본 매칭/AP API에서 처리되는지 확인한다."""
        import torch
        from ultralytics.utils.metrics import DetMetrics
        metric = DetMetrics(names={0: "person"})
        metric_update(metric, torch.empty((0, 6)), np.empty((0, 5), np.float32), Path("empty.jpg"))
        prediction = torch.tensor([[10, 20, 50, 80, 0.99, 0]], dtype=torch.float32)
        ground_truth = np.array([[0, 10, 20, 50, 80]], dtype=np.float32)
        metric_update(metric, prediction, ground_truth, Path("positive.jpg"))
        metric.process(plot=False)
        for value in metric.mean_results():
            self.assertGreater(float(value), 0.99)
        # 실제 summary 반환형을 저장해 이번 int64 저장 실패를 재현/방지한다.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metric.json"
            save_report(path, {"classes": metric.summary(decimals=6)})
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(saved["classes"]), 1)
            self.assertFalse(path.with_suffix(".json.tmp").exists())

    def test_numpy_json_types(self):
        """NumPy 정수/실수/배열은 문자열이 아닌 JSON 숫자로 보존한다."""
        encoded = json.dumps({"images": np.int64(16), "score": np.float32(0.5),
                              "counts": np.array([1, 2], dtype=np.int64)}, default=json_numpy)
        saved = json.loads(encoded)
        self.assertIs(type(saved["images"]), int)
        self.assertIs(type(saved["score"]), float)
        self.assertEqual(saved["counts"], [1, 2])
        with self.assertRaises(TypeError):
            json.dumps({"unsupported": object()}, default=json_numpy)

    def test_reject_nonfinite_report(self):
        """NaN 지표를 정상 결과로 기록하지 않고 기존 성공 보고서를 보존한다."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metric.json"
            save_report(path, {"status": "previous"})
            with self.assertRaises(ValueError):
                save_report(path, {"score": np.float32(np.nan)})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"status": "previous"})


if __name__ == "__main__":
    unittest.main()
