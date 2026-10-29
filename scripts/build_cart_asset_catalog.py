"""현재 승인된 cart 자산의 실제 Isaac 렌더 crop과 contact sheet를 만든다."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG = PROJECT_ROOT / "configs" / "isaac_sdg_v1.yaml"
OUTPUT = PROJECT_ROOT / "reports" / "cart_asset_catalog_current"
VALID_RAW_ROOTS = (
    PROJECT_ROOT
    / "data/raw/isaac_sdg_v1/preview/catalog/robot_front/cart_asset_catalog_57",
    PROJECT_ROOT
    / "data/raw/isaac_sdg_v1/preview/mixed/robot_front/dense_real_preview_40_v4",
    PROJECT_ROOT
    / "data/raw/isaac_sdg_v1/preview/stress/robot_front/complex_clutter_preview_20_v1",
    PROJECT_ROOT
    / "data/raw/isaac_sdg_v1/preview/complex/robot_front/complex_v2_preview_24",
)


@dataclass
class Candidate:
    image_path: Path
    box: tuple[int, int, int, int]
    area: int


def frame_paths(labels_path: Path) -> tuple[Path, Path, Path]:
    suffix = labels_path.name.removeprefix("bounding_box_2d_tight_labels_").removesuffix(
        ".json"
    )
    return (
        labels_path.with_name(f"bounding_box_2d_tight_{suffix}.npy"),
        labels_path.with_name(f"bounding_box_2d_tight_prim_paths_{suffix}.json"),
        labels_path.with_name(f"rgb_{suffix}.png"),
    )


def collect_candidates(asset_names: list[str]) -> dict[str, Candidate]:
    best: dict[str, Candidate] = {}
    for root in VALID_RAW_ROOTS:
        for labels_path in root.rglob("bounding_box_2d_tight_labels_*.json"):
            labels = json.loads(labels_path.read_text(encoding="utf-8"))
            npy_path, prim_paths_path, image_path = frame_paths(labels_path)
            if not (npy_path.exists() and prim_paths_path.exists() and image_path.exists()):
                continue
            rows = np.load(npy_path, allow_pickle=False)
            prim_paths = json.loads(prim_paths_path.read_text(encoding="utf-8"))
            for row, prim_path in zip(rows, prim_paths):
                semantic = labels.get(str(int(row["semanticId"])), {})
                if str(semantic.get("class", "")).lower() != "cart":
                    continue
                instance = str(semantic.get("asset_instance", ""))
                matched = next(
                    (name for name in asset_names if instance.endswith(name)), None
                )
                if matched is None and not instance and prim_path.startswith(
                    "/World/FactoryEnvironment/"
                ):
                    matched = "warehouse_builtin_pushcart"
                if matched is None:
                    continue
                x1, y1, x2, y2 = (
                    int(row["x_min"]),
                    int(row["y_min"]),
                    int(row["x_max"]),
                    int(row["y_max"]),
                )
                area = max(0, x2 - x1) * max(0, y2 - y1)
                if matched not in best or area > best[matched].area:
                    best[matched] = Candidate(image_path, (x1, y1, x2, y2), area)
    return best


def crop_candidate(candidate: Candidate) -> Image.Image:
    image = Image.open(candidate.image_path).convert("RGB")
    x1, y1, x2, y2 = candidate.box
    width, height = x2 - x1, y2 - y1
    pad_x = max(24, round(width * 0.30))
    pad_y = max(24, round(height * 0.30))
    crop_box = (
        max(0, x1 - pad_x),
        max(0, y1 - pad_y),
        min(image.width, x2 + pad_x),
        min(image.height, y2 + pad_y),
    )
    return image.crop(crop_box)


def fit_image(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    result = Image.new("RGB", size, (238, 240, 242))
    available = (size[0] - 20, size[1] - 20)
    scale = min(available[0] / image.width, available[1] / image.height)
    resized = image.resize(
        (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
        Image.Resampling.LANCZOS,
    )
    result.paste(
        resized,
        ((size[0] - resized.width) // 2, (size[1] - resized.height) // 2),
    )
    return result


def make_sheet(items: list[tuple[str, Image.Image]], output: Path) -> None:
    panel_w, panel_h = 640, 400
    columns, rows = 2, 5
    sheet = Image.new("RGB", (panel_w * columns, panel_h * rows), "white")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=18)
    for index, (name, crop) in enumerate(items):
        left = (index % columns) * panel_w
        top = (index // columns) * panel_h
        panel = fit_image(crop, (panel_w, panel_h - 55))
        sheet.paste(panel, (left, top))
        draw.rectangle((left, top, left + panel_w - 1, top + panel_h - 1), outline=(90, 90, 90), width=2)
        draw.text((left + 16, top + panel_h - 43), name, fill=(15, 15, 15), font=font)
    sheet.save(output, quality=94)


def main() -> int:
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    asset_names = [
        str(asset["name"])
        for asset in config["assets"]
        if asset["class"] == "cart" and asset.get("approval") == "approved"
    ]
    candidates = collect_candidates(asset_names)
    ordered_names = asset_names + ["warehouse_builtin_pushcart"]
    missing = [name for name in ordered_names if name not in candidates]
    if missing:
        raise RuntimeError(f"유효한 현재 렌더를 찾지 못한 cart: {', '.join(missing)}")

    individual = OUTPUT / "individual"
    individual.mkdir(parents=True, exist_ok=True)
    items: list[tuple[str, Image.Image]] = []
    manifest = []
    for index, name in enumerate(ordered_names, start=1):
        candidate = candidates[name]
        crop = crop_candidate(candidate)
        crop_path = individual / f"{index:02d}_{name}.jpg"
        crop.save(crop_path, quality=95)
        display_name = name.removeprefix("cart_").replace(
            "warehouse_builtin_pushcart", "Simple Warehouse built-in pushcart"
        )
        items.append((f"{index:02d}. {display_name}", crop))
        manifest.append(
            {
                "index": index,
                "name": name,
                "crop": str(crop_path.relative_to(PROJECT_ROOT)),
                "source": str(candidate.image_path.relative_to(PROJECT_ROOT)),
                "bbox": list(candidate.box),
            }
        )

    for page_index, start in enumerate(range(0, len(items), 10), start=1):
        make_sheet(items[start : start + 10], OUTPUT / f"cart_catalog_page_{page_index}.jpg")
    (OUTPUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"cart catalog: {len(items)}종 -> {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
