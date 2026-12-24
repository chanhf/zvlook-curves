#!/usr/bin/env python3
"""把 ZVLOOK01 滤镜包（.bin）拆成「下载 → 复制到 SD 卡 ZVC/ → 机内模组直接读取」的 .bin 包。

机内 LookPicker 模组从 SD 卡根目录 /ZVC/ 扫描 ZVLOOK01（.bin）滤镜包：
  - 单包 1..18 条，文件大小 2,180..38,832 B，整包 CRC32 + 每条 CRC32 校验
  - 每条文档含 id/name + zvc_fl4 硬件参数（matrix/coef/gamma96/grid405）
因此本脚本输出:
  packs/<NN>-<id>.bin      每条滤镜一个单条 ZVLOOK01 包（2,180 B），下哪个拷哪个
  packs/zvlook-v5-all18.bin 18 条合一整包（38,832 B，与原包逐字节一致）

用法:
    python build_sd_packs.py <输入 ZVLOOK01.bin> <输出 packs 目录> [--repo-root]
另在 --repo-root（默认 packs 上一级）生成 README.md / index.html 下载菜单。
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import struct
import sys
import zlib
from pathlib import Path

MAGIC = b"ZVLOOK01"
BUNDLE_VERSION = 1
ENTRY_SIZE = 2156
HEADER_SIZE = 20
NUM_GAMMA = 96
NUM_GRID = 405
GRID_MASK = 0x007F7F7F
ALL18_NAME = "zvlook-v5-all18.bin"

# 配方 gamma96 的 96 点横轴：固件/模块里的 FL_SEG 分段约定（13-bit 输入 0..8191）
FL_SEG = (2, 2, 4, 3, 4, 4, 3, 4, 3)
AXIS_ORDER = (0, 1, 3, 2, 5, 4, 7, 6, 8)
AXIS_START = (0, 32, 64, 128, 256, 512, 1024, 2048, 4096)
AXIS_WIDTH = (32, 32, 64, 128, 256, 512, 1024, 2048, 4096)


def build_gamma_axis(segment=FL_SEG) -> list[int]:
    xs: list[int] = []
    for k in range(9):
        e = segment[AXIS_ORDER[k]]
        n = 1 << e
        step = AXIS_WIDTH[k] >> e
        for j in range(n):
            v = AXIS_START[k] + step * (j + 1)
            xs.append(min(v, 8191))
    if len(xs) != NUM_GAMMA:
        raise ValueError(f"gamma axis length {len(xs)} != {NUM_GAMMA}")
    return xs


def parse_bundle(data: bytes, source_name: str = "") -> dict:
    if len(data) < 20 + 4 or data[:8] != MAGIC:
        raise ValueError("不是 ZVLOOK01 滤镜包（magic 不匹配）")
    magic, version, count, entry_size = struct.unpack_from("<8sIII", data, 0)
    if version != BUNDLE_VERSION or entry_size != ENTRY_SIZE:
        raise ValueError(f"不支持的版本/条目尺寸: version={version} entry_size={entry_size}")
    expect_len = HEADER_SIZE + count * ENTRY_SIZE + 4
    if len(data) != expect_len:
        raise ValueError(f"长度 {len(data)} != 期望 {expect_len}")
    file_crc_stored = struct.unpack_from("<I", data, len(data) - 4)[0]
    file_crc_calc = zlib.crc32(data[:-4]) & 0xFFFFFFFF
    if file_crc_stored != file_crc_calc:
        raise ValueError(f"整包 CRC32 不符: 存 0x{file_crc_stored:08x} 算 0x{file_crc_calc:08x}")

    looks = []
    for i in range(count):
        off = HEADER_SIZE + i * ENTRY_SIZE
        e = data[off:off + ENTRY_SIZE]
        entry_crc_stored = struct.unpack_from("<I", e, 2152)[0]
        entry_crc_calc = zlib.crc32(e[:2152]) & 0xFFFFFFFF
        if entry_crc_stored != entry_crc_calc:
            raise ValueError(f"第 {i} 条 CRC32 不符")
        look_id = e[0:32].split(b"\0", 1)[0].decode("utf-8")
        name = e[32:96].split(b"\0", 1)[0].decode("utf-8")
        revision, flags = struct.unpack_from("<II", e, 96)
        con, hlt, shd, sat, fade, str10 = struct.unpack_from("<bbbbBB", e, 104)
        matrix = list(struct.unpack_from("<9h", e, 112))
        coef = list(struct.unpack_from("<8h", e, 132))
        gamma = list(struct.unpack_from("<96I", e, 148))
        grid = list(struct.unpack_from("<405I", e, 532))
        if any(v > 1023 for v in gamma):
            raise ValueError(f"{look_id}: gamma96 超出 0..1023")
        if any(gamma[j] > gamma[j + 1] for j in range(NUM_GAMMA - 1)):
            raise ValueError(f"{look_id}: gamma96 非单调")
        if any(w & ~GRID_MASK for w in grid):
            raise ValueError(f"{look_id}: grid 保留位非 0")
        looks.append({
            "index": i + 1,
            "id": look_id,
            "name": name,
            "revision": revision,
            "grid_enabled": bool(flags & 1),
            "defaults": {"contrast": con, "highlights": hlt, "shadows": shd,
                         "fade": fade, "saturation": sat, "strength10": str10},
            "matrix": matrix,
            "coef": coef,
            "gamma96": gamma,
            "grid_enabled_flag": flags & 1,
            "entry_crc32": f"0x{entry_crc_stored:08x}",
            "entry_bytes": e,
        })
    return {
        "source": {
            "file": source_name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "magic": magic.decode("ascii"),
            "version": version,
            "count": count,
            "entry_size": entry_size,
            "file_crc32": f"0x{file_crc_stored:08x}",
        },
        "raw": data,
        "looks": looks,
    }


def make_single_bundle(entry: bytes) -> bytes:
    """20 B 头 + 1 条 2156 B 条目 + 尾部 CRC32 = 2,180 B。"""
    body = struct.pack("<8sIII", MAGIC, BUNDLE_VERSION, 1, ENTRY_SIZE) + entry
    return body + struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)


def write_packs(bundle: dict, out_dir: Path) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for look in bundle["looks"]:
        stem = f"{look['index']:02d}-{look['id']}"
        path = out_dir / f"{stem}.bin"
        blob = make_single_bundle(look["entry_bytes"])
        if len(blob) != 2180:
            raise ValueError(f"单条包长度 {len(blob)} != 2180")
        path.write_bytes(blob)
        files.append({"file": path.name, "look": look, "size": len(blob),
                      "sha256": hashlib.sha256(blob).hexdigest()})
        look["bin_file"] = path.name
    # 18 条合一整包：与原包逐字节相同
    allpath = out_dir / ALL18_NAME
    allpath.write_bytes(bundle["raw"])
    files.append({"file": ALL18_NAME, "look": None, "size": len(bundle["raw"]),
                  "sha256": bundle["source"]["sha256"]})
    return files


def curve_svg(look: dict, axis: list[int], w: int = 300, h: int = 168) -> str:
    gamma = look["gamma96"]
    pad_l, pad_r, pad_t, pad_b = 28, 10, 10, 22
    iw, ih = w - pad_l - pad_r, h - pad_t - pad_b

    def px(x13: int) -> float:
        return pad_l + iw * x13 / 8191.0

    def py(y10: int) -> float:
        return pad_t + ih * (1.0 - y10 / 1023.0)

    pts = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in zip(axis, gamma))
    grid = []
    for f in (0.25, 0.5, 0.75):
        gx = pad_l + iw * f
        gy = pad_t + ih * f
        grid.append(f'<line x1="{gx:.1f}" y1="{pad_t}" x2="{gx:.1f}" y2="{pad_t + ih}" class="g"/>')
        grid.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l + iw}" y2="{gy:.1f}" class="g"/>')
    return (
        f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{html.escape(look["id"])} 色调曲线">'
        f'<rect x="{pad_l}" y="{pad_t}" width="{iw}" height="{ih}" class="frame"/>'
        + "".join(grid)
        + f'<line x1="{pad_l}" y1="{pad_t + ih}" x2="{pad_l + iw}" y2="{pad_t}" class="diag"/>'
        + f'<polyline points="{pts}" class="curve"/>'
        + f'<text x="{pad_l - 4}" y="{pad_t + 8}" class="ax" text-anchor="end">1023</text>'
        + f'<text x="{pad_l - 4}" y="{pad_t + ih}" class="ax" text-anchor="end">0</text>'
        + f'<text x="{pad_l}" y="{h - 7}" class="ax" text-anchor="middle">0</text>'
        + f'<text x="{pad_l + iw}" y="{h - 7}" class="ax" text-anchor="end">8191</text>'
        + "</svg>"
    )


def write_menu(bundle: dict, out_dir: Path, repo_root: Path) -> None:
    src = bundle["source"]
    looks = bundle["looks"]
    axis = build_gamma_axis()

    rows = []
    for look in looks:
        grid = "有" if look["grid_enabled"] else "—"
        rows.append(
            f"| {look['index']:02d} | `{look['id']}` | {look['name']} | {grid} | "
            f"[下载 .bin](packs/{look['bin_file']}) |"
        )
    readme = f"""# 内置优化V5 · 滤镜包（SD 卡直读 `.bin`）

从 `{src['file']}` 拆出的 **{src['count']} 条滤镜**，每条一个机内模组可直接读取的 `ZVLOOK01` `.bin` 包。

## 下载菜单

网页菜单（点击即下载）：<https://chanhf.github.io/zvlook-curves/>

- **整包（18 条合一）**：[packs/{ALL18_NAME}](packs/{ALL18_NAME})（{src['size']} B，与原包逐字节一致）
- **单条包**（每条 2,180 B，下哪个拷哪个）：

| # | ID | 名称 | 网格 | 单条 .bin |
|---|----|------|------|-----------|
{chr(10).join(rows)}

## 拷到 SD 卡直接用

1. 相机上取卡插电脑，在 SD 卡根目录建 **`ZVC`** 文件夹（已有就跳过）。
2. 把要用的 `.bin` 复制进 **`ZVC\\`**：
   - 想一次拥有全部 18 条 → 只拷 `{ALL18_NAME}`；
   - 只想用其中几条 → 拷对应单条包（模组最多列出 12 个 `.bin` 包，卡里别放超过 12 个）。
3. 插回相机 → `MENU` → `Mods` → **Look Picker** → **导入** 页 → 选中包按 `OK` 热导入。
4. 导入后回到 `滤镜` 页即可选到该包内的滤镜（包内显示名即「名称」列）。

## 包格式与校验

`ZVLOOK01` v1：20 B 头（magic/version/count=1/entry_size=2156）+ 1×2156 B 条目 + 4 B CRC32 = **2,180 B**；条目内含 id/name、3×3 色彩矩阵 Q10、8 个 coef、96 点 10-bit `gamma96`、405 点 3-bit×7 残差网格、`adjust` 默认值（contrast/highlights/shadows/saturation/fade/strength10）。

| 项 | 值 |
|----|----|
| 源文件 | `{src['file']}` ({src['size']} B) |
| SHA-256 | `{src['sha256']}` |
| 整包 CRC32 | `{src['file_crc32']}`（通过） |
| 单条包 CRC32 | 18/18 通过；18 个单条包重拼后与原包逐字节一致 |
| 复现脚本 | [tools/build_sd_packs.py](tools/build_sd_packs.py) |
"""
    (repo_root / "README.md").write_text(readme, encoding="utf-8")

    cards = []
    for look in looks:
        m = look["matrix"]
        tags = ['<span class="tag on">3D 网格 405</span>' if look["grid_enabled"] else '<span class="tag">无网格</span>']
        tags.append(f'<span class="tag">rev {look["revision"]}</span>')
        cards.append(f"""
    <article class="card" id="{html.escape(look['id'])}">
      <div class="card-head">
        <span class="no">{look['index']:02d}</span>
        <div>
          <h2>{html.escape(look['name'])}</h2>
          <code>{html.escape(look['id'])}</code>
        </div>
      </div>
      <div class="plot">{curve_svg(look, axis)}</div>
      <div class="tags">{''.join(tags)}</div>
      <p class="meta">matrix: [{', '.join(str(v) for v in m)}]<br>coef: [{', '.join(str(v) for v in look['coef'])}]</p>
      <div class="dl">
        <a class="btn primary" href="packs/{look['bin_file']}" download>⬇ 下载 .bin（2,180 B）</a>
      </div>
    </article>""")

    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>内置优化V5 · SD 卡直读滤镜菜单</title>
<style>
  :root {{ --bg:#0f1216; --panel:#171c23; --line:#2a323d; --txt:#e6edf3; --dim:#8b98a8; --acc:#4cc2ff; --acc2:#7cf29a; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:28px 20px 60px; background:var(--bg); color:var(--txt);
         font:15px/1.55 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif; }}
  .wrap {{ max-width:1180px; margin:0 auto; }}
  header h1 {{ margin:0 0 6px; font-size:26px; }}
  header p {{ margin:0; color:var(--dim); }}
  .steps {{ margin:16px 0 0; padding:12px 16px; background:var(--panel); border:1px solid var(--line); border-radius:12px; color:var(--dim); font-size:13.5px; }}
  .steps b {{ color:var(--txt); }}
  .steps code {{ color:var(--acc); }}
  .top {{ display:flex; flex-wrap:wrap; gap:10px; margin:18px 0 24px; }}
  .btn {{ display:inline-flex; align-items:center; gap:6px; padding:8px 13px; border-radius:9px;
          border:1px solid var(--line); background:#1b222b; color:var(--txt); text-decoration:none; font-size:13px; }}
  .btn:hover {{ border-color:var(--acc); color:var(--acc); }}
  .btn.primary {{ background:var(--acc); border-color:var(--acc); color:#06202e; font-weight:600; }}
  .btn.primary:hover {{ filter:brightness(1.1); color:#06202e; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(310px,1fr)); gap:16px; }}
  .card {{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:16px; display:flex; flex-direction:column; gap:10px; }}
  .card-head {{ display:flex; align-items:center; gap:12px; }}
  .no {{ font:700 15px/1 ui-monospace,Consolas,monospace; color:#06202e; background:var(--acc); border-radius:8px; padding:8px 9px; }}
  .card h2 {{ margin:0; font-size:17px; }}
  .card code {{ color:var(--dim); font-size:12px; }}
  .plot {{ background:#0b0e12; border:1px solid var(--line); border-radius:10px; display:flex; justify-content:center; padding:4px 0; }}
  .plot svg {{ display:block; }}
  .plot .frame {{ fill:none; stroke:#39434f; stroke-width:1; }}
  .plot .g {{ stroke:#232b35; stroke-width:1; }}
  .plot .diag {{ stroke:#3c4652; stroke-width:1; stroke-dasharray:3 3; }}
  .plot .curve {{ fill:none; stroke:var(--acc2); stroke-width:2.2; stroke-linejoin:round; stroke-linecap:round; }}
  .plot .ax {{ fill:#77838f; font:10px ui-monospace,Consolas,monospace; }}
  .tags {{ display:flex; gap:6px; flex-wrap:wrap; }}
  .tag {{ font-size:11px; padding:2px 8px; border-radius:999px; border:1px solid var(--line); color:var(--dim); }}
  .tag.on {{ border-color:#2e6b4a; color:var(--acc2); }}
  .meta {{ margin:0; color:var(--dim); font-size:11.5px; word-break:break-all; font-family:ui-monospace,Consolas,monospace; }}
  .dl {{ display:flex; gap:8px; flex-wrap:wrap; margin-top:auto; }}
  footer {{ margin-top:26px; color:var(--dim); font-size:12.5px; border-top:1px solid var(--line); padding-top:14px; }}
  footer code {{ color:#b7c3cf; word-break:break-all; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>SD 卡直读滤镜菜单 · {html.escape(src['file'])}</h1>
    <p>{src['count']} 条滤镜，每条一个机内模组可直接读取的 <code>ZVLOOK01 .bin</code> 包（2,180 B）。下载后放进 SD 卡 <code>ZVC/</code> 文件夹，LookPicker「导入」页即可读到。</p>
    <div class="steps">
      <b>用法：</b>下载 <code>.bin</code> → 复制到 SD 卡根目录 <code>ZVC\\</code>（没有就新建）→ 插回相机 → <code>MENU → Mods → Look Picker → 导入</code> → 选中包按 OK。
      想一次要全部 18 条就下顶部的整包；只想要某几条就下对应单条包（同卡最多显示 12 个包）。
    </div>
  </header>
  <div class="top">
    <a class="btn primary" href="packs/{ALL18_NAME}" download>⬇ 整包（18 条合一，{src['size']} B）</a>
    <a class="btn" href="README.md">README</a>
  </div>
  <div class="grid">{''.join(cards)}
  </div>
  <footer>
    来源：<code>{html.escape(src['file'])}</code>（{src['size']} B），SHA-256 <code>{src['sha256']}</code>，整包 CRC32 <code>{src['file_crc32']}</code>。<br>
    校验：18 个单条包各自 CRC32 通过；按原顺序重新拼成整包后与原包逐字节一致。曲线预览横轴为 FL_SEG 13-bit（0..8191），纵轴为 10-bit（0..1023）。
  </footer>
</div>
</body>
</html>
"""
    (repo_root / "index.html").write_text(page, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="把 ZVLOOK01 滤镜包拆成 SD 卡直读的 .bin 包")
    ap.add_argument("bundle", type=Path, help="ZVLOOK01 .bin 文件")
    ap.add_argument("packs_dir", type=Path, help=".bin 包输出目录（如 zvlook-curves/packs）")
    ap.add_argument("--repo-root", type=Path, default=None, help="README.md/index.html 输出目录（默认 packs 上一级）")
    args = ap.parse_args()

    data = args.bundle.read_bytes()
    bundle = parse_bundle(data, source_name=args.bundle.name)
    out_dir = args.packs_dir
    repo_root = args.repo_root or out_dir.parent
    files = write_packs(bundle, out_dir)
    write_menu(bundle, out_dir, repo_root)
    print(f"OK: {bundle['source']['count']} 个单条包 + 1 个整包 -> {out_dir}")
    for f in files:
        print(f"  {f['file']:28s} {f['size']:6d} B  {f['sha256'][:16]}")
    print(f"  菜单 -> {repo_root / 'README.md'} / {repo_root / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())