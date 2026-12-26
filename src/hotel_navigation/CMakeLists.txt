cmake_minimum_required(VERSION 3.20)
project(hotel_navigation)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
  add_compile_options(-Wall -Wextra)
endif()

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)
find_package(rclcpp REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(std_msgs REQUIRED)
find_package(behaviortree_cpp REQUIRED)
find_package(nav2_behavior_tree REQUIRED)
find_package(nav2_util REQUIRED)
find_package(tf2_ros REQUIRED)

foreach(node velocity_smoother gyro_bias)
  add_executable(${node} src/${node}.cpp)
  target_compile_features(${node} PUBLIC cxx_std_17)
  ament_target_dependencies(${node} rclcpp geometry_msgs nav_msgs sensor_msgs std_msgs)
  install(TARGETS ${node} DESTINATION lib/${PROJECT_NAME})
endforeach()

# Nodes for the behaviour tree, loaded by Nav2's bt_navigator
add_library(hotel_navigation_bt SHARED src/step_aside.cpp)
target_compile_features(hotel_navigation_bt PUBLIC cxx_std_17)
target_compile_definitions(hotel_navigation_bt PRIVATE BT_PLUGIN_EXPORT)
ament_target_dependencies(hotel_navigation_bt behaviortree_cpp geometry_msgs nav2_behavior_tree nav2_util nav_msgs rclcpp std_msgs tf2_ros)
install(TARGETS hotel_navigation_bt DESTINATION lib)

ament_python_install_package(hotel_navigation)

install(DIRECTORY behavior_trees config launch maps DESTINATION share/${PROJECT_NAME})
install(PROGRAMS scripts/keepouts scripts/localisation_watch scripts/make_map scripts/people_ahead DESTINATION lib/${PROJECT_NAME})

if(BUILD_TESTING)
  find_package(ament_cmake_pytest REQUIRED)
  ament_add_pytest_test(turning test/test_turning.py TIMEOUT 600)
  ament_add_pytest_test(relocalise test/test_relocalise.py TIMEOUT 300)
endif()

ament_package()
