"""실물 카메라 없이 RGB 선택·클래스 보호·종료 시 자원 해제를 점검한다."""

from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from scripts import predict_camera as camera


class CameraTests(unittest.TestCase):
    """카메라 번호나 과거 taxonomy를 가정하지 않고 이상 입력에서 중단하는지 확인한다."""

    def setUp(self):
        self.names = ["Orbbec Gemini 335L Depth Camera", "Orbbec Gemini 335L RGB Camera"]

    def test_rgb_is_selected_by_actual_name_not_zero(self):
        self.assertEqual(camera.select_camera(self.names, "Gemini 335L RGB", None), 1)

    def test_default_confidence_is_twenty_five_percent_score(self):
        """사용자 요청대로 PT/HAR 표시 임계값을 맞추고 NMS IoU는 유지한다."""
        args = camera.parse_args([])
        self.assertEqual(args.conf, 0.25)
        self.assertEqual(args.iou, 0.70)
        self.assertEqual(camera.parse_args(["--conf", "0.35"]).conf, 0.35)

    def test_rgb_matching_is_case_insensitive(self):
        self.assertEqual(camera.select_camera(self.names, "gemini 335l rgb", None), 1)

    def test_reject_depth_even_with_explicit_index(self):
        with self.assertRaises(ValueError):
            camera.select_camera(self.names, "ignored", 0)

    def test_reject_ambiguous_camera_name(self):
        with self.assertRaises(ValueError):
            camera.select_camera(self.names, "Gemini 335L", None)

    def test_reject_missing_camera_and_bad_index(self):
        for name, index in (("absent", None), ("", None), ("", -1), ("", 2)):
            with self.subTest(name=name, index=index), self.assertRaises(ValueError):
                camera.select_camera(self.names, name, index)

    def test_normalize_actual_names(self):
        self.assertEqual(camera.normalize_names({"1": "person", "0": "cart"}), {0: "cart", 1: "person"})
        self.assertEqual(camera.normalize_names(["cart", "person"]), {0: "cart", 1: "person"})

    def test_reject_invalid_class_ids(self):
        for names in ({1: "person"}, [], {0: ""}, {0: 1}):
            with self.subTest(names=names), self.assertRaises(ValueError):
                camera.normalize_names(names)

    def test_validate_color_frame(self):
        camera.check_frame(np.zeros((10, 20, 3), dtype=np.uint8))
        for frame in (None, np.zeros((10, 20), dtype=np.uint16),
                      np.zeros((10, 20, 3), dtype=np.float32), np.zeros((0, 20, 3), dtype=np.uint8)):
            with self.subTest(frame_type=type(frame)), self.assertRaises(ValueError):
                camera.check_frame(frame)

    def test_require_bounded_headless_run(self):
        with self.assertRaises(SystemExit):
            camera.parse_args(["--headless"])
        self.assertEqual(camera.parse_args(["--headless", "--max-frames", "5"]).max_frames, 5)

    def test_window_close_can_return_negative_or_raise(self):
        with patch.object(camera.cv2, "getWindowProperty", return_value=-1):
            self.assertTrue(camera.window_closed("test"))
        with patch.object(camera.cv2, "getWindowProperty", side_effect=cv2.error("closed")):
            self.assertTrue(camera.window_closed("test"))

    def run_fixture(self, directory, extra):
        """가짜 모델 파일과 두 클래스 결과로 스트림 제어만 테스트한다. 정확도 검사는 아니다."""
        weight = Path(directory) / "weight.pt"
        weight.write_bytes(b"test-only-not-a-real-model")
        data = Path(directory) / "data.yaml"
        data.write_text("nc: 2\nnames: [cart, person]\n", encoding="utf-8")
        args = camera.parse_args(["--weight", str(weight), "--data", str(data), *extra])
        frame = np.zeros((20, 30, 3), dtype=np.uint8)
        capture = Mock()
        capture.isOpened.return_value = True
        capture.set.return_value = True
        capture.read.return_value = (True, frame)
        capture.get.return_value = 30.0
        result = SimpleNamespace(boxes=Mock(), speed={"inference": 1.2}, plot=lambda: frame.copy())
        result.boxes.cls.cpu.return_value.tolist.return_value = [1]
        model = Mock(task="detect")
        model.names = {0: "cart", 1: "person"}
        model.predict.return_value = [result]
        return args, capture, model

    def test_headless_loop_is_bounded_and_releases_camera(self):
        with tempfile.TemporaryDirectory() as folder:
            args, capture, model = self.run_fixture(folder, ["--headless", "--max-frames", "5"])
            report = {}
            with (patch.object(camera, "list_cameras", return_value=self.names),
                  patch.object(camera, "camera_selection", return_value=({"index": 1, "name": self.names[1], "backend": "DSHOW"}, self.names)),
                  patch.object(camera, "resolve_device", return_value="cpu"),
                  patch("ultralytics.YOLO", return_value=model),
                  patch.object(camera.cv2, "VideoCapture", return_value=capture),
                  patch.object(camera.cv2, "imshow") as shown):
                camera.run(args, report)
            capture.release.assert_called_once()
            shown.assert_not_called()
            self.assertEqual(report["frames"], 5)
            self.assertEqual(report["camera"]["index"], 1)
            self.assertEqual(report["status"], "camera_inference_completed")
            self.assertEqual(report["speed_samples_after_three_warmup_frames"], 2)
            self.assertEqual(report["per_class_box_appearances"], {"person": 5})
            self.assertTrue(report["weight_unchanged"])
            self.assertFalse(model.predict.call_args.kwargs["save"])
            self.assertFalse(model.predict.call_args.kwargs["rect"])
            self.assertEqual(model.predict.call_args.kwargs["quantize"], 32)

    def test_failed_capture_releases_handle(self):
        with tempfile.TemporaryDirectory() as folder:
            args, capture, model = self.run_fixture(folder, ["--headless", "--max-frames", "5"])
            capture.read.return_value = (False, None)
            with (patch.object(camera, "list_cameras", return_value=self.names),
                  patch.object(camera, "camera_selection", return_value=({"index": 1, "name": self.names[1], "backend": "DSHOW"}, self.names)),
                  patch.object(camera, "resolve_device", return_value="cpu"),
                  patch("ultralytics.YOLO", return_value=model),
                  patch.object(camera.cv2, "VideoCapture", return_value=capture),
                  self.assertRaises(RuntimeError)):
                camera.run(args, {})
            capture.release.assert_called_once()
            model.predict.assert_not_called()

    def test_q_quits_and_destroys_window(self):
        with tempfile.TemporaryDirectory() as folder:
            args, capture, model = self.run_fixture(folder, [])
            report = {}
            with (patch.object(camera, "list_cameras", return_value=self.names),
                  patch.object(camera, "camera_selection", return_value=({"index": 1, "name": self.names[1], "backend": "DSHOW"}, self.names)),
                  patch.object(camera, "resolve_device", return_value="cpu"),
                  patch("ultralytics.YOLO", return_value=model),
                  patch.object(camera.cv2, "VideoCapture", return_value=capture),
                  patch.object(camera.cv2, "namedWindow"),
                  patch.object(camera.cv2, "resizeWindow"),
                  patch.object(camera.cv2, "imshow"),
                  patch.object(camera.cv2, "waitKey", return_value=ord("q")),
                  patch.object(camera.cv2, "destroyAllWindows") as destroyed):
                camera.run(args, report)
            self.assertEqual(report["frames"], 1)
            self.assertEqual(report["stop_reason"], "user_window_or_key")
            capture.release.assert_called_once()
            destroyed.assert_called_once()

    def test_class_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            args, capture, model = self.run_fixture(folder, ["--headless", "--max-frames", "5"])
            with self.assertRaises(ValueError):
                camera.check_classes({0: "person", 1: "cart"}, args.data)


if __name__ == "__main__":
    unittest.main()
