# 雨滴 `raindrop`（镜头上的水滴）

- 代码：`degradation_fw/degradations/lens/raindrop.py`，精确放置在 `lens/placement.py`。
- 第三方代码：`third_party/camera_contamination_simulation/` 的水滴生成器。
- 类别：Local（局部）。

## 用法

```powershell
# 两滴水：每滴一行 [x, y, size]
uv run degfw run raindrop -i 输入 -o 输出 -p "spots=[[0.3, 0.4, 0.2], [0.7, 0.6, 0.15]]" --seed 0
```

- **配置文件：** 写成 `- name: raindrop` + `params: {spots: [[0.3, 0.4, 0.2]]}`，用 `degfw apply` 运行。
- **界面：** 选 Local → Raindrops on the lens。参数是一张表，一行是一滴水。界面的用法见 [commands.md](../commands.md) 第 7 节。
- **输出：** 每张图除了结果和 `.json`，还有一张 `<名字>_mask.png`，是水滴区域，0–255，边缘是软的（[决策 0011](../decisions/0011-extra-outputs-masks.md)）。
- **第一次使用前**下载权重：`uv run degfw weights --download`。
- **需要 NVIDIA 显卡：** 权重是在 GPU 上保存的，没有 CUDA 加载不了。`degfw list` 和界面会写明原因。

## 参数

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `spots` | Table，每行 x、y、size | `[[0.5, 0.5, 0.2]]` | 一行一滴水。x、y：水滴质心的位置，图像宽 / 高的 0–1，**精确**；size：送给网络的大小，按图像长边的比例，0 到 1 之间（不含 0），**只是近似** |

种子不是这个退化的参数，是整次运行的参数（`--seed`，界面上的 Seed）。每张图的种子由它和图片的相对路径算出（[决策 0003](../decisions/0003-folder-seeds.md)），
记在 `.json` 的 `info.seed` 里。

## 方法

1. **形状：** 生成网络在正中央画出水滴的形状（64×64 的概率图），放大到图像大小，再做模糊。
2. **位置：** 把形状平移，使水滴像素的质心正好落在 (x, y)；裂成几块时一起平移（[决策 0009](../decisions/0009-droplet-exact-placement.md)）。
   网络一个水滴像素都没画出来时，重新画，最多 20 次。
3. **渲染：** 按 0.5 的阈值把 mask 拆成一个个水滴。每个水滴的焦距 f_D 和相机焦距 F_C = 380 px 比较：
   f_D > F_C 是放大型（ZoomIn），否则是缩小型（ZoomOut）。然后在水滴范围里做折射、变形、模糊，按软边 mask 融合回原图。
4. **多滴：** 每一滴画在前一滴的结果上。所有滴的 mask 取最大值，就是输出的 mask。

## 记录

每张图 `.json` 里这一步的 `info`：

| 字段 | 内容 |
|---|---|
| `seed` | 这张图用的种子。脚本 `contamination_examples.py --droplet … --seed <它>` 能得到同样的图和 mask |
| `spots` | 每一行一项：`spot`（x, y, size）、`centroid_px`（放好后质心的像素位置）、`shift_px`（平移量）、`at_network_edge`（形状碰到网络画布边缘，可能被截掉）、`attempts`（网络调用了几次）、`drops`（这一行最后变成的水滴：`size_px`、`case`（ZoomIn / ZoomOut）、`cut_by_edge`（被图像边缘截断）） |

界面里每张图一行说明，例如 "2 spot(s) -> 2 drop(s): 1 zoom-in, 1 zoom-out; seed 1701999459"。

## 和脚本的关系

`scripts/contamination_examples.py --droplet` 调用的是同一份代码（`raindrop.py` 里的 `render`、`placed_generator_class`）。
同样的位置、大小、种子，结果图、mask 和放置记录都完全相同；有测试 `test_same_as_the_script` 保证。
脚本另外还能跑不透明和半透明污渍，用 `--droplet-placement network` 回到原来的放置方式，用 `--square` 回到原来的正方形裁剪，这些框架里没有。

## 已知的限制

- **SIZE 不精确：** 实际大小约为 SIZE × 长边的 0.8 倍（0.1–0.3 之间），不同种子之间能差 2 到 3 倍；0.4 以上容易裂成几块。
  以后打算让大小也精确（像素，再到毫米），见决策 0009。
- **参数按约 960 像素的图调的：** 模糊程度、F_C = 380 px 都是按原作者的相机定的。
  - **分辨率差别大时：** 水滴边缘的清晰度、放大型还是缩小型的判断都会变；
  - **图太小时：** 比如 32×48，形状会被模糊掉，结果画不出水滴，会报错说明是哪一滴。
- **用全局随机数：** 第三方代码用 `random`、`numpy`、`torch` 的全局随机数，每张图开始前用这张图的种子重设。
