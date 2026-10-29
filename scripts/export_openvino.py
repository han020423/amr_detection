"""현재 PT 가중치를 보존하면서 정적 640 OpenVINO FP32/FP16 IR을 생성한다.

학습·클래스 변경·INT8 보정을 수행하지 않는다. 내보내기가 원본 옆에 파일을
쓰는 것을 피하려고 임시 복사본에서 변환하고, 최종 XML/BIN/metadata만 전달한다.
FP16은 동일한 그래프의 가중치 저장 정밀도 압축이며 모든 연산이 FP16이라는 뜻은 아니다.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--stem', default='epoch22', help='기존 변환본과 구분할 모델 이름')
    parser.add_argument('--skip-fp16', action='store_true', help='INT8 보정용 FP32만 만들 때 FP16 복사본 생략')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', args.stem):
        parser.error('--stem에는 영문/숫자/밑줄/하이픈만 사용하세요.')
    import openvino as ov
    import yaml
    from ultralytics import YOLO
    expected = {0: 'AMR', 1: 'cart', 2: 'forklift', 3: 'palletjack', 4: 'person'}
    source = args.source.resolve(strict=True)
    before = sha256(source)
    output = args.output_dir.resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f'기존 변환본을 덮어쓰지 않습니다: {output}')
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.openvino_export_', dir=output.parent) as temporary:
        staged = Path(temporary) / f'{args.stem}_fp32.pt'
        shutil.copy2(source, staged)
        model = YOLO(str(staged))
        if model.task != 'detect' or model.names != expected:
            raise ValueError('원본 모델의 클래스/task가 예상과 다릅니다.')
        # Windows OpenVINO 저장 API는 존재하지 않는 출력 폴더의 오류를 로컬
        # 코드페이지로 반환할 수 있다. exporter의 파일 저장 전에 폴더를 보장한다.
        (staged.parent / f'{args.stem}_fp32_openvino_model').mkdir()
        generated = Path(model.export(format='openvino', imgsz=640, batch=1,
                         dynamic=False, quantize=32, nms=None, device='cpu'))
        fp32 = output / f'{args.stem}_fp32_openvino_model'
        shutil.copytree(generated, fp32)
    if not args.skip_fp16:
        fp16 = output / f'{args.stem}_fp16_openvino_model'
        fp16.mkdir()
        graph = ov.Core().read_model(str(next(fp32.glob('*.xml'))))
        ov.save_model(graph, fp16 / f'{args.stem}_fp16.xml', compress_to_fp16=True)
        metadata = yaml.safe_load((fp32 / 'metadata.yaml').read_text(encoding='utf-8'))
        metadata['args']['quantize'] = 16
        (fp16 / 'metadata.yaml').write_text(yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False), encoding='utf-8')
    if sha256(source) != before:
        raise RuntimeError('원본 모델 해시가 변했습니다.')
    manifest = dict(source=str(source), source_sha256=before, openvino=ov.__version__,
                    model_stem=args.stem, fp16_generated=not args.skip_fp16,
                    input_shape=[1, 3, 640, 640], nms_embedded=False,
                    fp16='weight compression only; actual computation depends on device',
                    files={str(p.relative_to(output)): dict(bytes=p.stat().st_size, sha256=sha256(p))
                           for p in output.rglob('*') if p.is_file()})
    (output / 'export_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
