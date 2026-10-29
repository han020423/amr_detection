"""도면 기반 물류 시험장과 저상 AMR 카메라로 합성 탐지 데이터를 생성한다.

일반 Python의 validate-config 모드는 Isaac Sim 없이 실행할 수 있다. 실제 생성은
Isaac Sim 6.1 Python에서 실행한다. 자산은 구역 제약을 가진 후보 위치에서
프레임마다 재배치되며, 동일 클래스 내부 자산은 같은 노출 확률을 사용한다.
"""

from __future__ import annotations

import argparse
import copy
import math
import os
import random
from pathlib import Path
from typing import Any

import yaml


class ConfigError(RuntimeError):
    """생성을 진행하면 잘못된 데이터가 만들어지는 설정 오류."""


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Isaac Sim 물류공장 합성 데이터 생성")
    parser.add_argument(
        "--config", type=Path, default=root / "configs/isaac_sdg_v1.yaml"
    )
    parser.add_argument("--profile", default="preview")
    parser.add_argument("--camera-profile", default="robot_front")
    parser.add_argument("--scenario", default="mixed")
    parser.add_argument(
        "--seed",
        type=int,
        help="설정의 기본 seed 대신 이번 실행에 사용할 난수 seed",
    )
    parser.add_argument(
        "--frames",
        type=int,
        help="프로파일 기본값 대신 이번 shard에서 생성할 frame 수",
    )
    parser.add_argument(
        "--run-name",
        help="같은 profile/scenario의 여러 실행을 구분하는 출력 하위 폴더명",
    )
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--validate-config", action="store_true")
    parser.add_argument(
        "--smoke-test-assets",
        action="store_true",
        help="preview에서 AMR 2종과 나머지 클래스 각 1종만 로드",
    )
    parser.add_argument(
        "--asset-shards",
        type=int,
        default=1,
        help="전체 승인 자산을 클래스별 round-robin shard로 나눌 개수",
    )
    parser.add_argument(
        "--asset-shard-index",
        type=int,
        default=0,
        help="이번 실행에서 사용할 0-based 자산 shard",
    )
    parser.add_argument(
        "--allow-pending-assets",
        action="store_true",
        help="preview에서 pose 검수 대기 자산을 임시 포함",
    )
    parser.add_argument(
        "--only-class",
        help="카탈로그/검수 실행에서 지정한 class의 승인 자산만 로드",
    )
    parser.add_argument(
        "--catalog-one-target-per-frame",
        action="store_true",
        help="각 frame에 가능한 target 하나만 순환 노출",
    )
    return parser.parse_args()


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """중첩 설정을 재귀 병합해 작은 실험 config가 기준 설정을 재사용하게 한다."""

    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def load_config(path: Path, _seen: set[Path] | None = None) -> dict[str, Any]:
    path = path.resolve()
    if not path.is_file():
        raise ConfigError(f"설정 파일이 없습니다: {path}")
    seen = set() if _seen is None else set(_seen)
    if path in seen:
        raise ConfigError(f"config extends 순환 참조: {path}")
    seen.add(path)
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(config, dict) and config.get("extends"):
        base_path = (path.parent / str(config["extends"])).resolve()
        override = {key: value for key, value in config.items() if key != "extends"}
        config = _deep_merge(load_config(base_path, seen), override)
    if not isinstance(config, dict) or config.get("version") != 1:
        raise ConfigError("지원하는 config version은 1입니다.")
    classes = config.get("classes")
    if not isinstance(classes, dict):
        raise ConfigError("classes 매핑이 없습니다.")
    normalized = {int(key): str(value) for key, value in classes.items()}
    if sorted(normalized) != list(range(len(normalized))):
        raise ConfigError("class ID는 0부터 연속이어야 합니다.")
    if len(set(normalized.values())) != len(normalized):
        raise ConfigError("class 이름이 중복됐습니다.")
    config["classes"] = normalized
    # 파생 config가 기준 창고의 검증된 구조물을 유지하면서 추가 적치물만 더할 수
    # 있게 한다. 일반 deep merge에서 list는 교체되므로 명시적인 append 필드를 쓴다.
    site = config.get("site", {})
    additional_structures = site.pop("additional_structures", [])
    if additional_structures:
        site["structures"] = list(site.get("structures", [])) + list(
            additional_structures
        )
    return config


def expand_asset_instances(
    assets: list[dict[str, Any]], scenario: dict[str, Any]
) -> list[dict[str, Any]]:
    """승인된 USD만 복제해 혼잡 장면에 필요한 클래스별 instance pool을 만든다."""

    requested = {
        str(name): int(count)
        for name, count in scenario.get("class_instance_pool_size", {}).items()
    }
    if any(count <= 0 for count in requested.values()):
        raise ConfigError("class_instance_pool_size는 양수여야 합니다.")
    result = [copy.deepcopy(asset) for asset in assets]
    for class_name, desired in requested.items():
        originals = [asset for asset in assets if str(asset["class"]) == class_name]
        if not originals:
            raise ConfigError(f"instance pool을 만들 승인 자산이 없습니다: {class_name}")
        existing = [asset for asset in result if str(asset["class"]) == class_name]
        for copy_index in range(len(existing), desired):
            clone = copy.deepcopy(originals[copy_index % len(originals)])
            clone["name"] = f"{clone['name']}__instance_{copy_index + 1:02d}"
            result.append(clone)
    distance_bands = scenario.get("target_distance_bands_m", [])
    if distance_bands:
        parsed_bands = [tuple(map(float, band)) for band in distance_bands]
        if any(len(band) != 2 or band[0] < 0.0 or band[1] <= band[0] for band in parsed_bands):
            raise ConfigError("target_distance_bands_m 범위가 잘못됐습니다.")
        class_offsets: dict[str, int] = {}
        for asset in result:
            class_name = str(asset["class"])
            offset = class_offsets.get(class_name, 0)
            asset["_runtime_distance_band_m"] = parsed_bands[offset % len(parsed_bands)]
            class_offsets[class_name] = offset + 1
    return result


def camera_intrinsics(
    width: int, height: int, horizontal_fov: float, vertical_fov: float
) -> dict[str, float]:
    """공칭 FOV에서 pinhole 내부 파라미터를 계산한다."""

    if width <= 0 or height <= 0:
        raise ConfigError("카메라 해상도는 양수여야 합니다.")
    if not 0.0 < horizontal_fov < 180.0 or not 0.0 < vertical_fov < 180.0:
        raise ConfigError("카메라 FOV는 0~180도 사이여야 합니다.")
    fx = width / (2.0 * math.tan(math.radians(horizontal_fov) / 2.0))
    fy = height / (2.0 * math.tan(math.radians(vertical_fov) / 2.0))
    return {"fx": fx, "fy": fy, "cx": width / 2.0, "cy": height / 2.0}


def resolve_asset_url(asset_root: str, asset_path: str) -> str:
    """Isaac 상대 경로와 외부 HTTPS USD를 모두 처리한다."""

    if asset_path.startswith(("https://", "omniverse://", "file://")):
        return asset_path
    return asset_root.rstrip("/") + "/" + asset_path.lstrip("/")


def visibility_choices(probability: float, multiplier: float, slots: int = 100) -> list[bool]:
    """Replicator choice에 넘길 재현 가능한 근사 Bernoulli 목록을 만든다."""

    value = min(1.0, max(0.0, probability * multiplier))
    true_count = round(value * slots)
    return [True] * true_count + [False] * (slots - true_count)


def sample_zone_points(
    config: dict[str, Any],
    asset: dict[str, Any],
    scenario: dict[str, Any],
    sample_count: int,
    seed: int,
) -> list[tuple[float, float, float]]:
    """허용된 여러 구역의 합집합에서 자산 후보 위치를 만든다."""

    zones = config["spawn_zones"]
    names = list(asset.get("zones", []))
    names.extend(
        config.get("class_additional_spawn_zones", {}).get(asset.get("class"), [])
    )
    names = list(dict.fromkeys(names))
    if not names:
        raise ConfigError(f"자산에 spawn zone이 없습니다: {asset['name']}")
    missing = [name for name in names if name not in zones]
    if missing:
        raise ConfigError(f"알 수 없는 spawn zone {missing}: {asset['name']}")
    rng = random.Random(seed)
    jitter = float(scenario.get("position_jitter_m", 0.0))
    z = float(asset.get("z", 0.0)) + float(asset.get("_runtime_ground_offset_m", 0.0))
    points: list[tuple[float, float, float]] = []
    for _ in range(sample_count):
        zone = zones[rng.choice(names)]
        x = rng.uniform(*map(float, zone["x"])) + rng.uniform(-jitter, jitter)
        y = rng.uniform(*map(float, zone["y"])) + rng.uniform(-jitter, jitter)
        points.append((x, y, z))
    return points


def build_asset_trajectory(
    config: dict[str, Any],
    asset: dict[str, Any],
    scenario: dict[str, Any],
    camera: dict[str, Any],
    camera_positions: list[tuple[float, float, float]],
    camera_targets: list[tuple[float, float, float]],
    seed: int,
    return_feasibility: bool = False,
) -> Any:
    """허용 구역 안에서 카메라 전방에 있고 너무 가깝지 않은 위치를 고른다."""

    if len(camera_positions) != len(camera_targets):
        raise ConfigError("camera position/target 길이가 다릅니다.")
    rng = random.Random(seed)
    class_clearances = scenario.get("class_camera_clearance_m", {})
    clearance = float(
        class_clearances.get(
            str(asset["class"]), scenario.get("camera_clearance_m", 0.5)
        )
    )
    horizontal_radius = float(asset.get("_runtime_horizontal_radius_m", 0.0))
    object_height = float(asset.get("_runtime_height_m", 0.0))
    vertical_half_angle = math.radians(float(camera["vertical_fov_degrees"]) * 0.40)
    if object_height > 0.0:
        vertical_clearance = max(
            0.0,
            (object_height - float(camera["height_m"]))
            / math.tan(vertical_half_angle),
        )
        clearance = max(clearance, vertical_clearance)
    class_max_distances = scenario.get("class_target_max_distance_m", {})
    max_distance = float(
        class_max_distances.get(
            str(asset["class"]), scenario.get("target_max_distance_m", 15.0)
        )
    )
    distance_band = asset.get("_runtime_distance_band_m")
    if distance_band is not None:
        band_min, band_max = map(float, distance_band)
        clearance = max(clearance, band_min)
        max_distance = min(max_distance, band_max)
    fov_fraction = float(scenario.get("horizontal_fov_fraction", 0.9))
    minimum_fov_radius_fraction = float(
        scenario.get("minimum_fov_radius_fraction", 0.0)
    )
    edge_crop_fraction = float(scenario.get("edge_crop_fraction", 0.0))
    if clearance < 0 or max_distance <= clearance or fov_fraction <= 0:
        raise ConfigError(
            f"invalid target range: {asset['name']}, "
            f"clearance={clearance:.2f}m, max={max_distance:.2f}m"
        )
    if not 0.0 <= minimum_fov_radius_fraction < 1.0:
        raise ConfigError("minimum_fov_radius_fraction은 0 이상 1 미만이어야 합니다.")
    if not 0.0 <= edge_crop_fraction <= 0.5:
        raise ConfigError("edge_crop_fraction은 0~0.5 범위여야 합니다.")
    half_angle = math.radians(float(camera["horizontal_fov_degrees"]) * fov_fraction / 2.0)
    half_angle = min(half_angle, math.radians(85.0))
    result: list[tuple[float, float, float]] = []
    feasibility: list[bool] = []

    for frame, (camera_position, camera_target) in enumerate(
        zip(camera_positions, camera_targets)
    ):
        candidates = sample_zone_points(
            config,
            asset,
            scenario,
            sample_count=1024,
            seed=seed + frame * 997,
        )
        dx = camera_target[0] - camera_position[0]
        dy = camera_target[1] - camera_position[1]
        norm = math.hypot(dx, dy)
        if norm <= 0:
            raise ConfigError("카메라 진행 방향을 계산할 수 없습니다.")
        ux, uy = dx / norm, dy / norm
        visible: list[tuple[float, float, float]] = []
        safe: list[tuple[float, float, float]] = []
        for point in candidates:
            rx, ry = point[0] - camera_position[0], point[1] - camera_position[1]
            distance = math.hypot(rx, ry)
            if distance < clearance:
                continue
            safe.append(point)
            forward = rx * ux + ry * uy
            lateral = abs(rx * uy - ry * ux)
            center_angle = math.atan2(lateral, forward) if forward > 0 else math.pi
            extent_angle = math.atan2(horizontal_radius, distance) if distance > 0 else math.pi
            minimum_angle = half_angle * minimum_fov_radius_fraction
            fits_edge = (
                center_angle + extent_angle * (1.0 - edge_crop_fraction)
                <= half_angle
            )
            if (
                forward > 0
                and distance <= max_distance
                and center_angle >= minimum_angle
                and fits_edge
            ):
                visible.append(point)
        if visible:
            result.append(rng.choice(visible))
            feasibility.append(True)
        else:
            pool = safe or candidates
            result.append(
                max(
                    pool,
                    key=lambda p: math.hypot(
                        p[0] - camera_position[0], p[1] - camera_position[1]
                    ),
                )
            )
            feasibility.append(False)
    if return_feasibility:
        return result, feasibility
    return result


def _route_segments(route: list[list[float]]) -> tuple[list[float], float]:
    lengths = []
    for start, end in zip(route, route[1:]):
        length = math.hypot(float(end[0]) - float(start[0]), float(end[1]) - float(start[1]))
        if length <= 0:
            raise ConfigError("카메라 route에 길이가 0인 구간이 있습니다.")
        lengths.append(length)
    return lengths, sum(lengths)


def build_camera_trajectory(
    camera: dict[str, Any],
    scenario: dict[str, Any],
    frame_count: int,
    seed: int,
) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]:
    """경로 길이에 비례해 전면 중앙 저상 카메라 pose와 look-at을 만든다."""

    route = camera.get("route", [])
    if len(route) < 2:
        raise ConfigError("카메라 route는 두 점 이상이어야 합니다.")
    lengths, total = _route_segments(route)
    rng = random.Random(seed)
    height = float(camera["height_m"])
    height_jitter = float(camera.get("height_jitter_m", 0.0))
    pitch_jitter = float(camera.get("pitch_jitter_degrees", 0.0))
    xy_jitter = float(scenario.get("position_jitter_m", 0.0)) * 0.15
    look_ahead = float(camera.get("look_ahead_m", 2.0))
    positions: list[tuple[float, float, float]] = []
    targets: list[tuple[float, float, float]] = []

    for frame in range(frame_count):
        distance = total * frame / max(1, frame_count)
        consumed = 0.0
        segment_index = len(lengths) - 1
        for index, length in enumerate(lengths):
            if distance < consumed + length:
                segment_index = index
                break
            consumed += length
        start = route[segment_index]
        end = route[segment_index + 1]
        segment_length = lengths[segment_index]
        ratio = min(1.0, max(0.0, (distance - consumed) / segment_length))
        dx = (float(end[0]) - float(start[0])) / segment_length
        dy = (float(end[1]) - float(start[1])) / segment_length
        x = float(start[0]) + ratio * (float(end[0]) - float(start[0]))
        y = float(start[1]) + ratio * (float(end[1]) - float(start[1]))
        x += rng.uniform(-xy_jitter, xy_jitter)
        y += rng.uniform(-xy_jitter, xy_jitter)
        z = height + rng.uniform(-height_jitter, height_jitter)
        pitch = math.radians(rng.uniform(-pitch_jitter, pitch_jitter))
        positions.append((x, y, z))
        targets.append(
            (
                x + dx * look_ahead,
                y + dy * look_ahead,
                z + math.tan(pitch) * look_ahead,
            )
        )
    return positions, targets


def build_negative_sequence(frame_count: int, fraction: float, seed: int) -> list[bool]:
    """정확한 비율에 가깝게 target 전체를 숨길 hard-negative frame을 고른다."""

    if not 0.0 <= fraction < 1.0:
        raise ConfigError("hard_negative_fraction은 0 이상 1 미만이어야 합니다.")
    values = [True] * frame_count
    rng = random.Random(seed)
    for index in rng.sample(range(frame_count), round(frame_count * fraction)):
        values[index] = False
    return values


def build_visibility_sequence(
    frame_count: int,
    probability: float,
    multiplier: float,
    negative_sequence: list[bool],
    seed: int,
    feasibility_sequence: list[bool] | None = None,
) -> list[bool]:
    """개별 노출률과 전체 hard-negative frame을 한 시퀀스로 합친다."""

    if len(negative_sequence) != frame_count:
        raise ConfigError("negative_sequence 길이가 frame 수와 다릅니다.")
    if feasibility_sequence is not None and len(feasibility_sequence) != frame_count:
        raise ConfigError("feasibility_sequence 길이가 frame 수와 다릅니다.")
    probability = min(1.0, max(0.0, probability * multiplier))
    eligible = [
        index
        for index, enabled in enumerate(negative_sequence)
        if enabled and (feasibility_sequence is None or feasibility_sequence[index])
    ]
    visible_count = round(len(eligible) * probability)
    visible_indices = set(random.Random(seed).sample(eligible, visible_count))
    return [index in visible_indices for index in range(frame_count)]


def enforce_visibility_targets(
    assets: list[dict[str, Any]],
    visibility_by_asset: list[list[bool]],
    feasibility_by_asset: list[list[bool]],
    negative_sequence: list[bool],
    scenario: dict[str, Any],
    seed: int,
) -> list[list[bool]]:
    """frame별 최소/최대 및 클래스 최소/최대를 만족하도록 노출을 보정한다."""

    if not visibility_by_asset:
        return []
    frame_count = len(negative_sequence)
    if not (
        len(assets) == len(visibility_by_asset) == len(feasibility_by_asset)
    ):
        raise ConfigError("가시성 보정 입력의 자산 수가 일치하지 않습니다.")
    minimum = int(scenario.get("minimum_targets_per_frame", 0))
    maximum = int(scenario.get("maximum_targets_per_frame", len(assets)))
    class_minimum = {
        str(name): int(count)
        for name, count in scenario.get("minimum_class_targets_per_frame", {}).items()
    }
    class_maximum = {
        str(name): int(count)
        for name, count in scenario.get("maximum_class_targets_per_frame", {}).items()
    }
    if minimum < 0 or maximum <= 0 or minimum > maximum:
        raise ConfigError("frame별 최소/최대 target 수가 잘못됐습니다.")
    if any(value < 0 for value in class_minimum.values()) or any(
        value <= 0 for value in class_maximum.values()
    ):
        raise ConfigError("클래스별 target 수 제한이 잘못됐습니다.")
    result = [list(values) for values in visibility_by_asset]
    rng = random.Random(seed)

    for frame in range(frame_count):
        if not negative_sequence[frame]:
            for values in result:
                values[frame] = False
            continue
        eligible = [
            index for index in range(len(assets)) if feasibility_by_asset[index][frame]
        ]
        rng.shuffle(eligible)
        selected = {index for index in eligible if result[index][frame]}

        for class_name, limit in class_maximum.items():
            members = [
                index
                for index in selected
                if str(assets[index]["class"]) == class_name
            ]
            rng.shuffle(members)
            selected.difference_update(members[limit:])

        # 소수 클래스가 카트에 밀리지 않게 최소치를 먼저 채운다.
        for class_name, required in class_minimum.items():
            members = [
                index
                for index in selected
                if str(assets[index]["class"]) == class_name
            ]
            candidates = [
                index
                for index in eligible
                if index not in selected and str(assets[index]["class"]) == class_name
            ]
            selected.update(candidates[: max(0, required - len(members))])

        for index in eligible:
            if len(selected) >= minimum:
                break
            if index in selected:
                continue
            class_name = str(assets[index]["class"])
            limit = class_maximum.get(class_name, maximum)
            class_count = sum(
                str(assets[item]["class"]) == class_name for item in selected
            )
            if class_count < limit:
                selected.add(index)

        removable = list(selected)
        rng.shuffle(removable)
        while len(selected) > maximum and removable:
            index = removable.pop()
            class_name = str(assets[index]["class"])
            class_count = sum(
                str(assets[item]["class"]) == class_name for item in selected
            )
            if class_count > class_minimum.get(class_name, 0):
                selected.remove(index)

        for index, values in enumerate(result):
            values[frame] = index in selected
    return result


def fill_noncolliding_visibility(
    assets: list[dict[str, Any]],
    positions_by_asset: list[list[tuple[float, float, float]]],
    visibility_by_asset: list[list[bool]],
    feasibility_by_asset: list[list[bool]],
    scenario: dict[str, Any],
    seed: int,
    alternate_positions_by_asset: list[list[list[tuple[float, float, float]]]] | None = None,
) -> tuple[list[list[bool]], int]:
    """충돌 제거 뒤 숨은 feasible 인스턴스로 최소 밀도를 안전하게 복구한다."""

    minimum = int(scenario.get("minimum_targets_per_frame", 0))
    if minimum <= 0 or not visibility_by_asset:
        return [list(values) for values in visibility_by_asset], 0
    class_radii = scenario.get("class_collision_radius_m", {})
    radii = [
        float(
            asset.get(
                "collision_radius_m",
                class_radii.get(
                    str(asset["class"]), asset.get("_runtime_horizontal_radius_m", 0.5)
                ),
            )
        )
        for asset in assets
    ]
    margin = float(scenario.get("inter_object_clearance_m", 0.0))
    class_maximum = {
        str(name): int(count)
        for name, count in scenario.get("maximum_class_targets_per_frame", {}).items()
    }
    result = [list(values) for values in visibility_by_asset]
    rng = random.Random(seed)
    added = 0
    frame_count = len(result[0])
    for frame in range(frame_count):
        selected = {index for index, values in enumerate(result) if values[frame]}
        candidates = [
            index
            for index in range(len(assets))
            if index not in selected and feasibility_by_asset[index][frame]
        ]
        rng.shuffle(candidates)
        for index in candidates:
            if len(selected) >= minimum:
                break
            class_name = str(assets[index]["class"])
            class_count = sum(
                str(assets[item]["class"]) == class_name for item in selected
            )
            if class_count >= class_maximum.get(class_name, len(assets)):
                continue
            candidates_for_position = [positions_by_asset[index][frame]]
            if alternate_positions_by_asset is not None:
                candidates_for_position.extend(
                    trajectory[frame]
                    for trajectory in alternate_positions_by_asset[index]
                )
            replacement = None
            for candidate_position in candidates_for_position:
                x, y, _ = candidate_position
                if not any(
                    math.hypot(
                        x - positions_by_asset[other][frame][0],
                        y - positions_by_asset[other][frame][1],
                    )
                    < radii[index] + radii[other] + margin
                    for other in selected
                ):
                    replacement = candidate_position
                    break
            if replacement is None:
                continue
            positions_by_asset[index][frame] = replacement
            result[index][frame] = True
            selected.add(index)
            added += 1
    return result, added


def pack_visible_positions_camera_relative(
    config: dict[str, Any],
    assets: list[dict[str, Any]],
    positions_by_asset: list[list[tuple[float, float, float]]],
    visibility_by_asset: list[list[bool]],
    camera_positions: list[tuple[float, float, float]],
    camera_look_at: list[tuple[float, float, float]],
    scenario: dict[str, Any],
    seed: int,
) -> tuple[list[list[tuple[float, float, float]]], int]:
    """카메라 좌표계의 깊이/방위 슬롯에 보이는 객체를 충돌 없이 공동 배치한다."""

    if not bool(scenario.get("camera_relative_packing", False)):
        return [list(values) for values in positions_by_asset], 0
    depths = [float(value) for value in scenario.get("packing_depths_m", [])]
    bearings = [
        float(value) for value in scenario.get("packing_bearings_degrees", [])
    ]
    if not depths or not bearings or any(value <= 0.0 for value in depths):
        raise ConfigError("camera-relative packing 슬롯이 없습니다.")
    width_half = float(config["site"]["width_m"]) / 2.0
    depth_half = float(config["site"]["depth_m"]) / 2.0
    boundary_margin = float(scenario.get("packing_boundary_margin_m", 0.35))
    class_radii = scenario.get("class_collision_radius_m", {})
    radii = [
        float(
            asset.get(
                "collision_radius_m",
                class_radii.get(
                    str(asset["class"]), asset.get("_runtime_horizontal_radius_m", 0.5)
                ),
            )
        )
        for asset in assets
    ]
    clearance = float(scenario.get("inter_object_clearance_m", 0.0))
    result = [list(values) for values in positions_by_asset]
    packed = 0
    rng = random.Random(seed)

    for frame, (camera_position, camera_target) in enumerate(
        zip(camera_positions, camera_look_at)
    ):
        forward_x = camera_target[0] - camera_position[0]
        forward_y = camera_target[1] - camera_position[1]
        length = math.hypot(forward_x, forward_y)
        if length <= 1e-9:
            raise ConfigError("카메라 packing 방향을 계산할 수 없습니다.")
        forward_x, forward_y = forward_x / length, forward_y / length
        right_x, right_y = -forward_y, forward_x
        slots: list[tuple[float, float, float]] = []
        for depth in depths:
            for bearing in bearings:
                lateral = math.tan(math.radians(bearing)) * depth
                x = camera_position[0] + forward_x * depth + right_x * lateral
                y = camera_position[1] + forward_y * depth + right_y * lateral
                distance = math.hypot(depth, lateral)
                if (
                    -width_half + boundary_margin <= x <= width_half - boundary_margin
                    and -depth_half + boundary_margin <= y <= depth_half - boundary_margin
                ):
                    slots.append((x, y, distance))
        rng.shuffle(slots)
        selected = [
            index for index, values in enumerate(visibility_by_asset) if values[frame]
        ]
        # 큰 장비를 먼저 놓아 forklift가 작은 cart에 밀려 화면에서 사라지지 않게 한다.
        selected.sort(key=lambda index: (-radii[index], rng.random()))
        assigned: list[tuple[int, float, float]] = []
        for index in selected:
            distance_band = assets[index].get("_runtime_distance_band_m")
            compatible = []
            for slot in slots:
                if distance_band is not None and not (
                    float(distance_band[0]) <= slot[2] <= float(distance_band[1])
                ):
                    continue
                if any(
                    math.hypot(slot[0] - other_x, slot[1] - other_y)
                    < radii[index] + radii[other_index] + clearance
                    for other_index, other_x, other_y in assigned
                ):
                    continue
                compatible.append(slot)
            if not compatible:
                continue
            # 동일 depth/bearing 반복을 피하면서 seed로 재현되는 후보를 선택한다.
            slot = compatible[rng.randrange(min(len(compatible), 8))]
            slots.remove(slot)
            z = result[index][frame][2]
            result[index][frame] = (slot[0], slot[1], z)
            assigned.append((index, slot[0], slot[1]))
            packed += 1
    return result, packed


def suppress_colliding_instances(
    assets: list[dict[str, Any]],
    positions_by_asset: list[list[tuple[float, float, float]]],
    visibility_by_asset: list[list[bool]],
    scenario: dict[str, Any],
    seed: int,
) -> tuple[list[list[bool]], int]:
    """같은 frame에서 실제 자산 footprint가 겹치면 한쪽을 숨긴다."""

    if not (len(assets) == len(positions_by_asset) == len(visibility_by_asset)):
        raise ConfigError("자산·위치·가시성 목록 길이가 다릅니다.")
    if not assets:
        return [], 0
    frame_count = len(visibility_by_asset[0])
    if any(len(values) != frame_count for values in visibility_by_asset):
        raise ConfigError("자산별 가시성 frame 수가 다릅니다.")
    if any(len(values) != frame_count for values in positions_by_asset):
        raise ConfigError("자산별 위치 frame 수가 다릅니다.")

    class_radii = scenario.get("class_collision_radius_m", {})
    radii = [
        float(
            asset.get(
                "collision_radius_m",
                class_radii.get(
                    str(asset["class"]), asset.get("_runtime_horizontal_radius_m", 0.5)
                ),
            )
        )
        for asset in assets
    ]
    margin = float(scenario.get("inter_object_clearance_m", 0.0))
    if margin < 0.0 or any(radius <= 0.0 for radius in radii):
        raise ConfigError("객체 충돌 반경과 여유 거리는 양수여야 합니다.")

    result = [list(values) for values in visibility_by_asset]
    suppressed = 0
    for frame in range(frame_count):
        candidates = [index for index, values in enumerate(result) if values[frame]]
        random.Random(seed + frame * 104729).shuffle(candidates)
        accepted: list[int] = []
        for index in candidates:
            x, y, _ = positions_by_asset[index][frame]
            collision = any(
                math.hypot(
                    x - positions_by_asset[other][frame][0],
                    y - positions_by_asset[other][frame][1],
                )
                < radii[index] + radii[other] + margin
                for other in accepted
            )
            if collision:
                result[index][frame] = False
                suppressed += 1
            else:
                accepted.append(index)
    return result, suppressed


def suppress_projected_overlaps(
    assets: list[dict[str, Any]],
    positions_by_asset: list[list[tuple[float, float, float]]],
    visibility_by_asset: list[list[bool]],
    camera_positions: list[tuple[float, float, float]],
    camera_look_at: list[tuple[float, float, float]],
    scenario: dict[str, Any],
    seed: int,
) -> tuple[list[list[bool]], int]:
    """한 시선에 여러 지상 객체가 겹쳐 비정상 박스가 되는 배치를 억제한다.

    실제 2D bbox는 렌더 뒤에만 알 수 있으므로, 카메라 기준 수평 각도와 자산의
    실측 반경으로 화면 구간을 근사한다. 완전 가림에 가까운 조합과 프레임당 과도한
    객체 수만 제거하고 stress 장면에는 더 큰 겹침을 허용한다.
    """

    if not visibility_by_asset:
        return [], 0
    if not (
        len(assets) == len(positions_by_asset) == len(visibility_by_asset)
    ):
        raise ConfigError("화면 겹침 억제 입력의 자산 수가 일치하지 않습니다.")
    frame_count = len(camera_positions)
    if len(camera_look_at) != frame_count:
        raise ConfigError("카메라 position/look_at 길이가 일치하지 않습니다.")
    if any(len(values) != frame_count for values in visibility_by_asset):
        raise ConfigError("화면 겹침 억제 visibility 길이가 일치하지 않습니다.")
    if any(len(values) != frame_count for values in positions_by_asset):
        raise ConfigError("화면 겹침 억제 position 길이가 일치하지 않습니다.")

    min_targets = int(scenario.get("minimum_targets_per_frame", 0))
    max_targets = int(scenario.get("maximum_targets_per_frame", len(assets)))
    max_overlap = float(scenario.get("maximum_projected_overlap_fraction", 1.0))
    min_separation = float(scenario.get("minimum_screen_separation_degrees", 0.0))
    if (
        min_targets < 0
        or max_targets <= 0
        or min_targets > max_targets
        or not 0.0 <= max_overlap <= 1.0
        or min_separation < 0.0
    ):
        raise ConfigError("화면 겹침 억제 설정이 잘못됐습니다.")

    result = [list(values) for values in visibility_by_asset]
    rng = random.Random(seed)
    suppressed = 0
    for frame in range(frame_count):
        camera_x, camera_y, _ = camera_positions[frame]
        look_x, look_y, _ = camera_look_at[frame]
        forward_x = look_x - camera_x
        forward_y = look_y - camera_y
        forward_length = math.hypot(forward_x, forward_y)
        if forward_length <= 1e-9:
            raise ConfigError("카메라 look_at이 position과 같습니다.")
        forward_x /= forward_length
        forward_y /= forward_length
        right_x, right_y = -forward_y, forward_x

        candidates = [index for index in range(len(assets)) if result[index][frame]]
        rng.shuffle(candidates)
        accepted: list[tuple[float, float]] = []
        rejected_overlap: list[tuple[int, tuple[float, float]]] = []
        for index in candidates:
            object_x, object_y, _ = positions_by_asset[index][frame]
            relative_x = object_x - camera_x
            relative_y = object_y - camera_y
            depth = relative_x * forward_x + relative_y * forward_y
            if depth <= 0.0:
                result[index][frame] = False
                suppressed += 1
                continue
            lateral = relative_x * right_x + relative_y * right_y
            bearing = math.degrees(math.atan2(lateral, depth))
            radius = float(
                assets[index].get(
                    "_runtime_horizontal_radius_m",
                    scenario.get("class_collision_radius_m", {}).get(
                        str(assets[index]["class"]), 0.5
                    ),
                )
            )
            half_width = max(0.25, math.degrees(math.atan2(radius, depth)))
            interval = (bearing - half_width, bearing + half_width)

            overlaps = False
            for other in accepted:
                intersection = max(
                    0.0, min(interval[1], other[1]) - max(interval[0], other[0])
                )
                smaller_width = min(
                    interval[1] - interval[0], other[1] - other[0]
                )
                center_distance = abs(
                    (interval[0] + interval[1] - other[0] - other[1]) / 2.0
                )
                if (
                    center_distance < min_separation
                    or (smaller_width > 0.0 and intersection / smaller_width > max_overlap)
                ):
                    overlaps = True
                    break
            if overlaps or len(accepted) >= max_targets:
                result[index][frame] = False
                suppressed += 1
                if overlaps and len(accepted) < max_targets:
                    rejected_overlap.append((index, interval))
            else:
                accepted.append(interval)
        # 충돌이 없는 실제 부분 가림은 최소 밀도까지만 다시 허용한다.
        if len(accepted) < min_targets:
            rng.shuffle(rejected_overlap)
            for index, interval in rejected_overlap:
                if len(accepted) >= min_targets:
                    break
                result[index][frame] = True
                accepted.append(interval)
                suppressed -= 1
    return result, suppressed


def move_invisible_instances_out_of_scene(
    positions_by_asset: list[list[tuple[float, float, float]]],
    visibility_by_asset: list[list[bool]],
    hidden_position: tuple[float, float, float] = (0.0, 0.0, -100.0),
) -> list[list[tuple[float, float, float]]]:
    """복합 USD에서 visibility가 하위 mesh에 전파되지 않는 경우까지 차단한다."""

    if len(positions_by_asset) != len(visibility_by_asset):
        raise ConfigError("비가시 객체 이동 입력의 자산 수가 일치하지 않습니다.")
    result: list[list[tuple[float, float, float]]] = []
    for positions, visibility in zip(positions_by_asset, visibility_by_asset):
        if len(positions) != len(visibility):
            raise ConfigError("비가시 객체 이동 position/visibility 길이가 다릅니다.")
        result.append(
            [
                position if visible else hidden_position
                for position, visible in zip(positions, visibility)
            ]
        )
    return result


def select_assets(config: dict[str, Any], allow_pending: bool) -> list[dict[str, Any]]:
    class_names = set(config["classes"].values())
    selected: list[dict[str, Any]] = []
    for asset in config.get("assets", []):
        if asset.get("class") not in class_names:
            raise ConfigError(f"알 수 없는 asset class: {asset}")
        approval = str(asset.get("approval", ""))
        permitted = approval == "approved" or (
            allow_pending and approval.startswith("pending_")
        )
        if permitted:
            usd_path = str(asset.get("usd", ""))
            if not usd_path or usd_path.startswith("PLACEHOLDER_"):
                raise ConfigError(f"승인 자산에 실제 USD 경로가 없습니다: {asset['name']}")
            probability = float(asset.get("visibility_probability", -1.0))
            if not 0.0 <= probability <= 1.0:
                raise ConfigError(f"visibility_probability 오류: {asset['name']}")
            selected.append(asset)
    if not selected:
        raise ConfigError("실행 가능한 approved 자산이 없습니다.")
    missing_classes = class_names - {str(asset["class"]) for asset in selected}
    if missing_classes:
        raise ConfigError(f"approved 자산이 없는 클래스: {sorted(missing_classes)}")
    return selected


def select_smoke_test_assets(assets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """AMR 변형은 모두 유지하고 나머지는 클래스별 첫 자산만 선택한다."""

    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for asset in assets:
        class_name = str(asset["class"])
        if class_name == "AMR" or class_name not in seen:
            selected.append(asset)
            seen.add(class_name)
    return selected


def select_asset_shard(
    assets: list[dict[str, Any]],
    class_names: list[str],
    shard_count: int,
    shard_index: int,
) -> list[dict[str, Any]]:
    """클래스별 후보를 분할하되 후보가 적은 클래스도 모든 shard에 유지한다."""

    if shard_count <= 0 or not 0 <= shard_index < shard_count:
        raise ConfigError("asset shard 개수 또는 index가 잘못됐습니다.")
    if shard_count == 1:
        return list(assets)
    selected: list[dict[str, Any]] = []
    for class_name in class_names:
        class_assets = [asset for asset in assets if asset["class"] == class_name]
        if not class_assets:
            continue
        partition = [
            asset
            for index, asset in enumerate(class_assets)
            if index % shard_count == shard_index
        ]
        if not partition:
            partition = [class_assets[shard_index % len(class_assets)]]
        selected.extend(partition)
    return selected


def frames_for_shard(total_frames: int, shard_count: int, shard_index: int) -> int:
    """프로필의 전체 frame 수를 shard 사이에 오차 1장 이내로 나눈다."""

    if total_frames <= 0 or shard_count <= 0 or not 0 <= shard_index < shard_count:
        raise ConfigError("frame/shard 범위가 잘못됐습니다.")
    base, remainder = divmod(total_frames, shard_count)
    frames = base + (1 if shard_index < remainder else 0)
    if frames <= 0:
        raise ConfigError("전체 frame 수가 asset shard 수보다 작습니다.")
    return frames


def validate_static_structures(config: dict[str, Any]) -> None:
    """배경 복잡도용 구조물이 실제 USD와 유효한 3D transform만 쓰는지 검사한다."""

    structures = config.get("site", {}).get("structures", [])
    known_groups = {
        str(group)
        for scenario in config.get("scenarios", {}).values()
        for group in scenario.get("structures", [])
    }
    for structure in structures:
        name = str(structure.get("name", "<unnamed>"))
        if structure.get("kind") != "usd_array":
            raise ConfigError(f"실물 USD가 아닌 구조물은 허용하지 않습니다: {name}")
        usd_path = str(structure.get("usd", ""))
        if not usd_path or usd_path.startswith("PLACEHOLDER_"):
            raise ConfigError(f"구조물에 실제 USD 경로가 없습니다: {name}")
        if str(structure.get("group", "")) not in known_groups:
            raise ConfigError(f"사용되지 않는 구조물 group입니다: {name}")
        if int(structure.get("count", 0)) <= 0:
            raise ConfigError(f"usd_array count는 양수여야 합니다: {name}")
        for field, default in (
            ("origin", None),
            ("spacing", None),
            ("rotation", (0.0, 0.0, 0.0)),
            ("scale", (1.0, 1.0, 1.0)),
        ):
            values = structure.get(field, default)
            if not isinstance(values, (list, tuple)) or len(values) != 3:
                raise ConfigError(f"구조물 {field}는 길이 3이어야 합니다: {name}")
            if not all(math.isfinite(float(value)) for value in values):
                raise ConfigError(f"구조물 {field} 값이 유한수가 아닙니다: {name}")


def validate(
    config: dict[str, Any], args: argparse.Namespace
) -> tuple[list[dict[str, Any]], int]:
    if args.profile not in config.get("profiles", {}):
        raise ConfigError(f"profile이 없습니다: {args.profile}")
    if args.camera_profile not in config.get("camera_profiles", {}):
        raise ConfigError(f"camera profile이 없습니다: {args.camera_profile}")
    if args.scenario not in config.get("scenarios", {}):
        raise ConfigError(f"scenario가 없습니다: {args.scenario}")
    if args.allow_pending_assets and args.profile != "preview":
        raise ConfigError("pending 자산은 preview에서만 허용합니다.")
    if args.smoke_test_assets and args.profile != "preview":
        raise ConfigError("smoke-test 자산 제한은 preview에서만 허용합니다.")
    if args.smoke_test_assets and args.asset_shards != 1:
        raise ConfigError("smoke-test와 asset shard는 동시에 사용할 수 없습니다.")
    if args.asset_shards <= 0 or not 0 <= args.asset_shard_index < args.asset_shards:
        raise ConfigError("asset-shards/index 범위가 잘못됐습니다.")
    if args.run_name:
        allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")
        if args.run_name in {".", ".."} or any(char not in allowed for char in args.run_name):
            raise ConfigError("run-name에는 영문, 숫자, '-', '_', '.'만 사용할 수 있습니다.")
    render = config.get("render", {})
    width, height = int(render.get("width", 0)), int(render.get("height", 0))
    camera = config["camera_profiles"][args.camera_profile]
    camera_intrinsics(
        width,
        height,
        float(camera["horizontal_fov_degrees"]),
        float(camera["vertical_fov_degrees"]),
    )
    if float(camera["height_m"]) <= 0:
        raise ConfigError("카메라 높이는 양수여야 합니다.")
    if float(config["site"]["width_m"]) <= 0 or float(config["site"]["depth_m"]) <= 0:
        raise ConfigError("시험장 크기는 양수여야 합니다.")
    validate_static_structures(config)
    if args.frames is not None:
        frames = int(args.frames)
    else:
        frames = frames_for_shard(
            int(config["profiles"][args.profile]["frames"]),
            int(args.asset_shards),
            int(args.asset_shard_index),
        )
    if frames <= 0:
        raise ConfigError("frame 수는 양수여야 합니다.")
    assets = select_assets(config, args.allow_pending_assets)
    if args.only_class:
        if args.only_class not in config["classes"].values():
            raise ConfigError(f"알 수 없는 only-class: {args.only_class}")
        assets = [asset for asset in assets if asset["class"] == args.only_class]
        if not assets:
            raise ConfigError(f"승인 자산이 없는 only-class: {args.only_class}")
    if args.smoke_test_assets:
        assets = select_smoke_test_assets(assets)
    else:
        assets = select_asset_shard(
            assets,
            list(config["classes"].values()),
            args.asset_shards,
            args.asset_shard_index,
        )
    scenario = config["scenarios"][args.scenario]
    assets = expand_asset_instances(assets, scenario)
    seed = int(args.seed if args.seed is not None else config["seed"])
    for index, asset in enumerate(assets):
        sample_zone_points(config, asset, scenario, 2, seed + index)
    build_camera_trajectory(camera, scenario, min(frames, 10), seed)
    build_negative_sequence(
        min(frames, 10),
        float(scenario["hard_negative_fraction"]),
        seed,
    )
    return assets, frames


def _create_static_usd_reference(
    prim_path: str,
    usd_url: str,
    position: tuple[float, float, float],
    rotation: tuple[float, float, float],
    scale: tuple[float, float, float],
) -> None:
    """참조 자산 자체의 xformOp 타입을 건드리지 않고 부모 Xform으로 배치한다."""

    import omni.usd
    from pxr import Gf, UsdGeom

    stage = omni.usd.get_context().get_stage()
    # 참조된 default prim에 이미 선언된 xformOp와 충돌하지 않도록 배치용 부모와
    # 실제 reference prim을 분리한다.
    xform = UsdGeom.Xform.Define(stage, prim_path)
    reference = UsdGeom.Xform.Define(stage, f"{prim_path}/Asset")
    reference.GetPrim().GetReferences().AddReference(usd_url)
    transform = UsdGeom.XformCommonAPI(xform.GetPrim())
    transform.SetTranslate(Gf.Vec3d(*position))
    transform.SetRotate(
        Gf.Vec3f(*rotation), UsdGeom.XformCommonAPI.RotationOrderXYZ
    )
    transform.SetScale(Gf.Vec3f(*scale))


def _create_showroom(rep: Any, config: dict[str, Any], scenario_name: str) -> list[str]:
    """공식 창고와 검증된 USD 구조물만 생성한다."""

    site = config["site"]
    assets_root = str(config["asset_root"]).rstrip("/")
    enabled_groups = set(config["scenarios"][scenario_name]["structures"])
    structure_paths: list[str] = []
    environment = site.get("environment")
    if environment:
        environment_url = resolve_asset_url(assets_root, str(environment["usd"]))
        _create_static_usd_reference(
            "/World/FactoryEnvironment",
            environment_url,
            tuple(map(float, environment.get("position", (0.0, 0.0, 0.0)))),
            tuple(map(float, environment.get("rotation", (0.0, 0.0, 0.0)))),
            tuple(map(float, environment.get("scale", (1.0, 1.0, 1.0)))),
        )
        print(f"공식 창고 배경 참조: {environment_url}", flush=True)

    for structure in site["structures"]:
        if structure["group"] not in enabled_groups:
            continue
        if structure.get("kind") != "usd_array":
            raise ConfigError(
                f"실물 USD가 아닌 구조물은 허용하지 않습니다: {structure['name']}"
            )
        count = int(structure["count"])
        if count <= 0:
            raise ConfigError(f"usd_array count는 양수여야 합니다: {structure['name']}")
        origin = tuple(map(float, structure["origin"]))
        spacing = tuple(map(float, structure["spacing"]))
        url = resolve_asset_url(assets_root, str(structure["usd"]))
        for item_index in range(count):
            position = tuple(
                origin[axis] + spacing[axis] * item_index for axis in range(3)
            )
            prim_path = f"/World/FactoryStructures/{structure['name']}_{item_index:02d}"
            _create_static_usd_reference(
                prim_path,
                url,
                position,
                tuple(map(float, structure.get("rotation", (0.0, 0.0, 0.0)))),
                tuple(map(float, structure.get("scale", (1.0, 1.0, 1.0)))),
            )
            structure_paths.append(prim_path)
    return structure_paths


def _disable_physics_under_paths(root_paths: list[str]) -> int:
    """렌더 전용 고정 설비의 rigid body/collision/joint 처리를 제거한다."""

    import omni.usd
    from pxr import Usd, UsdPhysics

    stage = omni.usd.get_context().get_stage()
    api_schemas = (
        UsdPhysics.ArticulationRootAPI,
        UsdPhysics.RigidBodyAPI,
        UsdPhysics.CollisionAPI,
        UsdPhysics.MeshCollisionAPI,
        UsdPhysics.MassAPI,
    )
    changed = 0
    for root_path in root_paths:
        root = stage.GetPrimAtPath(root_path)
        if not root.IsValid():
            continue
        for prim in Usd.PrimRange(root):
            if prim.IsA(UsdPhysics.Joint):
                prim.SetActive(False)
                changed += 1
            for schema in api_schemas:
                if prim.HasAPI(schema) and prim.RemoveAPI(schema):
                    changed += 1
    return changed


def _disable_target_physics(created: list[tuple[Any, dict[str, Any]]]) -> int:
    """정적 합성 렌더에 불필요한 collision/rigid body/joint를 제거한다."""

    changed = 0
    for node, asset in created:
        # Nova Carter의 내부 확장/그래프는 rigid body를 직접 조회한다. 해당 자산은
        # 원본 물리를 유지하고, 정적 소품 성격의 대상만 렌더 전용으로 단순화한다.
        if bool(asset.get("keep_physics", False)):
            continue
        changed += _disable_physics_under_paths(
            [str(root_path) for root_path in node.get_output("prims")]
        )
    return changed


def _measure_target_dimensions(created: list[tuple[Any, dict[str, Any]]]) -> None:
    """USD 실제 bounds를 읽어 바닥 보정과 카메라 fit 거리를 계산한다."""

    import omni.usd
    from pxr import Usd, UsdGeom

    stage = omni.usd.get_context().get_stage()
    purposes = [UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy]
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), purposes, useExtentsHint=True)
    for node, asset in created:
        ranges = []
        for root_path in node.get_output("prims"):
            root = stage.GetPrimAtPath(str(root_path))
            if root.IsValid():
                ranges.append(cache.ComputeWorldBound(root).ComputeAlignedRange())
        if not ranges:
            raise ConfigError(f"USD bounds를 계산할 수 없습니다: {asset['name']}")
        minimum = [min(float(value.GetMin()[axis]) for value in ranges) for axis in range(3)]
        maximum = [max(float(value.GetMax()[axis]) for value in ranges) for axis in range(3)]
        scale = float(asset.get("scale", 1.0))
        measured_size = [(maximum[axis] - minimum[axis]) * scale for axis in range(3)]
        if not all(math.isfinite(value) and value > 0.0 for value in measured_size):
            raise ConfigError(
                f"USD가 로드되지 않았거나 bounds가 잘못됐습니다: "
                f"{asset['name']}, measured={measured_size}"
            )
        size = [float(value) for value in asset.get("dimensions_m", measured_size)]
        if not all(math.isfinite(value) and value > 0.0 for value in size):
            raise ConfigError(f"USD bounds가 잘못됐습니다: {asset['name']}, {size}")
        asset["_runtime_horizontal_radius_m"] = max(size[0], size[1]) / 2.0
        asset["_runtime_height_m"] = size[2]
        asset["_runtime_ground_offset_m"] = float(
            asset.get("ground_offset_m", max(0.0, -minimum[2] * scale))
        )
        print(
            f"ASSET_BOUNDS name={asset['name']} "
            f"size={size[0]:.2f}x{size[1]:.2f}x{size[2]:.2f}m "
            f"measured={measured_size[0]:.2f}x{measured_size[1]:.2f}x{measured_size[2]:.2f}m",
            flush=True,
        )


def run_isaac(
    config: dict[str, Any],
    args: argparse.Namespace,
    assets: list[dict[str, Any]],
    frame_count: int,
) -> None:
    project_root = Path(__file__).resolve().parents[1]
    # 일부 Windows 설치에서 기본 Warp 캐시가 접근 불가 상태가 된다. 프로젝트별
    # 캐시를 쓰면 기존 사용자 캐시를 삭제하지 않고도 Replicator가 초기화된다.
    os.environ.setdefault("WARP_CACHE_PATH", str(project_root / ".cache" / "warp"))
    try:
        from isaacsim import SimulationApp
    except ImportError as error:
        raise RuntimeError(
            "Isaac Sim Python에서 실행해야 합니다. "
            "예: C:\\isaacsim\\python.bat scripts\\generate_isaac_sdg.py"
        ) from error

    simulation_app = SimulationApp({"headless": args.headless})
    try:
        import omni.replicator.core as rep

        output = Path(config["output"]["replicator_raw"])
        if not output.is_absolute():
            output = project_root / output
        output = (
            output.resolve()
            / args.profile
            / args.scenario
            / args.camera_profile
        )
        if args.run_name:
            output = output / args.run_name
        if args.asset_shards > 1:
            output = output / (
                f"shard_{args.asset_shard_index:02d}_of_{args.asset_shards:02d}"
            )
        if output.exists() and any(output.iterdir()):
            raise FileExistsError(f"기존 Replicator 출력을 덮어쓰지 않습니다: {output}")
        output.mkdir(parents=True, exist_ok=True)

        assets_root = str(config.get("asset_root", "")).rstrip("/")
        if not assets_root:
            raise RuntimeError("config에 asset_root가 없습니다.")

        render = config["render"]
        camera_cfg = config["camera_profiles"][args.camera_profile]
        scenario_cfg = config["scenarios"][args.scenario]
        light_cfg = _deep_merge(
            config["lighting"], scenario_cfg.get("lighting", {})
        )
        seed = int(args.seed if args.seed is not None else config["seed"])
        intrinsics = camera_intrinsics(
            int(render["width"]),
            int(render["height"]),
            float(camera_cfg["horizontal_fov_degrees"]),
            float(camera_cfg["vertical_fov_degrees"]),
        )

        with rep.new_layer():
            structure_paths = _create_showroom(rep, config, args.scenario)

            created: list[tuple[Any, dict[str, Any]]] = []
            for index, asset in enumerate(assets):
                url = resolve_asset_url(assets_root, str(asset["usd"]))
                print(
                    f"asset [{index + 1}/{len(assets)}] 참조 시작: {asset['name']}",
                    flush=True,
                )
                node = rep.create.from_usd(
                    url,
                    semantics=[
                        ("class", str(asset["class"])),
                        ("asset_instance", f"asset_{index:02d}_{asset['name']}"),
                    ],
                    position=(0.0, 0.0, float(asset.get("z", 0.0))),
                    name=f"target_{index:02d}_{asset['name']}",
                )
                created.append((node, asset))
                print(f"asset 참조 완료: {asset['name']}", flush=True)
            disabled_physics = _disable_target_physics(created)
            print(f"렌더 전용 physics schema 비활성화: {disabled_physics}", flush=True)
            disabled_structure_physics = _disable_physics_under_paths(structure_paths)
            print(
                f"고정 설비 physics schema 비활성화: {disabled_structure_physics}",
                flush=True,
            )
            _measure_target_dimensions(created)
            positions, look_at = build_camera_trajectory(
                camera_cfg, scenario_cfg, frame_count, seed + 10_000
            )
            negative_sequence = build_negative_sequence(
                frame_count,
                float(scenario_cfg["hard_negative_fraction"]),
                seed + 20_000,
            )
            camera = rep.create.camera(
                position=positions[0],
                look_at=look_at[0],
                projection_type="pinholeOpenCV",
                fisheye_nominal_width=float(render["width"]),
                fisheye_nominal_height=float(render["height"]),
                fisheye_optical_centre_x=intrinsics["cx"],
                fisheye_optical_centre_y=intrinsics["cy"],
                openCV_focal_x=intrinsics["fx"],
                openCV_focal_y=intrinsics["fy"],
                fisheye_polynomial_a=0.0,
                fisheye_polynomial_b=0.0,
                fisheye_polynomial_c=0.0,
                fisheye_polynomial_d=0.0,
                fisheye_polynomial_e=0.0,
                fisheye_polynomial_f=0.0,
                fisheye_p0=0.0,
                fisheye_p1=0.0,
                fisheye_s0=0.0,
                fisheye_s1=0.0,
                fisheye_s2=0.0,
                fisheye_s3=0.0,
                clipping_range=(0.05, 100.0),
                name="Gemini_335L_RGB",
            )
            render_product = rep.create.render_product(
                camera, (int(render["width"]), int(render["height"]))
            )

            rep.create.light(
                light_type="Dome",
                intensity=float(light_cfg.get("dome_intensity", 650.0)),
                temperature=float(light_cfg.get("dome_temperature", 6200.0)),
            )
            lights = rep.create.light(
                light_type="Sphere",
                count=int(light_cfg["count"]),
                position=rep.distribution.uniform(
                    tuple(light_cfg["position_min"]), tuple(light_cfg["position_max"])
                ),
                intensity=rep.distribution.uniform(*map(float, light_cfg["intensity"])),
                temperature=rep.distribution.uniform(*map(float, light_cfg["temperature"])),
            )

            asset_positions_by_index: list[list[tuple[float, float, float]]] = []
            visibility_by_index: list[list[bool]] = []
            feasibility_by_index: list[list[bool]] = []
            alternate_positions_by_index: list[
                list[list[tuple[float, float, float]]]
            ] = []
            placement_retry_count = int(scenario_cfg.get("placement_retry_count", 0))
            for index, (_, asset) in enumerate(created):
                asset_positions, feasibility = build_asset_trajectory(
                    config,
                    asset,
                    scenario_cfg,
                    camera_cfg,
                    positions,
                    look_at,
                    seed=seed + index * 101,
                    return_feasibility=True,
                )
                visible_values = build_visibility_sequence(
                    frame_count,
                    float(asset["visibility_probability"]),
                    float(scenario_cfg["visibility_multiplier"])
                    * float(
                        scenario_cfg.get("class_visibility_multiplier", {}).get(
                            str(asset["class"]), 1.0
                        )
                    ),
                    negative_sequence,
                    seed + index * 19,
                    feasibility,
                )
                asset_positions_by_index.append(asset_positions)
                visibility_by_index.append(visible_values)
                feasibility_by_index.append(feasibility)
                alternate_trajectories: list[list[tuple[float, float, float]]] = []
                for retry in range(placement_retry_count):
                    retry_positions, retry_feasibility = build_asset_trajectory(
                        config,
                        asset,
                        scenario_cfg,
                        camera_cfg,
                        positions,
                        look_at,
                        seed=seed + index * 101 + (retry + 1) * 1_000_003,
                        return_feasibility=True,
                    )
                    # 불가능한 대체 pose는 원래 숨김 좌표 후보로 쓰지 않는다.
                    alternate_trajectories.append(
                        [
                            position if feasible else asset_positions[frame]
                            for frame, (position, feasible) in enumerate(
                                zip(retry_positions, retry_feasibility)
                            )
                        ]
                    )
                alternate_positions_by_index.append(alternate_trajectories)
            visibility_by_index = enforce_visibility_targets(
                [asset for _, asset in created],
                visibility_by_index,
                feasibility_by_index,
                negative_sequence,
                scenario_cfg,
                seed + 25_000,
            )
            if args.catalog_one_target_per_frame:
                visibility_by_index = [
                    [False] * frame_count for _ in range(len(created))
                ]
                for frame in range(frame_count):
                    start = frame % len(created)
                    for offset in range(len(created)):
                        index = (start + offset) % len(created)
                        if feasibility_by_index[index][frame]:
                            visibility_by_index[index][frame] = True
                            break
            asset_positions_by_index, camera_relative_packed = (
                pack_visible_positions_camera_relative(
                    config,
                    [asset for _, asset in created],
                    asset_positions_by_index,
                    visibility_by_index,
                    positions,
                    look_at,
                    scenario_cfg,
                    seed + 27_000,
                )
            )
            print(
                f"카메라 기준 충돌 없는 공동 배치 instance-frame: {camera_relative_packed}",
                flush=True,
            )
            visibility_by_index, collision_suppressed = suppress_colliding_instances(
                [asset for _, asset in created],
                asset_positions_by_index,
                visibility_by_index,
                scenario_cfg,
                seed + 30_000,
            )
            print(
                f"객체 상호 관통 방지로 숨긴 instance-frame: {collision_suppressed}",
                flush=True,
            )
            visibility_by_index, collision_refilled = fill_noncolliding_visibility(
                [asset for _, asset in created],
                asset_positions_by_index,
                visibility_by_index,
                feasibility_by_index,
                scenario_cfg,
                seed + 35_000,
                alternate_positions_by_index,
            )
            print(
                f"충돌 없이 최소 밀도 복구한 instance-frame: {collision_refilled}",
                flush=True,
            )
            visibility_by_index, projected_suppressed = suppress_projected_overlaps(
                [asset for _, asset in created],
                asset_positions_by_index,
                visibility_by_index,
                positions,
                look_at,
                scenario_cfg,
                seed + 40_000,
            )
            print(
                f"화면상 과도한 겹침으로 숨긴 instance-frame: {projected_suppressed}",
                flush=True,
            )
            render_positions_by_index = move_invisible_instances_out_of_scene(
                asset_positions_by_index, visibility_by_index
            )

            with rep.trigger.on_frame(
                max_execs=frame_count, rt_subframes=int(render["rt_subframes"])
            ):
                for index, (node, asset) in enumerate(created):
                    with node:
                        asset_scale = float(asset.get("scale", 1.0))
                        rep.modify.pose(
                            position=rep.distribution.sequence(
                                render_positions_by_index[index]
                            ),
                            rotation=rep.distribution.uniform(
                                (0.0, 0.0, -180.0),
                                (0.0, 0.0, 180.0),
                                seed=seed + index * 17,
                            ),
                            scale=(asset_scale, asset_scale, asset_scale),
                        )
                        # 일부 복합 USD는 부모 visibility/transform을 하위 rigid mesh가
                        # 무시할 수 있다. semantic까지 끄면 화면에 남은 mesh가 무라벨이
                        # 되므로 visibility는 항상 유지하고, 비가시 상태는 위치 이동으로
                        # 처리한다. 이동까지 무시한 mesh도 annotator가 반드시 라벨링한다.
                with camera:
                    rep.modify.pose(
                        position=rep.distribution.sequence(positions),
                        look_at=rep.distribution.sequence(look_at),
                    )
                with lights:
                    rep.modify.pose(
                        position=rep.distribution.uniform(
                            tuple(light_cfg["position_min"]),
                            tuple(light_cfg["position_max"]),
                        )
                    )

            writer = rep.WriterRegistry.get("BasicWriter")
            writer_args: dict[str, Any] = {
                "output_dir": str(output),
                "rgb": True,
                "bounding_box_2d_tight": True,
                "semantic_types": ["class", "asset_instance"],
                "image_output_format": str(config["output"]["image_format"]),
            }
            # 복합 메시의 occlusionRatio는 -1이므로 loose bbox의 전체 투영
            # 영역과 tight bbox의 가시 영역을 비교해 변환 단계에서 필터링한다.
            if bool(config["output"].get("write_visibility_annotations", False)):
                writer_args["bounding_box_2d_loose"] = True
            if bool(config["output"].get("write_depth", False)):
                writer_args["distance_to_camera"] = True
            writer.initialize(**writer_args)
            writer.attach([render_product])
            rep.orchestrator.run()
            rep.orchestrator.wait_until_complete()
            writer.detach()
            render_product.destroy()
        print(f"생성 완료: {output}")
    finally:
        simulation_app.close()


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    assets, frame_count = validate(config, args)
    render = config["render"]
    camera = config["camera_profiles"][args.camera_profile]
    intrinsics = camera_intrinsics(
        int(render["width"]),
        int(render["height"]),
        float(camera["horizontal_fov_degrees"]),
        float(camera["vertical_fov_degrees"]),
    )
    print(
        f"설정 검증 완료: {frame_count} frames, {args.scenario}, "
        f"{render['width']}x{render['height']}, "
        f"fx={intrinsics['fx']:.2f}, fy={intrinsics['fy']:.2f}"
    )
    for class_name in config["classes"].values():
        names = [asset["name"] for asset in assets if asset["class"] == class_name]
        print(f"- {class_name}: {len(names)}종 ({', '.join(names)})")
    if args.validate_config:
        return 0
    run_isaac(config, args, assets, frame_count)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
