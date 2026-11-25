"""Raindrops on the lens (degradations/lens/raindrop.py). The model tests are slow (GPU,
weights from third_party/weights.yaml); exact placement itself is tested in
test_droplet_placement.py."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from degradation_fw import Pipeline, Step, get
from degradation_fw.core.io import save_image

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "contamination_examples.py"
SPOTS = [[0.3, 0.4, 0.2], [0.7, 0.6, 0.15]]


def test_spots_are_checked():
    deg = get("raindrop")
    assert deg.scope == "local" and not deg.deterministic
    assert deg.resolve_params({}) == {"spots": [[0.5, 0.5, 0.2]]}
    assert deg.resolve_params({"spots": SPOTS}) == {"spots": SPOTS}
    for spots, message in (([], "at least 1 row"), ([[0.3, 0.4, 0]], r"size = 0 not in \(0, 1\]"),
                           ([[0.3, -0.1, 0.2]], r"y = -0.1 not in \[0, 1\]"), ([[0.3, 0.4]], "expected 3 numbers")):
        with pytest.raises(ValueError, match=message):
            deg.resolve_params({"spots": spots})


def test_describe():
    info = {"seed": 1234, "spots": [
        {"spot": [0.3, 0.4, 0.2], "drops": [{"size_px": 259, "case": "ZoomIn", "cut_by_edge": False}]},
        {"spot": [0.7, 0.6, 0.5], "drops": [{"size_px": 80, "case": "ZoomOut", "cut_by_edge": False},
                                            {"size_px": 30, "case": "ZoomOut", "cut_by_edge": True}]}]}
    assert get("raindrop").describe(info) == "2 spot(s) -> 3 drop(s): 1 zoom-in, 2 zoom-out; seed 1234"


@pytest.fixture
def folder(tmp_path, data_dir):
    """Two input images: the 96 x 128 test scene and a 300 x 400 random one."""
    src = tmp_path / "in"
    src.mkdir()
    Image.open(data_dir / "fog_scene.png").convert("RGB").save(src / "scene.png")
    save_image(np.random.default_rng(5).random((300, 400, 3), dtype=np.float32), src / "noise.png")
    return src


@pytest.mark.slow
def test_same_as_the_script(usable, folder, tmp_path):
    """degfw run / apply and the GUI give what scripts/contamination_examples.py --droplet
    gives with the seed recorded in each image's .json: same image, same mask, same
    placement record."""
    usable("raindrop")
    outs = Pipeline([Step("raindrop", {"spots": SPOTS})], seed=0).run_folder(folder, tmp_path / "fw")
    for out in outs:
        step = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))["steps"][0]
        assert step["outputs"] == {"mask": f"{out.stem}_mask.png"}
        script_out = tmp_path / "script" / out.stem
        subprocess.run([sys.executable, str(SCRIPT), "--image", str(folder / out.name), "--out", str(script_out),
                        "--seed", str(step["info"]["seed"]), *[a for s in SPOTS for a in ("--droplet", *map(str, s))]],
                       cwd=ROOT, check=True, capture_output=True)
        for ours, theirs in ((out, "droplet.png"), (out.with_name(f"{out.stem}_mask.png"), "droplet_mask.png")):
            np.testing.assert_array_equal(np.asarray(Image.open(ours)), np.asarray(Image.open(script_out / theirs)))
        record = json.loads((script_out / "seed.json").read_text(encoding="utf-8"))["droplet_placements"]
        assert [{k: v for k, v in s.items() if k != "drops"} for s in step["info"]["spots"]] == record


@pytest.mark.slow
def test_each_drop_lands_where_asked(usable, folder, tmp_path):
    """The recorded centroid of every spot is within 0.5 px per axis of the target."""
    usable("raindrop")
    out = Pipeline([Step("raindrop", {"spots": SPOTS})], seed=3).run_folder(folder, tmp_path / "out")[0]
    spots = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))["steps"][0]["info"]["spots"]
    height, width = np.asarray(Image.open(out)).shape[:2]
    for spot in spots:
        x, y, _ = spot["spot"]
        col, row = spot["centroid_px"]
        assert abs(col - (x * width - 0.5)) <= 0.5 and abs(row - (y * height - 0.5)) <= 0.5


@pytest.mark.slow
def test_too_small_image_says_which_drop(usable):
    """On a tiny image the blurred shape vanishes: a clear error naming the drop, not an
    image without drops."""
    deg = usable("raindrop")
    tiny = np.random.default_rng(0).random((32, 48, 3), dtype=np.float32)
    with pytest.raises(RuntimeError, match=r"drop at 0.5 0.5 with size 0.2: .*larger image"):
        deg(tiny, np.random.default_rng(0))
