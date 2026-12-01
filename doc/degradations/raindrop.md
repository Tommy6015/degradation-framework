# 雨滴 `raindrop`（镜头上的水滴）

- 代码：`degradation_fw/degradations/lens/raindrop.py`，精确放置在 `lens/placement.py`。
- 第三方代码：`third_party/camera_contamination_simulation/` 的水滴生成器。
- 类别：Local（局部）。

## 用法

两种模式（参数 `mode`）：

```powershell
# spots（默认）：逐滴指定，每滴一行 [x, y, size]
uv run degfw run raindrop -i 输入 -o 输出 -p "spots=[[0.3, 0.4, 0.2], [0.7, 0.6, 0.15]]" --seed 0

# coverage：只给强度（覆盖率），自动随机生成一批雨滴，输入文件夹里的所有图共用同一个布局
uv run degfw run raindrop -i 输入 -o 输出 -p mode=coverage coverage=0.3
```

- **配置文件：** 写成 `- name: raindrop` + `params: {spots: [[0.3, 0.4, 0.2]]}`，用 `degfw apply` 运行。
- **界面：** 选 Local → Raindrops on the lens。参数是一张表，一行是一滴水。界面的用法见 [commands.md](../commands.md) 第 7 节。
- **输出：** 每张图除了结果和 `.json`，还有两张图（[决策 0011](../decisions/0011-extra-outputs-masks.md)）：
  - `<名字>_mask.png`：水滴区域，0–255，边缘是软的；
  - `<名字>_covered.png`：被覆盖的区域，被覆盖 255、其他 0（定义见下面"覆盖率"一节，[决策 0012](../decisions/0012-raindrop-coverage.md)）。
- **第一次使用前**下载权重：`uv run degfw weights --download`。
- **需要 NVIDIA 显卡：** 权重是在 GPU 上保存的，没有 CUDA 加载不了。`degfw list` 和界面会写明原因。

## 参数

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `mode` | Choice：`spots` / `coverage` | `spots` | `spots`：按下面的表逐滴画；`coverage`：按覆盖率自动生成，表不用 |
| `spots` | Table，每行 x、y、size | `[[0.5, 0.5, 0.2]]` | spots 模式。一行一滴水。x、y：水滴质心的位置，图像宽 / 高的 0–1，**精确**；size：送给网络的大小，按图像长边的比例，0 到 1 之间（不含 0），**只是近似** |
| `coverage` | Float，0.01–0.95 | 0.2 | coverage 模式。画面被雨滴覆盖的比例 |
| `size_min`、`size_max` | Float，0.01–1 | 0.05、0.2 | coverage 模式。雨滴大小的范围，和 size 一样按长边的比例；`size_min` 不能大于 `size_max` |
| `tolerance` | Float，0.001–0.02 | 0.005 | coverage 模式。实际覆盖率和目标最多差多少：0.005 = ±0.5 个百分点，0.01 = ±1 |
| `layout_seed` | Int | 0 | coverage 模式。同一个数得到同一个布局，换一个数换一个布局 |

spots 模式的种子不是这个退化的参数，是整次运行的参数（`--seed`，界面上的 Seed）。每张图的种子由它和图片的相对路径算出（[决策 0003](../decisions/0003-folder-seeds.md)），
记在 `.json` 的 `info.seed` 里。coverage 模式不用它，布局只由上面的参数和图像尺寸决定。

## 方法

1. **形状：** 生成网络在正中央画出水滴的形状（64×64 的概率图），放大到图像大小，再做模糊。
2. **位置：** 把形状平移，使水滴像素的质心正好落在 (x, y)；裂成几块时一起平移（[决策 0009](../decisions/0009-droplet-exact-placement.md)）。
   网络一个水滴像素都没画出来时，重新画，最多 20 次。
3. **渲染：** 按 0.5 的阈值把 mask 拆成一个个水滴。每个水滴的焦距 f_D 和相机焦距 F_C = 380 px 比较：
   f_D > F_C 是放大型（ZoomIn），否则是缩小型（ZoomOut）。然后在水滴范围里做折射、变形、模糊，按软边 mask 融合回原图。
4. **多滴：** 每一滴画在前一滴的结果上。所有滴的 mask 取最大值，就是输出的 mask。

## 覆盖率

[决策 0012](../decisions/0012-raindrop-coverage.md)。

- **怎么算：** 雨滴在一个像素里占的比例 ≥ 0.1 的像素算被覆盖，覆盖率是这些像素占整幅图的比例。
  - 每滴按混合权重 w 融合进去（结果 = w × 雨滴内容 + (1 − w) × 原图），w 是这滴的 mask 再模糊一次、拉伸到最大为 1，和渲染时用的完全一样；
  - n 滴之后，雨滴在一个像素里占 1 − ∏(1 − wᵢ)；
  - 包括雨滴本体和看得见的软边，不包括看不出来的拖尾；和画面内容无关，所以一段视频的每一帧都一样。
- **按覆盖率生成（coverage 模式）：**
  1. 从 `layout_seed` 依次抽候选雨滴：位置在整幅图上均匀随机，大小在 `[size_min, size_max]` 里按对数均匀分布（小雨滴更多），每滴带一个自己的种子。
  2. 只算 mask：加上这滴超过"目标 + 容差"就放弃，之后只抽比它小的；没超过就留下。
  3. 到达"目标 − 容差"以上就停。渲染时每滴按自己的种子重画，mask 和规划时逐像素相同。
- **同一批图共用一个布局：** 一次运行里，同尺寸的图只规划一次，之后都用它。再跑一次、换一批图、在界面里预览，都是同一个布局。
  尺寸不同的图各自一个布局，终端会提示。
- **spots 模式也量覆盖率：** 记在 `.json` 里，也存 `_covered.png`，两种模式用同一把尺子。

## 记录

每张图 `.json` 里这一步的 `info`：

| 字段 | 内容 |
|---|---|
| `seed` | 这张图用的种子。脚本 `contamination_examples.py --droplet … --seed <它>` 能得到同样的图和 mask |
| `spots` | 每一行一项：`spot`（x, y, size）、`centroid_px`（放好后质心的像素位置）、`shift_px`（平移量）、`at_network_edge`（形状碰到网络画布边缘，可能被截掉）、`attempts`（网络调用了几次）、`drops`（这一行最后变成的水滴：`size_px`、`case`（ZoomIn / ZoomOut）、`cut_by_edge`（被图像边缘截断）） |

spots 模式另外有 `coverage`（覆盖率）和 `covered_where`（覆盖的定义）。

coverage 模式的 `info`：

| 字段 | 内容 |
|---|---|
| `mode`、`target`、`tolerance`、`size_range`、`layout_seed` | 这次的设置 |
| `coverage`、`covered_where` | 实际覆盖率（和 `_covered.png` 量出的完全相同）、覆盖的定义 |
| `candidates` | 规划时试了几个候选雨滴 |
| `drops` | 每滴一项：`spot`（x, y, size）、`seed`（这滴的种子），以及和 spots 模式一样的 `centroid_px`、`shift_px`、`at_network_edge`、`attempts`、`drops` |

界面里每张图一行说明，例如 "2 spot(s) -> 2 drop(s): 1 zoom-in, 1 zoom-out; seed 1701999459; covered 29.8 %"，
或 "covered 30.1 % (target 30 %): 6 drops, layout seed 0"。

## 和脚本的关系

`scripts/contamination_examples.py --droplet` 调用的是同一份代码（`raindrop.py` 里的 `render`、`placed_generator_class`）。
同样的位置、大小、种子，结果图、mask 和放置记录都完全相同；有测试 `test_same_as_the_script` 保证。
脚本另外还能跑不透明和半透明污渍，用 `--droplet-placement network` 回到原来的放置方式，用 `--square` 回到原来的正方形裁剪，这些框架里没有。

## 已知的限制

- **SIZE 不精确：** 实际大小约为 SIZE × 长边的 0.8 倍（0.1–0.3 之间），不同种子之间能差 2 到 3 倍；0.4 以上容易裂成几块。
  以后打算让大小也精确（像素，再到毫米），见决策 0009。覆盖率不受影响：它是直接从 mask 量出来的。
- **coverage 模式下雨滴不多：** 软边很宽，默认大小范围下 50% 只要 7–9 滴，80% 约 17 滴。想要多而小的雨滴，把 `size_max` 调小。
  雨滴允许重叠，覆盖率高时画面会很模糊。
- **coverage 模式的耗时（1920×1200）：** 规划每次运行一次，0.3–4 秒；每张图渲染 0.5 秒（5%）到 4.6 秒（80%）。
- **coverage 模式达不到时报错：** 2000 个候选都试完还达不到"目标 ± 容差"，或者网络连续 50 个候选都画不出雨滴（图太小），会报错说明原因。
- **spots 模式下每张图的形状不同：** 每张图的种子不同，同样的位置在不同的图上形状不同。序列要一致时，用 coverage 模式。
- **参数按约 960 像素的图调的：** 模糊程度、F_C = 380 px 都是按原作者的相机定的。
  - **分辨率差别大时：** 水滴边缘的清晰度、放大型还是缩小型的判断都会变；
  - **图太小时：** 比如 32×48，形状会被模糊掉，结果画不出水滴，会报错说明是哪一滴。
- **用全局随机数：** 第三方代码用 `random`、`numpy`、`torch` 的全局随机数，每张图开始前用这张图的种子重设。
