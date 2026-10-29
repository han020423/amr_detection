"""사람 담당 모델을 바꿀 때 클래스 충돌·중복 및 평가 오류를 회귀 검사한다."""
import sys
import tempfile
from pathlib import Path
import unittest

import numpy as np
import torch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from compare_person_hybrid import person_id, merge_boxes, PersonMeter, load_truth


class PersonHybridTests(unittest.TestCase):
    def test_person_id_is_read_from_names(self):
        self.assertEqual(person_id({7:'person',0:'AMR'}),7)
        with self.assertRaises(ValueError):
            person_id({0:'AMR'})
        with self.assertRaises(ValueError):
            person_id({0:'person',4:'person'})

    def test_remap_coco_person_without_changing_other_objects(self):
        fine=torch.tensor([[0,0,10,10,.8,0],[20,20,30,30,.9,4],[40,40,50,50,.7,2]])
        coco=torch.tensor([[3,3,13,13,.95,0],[60,60,70,70,.8,3]])
        original_fine,original_coco=fine.clone(),coco.clone()
        merged=merge_boxes(fine,coco,4,0)
        self.assertTrue(torch.equal(merged[:2],fine[[0,2]]))
        self.assertEqual(merged[-1,5],4)
        self.assertEqual(merged.shape,(3,6))
        self.assertTrue(torch.equal(fine,original_fine))
        self.assertTrue(torch.equal(coco,original_coco))

    def test_empty_detections_are_supported(self):
        self.assertEqual(merge_boxes(torch.empty((0,6)),torch.empty((0,6)),4,0).shape,(0,6))

    def test_person_is_not_kept_from_both_models(self):
        fine=torch.tensor([[0,0,10,10,.9,4]])
        coco=torch.tensor([[0,0,10,10,.8,7]])
        merged=merge_boxes(fine,coco,4,7)
        self.assertEqual(len(merged),1)
        self.assertAlmostEqual(float(merged[0,4]),.8,places=5)

    def test_negative_images_count_as_false_positives(self):
        meter=PersonMeter(.25)
        pred=np.array([[0,0,10,10,.9,4]],dtype=np.float32)
        meter.update(pred,np.array([[0,0,10,10]],dtype=np.float32),'positive')
        meter.update(pred,np.empty((0,4),dtype=np.float32),'negative')
        result=meter.result()
        self.assertEqual((result['tp'],result['fp'],result['fn']),(1,1,0))
        self.assertEqual(result['precision_at_conf025'],.5)
        self.assertEqual(result['recall_at_conf025'],1.)
        self.assertEqual(result['person_negative_images'],1)

    def test_fixed_threshold_rematches_instead_of_filtering_old_matches(self):
        meter=PersonMeter(.25)
        # 낮은 점수의 완벽한 박스가 conf0.001 매칭에서 GT를 선점한다. 운영 지표는
        # 그 박스를 먼저 제거한 뒤 높은 점수 박스와 다시 매칭해야 TP=1이다.
        pred=np.array([[0,0,9,10,.9,4],[0,0,10,10,.1,4]],dtype=np.float32)
        meter.update(pred,np.array([[0,0,10,10]],dtype=np.float32),'image')
        self.assertEqual((meter.tp,meter.fp,meter.fn),(1,0,0))

    def test_missing_label_is_not_assumed_to_be_background(self):
        with tempfile.TemporaryDirectory() as directory:
            image=Path(directory)/'images'/'image.jpg'
            with self.assertRaises(FileNotFoundError):
                load_truth(image,100,100,4,{0:'AMR',4:'person'})


if __name__=='__main__':
    unittest.main()
