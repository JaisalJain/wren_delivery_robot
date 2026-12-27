// Small behaviour tree nodes that let the robot step aside for people and then carry on to where it was going.
//
//   WhereTo       puts the end of the path that people_ahead gives out on /step_aside into {target}, and {goal} when there is none.
//                 While somebody stands on the goal, {target} is the place before it that comes on /wait_before_goal. It fails when
//                 the robot is there, so waiting for them counts like any other way that is blocked. Tells the goal on /drive_goal.
//   PathAside     takes that path as it is. Fails when there is none.
//   PathLeadsTo   succeeds when the present path ends at {target}
//   UntilArrived  goes round a drive. A drive that ends somewhere else than at {goal} has only led aside: it waits there until
//                 there is a path that leads on, and drives again. So standing aside can never be reported as an arrival. When
//                 the smoother says on /cannot_turn that somebody stands too near for a turn and there is no room for it elsewhere,
//                 the drive has failed, like one without a path.
#include <cmath>
#include <map>
#include <memory>
#include <string>

#include <behaviortree_cpp/action_node.h>
#include <behaviortree_cpp/bt_factory.h>
#include <behaviortree_cpp/condition_node.h>
#include <behaviortree_cpp/decorator_node.h>
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <nav2_util/robot_utils.hpp>
#include <nav_msgs/msg/path.hpp>
#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/empty.hpp>
#include <tf2_ros/buffer.h>

using geometry_msgs::msg::PoseStamped;
using nav_msgs::msg::Path;

namespace hotel_navigation
{

double apart(const PoseStamped & a, const PoseStamped & b)
{
  return std::hypot(a.pose.position.x - b.pose.position.x, a.pose.position.y - b.pose.position.y);
}

// The latest word on a topic, if it is fresh. One subscription for the whole tree.
template<class Message = Path>
class Request
{
public:
  static std::shared_ptr<Request> of(const BT::NodeConfig & config, const std::string & topic = "/step_aside")
  {
    static std::map<std::string, std::weak_ptr<Request>> all;
    auto request = all[topic].lock();
    if (!request) {
      request = std::make_shared<Request>(config.blackboard->get<rclcpp::Node::SharedPtr>("node"), topic);
      all[topic] = request;
    }
    return request;
  }

  Request(rclcpp::Node::SharedPtr node, const std::string & topic)
  : node_(node), group_(node->create_callback_group(rclcpp::CallbackGroupType::MutuallyExclusive, false))
  {
    executor_.add_callback_group(group_, node->get_node_base_interface());
    rclcpp::SubscriptionOptions options;
    options.callback_group = group_;
    listener_ = node->create_subscription<Message>(
      topic, 1, [this](const Message & m) {last_ = m; at_ = node_->now();}, options);
  }

  bool fresh(double seconds = 0.8)
  {
    executor_.spin_some();
    return at_.nanoseconds() != 0 && (node_->now() - at_).seconds() <= seconds;
  }

  // Nobody listens between two drives, so what was said last in the one before still waits to be read, and would seem new
  void forget()
  {
    executor_.spin_some();
    at_ = rclcpp::Time(0, 0, RCL_ROS_TIME);
  }

  bool get(Path & path)
  {
    if (!fresh()) {
      return false;
    }
    path = last_;
    return !path.poses.empty();
  }

private:
  rclcpp::Node::SharedPtr node_;
  rclcpp::CallbackGroup::SharedPtr group_;
  rclcpp::executors::SingleThreadedExecutor executor_;
  typename rclcpp::Subscription<Message>::SharedPtr listener_;
  Message last_;
  rclcpp::Time at_{0, 0, RCL_ROS_TIME};
};

class WhereTo : public BT::SyncActionNode
{
public:
  WhereTo(const std::string & name, const BT::NodeConfig & config)
  : BT::SyncActionNode(name, config), aside_(Request<>::of(config)), before_goal_(Request<>::of(config, "/wait_before_goal")),
    tf_(config.blackboard->get<std::shared_ptr<tf2_ros::Buffer>>("tf_buffer")),
    tell_(config.blackboard->get<rclcpp::Node::SharedPtr>("node")->create_publisher<PoseStamped>(
        "/drive_goal", rclcpp::QoS(1).transient_local())) {}

  static BT::PortsList providedPorts()
  {
    return {BT::InputPort<PoseStamped>("goal"), BT::OutputPort<PoseStamped>("target"),
      BT::OutputPort<std::string>("goal_checker", "exact at the goal, easy-going anywhere else"),
      BT::InputPort<std::string>("robot_base_frame", "base_footprint", "the robot's frame")};
  }

  BT::NodeStatus tick() override
  {
    PoseStamped goal, here;
    if (!getInput("goal", goal)) {
      return BT::NodeStatus::FAILURE;
    }
    tell_->publish(goal);
    PoseStamped target = goal;
    std::string checker = "goal_checker", frame = "base_footprint";
    getInput("robot_base_frame", frame);
    Path way;
    if (aside_->get(way)) {
      target = way.poses.back();
      checker = "aside_checker";
    } else if (before_goal_->get(way) && apart(way.poses.front(), goal) < 0.02) {       // not one for an earlier goal
      target = way.poses.back();
      checker = "aside_checker";
      if (!nav2_util::getCurrentPose(here, *tf_, goal.header.frame_id, frame, 0.2) || apart(here, target) < 0.15) {
        return BT::NodeStatus::FAILURE;
      }
    }
    setOutput("target", target);
    setOutput("goal_checker", checker);
    return BT::NodeStatus::SUCCESS;
  }

private:
  std::shared_ptr<Request<>> aside_, before_goal_;
  std::shared_ptr<tf2_ros::Buffer> tf_;
  rclcpp::Publisher<PoseStamped>::SharedPtr tell_;
};

class PathAside : public BT::SyncActionNode
{
public:
  PathAside(const std::string & name, const BT::NodeConfig & config)
  : BT::SyncActionNode(name, config), request_(Request<>::of(config)) {}

  static BT::PortsList providedPorts() {return {BT::OutputPort<Path>("path")};}

  BT::NodeStatus tick() override
  {
    Path aside;
    if (!request_->get(aside)) {
      return BT::NodeStatus::FAILURE;
    }
    setOutput("path", aside);
    return BT::NodeStatus::SUCCESS;
  }

private:
  std::shared_ptr<Request<>> request_;
};

class PathLeadsTo : public BT::ConditionNode
{
public:
  PathLeadsTo(const std::string & name, const BT::NodeConfig & config)
  : BT::ConditionNode(name, config) {}

  static BT::PortsList providedPorts()
  {
    return {BT::InputPort<Path>("path"), BT::InputPort<PoseStamped>("target")};
  }

  BT::NodeStatus tick() override
  {
    Path path;
    PoseStamped target;
    const bool same = getInput("path", path) && getInput("target", target) && !path.poses.empty() && apart(path.poses.back(), target) < 0.06;
    return same ? BT::NodeStatus::SUCCESS : BT::NodeStatus::FAILURE;
  }
};

class UntilArrived : public BT::DecoratorNode
{
public:
  UntilArrived(const std::string & name, const BT::NodeConfig & config)
  : BT::DecoratorNode(name, config), cannot_turn_(Request<std_msgs::msg::Empty>::of(config, "/cannot_turn")),
    tf_(config.blackboard->get<std::shared_ptr<tf2_ros::Buffer>>("tf_buffer")) {}

  static BT::PortsList providedPorts()
  {
    return {BT::InputPort<PoseStamped>("goal"), BT::InputPort<Path>("path"),
      BT::InputPort<std::string>("robot_base_frame", "base_footprint", "the robot's frame")};
  }

  BT::NodeStatus tick() override
  {
    setStatus(BT::NodeStatus::RUNNING);
    if (aside_) {
      PoseStamped here;
      Path path;
      if (!locate(here) || !getInput("path", path)) {
        return fail();
      }
      if (path.poses.empty() || apart(path.poses.back(), here) < 0.15) {
        return BT::NodeStatus::RUNNING;
      }
      aside_ = false;
    }
    if (child_node_->status() == BT::NodeStatus::IDLE) {        // a new drive
      cannot_turn_->forget();
    } else if (cannot_turn_->fresh(0.3)) {
      return fail();
    }
    const auto drive = child_node_->executeTick();
    if (drive == BT::NodeStatus::SUCCESS) {
      resetChild();
      PoseStamped here, goal;
      if (!locate(here) || !getInput("goal", goal)) {
        return fail();
      }
      if (apart(here, goal) < 0.10) {
        return BT::NodeStatus::SUCCESS;
      }
      aside_ = true;
      return BT::NodeStatus::RUNNING;
    }
    return drive == BT::NodeStatus::FAILURE ? fail() : BT::NodeStatus::RUNNING;
  }

  void halt() override
  {
    aside_ = false;
    BT::DecoratorNode::halt();
  }

private:
  bool locate(PoseStamped & here)
  {
    PoseStamped goal;
    std::string frame = "base_footprint";
    getInput("robot_base_frame", frame);
    return getInput("goal", goal) && nav2_util::getCurrentPose(here, *tf_, goal.header.frame_id, frame, 0.2);
  }

  BT::NodeStatus fail()
  {
    aside_ = false;
    resetChild();
    return BT::NodeStatus::FAILURE;
  }

  std::shared_ptr<Request<std_msgs::msg::Empty>> cannot_turn_;
  std::shared_ptr<tf2_ros::Buffer> tf_;
  bool aside_{false};
};

}  // namespace hotel_navigation

BT_REGISTER_NODES(factory)
{
  factory.registerNodeType<hotel_navigation::WhereTo>("WhereTo");
  factory.registerNodeType<hotel_navigation::PathAside>("PathAside");
  factory.registerNodeType<hotel_navigation::PathLeadsTo>("PathLeadsTo");
  factory.registerNodeType<hotel_navigation::UntilArrived>("UntilArrived");
}
