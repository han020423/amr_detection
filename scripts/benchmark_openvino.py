"""동일 실사 이미지에서 PT/IR의 전후처리 포함 속도와 탐지 출력 차이를 비교한다.

파일 읽기·초기 컴파일·워밍업은 속도에서 제외한다. ROS/카메라/Depth/추적은 포함하지
않으므로 IPC 전체 FPS로 해석하지 않는다. 정답과 비교하는 mAP 평가가 아니라
원본 PT와 변환본의 회귀 검사이며, 원시 결과도 보관해 임계값 주변 차이를 확인한다.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time
import cv2
import numpy as np
import torch


def iou_matrix(a, b):
    """원본 영상 좌표의 박스 IoU를 계산한다. 클래스 일치는 호출 측에서 검사한다."""
    if not len(a) or not len(b):
        return np.zeros((len(a), len(b)))
    low = np.maximum(a[:, None, :2], b[None, :, :2])
    high = np.minimum(a[:, None, 2:4], b[None, :, 2:4])
    overlap = np.maximum(high - low, 0).prod(2)
    aa = (a[:, 2:4] - a[:, :2]).clip(0).prod(1)
    bb = (b[:, 2:4] - b[:, :2]).clip(0).prod(1)
    return overlap / np.maximum(aa[:, None] + bb[None, :] - overlap, 1e-9)


def compare(reference, candidate):
    """동일 클래스 중 IoU가 높은 박스를 일대일 대응한다. 미대응도 숨기지 않는다."""
    a = np.array(reference, dtype=float).reshape(-1, 6)
    b = np.array(candidate, dtype=float).reshape(-1, 6)
    scores = iou_matrix(a, b)
    if scores.size:
        scores *= (a[:, None, 5] == b[None, :, 5])
    pairs = []
    used_a, used_b = set(), set()
    while scores.size and scores.max() >= .9:
        i, j = np.unravel_index(np.argmax(scores), scores.shape)
        pairs.append(dict(iou=float(scores[i, j]), box_delta_px=float(np.abs(a[i, :4] - b[j, :4]).max()),
                          confidence_delta=float(abs(a[i, 4] - b[j, 4]))))
        used_a.add(int(i)); used_b.add(int(j))
        scores[i, :] = -1; scores[:, j] = -1
    return dict(reference_count=len(a), candidate_count=len(b), pairs=pairs,
                missing=[a[i].tolist() for i in range(len(a)) if i not in used_a],
                extra=[b[j].tolist() for j in range(len(b)) if j not in used_b])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--models', type=Path, required=True)
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--ros-source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--include-gpu', action='store_true')
    parser.add_argument('--gpu-f32-only', action='store_true', help='기존 결과를 보존하고 FP32 GPU 한 항목만 추가')
    parser.add_argument('--int8-model', type=Path, help='별도 INT8 모델을 CPU/GPU에서 기존 모델과 재비교')
    parser.add_argument('--cpu-int8-only', action='store_true', help='PT CPU와 INT8 CPU 두 경로만 같은 조건으로 측정')
    parser.add_argument('--pt-only', action='store_true', help='변환 없이 원본 PT의 CPU 속도만 측정')
    parser.add_argument('--limit', type=int, default=150)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--warmup', type=int, default=15)
    args = parser.parse_args()
    if args.pt_only and (args.int8_model or args.cpu_int8_only or args.include_gpu or args.gpu_f32_only):
        parser.error('--pt-only는 다른 변환 모델 비교 옵션과 혼용하지 마세요.')
    if args.cpu_int8_only and (not args.int8_model or args.include_gpu or args.gpu_f32_only):
        parser.error('--cpu-int8-only는 --int8-model과 함께 쓰고 GPU 비교 옵션과 혼용하지 마세요.')
    sys.path.insert(0, str(args.ros_source))
    from amr_vision.inference import load_detector
    samples = json.loads(args.samples.read_text(encoding='utf-8'))
    if isinstance(samples, dict):
        # 앞선 벤치마크에 기록된 목록 자체를 재사용해 이미지 교체를 방지한다.
        samples = [row['image'] for row in samples['models']['pt_cpu']['results']]
    # 기존 세 도메인 50장씩의 고정 목록 순서를 사용한다. 데이터는 수정하지 않는다.
    samples = samples[:args.limit]
    images = [cv2.imread(path) for path in samples]
    if any(image is None for image in images):
        raise FileNotFoundError('실제 샘플 이미지를 읽지 못했습니다.')
    common = dict(imgsz=640, conf=.25, iou=.7, max_det=300, rect=False,
                  quantize=32, augment=False, verbose=False)
    report = dict(scope='conversion regression and standalone detection speed; NOT IPC camera ROS tracking FPS or mAP',
                  platform=platform.platform(), processor=platform.processor(),
                  torch=torch.__version__, logical_cpus=os.cpu_count(), torch_threads=torch.get_num_threads(),
                  opencv_threads=cv2.getNumThreads(), settings=common, count=len(images),
                  repeats=args.repeats, warmup=args.warmup,
                  source_sha256=hashlib.sha256(args.source.read_bytes()).hexdigest(), models={})
    variants = [('pt_cpu', args.source, 'pt', 'cpu'),
                ('ov_fp32_cpu', args.models/'epoch22_fp32_openvino_model', 'openvino', 'intel:cpu'),
                ('ov_fp16_cpu', args.models/'epoch22_fp16_openvino_model', 'openvino', 'intel:cpu')]
    if args.include_gpu:
        variants.append(('ov_fp16_gpu', args.models/'epoch22_fp16_openvino_model', 'openvino', 'intel:gpu.0'))
    if args.int8_model:
        # INT8 비교에서는 FP16 CPU 대신 INT8 CPU, Intel GPU도 같은 회차에 측정한다.
        variants = [v for v in variants if v[0] != 'ov_fp16_cpu']
        variants.append(('ov_int8_cpu', args.int8_model, 'openvino', 'intel:cpu'))
        if args.include_gpu:
            variants.append(('ov_int8_gpu', args.int8_model, 'openvino', 'intel:gpu.0'))
    if args.cpu_int8_only:
        variants = [variant for variant in variants if variant[0] in ('pt_cpu', 'ov_int8_cpu')]
    if args.pt_only:
        # IR 경로를 열거나 export/quantize를 호출하지 않는다. PT 비교에 기존의
        # 동일 이미지·워밍업·전후처리 측정 절차만 재사용한다.
        variants = [('pt_cpu', args.source, 'pt', 'cpu')]
        report['scope'] = 'PT-only standalone CPU speed; no export or quantization; NOT IPC/ROS pipeline FPS'
    reference = None
    if args.gpu_f32_only:
        report = json.loads(args.output.read_text(encoding='utf-8'))
        reference = [row['boxes'] for row in report['models']['pt_cpu']['results']]
        if samples != [row['image'] for row in report['models']['pt_cpu']['results']]:
            raise ValueError('기존 비교와 이미지 목록이 다릅니다.')
        variants = [('ov_fp32_gpu', args.models/'epoch22_fp32_openvino_model', 'openvino', 'intel:gpu.0')]
    for name, path, backend, device in variants:
        print(f'START {name}', flush=True)
        start = time.perf_counter()
        model, resolved, details = load_detector(path, backend, device, .25,
                                               'f32' if name=='ov_fp32_gpu' else 'auto')
        setup_s = time.perf_counter() - start
        results, durations = [], []
        for r in range(args.repeats):
            for image in images[:args.warmup]:
                model.predict(image, device=resolved, **common)
            for index, image in enumerate(images):
                start = time.perf_counter()
                result = model.predict(image, device=resolved, **common)[0]
                durations.append((time.perf_counter() - start)*1000)
                if r == 0:
                    results.append(result.boxes.cpu().data.tolist())
            print(f'  round {r+1}/{args.repeats}', flush=True)
        metrics = dict(**details, setup_s=setup_s, mean_ms=float(np.mean(durations)),
                       median_ms=float(np.median(durations)), p95_ms=float(np.percentile(durations,95)),
                       fps=1000/float(np.mean(durations)), ms=durations,
                       detections=sum(map(len, results)))
        if reference is None:
            reference = results
        else:
            differences = [compare(a,b) for a,b in zip(reference, results)]
            pairs = [pair for comparison in differences for pair in comparison['pairs']]
            metrics['regression'] = dict(matched=len(pairs),
                missing=sum(len(d['missing']) for d in differences),
                extra=sum(len(d['extra']) for d in differences),
                min_matched_iou=min((p['iou'] for p in pairs), default=None),
                max_box_delta_px=max((p['box_delta_px'] for p in pairs), default=None),
                max_confidence_delta=max((p['confidence_delta'] for p in pairs), default=None),
                changed_images=[dict(image=samples[i], **d) for i,d in enumerate(differences)
                                if d['missing'] or d['extra']])
        metrics['results'] = [dict(image=p, boxes=b) for p,b in zip(samples, results)]
        report['models'][name] = metrics
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({k:v for k,v in metrics.items() if k not in ('results','ms','regression','integer_compute_layers')}, ensure_ascii=False), flush=True)
        del model


if __name__ == '__main__':
    main()
