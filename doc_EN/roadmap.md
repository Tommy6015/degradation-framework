# Roadmap

**Thesis**: *Development and Evaluation of a Modular Framework for Generating Degraded Camera Data for Stationary Infrastructure Cameras*
(issued 2026-09-02, **submission 2027-03-02**).

**Purpose**: generate camera data with degradations of known type and intensity, reproducibly, for developing and evaluating camera self-monitoring methods.
The requirements derived from the task sheet are in [requirements.md](requirements.md) (IDs F / N / E / D); every milestone below refers to these IDs.

The module structure inside this repository is in [architecture.md](architecture.md), key decisions in [decisions/](decisions/README.md), weekly progress in [status/](status/).

## Overall architecture of the thesis project

```mermaid
%%{init: {"htmlLabels": false, "flowchart": {"htmlLabels": false, "wrappingWidth": 400}}}%%
flowchart TB
    subgraph S1["① Data sources"]
        folder[("Image folder")]
        tum[("TUMTraf A9<br/>(example)")]
        other[("Other<br/>datasets")]
        dsa["Dataset<br/>adapters"]
    end

    subgraph S2["② Degradation generation: degradation-framework"]
        cfg["Config"]
        core["Unified interface<br/>and pipeline"]
        prev["Preview"]
        fog["Fog"]
        rain["Raindrops"]
        soil["Opaque<br/>soiling<br/>(optional)"]
        more["Other<br/>degradations<br/>(extensible)"]
    end

    subgraph S3["③ Degraded dataset"]
        img["Degraded images<br/>/ sequences"]
        ann["Original<br/>annotations"]
        meta["Degradation<br/>metadata"]
        mask["Masks<br/>(local)"]
    end

    subgraph S4["④ Evaluation"]
        plaus["Plausibility ·<br/>usability"]
        det["Effect on object<br/>detection"]
        fw["Framework<br/>evaluation"]
    end

    subgraph S5["⑤ Use of the data"]
        sm["Camera self-<br/>monitoring"]
    end

    folder -.-> dsa
    tum -.-> dsa
    other -.-> dsa

    core --> fog
    core --> rain
    core -.-> soil
    core -.-> more

    S1 -.->|"read"| S2
    S2 -.->|"batch generation"| S3
    S3 -.->|"evaluate"| S4
    S3 -.->|"development / test data"| S5

    classDef done fill:#E8F5E9,stroke:#43A047,color:#12361A
    classDef wip fill:#FFF3E0,stroke:#FB8C00,color:#4A2B00,stroke-dasharray:5 3
    classDef planned fill:#F5F5F5,stroke:#9E9E9E,color:#424242,stroke-dasharray:5 3
    classDef data fill:#E3F2FD,stroke:#1E88E5,color:#0D2A4A
    classDef ext fill:#FFFFFF,stroke:#616161,color:#212121,stroke-dasharray:2 2
    class core,fog,rain done
    class cfg,prev,img,meta,mask wip
    class soil,ann,plaus,det,fw,dsa,other planned
    class tum,folder data
    class sm,more ext
```

Legend: green solid box = done; orange dashed box = in progress or partly done; grey dashed box = planned; blue = external data;
white dotted box = outside the thesis: users of the data, degradations left as room for extension. Solid arrow = working; dashed arrow = planned.

| Part | Description | Requirements | Status |
|---|---|---|---|
| Dataset adapters | Connect different datasets' organisation (images, sequences) and annotation formats to the framework's common representation, and write them back in the original format on export; the framework is not tied to any one dataset, adding a dataset means adding one adapter | F1, F2, F8, N1 | Planned (M6) |
| Image folder | Plain images without annotations; can be processed today | F1 | ✅ |
| TUMTraf A9 | Roadside infrastructure camera dataset; the first adapter, as an example | F1 | Point clouds and calibration can be read, used by the fog to correct the depth (`degfw fog --lidar`); adapter for images, sequences, annotations planned (M6) |
| Other datasets | Adapters added as needed | F1 | — |
| Config | Dataset / subset, degradation types, intensity levels and seed are all written in a configuration file | F2, F4, F10 | Degradations, parameters, seed ✅; subset, intensity ❌ |
| Unified interface and pipeline | Parameter checks, per-image seeds, batch processing, metadata | F5, F9, N1 | Done (M0, M2) |
| Preview | See the effect before generating a whole dataset | F7 | New GUI (English): folders, global / local, parameters, preview, generation; fog and raindrops both usable, the raindrop preview shows the mask; comparing intensities to do (M7) |
| Fog | Clear2Fog: monocular depth + atmospheric scattering model; with LiDAR, the point clouds correct the depth scale | F3 | Done (M1); LiDAR correction 11-24 ([decision 0008](decisions/0008-fog-lidar-depth-scale.md)) |
| Raindrops | Water drops on the lens: the network only provides the shape, the position is set exactly; masks are output | F3, F8 | Integrated (2026-11-25, [decisions 0009](decisions/0009-droplet-exact-placement.md), [0011](decisions/0011-extra-outputs-masks.md)); exact size to do (M4) |
| Opaque soiling (optional) | Local opaque blockage on the lens (e.g. bird droppings, leaves, lumps of snow), from the same third-party repository as the raindrops; no semi-transparent soiling | F3 | Only in the script; plausibility on roadside cameras still open, integrated if time allows once settled ([decision 0006](decisions/0006-degradation-selection.md), open decision 8) |
| Other degradations (extensible) | Rain (next candidate), snow, poor exposure, blur, occlusion in the scene, ...; add one file following the template and register it | F3, N1 | Only room for extension, not implemented in the thesis ([decision 0006](decisions/0006-degradation-selection.md)) |
| Degraded images / sequences | The degraded output data; sequences must be temporally consistent | F6, F8 | Images ✅; sequences ❌ |
| Original annotations | Exported together with the degraded images | F8 | Planned (M6) |
| Degradation metadata | Type, intensity, parameters and seed of every image | F8, F9 | Parameters and seed ✅; intensity ❌ |
| Masks | The area affected by a local degradation | F8 | Raindrops output masks ([decision 0011](decisions/0011-extra-outputs-masks.md)); format for the dataset export to be decided (M6) |
| Plausibility, usability | Are the generated degradations credible, can they be used for self-monitoring | E1, E2 | Planned (M8) |
| Effect on object detection | How one object detection method performs under different degradations and intensities | E4 | Planned (M9) |
| Framework evaluation | Check against the requirements one by one | E3 | Planned (M10) |
| Camera self-monitoring methods | Users of the generated data, outside the scope of the thesis | — | — |

## Milestones

| | Milestone | Contents | Requirements | Status |
|---|---|---|---|---|
| M0 | Framework skeleton | `core/` (base class, parameters, registry, pipeline, I/O), command line, generic tests, initial Gradio version | N1, F5 | ✅ 2026-11-12 |
| M1 | Fog | Clear2Fog adapter and `degfw fog`; float32 pixel-identical to the original, `--fp16` about 20x faster | F3 | ✅ 2026-11-19 |
| M2 | Engineering structure | Third-party conventions, `degfw run` / `degfw weights`, split tests and regression tests; fixes for EXIF orientation, folder seeds, name collisions | N1, N2, F9 | ✅ 2026-11-19 |
| M3 | Interface extension | Degradations can output masks (✅ 2026-11-25, [decision 0011](decisions/0011-extra-outputs-masks.md)), several versions per image, get source and batch information (✅ 2026-11-25, [decision 0010](decisions/0010-context-one-fog-code.md)), stay consistent within a sequence, have intensity levels (a level table for each degradation, formerly in M5); the two output paths unified (the fog code is unified and gives the same results; the output formats still differ) | F4, F6, F8 | ⏳ In progress |
| M4 | Local degradations | Raindrops integrated (with masks), exact size; opaque soiling optional ([decision 0006](decisions/0006-degradation-selection.md)) | F3, F8 | ⏳ In progress: raindrops ✅ 2026-11-25 (with masks, usable in the GUI); exact size to do |
| M5 | Global degradations (cancelled) | Cancelled by [decision 0006](decisions/0006-degradation-selection.md): snow, poor exposure, blur and others only as room for extension; the intensity level table for each degradation moves to M3 | F3 | Cancelled (2026-11-24) |
| M6 | Dataset interface | Dataset adapter interface (common representation of images, sequences, annotations; annotations exported in their original format); first adapter TUMTraf A9 as an example; subset selection; export of degraded datasets with annotations | F1, F2, F8, F10, N1 | Planned |
| M7 | Preview | Update the Gradio UI: choose images, degradations, intensities; side-by-side preview | F7 | ⏳ In progress: new GUI usable, with fog and raindrops (2026-11-25); comparing intensities to do |
| M8 | Plausibility and usability evaluation | Comparison with real degraded data; checks of intensity levels and labels | E1, E2 | Planned |
| M9 | Effect on object detection | One object detection method evaluated on clean data and on each degradation and intensity | E4 | Planned |
| M10 | Framework evaluation and final thesis | Check against the requirements one by one; finalise the thesis | E3 | Planned |

The research and justification (D1, D2) are written into the thesis alongside the development from now on; the reasons for the selected degradations are in [decision 0006](decisions/0006-degradation-selection.md).

## Schedule (proposal, adjusted to actual progress)

| Period | Milestones | Notes |
|---|---|---|
| 11-23 – 12-06 (2 weeks) | Finish M3 interface extension: sequence consistency, intensity levels, the fog's atmospheric light; M4 raindrops' exact size | Source information and masks are done (decisions 0010, 0011); TUMTraf annotations, calibration and point clouds can already be read (decision 0008) |
| 12-07 – 12-20 (2 weeks) | M6 dataset interface: export with annotations, subset selection; M7 preview comparing intensities; object detection baseline (preparing M9) | First check whether the TUMTraf annotations contain 2D boxes |
| 12-21 – 01-03 (2 weeks) | Writing: research (D1), choice of degradations and architecture (D2); opaque soiling (optional, plausibility first) if time allows | Includes holidays |
| 01-04 – 01-31 (4 weeks) | M8 plausibility and usability evaluation, M9 effect on object detection | Both can run in parallel; the evaluation methods are decided in December (open decisions 6, 7) |
| 02-01 – 03-02 (4 weeks) | M10 framework evaluation, final thesis | Includes buffer |

Rearranged on 2026-11-25 after decision 0006: M5 is cancelled, and the 2 weeks it frees go to export with annotations, the detection baseline and writing.

## Open decisions

1. ✅ **Which degradations, which method for each, and why** (D2, F3): settled, see [decision 0006](decisions/0006-degradation-selection.md).
   Fog and raindrops are implemented; opaque soiling optional, no semi-transparent soiling; rain the next candidate, not now; the rest only as room for extension. Why the other candidate methods on this machine are not used is written there too.
2. **How to extend the interface** (M3: several versions per image, sequence consistency, intensity levels, unified output path) → decision 0007.
   Mask output is settled: [decision 0011](decisions/0011-extra-outputs-masks.md).
   Source and batch information is settled: [decision 0010](decisions/0010-context-one-fog-code.md).
3. **The fog's atmospheric light for images without sky** (M3, F6, F9): currently, images without sky use the average over the images of the same batch that have sky
   (the same in `degfw fog` and `degfw run fog`, [decision 0010](decisions/0010-context-one-fog-code.md)). Roadside cameras often see no sky, so the result depends on which other images are in the batch, and may jump from frame to frame within a sequence.
   Candidate approaches: make the atmospheric light a parameter that can be set directly (a given value or "auto"); estimate it once per camera or per sequence and share it;
   make the sky distance threshold (currently 1000 m) adjustable. Details of the method: [degradations/fog.md](degradations/fog.md).
4. **Dataset interface** (M6): common representation of images, sequences and annotations; copy annotations unchanged, or read them through the adapter and write them back;
   how to handle annotations of objects hidden by lens contamination; which subsets and cameras of the example dataset TUMTraf A9 to use.
5. **Intensity levels**: how many levels, which parameters each level maps to, and on what basis (F4).
   For the fog's visibility to be trustworthy, the depth scale must be right: with Depth Pro alone, the depth on roadside cameras is about 8 times too small ([decision 0008](decisions/0008-fog-lidar-depth-scale.md)).
   Datasets with LiDAR use `--lidar`; what to do without LiDAR (e.g. a scale from the camera calibration and the ground plane) is decided here as well.
6. **How to evaluate plausibility and usability**: which real data to compare with, which metrics (E1, E2).
   TSBOW and CoInfra in the local GitHub folder contain real adverse-weather data and are candidates for the comparison.
7. **Which object detection method and metrics** (E4).
8. **Is opaque soiling plausible on roadside cameras** (F3, D2): cameras 7–8 m high are hardly reached by mud thrown up by tyres; possible causes are bird droppings, leaves, snow and ice, insects and spider webs, human covering, but no dedicated literature was found ([decision 0006](decisions/0006-degradation-selection.md)).
   Before implementing it, collect first-hand evidence: ask operators of roadside cameras (e.g. the DLR AIM research intersection in Braunschweig, the A9 test field) which soiling they actually see; look for real examples in TUMTraf, TSBOW, CoInfra.

## Optional engineering improvements

- **CI**: the quick tests need no GPU and no third-party dependencies, so they can run on GitHub Actions with only the core dependencies.
- **Split `weather/fog.py`**: about 490 lines now; when more is added, split it into a sub-package (model wrapper / registered degradation / command line).
- **Versions in the metadata**: add the code's git commit and the weight versions to each image's metadata, so reproducing a result needs no separate check (F9).
