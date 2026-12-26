"""Wren's exterior is found from the world file, wherever the project's folder is."""
import json

import pytest

from hotel_description import looks


@pytest.mark.parametrize("folder", ["hotel", "my projects/a hotel", "Zoë & co"])
def test_the_exterior_that_a_world_file_names(tmp_path, monkeypatch, folder):
    root = tmp_path / folder
    (root / "assets").mkdir(parents=True)
    (root / "assets" / "body.glb").write_bytes(b"")
    manifest = root / "assets" / "world.json"
    manifest.write_text(json.dumps({"visuals": [{"zone": "wren", "name": "wren_body", "mesh": "assets/body.glb"}]}))
    world = root / "hotel_world.sdf"
    world.write_text(f'<?xml version="1.0"?>\n<!-- Generated.\n     {looks.MARK}{manifest} -->\n<sdf version="1.9"></sdf>')
    monkeypatch.setattr(looks, "ROOT", root)
    body, = looks.exterior_for(str(world))["base_link"]
    assert "wren_body" in body
    assert "%20" not in body, "Gazebo does not read that"
    if "&" not in folder:
        assert f"file://{root}/assets/body.glb" in body


def test_a_world_without_that_line_gets_the_plain_exterior(tmp_path):
    world = tmp_path / "plain world.sdf"
    world.write_text('<?xml version="1.0"?>\n<sdf version="1.9"></sdf>')
    assert looks.exterior_for(str(world)) == looks.plain_exterior()
