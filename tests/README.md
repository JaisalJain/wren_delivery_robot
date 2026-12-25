# Tests

These tests check that the robot delivers what it should, where it should, without touching anything, and that nobody is
told "your order is here" when it is not. Position is always Gazebo's true one, never the robot's own estimate.

## Running them

```bash
python3 -m venv --system-site-packages .venv && .venv/bin/pip install -r tests/requirements.txt   # once
tools/build

tools/simrun --time 3000 trips -- .venv/bin/python -m pytest tests/test_trips.py --world plain
tools/simrun --full --time 3000 trips -- .venv/bin/python -m pytest tests/test_trips.py --world hotel
```

`tools/simrun` gives every run its own ROS domain, web port and data folder, and cleans up afterwards. Browser tests use the installed
Google Chrome; no browser is downloaded.

| Option | Meaning |
| --- | --- |
| `--world plain\|hotel` | The plain test world or the finished hotel. The tests are the same |
| `--robot sim\|fake\|stand-in` | `sim`: the simulation. `fake`: `hotel_delivery`'s `fake_robot.launch.py`. `stand-in`: a small robot in `tests/support`, without Gazebo, that can be told to misbehave |
| `--service real\|stand-in` | The delivery service itself, or a small imitation used to prove the tests |
| `--people` | With guests walking about |
| `--mode mapping` | Start the simulation as for making a map, without navigation |
| `--trips NUMBER` | How many trips `test_trips.py` makes, 24 by default. Every door is touched, so 8 at least |
| `--results FOLDER` | Where the numbers go. Default `generated/test_results` |

Every test writes `<file>.<test>.json` with each measured number, its limit and whether it passed. Long drives also leave `<file>.<test>.run.json.gz`, a
recording that can be judged again.

## What is tested

| File | What it measures |
| --- | --- |
| `test_measurements.py` | The measuring itself: good runs pass, and every kind of bad run is noticed. Needs no simulator |
| `test_topics.py` | Topic types and rates, the frame tree, one publisher for each transform and for `/cmd_vel`, the LiDAR against the plan, and that a touch is really reported |
| `test_service_topics.py` | The delivery state and the bay on the air, also for late listeners |
| `test_door_tag.py` | The camera reads the tag beside a door, and nothing when a card covers it |
| `test_odometry.py` | Drift of the EKF over 10 m and a full turn |
| `test_map.py` | Distance between the map and the floor plan, both ways round: worst, 95 % and mean |
| `test_tags.py` | The room check says yes at the right door only |
| `test_trips.py` | 24 trips, or as many as `--trips` says: arrival error, contacts, closest distances, speeds and accelerations |
| `test_docking.py` | 10 dockings from different places, none of them inside the stop distance of a wall or furniture |
| `test_dock_obstacles.py` | Something stands behind the docked robot when it is told to leave |
| `test_situations.py` | Suitcases, trolleys, blocked corridors, people, a silent LiDAR, a shove |
| `test_web_api.py` | Shapes, refusals, keys, passcode, live updates |
| `test_orders.py` | The life of an order: every way it can end, queues, two iPads, double taps |
| `test_restart.py` | The program is killed and started again in every state |
| `test_pages.py` | Whole orders through the guest and staff pages in a real browser |
| `test_wrong_tags.py` | Two rooms' tags are exchanged: nobody may be told that the robot has arrived |
| `test_twenty_deliveries.py` | Twenty deliveries in a row with things in the way |
| `prove_tests_can_fail.py` | Runs the tests above against stand-ins with one mistake each, and checks that the right test notices |

### How distances and limits are read
- The robot's body is its full length by its full width. A walking person is a circle.
- "Ahead" is the strip as wide as the body, in the direction of travel. Walls count like any other obstacle.
- Something that was not there before gets 0.5 s of reaction time: one LiDAR turn, one control cycle, and braking.
- Speeds come from the true position, sampled 50 times a second, with 5 % allowed for measuring.
- Turning is held to 0.6 rad/s while docking, leaving the dock, checking a tag, and within 10 cm of a room's stop position.
- After the LiDAR goes silent the robot must stand still within 0.5 s plus its speed divided by 1.0 m/s².
- "Found itself again" means the believed position is within 10 cm of the true one, and stays there.
- Waiting across a doorway counts only when nothing within 1.5 m made the robot stop.

### Proving that a test can fail
```bash
.venv/bin/python -m pytest tests/test_measurements.py         # every measurement against good and bad invented runs
.venv/bin/python tests/prove_tests_can_fail.py                # every other test against stand-ins with one mistake each
```
The second one starts its own `tools/simrun` runs and writes `generated/test_results/proof.md`. The situations with people and obstacles need
Gazebo; what they judge is proved by the first.

## What the tests expect from the rest of the project

### Obstacles, people and faults: `hotel_gazebo.scene`
A Python module, because a thing must appear in front of a moving robot within a fraction of a second.

```python
from hotel_gazebo.scene import Scene
scene = Scene(node)                       # a running rclpy node; its executor spins in another thread
scene.add(name, kind, size, x, y, z, yaw)       # size = (along x, along y, height) before turning; z = underside
scene.walk(name, path, speed) -> radius         # path = [(x, y), ...]; starts at once, stays at the last point
scene.remove(name)
scene.push_robot(forward, left, turn)           # metres and radians in the robot's own frame, at once
scene.lidar(on)                                 # False: no more messages on /scan. True: they come back
```

- `kind` is `suitcase`, `low_box`, `trolley`, `barrier`, `box` or `card`. It may change how the thing looks, but what the sensors see and what
  can be touched must fill exactly `size`. Things stand still and cannot be pushed over.
- `walk` moves a plain upright cylinder in the plain world, and a walking person in the finished hotel. `radius` is the circle that holds the body.
- Calls return when the thing is in the world, within 0.2 simulated seconds.
- `/ground_truth/things` (`tf2_msgs/TFMessage`, frame `map`, at least 20 Hz) carries the true position of everything added this way, with the given name
  as `child_frame_id`, from the moment it exists until it is removed.
- With `people:=true`, the guests who belong to the hotel are on `/ground_truth/things` too. Their names start with `guest_`.
- Gazebo's world is called `hotel` and the robot's model `wren`, in both worlds.
- `ros2 run hotel_gazebo hotel_world OUTPUT [--swap 103 105]` writes the finished hotel's world file, with the same options as `tools/plain_world.py`.

### Delivery service
- `delivery.launch.py` can be started on its own, stopped, killed and started again while the robot keeps running.
- It uses simulation time for its waits, and reads the rules from `config/service.yaml`.
- `config/access.local.yaml` holds `rooms: {101: key, ...}` and `staff_passcode`.
- `fake_robot.launch.py` starts everything it needs, including `/clock`.

### Pages: `data-testid` names
Everything else about the pages is free.

| Guest page | On |
| --- | --- |
| `item-<id>` | what a guest taps to add one of an item, for example `item-water_still` |
| `place-order` | the button that sends the order |
| `live` | the view shown from ordering until arrival |
| `status-line` | the one sentence that says what is happening, in every state |
| `time-left` | the time left, while Wren is on its way |
| `map` and `wren` | the floor map, and Wren's mark on it |
| `arrival` | the arrival screen |
| `countdown` | the time left to collect |
| `collected` | **Got it** |
| `cancel-order` | cancel, while that is possible |
| `order-again` | back to the menu after an order has ended |
| `notice` | the message after a refusal |
| `bad-key`, `connection-lost` | those two screens |

| Staff page | On |
| --- | --- |
| `pin-0` to `pin-9` | the number pad. The sixth digit signs in |
| `pin-error` | the message after a wrong passcode |
| `board` | everything behind the passcode |
| `order` | one for each order, with `data-order-id`, `data-room` and `data-status` |
| `loaded`, `cancel`, `clear` | the buttons of an order, inside its `order` |
| `robot-state` | where Wren is, with `data-state` |
| `retry-docking` | **Try docking again** |
| `sign-out` | leave |

An element that does not apply is absent or hidden, not only disabled.
