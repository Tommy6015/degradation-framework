# 0006: Choice of degradations: fog (global) and raindrops (local) are implemented; opaque soiling optional, no semi-transparent soiling; the rest only as room for extension

- Status: accepted
- Date: 2026-11-24, revised 2026-12-01 (soiling, agreement with the supervisor)
- Related: `degradation_fw/degradations/weather/fog.py`, `degradations/lens/raindrop.py`, `degradations/_template.py`,
  `scripts/contamination_examples.py`; [decisions 0008](0008-fog-lidar-depth-scale.md), [0009](0009-droplet-exact-placement.md),
  [0010](0010-context-one-fog-code.md), [0011](0011-extra-outputs-masks.md); requirements F3, D2; open decisions 1 and 8 in the roadmap

## Context

- **Task sheet:** it lists soiling, raindrops, fog, snow, unfavourable exposure, blur and occlusion, in two groups, local and global.
  Subtask 2 asks to **select representative** local and global degradations and to justify the choice (D2).
- **Agreement with the supervisor:** agreed with the supervisor early on: implement only a few typical degradations, and add more types only if time allows.
- **Time:** about 14 weeks are left until 2027-03-02. Besides the degradations themselves, there are temporal consistency in sequences (F6),
  intensity levels (F4), export with annotations (F8), the plausibility and usability evaluation (E1, E2),
  the analysis of the effect on object detection (E4), and writing the thesis.
  Every additional degradation means another round of intensity levels, sequences and evaluation.
- **Current state:**
  - fog (Clear2Fog) and raindrops (the droplet generator of camera_contamination_simulation) are integrated into the framework and tested;
  - the same third-party repository also has opaque and semi-transparent soiling, which so far only run with `scripts/contamination_examples.py`;
  - the semi-transparent soiling looks poor, and its transparency can only be adjusted within a small range;
  - opaque soiling is easy to add (same model and same approach as the raindrops), but the earlier research found no literature saying that fixed roadside cameras get soiled by opaque dirt such as mud spots,
    so its plausibility and necessity are unsettled.

## Decision

- **Implemented:**
  - **Fog** (global): Clear2Fog, monocular depth + atmospheric scattering model (Koschmieder's law); with LiDAR, the point cloud corrects the depth scale ([0008](0008-fog-lidar-depth-scale.md)).
  - **Raindrops** (local, water drops on the lens): the droplet generator of camera_contamination_simulation. The network only provides the shape,
    we set the position exactly ([0009](0009-droplet-exact-placement.md)); a mask is output ([0011](0011-extra-outputs-masks.md)).
- **Opaque soiling: optional, only after its plausibility is established.** Integrated the same way as the raindrops (table parameter, exact placement, mask).
  The current state of its plausibility and the evidence still needed are in the section "Plausibility of opaque soiling" below.
- **Semi-transparent soiling: not implemented.** It looks poor and its transparency can only be adjusted within a small range; the thesis mentions it as a limitation.
- **Next candidate: rain** (falling rain). Considered only if time allows, not now; the candidate method is `Rain-Generation-Python` on this machine.
- **Not implemented, only room for extension:** snow, unfavourable exposure, blur, occlusion in the scene (e.g. trees or signs blocking the view), and other degradations.
  - Adding one means adding one file under `degradations/` and registering it, following the template `degradations/_template.py`, without changing the core (N1);
  - the interfaces the framework already has apply to them as well: parameter types, global / local (`scope`), source information (`Context`), extra outputs (mask);
  - the thesis explains why they were not implemented and how to add them.
- **Why fog and raindrops:**
  1. **One global, one local:** exactly the two groups the task sheet asks for.
  2. **They act in different places and in different ways:**
     - fog lies between the scene and the camera and depends on distance, so it needs the scene's geometry: depth, LiDAR, the other images of the batch;
     - raindrops sit on the lens, do not depend on the scene and affect only part of the image, so they need a position, a shape and a mask.

     Their demands on the framework's interfaces differ the most, which tests whether the interfaces are general.
  3. **Their intensity can be quantified:** the task sheet asks for degradations of known type and intensity (F4).
     - fog by visibility (metres), a physical quantity;
     - raindrops are positioned within 1 px (0009), and their size and covered area can be measured directly from the mask.
  4. **Both are typical cases that self-monitoring has to detect:** fog lowers the contrast of the whole image and limits how far one can see; raindrops cover and distort part of the image.
  5. **The methods are already in and verified:**
     - fog: pixel-identical to the original;
     - raindrops: pixel-identical to the contamination script.

     The remaining time can go into intensity levels, sequences and evaluation, doing two degradations in depth rather than each of them superficially.

## Plausibility of opaque soiling

- **The doubt:** roadside cameras are usually mounted on poles or gantries 7–8 m high. Mud spots on vehicle cameras come mostly from water and mud thrown up by tyres, which hardly reaches that height;
  and the soiling model was trained on vehicle data, so what it draws are exactly the mud spots of a vehicle camera. "Mud spots" therefore do not hold up.
- **Opaque or nearly opaque things that can occur at that height:**
  - things falling from above: bird droppings (birds often sit on gantries and lamp posts), leaves, blossoms;
  - snow and ice in winter, on the hood or the window of the housing;
  - insects and spider webs, mostly near the illuminator;
  - human: spray paint, stickers, covering.

  Dust and greasy films that build up over years are semi-transparent and cover the whole image; their effect is lower contrast, which is not this kind.
- **If implemented, define it by its effect on the image, not by its cause:** local opaque blockage, i.e. this region carries no information about the scene at all.
  - self-monitoring and tamper detection for surveillance cameras classify by effect anyway (occlusion, defocus, displacement);
  - it is a different detection problem from raindrops, which refract and distort while part of what lies behind stays visible;
  - it matches the task sheet's "occlusion (local)" on the lens.

  The causes listed are the ones above, not mud spots; the colour is not that of mud either (the contamination script can already give each spot its own colour).
- **Current evidence (search on 2026-12-01):** no peer-reviewed literature on the soiling of fixed roadside cameras was found. The closest:
  - **Tamper detection for surveillance cameras:** occlusion, defocus and displacement are the three established kinds, with many papers and surveys, e.g.
    [Unified Camera Tamper Detection Based on Edge and Object Information (Sensors 2015)](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC4481966/),
    [A Survey of Feature Types and Their Contributions for Camera Tampering Detection (arXiv 2310.07886)](https://arxiv.org/abs/2310.07886).
    So "a fixed camera blocked by something opaque" is a degradation class supported by literature, only the causes discussed there are human.
  - **Roadside traffic cameras of the New York State DOT (NYSDOT):** of the about 22,000 images in [arXiv 2510.06440](https://arxiv.org/abs/2510.06440),
    164 (about 0.8 %) are labelled obstructed. The paper says such cases are observed frequently, make the observation unreliable, and are generally not weather related; it does not name the causes.
  - **Vendor material and forums** (not academic): they mention bird droppings, spider webs, insects drawn by the illuminator, dust and pollen; only supporting evidence.
- **First-hand evidence to collect before implementing it:**
  - ask people who operate roadside cameras, e.g. the DLR AIM research intersection in Braunschweig or the operators of the A9 test field: which soiling they actually see, how often they clean, whether they have example images;
  - look for real blocked or soiled frames in the data at hand (TUMTraf, TSBOW, CoInfra). Examples found can also serve the plausibility comparison (E1).

## Options considered

- **All 7 degradations of the task sheet:** each needs a method, integration, intensity levels and evaluation; not feasible in 14 weeks, or each would stay very shallow. Not chosen.
- **Fog only:** no local degradation, so the "local and global" requirement is not met, and the interfaces local degradations need (such as the mask) would not be tested. Not chosen.
- **Semi-transparent soiling as well:** it looks poor and its transparency can only be adjusted within a small range, so it would be hard to argue that it is credible. Not chosen.
- **Other candidate methods on this machine:**
  - **Another fog, `fog_simulation-SFSU_synthetic`** (the code that generated Foggy Cityscapes):
    needs MATLAB and a self-compiled C superpixel library (SLIC); the depth comes from Cityscapes' own stereo disparity maps, so other datasets would need another source of depth.
    Fog is already covered by Clear2Fog. Not chosen.
  - **Rain streaks, `Rain-Generation-Python`:** this is "rain", the next candidate, not now.
  - **Physics-based lens soiling, `physical_lens_soiling`:** mud, water, drops, dust, glare and more; overlaps with camera_contamination_simulation.
    Opaque soiling itself is optional and the repository already vendored is cheaper to integrate, so it is not vendored for now; kept as an alternative method for soiling.

## Consequences

- **Requirement F3 rewritten:** fog and raindrops are required; opaque soiling optional, no semi-transparent soiling; rain the next candidate; the rest optional extensions.
  The two required ones are met (integrated, tested, choice justified).
- **Roadmap:**
  - M5 (global degradations) is cancelled, its number kept; the roughly 2 weeks it frees go to export with annotations, the detection baseline and writing, and the schedule is rearranged;
  - M4 has only the raindrops' exact size left, plus the optional opaque soiling;
  - open decision 1 is settled; new open decision 8: is opaque soiling plausible on roadside cameras.
- **Later work covers only these:** intensity levels (F4), temporal consistency (F6) and both evaluations (E1, E2, E4) cover fog and raindrops, plus opaque soiling if it is done.
- **Cost:** only one global degradation and one or two local ones (with or without opaque soiling). The thesis has to state how far the evaluation's conclusions generalise and where they do not.
