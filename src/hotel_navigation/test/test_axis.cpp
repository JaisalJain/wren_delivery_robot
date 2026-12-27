// Is a speed changed gently enough, also from one direction into the other?
#include <gtest/gtest.h>

#include <vector>

#include "../src/axis.hpp"

namespace
{
constexpr double LITTLE = 1e-6;

struct Way {double hardest_away{0.0}, hardest_towards{0.0}, seconds{0.0}, last{0.0};};

// From one speed to another. Away from zero is speeding up, towards zero is braking; a step across zero counts as speeding up.
Way go(Axis axis, double from, double to, std::vector<double> steps = {0.02}, double change_mind_at = -1.0, double instead = 0.0)
{
  Way way;
  axis.hold(from);
  for (std::size_t k = 0; k < 2000; ++k) {
    const bool changed = change_mind_at >= 0.0 && way.seconds >= change_mind_at;
    const double target = changed ? instead : to;
    if (std::abs(axis.speed - target) <= LITTLE && (changed || change_mind_at < 0.0)) {
      break;
    }
    const double dt = steps[k % steps.size()], before = axis.speed;
    const double after = axis.step(target, dt), rate = std::abs(after - before) / dt;
    auto & hardest = std::abs(after) > std::abs(before) || after * before < 0.0 ? way.hardest_away : way.hardest_towards;
    hardest = std::max(hardest, rate);
    way.seconds += dt;
  }
  way.last = axis.speed;
  return way;
}

Axis forward()
{
  Axis a;
  a.accel = 0.35, a.decel = 0.8, a.jerk = 2.0;
  return a;
}

Axis turning()
{
  Axis a;
  a.accel = 1.5, a.decel = 2.0, a.jerk = 12.0;
  return a;
}
}  // namespace

TEST(Axis, SpeedsUpGentlyAfterReversing)
{
  for (const auto & steps : {std::vector<double>{0.02}, {0.008, 0.032}, {0.02, 0.02, 0.06}, {0.1}}) {
    for (const double from : {0.15, 0.10, 0.03, 0.004}) {
      for (const double sign : {1.0, -1.0}) {
        const Way way = go(forward(), -sign * from, sign * 0.6, steps);
        EXPECT_LE(way.hardest_away, 0.35 + LITTLE) << from << " with steps from " << steps[0];
        EXPECT_LE(way.hardest_towards, 0.8 + LITTLE);
        EXPECT_NEAR(way.last, sign * 0.6, LITTLE);
      }
    }
  }
}

TEST(Axis, TurnsTheOtherWayGently)
{
  const Way way = go(turning(), -0.57, 0.57);
  EXPECT_LE(way.hardest_away, 1.5 + LITTLE);
  EXPECT_LE(way.hardest_towards, 2.0 + LITTLE);
  EXPECT_LT(way.seconds, 1.2);
}

TEST(Axis, StillBrakesHardBeforeItTurnsRound)
{
  EXPECT_GT(go(forward(), 0.6, -0.15).hardest_towards, 0.79);
  EXPECT_GT(go(forward(), 0.6, 0.0).hardest_towards, 0.79);
}

TEST(Axis, ChangesItsMindWhileBrakingHard)
{
  for (double at = 0.5; at < 1.1; at += 0.02) {                 // it is told to reverse at every moment of the stop, the last one too
    const Way way = go(forward(), 0.6, 0.0, {0.02}, at, -0.15);
    EXPECT_LE(way.hardest_away, 0.35 + LITTLE) << at;
    EXPECT_NEAR(way.last, -0.15, LITTLE);
  }
}

TEST(Axis, SpeedsUpAndBrakesAsBefore)
{
  const Way up = go(forward(), 0.0, 0.6), down = go(forward(), 0.6, 0.0);
  EXPECT_NEAR(up.hardest_away, 0.35, LITTLE);
  EXPECT_NEAR(up.seconds, 1.84, 0.021);
  EXPECT_NEAR(down.seconds, 1.06, 0.021);
}
