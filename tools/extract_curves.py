#!/usr/bin/env python3
"""把 ZVLOOK01 滤镜包（.bin）里的每条滤镜曲线解出来。

用法:
    python extract_curves.py <输入 ZVLOOK01.bin> <输出 curves 目录> [--repo-root]

输出（每条滤镜一份）:
    <NN>-<id>.csv   96 点色调曲线（x_13bit, y_10bit 及 0..1 归一化）
    <NN>-<id>.json  该条滤镜的完整配方（matrix / coef / gamma96 / grid）
另输出:
    all_curves.csv  18 条曲线合表
    all_looks.json  全部配方合表
    README.md / index.html  下载菜单（写到 --repo-root，默认 curves 的上一级）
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
ENTRY_SIZE = 2156
NUM_GAMMA = 96
NUM_GRID = 405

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


def decode_grid_entry(w: int) -> list[int]:
    """405 点网格单项: 3 个 signed-7 打包在 0x007F7F7F（a=bits16..22, b=bits8..14, c=bits0..6）。"""
    def s7(v: int) -> int:
        return v - 128 if v >= 64 else v
    return [s7((w >> 16) & 0x7F), s7((w >> 8) & 0x7F), s7(w & 0x7F)]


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

    axis = build_gamma_axis()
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
        grid_packed = list(struct.unpack_from("<405I", e, 532))
        if any(v > 1023 for v in gamma):
            raise ValueError(f"{look_id}: gamma96 超出 0..1023")
        if any(gamma[j] > gamma[j + 1] for j in range(NUM_GAMMA - 1)):
            raise ValueError(f"{look_id}: gamma96 非单调")
        grid_enabled = bool(flags & 1)
        grid_decoded = [decode_grid_entry(w) for w in grid_packed] if grid_enabled else []
        looks.append({
            "index": i + 1,
            "id": look_id,
            "name": name,
            "revision": revision,
            "flags": flags,
            "grid_enabled": grid_enabled,
            "defaults": {
                "contrast": con,
                "highlights": hlt,
                "shadows": shd,
                "saturation": sat,
                "fade": fade,
                "strength10": str10,
            },
            "matrix_q10": matrix,
            "coef": coef,
            "gamma96": gamma,
            "gamma96_axis_13bit": axis,
            "grid_1620_packed": grid_packed if grid_enabled else [],
            "grid_405_decoded": grid_decoded,
            "entry_crc32": f"0x{entry_crc_stored:08x}",
            "entry_sha256": hashlib.sha256(e).hexdigest(),
        })
    return {
        "schema": "zvlook01.decoded/1",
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


def write_csvs(bundle: dict, out_dir: Path) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    axis = build_gamma_axis()
    csv_files = []
    all_lines = ["look_no,id,name,index,x_13bit,y_10bit,x_norm,y_norm"]
    for look in bundle["looks"]:
        stem = f"{look['index']:02d}-{look['id']}"
        lines = ["index,x_13bit,y_10bit,x_norm,y_norm"]
        for i, y in enumerate(look["gamma96"]):
            x = axis[i]
            lines.append(f"{i},{x},{y},{x / 8191:.6f},{y / 1023:.6f}")
            all_lines.append(
                f"{look['index']},{look['id']},\"{look['name']}\",{i},{x},{y},{x / 8191:.6f},{y / 1023:.6f}"
            )
        path = out_dir / f"{stem}.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        csv_files.append(path.name)
    (out_dir / "all_curves.csv").write_text("\n".join(all_lines) + "\n", encoding="utf-8")
    return csv_files


def write_jsons(bundle: dict, out_dir: Path) -> list[str]:
    json_files = []
    src = bundle["source"]
    for look in bundle["looks"]:
        stem = f"{look['index']:02d}-{look['id']}"
        doc = {
            "schema": bundle["schema"],
            "source": {
                "file": src["file"],
                "sha256": src["sha256"],
                "file_crc32": src["file_crc32"],
            },
            **{k: v for k, v in look.items() if k not in ("index",)},
            "look_index": look["index"],
            "notes": {
                "matrix_q10": "3x3 色彩矩阵，Q10 定点，单位阵=1024",
                "coef": "前 4 项有符号(-256..255)，后 4 项无符号(0..255，中性 128)",
                "gamma96": "96 点 10-bit 色调曲线纵坐标 0..1023，单调不减",
                "gamma96_axis_13bit": "96 点横坐标，FL_SEG 分段 13-bit 域 0..8191",
                "grid_405_decoded": "405 个 [a,b,c] 三元组(signed 7-bit -64..63)，索引 = y*81 + u*9 + v (y 0..4, u,v 0..8)",
            },
        }
        if not look["grid_enabled"]:
            doc.pop("grid_1620_packed", None)
            doc.pop("grid_405_decoded", None)
        doc["grid_enabled"] = look["grid_enabled"]
        path = out_dir / f"{stem}.json"
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        json_files.append(path.name)
    full = dict(bundle)
    (out_dir / "all_looks.json").write_text(
        json.dumps(full, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return json_files


def curve_svg(look: dict, w: int = 300, h: int = 168) -> str:
    axis = build_gamma_axis()
    pad_l, pad_r, pad_t, pad_b = 28, 10, 10, 22
    iw, ih = w - pad_l - pad_r, h - pad_t - pad_b

    def px(x13: int) -> float:
        return pad_l + iw * x13 / 8191.0

    def py(y10: int) -> float:
        return pad_t + ih * (1.0 - y10 / 1023.0)

    pts = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in zip(axis, look["gamma96"]))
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


def write_menu(bundle: dict, csv_files: list[str], json_files: list[str], repo_root: Path) -> None:
    src = bundle["source"]
    looks = bundle["looks"]
    # ---------- README.md ----------
    rows = []
    for look, cf, jf in zip(looks, csv_files, json_files):
        grid = "有" if look["grid_enabled"] else "—"
        rows.append(
            f"| {look['index']:02d} | `{look['id']}` | {look['name']} | {grid} | "
            f"[CSV](curves/{cf}) | [JSON](curves/{jf}) |"
        )
    readme = f"""# ZVLOOK01 滤镜曲线包 · 内置优化V5

从 `{src['file']}` 解出的 **{src['count']} 条滤镜曲线**（`ZVLOOK01` 格式，每条 2156 B）。

## 下载菜单

网页菜单（点击即下载）：<https://chanhf.github.io/zvlook-curves/>

| # | ID | 名称 | 网格 | 曲线 CSV | 完整配方 JSON |
|---|----|------|------|----------|---------------|
{chr(10).join(rows)}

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
| 源文件 | `{src['file']}` ({src['size']} B) |
| SHA-256 | `{src['sha256']}` |
| 头部 | `{src['magic']}` v{src['version']}，count={src['count']}，entry_size={src['entry_size']} |
| 整包 CRC32 | `{src['file_crc32']}`（通过） |
| 条目 CRC32 | 18/18 通过，gamma96 全部 ≤1023 且单调 |
"""
    (repo_root / "README.md").write_text(readme, encoding="utf-8")

    # ---------- index.html ----------
    cards = []
    for look, cf, jf in zip(looks, csv_files, json_files):
        m = look["matrix_q10"]
        tags = []
        tags.append('<span class="tag on">3D 网格 405</span>' if look["grid_enabled"] else '<span class="tag">无网格</span>')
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
      <div class="plot">{curve_svg(look)}</div>
      <div class="tags">{''.join(tags)}</div>
      <p class="meta">矩阵 Q10: [{', '.join(str(v) for v in m)}]<br>coef: [{', '.join(str(v) for v in look['coef'])}]</p>
      <div class="dl">
        <a class="btn primary" href="curves/{cf}" download>⬇ 下载曲线 CSV</a>
        <a class="btn" href="curves/{jf}" download>⬇ 完整配方 JSON</a>
      </div>
    </article>""")

    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ZVLOOK01 曲线菜单 · 内置优化V5</title>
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
    <h1>ZVLOOK01 曲线菜单 · {html.escape(src['file'])}</h1>
    <p>{src['count']} 条滤镜曲线（96 点 10-bit 色调曲线 gamma96 + 3×3 矩阵 + 8 系数 + 可选 405 点 3D 网格）。点按钮直接下载文件。</p>
  </header>
  <div class="top">
    <a class="btn primary" href="curves/all_curves.csv" download>⬇ 全部曲线合表 CSV</a>
    <a class="btn" href="curves/all_looks.json" download>⬇ 全部完整配方 JSON</a>
    <a class="btn" href="README.md">README</a>
  </div>
  <div class="grid">{''.join(cards)}
  </div>
  <footer>
    来源：<code>{html.escape(src['file'])}</code>（{src['size']} B），SHA-256 <code>{src['sha256']}</code>，整包 CRC32 <code>{src['file_crc32']}</code>。<br>
    CSV 列：index, x_13bit (0..8191, FL_SEG 轴), y_10bit (0..1023), x_norm, y_norm。
  </footer>
</div>
</body>
</html>
"""
    (repo_root / "index.html").write_text(page, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="解出 ZVLOOK01 滤镜包内的每条曲线")
    ap.add_argument("bundle", type=Path, help="ZVLOOK01 .bin 文件")
    ap.add_argument("curves_dir", type=Path, help="曲线输出目录（如 zvlook-curves/curves）")
    ap.add_argument("--repo-root", type=Path, default=None, help="README.md/index.html 输出目录（默认 curves 上一级）")
    args = ap.parse_args()

    data = args.bundle.read_bytes()
    bundle = parse_bundle(data, source_name=args.bundle.name)
    out_dir = args.curves_dir
    repo_root = args.repo_root or out_dir.parent
    csv_files = write_csvs(bundle, out_dir)
    json_files = write_jsons(bundle, out_dir)
    write_menu(bundle, csv_files, json_files, repo_root)
    print(f"OK: {bundle['source']['count']} 条曲线 -> {out_dir}（CSV {len(csv_files)} 个，JSON {len(json_files)} 个）")
    print(f"    菜单 -> {repo_root / 'README.md'} / {repo_root / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())