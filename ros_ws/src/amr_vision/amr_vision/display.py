"""화면 표시 방식(2026-12-21 사용자 요청): 실제 화면에는 이름 있는 물체만 상자 + 한글 이름만.

display_style
- names_ko(기본): YOLO 종류(사람·카트·지게차·핸드 파렛트·AMR)와 등록 이름이 붙은 물체만 상자를 그리고 한글 이름만 쓴다.
  신뢰도·거리·추적 번호·영어·이름 없는 깊이 장애물·벽 상자·YOLO 거리 표본 칸·지나온 선은 그리지 않는다.
- detail: 예전 그대로(영어 종류·신뢰도·ID·거리, 장애물·벽 상자 모두).
상자가 아닌 겹쳐 그리기(바닥·벽 칠하기, 가운데 십자·Center Z 글씨, 위쪽 상태 줄, STALE 경고, 오른쪽 깊이 색 영상)는 두 방식 같다.

한글 이름은 상태 안내 노드(amr_status_voice)와 같다: 이름 → facts NAMES → ko.WHAT_KO, 표에 없으면 '물건'.
단 AMR·our_amr은 화면에서만 "AMR"(12/21 사용자, SCREEN_KO). 음성은 "다른 AMR" 그대로
(브랜치 claude/voice-status-ko-20261214 engine_v6/v6/facts6.py NAMES, amr_status_voice/ko.py WHAT_KO를 그대로 옮김).
OpenCV putText는 한글을 못 그려서 Pillow로 글자 모양(마스크)을 만들어 이름별로 기억해 두고 numpy로 덮는다.
글꼴·Pillow가 없으면 영어 이름(신뢰도·거리 없이)을 OpenCV로 그리고 경고를 한 번 낸다(노드는 멈추지 않음).
"""
import glob
import os
import subprocess
import threading

import cv2
import numpy as np

STYLES = ("names_ko", "detail")

# 상태 안내 노드와 같은 표(위 설명의 두 파일에서 옮김). 고칠 때는 두 곳을 같이 고친다.
VOICE_NAMES = {"kiosk": "kiosk", "black_chair": "black chair", "our_amr": "another AMR", "AMR": "another AMR",
               "forklift": "forklift", "cart": "cart", "palletjack": "pallet jack", "person": "person"}
WHAT_KO = {"person": "사람", "kiosk": "키오스크", "black chair": "검은 의자", "another AMR": "다른 AMR", "forklift": "지게차",
           "cart": "카트", "pallet jack": "핸드 파렛트", "chair": "의자", "box": "상자", "pallet": "파렛트", "desk": "책상",
           "table": "탁자", "rack": "선반", "door": "문", "obstacle": "장애물"}
UNKNOWN_KO = "물건"
# 화면만 다른 이름(상태 안내 표보다 먼저 봄). 12/21 사용자: "다른 amr이라 하지말고 그냥 amr이라고만해" — YOLO AMR·등록 our_amr 둘 다.
# 상태 안내 음성은 그대로 "다른 AMR"(ko.py는 고치지 않음).
SCREEN_KO = {"AMR": "AMR", "our_amr": "AMR"}

# 자동으로 찾는 한글 글꼴(앞에서부터). 없으면 fc-list :lang=ko로 찾는다. Windows 경로는 개발 PC 오프라인 그림용.
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKkr-Bold.otf",
    "/usr/share/fonts/opentype/noto/NotoSansCJKkr-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/malgunbd.ttf",
    "C:/Windows/Fonts/malgun.ttf",
)

YOLO_COLOR = (0, 230, 0)        # BGR, 예전 화면과 같은 색
REGISTERED_COLOR = (255, 0, 255)


def object_name(class_id, yolo_class=None):
    """화면에 쓸 이름의 원래 값(영어). 등록 이름이 붙었으면 그 이름, 아니면 YOLO 종류. 이름 없는 장애물·벽이면 None."""
    if not class_id or class_id == "obstacle":
        return None
    if class_id.startswith("registered:"):
        return class_id.split(":", 1)[1] or yolo_class
    return class_id


def korean_name(name):
    """화면 한글 이름: SCREEN_KO에 있으면 그것, 아니면 상태 안내와 같은 이름. 표에 없으면 '물건'."""
    return SCREEN_KO.get(name) or WHAT_KO.get(VOICE_NAMES.get(name, name), UNKNOWN_KO)


def named(entry):
    """장면 항목 중 이름 있는 물체(YOLO 물체 또는 등록 이름)만 True. 장애물·벽은 False."""
    return entry.get("kind") in ("yolo", "registered") and object_name(entry.get("class_id")) is not None


def find_font(path=""):
    """한글 글꼴 경로. path를 주면 그것만(없으면 None), 비우면 후보 → fc-list 순서로 찾는다."""
    if path:
        path = os.path.expanduser(path)
        return path if os.path.isfile(path) else None
    for candidate in FONT_CANDIDATES:
        if os.path.isfile(candidate):
            return candidate
    try:
        found = subprocess.run(["fc-list", ":lang=ko", "file"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        found = ""
    files = sorted(line.split(":", 1)[0].strip() for line in found.splitlines() if line.strip())
    for name in files:
        if os.path.isfile(name):
            return name
    for name in sorted(glob.glob("/usr/share/fonts/**/*[Nn]anum*.ttf", recursive=True)):
        return name
    return None


def load_font(path, size):
    """Pillow 글꼴. .ttc는 이름에 KR이 들어간 면(Noto Sans CJK KR)을 고른다.
    한글 '가'를 못 그리면(빈 모양이거나 없는 글자 네모와 같은 모양) None."""
    from PIL import ImageFont
    faces = range(10) if path.lower().endswith(".ttc") else (0,)
    first = None
    for index in faces:
        try:
            font = ImageFont.truetype(path, size, index=index)
        except OSError:
            break
        first = first or font
        family = " ".join(font.getname())
        if " KR" in family and "Mono" not in family:
            first = font
            break
    if first is None:
        return None
    hangul, missing = first.getmask("가"), first.getmask("􏿽")  # U+10FFFD: 어느 글꼴에도 없는 글자
    if hangul.getbbox() is None or (hangul.size == missing.size and bytes(hangul) == bytes(missing)):
        return None
    return first


class TextPainter:
    """한글 이름 글씨. 글자 모양(0~255 마스크)을 글씨별로 기억해 두므로 두 번째부터는 numpy 덮기만 한다."""

    def __init__(self, font_path="", size=20, warn=None):
        self.size, self.cache, self.font, self.font_path, self.problem = int(size), {}, None, None, ""
        self.lock = threading.Lock()  # 창(주 스레드)과 확인용 영상 토픽(YOLO 스레드)이 같이 쓴다
        try:
            found = find_font(font_path)
            if found is None:
                self.problem = f"한글 글꼴 없음({font_path or '자동 찾기'})"
            else:
                self.font = load_font(found, self.size)
                self.font_path = found if self.font is not None else None
                if self.font is None:
                    self.problem = f"한글을 못 그리는 글꼴: {found}"
        except ImportError:
            self.problem = "Pillow(PIL) 없음"
        except Exception as exc:  # 글꼴 파일 손상 등. 화면 때문에 노드가 멈추지 않게 한다.
            self.font, self.problem = None, f"글꼴 읽기 실패: {type(exc).__name__}: {exc}"
        if self.problem and warn is not None:
            warn(f"{self.problem} → 화면 이름을 영어로 그립니다(신뢰도·거리 없이). display_font_path로 글꼴 경로를 줄 수 있습니다.")

    @property
    def korean(self):
        return self.font is not None

    def mask(self, text):
        with self.lock:
            found = self.cache.get(text)
            if found is None:
                from PIL import Image, ImageDraw
                left, top, right, bottom = self.font.getbbox(text)
                image = Image.new("L", (max(1, right - left), max(1, bottom - top)), 0)
                ImageDraw.Draw(image).text((-left, -top), text, font=self.font, fill=255)
                found = np.asarray(image, np.uint16)
                if len(self.cache) > 256:
                    self.cache.clear()
                self.cache[text] = found
            return found

    def label(self, canvas, text, x, y, color, fallback=None):
        """상자 왼쪽 위(x, y) 바로 위에 검은 바탕 글씨(제자리). 한글 글꼴이 없으면 fallback(영어)을 OpenCV로."""
        height, width = canvas.shape[:2]
        if not self.korean:
            text = fallback or text
            (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
            tx, ty = max(0, min(x, width - tw - 6)), max(th + 6, y - 4)
            cv2.rectangle(canvas, (tx, ty - th - 5), (tx + tw + 6, ty + base - 1), (0, 0, 0), -1)
            cv2.putText(canvas, text, (tx + 3, ty - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)
            return
        alpha = self.mask(text)
        th, tw = alpha.shape
        pad = 3
        bw, bh = min(tw + 2 * pad, width), min(th + 2 * pad, height)
        bx = max(0, min(x, width - bw))
        by = max(0, min(y - bh - 1, height - bh))
        canvas[by:by + bh, bx:bx + bw] = 0
        region = canvas[by + pad:by + pad + th, bx + pad:bx + pad + tw]
        a = alpha[:region.shape[0], :region.shape[1], None]
        region[:] = ((region.astype(np.uint16) * (255 - a) + np.array(color, np.uint16) * a) // 255).astype(np.uint8)


def item_label(item):
    """YOLO 항목(화면용 복사본)의 (한글 이름, 영어 이름, 등록 여부). display_class는 장면 결과의 등록 이름(있으면)."""
    english = object_name(item.get("display_class") or item.get("base_class") or item["class_name"])
    if english is None:
        english = item.get("base_class") or item["class_name"]
    registered = str(item.get("display_class") or "").startswith("registered:")
    return korean_name(english), english, registered


def draw_items(canvas, items, painter, offsets=(0,)):
    """YOLO 물체: 상자 + 한글 이름만(names_ko). offsets: 같은 상자를 그릴 가로 위치(왼쪽 0, 오른쪽 깊이 = 영상 폭)."""
    for item in items:
        x1, y1, x2, y2 = (int(round(v)) for v in item["box_xyxy"])
        ko, english, registered = item_label(item)
        color = REGISTERED_COLOR if registered else YOLO_COLOR
        for offset in offsets:
            cv2.rectangle(canvas, (x1 + offset, y1), (x2 + offset, y2), color, 2)
            painter.label(canvas, ko, x1 + offset, y1, color, fallback=english)


def draw_entries(canvas, entries, painter, offsets=(0,)):
    """장면 항목 중 이름 있는 것(등록 이름 붙은 장애물 등)만 상자 + 한글 이름. 장애물·벽은 건너뛴다."""
    for entry in entries:
        if not named(entry):
            continue
        x1, y1, x2, y2 = (int(round(v)) for v in entry["box_xyxy"])
        english = object_name(entry["class_id"], entry.get("yolo_class"))
        color = REGISTERED_COLOR if entry["kind"] == "registered" else YOLO_COLOR
        for offset in offsets:
            cv2.rectangle(canvas, (x1 + offset, y1), (x2 + offset, y2), color, 2)
            painter.label(canvas, korean_name(english), x1 + offset, y1, color, fallback=english)


def named_segments(segments):
    """3D 분할(점·3D 상자)에서 이름 있는 물체만 남긴다. 점 owner 번호를 남은 순서로 다시 매긴다.
    등록 이름이 붙은 YOLO 물체는 등록 색(보라)으로 칠하게 kind를 registered로 바꾼 사본을 쓴다(오른쪽 2D 상자·VLM 화면과 같은 색)."""
    keep = [i for i, e in enumerate(segments["entries"]) if named(e)]
    entries = [dict(e, kind="registered") if e["kind"] == "yolo" and str(e.get("class_id")).startswith("registered:")
               else e for e in (segments["entries"][i] for i in keep)]
    remap = np.full(len(segments["entries"]) + 1, -1, np.int32)
    remap[keep] = np.arange(len(keep), dtype=np.int32)
    owner = remap[segments["owner"]] if len(segments["owner"]) else segments["owner"]
    ok = owner >= 0
    return dict(segments, u=segments["u"][ok], v=segments["v"][ok], owner=owner[ok],
                entries=entries, boxes=[segments["boxes"][i] for i in keep])


def entry_name_label(entry):
    """3D 분할 글씨(names_ko): 한글 이름만. 이름 없으면 빈 글씨."""
    english = object_name(entry.get("class_id"), entry.get("yolo_class"))
    return korean_name(english) if english is not None else ""
