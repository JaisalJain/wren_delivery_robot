// One speed, forward or turning, on its way to what was asked for, within limits on acceleration and jerk
#ifndef HOTEL_NAVIGATION__AXIS_HPP_
#define HOTEL_NAVIGATION__AXIS_HPP_

#include <algorithm>
#include <cmath>

class Axis
{
public:
  double speed{0.0};
  double accel{0.4}, decel{0.6}, jerk{2.0};

  double step(double target, double dt)
  {
    // Away from zero is speeding up, towards zero is braking. From one direction into the other it is both, one after the other:
    // it may brake hard, but must be back at the gentle rate when it reaches zero, because from there on it speeds up.
    const bool turns_round = target * speed < 0.0;
    const bool faster = !turns_round && std::abs(target) > std::abs(speed);
    const double error = target - speed;
    const double left = turns_round ? std::abs(speed) : std::abs(error), at_the_end = turns_round ? accel : 0.0;
    // Ease out as well as in: arrive at the wanted speed with no acceleration left
    double wanted = std::min(faster ? accel : std::max(decel, at_the_end), std::sqrt(at_the_end * at_the_end + 2.0 * jerk * left));
    wanted = std::copysign(wanted, error);
    change_ += std::clamp(wanted - change_, -jerk * dt, jerk * dt);
    if (turns_round && (speed + change_ * dt) * speed <= 0.0) {       // reaches zero in this step
      change_ = std::clamp(change_, -accel, accel);
    }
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

#endif  // HOTEL_NAVIGATION__AXIS_HPP_
