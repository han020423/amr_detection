"""동일 초기 가중치와 조건으로 S0/S1/S2 중 한 실험을 학습한다.

이 스크립트는 Test를 열지 않는다. 모든 epoch checkpoint를 저장한 뒤 별도의
다중 도메인 Validation 선택 스크립트로 checkpoint를 고르고 마지막에만 Test한다.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import yaml
from ultralytics import YOLO


CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
EXPERIMENTS = ("s0_real", "s1_synth10", "s2_synth25")


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="실사+합성 비율 실험 학습")
    parser.add_argument("experiment", choices=EXPERIMENTS)
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--mix-root",
        type=Path,
        default=Path("data/processed/synthetic_mix_v1"),
    )
    parser.add_argument(
        "--initial-weight",
        type=Path,
        default=Path(
            "runs/final_five_no_pallet/"
            "yolo11s_final_five_loco_reviewed_continue_v2/weights/multidomain_best.pt"
        ),
    )
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--learning-rate", type=float, default=5e-5)
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    mix_root = resolve(root, args.mix_root)
    data = mix_root / args.experiment / "data.yaml"
    initial_weight = resolve(root, args.initial_weight)
    run_root = root / "runs/synthetic_mix_v1"
    run_name = f"yolo11s_{args.experiment}"
    run_dir = run_root / run_name
    if run_dir.exists():
        raise FileExistsError(f"기존 run을 덮어쓰지 않습니다: {run_dir}")
    if not data.is_file() or not initial_weight.is_file():
        raise FileNotFoundError(f"data 또는 초기 가중치 누락: {data}, {initial_weight}")
    config = yaml.safe_load(data.read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in config["names"].items()}
    if names != CLASSES:
        raise ValueError(f"5-class taxonomy 불일치: {names}")
    train_entries = sum(
        1
        for line in Path(config["train"]).read_text(encoding="utf-8").splitlines()
        if line.strip()
    )

    print(
        f"[{args.experiment}] 시작: {train_entries:,}회 노출, "
        f"epochs={args.epochs}, initial={initial_weight}",
        flush=True,
    )
    model = YOLO(str(initial_weight))
    model.train(
        data=str(data),
        epochs=args.epochs,
        imgsz=640,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        project=str(run_root),
        name=run_name,
        exist_ok=False,
        pretrained=True,
        optimizer="AdamW",
        lr0=args.learning_rate,
        lrf=0.1,
        warmup_epochs=0.5,
        warmup_bias_lr=0.01,
        weight_decay=0.0005,
        cls_pw=0.3,
        cos_lr=True,
        patience=args.epochs,
        seed=args.seed,
        deterministic=True,
        amp=True,
        cache=False,
        save_period=1,
        plots=True,
        val=True,
        close_mosaic=3,
        hsv_h=0.015,
        hsv_s=0.5,
        hsv_v=0.3,
        degrees=0.0,
        translate=0.1,
        scale=0.3,
        shear=0.0,
        perspective=0.0,
        flipud=0.0,
        fliplr=0.5,
        mosaic=0.5,
        mixup=0.0,
        verbose=True,
    )
    weights = run_dir / "weights"
    epoch_weights = sorted(weights.glob("epoch*.pt"))
    if len(epoch_weights) != args.epochs:
        raise RuntimeError(
            f"epoch checkpoint 수 불일치: {len(epoch_weights)} != {args.epochs}"
        )
    summary = {
        "experiment": args.experiment,
        "data": str(data),
        "initial_weight": str(initial_weight),
        "train_entries": train_entries,
        "epochs": args.epochs,
        "batch": args.batch,
        "seed": args.seed,
        "learning_rate": args.learning_rate,
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    (run_dir / "training_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
