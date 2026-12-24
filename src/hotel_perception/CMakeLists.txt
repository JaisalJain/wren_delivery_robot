cmake_minimum_required(VERSION 3.20)
project(hotel_perception)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

ament_python_install_package(hotel_perception)

install(DIRECTORY launch config DESTINATION share/${PROJECT_NAME})
install(PROGRAMS nodes/verify_room.py nodes/dock_tag.py DESTINATION lib/${PROJECT_NAME})

if(BUILD_TESTING)
  find_package(ament_cmake_pytest REQUIRED)
  ament_add_pytest_test(room_check test/test_room_check.py)
  ament_add_pytest_test(dock_fix test/test_dock_fix.py)
endif()

ament_package()
