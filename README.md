# Wren, a hotel delivery robot in simulation

![Wren leaves its dock, drives down the corridor, reads the tag at a door, hands over two bottles and docks again](media/delivery.gif)

*A delivery that was recorded in the simulation and then rendered in Blender. The full film is in `media/film.mp4`.*

Wren is a delivery robot in The Solenne, a small luxury hotel with eight rooms that exists only in simulation.
A guest orders water or towels on the iPad in their room, staff load the robot at its dock, and it drives to the door, reads the tag beside
it to be sure it is the right room, tells the guest, waits, and drives home.
It runs on ROS 2 Jazzy, Gazebo Harmonic, Nav2 with its docking server, SLAM Toolbox and AprilTag, with web pages made with FastAPI and Preact, and a hotel modelled in Blender.

**Contents:**
[How a delivery goes](#how-a-delivery-goes) ·
[What you need](#what-you-need) ·
[Start](#start) ·
[A first delivery](#a-first-delivery) ·
[On a real iPad](#on-a-real-ipad) ·
[Every part alone](#every-part-alone) ·
[More to try](#more-to-try) ·
[Safety](#how-it-stays-safe) ·
[When something does not start](#when-something-does-not-start) ·
[Folders](#folders) ·
[Results](#measured-results) ·
[Credits](#credits-and-licences)

## How a delivery goes

1. The guest taps what they need and then **Send order**. The page turns into a plan of the floor that shows where Wren is.
2. The staff page says what to put on the shelves, and for which room. Staff load Wren and tap **Loaded, send Wren**.
3. Wren leaves its dock and drives to the door. It plans its way on a saved map and drives around whatever stands in it.
4. At the door it turns to the small framed tag beside the frame and reads it. Only the right tag counts as arrived.
5. The guest's page changes completely, a bell rings, and a countdown of two minutes starts.
6. The guest takes the things and taps **Got it**. Wren drives home and docks, guided by the tag on its dock.

| The guest's page while Wren is on its way | The same page when Wren has arrived |
| --- | --- |
| ![Floor plan with Wren and its route to room 105](media/guest_page.png) | ![Green page: Wren is at your door, 1:59 left](media/guest_page_arrived.png) |

| At the door: the tag has been read, the light turns green | Home again, at the dock |
| --- | --- |
| ![Wren stands at a door with a green light band and faces the tag](media/at_the_door.jpg) | ![Wren back at its dock beside the lift](media/docking.jpg) |

The last two pictures are from the film. In Gazebo, while it runs, the hotel looks like this:

![The hotel's corridor in Gazebo, with Wren at the far end](media/gazebo_corridor.jpg)

## What you need

- **Ubuntu 24.04** and **ROS 2 Jazzy**. Follow the [ROS installation guide](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html)
  as far as its package source. The command below then installs ROS, Gazebo Harmonic and everything else:

  ```bash
  sudo apt install git ros-dev-tools ros-jazzy-desktop ros-jazzy-ros-gz ros-jazzy-navigation2 \
    ros-jazzy-slam-toolbox ros-jazzy-robot-localization ros-jazzy-apriltag-ros ros-jazzy-xacro \
    python3-fastapi python3-uvicorn python3-websockets python3-scipy python3-matplotlib \
    python3-opencv python3-pil python3-pytest python3-venv
  ```
- **Node.js 22.18 or newer**, to build the web pages. Ubuntu's own version 18 is too old; [nodejs.org](https://nodejs.org/en/download) has newer ones.
- **A graphics card.** Gazebo draws the hotel with it, and also what the robot's camera and LiDAR see. Without one everything starts, but the
  finished hotel ran at only about 15 % of real speed in a trial on a fast processor. The [plain hotel](#the-plain-hotel) is much lighter.
- **About 1 GB of disk space** for this project when it is built. ROS and Gazebo come on top.
- Google Chrome, only for the tests that open the web pages. Blender 5.3, only to change the hotel or render the film.

## Start

Get the project and build it. This also builds the web pages and writes the two Gazebo worlds. It takes a minute or a few.

```bash
git clone https://github.com/JaisalJain/wren_delivery_robot.git
cd wren_delivery_robot
tools/build
```

Start everything: Gazebo with the hotel and the robot, navigation, tags and docking, the delivery service with its web pages, and RViz.

```bash
source install/setup.bash
ros2 launch hotel_bringup demo.launch.py rviz:=true
```

Leave out `rviz:=true` if you do not need RViz. Add `gui:=false` to run without Gazebo's window; the robot works just the same.
**Ctrl+C** in this terminal stops everything.

Every other terminal needs the same `source install/setup.bash`, in the project's folder, before the commands on this page.

Gazebo's window opens in the lobby, and the view is yours to move: drag with the left button to slide, with the middle button to turn, and scroll to zoom.
To let it follow Wren, right-click the robot and choose *Follow*; Esc stops that.

RViz shows what the robot knows: the map, its planned way, what stands around it, and the picture from its camera.

![RViz with the map, the planned way and the camera picture](media/rviz.png)

## A first delivery

1. With the demo running, ask for the addresses in a second terminal. It prints one address for each room, and the staff page with its passcode:

   ```bash
   source install/setup.bash
   ros2 run hotel_delivery room_links
   ```
2. Open the address of room 105 in a browser. Tap **Still water** and then **Send order**.

   ![The guest's page: one still water chosen, and the button Send order](media/step_order.png)
3. Open the staff address in a second window and enter the passcode. When the page says **Load for room 105**, tap **Loaded, send Wren**.
   In the simulation the bottle appears on Wren's shelf by itself.

   | The staff page asks for the passcode | Then it says what to load, and for which room |
   | --- | --- |
   | ![Six empty boxes for the passcode, and a number pad](media/step_passcode.png) | ![Load for room 105: one still water, and the button Loaded, send Wren](media/step_load.png) |

4. Watch Wren in Gazebo, or on the plan of the guest's page. The way to room 105 takes about a minute.

   ![The guest's page: Wren is on its way, with its route on the floor plan](media/step_on_the_way.png)
5. When the guest's page says **Wren is at your door**, tap **Got it**. The shelf is empty again, and Wren drives home.

   | Wren has arrived and waits for two minutes | After **Got it**, Wren drives home |
   | --- | --- |
   | ![Green page: Wren is at your door, 2:00 left, and the button Got it](media/step_arrived.png) | ![With our compliments: Wren is on its way back](media/step_collected.png) |

A larger order looks like this on the staff page:

![The staff page: two bottles of water and slippers to load for room 105](media/staff_page.png)

Each address contains a key that belongs to its room. The keys and the staff passcode are made on the first start and kept in
`config/access.local.yaml`, which git ignores. Delete that file to get new ones. Orders are kept in `generated/data`.

## On a real iPad

1. The iPad and the computer must be on the same Wi-Fi.
2. Open the address that `room_links` prints for the room in Safari, with its key. Use that address and not `localhost`, which on the iPad means the iPad itself.
3. Tap **Share**, then **Add to Home Screen**. Opened from there, the page fills the screen.
4. A bell rings when Wren arrives. Browsers make no sound before the first touch, so after a reload the page may show
   **Ring a bell when Wren arrives**. Tap it once.

If the page does not open, a firewall on the computer may block port 8080, or the Wi-Fi may keep its devices apart, as guest networks often do.

**Use this only in a network you trust.** The pages use plain HTTP, because a certificate needs a public name and a computer in a private
network has none. So anybody in the same network could read along, including the room keys and the passcode. Never open the port to the internet.

## Every part alone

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

## More to try

### The web pages without Gazebo

The real delivery service with a pretend robot, which needs no graphics card. Open the pages as [above](#a-first-delivery).

```bash
ros2 launch hotel_delivery fake_robot.launch.py
```

It can also go faster and get into trouble. Here Wren never gets through, and brings the order back:

```bash
ros2 launch hotel_delivery fake_robot.launch.py speed:=10 way_out:=blocked
```

`ros2 launch hotel_delivery fake_robot.launch.py --show-args` lists everything it can do.

### The plain hotel

The same floor plan with grey walls and simple boxes. It starts fast and suits work on the robot's behaviour.

```bash
ros2 launch hotel_bringup sim.launch.py world:=plain gui:=false
```

### Two tags exchanged

Puts room 105's tag beside room 103, and the other way round. Order for room 103: Wren sees the wrong tag, tries three times, and brings the things back. The guest reads that a member of staff will bring them.

```bash
python3 tools/plain_world.py generated/swapped.sdf --swap 103 105
ros2 launch hotel_bringup sim.launch.py world:=plain world_file:=$PWD/generated/swapped.sdf gui:=false
```

### Another floor plan, a new map

Every dimension of the hotel is in `config/hotel_layout.yaml`. After a change, check the plan, build again, and let the robot make a new map of the plain hotel.
It drives through the hotel by itself for about five minutes, measures the new map against the plan, and keeps it only if it is within 5 cm.

```bash
python3 tools/layout.py check
tools/build
tools/simrun --time 1500 map -- ros2 run hotel_navigation make_map plain
tools/build hotel_navigation
```

The finished hotel is mapped in the same way with `hotel` in place of `plain`, but its walls and furniture have to be made again in Blender first:
[assets/world/README.md](assets/world/README.md) says how.

### Tests

```bash
# once: what the tests need
python3 -m venv --system-site-packages .venv && .venv/bin/pip install -r tests/requirements.txt

# the measuring itself, without a simulation
.venv/bin/python -m pytest tests/test_measurements.py

# one trip to each door of the plain hotel
tools/simrun --time 1500 trips -- .venv/bin/python -m pytest tests/test_trips.py --world plain --trips 8

# a whole order through both pages in Chrome, with the pretend robot
tools/simrun --time 900 pages -- .venv/bin/python -m pytest "tests/test_pages.py::test_a_whole_order[105]" --robot fake
```

`tools/simrun` runs one command with its own ROS domain, web port and order log, stops it after a time limit, and cleans up.
[tests/README.md](tests/README.md) explains all tests and their limits.

### The film and the Blender file

The hotel is in `blender/world/the_solenne.blend`. The film needs the recording of a delivery, which a test makes:

```bash
tools/simrun --time 900 order -- .venv/bin/python -m pytest tests/test_orders.py::test_a_delivery_from_order_to_dock --world plain
```

A small version of the film, with one picture in 24, takes a few minutes:

```bash
blender/film/render.sh --step 24 --size 640x360 --samples 16 \
  --recording generated/test_results/orders.a_delivery_from_order_to_dock.run.json.gz
python3 blender/film/assemble.py --step 24 --no-title --out generated/film/small.mp4
```

Without `--step`, `--size` and `--samples` the first command makes every picture of the full film, which takes several hours.
Empty `generated/film/frames` before that, because pictures that exist are not made again.

## How it stays safe

Wren drives at 0.6 m/s at most. Every command to its wheels passes one last check, whichever part sent it. That check slows Wren down when
something is within 1.2 m ahead and stops it at 0.35 m. If the LiDAR falls silent, Wren stops.

| What happens | What Wren does |
| --- | --- |
| Something stands in the way | Drives around it if there is room. If the way is closed, it waits and tries again, five times, then brings the things back. The guest reads that a member of staff will bring them. |
| A person comes near | Slows down, keeps to one side or stands still, and goes on when there is room. |
| Somebody stands at the tag | Waits at a distance of 1.2 to 2 m and comes closer when they step aside. |
| The tag cannot be read, or is the wrong one | Finds its position again and tries again, three times in all. Then it brings the things back. The guest is never told that it has arrived. |
| Nobody collects within two minutes | Brings the things back. The order stays on the staff page until somebody clears it. |
| Docking fails | Backs out and tries again, three times. Then it stands still, asks for help on the staff page, and waits for **Try docking again**. |
| The delivery service crashes | It starts again by itself and carries on from its order log. If Wren was at a door, it reads the tag again before the guest is told anything. |

## When something does not start

| What you see | What to do |
| --- | --- |
| `Package 'hotel_bringup' not found` | Run `source install/setup.bash` in this terminal, in the project's folder. |
| `... does not exist. Make it with: ...` | Run `tools/build` without a package name. It writes the two worlds. |
| `address already in use` | Another program uses port 8080. Choose another port in every terminal, before the commands: `export HOTEL_WEB_PORT=8090`. |
| `Detected jump back in time`, or a robot that jumps about | Two simulations hear each other. Stop one, or start the second one as shown below. |
| Parts that do not hear each other after a hard crash | Stop everything, then run `fastdds shm clean`. |
| Gazebo's window is slow or does not open | Start with `gui:=false` and watch in RViz or on the pages. |

To run a second simulation beside the first, give it its own names before you start it:

```bash
export ROS_DOMAIN_ID=2 GZ_PARTITION=second HOTEL_WEB_PORT=8090 HOTEL_DATA_DIR=$PWD/generated/second
```

**To stop everything,** press Ctrl+C in each terminal. Red lines such as `process has died ... exit code -2` are normal at that moment. Afterwards nothing should be left:

```bash
pgrep -af "gz sim"      # prints nothing when Gazebo has ended
```

## Folders

| Folder | What is in it |
| --- | --- |
| `config/` | The floor plan with every dimension; names, menu and rules of the service |
| `src/hotel_bringup` | The launch files that start everything, and the RViz view |
| `src/hotel_layout` | Gives the other packages the floor plan |
| `src/hotel_description` | The robot: body, joints, sensors |
| `src/hotel_gazebo` | The simulated worlds, the bridge to ROS, the battery, obstacles for the tests |
| `src/hotel_navigation` | Position, maps, route planning, speed limits, stopping |
| `src/hotel_perception` | Reading tags, checking the room, docking |
| `src/hotel_interfaces` | The project's own ROS messages |
| `src/hotel_delivery` | Orders, the course of a delivery, the web server, the pretend robot |
| `web/` | The guest's and the staff's page |
| `blender/`, `assets/` | The scripts and files of the hotel, the robot and the film; the finished models |
| `tests/`, `tools/` | Tests; helpers for building, running, rendering and the floor plan |
| `media/` | The film and the pictures on this page |

## Measured results

Positions are the simulator's true ones, not the robot's own estimate.

| In the finished hotel | Measured | Limit |
| --- | --- | --- |
| Trips to all eight doors | 12 of 12 arrived | all |
| Distance from the right place at the door, worst | 2.3 cm, 0.7° | 5 cm, 3° |
| Dockings from ten different places | 10 of 10, worst 0.9 cm and 2.6° | 2 cm, 3° |
| Orders through the web pages, one for each room | 8 of 8 delivered | all |
| Orders where something goes wrong: a blocked way, a tag that cannot be read, cancelling, double taps, two iPads | 17 of 17 as intended | all |
| Seventeen situations with suitcases, trolleys, people, a silent LiDAR and a shove | 17 of 17 passed | all |
| Closest to a person while moving | 0.33 m | 0.30 m |
| Contacts with anything in all of these | 0 | 0 |
| Map compared with the floor plan, worst place | 4.1 cm | 5 cm |

| In the plain hotel | Measured | Limit |
| --- | --- | --- |
| Arrivals announced at a wrong door, with two tags exchanged | 0 | 0 |
| Orders lost when the service is stopped in the middle of a delivery | 0 of 7 | 0 |

## Credits and licences

- Downloaded textures, pictures and tags: [assets/CREDITS.md](assets/CREDITS.md). Each piece of furniture has its own list, `assets/props/NAME/CREDITS.md`.
- Fonts and software of the web pages: [web/CREDITS.md](web/CREDITS.md).
- This project itself, code and models, is under the [Apache License 2.0](LICENSE). Downloaded textures, pictures, fonts and tags keep their own licences, given in the lists above.
