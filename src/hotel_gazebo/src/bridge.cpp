// The usual Gazebo bridge, configured the usual way (parameter config_file), which in addition repeats its
// subscriptions so that no topic stays silent. See announce.hpp.
#include <chrono>
#include <memory>
#include <string>
#include <vector>

#include <rclcpp/rclcpp.hpp>
#include <ros_gz_bridge/bridge_config.hpp>
#include <ros_gz_bridge/ros_gz_bridge.hpp>

#include "announce.hpp"

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  auto bridge = std::make_shared<ros_gz_bridge::RosGzBridge>();
  const auto topics = ros_gz_bridge::readFromYamlFile(bridge->get_parameter("config_file").as_string());
  const auto repeat = bridge->create_wall_timer(
    std::chrono::seconds(2), [&bridge, &topics] {
      std::vector<std::string> wanted;
      for (const auto & t : topics) {
        // Asking for a camera that nobody watches would make Gazebo draw its pictures
        if (t.direction == ros_gz_bridge::BridgeDirection::GZ_TO_ROS &&
        (!t.is_lazy || bridge->count_subscribers(bridge->get_node_topics_interface()->resolve_topic_name(t.ros_topic_name)) > 0))
        {
          wanted.push_back(t.gz_topic_name);
        }
      }
      hotel_gazebo::announce_again(wanted);
    });
  rclcpp::spin(bridge);
  rclcpp::shutdown();
  return 0;
}
