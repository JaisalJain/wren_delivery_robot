"""Gazebo ends with whatever started it. A stand-in takes the place of `gz sim`, as deaf to a closed terminal as the real one."""
import importlib.util
import os
import pty
import signal
import sys
import time
from pathlib import Path

import pytest
from launch import LaunchContext
from launch.actions import ExecuteProcess
from launch.utilities import perform_substitutions

HERE = Path(__file__).resolve().parents[1]
KEEPER = HERE / "scripts" / "gazebo"
STAND_IN = """#!/usr/bin/env python3
import os, signal, sys, time
signal.signal(signal.SIGHUP, signal.SIG_IGN)
if os.environ.get("SLOW"):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
with open(os.environ["NOTES"], "a") as f:
    print(os.getpid(), *sys.argv[1:], sep="|", file=f)
time.sleep(60)
"""


@pytest.fixture
def start(tmp_path):
    """Starts the keeper in a terminal of its own. Returns that terminal and what is running."""
    (tmp_path / "gz").write_text(STAND_IN)
    (tmp_path / "gz").chmod(0o755)
    notes, closing = tmp_path / "notes", []

    def begin(*arguments, before=(), nohup=False, **more):
        notes.write_text("")
        env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "NOTES": str(notes), **more}
        pid, terminal = pty.fork()
        if pid == 0:
            signal.signal(signal.SIGHUP, signal.SIG_IGN if nohup else signal.SIG_DFL)
            os.execvpe(sys.executable, [sys.executable, *before, str(KEEPER), *arguments], env)
        closing.append(pid)
        end = time.monotonic() + 10
        while len(notes.read_text().splitlines()) < 1 + ("--window" in arguments) and time.monotonic() < end:
            time.sleep(0.05)
        lines = [line.split("|") for line in notes.read_text().splitlines()]
        return pid, terminal, {int(line[0]): line[1:] for line in lines}
    yield begin
    for pid in closing:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.waitpid(pid, 0)


def alive(pids):
    out = []
    for pid in pids:
        try:
            if Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z":
                out.append(pid)
        except OSError:
            pass
    return out


def gone(pids, seconds):
    end = time.monotonic() + seconds
    while alive(pids) and time.monotonic() < end:
        time.sleep(0.05)
    return not alive(pids)


def test_server_and_window_are_started_with_the_world(start):
    _, _, parts = start("/a folder/world.sdf", "--window")
    server, window = sorted(parts.values(), key=lambda a: "-g" in a)
    assert "-s" in server and "/a folder/world.sdf" in server and "--headless-rendering" not in server
    assert "-g" in window


@pytest.mark.parametrize("window", [(), ("--window", )], ids=["without a window", "with a window"])
def test_a_closed_terminal_ends_them_at_once(start, window):
    keeper, terminal, parts = start("world.sdf", *window)
    os.close(terminal)
    assert gone([keeper, *parts], 1.5)


def test_started_with_nohup_they_outlive_the_terminal(start):
    keeper, terminal, parts = start("world.sdf", nohup=True)
    os.close(terminal)
    assert not gone([keeper, *parts], 1.5)
    os.kill(keeper, signal.SIGTERM)
    assert gone([keeper, *parts], 4.9)


def test_ctrl_c_ends_them(start):
    keeper, terminal, parts = start("world.sdf", "--window")
    os.write(terminal, b"\x03")
    assert gone([keeper, *parts], 3)


def test_ctrl_c_ends_them_even_when_they_do_not_listen(start):
    keeper, terminal, parts = start("world.sdf", "--window", SLOW="1")
    os.write(terminal, b"\x03")
    time.sleep(0.5)
    os.write(terminal, b"\x03")                 # ros2 launch passes it on once more
    assert gone([keeper, *parts], 4.9), "ros2 launch would have lost its patience"


def test_closing_the_window_ends_the_server(start):
    keeper, _, parts = start("world.sdf", "--window")
    os.kill(next(pid for pid, a in parts.items() if "-g" in a), signal.SIGKILL)
    assert gone([keeper, *parts], 3)


def test_a_launch_file_that_was_killed_takes_them_along(start):
    parent, _, parts = start("world.sdf", "--window", before=("-c", "import subprocess, sys; subprocess.run(sys.argv[1:])"))
    os.kill(parent, signal.SIGKILL)
    assert gone(parts, 3)


def test_a_world_in_a_folder_with_spaces_stays_one_argument(tmp_path):
    spec = importlib.util.spec_from_file_location("gazebo_launch", HERE / "launch" / "gazebo.launch.py")
    launch_file = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launch_file)
    world = tmp_path / "my projects" / "world.sdf"
    world.parent.mkdir()
    world.write_text('<?xml version="1.0"?>\n<sdf version="1.9"></sdf>')
    context = LaunchContext()
    context.launch_configurations.update(world="plain", world_file=str(world), gui="false", start_pose="")
    gazebo = next(a for a in launch_file.start(context) if type(a) is ExecuteProcess)
    assert [perform_substitutions(context, part) for part in gazebo.cmd][1:] == [str(world)]
    assert not gazebo.shell
