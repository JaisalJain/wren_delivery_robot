#!/usr/bin/env python3
"""Does every test notice what it is there for? Runs the tests against stand-ins that each make one mistake.

    .venv/bin/python tests/prove_tests_can_fail.py                 all of them, about an hour
    .venv/bin/python tests/prove_tests_can_fail.py late_cancel     only some
    .venv/bin/python tests/prove_tests_can_fail.py --list

First the chosen tests must pass on a stand-in without mistakes. Then, for each mistake, the test named here must fail.
The table goes to generated/test_results/proof.md. The measurements themselves are proved by test_measurements.py.
"""
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "generated" / "test_results" / "proof"
SENSORS = {"STAND_IN_SENSORS": "1"}

# mistake: (test that must notice, words that its message must contain)
MISTAKES = {
    # of the robot
    "second_commander": ("test_topics.py::test_one_source_for_each_command", "only the collision monitor"),
    "second_transform": ("test_topics.py::test_frame_tree", "second publisher"),
    "slow_lidar": ("test_topics.py::test_sensor_and_odometry_rates", "/scan: messages a second"),
    "missing_frame": ("test_topics.py::test_frame_tree", "missing"),
    "reads_truth": ("test_topics.py::test_one_source_for_each_command", "listen to /ground_truth/pose"),
    "wall_clock": ("test_topics.py::test_one_source_for_each_command", "simulation time"),
    "sees_itself": ("test_topics.py::test_the_lidar_sees_the_plan_and_not_the_robot", "robot itself"),
    "bad_odometry": ("test_odometry.py::test_ten_metres_and_a_full_turn", "position error"),
    "bad_map": ("test_map.py::test_the_map_lies_on_the_floor_plan", "to the plan, worst"),
    "poor_arrival": ("test_trips.py::test_every_trip_arrives", "distance from the stop position"),
    "too_fast": ("test_trips.py::test_every_trip_arrives", "top speed"),
    "cuts_corners": ("test_trips.py::test_every_trip_arrives", "closest to a wall or furniture"),
    "bumps": ("test_trips.py::test_every_trip_arrives", "contacts reported"),
    "poor_docking": ("test_docking.py::test_ten_dockings", "distance from the docked position"),
    "any_tag": ("test_tags.py::test_every_door_is_recognised", "verified"),
    "sleeps_in_front": ("test_orders.py::test_a_blocked_corridor_that_is_cleared", "drives on after the way is free"),
    "blind_at_103": ("test_twenty_deliveries.py::test_deliveries_in_a_row_without_help", "to 103: needs_staff"),
    # of the delivery service
    "two_open_orders": ("test_orders.py::test_double_taps", "the other: refused"),
    "any_key_opens": ("test_web_api.py::test_a_bad_key_opens_nothing", "another room's key"),
    "tells_other_rooms": ("test_web_api.py::test_live_updates", "another room is told nothing"),
    "staff_page_open": ("test_web_api.py::test_staff_calls_need_the_passcode", "not signed in"),
    "endless_guessing": ("test_web_api.py::test_zz_guessing_the_passcode_is_slowed_down", "sixth try"),
    "no_item_limit": ("test_web_api.py::test_orders_that_make_no_sense", "refused"),
    "bare_errors": ("test_web_api.py::test_orders_that_do_not_exist", "message a guest can read"),
    "slow_updates": ("test_web_api.py::test_live_updates", "updates a second"),
    "refuses_repeats": ("test_orders.py::test_double_taps", "answers with the order as it is"),
    "menu_for_all": ("test_web_api.py::test_menu_and_map", "without a key"),
    "announces_unchecked": ("test_orders.py::test_a_delivery_from_order_to_dock", "had not been checked"),
    "trusts_old_arrival": ("test_restart.py::test_restart_during_a_trip[WAITING_FOR_PICKUP-ends3]", "not true"),
    "announces_unread": ("test_wrong_tags.py::test_no_announcement_at_the_wrong_tag", "not true"),
    "waits_for_ever": ("test_orders.py::test_nobody_collects", "not_collected"),
    "late_cancel": ("test_orders.py::test_cancelling", "cancelling on the way"),
    "newest_first": ("test_orders.py::test_a_queue_of_three", ""),
    "empties_bay_early": ("test_orders.py::test_a_tag_that_cannot_be_read", "still in the bay"),
    "keeps_bay_full": ("test_orders.py::test_a_delivery_from_order_to_dock", "in the bay at the end"),
    "sends_twice": ("test_orders.py::test_double_taps", "after tapping Loaded twice"),
    "forgets_orders": ("test_restart.py::test_restart_while_orders_wait", "still known"),
    "announces_after_restart": ("test_restart.py::test_restart_during_a_trip", "not true"),
    "never_gives_up": ("test_orders.py::test_a_corridor_that_stays_blocked", "needs_staff"),
    "gives_up_at_once": ("test_orders.py::test_a_corridor_that_stays_blocked", "waited in front"),
    "silent_when_stuck": ("test_orders.py::test_the_way_home_is_blocked", "NEEDS_HELP"),
    "docks_in_theory": ("test_orders.py::test_docking_fails", "state: DOCKED"),
    "leaves_unloaded": ("test_orders.py::test_nothing_leaves_before_staff_confirm", ""),
    "forgets_failed_orders": ("test_orders.py::test_a_tag_that_cannot_be_read", "on the staff page"),
    # of the pages
    "no_chime": ("test_pages.py::test_a_whole_order[105]", "a chime"),
    "shows_codes": ("test_pages.py::test_the_staff_passcode", "codes shown"),
    "small_buttons": ("test_pages.py::test_screen_sizes[iPad]", "under 48 px"),
    "knocks_again": ("test_pages.py::test_a_page_with_the_wrong_key", "tried again"),
    "stays_quiet_offline": ("test_pages.py::test_the_connection_is_lost", "says that the connection is lost"),
    "fetches_font": ("test_pages.py::test_a_whole_order[105]", "calls to other sites"),
    "ignores_other_ipad": ("test_pages.py::test_two_ipads_in_one_room", "for 'live'"),
    "says_no_time_left": ("test_pages.py::test_a_whole_order[105]", "first time left"),
    "double_button": ("test_pages.py::test_impatient_taps", "times the page sent it"),
}


def run(name, tests, fault=""):
    """Runs tests on the stand-ins. Returns exit code and output."""
    environment = [f"STAND_IN_FAULT={fault}", *([f"{k}={v}" for k, v in SENSORS.items()] if any(t.startswith(("test_topics", "test_map")) for t in tests) else [])]
    command = [ROOT / "tools" / "simrun", "--time", "2400", f"proof-{name}", "--", "env", *environment, sys.executable, "-m", "pytest", "-x" if fault else "-q",
               *[ROOT / "tests" / t for t in tests], "--robot", "stand-in", "--service", "stand-in", "--deliveries", "10", "--results", OUT / name]
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.txt").write_text(done.stdout + done.stderr)
    return done.returncode, done.stdout


def main(chosen):
    if chosen == ["--list"]:
        print("\n".join(f"{m:26} {t}" for m, (t, _) in MISTAKES.items()))
        return 0
    chosen = chosen or list(MISTAKES)
    rows, started = [], time.monotonic()
    tests = sorted({MISTAKES[m][0] for m in chosen})
    groups = {}
    for t in tests:
        groups.setdefault(t.split("::")[0], []).append(t)
    with ThreadPoolExecutor(3) as pool:                    # each in its own bubble
        for name, (code, out) in zip(groups, pool.map(lambda g: run(f"good_{g[:-3]}", groups[g]), groups)):
            last = out.strip().splitlines()[-1] if out.strip() else ""
            rows.append((f"none ({name})", "all pass", code == 0, last.strip("= ")))
            print(rows[-1], flush=True)

        def one(mistake):
            test, words = MISTAKES[mistake]
            code, out = run(mistake, [test], mistake)
            why = [line[4:].strip() for line in out.splitlines() if line.startswith("E  ")]
            started = not re.search(r"\d+ errors?\b", (out.strip().splitlines() or [""])[-1])       # an error before the test began proves nothing
            return mistake, test, started and code == 1 and words.lower() in " ".join(why).lower(), (why or ["it passed" if code == 0 else f"exit code {code}"])[0]
        for row in pool.map(one, chosen):
            rows.append(row)
            print(row, flush=True)
    lines = ["| Mistake | Test that must notice | Noticed | What it said |", "| --- | --- | --- | --- |"]
    lines += [f"| {m} | `{t}` | {'yes' if ok else '**NO**'} | {why[:230].replace('|', '/')} |" for m, t, ok, why in rows]
    (OUT.parent / "proof.md").write_text("\n".join(lines) + "\n")
    (OUT.parent / "proof.json").write_text(json.dumps(rows, indent=1))
    missed = [m for m, _, ok, _ in rows if not ok]
    print(f"\n{len(rows) - len(missed)} of {len(rows)} as they should be, {time.monotonic() - started:.0f} s. Not: {missed}")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
