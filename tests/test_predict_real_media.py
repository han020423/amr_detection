"""사진 추론 결과의 화면 표시와 종료 동작을 검증한다."""

from __future__ import annotations

import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from scripts import predict_real_media as media
from scripts import analyze_video_detections as analysis


class PredictRealMediaPreviewTest(unittest.TestCase):
    def test_error_gallery_regions_use_prediction_or_manual_coordinates(self) -> None:
        """오탐은 예측 좌표, 미탐은 수동 참고 영역을 사용하며 집계 일치를 검증한다."""
        rows = [{"frame_index": 0, "width": 3840, "height": 2160, "detections": [
            {"class_name": "person", "xyxy": [10, 20, 100, 200]}]}]
        findings = {"findings": [
            {"frame_index": 0, "kind": "background_fp", "class_name": "person", "count": 1,
             "prediction_indices": [0], "reason": "벽 오탐"},
            {"frame_index": 0, "kind": "miss", "class_name": "cart", "count": 1, "reason": "카트 미탐"}],
            "summary": {"confirmed_minimum_by_kind_and_class": {
                "background_fp": {"person": 1}, "miss": {"cart": 1}}}}
        manual = {"miss_regions": [{"frame_index": 0, "class_name": "cart", "boxes": [[100, 100, 200, 200]]}],
                  "duplicate_prediction_indices": []}
        regions = analysis.error_regions(findings, manual, rows)
        self.assertEqual(regions[0]["xyxy"], [10, 20, 100, 200])
        self.assertEqual(regions[1]["xyxy"], [400, 400, 800, 800])
        self.assertEqual([r["id"] for r in regions], ["FP01", "FN01"])
        manual["miss_regions"][0]["boxes"] = [[100, 100, 200, 200], [200, 200, 300, 300]]
        with self.assertRaises(ValueError):
            analysis.error_regions(findings, manual, rows)

    def test_fixed_interval_review_includes_last_frame(self) -> None:
        rows = [{"timestamp_ms": i * 100.0} for i in range(102)]
        self.assertEqual(analysis.interval_indices(rows, 5), [0, 50, 100, 101])
        with self.assertRaises(ValueError):
            analysis.interval_indices(rows, 0)

    def test_uniform_review_includes_entire_time_range(self) -> None:
        self.assertEqual(analysis.sample_indices(101, 3), [0, 50, 100])
        self.assertEqual(analysis.sample_indices(2, 24), [0, 1])

    def test_video_prediction_statistics_are_not_unique_objects(self) -> None:
        """같은 클래스의 프레임별 박스 출현을 별도로 세고 입력 해상도로 크기를 환산한다."""
        rows = [
            {"width": 3840, "height": 2160, "detections": [
                {"class_name": "person", "confidence": .2, "xyxy": [0, 0, 60, 60]}]},
            {"width": 3840, "height": 2160, "detections": [
                {"class_name": "person", "confidence": .9, "xyxy": [0, 0, 120, 120]}]},
        ]
        stats = analysis.collect_statistics(rows, {0: "person", 1: "cart"}, 640)
        self.assertEqual(stats["person"]["box_appearances"], 2)
        self.assertEqual(stats["person"]["frames_with_prediction"], 2)
        self.assertEqual(stats["person"]["boxes_equivalent_side_below_16px"], 1)
        self.assertEqual(stats["person"]["boxes_below_0_30"], 1)
        self.assertEqual(stats["cart"]["box_appearances"], 0)
        selected = analysis.select_review(rows, {0: "person"}, 640, 2)
        self.assertIn("person:highest_confidence", selected[1])
        self.assertIn("person:smallest_predicted_box", selected[0])

    def test_video_preview_resize_keeps_aspect_and_original(self) -> None:
        """저장용 4K→1080p 축소가 원본 배열을 수정하지 않는지 확인한다."""
        frame = np.zeros((2160, 3840, 3), dtype=np.uint8)
        preview = media.resize_video_preview(frame, 1920)
        self.assertEqual(preview.shape, (1080, 1920, 3))
        self.assertEqual(frame.shape, (2160, 3840, 3))
        self.assertIs(media.resize_video_preview(frame, 0), frame)

    def test_predict_uses_same_square_fp32_policy_as_camera(self) -> None:
        """카메라와 동일한 전처리 조건을 사용하고 자동 저장은 비활성화한다."""
        model = Mock()
        model.predict.return_value = ["result"]
        args = SimpleNamespace(imgsz=640, conf=0.20, iou=0.7, device="0")
        self.assertEqual(media.predict(model, np.zeros((10, 10, 3), np.uint8), args), "result")
        self.assertFalse(model.predict.call_args.kwargs["rect"])
        self.assertEqual(model.predict.call_args.kwargs["quantize"], 32)
        self.assertFalse(model.predict.call_args.kwargs["save"])

    def test_image_preview_waits_for_key_and_continues(self) -> None:
        frame = np.zeros((800, 1280, 3), dtype=np.uint8)
        with (
            patch.object(media.cv2, "namedWindow") as named,
            patch.object(media.cv2, "resizeWindow"),
            patch.object(media.cv2, "imshow") as shown,
            patch.object(media.cv2, "waitKey", side_effect=[-1, ord(" ")]) as waited,
            patch.object(media.cv2, "getWindowProperty", return_value=1),
            patch.object(media.cv2, "destroyWindow") as destroyed,
        ):
            self.assertFalse(media.show_image(Path("photo.jpg"), frame))
        named.assert_called_once()
        shown.assert_called_once()
        self.assertEqual(waited.call_count, 2)
        destroyed.assert_called_once()

    def test_image_preview_q_stops(self) -> None:
        frame = np.zeros((40, 50, 3), dtype=np.uint8)
        with (
            patch.object(media.cv2, "namedWindow"),
            patch.object(media.cv2, "resizeWindow"),
            patch.object(media.cv2, "imshow"),
            patch.object(media.cv2, "waitKey", return_value=ord("q")),
            patch.object(media.cv2, "destroyWindow") as destroyed,
        ):
            self.assertTrue(media.show_image(Path("photo.jpg"), frame))
        destroyed.assert_called_once()

    def test_image_result_displays_saved_annotation(self) -> None:
        frame = np.zeros((40, 50, 3), dtype=np.uint8)
        annotated = np.ones_like(frame)
        result = SimpleNamespace(orig_shape=(40, 50), boxes=None, plot=lambda: annotated)
        output = io.StringIO()
        with (
            patch.object(media, "load_image", return_value=frame),
            patch.object(media, "predict", return_value=result),
            patch.object(media, "save_image") as saved,
            patch.object(media, "show_image", return_value=True) as shown,
        ):
            summary = media.image_result(
                Path("photo.jpg"), Path("output.jpg"), None,
                SimpleNamespace(show=True), output,
            )
        self.assertTrue(summary["stopped_by_user"])
        self.assertEqual(summary["frames"], 1)
        self.assertEqual(len(output.getvalue().splitlines()), 1)
        self.assertIs(saved.call_args.args[1], annotated)
        self.assertIs(shown.call_args.args[1], annotated)


if __name__ == "__main__":
    unittest.main()
