"""Validation에서 사람 박스 결합 방식(단독/COCO 대체/NMS 합집합/WBF)을 비교한다.

기존 person_hybrid_v1은 파인튜닝 모델의 사람을 버리고 COCO 사람만 썼다. 여기서는
두 모델의 사람 박스를 함께 쓰는 방식(NMS 합집합, Weighted Boxes Fusion)을 추가해
같은 조건에서 비교한다. 사람 외 4종은 항상 파인튜닝 모델 결과 그대로다.

선택은 모델 선택 때와 같은 세 실사 Validation(AI-Hub/Addverb/LOCO)으로만 한다.
Test는 열지 않는다. 학습/가중치 변경/INT8 변환은 하지 않으며 새 output 폴더에만 쓴다.

두 단계로 나뉜다.
- predict: 두 PT를 CPU에서 conf0.001로 한 번만 실행해 원시 박스를 jsonl로 저장한다.
  중단되면 완료된 도메인은 건너뛴다.
- evaluate: 저장된 박스만으로 결합 방식별 AP50과 임계값별 TP/FP/FN을 계산한다.
  모델을 다시 실행하지 않으므로 결합 방식을 늘려도 추론 비용이 들지 않는다.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import cv2
import numpy as np
import torch
import torchvision
import yaml
from ultralytics.utils.metrics import DetMetrics

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_person_hybrid import PersonHybridDetector, digest, load_truth, match, resolve, save  # noqa: E402

# 모델 선택(fair_validation)에 실제로 쓴 Validation과 같은 YAML의 val 목록이다.
VALIDATION = dict(
    aihub='data/processed/final_five_coco_synthetic_mixed_v1/data.yaml',
    addverb='data/processed/final_five_no_pallet/addverb_validation/data.yaml',
    loco='data/processed/final_five_class/loco_grouped_split_v3/data.yaml',
)
EXPECTED_IMAGES = dict(aihub=201, addverb=2069, loco=458)
# Test 확인용(--split test). Validation에서 고른 설정을 한 번 확인할 때만 쓰며,
# Test 결과로 설정을 다시 고르지 않는다. 경로는 기존 person_hybrid_v1과 같은 고정 Test.
TEST = dict(
    aihub='data/processed/final_five_coco_synthetic_mixed_v1/data.yaml',
    addverb='data/processed/final_five_no_pallet/addverb/data.yaml',
    loco='data/processed/final_five_class/loco_grouped_split_v3/data.yaml',
)
TEST_IMAGES = dict(aihub=195, addverb=1992, loco=429)
SPLIT = dict(name='val', sources=VALIDATION, expected=EXPECTED_IMAGES)
FINE_WEIGHT = 'runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt'
COCO_WEIGHT = 'weights/pretrained/yolo11s.pt'
MODEL_CONFIG = dict(imgsz=640, rect=False, nms_iou=0.7)
AP_CONF = 0.001
REFERENCE_CONF = 0.25  # 현재 배포 프로그램의 임계값
THRESHOLDS = [round(0.05 + 0.025*i, 3) for i in range(19)]  # 0.05 ~ 0.50
WBF_SETTINGS = [(wf, wc, iou) for wf, wc in ((1, 1), (1, 2), (2, 1)) for iou in (0.55, 0.7)]
# 결합(NMS 합집합/WBF)에 넣는 원점수 하한. WBF는 낮은 점수 박스도 묶음 평균에 넣으므로
# 실제 실행에서 모델을 몇 점부터 출력시키는지가 결과를 바꾼다. 배포 실행과 같은 값을 쓴다.
FUSION_INPUT_CONF = 0.05


def validation_images(domain):
    """YAML의 val(또는 test) 목록을 실제 파일로 확인한다. 개수가 기록과 다르면 중단한다."""
    source = resolve(SPLIT['sources'][domain])
    spec = yaml.safe_load(source.read_text(encoding='utf-8'))
    listing = Path(spec[SPLIT['name']])
    if not listing.is_absolute():
        listing = Path(spec['path'])/listing
    images = [Path(line.strip()) for line in listing.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    if len(images) != SPLIT['expected'][domain] or len(set(images)) != len(images):
        raise ValueError(f'{SPLIT["name"]} 이미지 수/중복 불일치: {domain} {len(images)}')
    missing = [p for p in images if not p.is_file()]
    if missing:
        raise FileNotFoundError(missing[0])
    return images, dict(yaml=str(source), yaml_sha256=digest(source), val_list=str(listing),
                        val_list_sha256=digest(listing), images=len(images))


FINE_INT8 = 'artifacts/openvino_int8_v1/epoch22_int8_openvino_model'
COCO_INT8 = 'artifacts/openvino_int8_coco_person_v1/yolo11s_coco_int8_openvino_model'


class Int8Detector:
    """배포 형태(OpenVINO INT8, CPU)로 두 모델을 실행한다. PT 경로와 같은 입력/NMS 설정."""
    def __init__(self):
        from benchmark_person_hybrid_int8 import load_int8
        self.fine, self.fine_info = load_int8(resolve(FINE_INT8), 5)
        self.coco, self.coco_info = load_int8(resolve(COCO_INT8), 80)
        self.names = self.fine.names
        self.fine_person = [k for k, v in self.names.items() if v == 'person'][0]
        self.coco_person = [k for k, v in self.coco.names.items() if v == 'person'][0]

    def options(self, conf):
        return dict(device='intel:cpu', imgsz=MODEL_CONFIG['imgsz'], rect=MODEL_CONFIG['rect'], conf=conf,
                    iou=MODEL_CONFIG['nms_iou'], max_det=300, augment=False, verbose=False, save=False)

    def predict_fine(self, image, _device, conf):
        return self.fine.predict(image, **self.options(conf))[0]

    def predict_coco(self, image, _device, conf):
        return self.coco.predict(image, classes=[self.coco_person], **self.options(conf))[0]


def predict(output, domains, backend='pt'):
    """두 모델을 CPU에서 한 번씩 실행해 원시 박스를 저장한다. GPU는 쓰지 않는다."""
    if backend == 'int8':
        detector = Int8Detector()
    else:
        detector = PersonHybridDetector(resolve(FINE_WEIGHT), resolve(COCO_WEIGHT), MODEL_CONFIG)
    provenance = {}
    for domain in domains:
        images, provenance[domain] = validation_images(domain)
        target = output/f'raw_{domain}.jsonl'
        if target.exists() and sum(1 for _ in target.open(encoding='utf-8')) == len(images):
            print(f'SKIP {domain}: 이미 완료', flush=True)
            continue
        partial = target.with_suffix('.partial')
        with partial.open('w', encoding='utf-8') as stream:
            for index, path in enumerate(images, 1):
                image = cv2.imread(str(path))
                if image is None:
                    raise FileNotFoundError(path)
                fine = detector.predict_fine(image, 'cpu', AP_CONF).boxes.data.cpu().numpy()
                coco = detector.predict_coco(image, 'cpu', AP_CONF).boxes.data.cpu().numpy()
                truth = load_truth(path, image.shape[1], image.shape[0], detector.fine_person, detector.names)
                stream.write(json.dumps(dict(image=str(path), width=image.shape[1], height=image.shape[0],
                    truth=truth.tolist(), fine=fine.tolist(), coco_person=coco[:, :5].tolist()),
                    ensure_ascii=False)+'\n')
                if index % 100 == 0 or index == len(images):
                    print(f'PREDICT {domain} {index}/{len(images)}', flush=True)
        partial.replace(target)
    fine_model = resolve(FINE_INT8 if backend == 'int8' else FINE_WEIGHT)
    coco_model = resolve(COCO_INT8 if backend == 'int8' else COCO_WEIGHT)
    model_hash = lambda p: digest(next(p.glob('*.bin'))) if p.is_dir() else digest(p)
    save(output/'provenance.json', dict(split=SPLIT['name'], backend=backend, validation=provenance,
        fine_weight=str(fine_model), fine_sha256=model_hash(fine_model), coco_weight=str(coco_model),
        coco_sha256=model_hash(coco_model), int8_check=None if backend != 'int8' else
        dict(fine=detector.fine_info, coco=detector.coco_info), fine_person=detector.fine_person,
        coco_person=detector.coco_person, model_config=MODEL_CONFIG, ap_conf=AP_CONF, device='cpu',
        torch=torch.__version__, torch_threads=torch.get_num_threads(), created_utc=datetime.now(timezone.utc).isoformat()))


def box_iou_one(box, boxes):
    low = np.maximum(box[:2], boxes[:, :2])
    high = np.minimum(box[2:4], boxes[:, 2:4])
    overlap = np.clip(high-low, 0, None).prod(1)
    area = lambda b: np.clip(b[..., 2]-b[..., 0], 0, None)*np.clip(b[..., 3]-b[..., 1], 0, None)
    return overlap/np.maximum(area(box)+area(boxes)-overlap, 1e-9)


def weighted_boxes_fusion(lists, weights, iou_thr):
    """Weighted Boxes Fusion(Solovyev et al., ensemble_boxes 'avg')을 그대로 구현한다.

    점수에 모델 가중치를 곱해 높은 순으로 처리하고, 현재 합쳐진 박스와 IoU가
    iou_thr보다 크면 같은 물체로 묶는다. 좌표는 점수 가중 평균, 점수는 묶음 평균에
    min(모델 수, 묶음 박스 수)/가중치 합을 곱한다. 그래서 한 모델만 낸 박스는 점수가
    낮아지고 두 모델이 모두 낸 박스는 유지된다.
    """
    entries = [(score*w, w, box) for boxes, w in zip(lists, weights) for *box, score in boxes]
    if not entries:
        return np.zeros((0, 5), dtype=np.float32)
    entries.sort(key=lambda e: -e[0])
    clusters, fused = [], np.zeros((0, 5))
    for score, _, box in entries:
        box = np.asarray(box, dtype=float)
        index = -1
        if len(fused):
            ious = box_iou_one(box, fused)
            best = int(np.argmax(ious))
            if ious[best] > iou_thr:
                index = best
        if index < 0:
            clusters.append([(score, box)])
            fused = np.vstack([fused, [*box, score]])
        else:
            clusters[index].append((score, box))
            scores = np.array([s for s, _ in clusters[index]])
            coords = np.array([b for _, b in clusters[index]])
            fused[index, :4] = (scores[:, None]*coords).sum(0)/scores.sum()
            fused[index, 4] = scores.mean()
    counts = np.array([len(c) for c in clusters])
    fused[:, 4] = fused[:, 4]*np.minimum(len(weights), counts)/float(sum(weights))
    return fused.astype(np.float32)


def nms_union(fine, coco, iou):
    both = np.vstack([fine, coco]) if len(fine) or len(coco) else np.zeros((0, 5), dtype=np.float32)
    if not len(both):
        return both
    keep = torchvision.ops.nms(torch.as_tensor(both[:, :4]), torch.as_tensor(both[:, 4]), iou).numpy()
    return both[keep]


def variants(row, person_id):
    fine = np.asarray(row['fine'], dtype=np.float32).reshape(-1, 6)
    fine = fine[fine[:, 5] == person_id][:, :5]
    coco = np.asarray(row['coco_person'], dtype=np.float32).reshape(-1, 5)
    result = dict(single=fine, coco_only=coco)
    fine_in, coco_in = fine[fine[:, 4] >= FUSION_INPUT_CONF], coco[coco[:, 4] >= FUSION_INPUT_CONF]
    result['nms_union'] = nms_union(fine_in, coco_in, MODEL_CONFIG['nms_iou'])
    for wf, wc, iou in WBF_SETTINGS:
        result[f'wbf_f{wf}c{wc}_iou{iou}'] = weighted_boxes_fusion([fine_in, coco_in], [wf, wc], iou)
    return result


class SweepMeter:
    """공식 AP 누적과 임계값별 재매칭 TP/FP/FN을 함께 계산한다."""
    def __init__(self):
        self.metrics = DetMetrics(names={0: 'person'})
        self.counts = {t: [0, 0, 0] for t in THRESHOLDS}

    def update(self, boxes, truth, image):
        boxes = boxes[np.argsort(-boxes[:, 4])] if len(boxes) else boxes
        self.metrics.update_stats(dict(tp=match(boxes, truth), conf=boxes[:, 4] if len(boxes) else np.zeros(0),
            pred_cls=np.zeros(len(boxes)), target_cls=np.zeros(len(truth)),
            target_img=np.zeros(int(len(truth) > 0)), im_name=str(image)))
        for t in THRESHOLDS:
            # 낮은 점수 박스가 GT를 선점하지 않도록 임계값으로 자른 뒤 다시 매칭한다.
            accepted = boxes[boxes[:, 4] >= t] if len(boxes) else boxes
            correct = int(match(accepted, truth)[:, 0].sum()) if len(accepted) and len(truth) else 0
            self.counts[t][0] += correct
            self.counts[t][1] += len(accepted)-correct
            self.counts[t][2] += len(truth)-correct

    def result(self):
        self.metrics.process()
        sweep = {}
        for t, (tp, fp, fn) in self.counts.items():
            sweep[t] = dict(tp=tp, fp=fp, fn=fn, precision=tp/max(tp+fp, 1), recall=tp/max(tp+fn, 1))
        return dict(ap50=float(self.metrics.box.map50), ap50_95=float(self.metrics.box.map), sweep=sweep)


def evaluate(output, domains):
    provenance = json.loads((output/'provenance.json').read_text(encoding='utf-8'))
    person_id = provenance['fine_person']
    results = {}
    for domain in domains:
        meters = {}
        with (output/f'raw_{domain}.jsonl').open(encoding='utf-8') as stream:
            for line in stream:
                row = json.loads(line)
                truth = np.asarray(row['truth'], dtype=np.float32).reshape(-1, 4)
                for name, boxes in variants(row, person_id).items():
                    meters.setdefault(name, SweepMeter()).update(boxes, truth, row['image'])
        results[domain] = {name: meter.result() for name, meter in meters.items()}
        print(f'EVALUATED {domain}', flush=True)
    return results


def mean_point(results, domains, name, t):
    p = [results[d][name]['sweep'][t]['precision'] for d in domains]
    r = [results[d][name]['sweep'][t]['recall'] for d in domains]
    return float(np.mean(p)), float(np.mean(r))


def summarize(output, results, domains):
    """세 도메인 동일 가중 평균으로 비교한다(모델 선택 규칙과 같은 가중)."""
    names = list(results[domains[0]])
    ref_p, ref_r = mean_point(results, domains, 'single', REFERENCE_CONF)
    summary = dict(reference=dict(variant='single', conf=REFERENCE_CONF, mean_precision=ref_p, mean_recall=ref_r),
                   variants={})
    for name in names:
        ap = {d: results[d][name]['ap50'] for d in domains}
        points = {t: mean_point(results, domains, name, t) for t in THRESHOLDS}
        # 같은 정밀도를 유지하면서(현재 single@0.25 이상) 재현율이 가장 높은 단일 임계값.
        feasible = [t for t, (p, _) in points.items() if p >= ref_p]
        same_p = max(feasible, key=lambda t: points[t][1]) if feasible else None
        best_f1 = max(points, key=lambda t: 2*points[t][0]*points[t][1]/max(points[t][0]+points[t][1], 1e-9))
        summary['variants'][name] = dict(ap50=ap, mean_ap50=float(np.mean(list(ap.values()))),
            at_same_precision=None if same_p is None else dict(conf=same_p, mean_precision=points[same_p][0],
                mean_recall=points[same_p][1], per_domain={d: results[d][name]['sweep'][same_p] for d in domains}),
            best_f1=dict(conf=best_f1, mean_precision=points[best_f1][0], mean_recall=points[best_f1][1],
                per_domain={d: results[d][name]['sweep'][best_f1] for d in domains}))
    save(output/'summary.json', dict(results=results, summary=summary))
    rows = [dict(domain=d, variant=n, conf=t, **results[d][n]['sweep'][t]) for d in domains for n in names for t in THRESHOLDS]
    with (output/'sweep.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    title = ('사람 박스 결합 방식 비교 (Validation 전용, Test 미사용)' if SPLIT['name'] == 'val' else
             '사람 박스 결합 방식 고정 Test 확인 (설정은 Validation에서 선택, Test로 재선택하지 않음)')
    lines = [title, '',
             f'{SPLIT["name"]}: ' + ', '.join(f'{d} {SPLIT["expected"][d]}장' for d in domains),
             '모델: 파인튜닝 YOLO11s epoch22(5종) + COCO YOLO11s(person만). '
             + ('OpenVINO INT8' if json.loads((output/'provenance.json').read_text(encoding='utf-8')).get('backend') == 'int8'
                else 'PT FP32') + ', CPU, 640, rect=False.',
             '사람 외 4종은 모든 방식에서 파인튜닝 모델 결과 그대로. 평균은 세 도메인 동일 가중.',
             f'기준: single(현재 배포) conf {REFERENCE_CONF} → 평균 P {ref_p:.4f} / R {ref_r:.4f}', '',
             '방식 | AP50 aihub/addverb/loco (평균) | 같은 정밀도 유지 시 conf / 평균P / 평균R']
    for name, v in sorted(summary['variants'].items(), key=lambda kv: -kv[1]['mean_ap50']):
        ap = ' / '.join(f'{v["ap50"][d]:.4f}' for d in domains)
        same = v['at_same_precision']
        same_text = '기준 정밀도 달성 불가' if same is None else f'{same["conf"]:.3f} / {same["mean_precision"]:.4f} / {same["mean_recall"]:.4f}'
        lines.append(f'{name} | {ap} ({v["mean_ap50"]:.4f}) | {same_text}')
    lines += ['', '해석 주의:',
              '- WBF는 한 모델만 낸 박스의 점수를 낮추므로 고정 conf0.25 비교는 불공정. 임계값을 함께 골라야 함.',
              f'- NMS 합집합/WBF에는 원점수 {FUSION_INPUT_CONF} 이상 박스만 입력(실제 실행과 동일). 그래서 이 방식들의 AP50은 낮은 점수 꼬리가 잘린 값.',
              '- "같은 정밀도 유지"는 평균 정밀도가 현재 기준 이상인 임계값 중 평균 재현율 최대 지점.',
              '- 이 선택은 Validation 기준. 최종 채택은 Test 1회 확인과 Gemini 실영상 확인 후 결정.',
              '- 정확도 비교이며 속도는 별도 INT8 측정에서 다룸.']
    (output/'결과.txt').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print('\n'.join(lines), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['predict', 'evaluate', 'all'])
    parser.add_argument('--output', default='reports/person_fusion_v1')
    parser.add_argument('--split', choices=['val', 'test'], default='val')
    parser.add_argument('--backend', choices=['pt', 'int8'], default='pt')
    args = parser.parse_args()
    if args.split == 'test':
        SPLIT.update(name='test', sources=TEST, expected=TEST_IMAGES)
        if resolve(args.output) == resolve('reports/person_fusion_v1'):
            raise ValueError('Validation 결과 폴더에 Test를 쓰지 않습니다. 다른 --output을 지정하세요.')
    output = resolve(args.output)
    output.mkdir(parents=True, exist_ok=True)
    domains = list(VALIDATION)
    hashes = {p: digest(resolve(p)) for p in (FINE_WEIGHT, COCO_WEIGHT)}
    if args.stage in ('predict', 'all'):
        predict(output, domains, args.backend)
    if args.stage in ('evaluate', 'all'):
        summarize(output, evaluate(output, domains), domains)
    if hashes != {p: digest(resolve(p)) for p in (FINE_WEIGHT, COCO_WEIGHT)}:
        raise RuntimeError('원본 모델 파일이 변경됐습니다.')


if __name__ == '__main__':
    main()
