// Makes every speed command calm: limits speed, acceleration and jerk, whoever sent it.
//
//   /cmd_vel_nav  ->  here  ->  /cmd_vel_smoothed  ->  collision monitor  ->  /cmd_vel
//
// Two things set it apart from Nav2's own smoother. It counts in ROS time, so the limits also hold when the simulation
// runs slower than the clock on the wall. And it listens to what the collision monitor lets through: after the monitor
// has slowed the robot down, speed builds up again from what the wheels were really told, not from what was asked for.
#include <algorithm>
#include <cmath>
#include <deque>
#include <memory>

#include <geometry_msgs/msg/twist.hpp>
#include <rclcpp/rclcpp.hpp>

using geometry_msgs::msg::Twist;

// One speed, forward or turning, on its way to what was asked for
class Axis
{
public:
  double speed{0.0};
  double accel{0.4}, decel{0.6}, jerk{2.0};

  double step(double target, double dt)
  {
    const double error = target - speed;
    // Speeding up means moving away from zero. Passing through zero counts as slowing down until it is reached.
    const bool faster = std::abs(target) > std::abs(speed) && target * speed >= 0.0;
    // Ease out as well as in: arrive at the wanted speed with no acceleration left
    double wanted = std::min(faster ? accel : decel, std::sqrt(2.0 * jerk * std::abs(error)));
    wanted = std::copysign(wanted, error);
    change_ += std::clamp(wanted - change_, -jerk * dt, jerk * dt);
    if (std::abs(change_ * dt) >= std::abs(error) && change_ * error >= 0.0) {
      speed = target;
      change_ = 0.0;
    } else {
      speed += change_ * dt;
    }
    return speed;
  }

  void hold(double at)
  {
    speed = at;
    change_ = 0.0;
  }

private:
  double change_{0.0};
};

class VelocitySmoother : public rclcpp::Node
{
public:
  VelocitySmoother()
  : Node("velocity_smoother")
  {
    max_forward_ = declare_parameter("max_forward", 0.6);
    max_reverse_ = declare_parameter("max_reverse", 0.15);
    max_turn_ = declare_parameter("max_turn", 0.6);
    forward_.accel = declare_parameter("accel", 0.35);      // the rule is 0.4; late timers need a little room
    forward_.decel = declare_parameter("decel", 0.8);
    forward_.jerk = declare_parameter("jerk", 2.0);
    turning_.accel = declare_parameter("turn_accel", 1.5);
    turning_.decel = declare_parameter("turn_decel", 2.0);
    turning_.jerk = declare_parameter("turn_jerk", 12.0);
    timeout_ = declare_parameter("command_timeout", 0.4);
    const double rate = declare_parameter("rate", 50.0);

    out_ = create_publisher<Twist>("cmd_vel_smoothed", 1);
    in_ = create_subscription<Twist>("cmd_vel_nav", 1, [this](const Twist & m) {
        if (std::isfinite(m.linear.x) && std::isfinite(m.angular.z)) {
          wanted_ = m;
          wanted_at_ = now();
        }
      });
    applied_ = create_subscription<Twist>("cmd_vel", 5, [this](const Twist & m) {on_applied(m);});
    timer_ = rclcpp::create_timer(this, get_clock(), rclcpp::Duration::from_seconds(1.0 / rate), [this] {step();});
  }

private:
  // The monitor passes a command on unchanged, or smaller. Smaller means it stepped in.
  void on_applied(const Twist & m)
  {
    for (const auto & s : sent_) {
      if (std::abs(s.linear.x - m.linear.x) < 1e-6 && std::abs(s.angular.z - m.angular.z) < 1e-6) {
        return;
      }
    }
    forward_.hold(smaller(forward_.speed, m.linear.x));
    turning_.hold(smaller(turning_.speed, m.angular.z));
  }

  static double smaller(double mine, double let_through)
  {
    return mine * let_through <= 0.0 ? 0.0 : std::abs(mine) < std::abs(let_through) ? mine : let_through;
  }

  void step()
  {
    const auto time = now();
    const double dt = last_.nanoseconds() ? std::clamp((time - last_).seconds(), 0.0, 0.1) : 0.0;
    last_ = time;
    if (dt == 0.0) {
      return;
    }
    const bool fresh = wanted_at_.nanoseconds() && (time - wanted_at_).seconds() <= timeout_;
    const double v = fresh ? std::clamp(wanted_.linear.x, -max_reverse_, max_forward_) : 0.0;
    double w = fresh ? wanted_.angular.z : 0.0;
    // Too tight a turn is taken at the same curve, slower, rather than wider
    double share = 1.0;
    if (std::abs(w) > max_turn_) {
      share = max_turn_ / std::abs(w);
      w = std::copysign(max_turn_, w);
    }
    Twist out;
    out.linear.x = forward_.step(v * share, dt);
    out.angular.z = turning_.step(w, dt);
    if (!fresh && out.linear.x == 0.0 && out.angular.z == 0.0) {
      if (quiet_) {
        return;                 // nothing to say until somebody wants to drive again
      }
      quiet_ = true;            // one last zero
    } else {
      quiet_ = false;
    }
    sent_.push_back(out);
    if (sent_.size() > 8) {
      sent_.pop_front();
    }
    out_->publish(out);
  }

  Axis forward_, turning_;
  double max_forward_, max_reverse_, max_turn_, timeout_;
  bool quiet_{true};
  Twist wanted_;
  std::deque<Twist> sent_;
  rclcpp::Time wanted_at_{0, 0, RCL_ROS_TIME}, last_{0, 0, RCL_ROS_TIME};
  rclcpp::Publisher<Twist>::SharedPtr out_;
  rclcpp::Subscription<Twist>::SharedPtr in_, applied_;
  rclcpp::TimerBase::SharedPtr timer_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<VelocitySmoother>());
  rclcpp::shutdown();
  return 0;
}
