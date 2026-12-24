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
find_package(gz_transport_vendor REQUIRED)
find_package(gz-msgs10 REQUIRED)
find_package(gz-transport13 REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(rclcpp REQUIRED)
find_package(ros_gz_bridge REQUIRED)
find_package(sensor_msgs REQUIRED)

add_executable(base_driver src/base_driver.cpp)
target_link_libraries(base_driver gz-msgs10::gz-msgs10 gz-transport13::gz-transport13)
ament_target_dependencies(base_driver geometry_msgs nav_msgs rclcpp ros_gz_bridge sensor_msgs)
install(TARGETS base_driver DESTINATION lib/${PROJECT_NAME})

ament_python_install_package(hotel_gazebo)

install(DIRECTORY launch config DESTINATION share/${PROJECT_NAME})
install(PROGRAMS scripts/battery scripts/check_robot DESTINATION lib/${PROJECT_NAME})

ament_package()
