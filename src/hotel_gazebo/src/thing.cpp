// Added to every obstacle and stand-in person that hotel_gazebo.scene puts into the world. It reports the thing's true
// position, and walks it along a path if it has one. Living inside the simulation, it starts with the thing's
// first moment, moves on every physics step, and does not depend on the program that added the thing.
//
//   <plugin filename="hotel_thing" name="hotel_gazebo::Thing">
//     <path>20.4 0.3  8.6 0.3</path>  <speed>0.8</speed>       optional: corner points x y, and metres per second
//   </plugin>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include <gz/math/Pose3.hh>
#include <gz/msgs/Utility.hh>
#include <gz/msgs/pose_v.pb.h>
#include <gz/plugin/Register.hh>
#include <gz/sim/Conversions.hh>
#include <gz/sim/Model.hh>
#include <gz/sim/System.hh>
#include <gz/sim/Util.hh>
#include <gz/sim/components/PoseCmd.hh>
#include <gz/transport/Node.hh>

namespace hotel_gazebo
{
class Thing : public gz::sim::System, public gz::sim::ISystemConfigure, public gz::sim::ISystemPreUpdate,
  public gz::sim::ISystemPostUpdate
{
public:
  void Configure(
    const gz::sim::Entity & entity, const std::shared_ptr<const sdf::Element> & sdf,
    gz::sim::EntityComponentManager & ecm, gz::sim::EventManager &) override
  {
    model_ = entity;
    name_ = gz::sim::Model(entity).Name(ecm);
    speed_ = sdf->Get<double>("speed", 0.8).first;
    std::istringstream numbers(sdf->Get<std::string>("path", "").first);
    for (double x, y; numbers >> x >> y; ) {
      path_.emplace_back(x, y);
    }
    publisher_ = node_.Advertise<gz::msgs::Pose_V>("/ground_truth/things");
  }

  void PreUpdate(const gz::sim::UpdateInfo & info, gz::sim::EntityComponentManager & ecm) override
  {
    if (info.paused || path_.size() < 2 || arrived_) {
      return;
    }
    if (!started_) {
      begin_ = info.simTime;
      started_ = true;
    }
    double left = speed_ * std::chrono::duration<double>(info.simTime - begin_).count();
    size_t i = 0;
    for (; i + 2 < path_.size() && left > (path_[i + 1] - path_[i]).Length(); ++i) {
      left -= (path_[i + 1] - path_[i]).Length();
    }
    const auto step = path_[i + 1] - path_[i];
    const double length = step.Length();
    arrived_ = i + 2 == path_.size() && left >= length;
    const auto at = length > 0 ? path_[i] + step * std::min(1.0, left / length) : path_[i];
    if (length > 0) {
      yaw_ = std::atan2(step.Y(), step.X());
    }
    gz::sim::Model(model_).SetWorldPoseCmd(ecm, gz::math::Pose3d(at.X(), at.Y(), 0, 0, 0, yaw_));
  }

  void PostUpdate(const gz::sim::UpdateInfo & info, const gz::sim::EntityComponentManager & ecm) override
  {
    if (told_ && info.simTime >= last_ && info.simTime - last_ < std::chrono::milliseconds(40)) {
      return;
    }
    told_ = true;
    last_ = info.simTime;
    gz::msgs::Pose_V msg;
    auto * pose = msg.add_pose();
    gz::msgs::Set(pose, gz::sim::worldPose(model_, ecm));
    pose->set_name(name_);
    pose->set_id(model_);
    *msg.mutable_header()->mutable_stamp() = gz::sim::convert<gz::msgs::Time>(info.simTime);
    *pose->mutable_header()->mutable_stamp() = msg.header().stamp();
    const std::pair<const char *, std::string> labels[] = {{"frame_id", "map"}, {"child_frame_id", name_}};
    for (const auto & [key, value] : labels) {
      auto * entry = pose->mutable_header()->add_data();
      entry->set_key(key);
      entry->add_value(value);
    }
    publisher_.Publish(msg);
  }

private:
  gz::sim::Entity model_{gz::sim::kNullEntity};
  std::string name_;
  std::vector<gz::math::Vector2d> path_;
  double speed_{0.8}, yaw_{0.0};
  bool started_{false}, arrived_{false}, told_{false};
  std::chrono::steady_clock::duration begin_{0}, last_{0};
  gz::transport::Node node_;
  gz::transport::Node::Publisher publisher_;
};
}  // namespace hotel_gazebo

GZ_ADD_PLUGIN(
  hotel_gazebo::Thing, gz::sim::System, hotel_gazebo::Thing::ISystemConfigure, hotel_gazebo::Thing::ISystemPreUpdate,
  hotel_gazebo::Thing::ISystemPostUpdate)
