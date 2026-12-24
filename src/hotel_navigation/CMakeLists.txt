cmake_minimum_required(VERSION 3.20)
project(hotel_navigation)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

ament_python_install_package(hotel_navigation)

install(DIRECTORY launch DESTINATION share/${PROJECT_NAME})

ament_package()
