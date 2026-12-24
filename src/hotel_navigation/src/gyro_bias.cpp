// Takes the gyro's bias off its readings.
//
//   /imu/data, /wheel/odom  ->  here  ->  /imu/steady  ->  EKF
//
// A gyro that stands still does not read zero, and a robot that waits at a door for two minutes would believe that it has
// turned by several degrees. While the wheels stand still the true turning rate is known to be zero, so what the gyro shows
// then is its bias.
#include <algorithm>
#include <cmath>

#include <nav_msgs/msg/odometry.hpp>
#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/imu.hpp>

class GyroBias : public rclcpp::Node
{
public:
  GyroBias()
  : Node("gyro_bias")
  {
    settle_ = declare_parameter("settle_time", 0.5);         // s after the wheels stop, before the gyro is believed to be at rest
    memory_ = declare_parameter("memory", 6000);             // readings to average over, so that a slow change is followed
    disturbed_ = declare_parameter("disturbed", 0.012);      // rad/s: more than noise, so somebody is turning the robot
    out_ = create_publisher<sensor_msgs::msg::Imu>("/imu/steady", 20);
    wheels_ = create_subscription<nav_msgs::msg::Odometry>("/wheel/odom", 20, [this](const nav_msgs::msg::Odometry & m) {
          const rclcpp::Time t(m.header.stamp);
          if (std::abs(m.twist.twist.linear.x) > 1e-3 || std::abs(m.twist.twist.angular.z) > 1e-3 || !heard_) {
            moved_at_ = t;
          }
          heard_ = true;
        });
    imu_ = create_subscription<sensor_msgs::msg::Imu>("/imu/data", 50, [this](sensor_msgs::msg::Imu m) {on_imu(m);});
  }

private:
  void on_imu(sensor_msgs::msg::Imu & m)
  {
    double & rate = m.angular_velocity.z;
    const rclcpp::Time t(m.header.stamp);
    // A few standard deviations of noise around the bias. Until the bias is known, around zero.
    if (heard_ && std::abs(rate - bias_) > disturbed_) {
      moved_at_ = std::max(moved_at_, t);
    }
    if (heard_ && (t - moved_at_).seconds() > settle_) {
      count_ = std::min(count_ + 1, memory_);
      bias_ += (rate - bias_) / static_cast<double>(count_);
      rate = 0.0;
    } else {
      rate -= bias_;
    }
    out_->publish(m);
  }

  double settle_, disturbed_, bias_{0.0};
  int64_t memory_, count_{0};
  bool heard_{false};
  rclcpp::Time moved_at_{0, 0, RCL_ROS_TIME};
  rclcpp::Publisher<sensor_msgs::msg::Imu>::SharedPtr out_;
  rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr wheels_;
  rclcpp::Subscription<sensor_msgs::msg::Imu>::SharedPtr imu_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<GyroBias>());
  rclcpp::shutdown();
  return 0;
}
