"""Running the Flatpak of PrusaSlicer: which folders it may use, and what is said when it cannot. Nothing is started here."""

import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from paintpilot import slicer

PROGRAM = "flatpak run --branch=beta com.prusa3d.PrusaSlicer"
START = ["flatpak", "run", "--branch=beta", "--die-with-parent", "--unshare=network"]
REAL_AVAILABLE = slicer.available


@pytest.fixture
def flatpak(monkeypatch, tmp_path):
    """A home with the settings of PaintPilot in it, and a flatpak that only writes down what it was asked."""
    fake = SimpleNamespace(home=tmp_path / "home", settings=str(tmp_path / "home" / "settings"), started=[], code=0, stderr="")

    def run(command, **_):
        fake.started.append(command)
        if not fake.code:
            Path(command[-1]).parent.mkdir(parents=True, exist_ok=True)
            Path(command[-1]).write_bytes(b"made")
        return SimpleNamespace(returncode=fake.code, stdout="", stderr=fake.stderr)

    monkeypatch.setenv("PAINTPILOT_SLICER", PROGRAM)
    monkeypatch.setenv("PAINTPILOT_SLICER_DATA", fake.settings)
    monkeypatch.setattr(Path, "home", lambda: fake.home)
    monkeypatch.setattr(shutil, "which", lambda *a, **k: "/usr/bin/flatpak")
    monkeypatch.setattr(slicer, "available", REAL_AVAILABLE)
    monkeypatch.setattr(slicer.subprocess, "run", run)
    return fake


def test_only_the_used_folders(flatpak, tmp_path):
    model, second = str(tmp_path / "models" / "a.stl"), str(tmp_path / "models" / "B.3MF")
    at_home = str(flatpak.home / "c.obj")
    output = str(tmp_path / "out" / "o.3mf")
    arguments = [model, second, at_home, "--printer-profile", "Prusa XL 5T 0.4", "--export-3mf"]
    slicer.run(arguments, output, 5)
    shared = [f"--filesystem={tmp_path / 'models'}", f"--filesystem={tmp_path / 'out'}"]
    assert flatpak.started == [[*START, *shared, "com.prusa3d.PrusaSlicer", "--datadir", flatpak.settings, *arguments, "-o", output]]


def test_a_relative_model(flatpak, tmp_path, monkeypatch):
    (tmp_path / "models").mkdir()
    monkeypatch.chdir(tmp_path / "models")
    here = os.getcwd()
    slicer.run(["a.stl", "--export-3mf"], "o.3mf", 5)
    assert flatpak.started == [[*START, f"--filesystem={here}", "com.prusa3d.PrusaSlicer", "--datadir", flatpak.settings,
                                os.path.join(here, "a.stl"), "--export-3mf", "-o", os.path.join(here, "o.3mf")]]


def test_a_colon_in_the_folder(flatpak, tmp_path):
    output = str(tmp_path / "out" / "o.3mf")
    folder = f"{tmp_path}{os.sep}a:b"  # not os.path.join: on Windows "a:" would be a drive
    with pytest.raises(slicer.SlicerError) as told:
        slicer.run([f"{folder}{os.sep}a.stl", "--export-3mf"], output, 5)
    assert str(told.value) == f'The Flatpak of PrusaSlicer cannot open files in {folder}, because of the ":" in the name. Move the file to your home folder.'
    assert flatpak.started == []
    slicer.run([f"{flatpak.home}{os.sep}a:b{os.sep}a.stl", "--export-3mf"], output, 5)
    assert len(flatpak.started) == 1


def test_the_error_has_no_dconf(flatpak, tmp_path, monkeypatch):
    flatpak.code, flatpak.stderr = 1, "(process:2): dconf-WARNING **: failed to commit changes\nNo such file\n"
    for program in (PROGRAM, "/made/up/PrusaSlicer"):  # on every system
        monkeypatch.setenv("PAINTPILOT_SLICER", program)
        monkeypatch.setattr(slicer, "available", lambda: True)
        with pytest.raises(slicer.SlicerError) as told:
            slicer.run(["--export-3mf"], str(tmp_path / "o.3mf"), 5)
        assert str(told.value) == "PrusaSlicer failed: No such file"
