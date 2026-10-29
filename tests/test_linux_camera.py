"""카메라 없이 V4L2 선택·RGB/Depth 분리·Linux 루프·클릭 실행 설정을 검증한다."""

import errno
import hashlib
import io
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from scripts import predict_camera as camera
from scripts import predict_har as har
from scripts import install_linux_har_launcher as launcher


class LinuxCameraTests(unittest.TestCase):
    def devices(self):
        return [{"index": 0, "path": "/dev/video0", "name": "Gemini Depth", "bus": "usb-1",
                 "formats": ["Y16 "], "rgb_supported": False},
                {"index": 2, "path": "/dev/video2", "name": "Gemini 335L", "bus": "usb-1",
                 "formats": ["MJPG", "YUYV"], "rgb_supported": True}]

    def test_rgb_auto_selection_uses_real_sparse_device_id(self):
        chosen = camera.select_linux_camera(self.devices(), "", None)
        self.assertEqual(chosen["path"], "/dev/video2")
        self.assertEqual(camera.select_linux_camera(self.devices(), "", 2), chosen)
        self.assertEqual(camera.select_linux_camera(self.devices(), "gemini", None), chosen)

    def test_no_devices_ambiguous_or_depth_are_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "WSL"):
            camera.select_linux_camera([], "", None)
        with self.assertRaises(ValueError):
            camera.select_linux_camera(self.devices(), "", 0)
        with self.assertRaises(ValueError):
            camera.select_linux_camera(self.devices(), "", None, Path("/dev/video0"))
        with self.assertRaises(ValueError):
            camera.select_linux_camera(self.devices() + [dict(self.devices()[1], index=4, path="/dev/video4")], "", None)

    def test_capabilities_and_format_ioctl_do_not_accept_metadata_or_depth(self):
        """ioctl 버퍼를 모의해 node-specific capability와 FourCC 오프셋을 확인한다."""
        def run_query(card, device_caps, formats):
            def ioctl(fd, operation, buffer, mutate):
                if operation == camera.VIDIOC_QUERYCAP:
                    buffer[16:16 + len(card)] = card.encode()
                    struct.pack_into("=II", buffer, 84, 0x80000001, device_caps)
                else:
                    index, kind = struct.unpack_from("=II", buffer)
                    self.assertEqual(kind, 1)
                    if index >= len(formats):
                        raise OSError(errno.EINVAL, "enumeration done")
                    struct.pack_into("=I", buffer, 44, int.from_bytes(formats[index].encode(), "little"))
                return 0
            fake = SimpleNamespace(ioctl=ioctl)
            with (patch.dict(sys.modules, {"fcntl": fake}),
                  patch.object(camera.os, "O_NONBLOCK", 2048, create=True),
                  patch.object(camera.os, "open", return_value=123),
                  patch.object(camera.os, "close") as closed):
                result = camera.linux_camera_info(Path("/dev/video2"), sysfs_root=Path("/not-real-sysfs"))
            closed.assert_called_once_with(123)
            return result
        self.assertTrue(run_query("Gemini", 1, ["MJPG", "YUYV"])["rgb_supported"])
        self.assertFalse(run_query("Gemini", 0x800000, ["MJPG"])["rgb_supported"])
        self.assertFalse(run_query("Gemini Depth", 1, ["MJPG"])["rgb_supported"])
        self.assertFalse(run_query("Gemini", 1, ["Y16 ", "GREY"])["rgb_supported"])

    def test_usb_interface_name_excludes_depth_even_when_it_advertises_color_formats(self):
        """실제 Gemini처럼 card명이 잘리고 Depth가 NV12를 광고하는 경우를 재현한다."""
        def ioctl(fd, operation, buffer, mutate):
            if operation == camera.VIDIOC_QUERYCAP:
                buffer[16:22] = b"Gemini"
                struct.pack_into("=II", buffer, 84, 0x80000001, 1)
            elif struct.unpack_from("=I", buffer)[0] == 0:
                struct.pack_into("=I", buffer, 44, int.from_bytes(b"NV12", "little"))
            else:
                raise OSError(errno.EINVAL, "done")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            interface = root / "video2/device/interface"
            interface.parent.mkdir(parents=True)
            interface.write_text("Orbbec Gemini 335L Depth Camera\n", encoding="utf-8")
            with (patch.dict(sys.modules, {"fcntl": SimpleNamespace(ioctl=ioctl)}),
                  patch.object(camera.os, "O_NONBLOCK", 2048, create=True),
                  patch.object(camera.os, "open", return_value=123), patch.object(camera.os, "close")):
                info = camera.linux_camera_info(Path("/dev/video2"), root)
            self.assertEqual(info["card_name"], "Gemini")
            self.assertEqual(info["name"], "Orbbec Gemini 335L Depth Camera")
            self.assertFalse(info["rgb_supported"])

    def test_discovery_sorts_numbers_and_reports_permission_denied(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("video10", "video2", "video-index"):
                (root / name).touch()
            with patch.object(camera, "linux_camera_info", side_effect=PermissionError("permission denied")):
                devices = camera.list_linux_cameras(root)
            self.assertEqual([d["index"] for d in devices], [2, 10])
            self.assertTrue(all(not d["rgb_supported"] and "error" in d for d in devices))

    def test_linux_sha256_is_python310_compatible(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.har"
            path.write_bytes(b"unchanged")
            self.assertEqual(camera.sha256(path), hashlib.sha256(b"unchanged").hexdigest())

    def test_linux_loop_opens_device_path_with_v4l2_and_releases(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            weight = root / "model.har"
            weight.write_bytes(b"unchanged")
            data = root / "data.yaml"
            data.write_text("names: [person]\n", encoding="utf-8")
            with patch.object(camera.sys, "platform", "linux"):
                args = camera.parse_args(["--headless", "--max-frames", "4", "--data", str(data),
                                          "--camera-device", "/dev/video2"])
            args.weight = weight
            result = Mock()
            result.boxes.cls.cpu.return_value.tolist.return_value = [0]
            result.speed = {"inference": 100}
            result.plot.return_value = np.zeros((480, 640, 3), np.uint8)
            model = Mock(task="detect")
            model.names = {0: "person"}
            model.execution_metadata = {"compute_precision": "quantized SDK emulation", "hailo_hardware_test": False}
            model.predict.return_value = [result]
            capture = Mock()
            capture.isOpened.return_value = True
            capture.set.return_value = True
            capture.read.return_value = (True, np.zeros((480, 640, 3), np.uint8))
            capture.get.side_effect = lambda key: cv2.VideoWriter_fourcc(*"MJPG") if key == cv2.CAP_PROP_FOURCC else 30
            report = {}
            with (patch.object(camera.sys, "platform", "linux"),
                  patch.object(camera, "list_linux_cameras", return_value=self.devices()),
                  patch.object(camera.cv2, "VideoCapture", return_value=capture) as opened):
                camera.run(args, report, model=model)
            opened.assert_called_once_with("/dev/video2", cv2.CAP_V4L2)
            capture.release.assert_called_once()
            self.assertEqual(report["frames"], 4)
            self.assertEqual(report["camera"]["actual_fourcc"], "MJPG")
            self.assertEqual(report["camera"]["backend"], "V4L2")
            self.assertTrue(report["weight_unchanged"])

    def test_har_without_linux_camera_fails_before_sdk_loading(self):
        with (patch.object(har.sys, "platform", "linux"),
              patch.object(camera, "list_linux_cameras", return_value=[]),
              patch.object(har, "HarDetector") as detector):
            self.assertEqual(har.main([]), 1)
            self.assertEqual(har.main(["--list-cameras"]), 0)
        detector.assert_not_called()

    def test_launcher_uses_absolute_script_and_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(launcher.sys, "platform", "linux"):
            path = Path(directory) / "HAR.desktop"
            launcher.install(path)
            entry = path.read_text(encoding="utf-8")
            self.assertIn("Exec=/bin/bash", entry)
            self.assertIn("start_har_detection.sh", entry)
            self.assertIn("Terminal=true", entry)
            with self.assertRaises(FileExistsError):
                launcher.install(path)
            self.assertEqual(path.read_text(encoding="utf-8"), entry)

    def test_desktop_exec_escapes_reserved_characters(self):
        self.assertEqual(launcher.desktop_argument("/path with spaces/start.sh"), '"/path with spaces/start.sh"')
        self.assertIn("%%", launcher.desktop_argument("/path%part"))
        with self.assertRaises(ValueError):
            launcher.desktop_argument("/path\nother")

    def test_windows_one_click_linux_camera_does_not_use_windows_capture(self):
        with (patch.object(har.sys, "platform", "win32"),
              patch.object(har, "launch_linux_camera", return_value=0) as launched,
              patch.object(har, "HarDetector") as detector):
            self.assertEqual(har.main(["--linux-camera", "--list-cameras"]), 0)
            self.assertEqual(launched.call_args.args[0].camera_name, "")
        detector.assert_not_called()


if __name__ == "__main__":
    unittest.main()
