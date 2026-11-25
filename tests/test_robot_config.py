"""컴퓨터 이름·환경변수로 로봇 설정 파일을 맞게 고르는지 확인한다."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "ros_ws/src/amr_vision"
spec = importlib.util.spec_from_file_location("robot_config", ROOT / "amr_vision/robot_config.py")
robot_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(robot_config)


class SelectTest(unittest.TestCase):
    def pick(self, host, **env):
        return robot_config.select(host, env)

    def test_hostnames(self):
        for host, want in (("hana-amr-01-B560IPC", "vision.yaml"), ("hana-amr-02-B560IPC", "vision_conveyor.yaml"),
                           ("HANA-AMR-02-B560IPC", "vision_conveyor.yaml")):
            robot, name, reason, warning = self.pick(host)
            self.assertEqual(name, want, host)
            self.assertIsNone(warning)

    def test_unknown_host_uses_lift_with_warning(self):
        robot, name, reason, warning = self.pick("DESKTOP-URIN46C")
        self.assertEqual((robot, name), ("lift", "vision.yaml"))
        self.assertIn("AMR_ROBOT", warning)
        self.assertEqual(self.pick("xhana-amr-02")[1], "vision.yaml")

    def test_environment_wins(self):
        self.assertEqual(self.pick("hana-amr-01", AMR_ROBOT="conveyor")[1], "vision_conveyor.yaml")
        self.assertEqual(self.pick("hana-amr-02", AMR_ROBOT=" LIFT ")[1], "vision.yaml")
        self.assertEqual(self.pick("hana-amr-02", AMR_ROBOT="")[1], "vision_conveyor.yaml")

    def test_bad_environment_is_an_error(self):
        with self.assertRaises(ValueError):
            self.pick("hana-amr-02", AMR_ROBOT="conveyer")

    def test_files_exist(self):
        for name in robot_config.CONFIGS.values():
            self.assertTrue((ROOT / "config" / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
