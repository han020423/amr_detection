#!/bin/bash
# WSL 미러 네트워크에서 프로세스 간 ROS 통신이 되는 설정 찾기(domain 62). 보내기 1개 + 받기 1개, 받은 수.
source /opt/ros/jazzy/setup.bash
PROF=~/vlm/.cache/ros2_link/fastdds_ethernet.xml
run() {
  name=$1; shift
  env -i HOME="$HOME" PATH=/usr/bin:/bin bash -c "source /opt/ros/jazzy/setup.bash; export ROS_DOMAIN_ID=62 $*;
  python3 -c \"
import rclpy, time
from std_msgs.msg import String
rclpy.init(); n = rclpy.create_node('tx'); p = n.create_publisher(String, '/dds_test', 10)
end = time.time() + 8
while time.time() < end:
    p.publish(String(data='x')); rclpy.spin_once(n, timeout_sec=0.05)
\" &
  sleep 1
  python3 -c \"
import rclpy, time
from std_msgs.msg import String
rclpy.init(); n = rclpy.create_node('rx'); c = [0]
n.create_subscription(String, '/dds_test', lambda m: c.__setitem__(0, c[0] + 1), 10)
end = time.time() + 5
while time.time() < end: rclpy.spin_once(n, timeout_sec=0.05)
print('$name', c[0])
\"
  wait"
}
run "기본(SUBNET)" ""
run "LOCALHOST" "ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST"
run "LOCALHOST+peer127" "ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS_STATIC_PEERS=127.0.0.1"
run "프로필" "FASTRTPS_DEFAULT_PROFILES_FILE=$PROF FASTDDS_DEFAULT_PROFILES_FILE=$PROF"
run "프로필+LOCALHOST" "FASTRTPS_DEFAULT_PROFILES_FILE=$PROF FASTDDS_DEFAULT_PROFILES_FILE=$PROF ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST RMW_IMPLEMENTATION=rmw_fastrtps_cpp"
run "프로필+LOCALHOST+peer" "FASTRTPS_DEFAULT_PROFILES_FILE=$PROF FASTDDS_DEFAULT_PROFILES_FILE=$PROF ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS_STATIC_PEERS=127.0.0.1 RMW_IMPLEMENTATION=rmw_fastrtps_cpp"
