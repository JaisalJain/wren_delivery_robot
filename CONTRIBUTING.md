# Contributing

Bug reports and pull requests are welcome. For anything large, open an issue first.

## Build

Install what the [README](README.md#what-you-need) lists, then:

```bash
tools/build                     # everything, with the web pages and the two Gazebo worlds
tools/build hotel_navigation    # one package and what it depends on
```

## Test

Run these before every pull request. They need no graphics card, and CI runs the same ones:

```bash
(cd web && npm test)                               # the pages, in the installed Google Chrome
python3 tools/layout.py check                      # the floor plan
source install/setup.bash
colcon test --base-paths src --return-code-on-test-failure
python3 -m pytest tests/test_measurements.py
```

If you change how the robot drives, docks, reads tags or delivers, also run the matching test in Gazebo, and give its numbers in the pull request.
This needs a graphics card, and the test environment described in [tests/README.md](tests/README.md):

```bash
tools/simrun --time 3000 trips -- .venv/bin/python -m pytest tests/test_trips.py --world plain
```

Do not loosen a limit to make a test pass. If a limit seems wrong, say so in the pull request.

## Dimensions

Every dimension of the hotel and the robot comes from `config/hotel_layout.yaml`, and only from there. Read it through `tools/layout.py`, or through
the `hotel_layout` package in ROS code, and never copy a number. After a change to the file, run the check above and `tools/build`.
Files in `generated/` are made by scripts: change the script, not the file.

## Commits

- One change for each commit, with a message like `fix(docking): line up again after a lost tag`: lower case, imperative, under 72 characters.
- Types: `feat`, `fix`, `perf`, `refactor`, `test`, `docs`, `build`, `ci`, `chore`, `style`.
- New textures, models or fonts need a free licence and a line in the matching `CREDITS.md`. Keep every file under 50 MB.

Contributions are published under the [Apache License 2.0](LICENSE).
