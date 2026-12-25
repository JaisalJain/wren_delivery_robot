"""Does the map that the robot uses lie on the floor plan?

    tools/simrun map -- python3 -m pytest tests/test_map.py --world plain
"""
import numpy as np
from nav_msgs.msg import OccupancyGrid
from support import measure
from support.recorder import LATCHED, heading

NEEDS = ("robot",)


def test_the_map_lies_on_the_floor_plan(simulation, report, options):
    r, got = simulation.recorder, []
    r.node.create_subscription(OccupancyGrid, "/map", got.append, LATCHED)
    r.until(lambda: got, 60, "a map on /map")
    m = got[-1]
    grid = np.array(m.data, np.int16).reshape(m.info.height, m.info.width)
    o = m.info.origin
    report.add(measure.map_against_layout(grid, m.info.resolution, (o.position.x, o.position.y, heading(o.orientation))))
    draw(grid, m.info, options.results / f"map_{options.world}.png")
    report.finish()


def draw(grid, info, path):
    """The map in grey with the plan's outlines over it in red, to look at."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from support import geometry as geo
    from support.plan import ROBOT
    figure, axes = plt.subplots(figsize=(18, 9))
    x, y = info.origin.position.x, info.origin.position.y
    axes.imshow(np.where(grid < 0, 50, grid), cmap="gray_r", origin="lower", vmin=0, vmax=100,
                extent=(x, x + grid.shape[1] * info.resolution, y, y + grid.shape[0] * info.resolution))
    for b in geo.fixed_boxes(ROBOT["lidar_height"]):
        axes.add_patch(plt.Rectangle((b["x0"], b["y0"]), b["x1"] - b["x0"], b["y1"] - b["y0"], fill=False, color="red", lw=0.6))
    axes.set_aspect("equal")
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=110, bbox_inches="tight")
