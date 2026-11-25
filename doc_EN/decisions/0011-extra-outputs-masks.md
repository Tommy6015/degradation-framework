# 0011: Degradations can output extra images (e.g. a mask), saved next to the result as `<name>_mask.png`

- Status: accepted
- Date: 2026-11-25
- Related: `degradation_fw/core/context.py` (`Context.outputs`), `core/pipeline.py` (`run`, `run_file`), `core/io.py` (`save_extra`),
  `degradations/lens/raindrop.py`; tests `tests/test_core.py`, `tests/degradations/test_raindrop.py`;
  [decision 0010](0010-context-one-fog-code.md); open decision 2 in the roadmap

## Context

- **The task sheet asks for masks (F8):** local degradations must export the area they affect. Analysing the effect on object detection, and labels for self-monitoring methods, both need them.
- **The interface returned only one image:** a degradation's `apply` returns the result, so the mask that the droplet generator computes had nowhere to go.
  The contamination script has always saved it as `droplet_mask.png`; the framework had nothing like it.

## Decision

- **A degradation puts extra images into `context.outputs`,** by name, e.g. `context.outputs["mask"] = mask`.
  H×W (grey) or H×W×3; uint8 is saved as it is, floats in 0–1 are scaled to 0–255. The return value of `apply` stays the result image.
- **The framework saves them:**
  - `run_file` writes each as `<result name>_<name>.png` in the result's folder, e.g. `a_mask.png` next to `a.png`;
  - the file names go into the step's `outputs` in the `.json`, e.g. `{"mask": "a_mask.png"}`;
  - degradations without extra outputs need no change.
- **Name clashes:** if several chained steps use the same name, the later ones get the step's number appended, e.g. `mask`, `mask_3`.
- **Returned only when asked:** `Pipeline.run(image)` returns only the result and the metadata by default; given `outputs={}`, it fills in the extra images. That is how the GUI's preview gets the mask.
- **The raindrop's mask:** the soft drop area drawn by the network, maximum over all drops, 0–255. Converted as the contamination script has always done it (scaled, not rounded),
  so it is pixel-identical to the script's `droplet_mask.png`.

## Options considered

- **`apply` returns (result, mask):** every degradation's return value would change, also of those without a mask; and chaining would need a rule for passing masks on. Rejected.
- **The degradation saves the file itself:** it does not know where the output goes or what it is called, and the GUI's preview could not get it. Rejected.
- **Masks in a separate `masks/` folder with the same subfolder structure:** a result and its mask would be far apart, which is awkward to look at;
  and an input subfolder that happens to be called `masks` would clash. Rejected; the final layout is decided with the dataset export in M6, following the dataset's format.
- **The mask in the `.json` (e.g. run-length encoded):** the `.json` would get large and could not be looked at with an image viewer. Rejected.

## Consequences

- **The raindrop has masks:** every image gets `<name>_mask.png`, pixel-identical to the script's `droplet_mask.png` (`test_same_as_the_script`).
- **The fog is not affected:** it has no extra outputs; its output files are as before.
- **Possible clash with input names:** if the input folder already holds an image called `a_mask.png`, its result has the same name as the mask of `a.png`,
  and the later write wins. Not handled for now, only documented here; to be solved with the dataset export (M6).
- **Not done yet:** several versions per image, sequence consistency, intensity levels remain part of decision 0007.
