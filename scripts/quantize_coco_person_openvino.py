"""하이브리드용 COCO YOLO11s를 OpenVINO FP32 IR → INT8 IR로 변환한다.

기존 export/quantize 스크립트는 5클래스 모델 전용 검사를 하므로 COCO 80클래스
모델에는 쓸 수 없다. 원본 스크립트는 수정하지 않고, 같은 규칙을 이 파일에서 재사용한다.
- 보정 이미지: 기존 epoch22 INT8과 같은 1,000장, 같은 순서(모델 차이만 비교하기 위해)
- 보정 이미지가 Validation/Test와 경로·내용이 겹치지 않는지 다시 검사
- NNCF MIXED preset, Sigmoid/검출 디코딩/DFL 제외 규칙 동일
원본 PT와 기존 IR은 읽기만 하며, 새 output 폴더가 비어 있지 않으면 중단한다.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from quantize_openvino import file_hash, split_images  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path('weights/pretrained/yolo11s.pt'))
    parser.add_argument('--reference-manifest', type=Path,
                        default=Path('artifacts/openvino_int8_v1/quantization_manifest.json'))
    parser.add_argument('--output-dir', type=Path, default=Path('artifacts/openvino_int8_coco_person_v1'))
    parser.add_argument('--stem', default='yolo11s_coco')
    args = parser.parse_args()
    import cv2
    import nncf
    import numpy as np
    import openvino as ov
    import yaml
    from ultralytics import YOLO
    from ultralytics.data.augment import LetterBox

    source = args.source.resolve(strict=True)
    before = file_hash(source)
    output = args.output_dir.resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f'기존 변환본은 덮어쓰지 않습니다: {output}')
    output.mkdir(parents=True, exist_ok=True)

    # 1) FP32 IR: 원본 옆에 파일이 생기지 않도록 임시 복사본에서 내보낸다.
    with tempfile.TemporaryDirectory(prefix='.openvino_export_', dir=output.parent) as temporary:
        staged = Path(temporary)/f'{args.stem}_fp32.pt'
        shutil.copy2(source, staged)
        model = YOLO(str(staged))
        if model.task != 'detect' or len(model.names) != 80 or model.names[0] != 'person':
            raise ValueError('COCO 80클래스 Detection 모델이 아닙니다.')
        (staged.parent/f'{args.stem}_fp32_openvino_model').mkdir()
        generated = Path(model.export(format='openvino', imgsz=640, batch=1, dynamic=False,
                                      quantize=32, nms=None, device='cpu'))
        fp32 = output/f'{args.stem}_fp32_openvino_model'
        shutil.copytree(generated, fp32)
    xml = next(fp32.glob('*.xml'))

    # 2) 기준 INT8과 같은 보정 목록. 평가셋과의 경로/내용 중복을 다시 확인한다.
    reference = json.loads(args.reference_manifest.read_text(encoding='utf-8'))
    samples = reference['samples']
    excluded = []
    for config in reference['excluded_yaml']:
        excluded.extend(split_images(Path(config), 'val'))
        excluded.extend(split_images(Path(config), 'test'))
    # Addverb 모델 선택용 Validation도 제외 대상에 추가로 포함한다.
    excluded.extend(split_images(Path('data/processed/final_five_no_pallet/addverb_validation/data.yaml').resolve(), 'val'))
    excluded_set = set(excluded)
    excluded_hashes = {file_hash(p) for p in excluded_set}
    seen = set()
    for sample in samples:
        path = Path(sample['image']).resolve(strict=True)
        digest = file_hash(path)
        if path in excluded_set or digest in excluded_hashes:
            raise ValueError(f'보정 이미지가 평가셋과 겹칩니다: {path}')
        if digest != sample['sha256'] or digest in seen:
            raise ValueError(f'보정 이미지 내용 변경 또는 중복: {path}')
        seen.add(digest)

    letterbox = LetterBox(new_shape=(640, 640), auto=False)

    def transform(sample):
        image = cv2.imread(sample['image'])
        if image is None:
            raise FileNotFoundError(sample['image'])
        image = letterbox(image=image)
        return np.ascontiguousarray(image[..., ::-1].transpose(2, 0, 1)[None], dtype=np.float32)/255.

    graph = ov.Core().read_model(str(xml))
    operations = graph.get_ordered_ops()
    sigmoids = [op.get_friendly_name() for op in operations if op.get_type_name() == 'Sigmoid']
    head = sigmoids[-1].split('/', 1)[0]
    ignored = [op.get_friendly_name() for op in operations
               if op.get_type_name() == 'Sigmoid' or op.get_friendly_name().startswith((head+'/', head+'.dfl'))]
    start = time.perf_counter()
    quantized = nncf.quantize(graph, nncf.Dataset(samples, transform), subset_size=len(samples),
                              preset=nncf.QuantizationPreset.MIXED, ignored_scope=nncf.IgnoredScope(names=ignored))
    int8 = output/f'{args.stem}_int8_openvino_model'
    int8.mkdir()
    ov.save_model(quantized, int8/f'{args.stem}_int8.xml', compress_to_fp16=False)
    metadata = yaml.safe_load((fp32/'metadata.yaml').read_text(encoding='utf-8'))
    metadata['args']['quantize'] = 8
    metadata['quantization'] = dict(method='NNCF PTQ MIXED', calibration_count=len(samples),
                                    detection_postprocessing='floating point')
    (int8/'metadata.yaml').write_text(yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False), encoding='utf-8')
    saved = ov.Core().read_model(str(int8/f'{args.stem}_int8.xml'))
    fake_quantize = sum(op.get_type_name() == 'FakeQuantize' for op in saved.get_ops())
    if not fake_quantize:
        raise RuntimeError('FakeQuantize가 없어 실제 INT8 그래프가 아닙니다.')
    if file_hash(source) != before:
        raise RuntimeError('원본 모델 해시가 변경됐습니다.')
    manifest = dict(source=str(source), source_sha256=before, nncf=nncf.__version__, openvino=ov.__version__,
        calibration_reference=str(args.reference_manifest.resolve()),
        calibration_reference_sha256=file_hash(args.reference_manifest), calibration_count=len(samples),
        excluded_unique_paths=len(excluded_set), preset='MIXED', ignored_nodes=ignored,
        elapsed_s=time.perf_counter()-start, fake_quantize_nodes=fake_quantize,
        files={str(p.relative_to(output)): dict(bytes=p.stat().st_size, sha256=file_hash(p))
               for p in output.rglob('*') if p.is_file()})
    (output/'quantization_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'INT8_DONE seconds={manifest["elapsed_s"]:.1f} FakeQuantize={fake_quantize}', flush=True)


if __name__ == '__main__':
    main()
