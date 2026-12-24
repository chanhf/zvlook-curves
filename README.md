# ZVLOOK01 滤镜包 · 内置优化V5 · `zve10-look/1` JSON 配方

从 `内置优化V5.bin` 解出的 **18 条滤镜配方 JSON**（`ZVLOOK01` 每条 2156 B）。

## 下载菜单

网页菜单（点击即下载 JSON）：<https://chanhf.github.io/zvlook-curves/>

| # | ID | 名称 | 网格 | 配方 JSON |
|---|----|------|------|-----------|
| 01 | `zv1m2-fl` | FL | — | [下载 JSON](looks/01-zv1m2-fl.json) |
| 02 | `sony-fl2w` | FL2 | 有 | [下载 JSON](looks/02-sony-fl2w.json) |
| 03 | `sony-fl3w` | FL3 | 有 | [下载 JSON](looks/03-sony-fl3w.json) |
| 04 | `zv1m2-in` | IN | — | [下载 JSON](looks/04-zv1m2-in.json) |
| 05 | `zv1m2-pt` | PT | 有 | [下载 JSON](looks/05-zv1m2-pt.json) |
| 06 | `fuji-provia` | 富士 Pro（标准） | 有 | [下载 JSON](looks/06-fuji-provia.json) |
| 07 | `fuji-cc` | 富士 CC | 有 | [下载 JSON](looks/07-fuji-cc.json) |
| 08 | `fuji-nc` | 富士 NC | 有 | [下载 JSON](looks/08-fuji-nc.json) |
| 09 | `fuji-reala` | 富士 RA | 有 | [下载 JSON](looks/09-fuji-reala.json) |
| 10 | `fuji-nn` | 富士 NN | 有 | [下载 JSON](looks/10-fuji-nn.json) |
| 11 | `fuji-acros` | 富士 AC（黑白） | — | [下载 JSON](looks/11-fuji-acros.json) |
| 12 | `ricoh-gr-pos` | GR 正片 | 有 | [下载 JSON](looks/12-ricoh-gr-pos.json) |
| 13 | `ricoh-gr-neg` | GR 负片 | 有 | [下载 JSON](looks/13-ricoh-gr-neg.json) |
| 14 | `leica-m9-standard` | 徕卡 M9 | 有 | [下载 JSON](looks/14-leica-m9-standard.json) |
| 15 | `kodak-portra-400` | 柯达 Portra400 | 有 | [下载 JSON](looks/15-kodak-portra-400.json) |
| 16 | `kodak-gold-200` | 柯达 Gold200 | 有 | [下载 JSON](looks/16-kodak-gold-200.json) |
| 17 | `kodak-2383` | 柯达 2383 | 有 | [下载 JSON](looks/17-kodak-2383.json) |
| 18 | `cinestill-800t` | CineStill 800T | 有 | [下载 JSON](looks/18-cinestill-800t.json) |

## 给机内模组用

每个 `.json` 就是一份 `zve10-look/1` 配方（即 `.zvelook`），可被机内模组打包器直接识别：

- **LookPicker 打包器**：`python a7c_pack_lut_bundle.py pack --output F:\ZVC\my.bin looks/06-fuji-provia.json`（1–18 个文件可拼成一包 `.bin`，放 SD 卡 `/ZVC/`）
- **a7c_custom_lut 打包器**：`pack_bundle.py` 按扩展名判断，需把 `.json` 改名为 `.zvelook` 再用：`python tools/pack_bundle.py my.zvelook -o a7c_looks.bin`

两种打包器都能对每份 JSON 做全量校验（值域、单调性、网格保留位、CRC）；把本包 18 条按原顺序重打包，得到的 `.bin` 与原 `内置优化V5.bin` **逐字节一致**（38832 B，CRC32 `0x5c6715ff`）。

## JSON 字段

| 字段 | 说明 |
|------|------|
| `schema` | 固定 `zve10-look/1` |
| `id` / `name` / `revision` | 标识、显示名、版本（来自原包） |
| `matrix` | 3×3 色彩矩阵，Q10 定点，单位阵 = 1024 |
| `coef` | 8 个色度系数，前 4 项有符号 (-256..255)，后 4 项无符号 (0..255，中性 128) |
| `gamma96` | 96 点 10-bit 色调曲线纵坐标 0..1023，单调不减（横轴为 FL_SEG 13-bit 0..8191 分段） |
| `grid_enabled` | 是否启用 5×9×9 残差网格 |
| `grid_1620` | 405 个打包 signed-7 三元组（`a7c_custom_lut` 字段名；保留位全 0） |
| `grid405` | 同上的同义字段（LookPicker `a7c_pack_lut_bundle.py` 字段名，两套工具通用） |
| `defaults` | 默认微调：contrast/highlights/shadows/fade/saturation/strength10 |
| `payload_sha256` | 规范化载荷的 SHA-256 指纹 |

## 来源与校验

| 项 | 值 |
|----|----|
| 源文件 | `内置优化V5.bin` (38832 B) |
| SHA-256 | `e0cc7586636af37f52b8c33f9e3fb6cf8b8046d4bdcee0f8570a582895960e31` |
| 头部 | `ZVLOOK01` v1，count=18，entry_size=2156 |
| 整包 CRC32 | `0x5c6715ff`（通过） |
| 条目 CRC32 | 18/18 通过，gamma96 全部 ≤1023 且单调 |
| 复现脚本 | [tools/extract_curves.py](tools/extract_curves.py) |
