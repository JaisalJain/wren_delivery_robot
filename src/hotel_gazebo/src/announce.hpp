#ifndef ANNOUNCE_HPP_
#define ANNOUNCE_HPP_

#include <string>
#include <vector>

#include <gz/transport/Node.hh>

namespace hotel_gazebo
{
// Gazebo learns that a program listens to a topic from a single UDP packet, sent once. On a busy computer that packet can
// be lost, and then the topic stays silent for good. Subscribing once more in the same program sends the packet again
// for all of its listeners to that topic, and leaves those that already work alone. So listeners call this now and then.
inline void announce_again(const std::vector<std::string> & topics)
{
  gz::transport::Node extra;
  for (const auto & topic : topics) {
    extra.SubscribeRaw(topic, [](const char *, size_t, const gz::transport::MessageInfo &) {});
  }
}
}  // namespace hotel_gazebo

#endif  // ANNOUNCE_HPP_
