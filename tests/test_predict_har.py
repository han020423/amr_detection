"""SDK 없이 HAR 인터페이스·입력 색상·좌표 복원·오류 보호를 검증한다.

실제 SDK 추론 검사는 별도 실행 기록으로 남긴다. 모의 테스트의 성공을
양자화 정확도나 Hailo 실기기 성공으로 보고하지 않는다.
"""

import io
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch, Mock

import numpy as np

from scripts import predict_har as har
from scripts import predict_camera as camera


class HarTests(unittest.TestCase):
    def test_disabled_emulation_never_loads_sdk_or_launches_wsl(self):
        """사용자 중단 설정이 카메라·파일·내부 worker 경로 모두에서 적용되는지 검사한다."""
        args = har.parse_args([])
        args.allow_sdk_emulation = False
        with (patch.object(har, "HarDetector") as detector,
              patch.object(har, "launch_linux_camera") as launched,
              patch.object(har, "worker") as worker,
              patch.object(har, "parse_args", return_value=args)):
            for flags in ([], ["--input", "not-opened.jpg"], ["--worker"]):
                self.assertEqual(har.main(flags), 1)
        detector.assert_not_called()
        launched.assert_not_called()
        worker.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "비활성화"):
            har.HarEngine(args)

    def test_pt_and_har_default_confidence_match(self):
        self.assertEqual(har.parse_args([]).conf, 0.25)
        self.assertEqual(camera.parse_args([]).conf, 0.25)
        self.assertEqual(har.parse_args(["--conf", "0.4"]).conf, 0.4)

    def test_engine_reuses_forward_without_runner_infer_and_checks_shapes(self):
        """SDK 설치 없이 반복 프레임의 같은 callable 사용 및 기존 head 검사를 확인한다."""
        import torch
        engine = har.HarEngine.__new__(har.HarEngine)
        engine.runner = Mock()
        engine.tf = SimpleNamespace(float32=np.float32,
                                    convert_to_tensor=lambda value, dtype: np.asarray(value, dtype=dtype),
                                    nest=SimpleNamespace(flatten=lambda value: value))
        engine.export = {"heads": [{"shape_nchw": [1, 2, 1, 1]}] * 6,
                         "classes": ["person"], "reg_max": 16}
        outputs = [Mock() for _ in range(6)]
        for value in outputs:
            value.numpy.return_value = np.zeros((1, 1, 1, 2), np.float32)
        engine.forward = Mock(return_value=outputs)
        with (patch.object(har, "decode_heads", return_value=np.zeros((1, 5, 1), np.float32)),
              patch("ultralytics.utils.nms.non_max_suppression", return_value=[torch.zeros((0, 6))])):
            for _ in range(2):
                boxes, elapsed = engine.infer(np.zeros((640, 640, 3), np.uint8), .25, .7)
                self.assertEqual(boxes.shape, (0, 6))
                self.assertGreaterEqual(elapsed, 0)
            self.assertEqual(engine.forward.call_count, 2)
            engine.runner.infer.assert_not_called()
            outputs[0].numpy.return_value = np.zeros((1, 2, 1, 1), np.float32)
            with self.assertRaisesRegex(ValueError, "shape"):
                engine.infer(np.zeros((640, 640, 3), np.uint8), .25, .7)

    def test_invalid_threshold_or_unbounded_headless(self):
        for flags in (["--conf", "nan"], ["--iou", "2"], ["--headless"], ["--threads", "-1"]):
            with self.subTest(flags=flags), self.assertRaises(SystemExit):
                har.parse_args(flags)

    def test_unrestricted_cpu_mode_never_sets_thread_limits(self):
        """0을 OpenCV에 전달하면 단일 스레드가 되므로 setter 자체를 호출하지 않는지 확인한다."""
        self.assertEqual(har.parse_args([]).threads, 0)
        self.assertEqual(har.parse_args(["--threads", "4"]).threads, 4)
        tf, torch, opencv = Mock(), Mock(), Mock()
        settings = har.configure_cpu_threads(0, tf, torch, opencv)
        tf.config.threading.set_intra_op_parallelism_threads.assert_not_called()
        tf.config.threading.set_inter_op_parallelism_threads.assert_not_called()
        torch.set_num_threads.assert_not_called()
        opencv.setNumThreads.assert_not_called()
        self.assertEqual(settings["cpu_threads"], 0)
        self.assertIn("no application cap", settings["cpu_thread_policy"])
        har.configure_cpu_threads(4, tf, torch, opencv)
        tf.config.threading.set_intra_op_parallelism_threads.assert_called_once_with(4)
        torch.set_num_threads.assert_called_once_with(4)

    def test_letterbox_keeps_rgb_range_and_does_not_modify_original(self):
        frame = np.full((480, 640, 3), [10, 20, 200], np.uint8)
        pixels, transform = har.prepare_frame(frame, 640)
        self.assertEqual(pixels.shape, (640, 640, 3))
        self.assertEqual(pixels.dtype, np.uint8)
        self.assertEqual(transform, (1.0, 0, 80))
        np.testing.assert_array_equal(pixels[80, 0], [200, 20, 10])
        np.testing.assert_array_equal(pixels[0, 0], [114, 114, 114])
        np.testing.assert_array_equal(frame[0, 0], [10, 20, 200])

    def test_restore_portrait_and_4k_boxes_with_clipping(self):
        for shape in ((2160, 3840, 3), (1280, 720, 3)):
            image = np.zeros(shape, np.uint8)
            _, transform = har.prepare_frame(image, 640)
            ratio, left, top = transform
            original = np.array([[10, 20, 100, 200, 0.8, 4]], np.float32)
            boxed = original.copy()
            boxed[:, [0, 2]] = boxed[:, [0, 2]] * ratio + left
            boxed[:, [1, 3]] = boxed[:, [1, 3]] * ratio + top
            restored = har.restore_boxes(boxed, transform, shape)
            np.testing.assert_allclose(restored, original, atol=0.001)
            empty = har.restore_boxes([], transform, shape)
            self.assertEqual(empty.shape, (0, 6))
            clipped = har.restore_boxes([[-100, -100, 10000, 10000, 1, 0]], transform, shape)
            np.testing.assert_allclose(clipped[0, :4], [0, 0, shape[1], shape[0]])

    def test_pipe_read_handles_partial_reads_and_truncation(self):
        stream = Mock()
        stream.read.side_effect = [b"ab", b"c", b"def"]
        self.assertEqual(har.read_exact(stream, 6), b"abcdef")
        with self.assertRaises(EOFError):
            har.read_exact(io.BytesIO(b"ab"), 3)

    def test_spec_rejects_other_har_or_failed_quantization(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / "test.har"
            model.write_bytes(b"original")
            quant = root / "quant.json"
            export = root / "export.json"
            record = {"status": "actual_yolo_cpu_quantization_passed", "quantized_sha256": har.digest(model)}
            quant.write_text(json.dumps(record), encoding="utf-8")
            export.write_text(json.dumps({"status": "onnx_export_and_parity_passed", "reg_max": 16,
                                          "input_shape": [1, 3, 640, 640], "heads": [{}] * 6}), encoding="utf-8")
            args = SimpleNamespace(har=model, export_report=export, quantization_report=quant)
            self.assertEqual(har.model_spec(args)[0]["reg_max"], 16)
            model.write_bytes(b"different")
            with self.assertRaisesRegex(ValueError, "해시"):
                har.model_spec(args)
            record["status"] = "failed"
            quant.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "양자화"):
                har.model_spec(args)

    def test_adapter_returns_original_coordinates_and_uses_no_pt_model(self):
        args = har.parse_args(["--transport", "direct"])
        engine = Mock()
        engine.export = {"classes": ["AMR", "cart", "forklift", "palletjack", "person"],
                         "input_shape": [1, 3, 640, 640]}
        engine.metadata = {"hailo_hardware_test": False, "backend": "HAR SDK_QUANTIZED"}
        engine.infer.return_value = (np.array([[10, 100, 100, 280, 0.9, 4]], np.float32), 123)
        with patch.object(har, "HarEngine", return_value=engine), patch("ultralytics.YOLO") as pt:
            detector = har.HarDetector(args)
            result = detector.predict(np.zeros((480, 640, 3), np.uint8), imgsz=640, conf=.25, iou=.7)[0]
            np.testing.assert_allclose(result.boxes.xyxy.numpy(), [[10, 20, 100, 200]])
            self.assertEqual(result.speed["inference"], 123)
            self.assertFalse(detector.execution_metadata["hailo_hardware_test"])
            with self.assertRaises(ValueError):
                detector.predict(np.zeros((480, 640, 3), np.uint8), imgsz=960)
            detector.close()
            engine.close.assert_called_once()
            pt.assert_not_called()

    def test_worker_response_distinguishes_errors_from_empty_boxes(self):
        engine = har.WslEngine.__new__(har.WslEngine)
        import queue
        engine.messages = queue.Queue()
        engine.timeout = .01
        engine.messages.put(b'{"boxes": [], "inference_ms": 100}\n')
        self.assertEqual(engine._response()["boxes"], [])
        for value in (b'{"error": "SDK failed"}\n', b'not JSON\n', None):
            engine.messages.put(value)
            with self.assertRaises(RuntimeError):
                engine._response()
        with self.assertRaises(TimeoutError):
            engine._response()

    def test_camera_har_adapter_preserves_sdk_metadata_and_releases_camera(self):
        """공유 카메라 루프가 HAR를 PT로 표시하지 않고 핸들을 해제하는지 확인한다."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            weight = root / "test.har"
            weight.write_bytes(b"read only model")
            data = root / "data.yaml"
            data.write_text("names: [cart, person]\n", encoding="utf-8")
            args = camera.parse_args(["--headless", "--max-frames", "4", "--data", str(data)])
            args.weight = weight
            model = Mock(task="detect")
            model.names = {0: "cart", 1: "person"}
            model.execution_metadata = {"backend": "HAR SDK_QUANTIZED", "compute_precision": "quantized SDK emulation",
                                        "device": "CPU", "hailo_hardware_test": False}
            result = Mock()
            result.boxes.cls.cpu.return_value.tolist.return_value = [1]
            result.speed = {"inference": 15000.0}
            result.plot.return_value = np.zeros((480, 640, 3), np.uint8)
            model.predict.return_value = [result]
            capture = Mock()
            capture.isOpened.return_value = True
            capture.get.return_value = 30.0
            capture.read.return_value = (True, np.zeros((480, 640, 3), np.uint8))
            report = {}
            with (patch.object(camera, "list_cameras", return_value=["Gemini RGB Camera"]),
                  patch.object(camera, "camera_selection", return_value=({"index": 0, "name": "Gemini RGB Camera", "backend": "DSHOW"}, ["Gemini RGB Camera"])),
                  patch.object(camera, "select_camera", return_value=0),
                  patch.object(camera.cv2, "VideoCapture", return_value=capture),
                  patch("ultralytics.YOLO") as pt):
                camera.run(args, report, model=model)
            capture.release.assert_called_once()
            pt.assert_not_called()
            self.assertEqual(report["frames"], 4)
            self.assertEqual(report["settings"]["conf"], .25)
            self.assertEqual(report["compute_precision"], "quantized SDK emulation")
            self.assertEqual(report["backend"], "HAR SDK_QUANTIZED")
            self.assertFalse(report["hailo_hardware_test"])
            self.assertTrue(report["weight_unchanged"])


if __name__ == "__main__":
    unittest.main()
