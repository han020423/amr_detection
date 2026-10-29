"""사람 subset 좌표/매핑/가림 해석의 작은 회귀 검사. 실제 사진 품질은 별도 확인."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from select_coco_person import box_labels, iou, image_url, pose_flags, valid_box


class PersonSelectionTests(unittest.TestCase):
    def test_xywh_normalized_and_final_id(self):
        boxes = [{"bbox": [20, 10, 40, 80]}, {"bbox": [0, 0, 10, 10]}]
        result = box_labels(boxes, 200, 100, 4)
        self.assertEqual(len(result), 2)  # 다른 작은 사람도 원본 GT에서 임의 삭제하지 않음
        self.assertEqual(result[0], [4, .2, .5, .2, .8])

    def test_invalid_boxes_rejected(self):
        for bbox in ([0, 0, -1, 10], [-5, 0, 10, 10], [95, 0, 10, 10], [float("nan"), 0, 1, 1]):
            with self.assertRaises(ValueError):
                valid_box(bbox, 100, 100)

    def test_roundoff_only_clipped(self):
        self.assertEqual(valid_box([-.01, 0, 100.01, 100], 100, 100), [0., 0., 100., 100.])

    def test_missing_keypoints_are_not_occlusion(self):
        names = ['nose', 'left_eye', 'right_eye', 'left_ear', 'right_ear',
                 'left_shoulder', 'right_shoulder', 'left_elbow', 'right_elbow',
                 'left_wrist', 'right_wrist', 'left_hip', 'right_hip', 'left_knee',
                 'right_knee', 'left_ankle', 'right_ankle']
        ann = {"keypoints": [0, 0, 0]*17, "bbox": [0, 0, 100, 100]}
        result = pose_flags(ann, {"width": 100, "height": 100}, names)
        self.assertFalse(result['occluded_keypoints'])
        self.assertFalse(result['upper_body_candidate'])
        self.assertFalse(result['bent_leg_pose_candidate'])

    def test_url_origin_and_filename_guard(self):
        row = {"coco_url": "http://images.cocodataset.org/train2017/000000000001.jpg", "file_name": "000000000001.jpg"}
        self.assertTrue(image_url(row).startswith("https://s3.amazonaws.com/images.cocodataset.org/"))
        for url in ("https://evil.example/train2017/000000000001.jpg", "http://images.cocodataset.org/val2017/000000000001.jpg"):
            with self.assertRaises(ValueError):
                image_url({**row, "coco_url": url})

    def test_iou_identical_and_disjoint(self):
        self.assertEqual(iou([10, 20, 30, 60], [10, 20, 20, 40]), 1.)
        self.assertEqual(iou([0, 0, 1, 1], [10, 20, 20, 40]), 0.)


if __name__ == '__main__':
    unittest.main()
