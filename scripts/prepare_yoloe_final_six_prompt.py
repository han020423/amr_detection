"""다음 자동 라벨링에 사용할 최종 6-class YOLOE visual prompt를 만든다.

YOLOE visual prompt는 일반적인 텍스트 설명이 아니라 사람이 확정한 실제 bbox의
영상 특징을 클래스별로 모아 사용하는 방식이다. 후보를 만들 대상은 아직 검수하지
않은 AI-Hub 이미지이므로, 이미 CVAT에서 확정한 AI-Hub 450장과 Addverb의 균형
표본만 reference로 사용해도 평가 누수가 아니다. 다만 이 prompt로 450장 자체를
다시 성능 평가해서는 안 된다. 그 용도의 누수 없는 성능은 별도 3-fold 보고서에
기록되어 있다.

원본 이미지와 annotation은 읽기만 한다. 생성되는 manifest, YAML, embedding은
모두 ``data/processed`` 아래에 별도로 저장한다.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ultralytics import YOLOE
from ultralytics.models.yolo.yoloe.val import YOLOEDetectValidator

from evaluate_yoloe_aihub_cv3 import (
    CLASSES,
    class_counts,
    collect_aihub,
    select_addverb_prompts,
    write_manifest,
    write_yaml,
)


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="최종 6-class YOLOE visual prompt 생성")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--aihub-data",
        type=Path,
        default=Path("data/processed/final_six_class/aihub_reviewed/data.yaml"),
    )
    parser.add_argument(
        "--addverb-train",
        type=Path,
        default=Path("data/processed/final_six_class/addverb/train.txt"),
    )
    parser.add_argument(
        "--weight", type=Path, default=Path("weights/pretrained/yoloe-26s-seg.pt")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed/yoloe_final_six_prompt")
    )
    parser.add_argument("--addverb-per-class", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """상대경로는 프로젝트 루트 기준으로 고정해 실행 위치 차이를 없앤다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    output = resolve(root, args.output)
    output.mkdir(parents=True, exist_ok=True)

    # AI-Hub는 사람 검수 확정본 450장을 모두 사용한다. Addverb는 한 클래스에
    # 반복 장면이 몰리지 않게 평가 스크립트와 동일한 균형 선별 함수를 사용한다.
    aihub, names = collect_aihub(resolve(root, args.aihub_data))
    if names != CLASSES:
        raise ValueError(f"최종 taxonomy 불일치: {names} != {CLASSES}")
    addverb = select_addverb_prompts(
        resolve(root, args.addverb_train), args.addverb_per_class, args.seed
    )
    reference = sorted(set(aihub + addverb), key=lambda path: str(path).casefold())
    manifest = output / "reference.txt"
    data_yaml = output / "reference.yaml"
    embedding = output / "yoloe26s_final_six_visual_prompt.npz"
    write_manifest(manifest, reference)
    write_yaml(data_yaml, manifest, names)

    # Ultralytics validator가 bbox crop의 visual feature를 클래스별로 집계한다.
    # model.val()은 내부 복사본에만 특징을 남기므로 validator에서 만든 pe를 원본
    # wrapper에 다시 설정한 다음 공개 save API로 저장한다.
    model = YOLOE("yoloe-26s.yaml").load(str(resolve(root, args.weight)))
    validator = YOLOEDetectValidator(
        args={
            "data": str(data_yaml),
            "split": "val",
            "imgsz": args.image_size,
            "batch": args.batch,
            "workers": args.workers,
            "device": args.device,
        }
    )
    prepared = validator.get_model(
        model.model, refer_data=str(data_yaml), load_vp=True
    )
    class_names = [str(prepared.names[index]) for index in range(len(prepared.names))]
    expected_names = [CLASSES[index] for index in sorted(CLASSES)]
    if class_names != expected_names:
        raise ValueError(f"prompt 클래스 순서 불일치: {class_names} != {expected_names}")
    model.set_classes(class_names, prepared.pe)
    model.save_prompt_embeddings(embedding)

    counts = class_counts(reference)
    print(f"reference 이미지: {len(reference):,}장 (AI-Hub {len(aihub):,}, Addverb {len(addverb):,})")
    print(", ".join(f"{CLASSES[index]}={counts[index]:,}" for index in CLASSES))
    print(f"embedding 저장: {embedding}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
