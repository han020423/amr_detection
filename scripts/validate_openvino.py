"""기존 고정 Test를 바꾸지 않고 PT와 OpenVINO의 CPU/GPU 정확도를 비교한다.

모델 선택이나 재학습은 하지 않는다. 이번 검사는 변환으로 인한 변화 확인용이며
각 데이터셋의 기존 분할/라벨 품질 한계는 그대로 남는다. 속도 벤치마크와 분리한다.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--model-dir', type=Path, required=True)
    parser.add_argument('--ros-source', type=Path, required=True)
    parser.add_argument('--data', action='append', required=True, help='도메인=기존 YAML 경로')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--device', default='intel:gpu.0')
    parser.add_argument('--gpu-f32-only', action='store_true')
    parser.add_argument('--int8', action='store_true', help='동일 PT 및 INT8 CPU/Intel GPU 비교')
    parser.add_argument('--cpu-only', action='store_true', help='--int8 비교에서 GPU를 제외해 양쪽 모두 CPU로 실행')
    args = parser.parse_args()
    if args.cpu_only and (not args.int8 or args.gpu_f32_only):
        parser.error('--cpu-only는 --int8과 함께 쓰고 --gpu-f32-only와 혼용하지 마세요.')
    sys.path.insert(0, str(args.ros_source))
    from amr_vision.inference import load_detector
    datasets = dict(entry.split('=', 1) for entry in args.data)
    report = dict(scope='fixed Test conversion comparison; no training or model selection', settings=dict(
        split='test', imgsz=640, batch=1, rect=False, conf=.001, iou=.7, quantize=32), results={})
    args.output_dir.mkdir(parents=True, exist_ok=True)
    variants = [('pt_cpu', args.source, 'pt', 'cpu'),
                ('ov_fp16_gpu', args.model_dir, 'openvino', args.device)]
    if args.int8:
        variants = [('pt_cpu', args.source, 'pt', 'cpu'),
                    ('ov_int8_cpu', args.model_dir, 'openvino', 'intel:cpu'),
                    ('ov_int8_gpu', args.model_dir, 'openvino', args.device)]
        if args.cpu_only:
            variants = [variant for variant in variants if variant[0] != 'ov_int8_gpu']
    validation_options = {}
    if args.cpu_only:
        from ultralytics.models.yolo.detect.val import DetectionValidator

        class CPUValidator(DetectionValidator):
            """val 내부에서 새로 연 모델도 실제 CPU인지 검사한다.

loader의 시작 검증과 별개로 평가용 AutoBackend가 재생성되므로, 그 실행
장치도 확인한다. INT8은 float 힌트가 아닌 실제 합성곱 정밀도로 판정한다.
"""
            def init_metrics(self, model):
                if name == 'pt_cpu':
                    if str(model.device) != 'cpu':
                        raise RuntimeError('PT 평가가 CPU에서 실행되지 않습니다.')
                    self.execution_verified = dict(device='CPU', backend='pt')
                else:
                    compiled = model.backend.ov_compiled_model
                    actual = list(compiled.get_property('EXECUTION_DEVICES'))
                    if actual != ['CPU']:
                        raise RuntimeError(f'INT8 평가가 CPU에서 실행되지 않습니다: {actual}')
                    integer_convolutions = 0
                    for op in compiled.get_runtime_model().get_ops():
                        info = op.get_rt_info()
                        if 'runtimePrecision' in info and 'layerType' in info:
                            if (str(info['runtimePrecision'].value).lower() in ('i8', 'u8')
                                    and str(info['layerType'].value).lower() == 'convolution'):
                                integer_convolutions += 1
                    if not integer_convolutions:
                        raise RuntimeError('평가용 모델의 INT8 합성곱이 없습니다.')
                    self.execution_verified = dict(device='CPU', backend='openvino',
                                                   integer_convolutions=integer_convolutions)
                super().init_metrics(model)

            def finalize_metrics(self):
                """YOLO.val은 validator 객체를 반환하지 않으므로 검증 증거를 metrics에 보관한다."""
                super().finalize_metrics()
                self.metrics.evaluation_execution = self.execution_verified
                self.metrics.evaluated_images = int(self.seen)

        validation_options['validator'] = CPUValidator
    if args.gpu_f32_only:
        import openvino as ov
        from ultralytics.models.yolo.detect.val import DetectionValidator

        class FP32Validator(DetectionValidator):
            """val이 내부 모델을 새로 여는 경우에도 FP32 계산 조건을 유지한다."""
            def init_metrics(self, model):
                graph = ov.Core().read_model(str(next(args.model_dir.glob('*.xml'))))
                compiled = ov.Core().compile_model(graph, args.device.split(':')[1].upper(),
                    {'PERFORMANCE_HINT': 'LATENCY', 'INFERENCE_PRECISION_HINT': 'f32'})
                model.backend.ov_compiled_model = compiled
                if str(compiled.get_property('INFERENCE_PRECISION_HINT')) != "<Type: 'float32'>":
                    raise RuntimeError('검증 계산 정밀도가 FP32가 아닙니다.')
                super().init_metrics(model)

        report = json.loads((args.output_dir/'summary.json').read_text(encoding='utf-8'))
        variants = [('ov_fp32_gpu', args.model_dir, 'openvino', args.device)]
        validation_options['validator'] = FP32Validator
    for name, weight, backend, device in variants:
        model, resolved, details = load_detector(weight, backend, device, .25,
                                               'f32' if args.gpu_f32_only else 'auto')
        files = [weight] if weight.is_file() else sorted(p for p in weight.iterdir() if p.is_file())
        report['results'][name] = dict(execution=details, weight=str(weight.resolve()),
            sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}, domains={})
        for domain, data in datasets.items():
            print(f'VALIDATE {name} {domain}', flush=True)
            start = time.perf_counter()
            metrics = model.val(data=data, split='test', imgsz=640, batch=1,
                device=resolved, quantize=32, rect=False, conf=.001, iou=.7, max_det=300,
                workers=0, plots=False, save_json=False, verbose=False,
                project=str(args.output_dir), name=f'{name}_{domain}', exist_ok=False,
                **validation_options)
            box = metrics.box
            classes = {int(cid): dict(name=metrics.names[int(cid)], precision=float(box.p[i]),
                recall=float(box.r[i]), ap50=float(box.ap50[i]), ap50_95=float(box.ap[i]))
                for i,cid in enumerate(box.ap_class_index)}
            result = dict(precision=float(box.mp), recall=float(box.mr), map50=float(box.map50),
                map50_95=float(box.map), classes=classes, elapsed_s=time.perf_counter()-start,
                instances=int(metrics.nt_per_class.sum()))
            if args.cpu_only:
                result['evaluation_execution'] = metrics.evaluation_execution
                result['images'] = metrics.evaluated_images
            report['results'][name]['domains'][domain] = result
            (args.output_dir/'summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            print(json.dumps(dict(model=name, domain=domain, **{k:v for k,v in result.items() if k!='classes'})), flush=True)


if __name__ == '__main__':
    main()
