"""검수 300장 반영 효과를 기존 640 혼합 실험과 동일 조건으로 비교한다.

초기 COCO 가중치, 30 epoch, 증강/seed, 고정 Validation/Test는 이전
실사+합성 동시 학습과 같다. 차이는 Train 300장의 사람이 검수한 라벨뿐이다.
Validation 3종 평균으로 checkpoint를 선택하고 그 뒤에만 Test를 평가한다.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import compare_coco_synthetic_mixed_v1 as baseline


ROOT = Path(__file__).resolve().parents[1]
baseline.OUT = ROOT / "data/processed/final_five_coco_synthetic_mixed_reviewed300_v1"
baseline.RUNS = ROOT / "runs/coco_synthetic_mixed_reviewed300_v1"
baseline.RUN_NAME = "yolo11s_coco_real_synthetic_reviewed300_30"
REPORT = ROOT / "reports/baseline_reviewed300_comparison_v1.md"
REFERENCE = ROOT / "runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/fair_summary.json"


def report() -> None:
    """고정 Test에서 기존 모델과 검수 라벨 모델을 같은 도메인별로 비교한다."""
    prior = json.loads(REFERENCE.read_text(encoding="utf-8"))
    latest = json.loads((baseline.RUNS / baseline.RUN_NAME / "fair_summary.json").read_text(encoding="utf-8"))
    lines = [
        "# 검수 300장 라벨 반영 모델 비교",
        "",
        "- 기존/신규 모두 COCO YOLO11s부터 실사+합성 30 epoch, 640 px, batch 32, seed 42",
        "- 신규 모델은 실사 Train의 고유 이미지 300장 라벨만 CVAT 검수본으로 대체",
        "- 각 모델은 AI-Hub·Addverb·LOCO Validation mAP@50 평균으로 epoch를 선택한 뒤 고정 Test 평가",
        "- 반복적인 Test 확인은 연구용 비교이며 독립 현장 성능 보증이 아님",
        f"- 기존 선택 epoch {prior['selected_epoch']}, 신규 선택 epoch {latest['selected_epoch']}",
        "",
        "| Test | 기존 mAP@50 | 신규 mAP@50 | 차이 |",
        "| --- | ---: | ---: | ---: |",
    ]
    for domain in ("aihub", "addverb", "loco"):
        old = prior["test"][domain]["overall"]["map50"]
        new = latest["test"][domain]["overall"]["map50"]
        lines.append(f"| {domain} | {old:.4f} | {new:.4f} | {new-old:+.4f} |")
    lines += ["", "| Test | 클래스 | 기존 mAP@50 | 신규 mAP@50 | 차이 |",
              "| --- | --- | ---: | ---: | ---: |"]
    for domain in ("aihub", "addverb", "loco"):
        for name in baseline.NAMES.values():
            old = prior["test"][domain]["classes"].get(name)
            new = latest["test"][domain]["classes"].get(name)
            if old is None or new is None:
                continue
            before, after = old["map50"], new["map50"]
            lines.append(f"| {domain} | {name} | {before:.4f} | {after:.4f} | {after-before:+.4f} |")
    lines += ["", f"- 신규 모델: `{latest['selected_weight']}`",
              f"- 검수 감사: `{ROOT / 'reports/baseline_error_review_v1_result.md'}`"]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"report={REPORT}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("train", "evaluate", "report"))
    stage = parser.parse_args().stage
    if stage == "train":
        baseline.train()
    elif stage == "evaluate":
        baseline.evaluate()
    else:
        report()


if __name__ == "__main__":
    main()
