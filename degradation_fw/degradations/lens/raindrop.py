"""Raindrops on the lens: the water droplet generator of camera_contamination_simulation
(third_party/camera_contamination_simulation), with every drop placed exactly where it
is asked for (decision 0009): the network only draws the shape.

Two modes (param mode):
  spots     one row X, Y, SIZE per drop (param spots):
              uv run degfw run raindrop -i INPUT -o OUTPUT -p "spots=[[0.3, 0.4, 0.2], [0.7, 0.6, 0.15]]"
  coverage  only the intensity: random drops until the given share of the image is covered
            (decision 0012); all images of a run (of one size) get the same layout:
              uv run degfw run raindrop -i INPUT -o OUTPUT -p mode=coverage coverage=0.5
Also in a pipeline config, or in the GUI (Local). Every result also gets its mask,
<name>_mask.png: the soft drop area, 0..255 (decision 0011), and its covered area,
<name>_covered.png: 255 where the drops make up at least COVER_WEIGHT (10 %) of the
result, 0 elsewhere. The covered share is recorded in both modes.

  X, Y  where the drop's centroid lies, 0..1 of the image width / height (exact)
  SIZE  given to the network, relative to the longer image side; only roughly the drop's
        size (measured: about 0.8x of it for 0.1-0.3, varying 2-3x between seeds; from
        about 0.4 on a spot splits into several drops)

scripts/contamination_examples.py --droplet runs the same code (render(),
placed_generator_class()), so the same spots and seed give the same image and mask
there: the seed of every image is recorded in its .json (info.seed).

Randomness: the network and the rendering use the global random generators of random,
numpy and torch. spots mode: they are seeded once per image, before its spots, with a
seed drawn from the degradation's rng. coverage mode: every drop has its own seed, drawn
with its position and size from layout_seed; rng is not used, so the layout depends only
on the parameters and the image size.
Needs an NVIDIA GPU: the model weights were saved on GPU and only load with CUDA.
"""

from __future__ import annotations

import random

import numpy as np

from degradation_fw.core.base import Degradation
from degradation_fw.core.io import to_uint8
from degradation_fw.core.params import Choice, Float, Int, Table
from degradation_fw.core.paths import use_third_party
from degradation_fw.core.registry import register
from degradation_fw.core.weights import weight_path
from degradation_fw.degradations.lens.placement import place_mask, shape_pixels

REPO = "camera_contamination_simulation"  # third_party/camera_contamination_simulation
# Python packages of its dependency group (camera-contamination in pyproject.toml) and its model
MODULES = ("torch", "cv2", "scipy", "matplotlib")
WEIGHTS = ("contamination_droplet",)
F_C = 380  # camera focal length in px used by the authors for WoodScape (see end of contamination_simulation.py)
MASK_THRESHOLD = 0.5  # mask value from which a pixel counts as droplet (bounding box / ZoomIn-ZoomOut decision)
ATTEMPTS = 20  # network calls per spot until the shape has a droplet pixel
MODES = ("spots", "coverage")
COVER_WEIGHT = 0.1  # a pixel counts as covered where the drops make up at least this share of it (decision 0012)
SIZE_RANGE = (0.05, 0.2)  # coverage mode: default range of the drop sizes
CANDIDATES = 2000  # coverage mode: candidate drops tried at most for one layout
FAILS_IN_A_ROW = 50  # coverage mode: give up when the network draws nothing for this many candidates in a row
# simulate_droplet's settings, as in the authors' example (tuned for images of about 960 px)
RENDER = {"mask_blurr_gauss_kernel": 41, "blur_sigma": 0, "b_strength": 0.001, "ib_gauss_kernel": 201,
          "blurr_roi_gauss_kernel": 41, "mood": "black", "mask_threshold": MASK_THRESHOLD}


def third_party():
    """The vendored contamination_simulation module, loaded on first use. It imports its
    own modules by top-level name (from noise import pnoise2)."""
    use_third_party(REPO, modules=["contamination_simulation", "noise"])
    import contamination_simulation

    return contamination_simulation


_PLACED: type | None = None


def placed_generator_class() -> type:
    """PlacedDropletGenerator: the vendored DropletGenerator whose network only draws the
    shape; the droplet is put exactly at (x, y) (decision 0009). Built on first use, so
    that importing this module loads no third-party code."""
    global _PLACED
    if _PLACED is not None:
        return _PLACED

    class PlacedDropletGenerator(third_party().DropletGenerator):
        """simulate_droplet() gets its mask from generate_mask(); overriding that method is
        the only change, so everything after it (splitting into droplets, ZoomIn/ZoomOut,
        refraction, blending) is the original code. The network is always asked for a
        droplet in the centre of the max(H, W) square, so the shape is complete; then the
        shape is moved so that the centroid of its droplet pixels lies on (x, y)
        (placement.py). Several separate pieces move together. If the network draws no
        droplet pixel, it is called again (the random numbers continue, so the result
        stays reproducible), up to `attempts` times."""

        def __init__(self, model_path: str, threshold: float = MASK_THRESHOLD, attempts: int = ATTEMPTS):
            super().__init__(model_path=model_path)
            self.threshold, self.attempts = threshold, attempts
            self.last_placement: dict | None = None  # filled by every generate_mask call

        def generate_mask(self, x, y, size, blur_kernel_size, blur_sigma, height=None, width=None,
                          return_square=False):
            side = max(height, width)
            for attempt in range(1, self.attempts + 1):
                shape = super().generate_mask(0.5, 0.5, size, blur_kernel_size, blur_sigma, side, side)
                if shape_pixels(shape, self.threshold).any():
                    break
            else:
                raise RuntimeError(f"drop at {x:g} {y:g} with size {size:g}: the network drew no droplet in "
                                   f"{self.attempts} attempts; use a larger size, or a larger image (the "
                                   f"generator is made for images of about 960 px)")
            mask, canvas, top, left, info = place_mask(shape, x, y, height, width, self.threshold)
            self.last_placement = {"spot": [x, y, size], **info, "attempts": attempt}
            return (mask, canvas, top, left) if return_square else mask

    _PLACED = PlacedDropletGenerator
    return _PLACED


_GENERATOR = None


def generator():
    """The exact-placement generator with its model loaded (once per process)."""
    global _GENERATOR
    if _GENERATOR is None:
        _GENERATOR = placed_generator_class()(str(weight_path("contamination_droplet")))
    return _GENERATOR


def set_seed(seed: int) -> None:
    """Seed the global generators that the vendored code draws from."""
    import torch

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def as_unit(mask: np.ndarray) -> np.ndarray:
    """Mask as float32 in 0..1 (the generators return uint8 0..255 or float 0..1)."""
    m = mask.astype(np.float32)
    return m / 255.0 if np.issubdtype(mask.dtype, np.integer) else m


def mask_u8(mask: np.ndarray) -> np.ndarray:
    """Mask as uint8 0..255, as the script has always saved it (scaled, not rounded)."""
    m = mask.astype(np.float32)
    if m.max() > 1.0:
        m = m / 255.0
    return (np.clip(m, 0, 1) * 255).astype(np.uint8)


def blend_weight(gt_mask: np.ndarray) -> np.ndarray:
    """The weight (0..1, float64) with which simulate_droplet blends one spot's drop
    content into the image, from the uint8 mask it returns for that spot: the mask blurred
    once more and scaled to a maximum of 1, exactly as in contamination_simulation.py
    (simulate_droplet: cv2.GaussianBlur(gt_mask, (k, k), 0), then mask / np.max(mask)).
    All 0 if the spot has no droplet pixel in the image: simulate_droplet then leaves the
    image unchanged (and returns an all-0 mask)."""
    import cv2

    if not (gt_mask >= 128).any():  # find_droplets' test: np.uint8(mask * 255) >= 0.5 * 255
        return np.zeros(gt_mask.shape, np.float64)
    k = RENDER["mask_blurr_gauss_kernel"]
    blurred = cv2.GaussianBlur(gt_mask, (k, k), 0)
    return blurred / np.max(blurred)


class Coverage:
    """Which share of every pixel the drops make up. The drops are blended one after the
    other (result = w * drop + (1 - w) * image), so after drops 1..n a pixel keeps
    prod(1 - w_i) of the original image and the drops make up the rest. A pixel is
    covered where that rest is at least COVER_WEIGHT (decision 0012)."""

    def __init__(self, height: int, width: int):
        self.remaining = np.ones((height, width))  # share of the original image left in each pixel

    def with_drop(self, gt_mask: np.ndarray) -> np.ndarray:
        """What `remaining` would be with one more spot (its uint8 mask from simulate_droplet)."""
        return self.remaining * (1 - blend_weight(gt_mask))

    def add(self, gt_mask: np.ndarray) -> None:
        self.remaining = self.with_drop(gt_mask)

    @staticmethod
    def covered_by(remaining: np.ndarray) -> np.ndarray:
        return (1 - remaining) >= COVER_WEIGHT

    @property
    def covered(self) -> np.ndarray:
        """Boolean map of the covered pixels."""
        return self.covered_by(self.remaining)

    @property
    def fraction(self) -> float:
        """Covered share of the image, 0..1."""
        return float(self.covered.mean())


def _draw(gen, img: np.ndarray, x: float, y: float, size: float) -> tuple[np.ndarray, np.ndarray, dict]:
    """One spot on img: (new image, the spot's uint8 mask, its record: the spot, its
    placement (exact placement only) and the drops it became)."""
    img, mask = gen.simulate_droplet(f_C=F_C, raw_img=img, x=x, y=y, size=size, **RENDER)
    placed = getattr(gen, "last_placement", None)  # only the exact-placement generator has one
    record = dict(placed) if placed is not None else {"spot": [x, y, size]}
    record["drops"] = [{"size_px": int(d["size_px"]), "case": d["case"], "cut_by_edge": bool(d["cut"])}
                       for d in gen.last_droplets]
    return img, mask, record


def render(rgb_u8: np.ndarray, spots, seed: int, gen=None,
           coverage: Coverage | None = None) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Drops at every spot [x, y, size], each on the result of the previous one, after
    seeding with `seed` (spots mode). gen: a DropletGenerator; default generator() (exact
    placement); the script passes the original one for --droplet-placement network.
    coverage: if given, every spot is added to it.
    Returns (image uint8 RGB, merged mask in 0..1: maximum over the spots, one record per
    spot: the spot, its placement (exact placement only) and the drops it became)."""
    gen = generator() if gen is None else gen
    set_seed(seed)
    img, merged, records = rgb_u8, None, []
    for x, y, size in spots:
        img, mask, record = _draw(gen, img, x, y, size)
        merged = as_unit(mask) if merged is None else np.maximum(merged, as_unit(mask))
        if coverage is not None:
            coverage.add(mask)
        records.append(record)
    return img, merged, records


def plan_layout(height: int, width: int, coverage: float, size_min: float, size_max: float,
                tolerance: float, layout_seed: int, gen=None, candidates: int = CANDIDATES) -> dict:
    """Random drops until the covered share of a height x width image is within
    `tolerance` of `coverage` (coverage mode, decision 0012).

    Every candidate drop: x, y uniform in 0..1, size log-uniform in [size_min, size_max]
    (more small drops than large ones), and its own seed, all drawn from
    np.random.default_rng(layout_seed); so the layout depends only on the arguments.
    Only the masks are computed, nothing is rendered. A candidate that would take the
    coverage above coverage + tolerance is left out (since every drop has its own seed,
    that changes nothing for the others), and later candidates are drawn smaller than it
    (but not below size_min): close to the target only small drops still fit.
    Returns {"drops": [[x, y, size, seed], ...], "coverage": covered share reached,
    "candidates": number tried}. Raises RuntimeError if the target is not reached."""
    gen = generator() if gen is None else gen
    rng = np.random.default_rng(layout_seed)
    state = Coverage(height, width)
    drops, reached, tried, fails = [], 0.0, 0, 0
    cap = size_max  # largest size still drawn; shrinks when a candidate is too large
    while reached < coverage - tolerance:
        if tried >= candidates or fails >= FAILS_IN_A_ROW:
            if fails >= FAILS_IN_A_ROW:
                why = (f"the network drew no drop for {fails} candidates in a row (sizes {size_min:g}-{size_max:g} "
                       f"on a {width} x {height} image; the generator is made for images of about 960 px)")
            else:
                why = f"after {tried} candidate drops"
            raise RuntimeError(f"coverage {coverage:.1%} ± {tolerance:.1%} not reached: {why}, {len(drops)} drop(s) "
                               f"cover {reached:.2%}. Try a larger tolerance, a smaller size_min or a lower coverage.")
        tried += 1
        x, y = (float(v) for v in rng.random(2))
        size = float(min(max(np.exp(rng.uniform(np.log(size_min), np.log(cap))), size_min), cap))
        seed = int(rng.integers(2**32))
        set_seed(seed)
        try:
            mask = gen.generate_mask(x, y, size, RENDER["mask_blurr_gauss_kernel"], RENDER["blur_sigma"],
                                     height, width)
        except RuntimeError:  # the network drew no droplet at this size: take another candidate
            fails += 1
            continue
        fails = 0
        remaining = state.with_drop(np.uint8(mask * 255))  # the uint8 mask, as simulate_droplet makes it
        share = float(Coverage.covered_by(remaining).mean())
        if share > coverage + tolerance:
            cap = max(size_min, min(cap, 0.9 * size))
            continue
        state.remaining, reached = remaining, share
        drops.append([x, y, size, seed])
    return {"drops": drops, "coverage": reached, "candidates": tried}


def render_layout(rgb_u8: np.ndarray, drops, gen=None,
                  coverage: Coverage | None = None) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """The drops of a layout [x, y, size, seed] (from plan_layout), each seeded with its
    own seed, each on the result of the previous one (coverage mode). Returns what
    render() returns; every record also has the drop's seed."""
    gen = generator() if gen is None else gen
    img, merged, records = rgb_u8, None, []
    for x, y, size, seed in drops:
        set_seed(seed)
        img, mask, record = _draw(gen, img, x, y, size)
        merged = as_unit(mask) if merged is None else np.maximum(merged, as_unit(mask))
        if coverage is not None:
            coverage.add(mask)
        records.append({**record, "seed": seed})
    return img, merged, records


@register
class Raindrop(Degradation):
    name = "raindrop"
    label = "Raindrops on the lens"
    description = ("Water drops on the lens (camera_contamination_simulation): a network draws each drop's shape. "
                   "Spots mode: one drop per table row, placed exactly at x, y. Coverage mode: random drops until "
                   "the given share of the image is covered, the same layout for every image of the run.")
    scope = "local"
    requires_modules = MODULES
    requires_weights = WEIGHTS
    params = {
        "mode": Choice(default="spots", choices=MODES, label="Mode",
                       help="spots: one drop per row of the table below. coverage: random drops until the given "
                            "share of the image is covered (the table is not used then)"),
        "spots": Table(default=((0.5, 0.5, 0.2),), columns=("x", "y", "size"),
                       min=(0.0, 0.0, 0.0), max=(1.0, 1.0, 1.0), open_min=(False, False, True),
                       label="Drops (spots mode, one row each)",
                       help="x, y: position of the drop's centre, 0..1 of the image width / height; "
                            "size: relative to the longer side, about 0.1-0.3 (larger ones split up)"),
        "coverage": Float(default=0.2, min=0.01, max=0.95, step=0.01, label="Coverage (coverage mode)",
                          help="Share of the image covered by the drops: pixels the drops make up at least "
                               "10 % of, their soft edges included"),
        "size_min": Float(default=SIZE_RANGE[0], min=0.01, max=1.0, step=0.01,
                          label="Smallest drop size (coverage mode)",
                          help="Relative to the longer image side, like size in the table"),
        "size_max": Float(default=SIZE_RANGE[1], min=0.01, max=1.0, step=0.01,
                          label="Largest drop size (coverage mode)",
                          help="Relative to the longer image side; sizes are drawn between the smallest and the "
                               "largest, small ones more often"),
        "tolerance": Float(default=0.005, min=0.001, max=0.02, step=0.001, label="Coverage tolerance (coverage mode)",
                           help="How far the coverage reached may be from the target: 0.005 = ±0.5 percentage "
                                "points, 0.01 = ±1"),
        "layout_seed": Int(default=0, min=0, max=2**31 - 1, label="Layout seed (coverage mode)",
                           help="The same number gives the same layout, another number another one"),
    }

    @classmethod
    def unavailable_reason(cls) -> str | None:
        reason = super().unavailable_reason()
        if reason:
            return reason
        import torch

        if not torch.cuda.is_available():
            return ("needs an NVIDIA GPU with CUDA: the model weights of camera_contamination_simulation "
                    "were saved on GPU and do not load without it")
        return None

    def resolve_params(self, overrides=None):
        params = super().resolve_params(overrides)
        if params["size_min"] > params["size_max"]:
            raise ValueError(f"{self.name}: size_min {params['size_min']:g} is larger than "
                             f"size_max {params['size_max']:g}")
        return params

    @classmethod
    def describe(cls, info):
        """E.g. "2 spot(s) -> 3 drop(s): 2 zoom-in, 1 zoom-out; seed 1234; covered 12.3 %", or
        "covered 50.1 % (target 50 %): 9 drops, layout seed 0"."""
        if info.get("mode") == "coverage":
            return (f"covered {100 * info['coverage']:.1f} % (target {100 * info['target']:g} %): "
                    f"{len(info['drops'])} drops, layout seed {info['layout_seed']}")
        drops = [d for spot in info.get("spots", []) for d in spot["drops"]]
        zoom_in = sum(d["case"] == "ZoomIn" for d in drops)
        text = (f"{len(info.get('spots', []))} spot(s) -> {len(drops)} drop(s): {zoom_in} zoom-in, "
                f"{len(drops) - zoom_in} zoom-out; seed {info.get('seed')}")
        return text + (f"; covered {100 * info['coverage']:.1f} %" if "coverage" in info else "")

    def apply(self, image, rng, context, mode, spots, coverage, size_min, size_max, tolerance, layout_seed):
        rgb = to_uint8(image)
        height, width = rgb.shape[:2]
        covered = Coverage(height, width)
        where = f"pixels the drops make up at least {COVER_WEIGHT:g} of (blending weight)"
        if mode == "spots":
            # One seed per image, from rng; recorded, so the script reproduces it with --seed
            seed = int(rng.integers(2**32))
            out, mask, records = render(rgb, spots, seed, coverage=covered)
            context.info.update(seed=seed, spots=records, coverage=covered.fraction, covered_where=where)
        else:
            # One layout per run and image size: planned at the first image of that size, then reused
            layouts = context.shared.setdefault("layouts", {})
            if (height, width) not in layouts:
                if layouts:
                    print(f"raindrop: images of several sizes in this run; {width} x {height} gets its own layout")
                layouts[(height, width)] = plan_layout(height, width, coverage, size_min, size_max, tolerance,
                                                       layout_seed)
            layout = layouts[(height, width)]
            out, mask, records = render_layout(rgb, layout["drops"], coverage=covered)
            if covered.fraction != layout["coverage"]:  # planning and rendering use the same masks
                raise RuntimeError(f"raindrop: rendered coverage {covered.fraction} differs from the planned "
                                   f"{layout['coverage']} (non-deterministic network?)")
            context.info.update(mode="coverage", target=coverage, coverage=covered.fraction, tolerance=tolerance,
                                covered_where=where, size_range=[size_min, size_max], layout_seed=layout_seed,
                                candidates=layout["candidates"], drops=records)
        context.outputs["mask"] = mask_u8(mask) if mask is not None else np.zeros((height, width), np.uint8)
        context.outputs["covered"] = covered.covered.astype(np.uint8) * 255
        return out.astype(np.float32) / 255.0
