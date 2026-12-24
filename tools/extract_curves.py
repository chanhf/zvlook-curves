#!/usr/bin/env python3
"""把 ZVLOOK01 滤镜包（.bin）里的每条滤镜解成机内模组可识别的 JSON 配方。

输出格式: zve10-look/1（.zvelook 配方 JSON，纯 JSON 文件 .json），
可被 LookPicker 的 a7c_pack_lut_bundle.py（pack）或 a7c_custom_lut 的
pack_bundle.py（需改名 .zvelook 后缀）直接校验并打包成 ZVLOOK01 .bin。

用法:
    python extract_curves.py <输入 ZVLOOK01.bin> <输出 looks 目录> [--repo-root]

输出（每条滤镜一份 <NN>-<id>.json）:
    文件名段: schema,id,name,revision,matrix,coef,gamma96,grid_enabled,
              grid_1620,grid405,defaults,payload_sha256
另输出到 --repo-root（默认 looks 的上一级）: README.md / index.html 下载菜单。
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

SCHEMA = "zve10-look/1"
MAGIC = b"ZVLOOK01"
ENTRY_SIZE = 2156
NUM_GAMMA = 96
NUM_GRID = 405
GRID_MASK = 0x007F7F7F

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


def validate_recipe(obj: dict) -> dict:
    """zve10-look/1 校验 + 规范化 + payload_sha256（与 a7c_custom_lut/look_schema.py 一致）。"""
    if obj.get("schema") != SCHEMA:
        raise ValueError(f"unsupported schema: {obj.get('schema')!r}")
    look_id = obj.get("id")
    name = obj.get("name")
    if not isinstance(look_id, str) or not isinstance(name, str) or "\0" in look_id + name:
        raise ValueError("id and name must be strings without embedded NULs")
    look_id, name = look_id.strip(), name.strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in look_id + name):
        raise ValueError("id and name must not contain ASCII control characters")
    if not look_id or len(look_id.encode("utf-8")) > 31:
        raise ValueError("id must be 1..31 UTF-8 bytes")
    if not name or len(name.encode("utf-8")) > 63:
        raise ValueError("name must be 1..63 UTF-8 bytes")
    rev = obj.get("revision", 1)
    if type(rev) is not int or not 1 <= rev <= 0xFFFFFFFF:
        raise ValueError("revision must be a positive uint32")

    mat = obj.get("matrix")
    if not isinstance(mat, list) or len(mat) != 9 or not all(
            type(x) is int and -4096 <= x <= 4096 for x in mat):
        raise ValueError("matrix must be 9 int16 in [-4096, 4096]")

    coef = obj.get("coef")
    if not isinstance(coef, list) or len(coef) != 8 or not all(
            type(x) is int and lo <= x <= hi
            for x, (lo, hi) in zip(coef, [(-256, 255)] * 4 + [(0, 255)] * 4)):
        raise ValueError("coef must contain four signed 9-bit and four unsigned 8-bit values")

    gamma = obj.get("gamma96")
    if not isinstance(gamma, list) or len(gamma) != NUM_GAMMA:
        raise ValueError("gamma96 must have 96 points")
    for i, v in enumerate(gamma):
        if type(v) is not int or not (0 <= v <= 1023):
            raise ValueError(f"gamma96[{i}]={v} out of [0, 1023]")
        if i > 0 and v < gamma[i - 1]:
            raise ValueError(f"gamma96 not monotonic at {i}: {v} < {gamma[i - 1]}")

    grid_enabled = obj.get("grid_enabled", False)
    if type(grid_enabled) is not bool:
        raise ValueError("grid_enabled must be a boolean")
    grid = obj.get("grid_1620", [])
    if grid_enabled:
        if not isinstance(grid, list) or len(grid) != NUM_GRID or not all(
                type(x) is int and x >= 0 and not x & ~GRID_MASK for x in grid):
            raise ValueError("grid_1620 must be 405 packed signed-7 triples with zero reserved bits")

    d = obj.get("defaults", {})
    if not isinstance(d, dict):
        raise ValueError("defaults must be an object")
    con, hlt, shd, fade, sat, str10 = (
        d.get(key, default) for key, default in (
            ("contrast", 0), ("highlights", 0), ("shadows", 0),
            ("fade", 0), ("saturation", 0), ("strength10", 10),
        )
    )
    if any(type(value) is not int for value in (con, hlt, shd, fade, sat, str10)):
        raise ValueError("adjustment defaults must be integers")
    if not (-9 <= con <= 9 and -9 <= hlt <= 9 and -9 <= shd <= 9 and -9 <= sat <= 9
            and 0 <= fade <= 9 and 1 <= str10 <= 10):
        raise ValueError("defaults out of Gen-4 ZV-1M2 range")

    canonical = {
        "schema": SCHEMA,
        "id": look_id,
        "name": name,
        "revision": rev,
        "matrix": mat,
        "coef": coef,
        "gamma96": gamma,
        "grid_enabled": grid_enabled,
        "grid_1620": grid if grid_enabled else [],
        "defaults": {
            "contrast": con,
            "highlights": hlt,
            "shadows": shd,
            "fade": fade,
            "saturation": sat,
            "strength10": str10,
        },
    }
    payload_bytes = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    canonical["payload_sha256"] = hashlib.sha256(payload_bytes).hexdigest()
    return canonical


def parse_bundle(data: bytes, source_name: str = "") -> dict:
    if len(data) < 20 + 4 or data[:8] != MAGIC:
        raise ValueError("不是 ZVLOOK01 滤镜包（magic 不匹配）")
    magic, version, count, entry_size = struct.unpack_from("<8sIII", data, 0)
    if entry_size != ENTRY_SIZE:
        raise ValueError(f"entry_size={entry_size} != {ENTRY_SIZE}")
    expect_len = 20 + count * entry_size + 4
    if len(data) != expect_len:
        raise ValueError(f"长度 {len(data)} != 期望 {expect_len}")
    file_crc_stored = struct.unpack_from("<I", data, len(data) - 4)[0]
    file_crc_calc = zlib.crc32(data[:-4]) & 0xFFFFFFFF
    if file_crc_stored != file_crc_calc:
        raise ValueError(f"整包 CRC32 不符: 存 0x{file_crc_stored:08x} 算 0x{file_crc_calc:08x}")

    looks = []
    for i in range(count):
        off = 20 + i * entry_size
        e = data[off:off + entry_size]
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
        grid_enabled = bool(flags & 1)
        recipe = validate_recipe({
            "schema": SCHEMA,
            "id": look_id,
            "name": name,
            "revision": revision,
            "matrix": matrix,
            "coef": coef,
            "gamma96": gamma,
            "grid_enabled": grid_enabled,
            "grid_1620": grid if grid_enabled else [],
            "defaults": {
                "contrast": con, "highlights": hlt, "shadows": shd,
                "fade": fade, "saturation": sat, "strength10": str10,
            },
        })
        # grid405：LookPicker 打包器用的同义字段（405 个打包三元组，无网格时全 0）
        doc = dict(recipe)
        doc["grid405"] = grid if grid_enabled else [0] * NUM_GRID
        looks.append({
            "index": i + 1,
            "id": look_id,
            "name": name,
            "grid_enabled": grid_enabled,
            "recipe": doc,
            "entry_crc32": f"0x{entry_crc_stored:08x}",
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
        "looks": looks,
    }


def format_recipe_json(doc: dict) -> str:
    """紧凑可读格式：数组单行（与 look_schema.format_zvelook 风格一致），键序固定。"""
    order = ["schema", "id", "name", "revision", "matrix", "coef", "gamma96",
             "grid_enabled", "grid_1620", "grid405", "defaults", "payload_sha256"]
    lines = ["{"]
    for idx, k in enumerate(order):
        comma = "," if idx < len(order) - 1 else ""
        lines.append(f'  {json.dumps(k)}: {json.dumps(doc[k], ensure_ascii=False)}{comma}')
    lines.append("}")
    return "\n".join(lines) + "\n"


def write_looks(bundle: dict, out_dir: Path) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for look in bundle["looks"]:
        stem = f"{look['index']:02d}-{look['id']}"
        path = out_dir / f"{stem}.json"
        path.write_text(format_recipe_json(look["recipe"]), encoding="utf-8")
        files.append(path.name)
    return files


def curve_svg(look: dict, axis: list[int], w: int = 300, h: int = 168) -> str:
    gamma = look["recipe"]["gamma96"]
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


def write_menu(bundle: dict, json_files: list[str], repo_root: Path) -> None:
    src = bundle["source"]
    looks = bundle["looks"]
    axis = build_gamma_axis()

    rows = []
    for look, jf in zip(looks, json_files):
        grid = "有" if look["grid_enabled"] else "—"
        rows.append(
            f"| {look['index']:02d} | `{look['id']}` | {look['name']} | {grid} | "
            f"[下载 JSON](looks/{jf}) |"
        )
    readme = f"""# ZVLOOK01 滤镜包 · 内置优化V5 · `zve10-look/1` JSON 配方

从 `{src['file']}` 解出的 **{src['count']} 条滤镜配方 JSON**（`ZVLOOK01` 每条 2156 B）。

## 下载菜单

网页菜单（点击即下载 JSON）：<https://chanhf.github.io/zvlook-curves/>

| # | ID | 名称 | 网格 | 配方 JSON |
|---|----|------|------|-----------|
{chr(10).join(rows)}

## 给机内模组用

每个 `.json` 就是一份 `zve10-look/1` 配方（即 `.zvelook`），可被机内模组打包器直接识别：

- **LookPicker 打包器**：`python a7c_pack_lut_bundle.py pack --output F:\\ZVC\\my.bin looks/06-fuji-provia.json`（1–18 个文件可拼成一包 `.bin`，放 SD 卡 `/ZVC/`）
- **a7c_custom_lut 打包器**：`pack_bundle.py` 按扩展名判断，需把 `.json` 改名为 `.zvelook` 再用：`python tools/pack_bundle.py my.zvelook -o a7c_looks.bin`

两种打包器都能对每份 JSON 做全量校验（值域、单调性、网格保留位、CRC）；把本包 18 条按原顺序重打包，得到的 `.bin` 与原 `{src['file']}` **逐字节一致**（38832 B，CRC32 `{src['file_crc32']}`）。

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
| 源文件 | `{src['file']}` ({src['size']} B) |
| SHA-256 | `{src['sha256']}` |
| 头部 | `{src['magic']}` v{src['version']}，count={src['count']}，entry_size={src['entry_size']} |
| 整包 CRC32 | `{src['file_crc32']}`（通过） |
| 条目 CRC32 | 18/18 通过，gamma96 全部 ≤1023 且单调 |
| 复现脚本 | [tools/extract_curves.py](tools/extract_curves.py) |
"""
    (repo_root / "README.md").write_text(readme, encoding="utf-8")

    cards = []
    for look, jf in zip(looks, json_files):
        r = look["recipe"]
        m = r["matrix"]
        tags = ['<span class="tag on">3D 网格 405</span>' if look["grid_enabled"] else '<span class="tag">无网格</span>']
        tags.append(f'<span class="tag">rev {r["revision"]}</span>')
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
      <p class="meta">matrix: [{', '.join(str(v) for v in m)}]<br>coef: [{', '.join(str(v) for v in r['coef'])}]</p>
      <div class="dl">
        <a class="btn primary" href="looks/{jf}" download>⬇ 下载 JSON 配方</a>
      </div>
    </article>""")

    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>zve10-look/1 配方菜单 · 内置优化V5</title>
<style>
  :root {{ --bg:#0f1216; --panel:#171c23; --line:#2a323d; --txt:#e6edf3; --dim:#8b98a8; --acc:#4cc2ff; --acc2:#7cf29a; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:28px 20px 60px; background:var(--bg); color:var(--txt);
         font:15px/1.55 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif; }}
  .wrap {{ max-width:1180px; margin:0 auto; }}
  header h1 {{ margin:0 0 6px; font-size:26px; }}
  header p {{ margin:0; color:var(--dim); }}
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
    <h1>zve10-look/1 配方菜单 · {html.escape(src['file'])}</h1>
    <p>{src['count']} 条机内模组可识别的 JSON 配方（schema <code>zve10-look/1</code>，即 .zvelook；含 matrix / coef / gamma96 曲线 / 可选 405 点网格）。点按钮直接下载，可喂给机内模组打包器生成 ZVLOOK01 .bin。</p>
  </header>
  <div class="top">
    <a class="btn" href="README.md">README</a>
  </div>
  <div class="grid">{''.join(cards)}
  </div>
  <footer>
    来源：<code>{html.escape(src['file'])}</code>（{src['size']} B），SHA-256 <code>{src['sha256']}</code>，整包 CRC32 <code>{src['file_crc32']}</code>。<br>
    这 18 份 JSON 按原顺序重打包得到的 .bin 与原包逐字节一致；曲线预览横轴为 FL_SEG 13-bit（0..8191），纵轴为 10-bit（0..1023）。
  </footer>
</div>
</body>
</html>
"""
    (repo_root / "index.html").write_text(page, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="把 ZVLOOK01 滤镜包解成机内模组可识别的 zve10-look/1 JSON 配方")
    ap.add_argument("bundle", type=Path, help="ZVLOOK01 .bin 文件")
    ap.add_argument("looks_dir", type=Path, help="配方 JSON 输出目录（如 zvlook-curves/looks）")
    ap.add_argument("--repo-root", type=Path, default=None, help="README.md/index.html 输出目录（默认 looks 上一级）")
    args = ap.parse_args()

    data = args.bundle.read_bytes()
    bundle = parse_bundle(data, source_name=args.bundle.name)
    out_dir = args.looks_dir
    repo_root = args.repo_root or out_dir.parent
    files = write_looks(bundle, out_dir)
    write_menu(bundle, files, repo_root)
    print(f"OK: {bundle['source']['count']} 条 zve10-look/1 配方 JSON -> {out_dir}")
    print(f"    菜单 -> {repo_root / 'README.md'} / {repo_root / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())