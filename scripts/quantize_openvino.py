"""기존 FP32 IR을 학습 이미지로만 보정해 별도 OpenVINO INT8 IR을 만든다.

재학습은 하지 않는다. 원본 PT/FP32 IR/이미지/라벨은 읽기만 하며, 보정 목록과
해시·출처·클래스 분포를 함께 저장한다. 검증/테스트와 경로 또는 파일 내용이
같은 이미지는 보정에서 제외한다. 평가 결과를 보고 보정 표본을 다시 고르지 않는다.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import re
import time


def file_hash(path):
    """경로가 달라도 동일한 이미지가 평가셋에 있으면 제외하기 위한 내용 해시."""
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def split_images(yaml_path, split):
    """실제 YAML의 명시 split만 읽는다. eval 전용 YAML의 train은 보정에 쓰지 않는다."""
    import yaml
    config = yaml.safe_load(yaml_path.read_text(encoding='utf-8'))
    root = Path(config.get('path', yaml_path.parent))
    if not root.is_absolute():
        root = yaml_path.parent / root
    entries = config[split]
    if not isinstance(entries, list):
        entries = [entries]
    images = []
    for entry in entries:
        path = Path(entry)
        if not path.is_absolute():
            path = root / path
        if path.suffix.lower() != '.txt':
            raise ValueError(f'이번 데이터의 실제 TXT split 목록이 필요합니다: {path}')
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if not line.strip():
                continue
            image = Path(line.strip())
            if not image.is_absolute():
                image = (path.parent / image) if line.startswith('./') else (root / image)
            images.append(image.resolve(strict=True))
    return images


def select_calibration(train, excluded, root, count, seed):
    """출처 비율을 대체로 유지하되 소규모 출처도 최소 50장 확보한다.

    완전히 같은 파일 내용은 한 번만 쓴다. 색상/밝기가 바뀐 파생 이미지나 연속
    프레임까지 SHA-256으로 구분하는 것은 아니므로 유사 장면 누출 검사와 다르다.
Train 자체의 과거 split 품질을 고치는 기능은 아니며, 이번 보정의 누출만 막는다.
"""
    excluded_paths = set(excluded)
    excluded_hashes = {file_hash(p) for p in excluded_paths}
    groups = defaultdict(list)
    for path in sorted(set(train)):
        if path not in excluded_paths:
            groups[path.relative_to(root).parts[0]].append(path)
    if count < len(groups) * 50:
        raise ValueError('출처별 최소 50장을 보장하려면 보정 표본 수를 늘리세요.')
    rng = random.Random(seed)
    for paths in groups.values():
        rng.shuffle(paths)
    total = sum(map(len, groups.values()))
    quotas = {key: min(50, len(paths)) for key, paths in groups.items()}
    # 남은 수량은 원래 Train 비율에 가깝게 배정한다.
    for _ in range(count - sum(quotas.values())):
        key = max((k for k in groups if quotas[k] < len(groups[k])),
                  key=lambda k: count * len(groups[k]) / total - quotas[k])
        quotas[key] += 1
    selected, seen, rejected = [], set(), Counter()
    for domain, paths in groups.items():
        accepted = 0
        for path in paths:
            digest = file_hash(path)
            if digest in excluded_hashes:
                rejected['evaluation_content_overlap'] += 1
                continue
            if digest in seen:
                rejected['duplicate_calibration_content'] += 1
                continue
            parts = list(path.parts)
            parts[len(parts) - 1 - parts[::-1].index('images')] = 'labels'
            label = Path(*parts).with_suffix('.txt')
            if not label.is_file():
                raise FileNotFoundError(f'학습 라벨이 없습니다: {label}')
            counts = Counter()
            for line in label.read_text(encoding='utf-8').splitlines():
                if line.strip():
                    cid = int(line.split()[0])
                    if cid not in range(5):
                        raise ValueError(f'기존 5클래스 범위를 벗어났습니다: {label}')
                    counts[cid] += 1
            selected.append(dict(image=str(path), sha256=digest, domain=domain,
                                 annotations=dict(counts)))
            seen.add(digest)
            accepted += 1
            if accepted == quotas[domain]:
                break
        if accepted != quotas[domain]:
            raise ValueError(f'평가/중복 제외 후 출처 표본이 부족합니다: {domain}')
    rng.shuffle(selected)
    return selected, dict(rejected), len(excluded_paths), quotas


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fp32-model', type=Path, required=True)
    parser.add_argument('--source-pt', type=Path, required=True)
    parser.add_argument('--train-data', type=Path, required=True)
    parser.add_argument('--exclude-data', type=Path, action='append', required=True)
    parser.add_argument('--processed-root', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--count', type=int, default=1000)
    parser.add_argument('--seed', type=int, default=20261015)
    parser.add_argument('--model-name', default='epoch22')
    parser.add_argument('--calibration-manifest', type=Path, help='비교 기준 모델과 동일한 보정 이미지/순서 사용')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', args.model_name):
        parser.error('--model-name에는 영문/숫자/밑줄/하이픈만 사용하세요.')
    import cv2
    import nncf
    import numpy as np
    import openvino as ov
    import yaml
    from ultralytics.data.augment import LetterBox
    output = args.output_dir.resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f'기존 변환본은 덮어쓰지 않습니다: {output}')
    output.mkdir(parents=True, exist_ok=True)
    xml = next(args.fp32_model.glob('*.xml'))
    protected = [args.source_pt, xml, xml.with_suffix('.bin'), args.fp32_model/'metadata.yaml']
    before = {str(p): file_hash(p) for p in protected}
    metadata = yaml.safe_load((args.fp32_model/'metadata.yaml').read_text(encoding='utf-8'))
    expected = {0: 'AMR', 1: 'cart', 2: 'forklift', 3: 'palletjack', 4: 'person'}
    if metadata['names'] != expected or metadata['task'] != 'detect':
        raise ValueError('보정 대상의 기존 클래스/task가 다릅니다.')
    train = split_images(args.train_data.resolve(), 'train')
    excluded = []
    for config in args.exclude_data:
        # Addverb 평가 전용 YAML은 train까지 test를 가리킨다. 따라서 val/test만 읽는다.
        excluded.extend(split_images(config.resolve(), 'val'))
        excluded.extend(split_images(config.resolve(), 'test'))
    calibration_source = None
    if args.calibration_manifest:
        # 모델 크기 효과와 보정 이미지 차이를 혼동하지 않도록 기준11s의 목록을
        # 순서까지 고정한다. Test/Validation 내용 중복도 새로 다시 검사한다.
        reference = json.loads(args.calibration_manifest.read_text(encoding='utf-8'))
        samples = reference['samples']
        if len(samples) != args.count:
            raise ValueError('기준 보정 표본 수가 요청과 다릅니다.')
        train_set, excluded_set = set(train), set(excluded)
        excluded_hashes = {file_hash(path) for path in excluded_set}
        seen = set()
        for sample in samples:
            path = Path(sample['image']).resolve(strict=True)
            digest = file_hash(path)
            if path not in train_set or path in excluded_set or digest in excluded_hashes:
                raise ValueError(f'재사용 보정 표본이 학습 전용 이미지가 아닙니다: {path}')
            if digest != sample['sha256'] or digest in seen:
                raise ValueError(f'기준 보정 이미지 내용 변경 또는 중복: {path}')
            seen.add(digest)
        rejected, excluded_count = {}, len(excluded_set)
        quotas = dict(Counter(sample['domain'] for sample in samples))
        calibration_source = dict(path=str(args.calibration_manifest.resolve()),
                                  sha256=file_hash(args.calibration_manifest))
    else:
        samples, rejected, excluded_count, quotas = select_calibration(
            train, excluded, args.processed_root.resolve(), args.count, args.seed)
    annotations = Counter()
    for sample in samples:
        annotations.update({int(k): int(v) for k, v in sample['annotations'].items()})
    if set(annotations) != set(range(5)):
        raise ValueError('보정 목록에서 5개 클래스가 모두 확인되지 않았습니다.')
    manifest = dict(source_hashes=before, nncf=nncf.__version__, openvino=ov.__version__,
        train_yaml=str(args.train_data.resolve()), train_count=len(train),
        excluded_yaml=[str(p.resolve()) for p in args.exclude_data],
        excluded_unique_paths=excluded_count, rejected=rejected, seed=args.seed,
        calibration_source=calibration_source,
        count=len(samples), domain_counts=quotas, annotation_counts=dict(annotations),
        input_shape=[1, 3, 640, 640], preprocessing='LetterBox auto=False, BGR->RGB, NCHW float32 /255',
        preset='MIXED', target_device='ANY', head_policy='Ultralytics: Sigmoid, detection decoding and DFL excluded; prediction convolutions can be INT8',
        samples=samples)
    def save_manifest():
        (output/'quantization_manifest.json').write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    save_manifest()
    print(json.dumps({k:v for k,v in manifest.items() if k!='samples'}, ensure_ascii=False), flush=True)
    letterbox = LetterBox(new_shape=(640, 640), auto=False)
    def transform(sample):
        """기존 infer의 rect=False와 같은 비율 유지 패딩·RGB·정규화를 사용한다."""
        image = cv2.imread(sample['image'])
        if image is None:
            raise FileNotFoundError(sample['image'])
        image = letterbox(image=image)
        return np.ascontiguousarray(image[..., ::-1].transpose(2, 0, 1)[None], dtype=np.float32) / 255.
    graph = ov.Core().read_model(str(xml))
    operations = graph.get_ordered_ops()
    sigmoids = [op.get_friendly_name() for op in operations if op.get_type_name() == 'Sigmoid']
    # 설치된 Ultralytics 공식 exporter와 동일한 제외 규칙이다. 출력 점수/좌표
    # 계산을 INT8로 강제하면 작은 객체와 임계값 주변 점수가 더 크게 변할 수 있다.
    head = sigmoids[-1].split('/', 1)[0]
    ignored = [op.get_friendly_name() for op in operations
               if op.get_type_name() == 'Sigmoid' or op.get_friendly_name().startswith((head+'/', head+'.dfl'))]
    manifest['ignored_nodes'] = ignored
    save_manifest()
    start = time.perf_counter()
    quantized = nncf.quantize(graph, nncf.Dataset(samples, transform),
        subset_size=len(samples), preset=nncf.QuantizationPreset.MIXED,
        ignored_scope=nncf.IgnoredScope(names=ignored))
    model_dir = output/f'{args.model_name}_int8_openvino_model'
    model_dir.mkdir()
    # INT8 외에 유지된 부동소수점 가중치를 FP16로 추가 압축하지 않는다.
    ov.save_model(quantized, model_dir/f'{args.model_name}_int8.xml', compress_to_fp16=False)
    metadata['args']['quantize'] = 8
    metadata['quantization'] = dict(method='NNCF PTQ MIXED', calibration_count=len(samples),
                                    detection_postprocessing='floating point')
    (model_dir/'metadata.yaml').write_text(yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False), encoding='utf-8')
    saved = ov.Core().read_model(str(model_dir/f'{args.model_name}_int8.xml'))
    fake_quantize = sum(op.get_type_name() == 'FakeQuantize' for op in saved.get_ops())
    if not fake_quantize:
        raise RuntimeError('FakeQuantize가 없어 실제 INT8 그래프가 아닙니다.')
    if before != {str(p): file_hash(p) for p in protected}:
        raise RuntimeError('원본 파일 해시가 변경됐습니다.')
    manifest.update(elapsed_s=time.perf_counter()-start, fake_quantize_nodes=fake_quantize,
        files={p.name: dict(bytes=p.stat().st_size, sha256=file_hash(p)) for p in model_dir.iterdir()})
    save_manifest()
    print(f'INT8_DONE seconds={manifest["elapsed_s"]:.1f} FakeQuantize={fake_quantize}', flush=True)


if __name__ == '__main__':
    main()
