"""검수 완료 실사와 Isaac Sim v1을 S0/S1/S2 학습 manifest로 구성한다.

합성 데이터는 train에만 넣고 실사 validation/test는 그대로 고정한다.
노출 비율은 ``synthetic / (real + synthetic)``으로 계산하며, 합성 원본 수보다
필요 노출 수가 많으면 seed 기반 순열을 반복해 균등하게 재노출한다.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import Counter
from pathlib import Path
from typing import Any

import yaml


CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
EXPERIMENTS = {"s0_real": 0.0, "s1_synth10": 0.10, "s2_synth25": 0.25}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="실사+합성 S0/S1/S2 manifest 생성")
    parser.add_argument(
        "--base-data",
        type=Path,
        default=root
        / "data/processed/final_five_addverb_aihub400_loco_reviewed/seed_v3/data.yaml",
    )
    parser.add_argument(
        "--synthetic-data",
        type=Path,
        default=root / "data/processed/isaac_sdg_v1_5000/data.yaml",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=root / "data/processed/synthetic_mix_v1",
    )
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def read_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.resolve().read_text(encoding="utf-8"))


def names(config: dict[str, Any]) -> dict[int, str]:
    raw = config["names"]
    if isinstance(raw, list):
        return {index: str(name) for index, name in enumerate(raw)}
    return {int(index): str(name) for index, name in raw.items()}


def resolve_entry(config_path: Path, config: dict[str, Any], key: str) -> Path:
    value = Path(config[key])
    if value.is_absolute():
        return value.resolve()
    base = Path(config.get("path", config_path.parent))
    if not base.is_absolute():
        base = config_path.parent / base
    return (base / value).resolve()


def read_manifest(path: Path) -> list[Path]:
    if not path.is_file():
        raise FileNotFoundError(f"manifest 누락: {path}")
    result = [
        Path(line.strip()).resolve()
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    if not result:
        raise ValueError(f"빈 manifest: {path}")
    return result


def image_label(image: Path) -> Path:
    parts = list(image.parts)
    try:
        index = len(parts) - 1 - parts[::-1].index("images")
    except ValueError as error:
        raise ValueError(f"images 폴더가 없는 경로: {image}") from error
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def validate_images(images: list[Path], label: str) -> None:
    for image in images:
        if not image.is_file() or not image_label(image).is_file():
            raise FileNotFoundError(f"{label} 이미지 또는 라벨 누락: {image}")


def synthetic_images(config_path: Path, config: dict[str, Any]) -> list[Path]:
    train = resolve_entry(config_path, config, "train")
    if train.is_file():
        return read_manifest(train)
    if not train.is_dir():
        raise FileNotFoundError(f"합성 train 경로 누락: {train}")
    return sorted(
        path.resolve()
        for path in train.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )


def exposure_sample(items: list[Path], count: int, rng: random.Random) -> list[Path]:
    """각 cycle에서 전 항목을 한 번씩 섞어 편중 없이 필요한 노출 수를 만든다."""

    if count <= 0:
        return []
    result: list[Path] = []
    while len(result) < count:
        cycle = items.copy()
        rng.shuffle(cycle)
        result.extend(cycle[: count - len(result)])
    return result


def write_manifest(path: Path, images: list[Path]) -> None:
    path.write_text("\n".join(map(str, images)) + "\n", encoding="utf-8")


def prepare(base_data: Path, synthetic_data: Path, output: Path, seed: int) -> dict[str, Any]:
    base_data = base_data.resolve()
    synthetic_data = synthetic_data.resolve()
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")

    base = read_yaml(base_data)
    synthetic = read_yaml(synthetic_data)
    if names(base) != CLASSES or names(synthetic) != CLASSES:
        raise ValueError("실사와 합성의 5-class taxonomy가 일치하지 않습니다.")

    real_train = read_manifest(resolve_entry(base_data, base, "train"))
    synth_train = synthetic_images(synthetic_data, synthetic)
    validate_images(real_train, "실사")
    validate_images(synth_train, "합성")
    if set(real_train) & set(synth_train):
        raise ValueError("실사와 합성 train 경로가 겹칩니다.")

    validation = resolve_entry(base_data, base, "val")
    test = resolve_entry(base_data, base, "test")
    summary: dict[str, Any] = {
        "base_data": str(base_data),
        "synthetic_data": str(synthetic_data),
        "seed": seed,
        "real_exposures": len(real_train),
        "real_unique": len(set(real_train)),
        "synthetic_unique": len(synth_train),
        "validation": str(validation),
        "test": str(test),
        "experiments": {},
    }
    output.mkdir(parents=True)

    for offset, (experiment, ratio) in enumerate(EXPERIMENTS.items()):
        experiment_dir = output / experiment
        experiment_dir.mkdir()
        synthetic_count = (
            0
            if ratio == 0
            else math.ceil(len(real_train) * ratio / (1.0 - ratio))
        )
        rng = random.Random(seed + offset)
        selected = exposure_sample(synth_train, synthetic_count, rng)
        combined = real_train.copy() + selected
        rng.shuffle(combined)
        train_manifest = experiment_dir / "train.txt"
        write_manifest(train_manifest, combined)
        payload = {
            "path": str(experiment_dir),
            "train": str(train_manifest),
            "val": str(validation),
            "test": str(test),
            "nc": len(CLASSES),
            "names": CLASSES,
        }
        (experiment_dir / "data.yaml").write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        counts = Counter(selected)
        summary["experiments"][experiment] = {
            "target_ratio": ratio,
            "real_exposures": len(real_train),
            "synthetic_exposures": synthetic_count,
            "synthetic_unique_used": len(counts),
            "synthetic_max_repeats": max(counts.values(), default=0),
            "total_exposures": len(combined),
            "actual_ratio": synthetic_count / len(combined),
        }

    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def main() -> int:
    args = parse_args()
    summary = prepare(args.base_data, args.synthetic_data, args.output, args.seed)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
