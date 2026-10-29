"""두 파일 전달본의 입력/장치 선택을 검사한다. 실제 카메라나 가중치는 수정하지 않는다."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "artifacts/AMR_PT_Test/detect.py"
spec = importlib.util.spec_from_file_location("standalone_detect", SOURCE)
detect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(detect)


class StandaloneDetectTests(unittest.TestCase):
    def test_model_is_beside_code(self):
        self.assertEqual(detect.WEIGHT, SOURCE.with_name("epoch22.pt"))

    def test_defaults(self):
        args = detect.parse_args([])
        self.assertEqual((args.source, args.device, args.conf), ("camera", "auto", 0.25))

    def test_headless_camera_needs_stop(self):
        with self.assertRaises(SystemExit):
            detect.parse_args(["--headless"])

    def test_file_and_camera_cannot_mix(self):
        with self.assertRaises(SystemExit):
            detect.parse_args(["--source", "x.mp4", "--camera", "/dev/video6"])

    def test_image_headless_is_finite(self):
        self.assertEqual(detect.parse_args(["--source", "x.jpg", "--headless"]).source, "x.jpg")

    def test_auto_without_gpu_is_cpu(self):
        with patch.object(detect.torch.cuda, "is_available", return_value=False):
            self.assertEqual(detect.resolve_device("auto"), "cpu")
            with self.assertRaises(ValueError):
                detect.resolve_device("0")

    def test_explicit_gpu_checks_index(self):
        with patch.object(detect.torch.cuda, "is_available", return_value=True), \
                patch.object(detect.torch.cuda, "device_count", return_value=1):
            self.assertEqual(detect.resolve_device("0"), "0")
            with self.assertRaises(ValueError):
                detect.resolve_device("1")

    def test_rgb_auto_and_depth_rejection(self):
        devices = [{"path": "/dev/video2", "rgb": False}, {"path": "/dev/video6", "rgb": True}]
        self.assertEqual(detect.select_camera(devices, None)["path"], "/dev/video6")
        with self.assertRaises(ValueError):
            detect.select_camera(devices, Path("/dev/video2"))

    def test_ambiguous_camera_is_not_guessed(self):
        devices = [{"path": "/dev/video0", "rgb": True}, {"path": "/dev/video6", "rgb": True}]
        with self.assertRaises(ValueError):
            detect.select_camera(devices, None)

    def test_missing_weight_is_not_downloaded(self):
        with patch.object(detect, "WEIGHT", Path("not_present_model.pt")), patch.object(detect, "YOLO") as yolo:
            with self.assertRaises(FileNotFoundError):
                detect.load_model()
            yolo.assert_not_called()

    def test_wrong_classes_rejected(self):
        with patch.object(detect, "YOLO") as yolo, patch.object(detect.Path, "is_file", return_value=True):
            yolo.return_value.task = "detect"
            yolo.return_value.names = {0: "person"}
            with self.assertRaises(ValueError):
                detect.load_model()


if __name__ == "__main__":
    unittest.main()
