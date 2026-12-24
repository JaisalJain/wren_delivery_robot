cmake_minimum_required(VERSION 3.20)
project(hotel_layout)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

ament_python_install_package(${PROJECT_NAME})

ament_package()
