"""영상 추론 JSONL의 탐지 빈도와 시각 검토 자료를 생성한다(정답 평가 아님).

predict_real_media.py가 끝난 결과 폴더를 입력한다. 전체 시간의 균등 표본과
각 클래스의 높은/낮은 점수, 화면상 작은 박스 사례를 선택해 원본·박스 표시본을
짝으로 저장한다. 이 선택은 오류 후보를 찾는 방법이지 오탐/미탐의 자동 판정이
아니다. 박스 빈도는 같은 물체를 여러 프레임에서 반복 집계한 값이다.

모델 재추론, 원본/기존 결과 덮어쓰기, 라벨 생성은 하지 않는다. 동일 시퀀스의
학습 이미지 수를 실제 Train 목록에서 조사하고 독립 시험과 구분한다.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import html
import json
import math
from pathlib import Path
import shutil

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]


def sample_indices(count: int, samples: int) -> list[int]:
    """앞부분만 보지 않도록 전체 길이를 균등 간격으로 나눈다."""
    if count <= 0 or samples <= 0:
        raise ValueError("프레임 수와 표본 수는 양수여야 합니다.")
    return sorted(set(int(i) for i in np.linspace(0, count - 1, min(count, samples))))


def interval_indices(rows: list[dict], seconds: float) -> list[int]:
    """오류 후보에 치우치지 않도록 영상 전체를 지정한 시간 간격으로 표본화한다.

    프레임 번호를 FPS로 추측하지 않고 추론 기록의 실제 시각을 사용한다.
    마지막 프레임도 포함한다. 모든 원본 프레임을 검수했다는 의미는 아니다.
    """
    if not rows or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("시간 간격은 양수여야 하며 프레임 기록이 필요합니다.")
    indices = []
    next_ms = 0.0
    for i, row in enumerate(rows):
        if row["timestamp_ms"] >= next_ms:
            indices.append(i)
            next_ms += seconds * 1000
    if indices[-1] != len(rows) - 1:
        indices.append(len(rows) - 1)
    return indices


def equivalent_side(detection: dict, row: dict, imgsz: int) -> float:
    """원본 박스 면적을 모델 입력의 등가 정사각형 한 변 크기로 환산한다.

    4K를 640 letterbox로 줄이면 작은 객체의 유효 픽셀 수도 줄어든다.
    width/height 또는 GT 객체 크기가 아니며 예측 박스 크기만 설명하는 지표다.
    """
    x1, y1, x2, y2 = detection["xyxy"]
    return math.sqrt(max(0, x2 - x1) * max(0, y2 - y1)) * imgsz / max(row["width"], row["height"])


def collect_statistics(rows: list[dict], classes: dict, imgsz: int) -> dict:
    """탐지된 프레임/박스/점수/작은 박스 수를 집계하며 정확도와 구분한다."""
    counts = Counter()
    frames = Counter()
    low = Counter()
    small = Counter()
    for row in rows:
        frames.update(set(d["class_name"] for d in row["detections"]))
        for detection in row["detections"]:
            name = detection["class_name"]
            counts[name] += 1
            low[name] += detection["confidence"] < 0.30
            small[name] += equivalent_side(detection, row, imgsz) < 16
    return {name: {"box_appearances": counts[name], "frames_with_prediction": frames[name],
                   "predicted_frame_ratio": frames[name] / len(rows),
                   "boxes_below_0_30": low[name], "boxes_equivalent_side_below_16px": small[name]}
            for name in classes.values()}


def select_review(rows: list[dict], classes: dict, imgsz: int, samples: int) -> dict[int, list[str]]:
    """시간 균등 표본 및 클래스별 점수/크기 극단값을 합쳐 검토 근거를 남긴다."""
    selected = defaultdict(list)
    for i in sample_indices(len(rows), samples):
        selected[i].append("uniform_time_sample")
    for name in classes.values():
        candidates = [(i, d) for i, row in enumerate(rows) for d in row["detections"] if d["class_name"] == name]
        if not candidates:
            continue
        for reason, criterion in (("highest_confidence", lambda pair: -pair[1]["confidence"]),
                                  ("lowest_confidence", lambda pair: pair[1]["confidence"]),
                                  ("smallest_predicted_box", lambda pair: equivalent_side(pair[1], rows[pair[0]], imgsz))):
            i, _ = min(candidates, key=criterion)
            selected[i].append(f"{name}:{reason}")
    return dict(sorted(selected.items()))


def save_review_pairs(rows: list[dict], selected: dict[int, list[str]], output: Path) -> list[dict]:
    """원본 영상을 seek해 원본/예측 박스의 비교 쌍과 목록을 저장한다. 정답 라벨은 아니다."""
    capture = cv2.VideoCapture(rows[0]["source"])
    if not capture.isOpened():
        raise ValueError("검토 자료를 만들 원본 영상을 열지 못했습니다.")
    items = []
    try:
        for number, (i, reasons) in enumerate(selected.items()):
            row = rows[i]
            capture.set(cv2.CAP_PROP_POS_FRAMES, row["frame_index"])
            ok, frame = capture.read()
            if not ok or round(capture.get(cv2.CAP_PROP_POS_FRAMES)) != row["frame_index"] + 1:
                raise ValueError(f"원본 프레임 seek/읽기 실패: {row['frame_index']}")
            # 박스는 원본 픽셀 좌표로 읽는다. 보기용 축소 좌표에 그리지 않는다.
            annotated = frame.copy()
            for detection in row["detections"]:
                x1, y1, x2, y2 = map(round, detection["xyxy"])
                cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 4)
                text = f"{detection['class_name']} {detection['confidence']:.2f}"
                cv2.putText(annotated, text, (x1, max(35, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 255, 0), 3)
            width = 960
            height = round(frame.shape[0] * width / frame.shape[1])
            left = Image.fromarray(cv2.cvtColor(cv2.resize(frame, (width, height)), cv2.COLOR_BGR2RGB))
            right = Image.fromarray(cv2.cvtColor(cv2.resize(annotated, (width, height)), cv2.COLOR_BGR2RGB))
            canvas = Image.new("RGB", (width * 2, height + 70), "white")
            canvas.paste(left, (0, 70))
            canvas.paste(right, (width, 70))
            seconds = row["timestamp_ms"] / 1000
            title = f"{int(seconds // 60):02d}:{seconds % 60:05.2f} | frame {row['frame_index']} | original (left) / predictions (right)"
            draw = ImageDraw.Draw(canvas)
            draw.text((12, 8), title, fill="black", font_size=22)
            draw.text((12, 38), " | ".join(reasons), fill="black", font_size=18)
            path = output / f"pair_{number:03d}_frame_{row['frame_index']:06d}.jpg"
            canvas.save(path, quality=95)
            items.append({"frame_index": row["frame_index"], "timestamp_ms": row["timestamp_ms"],
                          "reasons": reasons, "pair": str(path), "detections": row["detections"]})
    finally:
        capture.release()
    # 12개씩 묶은 목록을 만든다. 개별 비교 쌍은 더 큰 해상도로 보존해 세부 검토에 사용한다.
    for start in range(0, len(items), 12):
        batch = items[start:start + 12]
        sheet = Image.new("RGB", (1920, math.ceil(len(batch) / 2) * 305), "white")
        for j, item in enumerate(batch):
            with Image.open(item["pair"]) as pair:
                sheet.paste(pair.resize((960, 305)), ((j % 2) * 960, (j // 2) * 305))
        sheet.save(output / f"contact_{start // 12:02d}.jpg", quality=95)
    return items


ERROR_STYLES = {
    "background_fp": ("오탐", "FP", "#f44336", "false_positive"),
    "miss": ("미탐", "FN", "#2196ff", "false_negative"),
    "duplicate": ("중복", "DUP", "#ff9900", "duplicates"),
}


def error_regions(findings: dict, manual: dict, rows: list[dict]) -> list[dict]:
    """수동 판정과 표시 좌표를 대조해 누락/중복 없이 오류 영역을 만든다.

    오탐·중복은 실제 추론 좌표를 그대로 사용한다. 미탐은 예측 박스가 없으므로
    사람이 원본을 보고 지정한 960×540 기준 참고 영역을 원본 크기로 환산한다.
    참고 영역은 정답 bbox가 아니며 YOLO 라벨로 변환하거나 저장하지 않는다.
    """
    misses = {(x["frame_index"], x["class_name"]): x["boxes"] for x in manual["miss_regions"]}
    duplicates = {(x["frame_index"], x["class_name"]): x["indices"]
                  for x in manual["duplicate_prediction_indices"]}
    result, seen, serial = [], set(), Counter()
    for finding in findings["findings"]:
        frame, kind, name = finding["frame_index"], finding["kind"], finding["class_name"]
        key = frame, kind, name
        if key in seen or kind not in ERROR_STYLES or not 0 <= frame < len(rows):
            raise ValueError(f"잘못되거나 중복된 판정: {key}")
        seen.add(key)
        row = rows[frame]
        if row["frame_index"] != frame:
            raise ValueError("프레임 인덱스가 추론 기록과 다릅니다.")
        if kind == "miss":
            boxes = [[v * (row["width"] / 960 if i % 2 == 0 else row["height"] / 540)
                      for i, v in enumerate(box)] for box in misses[(frame, name)]]
            indices = [None] * len(boxes)
        else:
            indices = finding["prediction_indices"] if kind == "background_fp" else duplicates[(frame, name)]
            if len(indices) != len(set(indices)):
                raise ValueError("같은 예측 박스를 두 번 표시할 수 없습니다.")
            detections = [row["detections"][i] for i in indices]
            if any(d["class_name"] != name for d in detections):
                raise ValueError(f"판정 클래스와 실제 예측 클래스 불일치: {key}")
            boxes = [d["xyxy"] for d in detections]
        if len(boxes) != finding["count"]:
            raise ValueError(f"보고한 오류 수와 표시 박스 수 불일치: {key}")
        for box, index in zip(boxes, indices):
            x1, y1, x2, y2 = box
            if not all(math.isfinite(v) for v in box) or not (0 <= x1 < x2 <= row["width"] and 0 <= y1 < y2 <= row["height"]):
                raise ValueError(f"표시 박스가 원본 범위를 벗어났습니다: {key}, {box}")
            serial[kind] += 1
            result.append({**finding, "id": f"{ERROR_STYLES[kind][1]}{serial[kind]:02d}",
                           "xyxy": box, "prediction_index": index})
    actual = defaultdict(Counter)
    for region in result:
        actual[region["kind"]][region["class_name"]] += 1
    if dict(actual) != findings["summary"]["confirmed_minimum_by_kind_and_class"]:
        raise ValueError("전체 표시 박스 집계가 원래 수동 판정 집계와 다릅니다.")
    return result


def draw_error_overlay(original: Image.Image, row: dict, regions: list[dict], font_path: Path,
                       show_labels: bool = True) -> Image.Image:
    """기존 예측은 회색, 사람이 확인한 오류는 유형별 색으로 표시한다.

    오류 박스는 검토용 사본에만 추가한다. 예측이 없던 위치를 표시했다는 이유로
    해당 박스를 모델 예측/학습용 라벨로 오해하지 않도록 제목에 명시한다.
    작은 객체도 찾을 수 있게 최소 두께와 검정 배경의 ID·클래스 표기를 사용한다.
    """
    annotated = original.copy()
    draw = ImageDraw.Draw(annotated)
    font = ImageFont.truetype(str(font_path), 38)
    for d in row["detections"]:
        draw.rectangle(d["xyxy"], outline="#b6b6b6", width=3)
    for r in regions:
        color = ERROR_STYLES[r["kind"]][2]
        draw.rectangle(r["xyxy"], outline=color, width=12)
        if not show_labels:
            continue
        text = f'{r["id"]} {ERROR_STYLES[r["kind"]][0]} {r["class_name"]}'
        x, y = r["xyxy"][:2]
        width = draw.textlength(text, font=font) + 18
        # 화면 가장자리의 박스도 글자가 잘리지 않도록 제목만 안쪽으로 옮긴다.
        x = min(max(0, x), original.width - width)
        y = max(0, y - 55)
        draw.rectangle((x, y, x + width, y + 52), fill="#111111")
        draw.text((x + 8, y + 2), text, fill=color, font=font)
    return annotated


def error_header(image: Image.Image, title: str, font_path: Path) -> Image.Image:
    """한글 폰트로 시각·색상 의미를 넣어 이미지 단독으로도 해석할 수 있게 한다."""
    canvas = Image.new("RGB", (image.width, image.height + 100), "#111827")
    canvas.paste(image, (0, 100))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(str(font_path), 24)
    draw.text((12, 8), title, fill="white", font=font)
    small = ImageFont.truetype(str(font_path), 19)
    legend = ("빨강: 오탐 | 파랑: 미탐 위치(참고) | 주황: 중복 | 회색: 기존 예측 | 정답/학습 라벨 아님"
              if image.width >= 1200 else "빨강 오탐 | 파랑 미탐(참고) | 주황 중복 | 회색 예측")
    draw.text((12, 49), legend,
              fill="white", font=small)
    return canvas


def save_error_contacts(entries: list[dict], output: Path, font_path: Path) -> None:
    """유형별 확대 캡처를 6개씩 묶어 폴더에서도 빠짐없이 훑어볼 수 있게 한다.

    개별 확대 이미지가 상세 근거이고 이 목록은 위치 안내용이다. 비율을 유지해
    여백 안에 배치하며, 목록을 축소해서 보는 것만으로 작은 객체를 판단하지 않는다.
    """
    font = ImageFont.truetype(str(font_path), 22)
    for kind, (label, _, color, folder) in ERROR_STYLES.items():
        batch_all = [e for e in entries if e["kind"] == kind]
        for start in range(0, len(batch_all), 6):
            batch = batch_all[start:start + 6]
            canvas = Image.new("RGB", (1280, math.ceil(len(batch) / 2) * 440), "#111827")
            draw = ImageDraw.Draw(canvas)
            for i, entry in enumerate(batch):
                left, top = (i % 2) * 640, (i // 2) * 440
                draw.text((left + 10, top + 4), f'{entry["id"]} {label} {entry["class_name"]}', fill=color, font=font)
                with Image.open(output / entry["crop"]) as image:
                    image.thumbnail((620, 390))
                    canvas.paste(image, (left + (640 - image.width) // 2, top + 42))
            canvas.save(output / folder / f"overview_{start // 6:02d}.jpg", quality=95)


def save_error_gallery(rows: list[dict], findings: dict, manual: dict, output: Path, font_path: Path) -> dict:
    """모든 확정 오류의 전체 캡처·확대 이미지·유형별 폴더·오프라인 목록을 만든다.

    기존 추론 결과만 읽으며 모델 재추론이나 원본/기존 분석 덮어쓰기를 하지 않는다.
    HTML은 인터넷이나 외부 라이브러리 없이 동작한다. 이미지 파일을 클릭하면
    원본 캡처 크기로 열 수 있고 유형 및 클래스 필터로 필요한 오류만 볼 수 있다.
    """
    regions = error_regions(findings, manual, rows)
    if not font_path.is_file():
        raise ValueError(f"한글 표시 폰트가 없습니다: {font_path}")
    output.mkdir(exist_ok=False)
    for folder in ["frames", "crops", "uncertain", *(s[3] for s in ERROR_STYLES.values())]:
        (output / folder).mkdir()
    grouped = defaultdict(list)
    for r in regions:
        grouped[r["frame_index"]].append(r)
    capture = cv2.VideoCapture(rows[0]["source"])
    if not capture.isOpened():
        raise ValueError("원본 영상 열기 실패")
    cards, entries = [], []
    try:
        for frame_index, batch in sorted(grouped.items()):
            row = rows[frame_index]
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            ok, frame = capture.read()
            if not ok or round(capture.get(cv2.CAP_PROP_POS_FRAMES)) != frame_index + 1:
                raise ValueError(f"원본 프레임 읽기 실패: {frame_index}")
            original = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            if original.size != (row["width"], row["height"]):
                raise ValueError("원본 영상 크기와 추론 좌표 기준 불일치")
            annotated = draw_error_overlay(original, row, batch, font_path)
            crop_base = draw_error_overlay(original, row, batch, font_path, show_labels=False)
            seconds = row["timestamp_ms"] / 1000
            time = f"{int(seconds // 60):02d}:{seconds % 60:05.2f}"
            title = f"{time} | 프레임 {frame_index} | " + " · ".join(r["id"] for r in batch)
            preview = annotated.resize((1920, round(original.height * 1920 / original.width)))
            file = f"frame_{frame_index:06d}.jpg"
            error_header(preview, title, font_path).save(output / "frames" / file, quality=95)
            # 폴더만 열어도 유형별로 찾도록 같은 캡처를 해당 오류 유형 폴더에 둔다.
            # 두 유형이 함께 있는 장면은 두 폴더에 존재하며, 집계는 findings 기준이다.
            kinds = sorted(set(r["kind"] for r in batch))
            for kind in kinds:
                shutil.copyfile(output / "frames" / file, output / ERROR_STYLES[kind][3] / file)
            figures = []
            for r in batch:
                x1, y1, x2, y2 = r["xyxy"]
                pad = max(100, min(350, (x2 - x1 + y2 - y1) * .25))
                bounds = (max(0, int(x1 - pad)), max(0, int(y1 - pad)),
                          min(original.width, math.ceil(x2 + pad)), min(original.height, math.ceil(y2 + pad)))
                # 확대본에는 박스만 그리고 ID/클래스는 제목에 표시한다.
                # 원본 글자까지 확대하면 작은 객체를 가리거나 글자가 잘리기 때문이다.
                crop = crop_base.crop(bounds)
                # 작은 객체는 원본 4K에서 잘라 확대한다. 축소된 비교 JPG를 재확대하지 않는다.
                width = min(960, max(640, crop.width))
                crop = crop.resize((width, round(crop.height * width / crop.width)))
                crop_path = f"crops/{r['id']}_frame_{frame_index:06d}.jpg"
                error_header(crop, f'{time} | {r["id"]} {r["class_name"]}', font_path).save(output / crop_path, quality=95)
                caption = html.escape(f'{r["id"]} — {r["reason"]}')
                figures.append(f'<figure><a href="{crop_path}" target="_blank"><img src="{crop_path}" loading="lazy" alt="{caption}"></a><figcaption>{caption}</figcaption></figure>')
                entries.append({**r, "timestamp_ms": row["timestamp_ms"], "capture": f"frames/{file}",
                                "crop": crop_path, "crop_original_bounds": bounds})
            names = sorted(set(r["class_name"] for r in batch))
            cards.append(f'<article data-kinds="{" ".join(kinds)}" data-classes="{" ".join(names)}"><h2>{time} · 프레임 {frame_index}</h2><a href="frames/{file}" target="_blank"><img class="full" src="frames/{file}" loading="lazy" alt="{title}"></a><details><summary>오류 위치 확대 {len(batch)}개 보기</summary><div class="crops">{"".join(figures)}</div></details></article>')
        # 최초 판정에서 제외한 사례도 감추지 않고 원본 캡처로 따로 남긴다.
        # 보이지 않는 객체에 가짜 미탐 박스를 그리지 않으며 확정 오류 수에도 더하지 않는다.
        retracted = []
        for item in findings.get("retracted_findings", []):
            frame_index = item["frame_index"]
            row = rows[frame_index]
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            ok, frame = capture.read()
            if not ok or round(capture.get(cv2.CAP_PROP_POS_FRAMES)) != frame_index + 1:
                raise ValueError("보류 장면 원본 읽기 실패")
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            image.thumbnail((1920, 1080))
            seconds = row["timestamp_ms"] / 1000
            time = f"{int(seconds // 60):02d}:{seconds % 60:05.2f}"
            file = f"uncertain/frame_{frame_index:06d}.jpg"
            error_header(image, f"{time} | 판정 보류 — 확정 미탐에서 제외", font_path).save(output / file, quality=95)
            reason = html.escape(item["reason"])
            cards.append(f'<article data-kinds="uncertain" data-classes="{item["class_name"]}"><h2>{time} · 판정 보류 · 프레임 {frame_index}</h2><p>{reason}</p><a href="{file}" target="_blank"><img class="full" src="{file}" loading="lazy" alt="판정 보류 원본"></a></article>')
            retracted.append({**item, "capture": file})
    finally:
        capture.release()
    save_error_contacts(entries, output, font_path)
    totals = Counter(r["kind"] for r in regions)
    summary = {"source": rows[0]["source"], "capture_frames": len(grouped) + len(retracted),
               "confirmed_error_frames": len(grouped), "retracted_findings": retracted,
               "region_counts": dict(totals), "scope": findings["scope"],
               "note": "수동 확인한 오류 참고 위치. GT/학습 라벨 아님. 같은 객체 반복 출현 포함",
               "regions": entries}
    (output / "gallery_manifest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # HTML 데이터는 escape 처리한다. 외부 요청·업로드·모델 실행 없이 로컬 이미지 필터만 수행한다.
    options = ''.join(f'<option>{html.escape(name)}</option>' for name in sorted(set(r["class_name"] for r in regions)))
    page = '''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>영상 오탐·미탐 직접 검토</title>
<style>body{margin:0;background:#eef1f5;color:#172033;font-family:system-ui,"Malgun Gothic",sans-serif}header{position:sticky;top:0;z-index:2;background:#fff;padding:16px 24px;border-bottom:1px solid #ccd3df}h1{font-size:23px;margin:0 0 9px}p{margin:7px 0}select,button{padding:9px;font-size:16px;margin:4px}main{max-width:1440px;margin:20px auto;padding:0 16px}article{background:white;padding:16px;margin-bottom:24px;border:1px solid #ccd3df;border-radius:8px}h2{font-size:20px;margin:0 0 12px}img.full{width:100%}summary{cursor:pointer;padding:14px;background:#f0f4fa;font-weight:600}.crops{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px}figure{margin:8px 0}figure img{width:100%}figcaption{padding:8px;line-height:1.5}[hidden]{display:none!important}.fp{color:#cf2424}.fn{color:#086ac5}.dup{color:#ad5900}</style>
<header><h1>S_I_051 — 직접 확인한 오류 캡처</h1><p>CAPTURES개 장면 (확정 CONFIRMED개 / 판정 보류 RETRACTED개) · <span class="fp">오탐 FP_COUNT건(빨강)</span> · <span class="fn">미탐 FN_COUNT건(파랑)</span> · <span class="dup">중복 DUP_COUNT건(주황)</span></p><p>기존 예측은 회색. 미탐 박스는 위치 안내용이며 정답 라벨이 아닙니다. 5초 간격 361장 중 확인한 최소 오류만 수록. 같은 물체의 반복 출현 포함. 4K 확대 후 앞선 팔레트잭 미탐 RETRACTED건을 확정 집계에서 제외했습니다.</p>
<label>유형 <select id="kind"><option value="">전체</option><option value="background_fp">오탐</option><option value="miss">미탐</option><option value="duplicate">중복</option><option value="uncertain">판정 보류·정정</option></select></label><label>클래스 <select id="class"><option value="">전체</option>OPTIONS</select></label><button id="expand">확대 위치 모두 펼치기</button><span id="visible"></span><p>사진 클릭: 큰 이미지 열기 · 각 장면 아래 ‘오류 위치 확대’ 클릭: 상세 근거 확인</p></header><main>CARDS</main>
<script>const cards=[...document.querySelectorAll('article')];const k=document.querySelector('#kind'),c=document.querySelector('#class');function filter(){let n=0;for(const a of cards){a.hidden=!!((k.value&&!a.dataset.kinds.split(' ').includes(k.value))||(c.value&&!a.dataset.classes.split(' ').includes(c.value)));if(!a.hidden)n++}document.querySelector('#visible').textContent=`표시 ${n}개 장면`}k.onchange=c.onchange=filter;document.querySelector('#expand').onclick=()=>{const all=cards.filter(a=>!a.hidden).map(a=>a.querySelector('details')).filter(Boolean);const open=all.some(a=>!a.open);all.forEach(a=>a.open=open)};filter();</script></html>'''
    for key, value in {"CAPTURES": str(len(grouped) + len(retracted)), "CONFIRMED": str(len(grouped)),
                       "RETRACTED": str(len(retracted)), "FP_COUNT": str(totals["background_fp"]),
                       "FN_COUNT": str(totals["miss"]), "DUP_COUNT": str(totals["duplicate"]),
                       "OPTIONS": options, "CARDS": ''.join(cards)}.items():
        page = page.replace(key, value)
    (output / "index.html").write_text(page, encoding="utf-8")
    return {k: v for k, v in summary.items() if k != "regions"}


def main() -> int:
    """완료된 단일 영상의 결과만 검사하고 별도 새 review 폴더에 자료를 생성한다."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", required=True, type=Path, help="predict_real_media.py의 완료된 결과 폴더")
    parser.add_argument("--samples", type=int, default=24)
    parser.add_argument("--interval-seconds", type=float,
                        help="전체 시간의 일정 간격 표본만 생성. 클래스 점수 극단값은 추가하지 않음")
    parser.add_argument("--review-output", type=Path, help="새 검토 폴더. 기존 검토 자료는 덮어쓰지 않음")
    parser.add_argument("--findings", type=Path, help="직접 판정 JSON. 지정하면 확정 오류 캡처 모드")
    parser.add_argument("--regions", type=Path, help="미탐 참고 영역·중복 예측 인덱스 JSON")
    parser.add_argument("--font", type=Path, help="오류 캡처에서 사용할 한글 TTF 폰트")
    parser.add_argument("--frames", type=int, nargs="*", default=[],
                        help="추가로 비교할 0부터 시작하는 프레임 번호(예: --frames 28 1082)")
    parser.add_argument("--train-manifest", type=Path, default=ROOT / "data/processed/final_five_coco_synthetic_mixed_v1/train.txt")
    parser.add_argument("--sequence", required=True, help="학습 목록에서 대조할 실제 시퀀스 식별자")
    args = parser.parse_args()
    summary = json.loads((args.result / "summary.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in (args.result / "detections.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(summary["files"]) != 1 or summary["files"][0]["type"] != "video" or len(rows) != summary["files"][0]["frames"]:
        raise ValueError("프레임 수가 일치하는 단일 영상의 완료 결과만 분석할 수 있습니다.")
    if not rows or any(row["source"] != rows[0]["source"] or row["frame_index"] != i for i, row in enumerate(rows)):
        raise ValueError("source/프레임 번호가 일치하지 않습니다.")
    if args.findings:
        if not args.regions or not args.font:
            parser.error("오류 캡처에는 --regions 및 --font가 필요합니다.")
        findings = json.loads(args.findings.read_text(encoding="utf-8"))
        manual = json.loads(args.regions.read_text(encoding="utf-8"))
        result = save_error_gallery(rows, findings, manual,
                                    args.review_output or args.result / "error_gallery", args.font)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return 0
    if args.interval_seconds is not None:
        selected = {i: ["fixed_interval_sample"] for i in interval_indices(rows, args.interval_seconds)}
    else:
        selected = select_review(rows, summary["classes"], summary["settings"]["imgsz"], args.samples)
    # 실행 중 발견한 사례도 최종 표본에 포함한다. 시간 균등/극단값 표본만으로는
    # 특정 미탐이나 중복 박스 장면을 반드시 선택할 수 없기 때문이다.
    for frame_index in args.frames:
        if not 0 <= frame_index < len(rows):
            raise ValueError(f"추가 프레임 번호가 영상 범위를 벗어납니다: {frame_index}")
        selected.setdefault(frame_index, []).append("manual_case_review")
    selected = dict(sorted(selected.items()))
    output = args.review_output or args.result / "review"
    output.mkdir(exist_ok=False)
    items = save_review_pairs(rows, selected, output)
    train = args.train_manifest.read_text(encoding="utf-8").splitlines()
    statistics = {"frames": len(rows), "source": rows[0]["source"], "settings": summary["settings"],
                  "classes": collect_statistics(rows, summary["classes"], summary["settings"]["imgsz"]),
                  "selected_pairs": len(items),
                  "sample_selection": "fixed time interval" if args.interval_seconds is not None else "uniform time and per-class score/size extremes",
                  "interval_seconds": args.interval_seconds,
                  "manual_case_frames": args.frames,
                  "sequence_train_entries": sum(args.sequence in line for line in train),
                  "train_manifest": str(args.train_manifest), "sequence": args.sequence,
                  "note": "prediction frequencies and review candidates only; no GT, mAP, precision, recall or unique-object count"}
    for name, value in (("statistics.json", statistics), ("review_manifest.json", items)):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(statistics, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
