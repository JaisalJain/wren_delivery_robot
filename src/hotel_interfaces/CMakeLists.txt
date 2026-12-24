cmake_minimum_required(VERSION 3.20)
project(hotel_interfaces)

find_package(ament_cmake REQUIRED)
find_package(builtin_interfaces REQUIRED)
find_package(action_msgs REQUIRED)
find_package(rosidl_default_generators REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/DeliveryState.msg"
  "msg/CargoItem.msg"
  "msg/Cargo.msg"
  "srv/SubmitOrder.srv"
  "srv/OrderAction.srv"
  "srv/RobotAction.srv"
  "action/VerifyRoom.action"
  DEPENDENCIES builtin_interfaces action_msgs
)

ament_export_dependencies(rosidl_default_runtime)
ament_package()
