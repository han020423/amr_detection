"""HEF 컴파일 전 head 계약 검사와 실행 기록 저장을 SDK 없이 점검한다."""

from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compile_hailo_yolo import head_contract, save_report


class CompileTests(unittest.TestCase):
    """잘못된 채널의 모델을 배포 파일로 만들지 않도록 검사한다."""

    def fixture(self):
        """현재 HN의 세 해상도·두 종류 head 구조만 간단히 재현한다."""
        hn = {"net_params": {"output_layers_order": []}, "layers": {}}
        for size in (80, 40, 20):
            for channels in (64, 5):
                name = f"head_{size}_{channels}"
                hn["net_params"]["output_layers_order"].append(name)
                hn["layers"][name] = {"output_shapes": [[-1, size, size, channels]]}
        return hn

    def test_current_five_class_contract(self):
        """현재 클래스 수와 stride를 유지하며 실제 출력 순서를 변경하지 않는다."""
        contract = head_contract(self.fixture(), ["AMR", "cart", "forklift", "palletjack", "person"])
        self.assertEqual([x["stride"] for x in contract], [8, 8, 16, 16, 32, 32])
        self.assertEqual([x["kind"] for x in contract], ["box_distribution", "class_logits"] * 3)

    def test_reject_coco_class_head(self):
        """COCO 80-class head를 현재의 5-class 모델로 잘못 취급하지 않는다."""
        hn = self.fixture()
        hn["layers"]["head_80_5"]["output_shapes"][0][-1] = 80
        with self.assertRaises(ValueError):
            head_contract(hn, ["AMR", "cart", "forklift", "palletjack", "person"])

    def test_reject_duplicate_head(self):
        """출력 수가 같아도 동일 head 중복 및 다른 head 누락을 거부한다."""
        hn = self.fixture()
        hn["net_params"]["output_layers_order"][-1] = "head_80_5"
        with self.assertRaises(ValueError):
            head_contract(hn, ["AMR", "cart", "forklift", "palletjack", "person"])

    def test_atomic_report(self):
        """완성된 JSON으로만 기존 실행 상태를 갱신한다."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.json"
            save_report(path, {"status": "compilation_running"})
            save_report(path, {"status": "hailo10h_hef_compiled", "hef_bytes": 123})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["hef_bytes"], 123)
            self.assertFalse(path.with_suffix(".json.tmp").exists())


if __name__ == "__main__":
    unittest.main()
