// Does a drive end when there is no room for its turn, but not because of what was said during an earlier drive?
#include <gtest/gtest.h>

#include <chrono>
#include <memory>
#include <string>
#include <thread>

#include <behaviortree_cpp/bt_factory.h>
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <nav_msgs/msg/path.hpp>
#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/empty.hpp>
#include <tf2_ros/buffer.h>

using std::chrono::milliseconds;

class Driving : public BT::StatefulActionNode
{
public:
  using BT::StatefulActionNode::StatefulActionNode;
  static BT::PortsList providedPorts() {return {};}
  BT::NodeStatus onStart() override {return BT::NodeStatus::RUNNING;}
  BT::NodeStatus onRunning() override {return BT::NodeStatus::RUNNING;}
  void onHalted() override {}
};

TEST(UntilArrived, OnlyWhatIsSaidDuringThisDriveEndsIt)
{
  auto node = std::make_shared<rclcpp::Node>("until_arrived_test");
  auto says = node->create_publisher<std_msgs::msg::Empty>("/cannot_turn", 1);
  BT::BehaviorTreeFactory factory;
  factory.registerFromPlugin(BT_PLUGIN);
  factory.registerNodeType<Driving>("Driving");
  auto blackboard = BT::Blackboard::create();
  blackboard->set("node", node);
  blackboard->set("tf_buffer", std::make_shared<tf2_ros::Buffer>(node->get_clock()));
  blackboard->set("goal", geometry_msgs::msg::PoseStamped());
  blackboard->set("path", nav_msgs::msg::Path());
  auto tree = factory.createTreeFromText(
    R"(<root BTCPP_format="4"><BehaviorTree ID="T"><UntilArrived goal="{goal}" path="{path}"><Driving/></UntilArrived></BehaviorTree></root>)", blackboard);
  for (int k = 0; k < 200 && says->get_subscription_count() == 0; ++k) {
    std::this_thread::sleep_for(milliseconds(20));
  }
  ASSERT_EQ(says->get_subscription_count(), 1u);
  const auto say = [&] {
      says->publish(std_msgs::msg::Empty());
      std::this_thread::sleep_for(milliseconds(100));
    };
  EXPECT_EQ(tree.tickOnce(), BT::NodeStatus::RUNNING);
  say();
  EXPECT_EQ(tree.tickOnce(), BT::NodeStatus::FAILURE);              // no room for this turn
  say();                                                            // the last word on it, which nobody has read yet
  std::this_thread::sleep_for(milliseconds(1000));
  EXPECT_EQ(tree.tickOnce(), BT::NodeStatus::RUNNING);              // the next drive has not been refused by anybody
  EXPECT_EQ(tree.tickOnce(), BT::NodeStatus::RUNNING);
  say();
  EXPECT_EQ(tree.tickOnce(), BT::NodeStatus::FAILURE);
  tree.haltTree();
}

int main(int argc, char ** argv)
{
  testing::InitGoogleTest(&argc, argv);
  rclcpp::init(argc, argv);
  const int result = RUN_ALL_TESTS();
  rclcpp::shutdown();
  return result;
}
