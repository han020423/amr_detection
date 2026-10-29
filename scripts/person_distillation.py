"""동일 YOLO11s 구조의 사람 전용 응답/특징 증류 및 학생 단독 추출.

공식 DistillationModel의 교사 고정·특징 hook·학습기 호환 처리는 재사용한다.
기본 구현은 80클래스 중 최대 점수로 전체 특징을 전달하므로 그대로 쓰지 않는다.
여기서는 실제 names에서 person ID를 찾고, 기존 사람 정답 박스 안에서 교사가
충분히 확신하는 위치만 전달한다. teacher 예측을 라벨 파일로 승격하지 않는다.

교사 person=0, 학생 person=4는 현재 파일에서 확인된 값이지만 코드에 고정하지
않는다. 특징층/stride가 같은 구조에서만 실행하고, 다르면 조용히 보정하지 않는다.
실행 프로그램/SDK 설치 파일은 패치하지 않는다. 이 모듈은 학습 때만 필요하며
export_student로 만든 일반 DetectionModel PT에는 교사/증류 래퍼/hook이 없다.
"""
from __future__ import annotations

from copy import deepcopy
import math
from pathlib import Path
import random

import numpy as np
import torch
from torch import nn
import torch.nn.functional as F

from ultralytics.nn.distill_model import DistillationModel, FeatureHook
from ultralytics.utils.tal import make_anchors


def person_id(names):
    """실제 이름으로 person ID를 찾는다. 누락/중복이면 다른 클래스와 혼동하지 않고 실패."""
    names = dict(enumerate(names)) if isinstance(names, list) else names
    found = [int(key) for key, name in names.items() if name == "person"]
    if len(found) != 1:
        raise ValueError(f"person 이름이 정확히 하나여야 함: {names}")
    return found[0]


def person_weights(logits, teacher_id, student_id, anchors_xy, batch, threshold):
    """사람 GT 내부이면서 교사 person 응답 >=threshold인 anchor만 가중치를 부여한다.

    anchors_xy는 입력 영상 기준의 정규화 좌표(N,2), GT bboxes는 정규화 xywh이다.
    교사가 chair/truck을 잘 찾는다고 그 위치를 증류하지 않는다. GT 누락 위치에서는
    기존 background 학습과 상충하는 새 자동 정답을 만들지 않는 보수적인 파일럿이다.
    교사가 못 찾는 사람도 기존 GT에 의한 지도 학습에서는 그대로 학습된다.
    """
    probability = logits[:, teacher_id].detach().float().sigmoid()
    if anchors_xy.shape != (probability.shape[1], 2):
        raise ValueError("교사 anchor 수/좌표 구조 불일치")
    inside = torch.zeros_like(probability, dtype=torch.bool)
    classes = batch["cls"].view(-1).long()
    indices = batch["batch_idx"].view(-1).long()
    for batch_index in range(probability.shape[0]):
        boxes = batch["bboxes"][(classes == student_id) & (indices == batch_index)].float()
        if not len(boxes):
            continue
        low, high = boxes[:, :2] - boxes[:, 2:] / 2, boxes[:, :2] + boxes[:, 2:] / 2
        membership = ((anchors_xy[None] >= low[:, None]) & (anchors_xy[None] <= high[:, None])).all(-1)
        inside[batch_index] = membership.any(0)
    return probability * inside * (probability >= threshold)


def weighted_mean(values, weights):
    """사람 영역이 없는 batch는 0 손실. 사람 픽셀 수가 많은 batch만 과도하게 지배하지 않음."""
    return (values * weights).sum() / weights.sum().clamp_min(1e-6)


def response_loss(student_logits, teacher_logits, student_id, teacher_id, weights):
    """사람 응답의 Bernoulli KL. 80/5클래스 전체 벡터를 잘못 맞추지 않는다.

    교사 확률과 학생 확률이 같으면 0이다. 교사 자체의 entropy를 빼서 일반 BCE의
    양의 상수항을 '오차'로 착각하지 않는다. FP32로 계산해 AMP log/극단값을 보호한다.
    이것은 박스 정답 복사가 아니라 사람 응답을 보존하는 추가 학습 제약이다.
    """
    target = teacher_logits[:, teacher_id].detach().float().sigmoid().clamp(1e-6, 1 - 1e-6)
    student = student_logits[:, student_id].float()
    if student.shape != target.shape or weights.shape != target.shape:
        raise ValueError("교사/학생 사람 응답 또는 가중치 shape 불일치")
    cross_entropy = F.binary_cross_entropy_with_logits(student, target, reduction="none")
    entropy = -(target * target.log() + (1 - target) * (1 - target).log())
    return weighted_mean((cross_entropy - entropy).clamp_min(0), weights)


def feature_loss(student_features, teacher_features, weights):
    """사람 영역에서만 같은 neck 특징층의 방향을 맞춘다. 학습용 추가 projector는 불필요.

    같은 YOLO11s끼리 비교하므로 채널 수가 같다. 원소 크기를 그대로 MSE로 맞추면
    activation scale에 따라 증류 강도가 달라져 채널 방향의 cosine 거리를 사용한다.
    box 위치 학습은 기존 정답의 일반 detection loss를 유지한다.
    """
    if len(student_features) != len(teacher_features) or not student_features:
        raise ValueError("특징층 개수 불일치")
    sizes = [feat.shape[-2] * feat.shape[-1] for feat in teacher_features]
    parts = torch.split(weights, sizes, dim=1)
    losses = []
    for student, teacher, part in zip(student_features, teacher_features, parts):
        if student.shape != teacher.shape:
            raise ValueError("동일 구조의 특징 shape가 아님")
        student = F.normalize(student.float(), dim=1, eps=1e-6)
        teacher = F.normalize(teacher.detach().float(), dim=1, eps=1e-6)
        difference = (1 - (student * teacher).sum(1)).clamp_min(0).flatten(1)
        losses.append(weighted_mean(difference, part))
    return torch.stack(losses).mean()


class PersonDistillationModel(DistillationModel):
    """교사 person만 전달하는 공식 래퍼 확장. 옵션은 구성 파일에서 명시적으로 설정한다."""
    settings = {"response_weight": .5, "feature_weight": .1, "teacher_person_threshold": .25}

    @classmethod
    def configure(cls, settings):
        """알 수 없는 설정이나 무효 수치를 거부해 증류가 몰래 비활성화되지 않게 한다."""
        values = {key: float(settings[key]) for key in cls.settings}
        if not all(math.isfinite(value) for value in values.values()):
            raise ValueError("증류 설정은 유한해야 함")
        if min(values["response_weight"], values["feature_weight"]) < 0 or not 0 < values["teacher_person_threshold"] < 1:
            raise ValueError("증류 가중치/임계값 범위 오류")
        cls.settings = values

    def __init__(self, teacher_model, student_model):
        # 교사 및 공식 projector 생성이 난수를 소비해 두 arm의 데이터 셔플/증강까지
        # 달라지지 않도록 상태를 복구한다. 동일 seed만 썼다는 주장보다 좁게 검증한다.
        rng = (random.getstate(), np.random.get_state(), torch.get_rng_state(),
               torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None)
        try:
            super().__init__(teacher_model, student_model)
            self.teacher_person_id = person_id(self.teacher_model.names)
            self.student_person_id = person_id(self.student_model.names)
            self.person_settings = dict(type(self).settings)
            teacher_head, student_head = self.teacher_model.model[-1], self.student_model.model[-1]
            if (list(teacher_head.f) != list(student_head.f) or
                    not torch.equal(teacher_head.stride, student_head.stride)):
                raise ValueError("교사/학생의 특징층·stride가 같지 않음")
            # 같은 구조의 특징을 직접 비교한다. 임의 추가 층이 오차를 대신 흡수하지 않음.
            self.projector = nn.ModuleList(nn.Identity() for _ in self.feats_idx[:-1])
            self.last_person_stats = {}
        finally:
            random.setstate(rng[0])
            np.random.set_state(rng[1])
            torch.set_rng_state(rng[2])
            if rng[3] is not None:
                torch.cuda.set_rng_state_all(rng[3])

    @staticmethod
    def head_output(value):
        """실제 YOLO11의 train dict / eval tuple를 처리. 미확인 head 형식은 거부한다."""
        if isinstance(value, tuple):
            value = value[1]
        if not isinstance(value, dict) or "scores" not in value:
            raise ValueError("확인된 YOLO11 head scores 구조가 아님")
        return value

    def loss(self, batch, preds=None):
        """기존 5클래스 지도 손실 + 사람이 있는 위치의 응답/특징 증류 손실."""
        if not self.training:
            # 학습기의 Validator는 학습 loss_items와 같은 shape로 누적 버퍼를
            # 만든다. 부모 구현의 dis_loss=[0]을 그대로 쓰면 학습의 scalar와
            # 충돌한다. 검증에는 교사 손실을 계산하지 않고 scalar 0만 반환한다.
            if preds is None:
                preds = self.student_model(batch["img"])
            regular, items = self.student_model.loss(batch, preds)
            zero = regular.new_zeros(())
            items["dis_loss"] = zero
            return torch.cat([regular, zero.view(1)]), items
        self._teacher_feats.clear()
        self._student_feats.clear()
        with torch.no_grad():
            self.teacher_model(batch["img"])
        preds = self.student_model(batch["img"])
        regular, items = self.student_model.loss(batch, preds)
        teacher_head = self.head_output(self._teacher_feats[self.feats_idx[-1]])
        student_head = self.head_output(self._student_feats[self.feats_idx[-1]])
        teacher_feats = [self._teacher_feats[i] for i in self.feats_idx[:-1]]
        student_feats = [self._student_feats[i] for i in self.feats_idx[:-1]]
        points, strides = make_anchors(teacher_feats, self.teacher_model.model[-1].stride, .5)
        height, width = batch["img"].shape[-2:]
        anchors = (points * strides).float() / points.new_tensor([width, height]).float()
        weights = person_weights(teacher_head["scores"], self.teacher_person_id, self.student_person_id,
                                 anchors, batch, self.person_settings["teacher_person_threshold"])
        response = response_loss(student_head["scores"], teacher_head["scores"],
                                 self.student_person_id, self.teacher_person_id, weights)
        feature = feature_loss(student_feats, teacher_feats, weights)
        extra = self.person_settings["response_weight"] * response + self.person_settings["feature_weight"] * feature
        if not torch.isfinite(extra):
            raise RuntimeError("사람 증류 손실 NaN/Inf")
        items["dis_loss"] = extra.detach()
        self.last_person_stats = {"response": response.detach(), "feature": feature.detach(),
                                  "active_anchors": (weights > 0).sum().detach()}
        return torch.cat([regular, (extra * batch["img"].shape[0]).view(1)]), items


def export_student(source: Path, target: Path):
    """학습 체크포인트에서 일반 YOLO 학생만 새 파일로 저장한다. 기존 파일 덮어쓰기 금지."""
    if target.exists():
        raise FileExistsError(target)
    checkpoint = torch.load(source, map_location="cpu", weights_only=False)
    trained = checkpoint.get("ema") if checkpoint.get("ema") is not None else checkpoint["model"]
    if isinstance(trained, DistillationModel):
        trained._remove_feature_hooks()
        student = deepcopy(trained.student_model)
        settings = getattr(trained, "person_settings", {})
    else:
        student, settings = deepcopy(trained), {}
    # 배포 PT가 학습 모듈을 import하거나 교사/특징 buffer를 필요로 하지 않게 한다.
    for module in student.modules():
        for key, hook in list(module._forward_hooks.items()):
            if isinstance(hook, FeatureHook):
                del module._forward_hooks[key]
    student.criterion = None
    student.eval().half().cpu()
    for parameter in student.parameters():
        parameter.requires_grad = False
    args = dict(checkpoint.get("train_args", {}))
    args.update(distill_model=None, dis=0.0)
    student.args = args
    checkpoint.update(model=student, ema=None, optimizer=None, scaler=None, epoch=-1,
                      train_args=args, person_distillation=settings,
                      training_source=str(source.resolve()))
    target.parent.mkdir(parents=True, exist_ok=True)
    torch.save(checkpoint, target)
    return target
