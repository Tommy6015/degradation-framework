# Raindrops `raindrop` (water drops on the lens)

- Code: `degradation_fw/degradations/lens/raindrop.py`; exact placement in `lens/placement.py`.
- Third-party code: the water droplet generator of `third_party/camera_contamination_simulation/`.
- Type: Local.

## Usage

```powershell
# two drops: one row [x, y, size] each
uv run degfw run raindrop -i input -o output -p "spots=[[0.3, 0.4, 0.2], [0.7, 0.6, 0.15]]" --seed 0
```

- **Configuration file:** `- name: raindrop` + `params: {spots: [[0.3, 0.4, 0.2]]}`, run with `degfw apply`.
- **GUI:** Local → Raindrops on the lens. The parameter is a table, one row per drop. GUI usage: [commands.md](../commands.md) section 7.
- **Output:** besides the result and its `.json`, every image gets `<name>_mask.png`: the drop area, 0–255, with soft edges ([decision 0011](../decisions/0011-extra-outputs-masks.md)).
- **Before the first use**, download the weights: `uv run degfw weights --download`.
- **Needs an NVIDIA GPU:** the weights were saved on GPU and do not load without CUDA. `degfw list` and the GUI say so.

## Parameters

| Parameter | Type | Default | Description |
|---|---|---|---|
| `spots` | Table, rows of x, y, size | `[[0.5, 0.5, 0.2]]` | One row per drop. x, y: position of the drop's centroid, 0–1 of the image width / height, **exact**; size: given to the network, relative to the longer image side, between 0 (excluded) and 1, **only approximate** |

The seed is not a parameter of this degradation but of the whole run (`--seed`, Seed in the GUI). Each image's seed is derived from it and the image's relative path ([decision 0003](../decisions/0003-folder-seeds.md)),
and recorded as `info.seed` in the `.json`.

## Method

1. **Shape:** the generator network draws the drop's shape in the centre (a 64×64 probability map), which is scaled to the image size and blurred.
2. **Position:** the shape is moved so that the centroid of its drop pixels lies exactly on (x, y); several pieces move together ([decision 0009](../decisions/0009-droplet-exact-placement.md)).
   If the network draws no drop pixel, it draws again, up to 20 times.
3. **Rendering:** the mask is split into separate drops at the threshold 0.5. Each drop's focal length f_D is compared with the camera's F_C = 380 px:
   f_D > F_C means zoom-in, otherwise zoom-out. Inside each drop's area: refraction, distortion, blur, then blending into the image with the soft mask.
4. **Several drops:** each one is drawn on the result of the previous one. The maximum of all drops' masks is the output mask.

## Record

The step's `info` in each image's `.json`:

| Field | Contents |
|---|---|
| `seed` | This image's seed. The script `contamination_examples.py --droplet … --seed <it>` gives the same image and mask |
| `spots` | One entry per row: `spot` (x, y, size), `centroid_px` (pixel position of the centroid after the move), `shift_px` (the move), `at_network_edge` (the shape touches the border of the network's canvas and may be cut off), `attempts` (network calls), `drops` (the drops this row became: `size_px`, `case` (ZoomIn / ZoomOut), `cut_by_edge` (cut by the image border)) |

The GUI shows one line per image, e.g. "2 spot(s) -> 2 drop(s): 1 zoom-in, 1 zoom-out; seed 1701999459".

## Relation to the script

`scripts/contamination_examples.py --droplet` calls the same code (`render`, `placed_generator_class` in `raindrop.py`).
The same positions, sizes and seed give identical result, mask and placement record; the test `test_same_as_the_script` checks this.
The script can also run opaque and semi-transparent soiling, go back to the original placement with `--droplet-placement network`, and to the original square crop with `--square`; the framework has none of these.

## Known limitations

- **SIZE is not exact:** the actual size is about 0.8 times SIZE × longer side (for 0.1–0.3), and varies by a factor of 2 to 3 between seeds; from 0.4 on drops tend to split.
  The plan is to make the size exact too (pixels, then millimetres), see decision 0009.
- **Parameters tuned for images of about 960 px:** the blur and F_C = 380 px follow the original authors' camera.
  - **At very different resolutions:** the sharpness of drop edges and the zoom-in / zoom-out decision change;
  - **On very small images** (e.g. 32×48): the shape is blurred away, no drop can be drawn, and an error names the drop.
- **Global random generators:** the third-party code draws from the global generators of `random`, `numpy` and `torch`; they are re-seeded with the image's seed before each image.
