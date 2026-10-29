"""현재 5-class 모델을 Isaac Sim 합성 데이터로 짧게 선행학습한다."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import yaml
from ultralytics import YOLO


CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Isaac Sim 합성 선행학습")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--data",
        type=Path,
        default=Path("data/processed/isaac_sdg_v1_5000/data.yaml"),
    )
    parser.add_argument(
        "--initial-weight",
        type=Path,
        default=Path(
            "runs/final_five_no_pallet/"
            "yolo11s_final_five_loco_reviewed_continue_v2/weights/multidomain_best.pt"
        ),
    )
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--device", default="0")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--learning-rate", type=float, default=5e-5)
    parser.add_argument("--warmup-epochs", type=float, default=0.5)
    parser.add_argument("--close-mosaic", type=int, default=2)
    parser.add_argument(
        "--run-root",
        type=Path,
        default=Path("runs/synthetic_two_stage_v1"),
    )
    parser.add_argument("--run-name", default="yolo11s_synthetic_pretrain")
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    data = resolve(root, args.data)
    initial_weight = resolve(root, args.initial_weight)
    run_root = resolve(root, args.run_root)
    run_name = args.run_name
    run_dir = run_root / run_name
    if run_dir.exists():
        raise FileExistsError(f"기존 run을 덮어쓰지 않습니다: {run_dir}")
    if not data.is_file() or not initial_weight.is_file():
        raise FileNotFoundError(f"data 또는 초기 가중치 누락: {data}, {initial_weight}")
    config = yaml.safe_load(data.read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in config["names"].items()}
    if names != CLASSES:
        raise ValueError(f"5-class taxonomy 불일치: {names}")
    train_dir = (Path(config.get("path", data.parent)) / config["train"]).resolve()
    train_images = sorted(
        path
        for path in train_dir.iterdir()
        if path.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    if len(train_images) != 4215:
        raise ValueError(f"예상과 다른 합성 train 수: {len(train_images)}")

    model = YOLO(str(initial_weight))
    model.train(
        data=str(data),
        epochs=args.epochs,
        imgsz=args.image_size,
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
        warmup_epochs=args.warmup_epochs,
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
        close_mosaic=args.close_mosaic,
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
    if len(list(weights.glob("epoch*.pt"))) != args.epochs:
        raise RuntimeError("합성 선행학습 epoch checkpoint가 모두 저장되지 않았습니다.")
    summary = {
        "stage": "synthetic_pretrain",
        "data": str(data),
        "initial_weight": str(initial_weight),
        "synthetic_train": len(train_images),
        "epochs": args.epochs,
        "image_size": args.image_size,
        "learning_rate": args.learning_rate,
        "warmup_epochs": args.warmup_epochs,
        "close_mosaic": args.close_mosaic,
        "seed": args.seed,
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    (run_dir / "training_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
