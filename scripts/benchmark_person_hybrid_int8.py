"""OpenVINO INT8 CPU에서 단독 모델과 사람 하이브리드(두 모델)의 처리 시간을 비교한다.

기존 benchmark_openvino.py와 같은 측정 규칙을 따른다: 고정 실사 150장, 회차마다
워밍업 15장, 3회 반복, conf/IoU/입력 640·rect=False, 전처리·추론·NMS·결과 결합 포함,
파일 읽기·모델 컴파일·워밍업·카메라·ROS·거리·추적·화면 제외. 회차마다 실행 순서를
바꿔 발열/캐시 편향을 줄인다. CPU 코어·스레드 제한은 추가하지 않는다.

다른 학습/추론이 CPU를 쓰는 중에는 숫자가 왜곡되므로 측정 직전 다른 python
프로세스 유무를 기록한다. 모델·데이터는 읽기만 하고 새 결과 파일에만 쓴다.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_person_fusion import FUSION_INPUT_CONF, weighted_boxes_fusion  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def load_int8(path, expected_classes):
    """CPU 실행과 실제 INT8 레이어를 확인한 뒤 Ultralytics 모델을 돌려준다."""
    import openvino as ov
    from ultralytics import YOLO
    model = YOLO(str(path), task='detect')
    if len(model.names) != expected_classes:
        raise ValueError(f'클래스 수가 다릅니다: {path}')
    model.predict(np.zeros((480, 640, 3), np.uint8), imgsz=640, device='intel:cpu', conf=.25, iou=.7,
                  max_det=300, rect=False, verbose=False)
    compiled = model.predictor.model.ov_compiled_model
    devices = [str(d) for d in compiled.get_property('EXECUTION_DEVICES')]
    if devices != ['CPU']:
        raise RuntimeError(f'CPU 실행이 아닙니다: {devices}')
    integer = 0
    for op in compiled.get_runtime_model().get_ops():
        info = op.get_rt_info()
        if 'runtimePrecision' in info and str(info['runtimePrecision'].value).lower() in ('i8', 'u8'):
            layer = str(info['layerType'].value).lower() if 'layerType' in info else ''
            if layer not in ('const', 'constant', 'input', 'output', 'reorder'):
                integer += 1
    if not integer:
        raise RuntimeError(f'실제 INT8 실행 레이어가 없습니다: {path}')
    return model, dict(path=str(path), execution_devices=devices, integer_compute_layers=integer,
                       openvino=ov.__version__)


def other_python_processes():
    """측정 오염 여부 기록용. 이 프로세스를 제외한 python 프로세스 수."""
    try:
        import psutil
        # Windows venv의 python.exe는 실제 인터프리터를 자식으로 띄우는 실행기라
        # 부모(실행기) 프로세스도 자기 자신으로 보고 제외한다.
        mine = {os.getpid(), os.getppid()}
        others = [p for p in psutil.process_iter(['name', 'pid'])
                  if p.info['pid'] not in mine and 'python' in (p.info['name'] or '').lower()]
        return sorted({p.info['name'] for p in others}), len(others)
    except ImportError:
        return [], -1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fine', type=Path, default=ROOT/'artifacts/openvino_int8_v1/epoch22_int8_openvino_model')
    parser.add_argument('--coco', type=Path, default=ROOT/'artifacts/openvino_int8_coco_person_v1/yolo11s_coco_int8_openvino_model')
    parser.add_argument('--samples', type=Path, default=ROOT/'reports/openvino_benchmark_v1.json')
    parser.add_argument('--output', type=Path, default=ROOT/'reports/person_hybrid_int8_speed_v1.json')
    parser.add_argument('--conf', type=float, default=.25, help='단독/COCO대체 방식의 운영 임계값')
    parser.add_argument('--wbf', default='1,1,0.55,0.25',
                        help='WBF 가중치(파인,COCO), IoU, 최종 임계값. 두 모델은 최종값/모델수 이상으로 추론')
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--warmup', type=int, default=15)
    parser.add_argument('--allow-busy', action='store_true', help='다른 python 실행 중에도 측정(결과에 표시됨)')
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f'기존 결과를 덮어쓰지 않습니다: {args.output}')
    names, busy = other_python_processes()
    if busy > 0 and not args.allow_busy:
        raise RuntimeError(f'다른 python 프로세스 {busy}개 실행 중: 측정이 왜곡됩니다. 종료 후 다시 실행하세요.')
    wf, wc, wbf_iou, wbf_conf = (float(v) for v in args.wbf.split(','))
    spec = json.loads(args.samples.read_text(encoding='utf-8'))
    paths = [row['image'] for row in spec['models']['pt_cpu']['results']][:150]
    images = [cv2.imread(p) for p in paths]
    if len(images) != 150 or any(image is None for image in images):
        raise FileNotFoundError('고정 150장 목록을 읽지 못했습니다.')
    fine, fine_info = load_int8(args.fine, 5)
    coco, coco_info = load_int8(args.coco, 80)
    fine_person = [k for k, v in fine.names.items() if v == 'person'][0]
    coco_person = [k for k, v in coco.names.items() if v == 'person'][0]
    common = dict(imgsz=640, iou=.7, max_det=300, rect=False, device='intel:cpu', verbose=False)
    # 정확도 평가(compare_person_fusion)와 같은 원점수 하한으로 두 모델을 실행한다.
    raw_fine = raw_coco = FUSION_INPUT_CONF

    def single(image):
        return fine.predict(image, conf=args.conf, **common)[0].boxes.data.numpy()

    def hybrid_coco(image):
        a = fine.predict(image, conf=args.conf, **common)[0].boxes.data.numpy()
        b = coco.predict(image, conf=args.conf, classes=[coco_person], **common)[0].boxes.data.numpy()
        b[:, 5] = fine_person
        return np.vstack([a[a[:, 5] != fine_person], b])

    def hybrid_wbf(image):
        a = fine.predict(image, conf=raw_fine, **common)[0].boxes.data.numpy()
        b = coco.predict(image, conf=raw_coco, classes=[coco_person], **common)[0].boxes.data.numpy()
        others = a[(a[:, 5] != fine_person) & (a[:, 4] >= args.conf)]
        people = weighted_boxes_fusion([a[a[:, 5] == fine_person][:, :5], b[:, :5]], [wf, wc], wbf_iou)
        people = people[people[:, 4] >= wbf_conf]
        people = np.hstack([people, np.full((len(people), 1), fine_person, dtype=np.float32)])
        return np.vstack([others, people])

    functions = dict(int8_single=single, int8_hybrid_coco=hybrid_coco, int8_hybrid_wbf=hybrid_wbf)
    times = {k: [] for k in functions}
    order = list(functions)
    for repeat in range(args.repeats):
        sequence = order if repeat % 2 == 0 else order[::-1]
        for name in sequence:
            for image in images[:args.warmup]:
                functions[name](image)
            for image in images:
                start = time.perf_counter()
                functions[name](image)
                times[name].append((time.perf_counter()-start)*1000)
            print(f'SPEED {name} round {repeat+1}/{args.repeats}', flush=True)
    report = dict(scope='standalone detection speed on dev PC CPU; NOT IPC/ROS/camera pipeline FPS',
                  platform=platform.platform(), processor=platform.processor(), logical_cpus=os.cpu_count(),
                  other_python_processes=busy, other_python_names=names, settings=dict(conf=args.conf,
                  wbf=dict(weights=[wf, wc], iou=wbf_iou, final_conf=wbf_conf, raw_conf_fine=raw_fine,
                  raw_conf_coco=raw_coco), repeats=args.repeats, warmup=args.warmup, images=paths, **common),
                  models=dict(fine=fine_info, coco=coco_info),
                  speed={k: dict(mean_ms=float(np.mean(v)), median_ms=float(np.median(v)),
                                 p95_ms=float(np.percentile(v, 95)), fps=1000/float(np.mean(v)),
                                 measurements=len(v), ms=v) for k, v in times.items()})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    for k, v in report['speed'].items():
        print(f'{k}: {v["mean_ms"]:.2f}ms / P95 {v["p95_ms"]:.2f}ms / {v["fps"]:.2f}FPS', flush=True)


if __name__ == '__main__':
    main()
