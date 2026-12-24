cmake_minimum_required(VERSION 3.20)
project(hotel_delivery)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

ament_python_install_package(hotel_delivery)

install(DIRECTORY launch DESTINATION share/${PROJECT_NAME})

ament_package()
