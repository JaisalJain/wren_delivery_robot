cmake_minimum_required(VERSION 3.20)
project(hotel_gazebo)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
add_compile_options(-Wall -Wextra)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(gz_msgs_vendor REQUIRED)
find_package(gz_plugin_vendor REQUIRED)
find_package(gz_sim_vendor REQUIRED)
find_package(gz_transport_vendor REQUIRED)
find_package(gz-msgs10 REQUIRED)
find_package(gz-plugin2 REQUIRED COMPONENTS register)
find_package(gz-sim8 REQUIRED)
find_package(gz-transport13 REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(rclcpp REQUIRED)
find_package(ros_gz_bridge REQUIRED)
find_package(sensor_msgs REQUIRED)

add_executable(base_driver src/base_driver.cpp)
target_link_libraries(base_driver gz-msgs10::gz-msgs10 gz-transport13::gz-transport13)
ament_target_dependencies(base_driver geometry_msgs nav_msgs rclcpp ros_gz_bridge sensor_msgs)

add_executable(bridge src/bridge.cpp)
target_link_libraries(bridge gz-transport13::gz-transport13)
ament_target_dependencies(bridge rclcpp ros_gz_bridge)
install(TARGETS base_driver bridge DESTINATION lib/${PROJECT_NAME})

# Loaded by Gazebo itself; the launch file tells it where to look
add_library(hotel_thing SHARED src/thing.cpp)
target_link_libraries(hotel_thing gz-sim8::core gz-plugin2::register)
add_library(hotel_display SHARED src/display.cpp)
target_link_libraries(hotel_display gz-sim8::core gz-plugin2::register)
install(TARGETS hotel_thing hotel_display DESTINATION lib/${PROJECT_NAME}/plugins)

ament_python_install_package(hotel_gazebo)

install(DIRECTORY launch config DESTINATION share/${PROJECT_NAME})
install(PROGRAMS scripts/battery scripts/check_exterior scripts/check_robot scripts/display scripts/gazebo
  scripts/hotel_world scripts/scene DESTINATION lib/${PROJECT_NAME})

if(BUILD_TESTING)
  find_package(ament_cmake_pytest REQUIRED)
  ament_add_pytest_test(gazebo test/test_gazebo.py)
endif()

ament_package()
