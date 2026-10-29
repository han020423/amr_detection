"""기존 11s를 보존하고 같은 학습 조건의 11m·OpenVINO INT8을 비교한다.

11m은 자신의 COCO 가중치에서 새로 시작한다. 11s 학습 완료 가중치를 이어받지
않는다. 실제 args.yaml과 기존 데이터/라벨 해시를 검증하고, 같은 세 Validation
평균으로 checkpoint를 선택한다. Test로 epoch나 보정 이미지를 고르지 않는다.
선택 후 같은 Train 보정 1,000장으로 INT8을 만들고 CPU 정확도·속도를 비교한다.
현재 PC 측정값과 실제 IPC 결과는 구별한다. 기존 전달 폴더를 교체하지 않는다.

model_name/model_family를 지정한 별도 config에서는 YOLO26m도 같은 검증·
복구 절차를 재사용한다. 기본 config는 이전 YOLO11m 동작을 그대로 유지한다.
"""
from __future__ import annotations

import argparse
import csv
import gc
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

import yaml

import compare_coco_synthetic_mixed_v1 as baseline
import compare_mosaic_strength_v1 as audit
from compare_yolo26s_v1 import training_args as matched_training_args, configure, resolve

ROOT = Path(__file__).resolve().parents[1]


def training_args(config):
    """기본 비교 조건을 유지하며 사용자가 승인한 단일 옵션만 변경한다.

별도 config를 쓰므로 완료된 기존 11m/11s 실험을 덮어쓰지 않는다. 임의의
학습률·증강 변경을 섞지 않도록 현재 실험에서 허용하는 override를 제한한다.
"""
    args = matched_training_args(config)
    overrides = config.get('training_overrides', {})
    if overrides:
        if overrides != {'warmup_bias_lr': 0.0} or not config.get('control_args'):
            raise ValueError('이번 튜닝은 warmup_bias_lr=0.0 단일 변경만 승인됐습니다.')
        args.update(overrides)
        controlled_change(config, args)
    return args


def controlled_change(config, args):
    """실제 기존 11m args와 비교하여 warmup 외 차이가 있으면 시작하지 않는다."""
    original = yaml.safe_load(resolve(config['control_args']).read_text(encoding='utf-8'))
    metadata = {'model','mode','save_dir','project','name','resume','exist_ok'}
    changes = {key:dict(before=original.get(key), after=args.get(key))
               for key in original.keys() | args.keys()
               if key not in metadata and original.get(key) != args.get(key)}
    if changes != {'warmup_bias_lr':dict(before=0.1, after=0.0)}:
        raise ValueError(f'단일 변경 실험 조건이 아닙니다: {changes}')
    control = read_json(resolve(config['control_preflight']))
    initial = resolve(config['initial_weight']).resolve()
    if control['protected_sha256'].get(str(initial)) != audit.digest(initial):
        raise ValueError('기존 11m과 COCO 초기 가중치가 달라 비교를 중단합니다.')
    return changes


def check_finite_loss(loss):
    """라이브러리 버전별 손실 표현을 구분하여 NaN/Inf만 검출한다.

현재 Ultralytics는 box/cls/dfl 손실을 Tensor 하나가 아닌 dict로 반환한다.
dict 자체를 torch.isfinite에 넘겼던 진행 콜백 오류를 막기 위해 각 값을
검사한다. 이전 Tensor 형식도 지원하며, 비어 있는 값은 정상 손실로 숨기지 않는다.
"""
    import torch
    if isinstance(loss, dict):
        values = list(loss.values())
    elif isinstance(loss, (list, tuple)):
        values = list(loss)
    else:
        values = [loss]
    if not values or any(v is None for v in values):
        raise RuntimeError('학습 손실이 비어 있습니다.')
    if not all(bool(torch.isfinite(torch.as_tensor(v)).all()) for v in values):
        raise RuntimeError('학습 손실에 NaN 또는 Inf가 있습니다.')


def verify_model_structure(actual, config):
    """실제 계열/클래스 및 학습 헤드를 확인하되 추론 선택 플래그와 혼동하지 않는다.

    설치된8.4.146의 Detect.end2end는 추론 시 one-to-one을 고르는 플래그다.
    YAML end2end=True는 두 학습 헤드를 생성하며, loss는 one2one_cv2의
    존재를 보고 E2ELoss를 선택한다. 따라서 두 플래그의 단순 동등 비교는
    정상적인 dual-head 학습도 거부한다. 라이브러리 기본 추론 모드는 바꾸지 않는다.
    """
    family = config['model_family']
    if (not Path(actual.yaml.get('yaml_file', '')).stem.startswith(family)
            or actual.yaml.get('scale') != 'm' or actual.names != baseline.NAMES):
        raise RuntimeError('실제 학습 모델의 계열/크기/클래스가 계획과 다릅니다.')
    head = actual.model[-1]
    dual_head = getattr(head, 'one2one_cv2', None) is not None and getattr(head, 'one2one_cv3', None) is not None
    if bool(dual_head) != bool(actual.yaml.get('end2end', False)):
        raise RuntimeError('실제 학습용 dual-head 구조가 모델 YAML과 다릅니다.')
    return dict(yaml_file=actual.yaml.get('yaml_file'), dual_head=dual_head,
                inference_end2end=actual.end2end, reg_max=head.reg_max)


def completed_epochs(run):
    """상태 콜백보다 먼저 저장되는 CSV를 기준으로 실제 완료 epoch를 읽는다."""
    path = run/'results.csv'
    if not path.exists():
        return 0
    with path.open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    return max((int(row['epoch']) for row in rows), default=0)


def validate_resume_checkpoint(checkpoint, expected, run, expected_family=None):
    """완료 모델의 재학습이 아닌 중단 상태의 진짜 resume만 허용한다.

epoch만 이어 붙이면 optimizer가 초기화되는 별도 fine-tuning이 될 수 있다.
따라서 optimizer·EMA·AMP 상태, 모델 크기, 학습 조건과 출력 경로를 함께
확인한다. 원래 30 epoch 스케줄을 유지하며 추가 30 epoch를 시작하지 않는다.
"""
    count = int(checkpoint.get('epoch', -1)) + 1
    if not 0 < count < expected['epochs']:
        raise RuntimeError('이어 학습할 미완료 epoch 상태가 아닙니다.')
    optimizer = checkpoint.get('optimizer')
    if not optimizer or not optimizer.get('state') or not optimizer.get('param_groups'):
        raise RuntimeError('optimizer 상태가 없어 동일 학습을 재개할 수 없습니다.')
    ema = checkpoint.get('ema')
    if ema is None or not checkpoint.get('updates') or not checkpoint.get('scaler'):
        raise RuntimeError('EMA 또는 AMP 상태가 없는 체크포인트입니다.')
    if ema.yaml.get('scale') != 'm' or len(ema.names) != 5:
        raise RuntimeError('5클래스 YOLO11m 체크포인트가 아닙니다.')
    if expected_family and not Path(ema.yaml.get('yaml_file', '')).stem.startswith(expected_family):
        raise RuntimeError('재개 체크포인트의 모델 계열이 실험 설정과 다릅니다.')
    saved = checkpoint['train_args']
    for key, value in expected.items():
        if key not in ('resume', 'exist_ok') and saved.get(key) != value:
            raise RuntimeError(f'체크포인트 학습 조건 변경 감지: {key}')
    if Path(saved['save_dir']).resolve() != run.resolve():
        raise RuntimeError('체크포인트가 다른 학습 출력 폴더를 가리킵니다.')
    for value in ema.state_dict().values():
        check_finite_loss(value)
    return count


def write_json(path, value):
    """실험 전용 결과만 저장한다. 전역 경로나 기존 모델에는 쓰지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def read_json(path):
    return path and json.loads(path.read_text(encoding='utf-8'))


def state(config, stage, **details):
    """학습 중에도 현재 단계와 완료 epoch를 외부에서 확인할 수 있게 기록한다."""
    target = resolve(config['output'])/'status.json'
    value = read_json(target) if target.exists() else {}
    if stage != 'failed':
        value.pop('error', None)
    value.update(stage=stage, updated_utc=datetime.now(timezone.utc).isoformat(), **details)
    write_json(target, value)
    write_report(config)


def protected_files(config):
    """원본 11s·기존 INT8·이전 모델 선택 근거·현재 비교 입력을 해시로 보호한다."""
    ref = read_json(resolve(config['baseline_summary']))
    files = [Path(ref['selected_weight']), resolve(config['baseline_args']),
             resolve(config['baseline_summary']), resolve(config['initial_weight']),
             resolve(config['calibration_manifest']), resolve(config['baseline_cpu_accuracy'])]
    files.extend(p for p in resolve(config['baseline_int8']).iterdir() if p.is_file())
    if config.get('control_summary'):
        control_run = resolve(config['control_summary']).parent
        # 새 실험은 읽기만 하지만, 기존 11m의 모든 저장 가중치와 비교 근거도
        # 해시로 보호하여 원래 모델이 보존됐는지 완료 시 다시 확인한다.
        files.extend(p for p in (control_run/'weights').iterdir() if p.is_file())
        files.extend(control_run/name for name in ('args.yaml','results.csv','fair_validation.csv','fair_summary.json'))
        files.append(resolve(config['control_preflight']))
        files.extend(p for p in resolve(config['control_report_dir']).iterdir() if p.is_file())
    # 26m도 같은 실행/복구 절차를 재사용한다. 비교할 기존 m 모델은 선택된
    # 가중치와 평가 근거만 읽어 해시를 고정하며 기존 학습 폴더에 쓰지 않는다.
    for summary in config.get('preserve_summaries', []):
        path = resolve(summary)
        saved = read_json(path)
        files.extend([path, Path(saved['selected_weight']), path.parent/'args.yaml', path.parent/'results.csv'])
    for folder in config.get('preserve_folders', []):
        path = resolve(folder)
        files.extend(p for p in path.iterdir() if p.is_file())
    for folder in ('AMR_IPC_Test', 'AMR_IPC_OpenVINO_Test', 'AMR_IPC_INT8_Test'):
        path = Path.home()/'Desktop'/folder
        if path.exists():
            files.extend(p for p in path.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    return {str(p.resolve()): audit.digest(p) for p in files}


def verify_protected(config):
    plan = read_json(resolve(config['output'])/'preflight.json')
    if protected_files(config) != plan['protected_sha256']:
        raise RuntimeError('기존 모델/전달본/실험 입력이 변경되어 비교를 중단합니다.')


def prepare(config):
    """기존 이미지·라벨·split과 실제 11m COCO 초기값을 확인한다."""
    import torch
    import ultralytics
    import numpy as np
    import cv2
    from ultralytics import YOLO
    if not torch.cuda.is_available():
        raise RuntimeError('기준과 같은 NVIDIA GPU 학습 환경이 필요합니다.')
    current = audit.inputs()
    # 재사용한 감사 도구의 별도 Mosaic 실험 seed43은 이번 학습값이 아니다.
    # 데이터 무결성 정보만 남겨 실제 학습 seed42와 혼동하지 않게 한다.
    current.pop('seed', None)
    current.pop('mosaic_probabilities', None)
    previous = read_json(resolve(config['dataset_preflight']))
    for key in ('files_sha256', 'all_labels_sha256', 'train_exposures', 'train_unique', 'heldout_counts', 'albumentations_installed'):
        if current[key] != previous[key]:
            raise RuntimeError(f'기준 11s 데이터 또는 증강 환경이 변경됐습니다: {key}')
    model = YOLO(str(resolve(config['initial_weight'])))
    if model.task != 'detect' or model.model.yaml.get('scale') != 'm' or len(model.names) != 80:
        raise RuntimeError('실제 COCO YOLO11m Detection 초기 모델이 아닙니다.')
    family = config.get('model_family')
    if family and not Path(model.model.yaml.get('yaml_file', '')).stem.startswith(family):
        raise RuntimeError('초기 모델의 실제 YAML 계열이 config와 다릅니다.')
    plan = dict(train_args=training_args(config), data=current, protected_sha256=protected_files(config),
        initial_model=dict(scale=model.model.yaml.get('scale'), parameters=sum(p.numel() for p in model.model.parameters())),
        environment=dict(torch=torch.__version__, ultralytics=ultralytics.__version__, numpy=np.__version__,
                         opencv=cv2.__version__, gpu=torch.cuda.get_device_name(0)),
        selection='기존과 동일: 세 실사 Validation mAP50 동일 가중 평균',
        baseline_accuracy='같은 CPU/640/batch1/rect=False 조건의 완료된 11s PT/INT8 평가 재사용',
        runtime_memory_policy='batch32 유지, 매 batch 종료 후 미사용 CUDA 캐시 반환. 학습 수식/배치/증강/스케줄 변경 없음',
        limitations=['새 구조는 초기화/연산량이 달라 bitwise 학습 재현이 아님',
                     '기준 args/data는 같지만 과거 전체 Python 환경의 완전 동일성은 보장하지 않음',
                     '단일 seed, 여러 실험에 재사용한 Test, 실제 IPC/현장 독립 평가 미포함'])
    if config.get('training_overrides'):
        plan['controlled_change'] = controlled_change(config, plan['train_args'])
        plan['control_args'] = str(resolve(config['control_args']))
        plan['limitations'].append('기존 11m에는 중간 재개 이력이 있어 난수/loader 경로까지 동일한 통제 실험은 아님. 단일 seed에서 원인 확정 불가.')
    if family:
        plan['initial_model'].update(yaml_file=model.model.yaml.get('yaml_file'),
            yaml_end2end=model.model.yaml.get('end2end', False),
            loaded_end2end=model.model.end2end, reg_max=model.model.model[-1].reg_max,
            pretrained_training_source=model.ckpt.get('train_args', {}).get('model'),
            official_asset=config.get('official_asset'))
        # 구버전에서 저장된 공식 PT의 로드 직후 플래그와, 현재 버전이 YAML로
        # 재생성하는 학습 구조를 구분한다. 아래 on_train_start에서 실제 구조를 검사.
        plan['limitations'].append('YOLO26은 YOLO11과 구조/내부 손실 및 사전학습 이력이 다르다. 같은 fine-tuning 옵션이 최적 옵션 또는 동일 총 연산량임을 뜻하지 않는다.')
    target = resolve(config['output'])/'preflight.json'
    if target.exists() and read_json(target) != plan:
        raise RuntimeError('기존 11m 실험 계획과 달라 덮어쓰지 않습니다.')
    write_json(target, plan)
    del model
    state(config, 'prepared')
    print(f'PREPARED: {config.get("model_name", "yolo11m")} COCO -> same mixed Train, 30 epochs / batch32 / 640 / seed42', flush=True)


def train(config, resume=False):
    """args.yaml의 모델/출력 경로 외 학습 설정을 바꾸지 않는다.

라이브러리가 OOM에서 batch를 자동 축소할 수 있으므로 매 batch에서 고정32를
확인한다. 줄어들면 조용히 다른 조건으로 학습하지 않고 중단한다.
"""
    import torch
    from ultralytics import YOLO
    run = configure(config)
    if run.exists() and not resume:
        if (run/'fair_summary.json').exists():
            return
        raise FileExistsError(f'기존/부분 학습을 덮어쓰지 않습니다: {run}')
    verify_protected(config)
    args = training_args(config)
    if args != read_json(resolve(config['output'])/'preflight.json')['train_args']:
        raise RuntimeError('학습 설정 변경을 감지했습니다.')
    start_epoch = 0
    resume_info = None
    if resume:
        checkpoint_path = run/'weights/last.pt'
        checkpoint = torch.load(checkpoint_path, map_location='cpu', weights_only=False)
        start_epoch = validate_resume_checkpoint(checkpoint, args, run, config.get('model_family'))
        if completed_epochs(run) != start_epoch:
            raise RuntimeError('체크포인트와 CSV의 완료 epoch가 달라 자동 재개하지 않습니다.')
        # 매 epoch 저장본은 last.pt 갱신 후에도 남는다. 중단 직전 상태를 이 파일로
        # 보존할 수 있는지 먼저 확인하여 복구 근거 없이 last.pt를 덮어쓰지 않는다.
        archived = run/f'weights/epoch{start_epoch-1}.pt'
        if not archived.exists() or audit.digest(archived) != audit.digest(checkpoint_path):
            raise RuntimeError('중단 시점의 별도 epoch 체크포인트가 보존되지 않았습니다.')
        resume_info = dict(checkpoint=str(checkpoint_path), checkpoint_sha256=audit.digest(checkpoint_path),
            preserved_checkpoint=str(archived), completed_epochs=start_epoch,
            optimizer_groups=len(checkpoint['optimizer']['param_groups']),
            ema_updates=checkpoint['updates'], scaler=checkpoint['scaler'],
            resumed_utc=datetime.now(timezone.utc).isoformat(),
            reproducibility_note='공식 resume로 optimizer/EMA/AMP와 epoch 스케줄 복원. RNG/loader 중단 없는 실행과 bitwise 동일 보장 아님.')
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        write_json(resolve(config['output'])/f'resume_{stamp}.json', resume_info)
        del checkpoint
        model = YOLO(str(checkpoint_path))
    else:
        model = YOLO(str(resolve(config['initial_weight'])))
    def guard(trainer):
        if int(trainer.batch_size) != 32 or int(trainer.args.batch) != 32:
            raise RuntimeError('OOM 등으로 batch32가 변경됐습니다. 동일 조건 학습 중단.')
    def progress(trainer):
        guard(trainer)
        check_finite_loss(trainer.tloss)
        # 최종 best 재평가 콜백은 epoch를 임시로 +1한다. 완료 수는 CSV로 기록해
        # 31/30 표시나 콜백 예외로 인한 0/30 표시를 피한다.
        state(config, 'training', epoch_completed=completed_epochs(run), total_epochs=30,
              batch=32, metrics={str(k):float(v) for k,v in trainer.metrics.items()},
              gpu_peak_reserved_mib=torch.cuda.max_memory_reserved()/1024**2)
    completed_batches = [0]
    def release_idle_cache(trainer):
        """미사용 캐시를 OS에 반환해 WDDM의 공유 RAM 페이징을 완화한다.

모델/gradient/optimizer의 살아 있는 텐서는 삭제하지 않는다. 메모리 상한이나
코어 제한을 걸지 않으며 batch32·gradient 누적·학습률·난수 호출도 바꾸지 않는다.
처음 시도의 캐시 고수위가 VRAM 여유를 넘어간 문제를 별도 실행 정책으로 기록한다.
"""
        completed_batches[0] += 1
        before = torch.cuda.memory_reserved()/1024**2
        torch.cuda.empty_cache()
        if completed_batches[0] <= 2 or completed_batches[0] % 100 == 0:
            memory = dict(reserved_before_mib=before, reserved_after_mib=torch.cuda.memory_reserved()/1024**2,
                          allocated_mib=torch.cuda.memory_allocated()/1024**2,
                          peak_allocated_mib=torch.cuda.max_memory_allocated()/1024**2)
            print('CUDA_CACHE_RELEASE', completed_batches[0], json.dumps(memory), flush=True)
            state(config, 'training', epoch_current=int(trainer.epoch)+1,
                  training_batches_completed=completed_batches[0], cuda_memory=memory)
    def confirm_start(trainer):
        """라이브러리가 실제로 복원한 상태와 계획을 재개 직전에 대조한다."""
        guard(trainer)
        if int(trainer.start_epoch) != start_epoch or int(trainer.epochs) != 30:
            raise RuntimeError('재개 epoch 또는 전체 epoch가 계획과 다릅니다.')
        for key, value in args.items():
            if key not in ('resume', 'exist_ok') and getattr(trainer.args, key) != value:
                raise RuntimeError(f'실제 재개 학습 설정이 다릅니다: {key}')
        if trainer.save_dir.resolve() != run.resolve():
            raise RuntimeError('다른 폴더로 재개되어 중단합니다.')
        if config.get('model_family'):
            structure = verify_model_structure(trainer.model, config)
            state(config, 'training', model_structure=structure)
            print('MODEL_STRUCTURE_VERIFIED:', structure, flush=True)
        if resume_info is not None:
            if (trainer.ema.updates != resume_info['ema_updates']
                    or trainer.scaler.state_dict() != resume_info['scaler']
                    or not trainer.optimizer.state):
                raise RuntimeError('optimizer/EMA/AMP 복원을 확인하지 못했습니다.')
        state(config, 'training', epoch_completed=start_epoch, epoch_current=start_epoch+1)
        print(f'TRAIN_STATE_VERIFIED: start_epoch={start_epoch+1}/30, batch32; optimizer/EMA/AMP restored={resume}', flush=True)
    model.add_callback('on_train_start', confirm_start)
    model.add_callback('on_train_batch_start', guard)
    model.add_callback('on_fit_epoch_end', progress)
    model.add_callback('on_train_batch_end', release_idle_cache)
    state(config, 'resuming' if resume else 'training', epoch_completed=start_epoch,
          total_epochs=30, batch=32, resume_info=resume_info,
          pause_requested_by_user=False, training_batches_completed=0,
          pause_note=None)
    if resume:
        # resume=True는 가중치만 가져오는 fine-tuning과 다르다. 라이브러리가
        # last.pt의 optimizer/EMA/AMP를 복원하고 원래 epoch 스케줄을 계속한다.
        model.train(resume=True, save_dir=str(run))
    else:
        model.train(**args)
    del model
    gc.collect()
    torch.cuda.empty_cache()
    verify_protected(config)
    state(config, 'trained', epoch_completed=30)


def select(config):
    """기존 평가 함수를 그대로 재사용해 Validation만으로 epoch를 선택한다."""
    run = configure(config)
    verify_protected(config)
    state(config, 'selecting_validation')
    if not (run/'fair_summary.json').exists():
        # 기존과 동일하게 AI-Hub는 학습 CSV, Addverb/LOCO는 모든30 epoch를 평가.
        if (run/'fair_validation.csv').exists():
            # 변환 보류 요청으로 자동 pipeline을 검증 저장 직후 종료한 경우,
            # 완료된 60회 검증을 반복하지 않고 저장된 선택 근거를 검사해 재사용한다.
            with (run/'fair_validation.csv').open(encoding='utf-8-sig', newline='') as stream:
                rows = list(csv.DictReader(stream))
            with (run/'results.csv').open(encoding='utf-8-sig', newline='') as stream:
                training = list(csv.DictReader(stream))
            if len(rows) != 30 or len(training) != 30:
                raise RuntimeError('전체 30 epoch 검증이 완료되지 않았습니다.')
            for epoch, row in enumerate(rows, 1):
                weight = run/f'weights/epoch{epoch-1}.pt'
                values = [float(row[domain]) for domain in ('aihub','addverb','loco')]
                check_finite_loss(values)
                if (int(row['epoch']) != epoch or Path(row['weight']).resolve() != weight.resolve()
                        or not weight.is_file()
                        or float(row['aihub']) != float(training[epoch-1]['metrics/mAP50(B)'])
                        or abs(float(row['mean_map50'])-sum(values)/3) > 1e-10):
                    raise RuntimeError(f'저장된 Validation 선택 근거가 일치하지 않습니다: epoch{epoch}')
            chosen = max(rows, key=lambda row: float(row['mean_map50']))
            result = dict(selected_epoch=int(chosen['epoch']), selected_weight=chosen['weight'],
                validation={domain:float(chosen[domain]) for domain in ('aihub','addverb','loco')},
                validation_mean_map50=float(chosen['mean_map50']), test={})
            for domain, data in (('aihub', baseline.OUT/'data.yaml'), ('addverb', baseline.ADDVERB_TEST), ('loco', baseline.LOCO/'data.yaml')):
                state(config, 'evaluating_pt_test', selected_epoch=result['selected_epoch'],
                      selected_weight=result['selected_weight'], evaluation_domain=domain)
                result['test'][domain] = baseline.score(Path(chosen['weight']), data, 'test')
                write_json(run/'pt_test_progress.json', result)
            write_json(run/'fair_summary.json', result)
        else:
            baseline.evaluate()
    selected = read_json(run/'fair_summary.json')
    state(config, 'selected', selected_epoch=selected['selected_epoch'],
          selected_weight=selected['selected_weight'])


def command(args):
    """같은 Python으로 기존 변환·평가 도구를 실행하며 실패 시 다음 단계로 넘기지 않는다."""
    print('COMMAND:', subprocess.list2cmdline([str(a) for a in args]), flush=True)
    subprocess.run([str(a) for a in args], cwd=ROOT, check=True)


def convert(config):
    """11s와 같은 Train 이미지1000장·보정 순서로 별도 INT8을 생성한다."""
    if config.get('defer_int8', False):
        raise RuntimeError('사용자 요청으로 INT8 변환 보류 중입니다. 먼저 PT 비교만 수행하세요.')
    run = configure(config)
    selected = Path(read_json(run/'fair_summary.json')['selected_weight'])
    artifact = resolve(config['artifact_dir'])
    fp32 = artifact/'export/yolo11m_fp32_openvino_model'
    quantized = artifact/'quantization/yolo11m_int8_openvino_model'
    state(config, 'exporting')
    if not fp32.exists():
        command([sys.executable, ROOT/'scripts/export_openvino.py', '--source', selected,
                 '--output-dir', artifact/'export', '--stem', 'yolo11m', '--skip-fp16'])
    state(config, 'quantizing')
    if not quantized.exists():
        args = [sys.executable, ROOT/'scripts/quantize_openvino.py', '--fp32-model', fp32,
                '--source-pt', selected, '--train-data', Path(training_args(config)['data']),
                '--processed-root', ROOT/'data/processed', '--output-dir', artifact/'quantization',
                '--count', '1000', '--model-name', 'yolo11m',
                '--calibration-manifest', resolve(config['calibration_manifest'])]
        for data in (baseline.OUT/'data.yaml', baseline.ADDVERB_VAL, baseline.ADDVERB_TEST, baseline.LOCO/'data.yaml'):
            args += ['--exclude-data', data]
        command(args)
    original = read_json(resolve(config['calibration_manifest']))
    current = read_json(artifact/'quantization/quantization_manifest.json')
    if [(r['image'],r['sha256']) for r in current['samples']] != [(r['image'],r['sha256']) for r in original['samples']]:
        raise RuntimeError('11s/11m의 보정 이미지 또는 순서가 다릅니다.')
    verify_protected(config)
    state(config, 'quantized', int8_model=str(quantized))


def compare(config):
    """선택을 마친 뒤 같은 Test로 PT/INT8 정확도, 같은150장으로 CPU 속도 비교.

11s 정확도는 동일 모델 해시·설정으로 이미 끝낸 고정 Test 결과를 재사용한다.
11m은 같은 평가 코드로 새로 평가한다. 속도는 두 모델을 이번 시점에 재측정한다.
CPU 자원 제한이나 GPU PT 속도를 섞지 않는다.
"""
    run = configure(config)
    report = resolve(config['report_dir'])
    artifact = resolve(config['artifact_dir'])
    selected = Path(read_json(run/'fair_summary.json')['selected_weight'])
    reference = Path(read_json(resolve(config['baseline_summary']))['selected_weight'])
    int8 = artifact/'quantization/yolo11m_int8_openvino_model'
    state(config, 'evaluating_cpu')
    old = read_json(resolve(config['baseline_cpu_accuracy']))
    if old['results']['pt_cpu']['sha256']['epoch22.pt'] != audit.digest(reference):
        raise RuntimeError('11s CPU 평가의 원본 가중치가 다릅니다.')
    for name, digest in old['results']['ov_int8_cpu']['sha256'].items():
        if audit.digest(resolve(config['baseline_int8'])/name) != digest:
            raise RuntimeError('11s INT8 평가의 원본 모델이 다릅니다.')
    if not (report/'accuracy/summary.json').exists():
        args = [sys.executable, ROOT/'scripts/validate_openvino.py', '--source', selected,
                '--model-dir', int8, '--ros-source', resolve(config['ros_source']),
                '--output-dir', report/'accuracy', '--int8', '--cpu-only']
        for domain, data in (('aihub', baseline.OUT/'data.yaml'), ('addverb', baseline.ADDVERB_TEST), ('loco', baseline.LOCO/'data.yaml')):
            args += ['--data', f'{domain}={data}']
        command(args)
    new = read_json(report/'accuracy/summary.json')
    if (set(new['results']) != {'pt_cpu','ov_int8_cpu'}
            or any(set(v['domains']) != {'aihub','addverb','loco'} for v in new['results'].values())):
        raise RuntimeError('11m CPU Test 평가가 미완료입니다.')
    if old['settings'] != new['settings']:
        raise RuntimeError('11s/11m CPU 정확도 평가 설정이 다릅니다.')
    state(config, 'benchmarking_cpu')
    for name, pt, ir in (('yolo11s', reference, resolve(config['baseline_int8'])), ('yolo11m', selected, int8)):
        output = report/f'{name}_speed.json'
        if not output.exists():
            command([sys.executable, ROOT/'scripts/benchmark_openvino.py', '--source', pt,
                     '--models', artifact/'export', '--int8-model', ir,
                     '--samples', resolve(config['speed_samples']), '--ros-source', resolve(config['ros_source']),
                     '--output', output, '--cpu-int8-only'])
        speed = read_json(output)
        if (set(speed['models']) != {'pt_cpu','ov_int8_cpu'}
                or any(len(v['ms']) != 450 for v in speed['models'].values())):
            raise RuntimeError(f'속도 측정 일부만 저장되어 완료로 처리하지 않습니다: {output}')
    verify_protected(config)
    state(config, 'complete', baseline_unchanged=True)


def compare_pt(config):
    """원본 PT끼리만 비교하며 변환·양자화 도구는 호출하지 않는다.

체크포인트는 기존 세 Validation 평균 규칙으로 선택한다. 11m Test는 그 뒤
완료한 고정 Test 결과를 재사용하고, 11s는 현재 환경에서 같은 score 함수로
다시 평가하여 과거 환경 차이를 줄인다. Test 성능으로 선택 epoch를 바꾸지 않는다.
속도는 두 모델 모두 현재 개발 PC의 CPU에서 동일 150장/3회로 새로 측정한다.
"""
    run = configure(config)
    verify_protected(config)
    report_dir = resolve(config['report_dir'])
    target = report_dir/'pt_comparison.json'
    summary = read_json(run/'fair_summary.json')
    reference = read_json(resolve(config['baseline_summary']))
    candidate = config.get('model_name', 'yolo11m')
    models = {'yolo11s':Path(reference['selected_weight']), candidate:Path(summary['selected_weight'])}
    control = read_json(resolve(config['control_summary'])) if config.get('control_summary') else None
    if control:
        # 튜닝 전 11m을 함께 평가해야 모델 크기 효과와 옵션 변경 효과를 구분할 수 있다.
        # 기존 모델의 가중치/보고서를 수정하지 않고 새 실험 폴더에 결과를 저장한다.
        models['yolo11m_control'] = Path(control['selected_weight'])
    result = dict(scope='PT-only comparison; INT8 deferred by user; no deployment replacement',
        selection='세 실사 Validation mAP50 동일 가중 평균, Test로 선택하지 않음',
        accuracy_protocol='동일 score 함수: GPU0 / imgsz640 / batch32 / 기본 Detection Validation 설정',
        speed_protocol='개발 PC CPU / batch1 / 640 / rectFalse / conf0.25 / 고정150장×3회 / 전후처리 포함',
        source_score_sha256=audit.digest(ROOT/'scripts/compare_coco_synthetic_real_v3.py'),
        models={})
    old_result = read_json(target) if target.exists() else None
    for name, weight in models.items():
        selection = reference if name=='yolo11s' else control if name=='yolo11m_control' else summary
        entry = dict(weight=str(weight), sha256=audit.digest(weight),
                     selected_epoch=selection['selected_epoch'], test={})
        if old_result and old_result['models'].get(name,{}).get('sha256') == entry['sha256']:
            entry = old_result['models'][name]
        result['models'][name] = entry
        for domain, data in (('aihub', baseline.OUT/'data.yaml'), ('addverb', baseline.ADDVERB_TEST), ('loco', baseline.LOCO/'data.yaml')):
            if domain not in entry['test']:
                state(config, 'comparing_pt_accuracy', comparing_model=name, evaluation_domain=domain,
                      int8_deferred=True)
                entry['test'][domain] = summary['test'][domain] if name==candidate else baseline.score(weight, data, 'test')
                write_json(target, result)
    # 정확도 평가와 CPU 벤치마크를 병행하지 않아 부하로 속도가 왜곡되는 것을 줄인다.
    import torch
    gc.collect()
    torch.cuda.empty_cache()
    for name, weight in models.items():
        state(config, 'benchmarking_pt_cpu', comparing_model=name, int8_deferred=True)
        output = report_dir/f'{name}_pt_speed.json'
        if not output.exists():
            command([sys.executable, ROOT/'scripts/benchmark_openvino.py', '--source', weight,
                '--models', resolve(config['artifact_dir'])/'export', '--samples', resolve(config['speed_samples']),
                '--ros-source', resolve(config['ros_source']), '--output', output, '--pt-only'])
        speed = read_json(output)
        if (speed['source_sha256'] != result['models'][name]['sha256']
                or set(speed['models']) != {'pt_cpu'} or len(speed['models']['pt_cpu']['ms']) != 450):
            raise RuntimeError(f'PT 속도 측정이 미완료이거나 다른 모델입니다: {name}')
        result['models'][name]['cpu_speed'] = {key:speed['models']['pt_cpu'][key] for key in ('mean_ms','median_ms','p95_ms','fps')}
        write_json(target, result)
    speed_s = read_json(report_dir/'yolo11s_pt_speed.json')
    for name in models:
        speed_m = read_json(report_dir/f'{name}_pt_speed.json')
        for key in ('settings','count','repeats','warmup','logical_cpus','torch_threads','opencv_threads','torch','platform'):
            if speed_s[key] != speed_m[key]:
                raise RuntimeError(f'PT 속도 측정 조건이 다릅니다: {name}/{key}')
        if [row['image'] for row in speed_s['models']['pt_cpu']['results']] != [row['image'] for row in speed_m['models']['pt_cpu']['results']]:
            raise RuntimeError(f'PT 모델의 속도 측정 이미지/순서가 다릅니다: {name}')
    verify_protected(config)
    state(config, 'pt_comparison_complete', int8_deferred=True, baseline_unchanged=True)


def write_report(config):
    """완료한 사실만 TXT와 기존 프로젝트 보고서의 전용 블록에 반영한다."""
    report = resolve(config['report_dir'])
    candidate = config.get('model_name', 'yolo11m')
    report.mkdir(parents=True, exist_ok=True)
    progress = resolve(config['output'])/'status.json'
    current = read_json(progress) if progress.exists() else {'stage':'not_started'}
    lines = [('YOLO11s / YOLO11m 원본 PT 비교 (INT8 보류)' if config.get('defer_int8')
              else 'YOLO11s / YOLO11m 동일 조건 및 INT8 CPU 비교'), '',
        f'상태: {current["stage"]} / 완료 epoch: {current.get("epoch_completed",0)}/30',
        'COCO YOLO11m부터 새 학습. 기존 11s 가중치·전달본 보존.',
        '동일 Train27,165회 노출(고유26,111장), 입력640, batch32, AdamW lr0=0.0005,',
        '30epoch, seed42, Mosaic0.5, close_mosaic5. 실제 11s args.yaml 재사용.',
        '기존과 같이 세 실사 Validation mAP50 평균으로 epoch 선택. Test로 선택하지 않음.',
        ('사용자 요청으로 INT8 변환 보류. 현재는 원본 PT 정확도·CPU 속도 비교만 수행.' if config.get('defer_int8')
         else 'INT8은 11s의 같은 Train1000장/순서로 보정. 실제 IPC 속도는 미측정.'),
        '학습 batch32 유지, 미사용 CUDA 캐시만 batch 종료 후 반환(공유RAM 페이징 완화).',
        '단일 seed/과거 Test 반복 사용/과거 Python 환경 완전 동일성 미확인 한계.', '']
    if current.get('error'):
        lines += ['중단 사유: '+current['error'], '']
    if config.get('training_overrides'):
        lines[0] = config['experiment_title']
        lines += ['단일 변경: warmup_bias_lr 0.1 → 0.0. lr0=0.0005 및 나머지 조건 유지.',
                  '동일 COCO11m부터 새 학습. 기존 11m 학습 완료 모델을 이어받지 않음.',
                  '대조군: 기존 11m(warmup0.1) 및 11s. 새 실험 폴더에만 저장.',
                  '기존 11m의 중간 재개 이력으로 난수 경로까지 동일하지는 않음. 단일seed 인과 확정 불가.', '']
    pt_path = report/'pt_comparison.json'
    if pt_path.exists():
        pt = read_json(pt_path)
        lines += ['원본 PT 고정 Test 비교 (GPU0 / 640 / batch32, 세 Validation으로 epoch 선택):',
                  '도메인 | 11s P / R / AP50 | 11m P / R / AP50 | AP50 차이(%p)']
        for domain in ('aihub','addverb','loco'):
            entries = [pt['models'].get(name,{}).get('test',{}).get(domain,{}).get('overall') for name in ('yolo11s',candidate)]
            rendered = ['진행중' if item is None else ' / '.join(f'{item[k]:.5f}' for k in ('precision','recall','map50')) for item in entries]
            delta = '진행중' if any(item is None for item in entries) else f'{(entries[1]["map50"]-entries[0]["map50"])*100:+.3f}'
            lines.append(domain+' | '+' | '.join(rendered)+' | '+delta)
        if 'yolo11m_control' in pt['models']:
            lines += ['', '튜닝 효과: 도메인 | 기존11m AP50 | warmup0.0 AP50 | 차이(%p)']
            for domain in ('aihub','addverb','loco'):
                entries = [pt['models'].get(name,{}).get('test',{}).get(domain,{}).get('overall')
                           for name in ('yolo11m_control','yolo11m')]
                if all(item is not None for item in entries):
                    lines.append(f'{domain} | {entries[0]["map50"]:.5f} | {entries[1]["map50"]:.5f} | {(entries[1]["map50"]-entries[0]["map50"])*100:+.3f}')
                else:
                    lines.append(domain+' | 진행중')
        for name, entry in pt['models'].items():
            lines.append(f'{name}: 선택 epoch {entry["selected_epoch"]}, {entry["weight"]}')
            if entry.get('cpu_speed'):
                speed = entry['cpu_speed']
                lines.append(f'  PT CPU: {speed["mean_ms"]:.2f}ms / P95 {speed["p95_ms"]:.2f}ms / {speed["fps"]:.2f}FPS')
        lines += ['클래스별 P/R/AP50/AP50-95 및 모델 해시: pt_comparison.json.',
                  'P/R은 F1 최대 지점의 값이며 운영 conf0.25에서의 P/R이 아님.', '']
    new_path = report/'accuracy/summary.json'
    if new_path.exists():
        old = read_json(resolve(config['baseline_cpu_accuracy']))
        new = read_json(new_path)
        lines += ['고정 Test mAP50 (CPU / 640 / batch1 / rect=False):',
                  '도메인 | 11s PT | 11s INT8 | 11m PT | 11m INT8']
        for domain in ('aihub','addverb','loco'):
            vals = [r['results'].get(variant,{}).get('domains',{}).get(domain,{}).get('map50')
                    for r in (old,new) for variant in ('pt_cpu','ov_int8_cpu')]
            lines.append(domain+' | '+' | '.join('진행중' if v is None else f'{v:.5f}' for v in vals))
        lines += ['', '전체/클래스별 P/R/AP50/AP50-95는 accuracy/summary.json.',
                  '11s 기준은 같은 조건의 완료된 CPU 평가를 재사용. P/R은 F1최대 지점 값이며 conf0.25 값이 아님.', '']
    for name in ('yolo11s','yolo11m'):
        path = report/f'{name}_speed.json'
        if path.exists():
            speed = read_json(path)
            lines += [f'{name} CPU 단독 속도(개발 PC, IPC 아님):']
            for variant, metrics in speed['models'].items():
                lines.append(f'  {variant}: {metrics["mean_ms"]:.2f}ms / P95 {metrics["p95_ms"]:.2f}ms / {metrics["fps"]:.2f}FPS')
    lines += ['', '속도는 실사150장×3회, 전처리/NMS 포함, 파일 읽기/워밍업/카메라/거리/추적 제외.',
              '기존 모델을 자동 교체하지 않음. 실제 IPC 속도/발열/장시간 안정성은 별도 확인.',
              f'신규 학습: {resolve(config["output"])/config["run_name"]}']
    # 과거11m config의 기본 동작/파일명을 그대로 두면서 새 실험만 이름을 바꾼다.
    rendered = '\n'.join(lines)+'\n'
    if candidate != 'yolo11m':
        rendered = rendered.replace('YOLO11m', 'YOLO'+candidate[4:]).replace('yolo11m', candidate).replace('11m', candidate[4:])
    (report/'결과.txt').write_text(rendered, encoding='utf-8')
    target = ROOT/'reports/project_report.md'
    marker = config.get('report_marker', 'YOLO11M_COMPARISON_V1')
    start, end = f'<!-- {marker}_START -->', f'<!-- {marker}_END -->'
    block = '\n'.join([start, ('## YOLO11m 동일 조건 PT 비교 (INT8 보류)' if config.get('defer_int8')
                              else '## YOLO11m 동일 조건 학습·INT8 비교'), '',
        '- 기존11s 보존. COCO YOLO11m에서 동일 Train/640/30epoch/batch32/AdamW/seed42로 신규 학습.',
        ('- 세 Validation 평균으로 선택 후 고정 Test·PT CPU 속도 비교. 사용자 요청으로 INT8 변환 보류.' if config.get('defer_int8')
         else '- 세 Validation 평균으로 선택 후 고정 Test. 같은 Train1000장으로 INT8 보정·CPU 속도 비교.'),
        f'- 현재 단계: {current["stage"]}, 완료 epoch {current.get("epoch_completed",0)}/30.',
        '- 실제 IPC가 아닌 개발 PC 측정. 과거 전체 환경의 bitwise 동일성/단일seed/Test 재사용 한계.',
        f'- 상세 결과: `{report/"결과.txt"}`, 진행 상태: `{progress}`.', end])
    if config.get('training_overrides'):
        block = block.replace('## YOLO11m 동일 조건 PT 비교 (INT8 보류)', '## '+config['experiment_title'])
        block = block.replace(end, '- 기존11m 대비 warmup_bias_lr만 0.1→0.0. 기존11m/11s 및 전달본 보존.\n'+end)
    if candidate != 'yolo11m':
        block = block.replace('YOLO11m', 'YOLO'+candidate[4:]).replace('11m', candidate[4:])
    original = target.read_text(encoding='utf-8')
    if start in original:
        before, rest = original.split(start,1)
        _, after = rest.split(end,1)
        content = before+block+after
    else:
        content = original.rstrip()+'\n\n'+block+'\n'
    target.write_text(content, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['prepare','train','select','convert','compare','pt','report','all'])
    parser.add_argument('--config', default='configs/yolo11m_comparison_v1.yaml')
    parser.add_argument('--resume', action='store_true', help='중단된 last.pt에서 원래 30 epoch 학습을 이어간다')
    args = parser.parse_args()
    if args.resume and args.stage not in ('train', 'all'):
        parser.error('--resume은 train 또는 all 단계에서만 사용합니다.')
    config = yaml.safe_load(resolve(args.config).read_text(encoding='utf-8'))
    configure(config)
    # 학습 프로세스 동안만 자동 절전을 방지한다. 전원 계획/모니터 설정은 변경하지 않는다.
    if os.name == 'nt' and args.stage in ('all', 'pt', 'train'):
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    stages = dict(prepare=prepare, train=train, select=select, convert=convert, compare=compare,
                  pt=lambda c: (select(c), compare_pt(c)), report=write_report)
    try:
        all_stages = ('prepare','train','pt') if config.get('defer_int8') else ('prepare','train','select','convert','compare')
        for stage in (all_stages if args.stage=='all' else (args.stage,)):
            if stage == 'train':
                train(config, resume=args.resume)
            else:
                stages[stage](config)
        if args.stage=='all':
            print('COMPLETE: YOLO11m train / comparison; INT8 deferred='+str(bool(config.get('defer_int8'))), flush=True)
    except BaseException as error:
        state(config, 'failed', epoch_completed=completed_epochs(configure(config)),
              error=f'{type(error).__name__}: {error}')
        raise
    finally:
        if os.name == 'nt' and args.stage in ('all', 'pt', 'train'):
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
