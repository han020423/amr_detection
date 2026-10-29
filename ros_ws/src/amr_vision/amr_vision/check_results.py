"""IPC 측 결과 구독 검사. 실제 수신한 메시지만 기록하며 테스트 영상을 생성하지 않음.

예: ros2 run amr_vision check_results --frames 30 --timeout 30 --output check.json
관측 프레임 수/추적 ID/유효 거리/시각과 출력 지연을 확인한다. 수신 성공은
탐지 정답률/센서 정확도/실시간 안전성 검증을 뜻하지 않는다.
"""
import argparse
import json
import math
from pathlib import Path
import time
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy
from amr_vision_msgs.msg import TrackedObjectArray
from sensor_msgs.msg import Image
from cv_bridge import CvBridge
import cv2

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=30)
    parser.add_argument("--timeout", type=float, default=30.)
    parser.add_argument("--topic", default="/amr/vision/objects")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--image-output", type=Path, help="실제 확인용 영상 토픽의 첫 프레임 PNG 저장")
    args, ros_args = parser.parse_known_args()
    if args.frames <= 0 or args.timeout <= 0: parser.error("frames/timeout은 양수")
    rclpy.init(args=ros_args)
    node = Node("amr_vision_result_check")
    records = []
    saved_image = []
    def image_received(msg):
        # 모의 사진을 만들지 않는다. 노드가 실제 RGB에 표시한 영상만 저장한다.
        if saved_image: return
        args.image_output.parent.mkdir(parents=True, exist_ok=True)
        image = CvBridge().imgmsg_to_cv2(msg, desired_encoding="bgr8")
        if not cv2.imwrite(str(args.image_output), image): raise OSError("확인 영상 저장 실패")
        saved_image.append(dict(path=str(args.image_output), frame_id=msg.header.frame_id,
            stamp_sec=msg.header.stamp.sec, stamp_nanosec=msg.header.stamp.nanosec,
            width=msg.width, height=msg.height))
    image_subscription = None
    if args.image_output:
        image_subscription = node.create_subscription(Image, "/amr/vision/image_annotated", image_received,
            QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE))
    def received(msg):
        objects = [{"class_id": o.class_id, "class_name": o.class_name, "confidence": float(o.confidence),
                    # ROS 고정 길이 float 배열은 NumPy float32를 포함하므로 JSON용 Python float로 변환.
                    "box_xyxy": [float(v) for v in o.bbox_xyxy], "track_id": o.track_id, "track_status": o.track_status,
                    "distance_valid": o.distance_valid, "depth_z_m": float(o.depth_z_m) if o.distance_valid and math.isfinite(o.depth_z_m) else None,
                    "depth_status": o.depth_status} for o in msg.objects]
        records.append(dict(session_id=msg.session_id, sequence=msg.frame_sequence,
            stamp_sec=msg.header.stamp.sec, stamp_nanosec=msg.header.stamp.nanosec, frame_id=msg.header.frame_id,
            processing_ms=float(msg.processing_ms), source_age_ms=float(msg.source_age_ms),
            sync_delta_ms=float(msg.sync_delta_ms), objects=objects))
        print(f"frame{msg.frame_sequence} objects={len(objects)} sync={msg.sync_delta_ms:.2f}ms " +
              " ".join(f"{o['class_name']} ID:{o['track_id']} Z:{o['depth_z_m']}" for o in objects), flush=True)
    subscription = node.create_subscription(TrackedObjectArray, args.topic, received,
        QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE))
    started = time.monotonic()
    try:
        while (len(records) < args.frames or (args.image_output and not saved_image)) and time.monotonic()-started < args.timeout:
            rclpy.spin_once(node, timeout_sec=.2)
    finally:
        node.destroy_node()
        rclpy.shutdown()
    result = dict(received_frames=len(records), requested_frames=args.frames,
                  completed=len(records) >= args.frames and (not args.image_output or bool(saved_image)),
                  actual_ros_messages_only=True, saved_image=saved_image, frames=records)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    if not result["completed"]: raise SystemExit("제한 시간 내 결과 수신 부족. 카메라/노드/status 확인 필요")
