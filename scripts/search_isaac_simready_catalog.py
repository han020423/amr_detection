"""Isaac Sim 6.1 SimReady workspace index에서 운반장치 후보를 검색한다."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.request import urlopen


INDEX_URL = (
    "https://omniverse-content-production.s3-us-west-2.amazonaws.com/"
    "Assets/Isaac/6.1/Isaac/SimReady/workspace_cache.json"
)
KEYWORDS = (
    "cart",
    "trolley",
    "hand_truck",
    "hand truck",
    "platform",
    "wagon",
    "wheel_base",
    "wheel base",
    "pallet_jack",
    "pallet jack",
    "stacker",
    "walkie",
    "electric pallet",
    "powered pallet",
    "transpallet",
    "tow tractor",
    "tugger",
    "forklift",
    "fork_lift",
    "vehicle",
    "carrier",
    "transporter",
    "tractor",
    "agv",
    "amr",
    "robot_trolley",
    "robot trolley",
    "material_handling",
    "material handling",
)


def walk(value: object, location: str = "$") -> list[tuple[str, str]]:
    matches: list[tuple[str, str]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            key_location = f"{location}.{key}"
            text = str(key)
            if any(keyword in text.lower() for keyword in KEYWORDS):
                matches.append((key_location, text))
            matches.extend(walk(child, key_location))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            matches.extend(walk(child, f"{location}[{index}]"))
    elif isinstance(value, str):
        if any(keyword in value.lower() for keyword in KEYWORDS):
            matches.append((location, value))
    return matches


def main() -> int:
    cache_path = (
        Path(__file__).resolve().parents[1]
        / "artifacts"
        / "isaac_asset_previews"
        / "workspace_cache.json"
    )
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(INDEX_URL, timeout=120) as response:
        content = response.read()
    cache_path.write_bytes(content)
    data = json.loads(content)
    print(f"INDEX={cache_path}")
    print(f"TOP_LEVEL={type(data).__name__}")
    if isinstance(data, dict):
        print(f"KEYS={list(data)[:20]}")
    if not isinstance(data, dict):
        raise RuntimeError("예상한 SimReady 인덱스 형식이 아닙니다.")
    matches = [
        path
        for path in data
        if any(keyword in path.lower() for keyword in KEYWORDS)
    ]
    for path in sorted(matches, key=str.lower):
        print(path)
    print(f"MATCHES={len(matches)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
