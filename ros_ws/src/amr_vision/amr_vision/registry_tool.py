"""등록 갤러리 관리 CLI. 사진·이름·분류·설명·박스 → 갤러리 → 색인 → 실행 중 노드 reload.

예:
  ros2 run amr_vision registry_tool add --name blue_tugger --category transport_equipment \
      --description "blue electric tugger with a driver seat" --images ~/photos/tugger/
  ros2 run amr_vision registry_tool add ... --boxes boxes.json   # {"사진파일명": [x1,y1,x2,y2], ...}
  ros2 run amr_vision registry_tool list | remove --name N | reindex | reload | check-model
갤러리 경로·임베딩 모델·장치·crop 여백은 우선순위대로 정한다:
  명령 옵션(--registry/--model/--device) > 실행 중인 amr_vision 노드의 실제 파라미터 > vision.yaml(--params-file).
노드를 launch 옵션(registry_path:=... 등)으로 띄웠어도 노드와 같은 갤러리를 고치게 하기 위해서다.
박스를 주지 않은 사진은 사진 전체를 등록 물체로 본다.
"""
import argparse
import json
from pathlib import Path
import sys

import yaml

from . import registry


def share_path(*parts):
    from ament_index_python.packages import get_package_share_directory
    return Path(get_package_share_directory("amr_vision")).joinpath(*parts)


NODE_PARAMS = ("registry_path", "embedding_model_path", "embedding_device", "embedding_num_threads",
               "registry_crop_padding", "registry_reload_service")


def query_node_params(node_name, timeout):
    """실행 중인 노드의 파라미터를 읽는다(rcl_interfaces/GetParameters). 노드가 없으면 None."""
    import rclpy
    from rcl_interfaces.srv import GetParameters
    rclpy.init()
    node = rclpy.create_node("amr_vision_registry_tool_query")
    try:
        client = node.create_client(GetParameters, f"{node_name}/get_parameters")
        if not client.wait_for_service(timeout_sec=timeout):
            return None
        future = client.call_async(GetParameters.Request(names=list(NODE_PARAMS)))
        rclpy.spin_until_future_complete(node, future, timeout_sec=timeout)
        if not future.done() or future.result() is None:
            return None
        values = {}
        for name, value in zip(NODE_PARAMS, future.result().values):
            # ParameterType: 2=integer, 3=double, 4=string. 선언되지 않은 값(0)은 건너뛴다.
            if value.type == 2:
                values[name] = value.integer_value
            elif value.type == 3:
                values[name] = value.double_value
            elif value.type == 4:
                values[name] = value.string_value
        return values
    finally:
        node.destroy_node()
        rclpy.shutdown()


def load_settings(params_file, overrides, node_values=None):
    """vision.yaml 값 위에 실행 중 노드 값, 그 위에 명령 옵션을 덮어쓴다."""
    path = Path(params_file).expanduser() if params_file else share_path("config", "vision.yaml")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    params = data.get("amr_vision", {}).get("ros__parameters", {})
    settings = dict(registry_path=params.get("registry_path", "~/amr_vision_registry"),
                    embedding_model_path=params.get("embedding_model_path", ""),
                    embedding_device=params.get("embedding_device", "intel:cpu"),
                    embedding_num_threads=int(params.get("embedding_num_threads", 0)),
                    registry_crop_padding=float(params.get("registry_crop_padding", .1)),
                    registry_reload_service=params.get("registry_reload_service", "/amr/vision/registry/reload"))
    settings.update(node_values or {})
    settings.update({k: v for k, v in overrides.items() if v is not None})
    if not settings["embedding_model_path"]:
        settings["embedding_model_path"] = str(share_path("models", "embedding"))
    return settings


def make_embedder(settings):
    from .embedding import Embedder
    return Embedder(settings["embedding_model_path"], settings["embedding_device"], settings["embedding_num_threads"])


def parse_box(text):
    values = [float(v) for v in text.split(",")]
    if len(values) != 4:
        raise argparse.ArgumentTypeError("박스는 x1,y1,x2,y2")
    return values


def call_reload(service_name, timeout):
    """실행 중인 노드에 /amr/vision/registry/reload 요청. 노드가 없으면 다음 시작 때 반영된다."""
    import rclpy
    from std_srvs.srv import Trigger
    rclpy.init()
    node = rclpy.create_node("amr_vision_registry_tool")
    try:
        client = node.create_client(Trigger, service_name)
        if not client.wait_for_service(timeout_sec=timeout):
            print(f"reload 서비스 없음({service_name}): 노드가 꺼져 있으면 다음 시작 때 반영됩니다.")
            return True
        future = client.call_async(Trigger.Request())
        rclpy.spin_until_future_complete(node, future, timeout_sec=timeout)
        if not future.done():
            print("reload 응답 시간 초과", file=sys.stderr)
            return False
        result = future.result()
        print(f"reload: success={result.success} {result.message}")
        return result.success
    finally:
        node.destroy_node()
        rclpy.shutdown()


def reindex(settings, embedder=None):
    """embedder를 넘기면 그대로 쓴다(모델을 다시 컴파일·해시하지 않음)."""
    embedder = embedder or make_embedder(settings)
    index = registry.build_index(settings["registry_path"], embedder, settings["registry_crop_padding"])
    print(f"색인 완료: gallery_version={index['gallery_version']} rows={len(index['rows'])} model={embedder.label}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--params-file", help="기본: 설치된 amr_vision/config/vision.yaml")
    parser.add_argument("--registry", dest="registry_path", help="갤러리 폴더(기본: vision.yaml registry_path)")
    parser.add_argument("--model", dest="embedding_model_path", help="임베딩 모델 폴더(기본: vision.yaml)")
    parser.add_argument("--device", dest="embedding_device", help="intel:cpu / intel:gpu / intel:gpu.0")
    parser.add_argument("--no-reload", action="store_true", help="색인 후 노드 reload를 부르지 않음")
    parser.add_argument("--reload-timeout", type=float, default=5.)
    parser.add_argument("--node", default="/amr_vision", help="설정을 읽을 실행 중 노드 이름(기본 /amr_vision)")
    parser.add_argument("--no-node", action="store_true", help="실행 중 노드 설정을 읽지 않고 vision.yaml만 사용")
    parser.add_argument("--node-timeout", type=float, default=2.)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="물체 등록(또는 --replace로 교체) 후 색인·reload")
    add.add_argument("--name", required=True, help="소문자·숫자·_·- (예: blue_tugger)")
    add.add_argument("--category", required=True, choices=registry.CATEGORIES)
    add.add_argument("--description", required=True, help="VLM 입력용 영어 한 문장")
    add.add_argument("--images", required=True, nargs="+", help="사진 파일 또는 폴더")
    add.add_argument("--boxes", type=Path, help='JSON {"사진파일명": [x1,y1,x2,y2]} (없는 사진은 전체)')
    add.add_argument("--box", type=parse_box, help="모든 사진에 같은 박스 x1,y1,x2,y2")
    add.add_argument("--replace", action="store_true")
    remove = commands.add_parser("remove", help="물체 삭제 후 색인·reload")
    remove.add_argument("--name", required=True)
    commands.add_parser("list", help="등록 물체와 색인 상태")
    commands.add_parser("reindex", help="모든 사진을 다시 임베딩(모델 교체 후)")
    commands.add_parser("reload", help="실행 중 노드에 reload만 요청")
    commands.add_parser("check-model", help="임베딩 모델을 열어 장치·차원 확인")
    args = parser.parse_args(argv)
    node_values = None if args.no_node else query_node_params(args.node, args.node_timeout)
    settings = load_settings(args.params_file, dict(registry_path=args.registry_path,
        embedding_model_path=args.embedding_model_path, embedding_device=args.embedding_device), node_values)
    source = f"실행 중 노드 {args.node}" if node_values else "vision.yaml"
    print(f"설정: {source} 기준 / 갤러리 {settings['registry_path']} / 모델 {settings['embedding_model_path']} "
          f"/ 장치 {settings['embedding_device']}")
    root = Path(settings["registry_path"]).expanduser()

    if args.command == "check-model":
        embedder = make_embedder(settings)
        print(json.dumps(dict(model=embedder.label, **embedder.details), ensure_ascii=False, indent=2))
        return
    if args.command == "list":
        objects = registry.load_objects(root)
        for meta in objects:
            print(f"{meta['name']:24s} {meta['category']:20s} images={len(meta['images'])}  {meta['description']}")
        try:
            gallery = registry.load_gallery(root, make_embedder(settings).identity, settings["registry_crop_padding"])
            print(f"색인 정상: gallery_version={gallery.version}, rows={len(gallery.index['rows'])}")
        except Exception as exc:
            print(f"색인 사용 불가: {type(exc).__name__}: {exc}")
        return
    if args.command == "add":
        if args.box and args.boxes:
            parser.error("--box와 --boxes는 함께 쓰지 않습니다.")
        files = registry.collect_images(args.images)
        boxes = json.loads(args.boxes.read_text(encoding="utf-8")) if args.boxes else {}
        unknown = set(boxes) - {f.name for f in files}
        if unknown:
            parser.error(f"--boxes에 사진 목록에 없는 파일명이 있습니다: {sorted(unknown)}")
        images = [(f, boxes.get(f.name, args.box)) for f in files]
        # 모델을 먼저 열어 본다. 모델이 없으면 갤러리를 고치지 않는다. 연 모델은 색인에 그대로 쓴다.
        embedder = make_embedder(settings)
        meta = registry.add_object(root, args.name, args.category, args.description, images, args.replace)
        print(f"등록: {meta['name']} ({meta['category']}) 사진 {len(meta['images'])}장 → {registry.object_dir(root, args.name)}")
        reindex(settings, embedder)
    elif args.command == "remove":
        registry.remove_object(root, args.name)
        print(f"삭제: {args.name}")
        if registry.load_objects(root):
            reindex(settings)
        else:
            print("등록 물체가 없습니다. 노드는 빈 갤러리를 알립니다.")
    elif args.command == "reindex":
        reindex(settings)
    if not args.no_reload and not call_reload(settings["registry_reload_service"], args.reload_timeout):
        sys.exit(1)


if __name__ == "__main__":
    main()
