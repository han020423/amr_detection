"""컨베이어형 설정이 vision.yaml과 장착값 두 개만 다른지 확인한다(한쪽만 고쳐 벌어지는 것을 막음)."""
import unittest
from pathlib import Path

import yaml

CONFIG = Path(__file__).resolve().parents[1] / "ros_ws/src/amr_vision/config"
DIFFERENT = {"camera_height_m": 0.71, "camera_pitch_deg": 0.0}


def load(name):
    return yaml.safe_load((CONFIG / name).read_text(encoding="utf-8"))["amr_vision"]["ros__parameters"]


class ConveyorYamlTest(unittest.TestCase):
    def test_only_mount_values_differ(self):
        base, conveyor = load("vision.yaml"), load("vision_conveyor.yaml")
        self.assertEqual(set(base), set(conveyor))
        changed = {k: conveyor[k] for k in base if base[k] != conveyor[k]}
        self.assertEqual(changed, DIFFERENT)


if __name__ == "__main__":
    unittest.main()
