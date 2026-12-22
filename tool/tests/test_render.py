"""Tests for stacked template rendering."""

from pathlib import Path

from condaenvs.render import dump_yaml, render_spec

LV = ("dev", "sci", "esb")

T = {
    "envs/dev/devXYY-resources-template.yml": (
        "channels: [conda-forge]\ndependencies:\n  - click\n"
        "  - python=X.YY\n  - pip\n  - pip:\n      - ct3\n"
    ),
    "envs/sci/sciXYY-resources-template.yml": (
        "channels: [conda-forge]\ndependencies:\n  - numpy\n  - click\n"
    ),
    "envs/esb/esbXYY-resources-template.yml": (
        "channels: [conda-forge]\ndependencies: []\n"
    ),
}


def test_dev_render():
    s = render_spec(T.__getitem__, LV, "dev", "3.12")
    assert s["name"] == "dev312" and s["channels"] == ["conda-forge"]
    assert s["dependencies"] == [
        "click", "python=3.12", "pip", {"pip": ["ct3"]}
    ]


def test_sci_stacks_and_dedupes():
    s = render_spec(T.__getitem__, LV, "sci", "3.13")
    assert s["dependencies"] == [
        "click", "python=3.13", "pip", "numpy", {"pip": ["ct3"]}
    ]


def test_empty_esb_equals_sci_contents():
    esb = render_spec(T.__getitem__, LV, "esb", "3.13")["dependencies"]
    sci = render_spec(T.__getitem__, LV, "sci", "3.13")["dependencies"]
    assert esb == sci


def test_no_prefix_and_roundtrip():
    out = dump_yaml(render_spec(T.__getitem__, LV, "sci", "3.10"))
    assert "prefix" not in out and "python=3.10" in out


def test_real_templates_render():
    root = Path(__file__).parents[2]
    s = render_spec(lambda p: (root / p).read_text(), LV, "sci", "3.13")
    assert "python=3.13" in s["dependencies"]
    assert "scipy" in s["dependencies"]
