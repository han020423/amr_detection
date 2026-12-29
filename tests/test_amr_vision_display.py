"""화면 표시 방식(2026-12-21) ROS 없는 검사: names_ko 기본값·detail(예전)·글꼴 없음·이름 없는 장애물 안 그림.

노드 메서드(draw_scene·with_scene_distance) 검사는 ROS가 있는 환경(WSL Jazzy)에서만 돈다.
"""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ros_ws/src/amr_vision"))
from amr_vision import display, preview  # noqa: E402

K = [380.0, 0.0, 320.0, 0.0, 380.0, 240.0, 0.0, 0.0, 1.0]
CONFIG = ROOT / "ros_ws/src/amr_vision/config"


def korean_painter():
    painter = display.TextPainter("", 20)
    if not painter.korean:
        raise unittest.SkipTest(f"한글 글꼴 없음: {painter.problem}")
    return painter


def scene_entries():
    """장면 항목: 등록 이름 붙은 장애물 1, 이름 없는 장애물 1, 벽 1."""
    return [dict(kind="registered", class_id="registered:kiosk", score=0.66, box_xyxy=[100, 150, 180, 300], position=[0.0, 0.0, 1.5]),
            dict(kind="obstacle", class_id="obstacle", score=1.0, box_xyxy=[300, 150, 380, 300], position=[0.5, 0.0, 2.0]),
            dict(kind="wall", box_xyxy=[450, 50, 620, 400], width_m=2.0)]


class NameTests(unittest.TestCase):
    def test_same_names_as_status_voice(self):
        """상태 안내와 같은 한글 이름(이름 → NAMES → WHAT_KO, 표에 없으면 '물건'). AMR·our_amr만 화면에서 "AMR"(12/21)."""
        expect = {"person": "사람", "cart": "카트", "forklift": "지게차", "palletjack": "핸드 파렛트", "AMR": "AMR",
                  "our_amr": "AMR", "kiosk": "키오스크", "black_chair": "검은 의자", "chair": "의자", "white_box": "물건"}
        self.assertEqual({k: display.korean_name(k) for k in expect}, expect)

    def test_object_name(self):
        self.assertEqual(display.object_name("registered:our_amr", "forklift"), "our_amr")
        self.assertEqual(display.object_name("person"), "person")
        self.assertIsNone(display.object_name("obstacle"))
        self.assertTrue(display.named(dict(kind="yolo", class_id="cart")))
        self.assertTrue(display.named(dict(kind="registered", class_id="registered:kiosk")))
        self.assertFalse(display.named(dict(kind="obstacle", class_id="obstacle")))
        self.assertFalse(display.named(dict(kind="wall", box_xyxy=[0, 0, 1, 1])))

    def test_item_label_uses_registered_name(self):
        """YOLO 물체에 등록 이름이 붙으면(display_class) 그 이름, 사람 출처 표시([FT+COCO])는 무시."""
        item = dict(class_name="forklift", display_class="registered:our_amr", box_xyxy=[0, 0, 10, 10])
        self.assertEqual(display.item_label(item), ("AMR", "our_amr", True))
        self.assertEqual(display.item_label(dict(class_name="person", box_xyxy=[0, 0, 10, 10])), ("사람", "person", False))


class DefaultStyleTests(unittest.TestCase):
    def test_yaml_default_is_names_ko(self):
        for name in ("vision.yaml", "vision_conveyor.yaml"):
            params = yaml.safe_load((CONFIG / name).read_text(encoding="utf-8"))["amr_vision"]["ros__parameters"]
            self.assertEqual(params["display_style"], "names_ko")
            self.assertEqual(params["display_font_path"], "")
        self.assertEqual(display.STYLES[0], "names_ko")

    def test_unnamed_obstacle_and_wall_not_drawn(self):
        """names_ko: 등록 이름 붙은 장애물만 상자, 이름 없는 장애물·벽은 아무것도 안 그린다(왼쪽·오른쪽 모두)."""
        painter = korean_painter()
        canvas = np.zeros((480, 1280, 3), np.uint8)
        display.draw_entries(canvas, scene_entries(), painter, offsets=(0, 640))
        for offset in (0, 640):
            self.assertEqual(tuple(canvas[200, 100 + offset]), display.REGISTERED_COLOR)   # 등록 물체 상자 왼쪽 선
            self.assertGreater(canvas[120:150, 100 + offset:180 + offset].sum(), 0)        # 상자 위 이름 글씨
            self.assertEqual(canvas[140:310, 290 + offset:390 + offset].sum(), 0)          # 이름 없는 장애물: 상자·글씨 없음
            self.assertEqual(canvas[30:410, 440 + offset:630 + offset].sum(), 0)           # 벽: 상자·글씨 없음

    def test_korean_label_only(self):
        """한글 글씨는 이름만: 같은 이름이면 같은 글자 모양(신뢰도·거리 글자가 붙지 않음), 두 번째부터는 기억해 둔 모양."""
        painter = korean_painter()
        canvas = np.zeros((200, 300, 3), np.uint8)
        display.draw_items(canvas, [dict(class_name="person", confidence=0.87, track_id=3, box_xyxy=[50, 80, 120, 190],
                                         depth=dict(z_m=2.0, status="roi"))], painter)
        self.assertEqual(list(painter.cache), ["사람"])
        mask = painter.mask("사람")
        ys, xs = np.nonzero(canvas[:77].any(2))                            # 상자 위쪽 선(78~81줄) 위만
        self.assertLessEqual(xs.max() - xs.min() + 1, mask.shape[1] + 6)   # 글씨 폭 = '사람' 글자 폭(+바탕 여백)
        self.assertIs(painter.mask("사람"), mask)

    def test_named_segments_drop_unnamed(self):
        """3D 분할: 이름 없는 장애물 점·상자는 빼고 owner 번호를 다시 매긴다."""
        debug = dict(u=np.array([100, 102, 300, 302, 500, 502]), v=np.array([200, 200, 240, 240, 220, 220]))
        entries = [dict(kind="yolo", box_xyxy=[480, 150, 520, 300], position=[1.0, 0.0, 2.0], class_id="person", track_id=3),
                   dict(kind="obstacle", box_xyxy=[90, 150, 120, 260], position=[-0.6, 0.0, 2.0], class_id="obstacle"),
                   dict(kind="registered", box_xyxy=[280, 180, 330, 300], position=[0.0, 0.0, 2.0], class_id="registered:chair")]
        selections = [np.array([False, False, False, False, True, True]), np.array([0, 1]), np.array([2, 3])]
        segments = dict(preview.segment_points(debug, selections), entries=entries, boxes=["y", "o", "r"], k=K, stride=2)
        shown = display.named_segments(segments)
        self.assertEqual([e["class_id"] for e in shown["entries"]], ["person", "registered:chair"])
        self.assertEqual(shown["boxes"], ["y", "r"])
        self.assertEqual(shown["owner"].tolist(), [1, 1, 0, 0])
        self.assertEqual(shown["u"].tolist(), [300, 302, 500, 502])
        painter = korean_painter()
        canvas = np.zeros((480, 640, 3), np.uint8)
        preview.draw_segments(canvas, shown, shown["entries"], [None, None], K, 2, alpha=1.0,
                              label=display.entry_name_label, painter=painter)
        self.assertEqual(canvas[195:265, 85:125].sum(), 0)              # 이름 없는 장애물 점·상자 없음
        self.assertEqual(tuple(canvas[240, 300]), preview.REGISTERED)
        self.assertEqual(tuple(canvas[220, 500]), preview.YOLO)
        self.assertEqual(set(painter.cache), {"사람", "의자"})
        # 등록 이름 붙은 YOLO 물체는 등록 색(오른쪽 2D 상자와 같음)
        entries[0] = dict(entries[0], class_id="registered:our_amr", yolo_class="person")
        self.assertEqual(display.named_segments(dict(segments, entries=entries))["entries"][0]["kind"], "registered")


class DetailStyleTests(unittest.TestCase):
    def test_detail_segments_unchanged(self):
        """detail(예전): painter 없이 부르면 예전 영어 글씨(신뢰도·거리)와 장애물 점을 그대로 그린다."""
        entries = scene_entries()[:2]
        debug = dict(u=np.array([120, 320]), v=np.array([200, 200]))
        segments = preview.segment_points(debug, [np.array([0]), np.array([1])])
        canvas = np.zeros((480, 640, 3), np.uint8)
        preview.draw_segments(canvas, segments, entries, [None, None], K, 2, alpha=1.0)
        self.assertEqual(tuple(canvas[200, 320]), tuple(int(c) for c in preview.PALETTE[1]))  # 이름 없는 장애물 점도 칠함(등록 다음 색)
        self.assertEqual(preview.entry_label(entries[0]), "registered:kiosk 0.66 1.5m")


class FontMissingTests(unittest.TestCase):
    def test_missing_font_falls_back_to_english_once(self):
        warnings = []
        painter = display.TextPainter("/no/such/font.ttf", 20, warn=warnings.append)
        self.assertFalse(painter.korean)
        self.assertEqual(len(warnings), 1)
        self.assertIn("영어", warnings[0])
        canvas = np.zeros((200, 300, 3), np.uint8)
        display.draw_items(canvas, [dict(class_name="palletjack", box_xyxy=[50, 80, 200, 190])], painter)
        display.draw_items(canvas, [dict(class_name="palletjack", box_xyxy=[50, 80, 200, 190])], painter)
        self.assertEqual(len(warnings), 1)                                   # 경고는 처음 한 번만
        self.assertGreater(canvas[50:80, 50:200].sum(), 0)                   # 영어 이름 글씨는 그림
        self.assertEqual(painter.cache, {})

    def test_font_without_hangul_rejected(self):
        """한글이 없는 글꼴(예: DejaVu)을 주면 네모 글자 대신 영어로."""
        candidates = [p for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf") if Path(p).is_file()]
        if not candidates:
            self.skipTest("한글 없는 글꼴 없음")
        warnings = []
        painter = display.TextPainter(candidates[0], 20, warn=warnings.append)
        self.assertFalse(painter.korean)
        self.assertIn("한글을 못 그리는", warnings[0])


class NodeStyleTests(unittest.TestCase):
    """노드 메서드(ROS 필요). 가짜 self로 draw_scene·with_scene_distance만 부른다."""

    def setUp(self):
        try:
            from amr_vision.node import VisionNode
        except ImportError as exc:
            self.skipTest(f"ROS 없음: {exc}")
        self.node = VisionNode

    def fake(self, style):
        return SimpleNamespace(settings=dict(display_style=style), preview_segments=False, scene_preview=None,
                               scene_yolo=None, painter=display.TextPainter("", 20) if style == "names_ko" else None)

    def test_draw_scene_styles(self):
        canvas_names, canvas_detail = (np.zeros((480, 1280, 3), np.uint8) for _ in range(2))
        preview_tuple = (0, scene_entries(), None, None, None)
        self.node.draw_scene(self.fake("names_ko"), canvas_names, 0, 640, preview_tuple)
        self.node.draw_scene(self.fake("detail"), canvas_detail, 0, 640, preview_tuple)
        self.assertEqual(canvas_names[140:310, 290:390].sum(), 0)             # names_ko: 이름 없는 장애물 없음
        self.assertGreater(canvas_detail[140:310, 290:390].sum(), 0)          # detail: 예전처럼 그림
        self.assertEqual(canvas_names[30:410, 440:630].sum(), 0)              # names_ko: 벽 상자 없음
        self.assertGreater(canvas_detail[30:410, 440:630].sum(), 0)

    def test_scene_name_carried_to_yolo_box(self):
        """장면 결과에서 YOLO 물체에 붙은 등록 이름을 화면 복사본(display_class)으로 넘긴다."""
        item = dict(class_name="forklift", track_id=5, box_xyxy=[0, 0, 10, 10], depth=dict(z_m=None, status="no_depth"))
        scene_yolo = (0, [(5, [0, 0, 10, 10], [0.0, 0.0, 2.0], "obstacle_nearest", "registered:our_amr")])
        shown = self.node.with_scene_distance(self.fake("names_ko"), [item], 0, scene_yolo)
        self.assertEqual(shown[0]["display_class"], "registered:our_amr")
        self.assertEqual(shown[0]["depth"]["z_m"], 2.0)
        self.assertEqual(display.item_label(shown[0])[0], "AMR")


if __name__ == "__main__":
    unittest.main()
