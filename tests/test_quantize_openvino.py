"""보정 표본의 평가 데이터 누출 방지와 중복 제거를 작은 임시 파일로 검사한다."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('quantize_openvino', Path(__file__).parents[1]/'scripts/quantize_openvino.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class CalibrationTests(unittest.TestCase):
    def test_content_overlap_and_duplicate_are_excluded(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            train = []
            for index in range(100):
                image = root/'domain'/'images'/f'{index}.jpg'
                image.parent.mkdir(parents=True, exist_ok=True)
                image.write_bytes(f'image-{index}'.encode())
                label = root/'domain'/'labels'/f'{index}.txt'
                label.parent.mkdir(parents=True, exist_ok=True)
                label.write_text('4 0.5 0.5 0.2 0.2\n')
                train.append(image)
            evaluation = root/'test.jpg'
            evaluation.write_bytes(train[0].read_bytes())
            train[1].write_bytes(train[2].read_bytes())
            a, _, _, _ = module.select_calibration(train, [evaluation], root, 98, 12)
            b, _, _, _ = module.select_calibration(train, [evaluation], root, 98, 12)
            self.assertEqual(a, b)
            self.assertEqual(len(a), 98)
            hashes = [row['sha256'] for row in a]
            self.assertEqual(len(set(hashes)), 98)
            self.assertNotIn(module.file_hash(evaluation), hashes)

    def test_missing_label_fails_instead_of_assuming_background(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            images = []
            for index in range(50):
                p = root/'domain'/'images'/f'{index}.jpg'
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(str(index).encode())
                images.append(p)
            with self.assertRaises(FileNotFoundError):
                module.select_calibration(images, [], root, 50, 1)


if __name__ == '__main__':
    unittest.main()
