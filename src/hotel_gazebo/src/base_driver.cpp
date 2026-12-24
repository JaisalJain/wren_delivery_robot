// What the motor controller and IMU board would do on a real robot: pass speed commands to the wheels and stop when
// they dry up, and report wheel odometry, IMU data and LiDAR scans with honest uncertainties. It also hands out Gazebo's
// true position for tests, and can unplug the LiDAR for them. Everything is stamped with the simulation time Gazebo put on it.
#include <atomic>
#include <chrono>
#include <cmath>
#include <memory>
#include <mutex>
#include <random>
#include <string>

#include <geometry_msgs/msg/pose_stamped.hpp>
#include <geometry_msgs/msg/twist.hpp>
#include <gz/msgs/boolean.pb.h>
#include <gz/msgs/imu.pb.h>
#include <gz/msgs/laserscan.pb.h>
#include <gz/msgs/odometry.pb.h>
#include <gz/msgs/pose.pb.h>
#include <gz/msgs/twist.pb.h>
#include <gz/transport/Node.hh>
#include <nav_msgs/msg/odometry.hpp>
#include <rclcpp/rclcpp.hpp>
#include <ros_gz_bridge/convert.hpp>
#include <sensor_msgs/msg/imu.hpp>
#include <sensor_msgs/msg/laser_scan.hpp>

#include "announce.hpp"

class BaseDriver : public rclcpp::Node
{
public:
  BaseDriver()
  : Node("base_driver")
  {
    timeout_ = declare_parameter("command_timeout", 0.5);
    // Gazebo's wheels are perfect; real ones are not. Defaults for a carefully calibrated base.
    distance_error_ = declare_parameter("odometry.distance_error", 0.005);   // reads this share too far
    turn_error_ = declare_parameter("odometry.turn_error", 0.005);           // and this share too much turning
    pull_ = declare_parameter("odometry.pull", 0.0014);                      // rad per m: tyres 0.05 % unequal
    jitter_ = declare_parameter("odometry.jitter", 0.02);                    // share of the speed, on every reading
    const auto model = declare_parameter("model", "wren");
    offer_commands();
    odom_ = create_publisher<nav_msgs::msg::Odometry>("/wheel/odom", 10);
    imu_ = create_publisher<sensor_msgs::msg::Imu>("/imu/data", 20);
    scan_ = create_publisher<sensor_msgs::msg::LaserScan>("/scan", 10);
    truth_ = create_publisher<geometry_msgs::msg::PoseStamped>("/ground_truth/pose", 10);

    command_ = create_subscription<geometry_msgs::msg::Twist>(
      "/cmd_vel", 1, [this](const geometry_msgs::msg::Twist & msg) {on_command(msg);});
    const std::string pose = "/model/" + model + "/pose";
    gz_.Subscribe("/wheel/odom", &BaseDriver::on_odometry, this);
    gz_.Subscribe("/imu/data", &BaseDriver::on_imu, this);
    gz_.Subscribe("/scan", &BaseDriver::on_scan, this);
    gz_.Subscribe(pose, &BaseDriver::on_pose, this);
    gz_.Advertise("/scan/enable", &BaseDriver::on_lidar_switch, this);
    repeat_ = create_wall_timer(
      std::chrono::seconds(2), [this, pose] {
        hotel_gazebo::announce_again({"/wheel/odom", "/imu/data", "/scan", pose});
        std::lock_guard<std::mutex> lock(mutex_);
        if (!wheels_.HasConnections()) {
          offer_commands();
        }
      });
  }

private:
  // The wheels are a listener inside Gazebo, and their one answer to this offer can be lost as well (see announce.hpp).
  // Then no command would ever reach them. Only an offer from a new node makes them answer again.
  void offer_commands()
  {
    wheels_ = gz::transport::Node::Publisher();
    wheels_node_ = std::make_unique<gz::transport::Node>();
    wheels_ = wheels_node_->Advertise<gz::msgs::Twist>("/cmd_vel");
  }

  void on_command(const geometry_msgs::msg::Twist & msg)
  {
    gz::msgs::Twist out;
    ros_gz_bridge::convert_ros_to_gz(msg, out);
    std::lock_guard<std::mutex> lock(mutex_);
    commanded_at_ = now_;
    moving_ = msg.linear.x != 0.0 || msg.angular.z != 0.0;
    wheels_.Publish(out);
  }

  void on_odometry(const gz::msgs::Odometry & msg)
  {
    {
      std::lock_guard<std::mutex> lock(mutex_);
      now_ = msg.header().stamp().sec() + 1e-9 * msg.header().stamp().nsec();
      if (moving_ && now_ - commanded_at_ > timeout_) {
        wheels_.Publish(gz::msgs::Twist());
        moving_ = false;
        RCLCPP_WARN(get_logger(), "no speed command for %.1f s, stopping", timeout_);
      }
    }
    nav_msgs::msg::Odometry out;
    ros_gz_bridge::convert_gz_to_ros(msg, out);
    add_errors(out);
    // Diagonals of x, y, z, roll, pitch, yaw. The wheels say nothing about movement out of the floor plane, and they
    // cannot roll sideways, so sideways speed is known to be almost zero.
    const double unknown = 1e6;
    const double position[] = {1e-3, 1e-3, unknown, unknown, unknown, 1e-2};
    const double speed[] = {1e-4, 1e-5, unknown, unknown, unknown, 1e-3};
    for (int i = 0; i < 6; ++i) {
      out.pose.covariance[7 * i] = position[i];
      out.twist.covariance[7 * i] = speed[i];
    }
    odom_->publish(out);
  }

  // Measures the movement since the last reading the way slightly imperfect wheels would, and adds it up again.
  void add_errors(nav_msgs::msg::Odometry & odom)
  {
    auto & p = odom.pose.pose.position;
    auto & q = odom.pose.pose.orientation;
    const double t = rclcpp::Time(odom.header.stamp).seconds();
    const double yaw = 2.0 * std::atan2(q.z, q.w);
    if (last_.t >= 0.0 && t > last_.t) {
      const double middle = last_.yaw + std::remainder(yaw - last_.yaw, 2 * M_PI) / 2;
      double ds = (p.x - last_.x) * std::cos(middle) + (p.y - last_.y) * std::sin(middle);
      double dyaw = std::remainder(yaw - last_.yaw, 2 * M_PI);
      dyaw = dyaw * (1.0 + turn_error_ + jitter_ * normal_(random_)) + pull_ * ds;
      ds *= 1.0 + distance_error_ + jitter_ * normal_(random_);
      x_ += ds * std::cos(yaw_ + dyaw / 2);
      y_ += ds * std::sin(yaw_ + dyaw / 2);
      yaw_ += dyaw;
      odom.twist.twist.linear.x = ds / (t - last_.t);
      odom.twist.twist.angular.z = dyaw / (t - last_.t);
    }
    last_ = {t, p.x, p.y, yaw};
    p.x = x_;
    p.y = y_;
    q.z = std::sin(yaw_ / 2);
    q.w = std::cos(yaw_ / 2);
  }

  void on_imu(const gz::msgs::IMU & msg)
  {
    sensor_msgs::msg::Imu out;
    ros_gz_bridge::convert_gz_to_ros(msg, out);
    // This IMU measures no orientation. REP 145 says so with -1; the quaternion only has to be valid.
    out.orientation.w = 1.0;
    out.orientation_covariance[0] = -1.0;
    imu_->publish(out);
  }

  void on_scan(const gz::msgs::LaserScan & msg)
  {
    if (plugged_in_) {
      sensor_msgs::msg::LaserScan out;
      ros_gz_bridge::convert_gz_to_ros(msg, out);
      scan_->publish(out);
    }
  }

  bool on_lidar_switch(const gz::msgs::Boolean & on, gz::msgs::Boolean & done)
  {
    plugged_in_ = on.data();
    RCLCPP_WARN(get_logger(), "LiDAR %s", on.data() ? "plugged in" : "unplugged");
    done.set_data(true);
    return true;
  }

  void on_pose(const gz::msgs::Pose & msg)
  {
    geometry_msgs::msg::PoseStamped out;
    ros_gz_bridge::convert_gz_to_ros(msg, out);
    out.header.frame_id = "map";
    truth_->publish(out);
  }

  struct Reading {double t, x, y, yaw;};
  Reading last_{-1.0, 0.0, 0.0, 0.0};
  double x_{0.0}, y_{0.0}, yaw_{0.0};
  double distance_error_, turn_error_, pull_, jitter_;
  std::mt19937 random_{std::random_device{}()};
  std::normal_distribution<double> normal_;

  double timeout_;
  std::mutex mutex_;
  double now_{0.0}, commanded_at_{0.0};
  bool moving_{false};
  std::atomic<bool> plugged_in_{true};
  std::unique_ptr<gz::transport::Node> wheels_node_;
  gz::transport::Node::Publisher wheels_;
  rclcpp::Publisher<nav_msgs::msg::Odometry>::SharedPtr odom_;
  rclcpp::Publisher<sensor_msgs::msg::Imu>::SharedPtr imu_;
  rclcpp::Publisher<sensor_msgs::msg::LaserScan>::SharedPtr scan_;
  rclcpp::Publisher<geometry_msgs::msg::PoseStamped>::SharedPtr truth_;
  rclcpp::Subscription<geometry_msgs::msg::Twist>::SharedPtr command_;
  rclcpp::TimerBase::SharedPtr repeat_;
  gz::transport::Node gz_;     // last, so its callbacks stop before anything they use is gone
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<BaseDriver>());
  rclcpp::shutdown();
  return 0;
}
