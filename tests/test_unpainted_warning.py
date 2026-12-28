from test_parts import beads


def test_warning_when_unpainted_surface_takes_the_new_colour(open_mesh, tmp_path):
    s = open_mesh(beads())
    own = s.project.parts[0].extruder
    assert "unpainted" in s.set_toolhead_color(own, "#000000")["warning"]
    assert "warning" not in s.set_toolhead_color(own % 5 + 1, "#000000")
    assert "unpainted" in s.save(str(tmp_path / "a.3mf"))["warning"]
    s.fill_all(own)
    assert "warning" not in s.set_toolhead_color(own, "#101010")
    assert "warning" not in s.save(str(tmp_path / "a.3mf"))
