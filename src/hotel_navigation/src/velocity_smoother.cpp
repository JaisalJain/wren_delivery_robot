// Makes every speed command calm: limits speed, acceleration and jerk, whoever sent it.
//
//   /cmd_vel_nav  ->  here  ->  /cmd_vel_smoothed  ->  collision monitor  ->  /cmd_vel
//
// Two things set it apart from Nav2's own smoother. It counts in ROS time, so the limits also hold when the simulation
// runs slower than the clock on the wall. And it listens to what the collision monitor lets through: after the monitor
// has slowed the robot down, speed builds up again from what the wheels were really told, not from what was asked for.
//
// It also gets the robot out of a corner. With something close ahead the monitor stops it altogether, turning included, and
// a path follower that asks for "forward and a little left" would push for ever. After a moment only the turn is passed on,
// so the robot turns on the spot until the way ahead is free. Slow, careful driving, as into the dock, is left alone.
//
// The monitor also holds a turn on the spot while somebody stands too near for it, though there may be room to drive past them.
// When they stay, people_ahead knows the way to a place with room, ahead or back, straight or in a gentle curve (/room_to_turn), and the robot
// goes there, slowly.
// When there is no such place, that is said on /cannot_turn, and the behaviour tree treats the way as blocked.
#include <algorithm>
#include <cmath>
#include <deque>
#include <memory>

#include <geometry_msgs/msg/twist.hpp>
#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/empty.hpp>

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
    pivot_above_ = declare_parameter("pivot_above", 0.2);          // m/s asked for; slower than this is careful driving
    pivot_after_ = declare_parameter("pivot_after", 0.3);          // s of being held
    pivot_turn_ = declare_parameter("pivot_turn", 0.3);            // rad/s, at least
    room_after_ = declare_parameter("room_after", 4.0);            // s that a turn is held before the robot goes where there is room
    room_speed_ = declare_parameter("room_speed", 0.14);          // m/s; reversing is allowed at 0.15
    const double rate = declare_parameter("rate", 50.0);

    out_ = create_publisher<Twist>("cmd_vel_smoothed", 1);
    in_ = create_subscription<Twist>("cmd_vel_nav", 1, [this](const Twist & m) {
        if (std::isfinite(m.linear.x) && std::isfinite(m.angular.z)) {
          wanted_ = m;
          wanted_at_ = now();
        }
      });
    applied_ = create_subscription<Twist>("cmd_vel", 5, [this](const Twist & m) {on_applied(m);});
    room_in_ = create_subscription<Twist>("room_to_turn", 1, [this](const Twist & m) {
        room_ = m.linear.x;
        room_curve_ = room_ != 0.0 ? m.angular.z / room_ : 0.0;
        room_at_ = now();
        if (!std::isnan(room_)) {
          room_seen_at_ = room_at_;
        }
      });
    cannot_turn_ = create_publisher<std_msgs::msg::Empty>("cannot_turn", 1);
    timer_ = rclcpp::create_timer(this, get_clock(), rclcpp::Duration::from_seconds(1.0 / rate), [this] {step();});
  }

private:
  // The monitor passes a command on unchanged, or smaller. Smaller means it stepped in.
  void on_applied(const Twist & m)
  {
    for (const auto & s : sent_) {
      if (std::abs(s.linear.x - m.linear.x) < 1e-6 && std::abs(s.angular.z - m.angular.z) < 1e-6) {
        if (std::abs(m.linear.x) > 0.01) {
          held_ = false;
        }
        if (on_the_spot(m)) {
          turn_held_ = false;
        }
        return;
      }
    }
    const auto time = now();
    const bool stopped = m.linear.x == 0.0 && m.angular.z == 0.0;
    if (stopped && !sent_.empty() && on_the_spot(sent_.back())) {      // the turn is what was refused, not the way ahead
      if (!turn_held_) {
        turn_held_ = true;
        turn_held_from_ = time;
      }
      turn_held_at_ = time;
      turning_.hold(0.0);
      return;
    }
    if (stopped) {
      if (!held_) {
        held_ = true;
        held_from_ = time;
      }
      held_at_ = time;
    }
    forward_.hold(smaller(forward_.speed, m.linear.x));
    if (!pivoted_) {              // trying the way ahead must not make the turn stutter
      turning_.hold(smaller(turning_.speed, m.angular.z));
    }
  }

  static bool on_the_spot(const Twist & m)
  {
    return m.linear.x == 0.0 && m.angular.z != 0.0;
  }

  // Somebody has stood too near for a turn for a while: where to go, 0 for nowhere. On the way there it goes on until there is room.
  double way_to_room(const rclcpp::Time & time)
  {
    if (!making_room_ && (!turn_held_ || (time - turn_held_from_).seconds() < 1.0)) {
      return 0.0;
    }
    if (making_room_ && held_ && (time - held_from_).seconds() > 0.5) {         // the monitor sees something on the way there
      making_room_ = false;
      no_room_until_ = time + rclcpp::Duration::from_seconds(10.0);
    }
    if (!room_at_.nanoseconds() || (time - room_at_).seconds() > 0.5) {         // no LiDAR: stand, and go on when it is back
      making_room_ = false;
      return 0.0;
    }
    if (std::isnan(room_) || time < no_room_until_) {
      if (making_room_ && (time - room_seen_at_).seconds() < 0.5) {
        return 0.0;               // stands, and looks once more
      }
      making_room_ = false;
      if (turn_held_) {
        cannot_turn_->publish(std_msgs::msg::Empty());
      }
      return 0.0;
    }
    if (making_room_ && room_ == 0.0) {           // there. The turn comes first now, then the way ahead is tried again
      making_room_ = turn_held_ = false;
      held_ = true;
      held_from_ = time - rclcpp::Duration::from_seconds(pivot_after_ + 0.1);
      held_at_ = time;
    }
    if (!making_room_ && room_ != 0.0 && (time - turn_held_from_).seconds() > room_after_) {
      making_room_ = true;
      held_ = false;
      RCLCPP_INFO(get_logger(), "no room to turn here: going %.2f m %s", std::abs(room_), room_ > 0.0 ? "ahead" : "back");
    }
    return making_room_ ? std::copysign(room_speed_, room_) : 0.0;
  }

  // Held for a while, and asked for more than careful driving. Every half second the way ahead is tried again.
  bool pivot(const rclcpp::Time & time, double v, double w) const
  {
    return held_ && v > pivot_above_ && std::abs(w) > 0.03 && (time - held_from_).seconds() > pivot_after_ &&
           (time - held_at_).seconds() < 0.5;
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
    double v = fresh ? std::clamp(wanted_.linear.x, -max_reverse_, max_forward_) : 0.0;
    double w = fresh ? wanted_.angular.z : 0.0;
    if (held_ && (time - held_at_).seconds() > 1.0) {
      held_ = false;
    }
    if (turn_held_ && !making_room_ && (time - turn_held_at_).seconds() > 1.0) {
      turn_held_ = false;         // nobody has asked for it any more
    }
    const double aside = fresh ? way_to_room(time) : 0.0;
    making_room_ = making_room_ && fresh;
    if (aside != 0.0) {
      v = aside;
      w = 0.0;
    } else if (pivot(time, v, w)) {
      v = 0.0;
      w = std::copysign(std::max(std::abs(w), pivot_turn_), w);
      pivoted_ = true;
    } else if (!held_) {
      pivoted_ = false;
    }
    // Too tight a turn is taken at the same curve, slower, rather than wider
    double share = 1.0;
    if (std::abs(w) > max_turn_) {
      share = max_turn_ / std::abs(w);
      w = std::copysign(max_turn_, w);
    }
    Twist out;
    out.linear.x = forward_.step(v * share, dt);
    if (aside != 0.0) {
      turning_.hold(room_curve_ * out.linear.x);            // the curve itself, however fast it goes just now
      out.angular.z = turning_.speed;
    } else {
      out.angular.z = turning_.step(w, dt);
    }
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
  double max_forward_, max_reverse_, max_turn_, timeout_, pivot_above_, pivot_after_, pivot_turn_;
  double room_after_, room_speed_, room_{0.0}, room_curve_{0.0};
  bool quiet_{true}, held_{false}, pivoted_{false}, turn_held_{false}, making_room_{false};
  Twist wanted_;
  std::deque<Twist> sent_;
  rclcpp::Time wanted_at_{0, 0, RCL_ROS_TIME}, last_{0, 0, RCL_ROS_TIME}, held_from_{0, 0, RCL_ROS_TIME}, held_at_{0, 0, RCL_ROS_TIME};
  rclcpp::Time turn_held_from_{0, 0, RCL_ROS_TIME}, turn_held_at_{0, 0, RCL_ROS_TIME}, room_at_{0, 0, RCL_ROS_TIME}, room_seen_at_{0, 0, RCL_ROS_TIME}, no_room_until_{0, 0, RCL_ROS_TIME};
  rclcpp::Publisher<Twist>::SharedPtr out_;
  rclcpp::Subscription<Twist>::SharedPtr in_, applied_, room_in_;
  rclcpp::Publisher<std_msgs::msg::Empty>::SharedPtr cannot_turn_;
  rclcpp::TimerBase::SharedPtr timer_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<VelocitySmoother>());
  rclcpp::shutdown();
  return 0;
}
