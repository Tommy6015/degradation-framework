"""Raindrops on the lens (degradations/lens/raindrop.py). The model tests are slow (GPU,
weights from third_party/weights.yaml); exact placement itself is tested in
test_droplet_placement.py. Coverage mode (decision 0012): the quick tests use a fake
generator that draws round drops; the slow ones the real network."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from degradation_fw import Pipeline, Step, get
from degradation_fw.core.io import save_image, to_uint8
from degradation_fw.degradations.lens import raindrop

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "contamination_examples.py"
SPOTS = [[0.3, 0.4, 0.2], [0.7, 0.6, 0.15]]


def test_spots_are_checked():
    deg = get("raindrop")
    assert deg.scope == "local" and not deg.deterministic
    assert deg.resolve_params({}) == {"mode": "spots", "spots": [[0.5, 0.5, 0.2]], "coverage": 0.2,
                                      "size_min": 0.05, "size_max": 0.2, "tolerance": 0.005, "layout_seed": 0}
    assert deg.resolve_params({"spots": SPOTS})["spots"] == SPOTS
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
    assert get("raindrop").describe({**info, "coverage": 0.1234}).endswith("; covered 12.3 %")
    coverage = {"mode": "coverage", "target": 0.5, "coverage": 0.50312, "layout_seed": 3, "drops": [{}] * 9}
    assert get("raindrop").describe(coverage) == "covered 50.3 % (target 50 %): 9 drops, layout seed 3"


def test_coverage_params_are_checked():
    deg = get("raindrop")
    params = deg.resolve_params({"mode": "coverage", "coverage": 0.5, "size_min": 0.1, "size_max": 0.1})
    assert (params["mode"], params["coverage"], params["size_min"], params["size_max"]) == ("coverage", 0.5, 0.1, 0.1)
    for overrides, message in (({"mode": "random"}, "mode"), ({"coverage": 0.99}, "coverage"),
                               ({"tolerance": 0.05}, "tolerance"), ({"size_min": 0}, "size_min"),
                               ({"size_min": 0.3, "size_max": 0.1}, "size_min 0.3 is larger than size_max 0.1")):
        with pytest.raises(ValueError, match=message):
            deg.resolve_params(overrides)


# ---- coverage mode with a fake generator: round drops, no GPU ---------------------------
class FakeGenerator:
    """Stands in for the exact-placement DropletGenerator: a soft round drop of diameter
    size x longer side centred on x, y; and a simulate_droplet that blends it as the real
    one does (weight = blend_weight of its uint8 mask), darkening the image."""

    def __init__(self):
        self.last_droplets, self.last_placement, self.calls = [], None, 0

    def generate_mask(self, x, y, size, blur_kernel_size, blur_sigma, height=None, width=None, return_square=False):
        self.calls += 1
        rows, cols = np.mgrid[0:height, 0:width]
        radius = size * max(height, width) / 2
        d = np.hypot(cols - (x * width - 0.5), rows - (y * height - 0.5))
        mask = np.clip((radius + 10 - d) / 20, 0, 1).astype(np.float32)
        self.last_placement = {"spot": [x, y, size], "attempts": 1}
        return mask

    def simulate_droplet(self, f_C, raw_img, x, y, size, **render):
        gt = np.uint8(self.generate_mask(x, y, size, 41, 0, *raw_img.shape[:2]) * 255)
        if not (gt >= 128).any():
            self.last_droplets = []
            return raw_img.copy(), np.zeros(gt.shape, np.uint8)
        self.last_droplets = [{"size_px": int(size * max(raw_img.shape[:2])), "case": "ZoomOut", "cut": False}]
        w = raindrop.blend_weight(gt)[..., None]
        return (w * (raw_img * 0.5) + (1 - w) * raw_img).astype(np.uint8), gt


@pytest.fixture
def fake(monkeypatch):
    pytest.importorskip("cv2")
    pytest.importorskip("torch")  # set_seed seeds torch too
    gen = FakeGenerator()
    monkeypatch.setattr(raindrop, "_GENERATOR", gen)
    monkeypatch.setattr(raindrop.Raindrop, "unavailable_reason", classmethod(lambda cls: None))
    return gen


def test_blend_weight_is_simulate_droplets():
    cv2 = pytest.importorskip("cv2")
    gt = np.zeros((60, 80), np.uint8)
    gt[20:40, 30:50] = 200
    blurred = cv2.GaussianBlur(gt, (41, 41), 0)
    np.testing.assert_array_equal(raindrop.blend_weight(gt), blurred / np.max(blurred))
    gt[gt > 0] = 127  # no droplet pixel (>= 128): simulate_droplet leaves the image unchanged
    assert not raindrop.blend_weight(gt).any()


def test_coverage_adds_up_the_drops():
    pytest.importorskip("cv2")
    state = raindrop.Coverage(60, 80)
    gt = np.zeros((60, 80), np.uint8)
    gt[10:50, 10:40] = 255
    w = raindrop.blend_weight(gt)
    state.add(gt)
    state.add(gt)
    np.testing.assert_array_equal(state.remaining, (1 - w) * (1 - w))
    assert state.fraction == float(((1 - (1 - w) ** 2) >= 0.1).mean())


@pytest.mark.parametrize("target, tolerance", [(0.05, 0.005), (0.2, 0.005), (0.5, 0.005), (0.8, 0.005), (0.5, 0.01)])
def test_layout_reaches_the_coverage(fake, target, tolerance):
    layout = raindrop.plan_layout(300, 400, target, 0.05, 0.2, tolerance, layout_seed=1)
    assert abs(layout["coverage"] - target) <= tolerance
    assert all(0.05 <= size <= 0.2 and isinstance(seed, int) for _, _, size, seed in layout["drops"])
    assert layout["candidates"] >= len(layout["drops"])


def test_layout_depends_only_on_its_arguments(fake):
    a = raindrop.plan_layout(300, 400, 0.3, 0.05, 0.2, 0.005, layout_seed=4)
    assert raindrop.plan_layout(300, 400, 0.3, 0.05, 0.2, 0.005, layout_seed=4) == a
    assert raindrop.plan_layout(300, 400, 0.3, 0.05, 0.2, 0.005, layout_seed=5)["drops"] != a["drops"]
    one = raindrop.plan_layout(300, 400, 0.3, 0.12, 0.12, 0.005, layout_seed=4)
    assert {size for _, _, size, _ in one["drops"]} == {0.12}


def test_unreachable_coverage_is_an_error(fake, monkeypatch):
    with pytest.raises(RuntimeError, match=r"coverage 30.0% ± 0.1% not reached: after 40 candidate drops"):
        raindrop.plan_layout(300, 400, 0.3, 1.0, 1.0, 0.001, layout_seed=0, candidates=40)  # each covers everything

    def draws_nothing(*args, **kwargs):
        raise RuntimeError("no droplet")

    monkeypatch.setattr(fake, "generate_mask", draws_nothing)
    with pytest.raises(RuntimeError, match="the network drew no drop for 50 candidates in a row"):
        raindrop.plan_layout(300, 400, 0.3, 0.05, 0.2, 0.005, layout_seed=0)


def same_size_folder(root, n=3, shape=(300, 400)):
    root.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        save_image(np.random.default_rng(i).random((*shape, 3), dtype=np.float32), root / f"frame_{i}.png")
    return root


def test_one_layout_for_the_whole_run(fake, tmp_path):
    """Coverage mode with the fake generator through the pipeline: every image of the run
    gets the same layout, the layout is planned once, the covered area is saved and its
    share is recorded."""
    src = same_size_folder(tmp_path / "in")
    step = Step("raindrop", {"mode": "coverage", "coverage": 0.4, "layout_seed": 2})
    outs = Pipeline([step], seed=0).run_folder(src, tmp_path / "out")
    infos = [json.loads(o.with_suffix(".json").read_text(encoding="utf-8"))["steps"][0] for o in outs]
    covered = [np.asarray(Image.open(o.with_name(f"{o.stem}_covered.png"))) for o in outs]
    assert all(info["outputs"] == {"mask": f"{o.stem}_mask.png", "covered": f"{o.stem}_covered.png"}
               for info, o in zip(infos, outs))
    assert all(info["info"]["drops"] == infos[0]["info"]["drops"] for info in infos)
    assert all(np.array_equal(c, covered[0]) for c in covered)
    info = infos[0]["info"]
    assert (covered[0] == 255).mean() == info["coverage"] and abs(info["coverage"] - 0.4) <= 0.005
    assert (info["mode"], info["target"], info["size_range"], info["layout_seed"]) == ("coverage", 0.4, [0.05, 0.2], 2)
    planned = raindrop.plan_layout(300, 400, 0.4, 0.05, 0.2, 0.005, layout_seed=2)
    assert [d["spot"] + [d["seed"]] for d in info["drops"]] == planned["drops"]
    # another seed of the run changes nothing: coverage mode does not use rng
    again = Pipeline([step], seed=9).run_folder(src, tmp_path / "again")
    assert all(np.array_equal(np.asarray(Image.open(a)), np.asarray(Image.open(b))) for a, b in zip(outs, again))


def test_images_of_another_size_get_their_own_layout(fake, tmp_path, capsys):
    src = same_size_folder(tmp_path / "in", n=1)
    save_image(np.random.default_rng(9).random((240, 320, 3), dtype=np.float32), src / "small.png")
    outs = Pipeline([Step("raindrop", {"mode": "coverage", "coverage": 0.3})], seed=0).run_folder(src, tmp_path / "out")
    infos = [json.loads(o.with_suffix(".json").read_text(encoding="utf-8"))["steps"][0]["info"] for o in outs]
    assert infos[0]["drops"] != infos[1]["drops"] and all(abs(i["coverage"] - 0.3) <= 0.005 for i in infos)
    assert "images of several sizes" in capsys.readouterr().out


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
        assert step["outputs"] == {"mask": f"{out.stem}_mask.png", "covered": f"{out.stem}_covered.png"}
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


# ---- coverage mode with the real network ------------------------------------------------
@pytest.mark.slow
@pytest.mark.parametrize("height, width", [(1200, 1920), (600, 960)])
def test_real_layout_reaches_the_coverage(usable, height, width):
    """Targets 5-80 % x 2 layout seeds, and once a tolerance of ±1 point: the covered share
    is within the tolerance, every drop's size within the range."""
    usable("raindrop")
    for target in (0.05, 0.2, 0.5, 0.8):
        for layout_seed in (0, 1):
            layout = raindrop.plan_layout(height, width, target, 0.05, 0.2, 0.005, layout_seed)
            assert abs(layout["coverage"] - target) <= 0.005, (target, layout_seed, layout["coverage"])
            assert all(0.05 <= size <= 0.2 for _, _, size, _ in layout["drops"])
    assert abs(raindrop.plan_layout(height, width, 0.3, 0.05, 0.1, 0.01, 0)["coverage"] - 0.3) <= 0.01


@pytest.mark.slow
def test_real_weight_is_what_simulate_droplet_blends_with(usable, monkeypatch):
    """The weight the planning computes (blend_weight) is, for every drop, the one
    simulate_droplet blends with: taken from inside it, from its cv2.GaussianBlur call on
    the uint8 mask."""
    usable("raindrop")
    module = raindrop.third_party()
    real_blur, seen = module.cv2.GaussianBlur, []

    def spy(src, ksize, sigma, *args, **kwargs):
        out = real_blur(src, ksize, sigma, *args, **kwargs)
        if src.ndim == 2 and src.dtype == np.uint8:  # simulate_droplet: the blending mask
            seen.append((src.copy(), out / np.max(out)))
        return out

    image = (np.random.default_rng(0).random((600, 960, 3)) * 255).astype(np.uint8)
    layout = raindrop.plan_layout(600, 960, 0.4, 0.05, 0.2, 0.005, 3)
    monkeypatch.setattr(module.cv2, "GaussianBlur", spy)  # cv2 itself: blend_weight would be seen too
    raindrop.render_layout(image, layout["drops"])
    monkeypatch.undo()
    assert len(seen) == len(layout["drops"])
    state = raindrop.Coverage(600, 960)
    for gt, weight in seen:
        np.testing.assert_array_equal(raindrop.blend_weight(gt), weight)
        state.add(gt)
    assert state.fraction == layout["coverage"]


@pytest.mark.slow
def test_real_series_shares_one_layout_independent_of_the_batch(usable, tmp_path):
    """All images of a run share the layout (same mask and covered area); the result of an
    image does not depend on which other images are in the run, nor on a rerun; the GUI
    preview is the generated image."""
    from degradation_fw.gui import logic

    usable("raindrop")
    src = same_size_folder(tmp_path / "in", shape=(480, 640))
    params = {"mode": "coverage", "coverage": 0.3}
    outs = Pipeline([Step("raindrop", params)], seed=0).run_folder(src, tmp_path / "all")
    masks = [np.asarray(Image.open(o.with_name(f"{o.stem}_{k}.png"))) for o in outs for k in ("mask", "covered")]
    assert all(np.array_equal(m, masks[i % 2]) for i, m in enumerate(masks))
    alone = tmp_path / "alone"
    alone.mkdir()
    (alone / "frame_2.png").write_bytes((src / "frame_2.png").read_bytes())
    single = Pipeline([Step("raindrop", params)], seed=0).run_folder(alone, tmp_path / "single")[0]
    for name in ("frame_2.png", "frame_2_mask.png", "frame_2_covered.png"):
        np.testing.assert_array_equal(np.asarray(Image.open(tmp_path / "all" / name)),
                                      np.asarray(Image.open(tmp_path / "single" / name)))
    shown = logic.preview("raindrop", params, str(src), "frame_1.png")
    np.testing.assert_array_equal(to_uint8(shown.result),
                                  np.asarray(Image.open(tmp_path / "all" / "frame_1.png")))
    np.testing.assert_array_equal(shown.extras["covered"], np.asarray(Image.open(tmp_path / "all" / "frame_1_covered.png")))
