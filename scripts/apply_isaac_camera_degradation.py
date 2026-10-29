"""Isaac RGB에 라벨 기하를 보존하는 Gemini 335L 유사 영상 열화를 적용한다.

밝기·색·노이즈·블러·압축만 바꾸며 resize/crop/warp를 하지 않는다. 따라서
Replicator의 tight 2D bbox 좌표는 그대로 유효하다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
from pathlib import Path
from typing import Any

import cv2
import numpy as np


class DegradationError(RuntimeError):
    """원본 손상이나 중복 적용을 막기 위한 오류."""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Isaac RGB 카메라 열화")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--mode", choices=("lowlight", "sensor"), required=True)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def _rng_for(seed: int, relative_path: str) -> random.Random:
    digest = hashlib.sha256(f"{seed}:{relative_path}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "little"))


def _motion_kernel(size: int, angle_degrees: float) -> np.ndarray:
    kernel = np.zeros((size, size), dtype=np.float32)
    center = (size - 1) / 2.0
    radians = np.deg2rad(angle_degrees)
    dx = np.cos(radians) * center
    dy = np.sin(radians) * center
    start = (round(center - dx), round(center - dy))
    end = (round(center + dx), round(center + dy))
    cv2.line(kernel, start, end, 1.0, 1)
    total = float(kernel.sum())
    if total <= 0:
        kernel[size // 2, size // 2] = 1.0
        total = 1.0
    return kernel / total


def degrade_image(
    image: np.ndarray, mode: str, rng: random.Random
) -> tuple[np.ndarray, dict[str, Any]]:
    """공간 크기를 유지하면서 완만한 실제 카메라 열화를 적용한다."""

    if image is None or image.ndim != 3 or image.shape[2] != 3:
        raise DegradationError("3-channel RGB 이미지만 지원합니다.")
    height, width = image.shape[:2]
    values = image.astype(np.float32) / 255.0

    if mode == "lowlight":
        exposure = rng.uniform(0.38, 0.72)
        gamma = rng.uniform(1.05, 1.45)
        noise_sigma = rng.uniform(4.0, 12.0)
        jpeg_quality = rng.randint(65, 88)
    elif mode == "sensor":
        exposure = rng.uniform(0.72, 1.18)
        gamma = rng.uniform(0.85, 1.25)
        noise_sigma = rng.uniform(2.0, 8.0)
        jpeg_quality = rng.randint(58, 88)
    else:
        raise DegradationError(f"지원하지 않는 mode: {mode}")

    # OpenCV BGR 순서에서 채널별 gain으로 온도/화이트밸런스 편차를 근사한다.
    blue_gain = rng.uniform(0.88, 1.12)
    green_gain = rng.uniform(0.96, 1.04)
    red_gain = rng.uniform(0.88, 1.12)
    values *= np.array([blue_gain, green_gain, red_gain], dtype=np.float32)
    values = np.clip(values * exposure, 0.0, 1.0)
    values = np.power(values, gamma)
    degraded = np.clip(values * 255.0, 0.0, 255.0).astype(np.uint8)

    effect = "noise"
    selector = rng.random()
    if selector < 0.34:
        kernel_size = rng.choice((3, 5, 7))
        angle = rng.uniform(-20.0, 20.0)
        degraded = cv2.filter2D(
            degraded, -1, _motion_kernel(kernel_size, angle), borderType=cv2.BORDER_REFLECT
        )
        effect = f"motion_blur_{kernel_size}"
    elif selector < 0.58:
        kernel_size = rng.choice((3, 5))
        degraded = cv2.GaussianBlur(degraded, (kernel_size, kernel_size), 0)
        effect = f"defocus_{kernel_size}"
    elif selector < 0.78:
        scale = rng.uniform(0.55, 0.82)
        small = cv2.resize(
            degraded,
            (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
        degraded = cv2.resize(small, (width, height), interpolation=cv2.INTER_LINEAR)
        effect = f"resample_{scale:.3f}"

    np_rng = np.random.default_rng(rng.getrandbits(64))
    noise = np_rng.normal(0.0, noise_sigma, degraded.shape).astype(np.float32)
    degraded = np.clip(degraded.astype(np.float32) + noise, 0.0, 255.0).astype(np.uint8)

    ok, encoded = cv2.imencode(
        ".jpg", degraded, [int(cv2.IMWRITE_JPEG_QUALITY), jpeg_quality]
    )
    if not ok:
        raise DegradationError("JPEG 압축 시뮬레이션 실패")
    degraded = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if degraded is None or degraded.shape[:2] != (height, width):
        raise DegradationError("압축 후 이미지 크기가 달라졌습니다.")
    return degraded, {
        "exposure": round(exposure, 4),
        "gamma": round(gamma, 4),
        "white_balance_bgr": [
            round(blue_gain, 4),
            round(green_gain, 4),
            round(red_gain, 4),
        ],
        "noise_sigma": round(noise_sigma, 3),
        "jpeg_quality": jpeg_quality,
        "effect": effect,
    }


def process_directory(root: Path, mode: str, seed: int) -> dict[str, Any]:
    root = root.resolve()
    if not root.is_dir():
        raise FileNotFoundError(root)
    manifest_path = root / "camera_degradation_manifest.json"
    if manifest_path.exists():
        raise FileExistsError(f"카메라 열화를 중복 적용하지 않습니다: {manifest_path}")
    images = sorted(root.rglob("rgb_*.png"))
    if not images:
        raise DegradationError(f"rgb_*.png가 없습니다: {root}")

    records: list[dict[str, Any]] = []
    for image_path in images:
        relative = image_path.relative_to(root).as_posix()
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        degraded, params = degrade_image(image, mode, _rng_for(seed, relative))
        temporary = image_path.with_name(f".{image_path.name}.tmp.png")
        if not cv2.imwrite(str(temporary), degraded):
            raise DegradationError(f"임시 이미지 저장 실패: {temporary}")
        os.replace(temporary, image_path)
        records.append({"image": relative, **params})

    manifest = {
        "mode": mode,
        "seed": seed,
        "image_count": len(records),
        "geometry_changed": False,
        "records": records,
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    args = parse_args()
    result = process_directory(args.input, args.mode, args.seed)
    print(json.dumps({key: value for key, value in result.items() if key != "records"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
