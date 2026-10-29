from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(r"C:\Users\RND-001\prj\amr_detection")
OUT = ROOT / "reports" / "docx_build_260930" / "figures"
OUT.mkdir(parents=True, exist_ok=True)

FONT_REG = Path(r"C:\Windows\Fonts\malgun.ttf")
FONT_BOLD = Path(r"C:\Windows\Fonts\malgunbd.ttf")

NAVY = "#1F3864"
BLUE = "#2F5597"
LIGHT = "#EEF3F9"
GRID = "#D9D9D9"
TEXT = "#222222"
WHITE = "#FFFFFF"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REG), size=size)


def centered(draw: ImageDraw.ImageDraw, xy, text, fnt, fill=TEXT):
    x, y = xy
    box = draw.textbbox((0, 0), text, font=fnt)
    draw.text((x - (box[2] - box[0]) / 2, y - (box[3] - box[1]) / 2), text, font=fnt, fill=fill)


def arrow(draw: ImageDraw.ImageDraw, start, end, fill=BLUE, width=6):
    draw.line([start, end], fill=fill, width=width)
    x2, y2 = end
    x1, y1 = start
    if abs(x2 - x1) >= abs(y2 - y1):
        s = 1 if x2 > x1 else -1
        points = [(x2, y2), (x2 - 22 * s, y2 - 14), (x2 - 22 * s, y2 + 14)]
    else:
        s = 1 if y2 > y1 else -1
        points = [(x2, y2), (x2 - 14, y2 - 22 * s), (x2 + 14, y2 - 22 * s)]
    draw.polygon(points, fill=fill)


def workflow():
    im = Image.new("RGB", (1600, 780), WHITE)
    d = ImageDraw.Draw(im)
    d.text((75, 48), "데이터 준비부터 모델 평가까지", font=font(48, True), fill=NAVY)
    boxes = [
        ("원천 데이터 확인", "이미지·원본 라벨 점검"),
        ("5클래스 재구성", "자동 후보 → 사람 검수"),
        ("평가 데이터 분리", "촬영 묶음별 분할"),
        ("합성 장면 생성", "부족한 장면 보강"),
        ("모델 학습", "실사·합성 구성 비교"),
        ("결과 확인", "3개 Test와 실제 사진"),
    ]
    # Numbered path follows the arrows: top row left→right, then bottom row right→left.
    coords = [
        (80, 165, 500, 390), (590, 165, 1010, 390), (1100, 165, 1520, 390),
        (1100, 535, 1520, 760), (590, 535, 1010, 760), (80, 535, 500, 760),
    ]
    for i, ((t, s), rect) in enumerate(zip(boxes, coords), start=1):
        x1, y1, x2, y2 = rect
        d.rounded_rectangle(rect, radius=24, fill=LIGHT, outline=BLUE, width=4)
        center_x = (x1 + x2) / 2
        d.ellipse((center_x - 36, y1 + 17, center_x + 36, y1 + 89), fill=NAVY)
        centered(d, (center_x, y1 + 53), str(i), font(34, True), WHITE)
        centered(d, (center_x, y1 + 135), t, font(37, True), NAVY)
        centered(d, (center_x, y1 + 188), s, font(27), TEXT)
    arrow(d, (516, 277), (572, 277), width=8)
    arrow(d, (1026, 277), (1082, 277), width=8)
    arrow(d, (1310, 406), (1310, 519), width=8)
    arrow(d, (1084, 647), (1026, 647), width=8)
    arrow(d, (574, 647), (516, 647), width=8)
    im.save(OUT / "workflow.png", quality=95)


def dataset_chart():
    im = Image.new("RGB", (1600, 900), WHITE)
    d = ImageDraw.Draw(im)
    d.text((70, 55), "원천 데이터 규모와 역할", font=font(46, True), fill=NAVY)
    d.line((70, 125, 1530, 125), fill=NAVY, width=4)
    data = [
        ("LOCO", 5593, 151428, "물류 장비·적재물"),
        ("Addverb", 21392, 50636, "AMR·사람·창고 장애물"),
        ("AI-Hub", 32420, 161491, "로봇 시점·국내 환경"),
    ]
    max_images = max(v[1] for v in data)
    left, top, chart_h, base = 190, 220, 470, 690
    d.line((left, base, 1490, base), fill=GRID, width=3)
    d.line((left, top, left, base), fill=GRID, width=3)
    for tick in range(0, 35001, 5000):
        y = base - int(chart_h * tick / 35000)
        d.line((left, y, 1490, y), fill="#ECECEC", width=2)
        d.text((85, y - 16), f"{tick:,}", font=font(20), fill="#666666")
    bar_w = 240
    xs = [320, 720, 1120]
    colors = ["#6789B7", "#2F5597", "#1F3864"]
    for (name, images, boxes, role), x, color in zip(data, xs, colors):
        h = int(chart_h * images / 35000)
        d.rounded_rectangle((x, base - h, x + bar_w, base), radius=12, fill=color)
        centered(d, (x + bar_w / 2, base - h - 35), f"{images:,}장", font(25, True), NAVY)
        centered(d, (x + bar_w / 2, 742), name, font(29, True), NAVY)
        centered(d, (x + bar_w / 2, 790), role, font(20), TEXT)
        centered(d, (x + bar_w / 2, 830), f"원본 bbox {boxes:,}개", font(19), "#666666")
    d.text((190, 160), "이미지 수", font=font(23, True), fill=TEXT)
    im.save(OUT / "dataset_scale.png", quality=95)


def model_chart():
    im = Image.new("RGB", (1600, 650), WHITE)
    d = ImageDraw.Draw(im)
    d.text((70, 26), "초기 실험  단일 데이터와 통합 학습", font=font(45, True), fill=NAVY)
    d.text((70, 86), "최종 5클래스 통합 이전 · 각 평가셋 안에서 같은 시험 이미지로 비교", font=font(28), fill=TEXT)
    d.rectangle((135, 135, 172, 172), fill="#9FB4CF")
    d.text((188, 134), "한 데이터셋만 학습", font=font(27), fill=TEXT)
    d.rectangle((665, 135, 702, 172), fill=BLUE)
    d.text((718, 134), "Addverb와 LOCO 함께 학습", font=font(27), fill=TEXT)
    rows = [("Addverb Test", 0.6296, 0.6587), ("LOCO Test", 0.5507, 0.5913)]
    for idx, (name, single, combined) in enumerate(rows):
        top = 205 + idx * 185
        d.text((80, top + 34), name, font=font(34, True), fill=NAVY)
        d.rounded_rectangle((370, top, 370 + int(single / 0.75 * 1050), top + 52), radius=10, fill="#9FB4CF")
        d.rounded_rectangle((370, top + 61, 370 + int(combined / 0.75 * 1050), top + 113), radius=10, fill=BLUE)
        d.text((385, top + 6), f"단일  {single:.4f}", font=font(30, True), fill=NAVY)
        d.text((385, top + 67), f"통합  {combined:.4f}", font=font(30, True), fill=WHITE)
        d.text((80, top + 129), f"개선 +{combined - single:.4f}", font=font(27, True), fill=NAVY)
    d.text((90, 582), "지표: mAP@50  ·  값이 클수록 탐지 성능이 높음", font=font(27), fill=TEXT)
    im.save(OUT / "model_comparison.png", quality=95)


def fit_cover(path: Path, size=(1600, 900), crop=True) -> Image.Image:
    src = Image.open(path).convert("RGB")
    tw, th = size
    scale = max(tw / src.width, th / src.height) if crop else min(tw / src.width, th / src.height)
    resized = src.resize((round(src.width * scale), round(src.height * scale)), Image.Resampling.LANCZOS)
    if crop:
        x = max(0, (resized.width - tw) // 2)
        y = max(0, (resized.height - th) // 2)
        return resized.crop((x, y, x + tw, y + th))
    canvas = Image.new("RGB", size, WHITE)
    canvas.paste(resized, ((tw - resized.width) // 2, (th - resized.height) // 2))
    return canvas


def dataset_samples():
    paths = [
        ROOT / "loco/dataset/dataset/subset-3/2019-12-17_10/Cam1/1576593978.8472974.jpg",
        ROOT / "data/processed/addverb_v1/train/images/1694032512155913353_camera4_png_jpg.rf.9561b6c0330979f1d6a27f84104f28cf.jpg",
        Path(r"C:\Users\RND-001\Downloads\121.로봇 관점 주행 영상 데이터\01.데이터\1.Training\1.원천데이터_230202_add\S(특수상황)\I(산업시설)\1.이미지\TS_S_I_001~024\S_I_018\images\frame_018360.jpg"),
    ]
    paths.append(sorted((ROOT / "data/processed/isaac_sdg_ultra_complex_clutter2004_v8/images").rglob("*.png"))[0])
    labels = ["LOCO", "Addverb", "AI-Hub", "합성 데이터"]
    descriptions = ["이동식 카메라 창고", "저상 로봇 시점", "산업시설 로봇 시점", "Isaac Sim 생성 장면"]
    im = Image.new("RGB", (1600, 900), WHITE)
    d = ImageDraw.Draw(im)
    panel_w = 750
    image_h = 325
    for i, (p, lab, desc) in enumerate(zip(paths, labels, descriptions)):
        source = Image.open(p).convert("RGB")
        scale = min((panel_w - 12) / source.width, image_h / source.height)
        panel = source.resize((round(source.width * scale), round(source.height * scale)), Image.Resampling.LANCZOS)
        col, row = i % 2, i // 2
        x = 25 + col * 800
        panel_top = 25 + row * 435
        y = panel_top + 57 + (image_h - panel.height) // 2
        d.rectangle((x, panel_top, x + panel_w, panel_top + 405), fill="#F7F9FC", outline=GRID, width=4)
        d.rectangle((x, panel_top, x + panel_w, panel_top + 55), fill=NAVY)
        centered(d, (x + panel_w / 2, panel_top + 27), lab, font(30, True), WHITE)
        im.paste(panel, (x + (panel_w - panel.width) // 2, y))
        centered(d, (x + panel_w / 2, panel_top + 385), desc, font(23, True), NAVY)
    im.save(OUT / "dataset_samples.png", quality=95)


def derived_photos():
    synthetic_dir = ROOT / "data/processed/isaac_sdg_ultra_complex_clutter2004_v8/images"
    samples = sorted(synthetic_dir.rglob("*.png"))[:6]
    syn_canvas = Image.new("RGB", (1600, 900), WHITE)
    syn_draw = ImageDraw.Draw(syn_canvas)
    cell_w, cell_h = 510, 390
    for i, sample in enumerate(samples):
        source = Image.open(sample).convert("RGB")
        scale = min((cell_w - 12) / source.width, (cell_h - 12) / source.height)
        panel = source.resize((round(source.width * scale), round(source.height * scale)), Image.Resampling.LANCZOS)
        col, row = i % 3, i // 3
        x = 25 + col * 525
        y = 45 + row * 420
        syn_draw.rectangle((x, y, x + cell_w, y + cell_h), fill="#F7F9FC", outline=GRID, width=3)
        syn_canvas.paste(panel, (x + (cell_w - panel.width) // 2, y + (cell_h - panel.height) // 2))
    syn_canvas.save(OUT / "synthetic_samples.png", quality=95)

    real = ROOT / "artifacts/real_media_test/20260928_154651/annotated/0001_test2_pred.jpg"
    if real.exists():
        fit_cover(real, (1600, 900), crop=False).save(OUT / "real_detection.png", quality=95)


if __name__ == "__main__":
    workflow()
    dataset_chart()
    model_chart()
    dataset_samples()
    derived_photos()
    print(f"created figures in {OUT}")
