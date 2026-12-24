# 内置优化V5 · 滤镜包（SD 卡直读 `.bin`）

单纯测试app传lut用，滤镜来源为郑星星：https://github.com/harrisonzhenghanyu-web/a7c-look-picker
从 `内置优化V5.bin` 拆出的 **18 条滤镜**，每条一个机内模组可直接读取的 `ZVLOOK01` `.bin` 包。

## 下载菜单

网页菜单（点击即下载）：<https://chanhf.github.io/zvlook-curves/>

- **整包（18 条合一）**：[packs/zvlook-v5-all18.bin](packs/zvlook-v5-all18.bin)（38832 B，与原包逐字节一致）
- **单条包**（每条 2,180 B，下哪个拷哪个）：

| # | ID | 名称 | 网格 | 单条 .bin |
|---|----|------|------|-----------|
| 01 | `zv1m2-fl` | FL | — | [下载 .bin](packs/01-zv1m2-fl.bin) |
| 02 | `sony-fl2w` | FL2 | 有 | [下载 .bin](packs/02-sony-fl2w.bin) |
| 03 | `sony-fl3w` | FL3 | 有 | [下载 .bin](packs/03-sony-fl3w.bin) |
| 04 | `zv1m2-in` | IN | — | [下载 .bin](packs/04-zv1m2-in.bin) |
| 05 | `zv1m2-pt` | PT | 有 | [下载 .bin](packs/05-zv1m2-pt.bin) |
| 06 | `fuji-provia` | 富士 Pro（标准） | 有 | [下载 .bin](packs/06-fuji-provia.bin) |
| 07 | `fuji-cc` | 富士 CC | 有 | [下载 .bin](packs/07-fuji-cc.bin) |
| 08 | `fuji-nc` | 富士 NC | 有 | [下载 .bin](packs/08-fuji-nc.bin) |
| 09 | `fuji-reala` | 富士 RA | 有 | [下载 .bin](packs/09-fuji-reala.bin) |
| 10 | `fuji-nn` | 富士 NN | 有 | [下载 .bin](packs/10-fuji-nn.bin) |
| 11 | `fuji-acros` | 富士 AC（黑白） | — | [下载 .bin](packs/11-fuji-acros.bin) |
| 12 | `ricoh-gr-pos` | GR 正片 | 有 | [下载 .bin](packs/12-ricoh-gr-pos.bin) |
| 13 | `ricoh-gr-neg` | GR 负片 | 有 | [下载 .bin](packs/13-ricoh-gr-neg.bin) |
| 14 | `leica-m9-standard` | 徕卡 M9 | 有 | [下载 .bin](packs/14-leica-m9-standard.bin) |
| 15 | `kodak-portra-400` | 柯达 Portra400 | 有 | [下载 .bin](packs/15-kodak-portra-400.bin) |
| 16 | `kodak-gold-200` | 柯达 Gold200 | 有 | [下载 .bin](packs/16-kodak-gold-200.bin) |
| 17 | `kodak-2383` | 柯达 2383 | 有 | [下载 .bin](packs/17-kodak-2383.bin) |
| 18 | `cinestill-800t` | CineStill 800T | 有 | [下载 .bin](packs/18-cinestill-800t.bin) |

## 拷到 SD 卡直接用

1. 相机上取卡插电脑，在 SD 卡根目录建 **`ZVC`** 文件夹（已有就跳过）。
2. 把要用的 `.bin` 复制进 **`ZVC\`**：
   - 想一次拥有全部 18 条 → 只拷 `zvlook-v5-all18.bin`；
   - 只想用其中几条 → 拷对应单条包（模组最多列出 12 个 `.bin` 包，卡里别放超过 12 个）。
3. 插回相机 → `MENU` → `Mods` → **Look Picker** → **导入** 页 → 选中包按 `OK` 热导入。
4. 导入后回到 `滤镜` 页即可选到该包内的滤镜（包内显示名即「名称」列）。

## 包格式与校验

`ZVLOOK01` v1：20 B 头（magic/version/count=1/entry_size=2156）+ 1×2156 B 条目 + 4 B CRC32 = **2,180 B**；条目内含 id/name、3×3 色彩矩阵 Q10、8 个 coef、96 点 10-bit `gamma96`、405 点 3-bit×7 残差网格、`adjust` 默认值（contrast/highlights/shadows/saturation/fade/strength10）。

| 项 | 值 |
|----|----|
| 源文件 | `内置优化V5.bin` (38832 B) |
| SHA-256 | `e0cc7586636af37f52b8c33f9e3fb6cf8b8046d4bdcee0f8570a582895960e31` |
| 整包 CRC32 | `0x5c6715ff`（通过） |
| 单条包 CRC32 | 18/18 通过；18 个单条包重拼后与原包逐字节一致 |
| 复现脚本 | [tools/build_sd_packs.py](tools/build_sd_packs.py) |
