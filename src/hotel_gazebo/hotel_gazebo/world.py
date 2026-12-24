"""Changing the running world: put things in it, move them, take them away.

    from hotel_gazebo.world import World
    world = World()
    world.add_box("suitcase", size=(0.45, 0.25, 0.65), x=12.0, y=0.3)
    world.move("wren", x=9.0, y=0.0, yaw=0.0)
    world.remove("suitcase")

It talks to Gazebo directly, so it must run with the same GZ_PARTITION. Never subscribe to a Gazebo topic in the same
program: Gazebo's Python bindings do not let a subscription run while a request waits, and then the request never ends.
"""
import math

from gz.msgs10.boolean_pb2 import Boolean
from gz.msgs10.entity_factory_pb2 import EntityFactory
from gz.msgs10.empty_pb2 import Empty
from gz.msgs10.entity_pb2 import Entity
from gz.msgs10.pose_pb2 import Pose
from gz.msgs10.scene_pb2 import Scene
from gz.transport13 import Node

WORLD = "hotel"


class World:
    def __init__(self):
        self.node = Node()

    def _call(self, service, request, kind, timeout=10000):
        done, answer = self.node.request(f"/world/{WORLD}/{service}", request, kind, Boolean, timeout)
        if not (done and answer.data):
            raise RuntimeError(f"Gazebo did not carry out {service} for {request.name or 'the model'}")

    @staticmethod
    def _place(pose, x, y, z, yaw):
        pose.position.x, pose.position.y, pose.position.z = float(x), float(y), float(z)
        pose.orientation.z, pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)

    def add(self, name, sdf, x, y, z=0.0, yaw=0.0):
        """Adds a model. sdf: the text of a complete <sdf> document."""
        request = EntityFactory(name=name, sdf=sdf)
        self._place(request.pose, x, y, z, yaw)
        self._call("create", request, EntityFactory)

    def add_box(self, name, size, x, y, yaw=0.0, colour="0.35 0.25 0.18"):
        """Adds a box standing on the floor that cannot be pushed."""
        shape = "<geometry><box><size>{} {} {}</size></box></geometry>".format(*size)
        self.add(name, f'''<sdf version="1.9"><model name="{name}"><static>true</static><link name="link">
            <pose>0 0 {size[2] / 2} 0 0 0</pose><collision name="collision">{shape}</collision>
            <visual name="visual">{shape}<material><ambient>{colour} 1</ambient><diffuse>{colour} 1</diffuse></material></visual>
            </link></model></sdf>''', x, y, yaw=yaw)

    def move(self, name, x, y, yaw=0.0, z=0.0):
        request = Pose(name=name)
        self._place(request, x, y, z, yaw)
        self._call("set_pose", request, Pose)

    def remove(self, name):
        self._call("remove", Entity(name=name, type=Entity.MODEL), Entity)

    def models(self):
        """Everything that is in the world now, as Gazebo describes it, by name."""
        done, scene = self.node.request(f"/world/{WORLD}/scene/info", Empty(), Empty, Scene, 10000)
        if not done:
            raise RuntimeError("Gazebo does not answer")
        return {m.name: m for m in scene.model}
