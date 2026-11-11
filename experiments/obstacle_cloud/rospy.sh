#!/bin/bash
source /opt/ros/jazzy/setup.bash
source ~/amr_vision_int8_wbf_rag_ws/install/setup.bash
export PYTHONPATH=/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision:$PYTHONPATH
cd /tmp
exec python3 "$@"
