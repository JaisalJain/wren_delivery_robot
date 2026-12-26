"""Options and fixtures shared by all tests. README.md explains how to run them."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support.plan import ROOT  # noqa: E402
from support.results import Report  # noqa: E402


def pytest_addoption(parser):
    group = parser.getgroup("hotel")
    group.addoption("--world", choices=["plain", "hotel"], default="plain", help="plain test world, or the finished hotel")
    group.addoption("--robot", choices=["sim", "fake", "stand-in"], default="sim",
                    help="sim: the simulation; fake: hotel_delivery's fake_robot.launch.py; stand-in: tests/support/stand_in_robot.py")
    group.addoption("--service", choices=["real", "stand-in"], default="real",
                    help="stand-in: a small imitation of the delivery service, used to prove that the tests can fail")
    group.addoption("--mode", choices=["navigation", "mapping"], default=None, help="start the simulation for driving (usual) or for making a map")
    group.addoption("--drive-topic", default="/cmd_vel_nav", help="where tests that steer by hand send their commands")
    group.addoption("--results", default=None, help="folder for measured numbers (default generated/test_results)")
    group.addoption("--clock", type=float, default=6.0, help="simulated seconds for each real one, stand-in robot only")
    group.addoption("--trips", type=int, default=24, help="how many trips test_trips.py makes, 8 or more so that every door is touched")
    group.addoption("--deliveries", type=int, default=20, help="how many deliveries test_twenty_deliveries.py makes in a row")
    group.addoption("--headed", action="store_true", help="show the browser")


@pytest.fixture(scope="session")
def options(request):
    get = request.config.getoption
    folder = Path(get("--results") or ROOT / "generated" / "test_results")

    class Options:
        world, robot, service, drive_topic, clock, headed, mode, trips, deliveries = (get(f"--{n}") for n in (
            "world", "robot", "service", "drive-topic", "clock", "headed", "mode", "trips", "deliveries"))
        results = folder if folder.is_absolute() else ROOT / folder
    return Options


@pytest.fixture(autouse=True)
def _needs_the_simulator(request, options):
    if request.node.get_closest_marker("simulator") and options.robot != "sim":
        pytest.skip("only means something in the simulation: use --robot sim")


@pytest.fixture(scope="module")
def simulation(request, options):
    """A running world with the robot in its dock. A module says what it waits for with NEEDS."""
    from support.robot import Simulation
    sim = Simulation(options.world, mode=options.mode or getattr(request.module, "MODE", "navigation"),
                     robot=options.robot, drive_topic=options.drive_topic, clock=getattr(request.module, "CLOCK", options.clock), start=getattr(request.module, "SET_DOWN_AT", None))
    sim.start(getattr(request.module, "NEEDS", ("robot", "navigation")))
    yield sim
    sim.stop()


@pytest.fixture
def report(request, options):
    """Collects results under the test's name. Tests end with report.finish()."""
    file = Path(request.node.fspath).stem.replace("test_", "", 1)
    name = f"{file}.{re.sub(r'[^A-Za-z0-9]+', '_', request.node.name.replace('test_', '', 1)).strip('_')}"
    r = Report(name, options.results, file=Path(request.node.fspath).name, world=options.world, robot=options.robot, service=options.service)
    yield r
    ended = getattr(request.node, "ended", None)
    if not r.complete and not (ended and ended.skipped):         # it stopped half way: say so, and why
        r.about["stopped_by"] = str(ended.longrepr).strip().splitlines()[-1] if ended and ended.longrepr else "cut off"
        r.write()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    if call.when != "teardown":
        item.ended = outcome.get_result()


@pytest.fixture
def keep(request, options, report):
    """Saves the recording beside the results, so that a run can be judged again later. A test that is cut off leaves one too."""
    saved = []

    def save(run):
        saved.append(run.save(options.results / f"{report.name}.run.json.gz"))
        return saved[-1]
    yield save
    ended, source = getattr(request.node, "ended", None), request.node.funcargs.get("simulation") or request.node.funcargs.get("hotel")
    if not saved and ended and ended.failed and source and source.recorder:
        save(source.recorder.run())


@pytest.fixture(scope="module")
def running_hotel(request, options):
    """Robot and delivery service, up and listening."""
    from support.hotel import Hotel
    hotel = Hotel(options, swap=getattr(request.module, "SWAP", None))
    try:
        hotel.start()
        yield hotel
    finally:
        hotel.stop()


@pytest.fixture
def hotel(running_hotel):
    """The same hotel, at rest: no orders, robot docked, nothing in the way."""
    running_hotel.settle()
    return running_hotel
