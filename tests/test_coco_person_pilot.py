"""COCO 보강 비교의 노출량/원본 보존/라벨 파서 회귀 검사."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from train_coco_person_pilot import fixed_text, matched_lists, values


class CocoPilotTests(unittest.TestCase):
    def test_both_keep_original_and_match_length(self):
        base, extra = ["a", "a", "b", "c"], ["coco1", "coco2"]
        original = base.copy()
        arms = matched_lists(base, extra, 44)
        self.assertEqual(base, original)
        self.assertEqual(arms["control"][:4], base)
        self.assertEqual(arms["coco"][:4], base)
        self.assertEqual(len(arms["control"]), len(arms["coco"]))
        self.assertTrue(set(arms["control"]).issubset(set(base)))
        self.assertEqual(arms["coco"][4:], extra)
        self.assertEqual(arms, matched_lists(base, extra, 44))

    def test_fixed_input_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "train.txt"
            fixed_text(path, "first\n")
            fixed_text(path, "first\n")
            with self.assertRaises(RuntimeError): fixed_text(path, "changed\n")
            self.assertEqual(path.read_text(), "first\n")

    def test_empty_background_label_valid(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "empty.txt"
            path.write_text("")
            self.assertEqual(values(path).shape, (0, 5))

    def test_invalid_class_and_coordinates(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "label.txt"
            for text in ("4 0.5 0.5 0.2 0.3 0", "5 0.5 0.5 0.2 0.3", "4 nan 0.5 0.2 0.3", "1.5 0.5 0.5 0.2 0.3", "4 1.1 0.5 0.2 0.3"):
                path.write_text(text)
                with self.assertRaises(ValueError): values(path)
            path.write_text("4 .5 .5 .2 .3\n")
            self.assertEqual(values(path).tolist(), [[4., .5, .5, .2, .3]])


if __name__ == "__main__": unittest.main()
