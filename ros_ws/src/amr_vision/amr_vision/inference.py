"""PT와 OpenVINO의 모델·장치 선택만 담당한다. 거리·추적·ROS 규격은 바꾸지 않는다.

OpenVINO의 GPU 번호는 CUDA 번호와 다르다. 실제 플러그인에 노출된 Intel GPU를
검사하고, 요청한 장치가 없으면 실행을 거부한다. Ultralytics의 자동 CPU 대체를
그대로 허용하면 GPU로 실행했다고 오해할 수 있으므로 시작 전후로 모두 확인한다.
"""
import json
from pathlib import Path
import numpy as np
from . import legacy_core as core


def resolve_openvino_device(requested, devices):
    """테스트하지 않은 NPU/AUTO 혼합 실행을 피하고 CPU 또는 명시 GPU만 고른다."""
    requested = str(requested).lower()
    # 기존 launch의 auto는 OpenVINO에서는 검증하기 쉬운 CPU를 뜻한다.
    # Intel GPU는 openvino.launch.py의 기본값 또는 명시적 옵션으로 선택한다.
    if requested in ('auto', 'cpu', 'intel:cpu'):
        target = 'CPU'
    elif requested in ('gpu', 'intel:gpu'):
        candidates = [d for d in devices if d == 'GPU' or d.startswith('GPU.')]
        if len(candidates) != 1:
            raise ValueError('OpenVINO GPU가 없거나 여러 개입니다. check_openvino 확인 후 intel:gpu.0처럼 지정하세요.')
        target = candidates[0]
    elif requested.startswith('intel:gpu.') and requested[10:].isdecimal():
        target = requested.split(':', 1)[1].upper()
    else:
        raise ValueError('OpenVINO 장치는 intel:cpu 또는 intel:gpu.0 형식을 사용하세요. NPU는 이번 검증 범위가 아닙니다.')
    if target not in devices:
        raise ValueError(f'요청한 OpenVINO {target}가 없습니다. 실제 장치: {devices}; CPU로 자동 대체하지 않습니다.')
    return 'intel:' + target.lower(), target


def names_match(names, expected):
    """기존 5종은 이름/순서 전체, COCO는 80클래스와 person=0을 확인한다."""
    if expected == 'coco80':
        return len(names) == 80 and names.get(0) == 'person'
    return names == expected


def load_detector(model_path, backend, requested, confidence, ov_precision='auto',
                  expected=core.EXPECTED_CLASSES, num_threads=0):
    """원본 PT 경로를 보존하고, OpenVINO는 정적 640 모델을 시작 시 검증한다.

OpenVINO 컴파일과 첫 추론은 오래 걸릴 수 있다. 카메라 프레임 처리 안에서
처음 컴파일하면 최신 영상도 오래된 영상으로 탈락하므로 구독 시작 전에 준비한다.
전처리·NMS는 기존과 같은 Ultralytics 경로를 사용하고 학습이나 INT8 보정은 하지 않는다.
"""
    from ultralytics import YOLO
    path = Path(model_path).expanduser().resolve()
    if backend == 'pt':
        if not path.is_file() or path.suffix.lower() != '.pt':
            raise FileNotFoundError('PT backend에는 기존 .pt 파일을 지정하세요.')
        device = core.resolve_device(requested)
        model = YOLO(str(path))
        details = dict(backend='pt', execution_device=device)
    elif backend == 'openvino':
        import openvino as ov
        import yaml
        if ov_precision not in ('auto', 'f32'):
            raise ValueError('ov_precision은 auto 또는 f32만 지원합니다.')
        if not path.is_dir() or not str(path).endswith('_openvino_model'):
            raise ValueError('XML/BIN/metadata.yaml이 든 *_openvino_model 폴더를 지정하세요.')
        xml_files = list(path.glob('*.xml'))
        if len(xml_files) != 1 or not xml_files[0].with_suffix('.bin').is_file():
            raise FileNotFoundError('OpenVINO XML과 같은 이름의 BIN 파일 한 쌍이 필요합니다.')
        metadata = yaml.safe_load((path / 'metadata.yaml').read_text(encoding='utf-8'))
        names = metadata.get('names')
        if isinstance(names, list):
            names = dict(enumerate(names))
        if not names_match({int(k): v for k, v in names.items()}, expected) or metadata.get('task') != 'detect':
            raise ValueError(f'OpenVINO metadata의 클래스 이름/순서/task가 예상과 다릅니다: {path.name}')
        quantization = metadata.get('args', {}).get('quantize')
        if quantization not in (None, 8, 16, 32):
            raise ValueError('FP32/FP16/INT8 OpenVINO IR만 지원합니다.')
        ov_core = ov.Core()
        device, target = resolve_openvino_device(requested, ov_core.available_devices)
        full_name = str(ov_core.get_property(target, 'FULL_DEVICE_NAME'))
        if target.startswith('GPU') and 'intel' not in full_name.lower():
            raise ValueError(f'{target}는 Intel GPU가 아닙니다: {full_name}')
        graph = ov_core.read_model(str(xml_files[0]))
        fake_quantize = sum(op.get_type_name() == 'FakeQuantize' for op in graph.get_ops())
        if quantization == 8 and not fake_quantize:
            raise ValueError('INT8 metadata에 대응하는 FakeQuantize가 없습니다.')
        if graph.input().partial_shape.is_dynamic or list(graph.input().shape) != [1, 3, 640, 640]:
            raise ValueError('이번 전달본은 batch1·정적640×640 OpenVINO 모델만 지원합니다.')
        model = YOLO(str(path), task='detect')
        # quantize=32는 입력 텐서 형식이다. FP16 압축 가중치 여부와는 다르며,
        # CPU/GPU 플러그인의 실제 연산 정밀도는 결과 정보에 별도로 기록한다.
        model.predict(np.zeros((480, 640, 3), np.uint8), imgsz=640, device=device,
                      conf=min(confidence, .1), iou=.7, max_det=300, rect=False,
                      quantize=32, augment=False, verbose=False)
        if ov_precision == 'f32' or num_threads:
            # Intel GPU 기본 FP16 계산에서 임계값 주변 결과가 달라질 수 있다.
            # 정확도 우선 비교에는 FP32 계산을 명시한다. 정밀도 지정은 코어/전력
            # 제한이 아니며, 동일한 전처리/NMS와 그래프를 그대로 사용한다.
            # num_threads(2026-11-17): CPU 추론 스레드 수 상한. LATENCY는 한 번 추론에 물리 코어를 거의 다 쓰므로
            # 같은 프로세스의 장면 처리·점구름과 서로 밀린다(노트북 13700H에서 노드 약 6코어). 결과(그래프·전처리·NMS)는 같다.
            config = {'PERFORMANCE_HINT': 'LATENCY'}
            if ov_precision == 'f32':
                config['INFERENCE_PRECISION_HINT'] = 'f32'
            if num_threads and target.startswith('CPU'):
                config['INFERENCE_NUM_THREADS'] = int(num_threads)
            model.predictor.model.backend.ov_compiled_model = ov_core.compile_model(graph, target, config)
        compiled = model.predictor.model.ov_compiled_model
        actual = [str(d) for d in compiled.get_property('EXECUTION_DEVICES')]
        if not actual or any(d != target and not (target == 'GPU' and d.startswith('GPU.')) for d in actual):
            raise RuntimeError(f'OpenVINO 실행 장치가 요청과 다릅니다: requested={target}, actual={actual}')
        details = dict(backend='openvino', openvino_version=ov.__version__,
                       model_quantization=quantization, fake_quantize_nodes=fake_quantize,
                       requested_precision=ov_precision,
                       execution_device=','.join(actual), device_name=full_name,
                       inference_precision=str(compiled.get_property('INFERENCE_PRECISION_HINT')),
                       performance_hint=str(compiled.get_property('PERFORMANCE_HINT')),
                       inference_num_threads=int(compiled.get_property('INFERENCE_NUM_THREADS')) if target.startswith('CPU') else None)
        if quantization == 8:
            # INFERENCE_PRECISION_HINT는 남아 있는 float 연산의 기본값이다.
            # INT8 사용 여부는 실제 컴파일 그래프의 레이어 정밀도로 따로 확인한다.
            runtime = compiled.get_runtime_model()
            precisions = {}
            integer_compute = []
            for op in runtime.get_ops():
                info = op.get_rt_info()
                if 'runtimePrecision' in info:
                    value = str(info['runtimePrecision'].value)
                    precisions[value] = precisions.get(value, 0) + 1
                    layer = str(info['layerType'].value) if 'layerType' in info else ''
                    if value.lower() in ('i8', 'u8') and layer.lower() not in ('const', 'constant', 'input', 'output', 'reorder'):
                        integer_compute.append(dict(name=op.get_friendly_name(), layer=layer, precision=value))
            details['runtime_precision_counts'] = precisions
            details['integer_compute_layers'] = integer_compute
            if not integer_compute:
                raise RuntimeError(f'실제 컴파일 그래프에 INT8 실행 레이어가 없습니다: {precisions}')
    else:
        raise ValueError('backend는 pt 또는 openvino만 지원합니다.')
    if model.task != 'detect' or not names_match(model.names, expected):
        raise ValueError(f'모델 클래스 이름/순서가 예상과 다릅니다: {path.name}')
    return model, device, details


# 사람 결합 설정. Validation에서 고르고 고정 Test(INT8)에서 한 번 확인한 값이다
# (사람 미탐 390→256, 오탐 415→379, 기존 단독 대비). 바꾸면 그 검증 결과가 적용되지 않는다.
WBF_WEIGHTS = (2.0, 1.0)   # (기존 epoch22, COCO)
WBF_IOU = 0.55
FUSION_INPUT_CONF = 0.05   # 결합에 넣는 원점수 하한. 평가와 같은 값이어야 결과가 같다.


def box_iou_one(box, boxes):
    low = np.maximum(box[:2], boxes[:, :2])
    high = np.minimum(box[2:4], boxes[:, 2:4])
    overlap = np.clip(high - low, 0, None).prod(1)
    area = lambda b: np.clip(b[..., 2] - b[..., 0], 0, None) * np.clip(b[..., 3] - b[..., 1], 0, None)
    return overlap / np.maximum(area(box) + area(boxes) - overlap, 1e-9)


def weighted_boxes_fusion(lists, weights, iou_thr):
    """두 모델의 사람 박스를 Weighted Boxes Fusion(ensemble_boxes 'avg' 규칙)으로 합친다.

    점수×모델가중치가 높은 순으로 보고, 현재 합쳐진 박스와 IoU가 iou_thr보다 크면 같은
    사람으로 묶는다. 좌표는 점수 가중 평균, 점수는 묶음 평균×min(모델 수, 박스 수)/가중치 합.
    두 모델이 함께 찾은 사람은 점수가 유지되고 한 모델만 찾은 박스는 점수가 낮아진다.
    반환: (N,5) [x1,y1,x2,y2,score]와 각 박스에 참여한 모델 번호 집합 목록.
    """
    entries = [(score * w, m, box) for m, (boxes, w) in enumerate(zip(lists, weights))
               for *box, score in boxes]
    if not entries:
        return np.zeros((0, 5), dtype=np.float32), []
    entries.sort(key=lambda e: -e[0])
    clusters, fused = [], np.zeros((0, 5))
    for score, m, box in entries:
        box = np.asarray(box, dtype=float)
        index = -1
        if len(fused):
            ious = box_iou_one(box, fused)
            best = int(np.argmax(ious))
            if ious[best] > iou_thr:
                index = best
        if index < 0:
            clusters.append([(score, m, box)])
            fused = np.vstack([fused, [*box, score]])
        else:
            clusters[index].append((score, m, box))
            scores = np.array([s for s, _, _ in clusters[index]])
            coords = np.array([b for _, _, b in clusters[index]])
            fused[index, :4] = (scores[:, None] * coords).sum(0) / scores.sum()
            fused[index, 4] = scores.mean()
    counts = np.array([len(c) for c in clusters])
    fused[:, 4] = fused[:, 4] * np.minimum(len(weights), counts) / float(sum(weights))
    return fused.astype(np.float32), [{m for _, m, _ in c} for c in clusters]


class PersonFusionDetector:
    """같은 RGB를 기존 5종 모델과 COCO 모델에 넣고 사람만 WBF로 합친다.

    기존 YOLO의 predict와 같은 형태로 Results 하나를 돌려주므로 거리·추적·메시지
    코드는 바꾸지 않는다. 기존4종(AMR/cart/forklift/palletjack)은 기존 모델 결과
    그대로다. 두 모델의 전체 연산 비용이 모두 든다. 재학습/가중치 병합이 아니다.
    """
    def __init__(self, fine, coco):
        self.fine, self.coco, self.names = fine, coco, fine.names
        self.fine_person = [k for k, v in fine.names.items() if v == 'person'][0]
        self.coco_person = [k for k, v in coco.names.items() if v == 'person'][0]
        self.task = 'detect'

    def predict(self, image, conf, **options):
        import torch
        from ultralytics.engine.results import Results
        # 결합 입력 하한(0.05)으로 두 모델을 실행한 뒤 요청 conf(추적 후보 하한) 이상만 남긴다.
        low = min(conf, FUSION_INPUT_CONF)
        fine = self.fine.predict(image, conf=low, **options)[0]
        coco = self.coco.predict(image, conf=low, classes=[self.coco_person], **options)[0]
        a, b = fine.boxes.data.cpu().numpy(), coco.boxes.data.cpu().numpy()
        others = a[(a[:, 5] != self.fine_person) & (a[:, 4] >= conf)]
        people, members = weighted_boxes_fusion(
            [a[(a[:, 5] == self.fine_person) & (a[:, 4] >= FUSION_INPUT_CONF)][:, :5],
             b[b[:, 4] >= FUSION_INPUT_CONF][:, :5]], WBF_WEIGHTS, WBF_IOU)
        keep = people[:, 4] >= conf
        people, members = people[keep], [m for m, k in zip(members, keep) if k]
        people = np.hstack([people, np.full((len(people), 1), self.fine_person, dtype=np.float32)])
        boxes = torch.as_tensor(np.vstack([others, people]).astype(np.float32))
        result = Results(orig_img=fine.orig_img, path=fine.path, names=self.names, boxes=boxes)
        label = {frozenset({0, 1}): 'FT+COCO', frozenset({0}): 'FT', frozenset({1}): 'COCO'}
        result.detector_sources = ['FT'] * len(others) + [label[frozenset(m)] for m in members]
        return [result]


def load_fusion_detector(fine_path, coco_path, backend, requested, confidence, ov_precision='auto', num_threads=0):
    """두 모델을 같은 장치에서 열고 각각 검증한 뒤 결합 감지기를 돌려준다."""
    fine, device, fine_details = load_detector(fine_path, backend, requested, confidence, ov_precision, num_threads=num_threads)
    coco, coco_device, coco_details = load_detector(coco_path, backend, requested, confidence,
                                                    ov_precision, expected='coco80', num_threads=num_threads)
    if coco_device != device:
        raise RuntimeError(f'두 모델의 실행 장치가 다릅니다: {device} / {coco_device}')
    details = dict(fine_details)
    details.update(person_fusion='wbf', wbf_weights=list(WBF_WEIGHTS), wbf_iou=WBF_IOU,
                   fusion_input_conf=FUSION_INPUT_CONF, coco_model=Path(coco_path).name,
                   coco_execution_device=coco_details.get('execution_device'),
                   coco_integer_compute_layer_count=len(coco_details.get('integer_compute_layers') or []))
    return PersonFusionDetector(fine, coco), device, details


def main():
    """설치된 플러그인과 실제 장치 이름을 조회한다. 드라이버를 설치/변경하지 않는다."""
    import openvino as ov
    ov_core = ov.Core()
    print(json.dumps(dict(openvino=ov.__version__, devices=[
        dict(id=d, name=str(ov_core.get_property(d, 'FULL_DEVICE_NAME')))
        for d in ov_core.available_devices]), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
