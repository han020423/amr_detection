"""파인튜닝11s 단독과 'COCO11s 사람 + 파인튜닝11s 나머지'를 비교한다.

가중치를 수정하거나 학습하지 않는다. 모델별 names에서 person ID를 찾고,
COCO의 사람만 기존 5클래스 좌표계로 옮긴다. 다른 COCO 클래스는 사용하지
않는다. 원본 PT/데이터/IPC 전달본은 읽기만 하며 새 보고서에만 기록한다.

정확도는 사람 없는 이미지까지 포함한 기존 세 Test 전체를 사용한다. AP는
conf0.001 예측과 Ultralytics의 IoU 매칭/AP 계산으로 구하고, 운영 P/R은
conf0.25로 먼저 필터한 뒤 다시 매칭한다. 두 지표를 혼동하지 않는다.
속도는 CPU에서 두 모델을 실제로 실행한 전처리/NMS/결과 통합 포함 시간이며,
영상 읽기·모델 로딩·워밍업·ROS·거리·추적·화면은 제외한다. INT8은 만들지 않는다.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import gc
import hashlib
import json
import os
from pathlib import Path
import platform
import time
from types import SimpleNamespace

import cv2
import numpy as np
import torch
import yaml
from ultralytics import YOLO
from ultralytics.engine.results import Results
from ultralytics.engine.validator import BaseValidator
from ultralytics.utils.metrics import DetMetrics, box_iou

ROOT = Path(__file__).resolve().parents[1]


def resolve(path):
    path = Path(path)
    return path if path.is_absolute() else ROOT/path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def person_id(names):
    """COCO person=0/프로젝트 person=4를 고정하지 않고 실제 names에서 찾는다."""
    names = dict(enumerate(names)) if isinstance(names, list) else names
    found = [int(key) for key, value in names.items() if value == 'person']
    if len(found) != 1:
        raise ValueError('names에 person이 정확히 하나 있어야 합니다.')
    return found[0]


def merge_boxes(fine, coco, fine_person, coco_person):
    """두 모델의 역할을 배타적으로 정해 사람 중복과 클래스 ID 충돌을 막는다.

파인튜닝 person을 제거하고 COCO person을 채택한다. 나머지 4종의 좌표/점수는
그대로 보존한다. 사람과 지게차는 겹칠 수 있어 전역 class-agnostic NMS로
서로 지우지 않는다. 모델마다 NMS/max_det300을 적용한 뒤 합치며, 점수가 서로
보정되지 않은 모델끼리 전역 top300을 잘라 한쪽 객체가 없어지게 하지 않는다.
"""
    other = fine[fine[:, 5] != fine_person]
    people = coco[coco[:, 5] == coco_person].clone()
    people[:, 5] = fine_person
    return torch.cat((other, people), dim=0)


class PersonHybridDetector:
    """같은 영상에 두 YOLO11s를 실행하고 기존 Results 형식으로 통합한다.

현재 ROS 실행 프로그램에는 자동 설치하지 않는다. 이후 연결할 때는 이 결과
하나를 기존 tracker/거리 계산에 전달하면 된다. 재학습이나 특징층 공유가
아니므로 COCO의 사람 인식 경로와 파인튜닝의 물류 객체 경로가 독립적으로 남는다.
"""
    def __init__(self, fine_weight, coco_weight, config):
        self.fine = YOLO(str(fine_weight))
        self.coco = YOLO(str(coco_weight))
        for model in (self.fine, self.coco):
            if model.task != 'detect' or model.model.yaml.get('scale') != 's':
                raise ValueError('실제 YOLO s 크기의 Detection 모델이 아닙니다.')
        if len(self.fine.names) != 5 or len(self.coco.names) != 80:
            raise ValueError('기존 5클래스/COCO 80클래스 모델이 아닙니다.')
        self.names = self.fine.names
        self.fine_person = person_id(self.names)
        self.coco_person = person_id(self.coco.names)
        self.config = config

    def predict_fine(self, image, device, conf):
        """원래 5클래스 전체를 추론해 기준 모델의 NMS/최대 검출 정책을 보존한다."""
        return self.fine.predict(image, **self.options(device, conf))[0]

    def predict_coco(self, image, device, conf):
        # classes는 출력 필터다. person 하나만 남겨도 전체 신경망 추론은 필요하다.
        return self.coco.predict(image, classes=[self.coco_person], **self.options(device, conf))[0]

    def options(self, device, conf):
        return dict(device=device, imgsz=self.config['imgsz'], rect=self.config['rect'],
                    conf=conf, iou=self.config['nms_iou'], max_det=300, quantize=32,
                    augment=False, agnostic_nms=False, verbose=False, save=False)

    def combine(self, fine, coco):
        boxes = merge_boxes(fine.boxes.data, coco.boxes.data, self.fine_person, self.coco_person)
        return Results(orig_img=fine.orig_img, path=fine.path, names=self.names, boxes=boxes)

    def predict(self, image, device='cpu', conf=.25):
        fine = self.predict_fine(image, device, conf)
        coco = self.predict_coco(image, device, conf)
        return [self.combine(fine, coco)]


def label_path(image):
    parts = list(image.parts)
    indices = [i for i, part in enumerate(parts) if part.lower() == 'images']
    if not indices:
        raise ValueError(f'images/labels 폴더 대응을 찾지 못했습니다: {image}')
    parts[indices[-1]] = 'labels'
    return Path(*parts).with_suffix('.txt')


def load_truth(image, width, height, target_id, names):
    """실제 YOLO txt에서 사람 정답만 원본 영상 좌표로 읽는다. 없는 라벨은 오류다."""
    label = label_path(image)
    rows = []
    for line in label.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) != 5:
            raise ValueError(f'박스 라벨 5개 필드가 아닙니다: {label}')
        cid, x, y, w, h = map(float, fields)
        if cid != int(cid) or int(cid) not in names or not np.isfinite([x,y,w,h]).all():
            raise ValueError(f'정답 클래스/좌표 오류: {label}')
        if not all(0 <= v <= 1 for v in (x,y,w,h)) or w <= 0 or h <= 0:
            raise ValueError(f'정규화 박스 범위 오류: {label}')
        if int(cid) == target_id:
            rows.append([(x-w/2)*width, (y-h/2)*height, (x+w/2)*width, (y+h/2)*height])
    result = np.asarray(rows, dtype=np.float32).reshape(-1,4)
    result[:, [0,2]] = np.clip(result[:, [0,2]], 0, width)
    result[:, [1,3]] = np.clip(result[:, [1,3]], 0, height)
    return result


def match(predictions, truth):
    """공식 DetectionValidator와 같은 IoU 기반 일대일 매칭을 재사용한다."""
    if not len(predictions) or not len(truth):
        return np.zeros((len(predictions),10), dtype=bool)
    matcher = SimpleNamespace(iouv=torch.linspace(.5,.95,10))
    iou = box_iou(torch.as_tensor(truth), torch.as_tensor(predictions[:, :4]))
    return BaseValidator.match_predictions(matcher, torch.zeros(len(predictions)),
        torch.zeros(len(truth)), iou).numpy()


class PersonMeter:
    """공식 AP와 고정 conf의 TP/FP/FN을 별도로 누적한다."""
    def __init__(self, threshold):
        self.metrics = DetMetrics(names={0:'person'})
        self.threshold = threshold
        self.tp = self.fp = self.fn = self.targets = self.positive_images = self.images = 0

    def update(self, predictions, truth, image):
        self.images += 1
        self.targets += len(truth)
        self.positive_images += int(len(truth) > 0)
        self.metrics.update_stats(dict(tp=match(predictions, truth), conf=predictions[:,4],
            pred_cls=np.zeros(len(predictions)), target_cls=np.zeros(len(truth)),
            target_img=np.zeros(int(len(truth)>0)), im_name=str(image)))
        # conf0.001에서 GT와 매칭한 뒤 threshold로 잘라서는 안 된다. 낮은 점수의
        # 더 정확한 박스가 GT를 선점할 수 있으므로 운영 threshold에서 다시 매칭한다.
        accepted = predictions[predictions[:,4] >= self.threshold]
        correct = int(match(accepted, truth)[:,0].sum())
        self.tp += correct
        self.fp += len(accepted)-correct
        self.fn += len(truth)-correct

    def result(self):
        self.metrics.process()
        return dict(ap50=float(self.metrics.box.map50), ap50_95=float(self.metrics.box.map),
            precision_at_conf025=self.tp/max(self.tp+self.fp,1),
            recall_at_conf025=self.tp/max(self.tp+self.fn,1),
            tp=self.tp, fp=self.fp, fn=self.fn, person_annotations=self.targets,
            images=self.images, person_positive_images=self.positive_images,
            person_negative_images=self.images-self.positive_images,
            precision_best_f1=float(self.metrics.box.mp), recall_best_f1=float(self.metrics.box.mr))


def datasets(config, names):
    """폴더명을 추측하지 않고 실제 YAML의 test 목록과 names를 검증한다."""
    result, provenance = {}, {}
    for domain, source in config['datasets'].items():
        source = resolve(source)
        spec = yaml.safe_load(source.read_text(encoding='utf-8'))
        if {int(k):v for k,v in spec['names'].items()} != names:
            raise ValueError(f'데이터셋 클래스 순서 불일치: {source}')
        listing = Path(spec['test'])
        if not listing.is_absolute():
            listing = Path(spec['path'])/listing
        images = [Path(line.strip()) for line in listing.read_text(encoding='utf-8').splitlines() if line.strip()]
        if len(images) != config['expected_images'][domain] or len(set(images)) != len(images):
            raise ValueError(f'Test 이미지 수/중복 불일치: {domain}')
        label_hash = hashlib.sha256()
        for path in images:
            if not path.is_file():
                raise FileNotFoundError(path)
            label_hash.update(str(path).encode('utf-8'))
            label_hash.update(label_path(path).read_bytes())
        result[domain] = images
        provenance[domain] = dict(yaml=str(source), yaml_sha256=digest(source),
            test_list=str(listing), test_list_sha256=digest(listing), labels_sha256=label_hash.hexdigest(), images=len(images))
    return result, provenance


def update_status(output, stage, **details):
    save(output/'status.json', dict(stage=stage, updated_utc=datetime.now(timezone.utc).isoformat(), **details))


def accuracy(detector, config, output, report):
    device = config['accuracy_device']
    if device != 'cpu' and not torch.cuda.is_available():
        raise RuntimeError('요청한 GPU 평가 장치가 없습니다. 자동 CPU 대체는 하지 않습니다.')
    groups, provenance = datasets(config, detector.names)
    report['test_provenance'] = provenance
    report['accuracy'] = {}
    for domain, images in groups.items():
        meters = {name:PersonMeter(config['operating_conf']) for name in ('single','hybrid')}
        update_status(output, 'accuracy', domain=domain, completed_images=0, total_images=len(images))
        with (output/f'{domain}_predictions.jsonl').open('w', encoding='utf-8') as stream:
            for index, path in enumerate(images,1):
                image = cv2.imread(str(path))
                if image is None:
                    raise FileNotFoundError(path)
                fine = detector.predict_fine(image, device, config['ap_conf'])
                coco = detector.predict_coco(image, device, config['ap_conf'])
                merged = detector.combine(fine, coco)
                a = fine.boxes.data.cpu().numpy()
                b = merged.boxes.data.cpu().numpy()
                if not np.array_equal(a[a[:,5]!=detector.fine_person], b[b[:,5]!=detector.fine_person]):
                    raise RuntimeError('사람 외 4종 결과가 변경됐습니다.')
                truth = load_truth(path, image.shape[1], image.shape[0], detector.fine_person, detector.names)
                for name, boxes in (('single',a),('hybrid',b)):
                    meters[name].update(boxes[boxes[:,5]==detector.fine_person], truth, path)
                stream.write(json.dumps(dict(image=str(path), truth=truth.tolist(),
                    fine=a.tolist(), hybrid=b.tolist()), ensure_ascii=False)+'\n')
                if index % 100 == 0 or index == len(images):
                    print(f'ACCURACY {domain} {index}/{len(images)}', flush=True)
                    update_status(output, 'accuracy', domain=domain, completed_images=index, total_images=len(images))
        report['accuracy'][domain] = {name:meter.result() for name,meter in meters.items()}
        save(output/'summary.json',report)
        print(json.dumps(dict(domain=domain, **report['accuracy'][domain])), flush=True)


def speed(detector, config, output, report):
    """모든 CPU 코어/스레드를 원래 설정대로 두고 실제 두 모델 직렬 실행을 측정한다."""
    sample_source = resolve(config['speed_samples'])
    spec = read(sample_source)
    paths = [row['image'] for row in spec['models']['pt_cpu']['results']]
    if len(paths) != config['speed_count']:
        raise ValueError('기준 속도 측정 이미지 수가 다릅니다.')
    images = [cv2.imread(path) for path in paths]
    if any(image is None for image in images):
        raise FileNotFoundError('속도 측정 이미지를 읽지 못했습니다.')
    report['speed_samples'] = dict(source=str(sample_source), sha256=digest(sample_source), images=paths)
    times = {name:[] for name in ('single','hybrid')}
    functions = dict(single=lambda im:detector.predict_fine(im,'cpu',config['operating_conf']),
                     hybrid=lambda im:detector.predict(im,'cpu',config['operating_conf']))
    for repeat in range(config['speed_repeats']):
        # 항상 한쪽만 먼저 돌려 발열/캐시 효과가 편향되는 것을 줄인다.
        order = ('single','hybrid') if repeat%2==0 else ('hybrid','single')
        for name in order:
            update_status(output,'speed',variant=name,round=repeat+1)
            for image in images[:config['speed_warmup']]:
                functions[name](image)
            for image in images:
                start = time.perf_counter()
                functions[name](image)
                times[name].append((time.perf_counter()-start)*1000)
            print(f'SPEED {name} round {repeat+1}/{config["speed_repeats"]}', flush=True)
    report['speed'] = {name:dict(mean_ms=float(np.mean(values)),p95_ms=float(np.percentile(values,95)),
        fps=1000/float(np.mean(values)),measurements=len(values),ms=values) for name,values in times.items()}
    report['cpu'] = dict(platform=platform.platform(), logical_cpus=os.cpu_count(),
        torch_threads=torch.get_num_threads(), opencv_threads=cv2.getNumThreads(), limits_added=False)
    save(output/'summary.json',report)


def write_report(output, report):
    """운영 P/R와 AP를 구분해 TXT/CSV 및 프로젝트 보고서에 완료 사실만 기록한다."""
    rows = []
    lines = ['COCO 사람 + 파인튜닝11s 물류 객체 통합 비교', '',
        'single: 기존 파인튜닝11s 전체 5종. hybrid: 기존11s 사람 제외 + COCO11s person.',
        '동일 Test 전체/640/rect=False/batch1/FP32. 사람 없는 이미지도 포함.',
        'P/R: conf0.25, IoU0.5 일대일 매칭. AP50: conf0.001부터 공식 Ultralytics AP 계산.',
        '이전 다중 클래스 F1최대 지점 P/R 및 batch32/rect 평가와 직접 혼용하지 않음.', '']
    for domain, variants in report.get('accuracy',{}).items():
        for name, values in variants.items():
            rows.append(dict(domain=domain, variant=name, **values))
            lines.append(f'{domain} {name}: P {values["precision_at_conf025"]:.5f} / R {values["recall_at_conf025"]:.5f} / person AP50 {values["ap50"]:.5f}; TP/FP/FN {values["tp"]}/{values["fp"]}/{values["fn"]}')
    if rows:
        with (output/'person_metrics.csv').open('w',encoding='utf-8-sig',newline='') as stream:
            writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
            writer.writeheader(); writer.writerows(rows)
    lines += ['','CPU 단독 속도(개발PC, IPC 전체 FPS 아님):']
    for name, values in report.get('speed',{}).items():
        lines.append(f'{name}: {values["mean_ms"]:.2f}ms / P95 {values["p95_ms"]:.2f}ms / {values["fps"]:.2f}FPS')
    lines += ['','추가 학습/INT8/IPC 전달본 교체 없음. 사람 외4종 예측이 동일한지 모든 Test 이미지에서 검사.',
        '속도는 전처리/두 모델 실제 실행/NMS/통합 포함, 파일읽기/로딩/워밍업/ROS/거리/추적/화면 제외.',
        '기존 Test 반복 사용 및 미라벨/품질 한계는 유지. 해당 고정 Test 밖의 현장 성능을 보장하지 않음.']
    (output/'결과.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    target = ROOT/'reports/project_report.md'
    start,end = '<!-- PERSON_HYBRID_V1_START -->','<!-- PERSON_HYBRID_V1_END -->'
    block = start+'\n## COCO 사람 + 파인튜닝11s 물류 객체 통합 비교\n\n'+'\n'.join('- '+line for line in lines[1:] if line)+'\n'+end
    original = target.read_text(encoding='utf-8')
    if start in original:
        before,rest=original.split(start,1)
        _,after=rest.split(end,1)
        original=before+block+after
    else:
        original=original.rstrip()+'\n\n'+block+'\n'
    target.write_text(original,encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',default='configs/person_hybrid_v1.yaml')
    args=parser.parse_args()
    config=yaml.safe_load(resolve(args.config).read_text(encoding='utf-8'))
    output=resolve(config['output'])
    if (output/'summary.json').exists():
        raise FileExistsError('기존 실험을 덮어쓰지 않습니다. 새 output을 지정하세요.')
    output.mkdir(parents=True,exist_ok=True)
    weights={key:resolve(config[key]) for key in ('fine_weight','coco_weight')}
    hashes={key:digest(path) for key,path in weights.items()}
    if Path(read(resolve(config['baseline_summary']))['selected_weight']).resolve()!=weights['fine_weight'].resolve():
        raise ValueError('기존 기준11s 가중치가 아닙니다.')
    report=dict(config=config,model_sha256=hashes,torch=torch.__version__)
    update_status(output,'starting')
    try:
        detector=PersonHybridDetector(weights['fine_weight'],weights['coco_weight'],config)
        report['class_mapping']=dict(fine_names=detector.names,coco_person=detector.coco_person,output_person=detector.fine_person)
        accuracy(detector,config,output,report)
        del detector
        gc.collect()
        torch.cuda.empty_cache()
        # GPU로 초기화된 predictor의 CPU 자동 전환에 의존하지 않도록 새로 연다.
        detector=PersonHybridDetector(weights['fine_weight'],weights['coco_weight'],config)
        speed(detector,config,output,report)
        _, final_provenance = datasets(config, detector.names)
        if final_provenance != report['test_provenance']:
            raise RuntimeError('평가 중 Test 목록 또는 라벨이 변경됐습니다.')
        if hashes!={key:digest(path) for key,path in weights.items()}:
            raise RuntimeError('원본 모델 파일 변경이 감지됐습니다.')
        report['models_unchanged']=True
        report['other_classes_unchanged']=True
        save(output/'summary.json',report)
        write_report(output,report)
        update_status(output,'complete',models_unchanged=True,int8_created=False)
        print('COMPLETE: person hybrid accuracy and actual CPU speed; no training/INT8/deployment changes',flush=True)
    except BaseException as error:
        update_status(output,'failed',error=f'{type(error).__name__}: {error}')
        raise


if __name__=='__main__':
    main()
