"""Gemini 거리 융합의 수학/색상/단위/동기화 회귀 검사. 실물 성능 검사는 별도이다."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

MODULE_PATH = Path(__file__).resolve().parents[1] / 'artifacts/AMR_PT_Depth_Test/detect.py'
SPEC = importlib.util.spec_from_file_location('gemini_depth_detect', MODULE_PATH)
detect = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(detect)


class DepthTests(unittest.TestCase):
    def setUp(self):
        self.args = detect.parse_args([])

    def test_defaults_keep_original_model_settings(self):
        self.assertEqual((self.args.conf, self.args.device), (0.25, 'auto'))
        self.assertEqual((self.args.width, self.args.height, self.args.fps), (640, 480, 30))
        self.assertEqual(self.args.max_depth, 20.0)
        self.assertEqual(detect.WEIGHT.parent, MODULE_PATH.parent)

    def test_headless_requires_end(self):
        with self.assertRaises(SystemExit):
            detect.parse_args(['--headless'])

    def test_bad_parameters_rejected(self):
        for args in (['--min-depth', '0'], ['--max-depth', '.1'], ['--roi-fraction', '2'],
                     ['--fps', '0'], ['--max-sync-ms', '34'], ['--conf', 'nan']):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                detect.parse_args(args)

    def test_constant_surface(self):
        value = detect.estimate_depth(np.full((100, 100), 2.5), [0, 0, 100, 100], self.args)
        self.assertEqual(value['z_m'], 2.5)
        self.assertEqual(value['roi_xyxy'], [30, 30, 70, 70])

    def test_center_avoids_bbox_edges(self):
        depth = np.full((100, 100), 8.)
        depth[30:70, 30:70] = 2.
        self.assertEqual(detect.estimate_depth(depth, [0, 0, 100, 100], self.args)['z_m'], 2.)

    def test_zero_missing_not_zero_distance(self):
        value = detect.estimate_depth(np.zeros((100, 100)), [0, 0, 100, 100], self.args)
        self.assertIsNone(value['z_m'])
        self.assertEqual(value['status'], 'insufficient_depth')

    def test_nonfinite_out_of_range_invalid(self):
        depth = np.full((100, 100), np.nan)
        depth[30:70, 30:40] = np.inf
        depth[30:70, 40:50] = 21
        self.assertIsNone(detect.estimate_depth(depth, [0, 0, 100, 100], self.args)['z_m'])

    def test_mixed_foreground_background_withheld(self):
        depth = np.ones((100, 100))
        depth[:, 50:] = 6.
        value = detect.estimate_depth(depth, [0, 0, 100, 100], self.args)
        self.assertEqual(value['status'], 'mixed_depth')
        self.assertIsNone(value['z_m'])

    def test_single_outlier_not_minimum(self):
        depth = np.full((100, 100), 3.)
        depth[50, 50] = .31
        self.assertEqual(detect.estimate_depth(depth, [0, 0, 100, 100], self.args)['z_m'], 3.)

    def test_new_maximum_includes_twenty_meters(self):
        value = detect.estimate_depth(np.full((100, 100), 20.), [0, 0, 100, 100], self.args)
        self.assertEqual(value['z_m'], 20.)
        outside = detect.estimate_depth(np.full((100, 100), 20.1), [0, 0, 100, 100], self.args)
        self.assertIsNone(outside['z_m'])

    def test_explicit_depth_limit_overrides_default(self):
        args = detect.parse_args(['--max-depth', '10'])
        self.assertEqual(args.max_depth, 10.)
        self.assertIsNone(detect.estimate_depth(np.full((100, 100), 15.), [0, 0, 100, 100], args)['z_m'])

    def test_tiny_and_offscreen_boxes(self):
        for box in ([0, 0, 1, 1], [-100, -100, -50, -50], [90, 90, 10, 10]):
            self.assertIsNone(detect.estimate_depth(np.ones((100, 100)), box, self.args)['z_m'])

    def test_depth_scale_and_no_resize(self):
        frame = SimpleNamespace(get_depth_scale=lambda: .5, get_width=lambda: 2,
                                get_height=lambda: 2, get_data=lambda: np.full((2, 2), 4000, dtype=np.uint16))
        depth, scale = detect.depth_to_meters(frame, (2, 2))
        np.testing.assert_array_equal(depth, np.full((2, 2), 2.))
        self.assertEqual(scale, .5)
        with self.assertRaises(RuntimeError):
            detect.depth_to_meters(frame, (4, 4))

    def test_bad_scale(self):
        for scale in (0, -1, float('nan')):
            with self.assertRaises(RuntimeError):
                detect.depth_to_meters(SimpleNamespace(get_depth_scale=lambda: scale), (2, 2))

    def test_device_time_sync(self):
        def frames(c, d):
            return SimpleNamespace(get_color_frame=lambda: SimpleNamespace(get_timestamp_us=lambda: c),
                                   get_depth_frame=lambda: SimpleNamespace(get_timestamp_us=lambda: d))
        self.assertAlmostEqual(detect.synced_frames(frames(100000, 110000), 15)[-1], 10)
        self.assertIsNone(detect.synced_frames(frames(100000, 130000), 15))
        self.assertIsNone(detect.synced_frames(frames(0, 0), 15))

    def test_bgr_not_swapped_rgb_swapped(self):
        fmt = SimpleNamespace(MJPG=1, RGB=2, BGR=3, YUYV=4, UYVY=5)
        sdk = SimpleNamespace(OBFormat=fmt)
        raw = np.array([[[10, 20, 30]]], dtype=np.uint8)
        for format_value, expected in ((fmt.BGR, [10, 20, 30]), (fmt.RGB, [30, 20, 10])):
            frame = SimpleNamespace(get_width=lambda: 1, get_height=lambda: 1,
                                    get_data=lambda: raw, get_format=lambda: format_value)
            self.assertEqual(detect.color_to_bgr(sdk, frame).tolist(), [[expected]])

    def test_invalid_depth_black(self):
        image, valid = detect.depth_colormap(np.zeros((5, 5)), self.args)
        self.assertFalse(valid.any())
        self.assertEqual(int(image.sum()), 0)

    def test_gpu_explicit_no_cpu_fallback(self):
        with patch.object(detect.torch.cuda, 'is_available', return_value=False):
            self.assertEqual(detect.resolve_device('auto'), 'cpu')
            with self.assertRaises(ValueError):
                detect.resolve_device('0')


class TrackingTests(unittest.TestCase):
    """추적 연결 규칙 검사. 실제 영상의 추적 정확도 평가와는 구분한다."""

    def setUp(self):
        from ultralytics.engine.results import Boxes
        self.Boxes = Boxes
        self.args = detect.parse_args([])
        self.tracker = detect.create_tracker(self.args)
        self.state = detect.new_tracking_state()
        self.color = np.zeros((128, 128, 3), dtype=np.uint8)
        self.depth = np.full((128, 128), 2., dtype=np.float32)

    def observe(self, rows, timestamp=100000, tracker=None, depth=None):
        result = SimpleNamespace(boxes=self.Boxes(np.asarray(rows, dtype=np.float32).reshape(-1, 6), (128, 128)),
                                 names=detect.EXPECTED_CLASSES)
        return detect.collect_detections(result, self.color, self.depth if depth is None else depth,
                                         self.args, self.tracker if tracker is None else tracker,
                                         self.state, timestamp)

    def test_default_and_comparison_switch(self):
        self.assertFalse(self.args.no_tracking)
        self.assertTrue(detect.parse_args(['--no-tracking']).no_tracking)
        self.assertEqual(self.tracker.args.gmc_method, 'sparseOptFlow')
        self.assertFalse(self.tracker.args.with_reid)
        self.assertEqual((self.tracker.args.track_high_thresh, self.tracker.args.track_low_thresh), (.25, .1))

    def test_moving_boxes_keep_id(self):
        ids = []
        for frame in range(5):
            items = self.observe([[10 + frame, 20, 70 + frame, 100, .9, 4]], 100000 + frame * 33333)
            ids.append(items[0]['track_id'])
        self.assertEqual(ids, [1] * 5)
        self.assertEqual(len(items[0]['observed_history']), 5)

    def test_low_confidence_associates_but_not_displayed(self):
        first = self.observe([[10, 20, 70, 100, .9, 4]])
        self.assertEqual(self.observe([[11, 20, 71, 100, .15, 4]], 133333), [])
        again = self.observe([[12, 20, 72, 100, .9, 4]], 166666)
        self.assertEqual(again[0]['track_id'], first[0]['track_id'])

    def test_missing_detection_not_drawn_and_recovery(self):
        first = self.observe([[10, 20, 70, 100, .9, 4]])
        self.assertEqual(self.observe([], 133333), [])
        again = self.observe([[11, 20, 71, 100, .9, 4]], 166666)
        self.assertEqual(again[0]['track_id'], first[0]['track_id'])

    def test_missing_depth_not_replaced_with_history(self):
        first = self.observe([[10, 20, 70, 100, .9, 4]])
        again = self.observe([[11, 20, 71, 100, .9, 4]], 133333, depth=np.zeros_like(self.depth))
        self.assertEqual(first[0]['depth']['z_m'], 2.)
        self.assertIsNone(again[0]['depth']['z_m'])
        self.assertIsNone(again[0]['observed_history'][-1]['z_m'])

    def test_depth_uses_raw_box_not_kalman_box(self):
        # 추적 출력의 좌표는 일부러 다른 위치. 원본 검출 index만 ID 연결에 사용해야 한다.
        tracker = SimpleNamespace(update=lambda boxes, color: np.array([[80, 80, 120, 120, 9, .9, 4, 0]]),
                                  tracked_stracks=[SimpleNamespace(track_id=9)], lost_stracks=[])
        depth = np.full_like(self.depth, 8.)
        depth[20:60, 20:60] = 2.
        items = self.observe([[10, 10, 70, 70, .9, 4]], tracker=tracker, depth=depth)
        self.assertEqual(items[0]['box_xyxy'], [10., 10., 70., 70.])
        self.assertEqual(items[0]['depth']['z_m'], 2.)
        self.assertAlmostEqual(items[0]['confidence'], .9, places=6)

    def test_tracker_shape_mismatch_stops(self):
        tracker = SimpleNamespace(update=lambda boxes, color: np.ones((1, 7)))
        with self.assertRaises(RuntimeError):
            self.observe([[10, 20, 70, 100, .9, 4]], tracker=tracker)

    def test_time_gap_resets_without_reusing_display_id(self):
        first = self.observe([[10, 20, 70, 100, .9, 4]])
        again = self.observe([[10, 20, 70, 100, .9, 4]], 1200000)
        self.assertGreater(again[0]['track_id'], first[0]['track_id'])
        self.assertEqual(self.state['resets'], 1)
        self.assertEqual(len(again[0]['observed_history']), 1)

    def test_history_is_bounded(self):
        for frame in range(35):
            items = self.observe([[10, 20, 70, 100, .9, 4]], 100000 + frame * 33333)
        self.assertEqual(len(items[0]['observed_history']), 30)

    def test_expired_tracks_drop_history(self):
        self.observe([[10, 20, 70, 100, .9, 4]])
        for frame in range(40):
            self.observe([], 133333 + frame * 33333)
        self.assertEqual(self.state['paths'], {})
        self.assertEqual(self.state['id_map'], {})

    def test_disabled_tracker_still_measures_current_depth(self):
        result = SimpleNamespace(boxes=self.Boxes(np.array([[10, 20, 70, 100, .9, 4]], dtype=np.float32), (128, 128)),
                                 names=detect.EXPECTED_CLASSES)
        items = detect.collect_detections(result, self.color, self.depth, self.args, None, self.state, 100000)
        self.assertIsNone(items[0]['track_id'])
        self.assertEqual(items[0]['track_status'], 'disabled')
        self.assertEqual(items[0]['depth']['z_m'], 2.)

    def test_edge_label_readable_and_raw_color_preserved(self):
        color = np.zeros((480, 640, 3), dtype=np.uint8)
        depth = np.zeros((480, 640), dtype=np.float32)
        item = {'class_name': 'palletjack', 'confidence': .9, 'track_id': 1,
                'track_status': 'tracked', 'box_xyxy': [547, 240, 639, 350],
                'depth': detect.estimate_depth(depth, [547, 240, 639, 350], self.args),
                'observed_history': []}
        with patch.object(detect.cv2, 'putText', wraps=detect.cv2.putText) as put_text:
            image = detect.draw_frame(color, depth, [item], {'z_m': None}, self.args, False)
        self.assertEqual(image.shape, (480, 1280, 3))
        self.assertEqual(int(color.sum()), 0)
        for call in put_text.call_args_list:
            if call.args[1].startswith('palletjack'):
                width = detect.cv2.getTextSize(call.args[1], detect.cv2.FONT_HERSHEY_SIMPLEX, .48, 1)[0][0]
                self.assertLessEqual(call.args[2][0] + width, 636)


if __name__ == '__main__':
    unittest.main()
