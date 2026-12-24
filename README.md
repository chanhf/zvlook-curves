# ZVLOOK01 滤镜曲线包 · 内置优化V5

从 `内置优化V5.bin` 解出的 **18 条滤镜曲线**（`ZVLOOK01` 格式，每条 2156 B）。

## 下载菜单

网页菜单（点击即下载）：<https://chanhf.github.io/zvlook-curves/>

| # | ID | 名称 | 网格 | 曲线 CSV | 完整配方 JSON |
|---|----|------|------|----------|---------------|
| 01 | `zv1m2-fl` | FL | — | [CSV](curves/01-zv1m2-fl.csv) | [JSON](curves/01-zv1m2-fl.json) |
| 02 | `sony-fl2w` | FL2 | 有 | [CSV](curves/02-sony-fl2w.csv) | [JSON](curves/02-sony-fl2w.json) |
| 03 | `sony-fl3w` | FL3 | 有 | [CSV](curves/03-sony-fl3w.csv) | [JSON](curves/03-sony-fl3w.json) |
| 04 | `zv1m2-in` | IN | — | [CSV](curves/04-zv1m2-in.csv) | [JSON](curves/04-zv1m2-in.json) |
| 05 | `zv1m2-pt` | PT | 有 | [CSV](curves/05-zv1m2-pt.csv) | [JSON](curves/05-zv1m2-pt.json) |
| 06 | `fuji-provia` | 富士 Pro（标准） | 有 | [CSV](curves/06-fuji-provia.csv) | [JSON](curves/06-fuji-provia.json) |
| 07 | `fuji-cc` | 富士 CC | 有 | [CSV](curves/07-fuji-cc.csv) | [JSON](curves/07-fuji-cc.json) |
| 08 | `fuji-nc` | 富士 NC | 有 | [CSV](curves/08-fuji-nc.csv) | [JSON](curves/08-fuji-nc.json) |
| 09 | `fuji-reala` | 富士 RA | 有 | [CSV](curves/09-fuji-reala.csv) | [JSON](curves/09-fuji-reala.json) |
| 10 | `fuji-nn` | 富士 NN | 有 | [CSV](curves/10-fuji-nn.csv) | [JSON](curves/10-fuji-nn.json) |
| 11 | `fuji-acros` | 富士 AC（黑白） | — | [CSV](curves/11-fuji-acros.csv) | [JSON](curves/11-fuji-acros.json) |
| 12 | `ricoh-gr-pos` | GR 正片 | 有 | [CSV](curves/12-ricoh-gr-pos.csv) | [JSON](curves/12-ricoh-gr-pos.json) |
| 13 | `ricoh-gr-neg` | GR 负片 | 有 | [CSV](curves/13-ricoh-gr-neg.csv) | [JSON](curves/13-ricoh-gr-neg.json) |
| 14 | `leica-m9-standard` | 徕卡 M9 | 有 | [CSV](curves/14-leica-m9-standard.csv) | [JSON](curves/14-leica-m9-standard.json) |
| 15 | `kodak-portra-400` | 柯达 Portra400 | 有 | [CSV](curves/15-kodak-portra-400.csv) | [JSON](curves/15-kodak-portra-400.json) |
| 16 | `kodak-gold-200` | 柯达 Gold200 | 有 | [CSV](curves/16-kodak-gold-200.csv) | [JSON](curves/16-kodak-gold-200.json) |
| 17 | `kodak-2383` | 柯达 2383 | 有 | [CSV](curves/17-kodak-2383.csv) | [JSON](curves/17-kodak-2383.json) |
| 18 | `cinestill-800t` | CineStill 800T | 有 | [CSV](curves/18-cinestill-800t.csv) | [JSON](curves/18-cinestill-800t.json) |

- 全部曲线合表：[curves/all_curves.csv](curves/all_curves.csv)
- 全部配方合表：[curves/all_looks.json](curves/all_looks.json)
- 复现脚本：[tools/extract_curves.py](tools/extract_curves.py)

## 每条曲线是什么

| 字段 | 说明 |
|------|------|
| `gamma96` | 96 点 10-bit 色调曲线，纵坐标 0..1023，单调不减（CSV 的 `y_10bit`） |
| `gamma96_axis_13bit` | 96 点横坐标，按固件 FL_SEG 分段约定的 13-bit 域 0..8191（CSV 的 `x_13bit`） |
| `matrix_q10` | 3×3 色彩矩阵，Q10 定点，单位阵 = 1024 |
| `coef` | 8 个色度系数，前 4 项有符号 (-256..255)，后 4 项无符号 (0..255，中性 128) |
| `grid_enabled` / `grid_405_decoded` | 是否有 405 点 5×9×9 残差网格，及解包后的 [a,b,c] signed 7-bit 三元组 |

CSV 列：`index,x_13bit,y_10bit,x_norm,y_norm`（`x_norm = x_13bit/8191`，`y_norm = y_10bit/1023`）。

## 来源与校验

| 项 | 值 |
|----|----|
| 源文件 | `内置优化V5.bin` (38832 B) |
| SHA-256 | `e0cc7586636af37f52b8c33f9e3fb6cf8b8046d4bdcee0f8570a582895960e31` |
| 头部 | `ZVLOOK01` v1，count=18，entry_size=2156 |
| 整包 CRC32 | `0x5c6715ff`（通过） |
| 条目 CRC32 | 18/18 通过，gamma96 全部 ≤1023 且单调 |
