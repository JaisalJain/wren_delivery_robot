// Part of Wren's model in Gazebo: shows what lies in the bay, and colours the light band. Items are only visuals of the body, without
// mass or collision, so Wren drives and senses exactly as when it is empty. scripts/display decides what to show.
//
//   /model/<name>/bay   gz.msgs.StringMsg   an SDF model with one link whose visuals are placed in Wren's own origin. They take
//                                           the place of what was there; no visuals: an empty bay
//   /model/<name>/band  gz.msgs.StringMsg   "red green blue seconds lowest": brightness falls to the share `lowest` and returns within
//                                           `seconds`; 0 seconds: steady
#include <chrono>
#include <cmath>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

#include <gz/math/Color.hh>
#include <gz/msgs/Utility.hh>
#include <gz/msgs/boolean.pb.h>
#include <gz/msgs/stringmsg.pb.h>
#include <gz/msgs/visual.pb.h>
#include <gz/plugin/Register.hh>
#include <gz/sim/Model.hh>
#include <gz/sim/SdfEntityCreator.hh>
#include <gz/sim/System.hh>
#include <gz/sim/components/Name.hh>
#include <gz/sim/components/ParentEntity.hh>
#include <gz/sim/components/Pose.hh>
#include <gz/sim/components/Visual.hh>
#include <gz/sim/components/VisualCmd.hh>
#include <gz/transport/Node.hh>
#include <sdf/Link.hh>
#include <sdf/Model.hh>
#include <sdf/Root.hh>
#include <sdf/Visual.hh>

namespace hotel_gazebo
{
class Display : public gz::sim::System, public gz::sim::ISystemConfigure, public gz::sim::ISystemPreUpdate
{
public:
  void Configure(
    const gz::sim::Entity & entity, const std::shared_ptr<const sdf::Element> & sdf,
    gz::sim::EntityComponentManager & ecm, gz::sim::EventManager & events) override
  {
    const gz::sim::Model model(entity);
    body_ = model.LinkByName(ecm, sdf->Get<std::string>("link", "base_link").first);
    band_name_ = sdf->Get<std::string>("band", "light_band").first;
    creator_ = std::make_unique<gz::sim::SdfEntityCreator>(ecm, events);
    const std::string topic = "/model/" + model.Name(ecm);
    node_.Advertise(topic + "/bay", &Display::on_bay, this);
    node_.Advertise(topic + "/band", &Display::on_band, this);
  }

  void PreUpdate(const gz::sim::UpdateInfo & info, gz::sim::EntityComponentManager & ecm) override
  {
    std::lock_guard<std::mutex> lock(mutex_);
    if (bay_) {
      fill_bay(*bay_, ecm);
      bay_.reset();
    }
    const bool due = info.simTime < shown_ || info.simTime - shown_ >= std::chrono::milliseconds(40);
    if (new_band_ || (period_ > 0 && due)) {
      colour_band(std::chrono::duration<double>(info.simTime).count(), ecm);
      shown_ = info.simTime;
    }
  }

private:
  bool on_bay(const gz::msgs::StringMsg & request, gz::msgs::Boolean & done)
  {
    auto root = std::make_shared<sdf::Root>();
    const auto errors = root->LoadSdfString(request.data());
    const bool good = errors.empty() && root->Model() && root->Model()->LinkCount() == 1;
    for (const auto & error : errors) {
      gzerr << "Wren's bay: " << error.Message() << std::endl;
    }
    if (good) {
      std::lock_guard<std::mutex> lock(mutex_);
      bay_ = root;
    }
    done.set_data(good);
    return true;
  }

  bool on_band(const gz::msgs::StringMsg & request, gz::msgs::Boolean & done)
  {
    std::istringstream numbers(request.data());
    double r, g, b, period, lowest;
    const bool good = static_cast<bool>(numbers >> r >> g >> b >> period >> lowest);
    if (good) {
      std::lock_guard<std::mutex> lock(mutex_);
      band_ = gz::math::Color(r, g, b);
      period_ = period;
      lowest_ = lowest;
      new_band_ = true;
    }
    done.set_data(good);
    return true;
  }

  void fill_bay(const sdf::Root & root, gz::sim::EntityComponentManager & ecm)
  {
    for (const auto item : items_) {
      creator_->RequestRemoveEntity(item);
    }
    items_.clear();
    const auto from_body = ecm.Component<gz::sim::components::Pose>(body_)->Data().Inverse();
    const auto * link = root.Model()->LinkByIndex(0);
    for (uint64_t i = 0; i < link->VisualCount(); ++i) {
      const auto * visual = link->VisualByIndex(i);
      const auto item = creator_->CreateEntities(visual);
      creator_->SetParent(item, body_);
      ecm.SetComponentData<gz::sim::components::Pose>(item, from_body * visual->RawPose());
      items_.push_back(item);
    }
  }

  void colour_band(double now, gz::sim::EntityComponentManager & ecm)
  {
    if (band_visual_ == gz::sim::kNullEntity) {
      band_visual_ = ecm.EntityByComponents(
        gz::sim::components::Visual(), gz::sim::components::Name(band_name_), gz::sim::components::ParentEntity(body_));
      if (band_visual_ == gz::sim::kNullEntity) {
        return;
      }
    }
    new_band_ = false;
    const double wave = period_ > 0 ? 0.5 + 0.5 * std::cos(2 * GZ_PI * now / period_) : 1.0;
    const double share = lowest_ + (1 - lowest_) * wave;
    const gz::math::Color colour(band_.R() * share, band_.G() * share, band_.B() * share);
    gz::msgs::Visual command;
    command.set_id(band_visual_);
    command.set_name(band_name_);
    command.set_parent_name("");
    // Light only, so that no lamp or ambient of the world is added to it
    gz::msgs::Set(command.mutable_material()->mutable_ambient(), gz::math::Color::Black);
    gz::msgs::Set(command.mutable_material()->mutable_diffuse(), gz::math::Color::Black);
    gz::msgs::Set(command.mutable_material()->mutable_emissive(), colour);
    ecm.SetComponentData<gz::sim::components::VisualCmd>(band_visual_, command);
    ecm.SetChanged(band_visual_, gz::sim::components::VisualCmd::typeId, gz::sim::ComponentState::OneTimeChange);
  }

  gz::sim::Entity body_{gz::sim::kNullEntity}, band_visual_{gz::sim::kNullEntity};
  std::unique_ptr<gz::sim::SdfEntityCreator> creator_;
  std::vector<gz::sim::Entity> items_;
  std::string band_name_;
  std::mutex mutex_;                      // guards what the two services write
  std::shared_ptr<sdf::Root> bay_;
  gz::math::Color band_;
  double period_{0}, lowest_{1};
  bool new_band_{false};
  std::chrono::steady_clock::duration shown_{0};
  gz::transport::Node node_;              // last, so its callbacks stop before anything they use is gone
};
}  // namespace hotel_gazebo

GZ_ADD_PLUGIN(
  hotel_gazebo::Display, gz::sim::System, hotel_gazebo::Display::ISystemConfigure, hotel_gazebo::Display::ISystemPreUpdate)
