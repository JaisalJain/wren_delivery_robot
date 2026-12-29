# Every part alone

The [main page](../README.md#start) starts everything with one command. To work on one part, start them one by one.
Build the project first, with `tools/build` in its top folder.

Each block needs its own terminal, with `source install/setup.bash` first. Start them in this order. The world must be the same in the first two.

**1. Gazebo with the robot.** The hotel, Wren on its dock, its sensors and its battery. Nothing drives yet.

```bash
ros2 launch hotel_gazebo gazebo.launch.py world:=hotel gui:=true
```

**2. Navigation.** Finds the robot on the saved map, plans its ways, drives, and stops for people. Needs 1.

```bash
ros2 launch hotel_navigation navigation.launch.py world:=hotel
```

**3. Tags and docking.** Reads the tags, checks the room, leaves the dock and docks. Needs 1 and 2.

```bash
ros2 launch hotel_perception perception.launch.py
```

**4. Delivery service with the web pages.** Takes the orders and sends the robot. The pages open without the other parts, but Wren needs 1, 2 and 3.

```bash
ros2 launch hotel_delivery delivery.launch.py
```

**5. RViz.** Shows what the others are doing. It can come and go at any time.

```bash
ros2 launch hotel_bringup rviz.launch.py
```
