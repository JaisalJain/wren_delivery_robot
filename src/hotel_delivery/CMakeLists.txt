cmake_minimum_required(VERSION 3.20)
project(hotel_delivery)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

ament_python_install_package(hotel_delivery)

install(DIRECTORY launch DESTINATION share/${PROJECT_NAME})
install(PROGRAMS scripts/delivery_manager scripts/web_gateway scripts/fake_robot scripts/room_links
  DESTINATION lib/${PROJECT_NAME})

if(BUILD_TESTING)
  find_package(ament_cmake_pytest REQUIRED)
  foreach(name test_machine test_order_log test_gateway)
    ament_add_pytest_test(${name} test/${name}.py TIMEOUT 300)
  endforeach()
endif()

ament_package()
