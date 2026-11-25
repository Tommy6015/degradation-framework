"""Raindrops on the lens: the water droplet generator of camera_contamination_simulation
(third_party/camera_contamination_simulation), with every drop placed exactly where it
is asked for (decision 0009): the network only draws the shape.

Use it like any other degradation (param spots: one row X, Y, SIZE per drop):
    uv run degfw run raindrop -i INPUT -o OUTPUT -p "spots=[[0.3, 0.4, 0.2], [0.7, 0.6, 0.15]]"
or in a pipeline config, or in the GUI (Local). Every result also gets its mask,
<name>_mask.png: the soft drop area, 0..255 (decision 0011).

  X, Y  where the drop's centroid lies, 0..1 of the image width / height (exact)
  SIZE  given to the network, relative to the longer image side; only roughly the drop's
        size (measured: about 0.8x of it for 0.1-0.3, varying 2-3x between seeds; from
        about 0.4 on a spot splits into several drops)

scripts/contamination_examples.py --droplet runs the same code (render(),
placed_generator_class()), so the same spots and seed give the same image and mask
there: the seed of every image is recorded in its .json (info.seed).

Randomness: the network and the rendering use the global random generators of random,
numpy and torch. They are seeded once per image, before its spots, with a seed drawn
from the degradation's rng.
Needs an NVIDIA GPU: the model weights were saved on GPU and only load with CUDA.
"""

from __future__ import annotations

import random

import numpy as np

from degradation_fw.core.base import Degradation
from degradation_fw.core.io import to_uint8
from degradation_fw.core.params import Table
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


def render(rgb_u8: np.ndarray, spots, seed: int, gen=None) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Drops at every spot [x, y, size], each on the result of the previous one, after
    seeding with `seed`. gen: a DropletGenerator; default generator() (exact placement);
    the script passes the original one for --droplet-placement network.
    Returns (image uint8 RGB, merged mask in 0..1: maximum over the spots, one record per
    spot: the spot, its placement (exact placement only) and the drops it became)."""
    gen = generator() if gen is None else gen
    set_seed(seed)
    img, merged, records = rgb_u8, None, []
    for x, y, size in spots:
        img, mask = gen.simulate_droplet(f_C=F_C, raw_img=img, x=x, y=y, size=size, **RENDER)
        merged = as_unit(mask) if merged is None else np.maximum(merged, as_unit(mask))
        placed = getattr(gen, "last_placement", None)  # only the exact-placement generator has one
        record = dict(placed) if placed is not None else {"spot": [x, y, size]}
        record["drops"] = [{"size_px": int(d["size_px"]), "case": d["case"], "cut_by_edge": bool(d["cut"])}
                           for d in gen.last_droplets]
        records.append(record)
    return img, merged, records


@register
class Raindrop(Degradation):
    name = "raindrop"
    label = "Raindrops on the lens"
    description = ("Water drops on the lens (camera_contamination_simulation): a network draws each drop's shape, "
                   "placed exactly at x, y; size is relative to the longer image side and only approximate.")
    scope = "local"
    requires_modules = MODULES
    requires_weights = WEIGHTS
    params = {
        "spots": Table(default=((0.5, 0.5, 0.2),), columns=("x", "y", "size"),
                       min=(0.0, 0.0, 0.0), max=(1.0, 1.0, 1.0), open_min=(False, False, True),
                       label="Drops (one row each)",
                       help="x, y: position of the drop's centre, 0..1 of the image width / height; "
                            "size: relative to the longer side, about 0.1-0.3 (larger ones split up)"),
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

    @classmethod
    def describe(cls, info):
        """E.g. "2 spot(s) -> 3 drop(s): 2 zoom-in, 1 zoom-out; seed 1234"."""
        drops = [d for spot in info.get("spots", []) for d in spot["drops"]]
        zoom_in = sum(d["case"] == "ZoomIn" for d in drops)
        return (f"{len(info.get('spots', []))} spot(s) -> {len(drops)} drop(s): {zoom_in} zoom-in, "
                f"{len(drops) - zoom_in} zoom-out; seed {info.get('seed')}")

    def apply(self, image, rng, context, spots):
        # One seed per image, from rng; recorded, so the script reproduces it with --seed
        seed = int(rng.integers(2**32))
        out, mask, records = render(to_uint8(image), spots, seed)
        context.outputs["mask"] = mask_u8(mask)
        context.info.update(seed=seed, spots=records)
        return out.astype(np.float32) / 255.0
