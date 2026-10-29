"""단일 HAR 전달본의 전처리·복원기·기본값을 기존 검증 코드와 비교한다."""

import importlib.util
from pathlib import Path
import unittest

import numpy as np
from scripts.evaluate_hailo_yolo import decode_heads
from scripts.predict_har import prepare_frame, restore_boxes

SOURCE = Path(__file__).resolve().parents[1] / "artifacts/AMR_HAR_Test/detect_har.py"
spec = importlib.util.spec_from_file_location("standalone_har_detect", SOURCE)
detect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(detect)


class StandaloneHarTests(unittest.TestCase):
    def test_model_beside_code(self):
        self.assertEqual(detect.WEIGHT, SOURCE.with_name("amr_yolo11s_quantized.har"))

    def test_cpu_is_default_gpu_is_explicit(self):
        self.assertEqual(detect.parse_args([]).device, "cpu")
        self.assertEqual(detect.parse_args(["--device", "gpu"]).device, "gpu")

    def test_file_and_camera_do_not_mix(self):
        with self.assertRaises(SystemExit):
            detect.parse_args(["--source", "x.jpg", "--camera", "/dev/video6"])

    def test_headless_camera_needs_stop(self):
        with self.assertRaises(SystemExit):
            detect.parse_args(["--headless"])

    def test_preprocessing_parity(self):
        frame = np.zeros((200, 500, 3), dtype=np.uint8)
        frame[:, :, 0] = 100
        frame[:, :, 2] = 200
        actual, transform = detect.prepare_frame(frame, 640)
        expected, expected_transform = prepare_frame(frame, 640)
        np.testing.assert_array_equal(actual, expected)
        self.assertEqual(transform, expected_transform)
        self.assertEqual(int(actual.max()), 200)

    def test_restore_parity(self):
        boxes = np.array([[30, 200, 600, 400, 0.8, 2]], dtype=np.float32)
        np.testing.assert_array_equal(detect.restore_boxes(boxes, (1.28, 0, 192), (200, 500, 3)),
                                      restore_boxes(boxes, (1.28, 0, 192), (200, 500, 3)))

    def test_raw_decoder_parity(self):
        values = [np.zeros(h["shape_nchw"], dtype=np.float32) for h in detect.EXPORT["heads"]]
        actual = detect.decode_heads(values, detect.EXPORT["heads"], 16, 5)
        expected = decode_heads(values, detect.EXPORT["heads"], 16, 5)
        np.testing.assert_array_equal(actual, expected)
        self.assertEqual(actual.shape, (1, 9, 8400))


if __name__ == "__main__":
    unittest.main()
