#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描 packs/ 下的 ZVLOOK01 整包，生成「整包下载」菜单页 index.html 与 README.md。

用法：
    python build_site.py [站点根目录，默认本脚本上一级]

每个 packs/*.bin 就是一个完整滤镜包（1..18 条），网页只提供整包下载（不拆单条）。
"""
from __future__ import annotations

import hashlib
import html
import json
import struct
import sys
import zlib
from pathlib import Path

MAGIC = b"ZVLOOK01"
ENTRY_SIZE = 2156
HEADER_SIZE = 20
GRID_MASK = 0x007F7F7F

# 每个整包的展示信息（按文件名主干匹配）
PACK_META = {
    "VSCO1": {
        "title": "VSCO 1 · 经典负片与黑白",
        "desc": "Kodak Gold / Portra、Fuji Superia、Ilford HP5、TRI-X 等 18 条经典负片与黑白。",
        "color": "#ffb85c",
    },
    "VSCO2": {
        "title": "VSCO 2 · 人像负片 / 宝丽来 / 反转片",
        "desc": "Portra 400 系列、Polaroid 690/669、Fuji Astia / Provia / Velvia 等人像与反转片 18 条。",
        "color": "#ff8f9a",
    },
    "VSCO3": {
        "title": "VSCO 3 · 反转片精选",
        "desc": "Kodak E200 / E100G / E100VS、Fuji Velvia / Provia / Astia 等 10 条反转片。",
        "color": "#7cf29a",
    },
    "VSCO4": {
        "title": "VSCO 4 · 消费负片与宝丽来",
        "desc": "Agfa Vista、Kodak Ektar / Gold / UltraMax、Polaroid、灯光片等 18 条。",
        "color": "#6ecbff",
    },
    "VSCO5": {
        "title": "VSCO 5 · 经典负片与灯光片",
        "desc": "Agfa Ultra / Optima、Portra 100T、Ektachrome 64T、Sensia 等 18 条。",
        "color": "#c39bff",
    },
}

DEFAULT_COLOR = "#4cc2ff"


def parse_bundle(data: bytes) -> dict:
    if len(data) < HEADER_SIZE + 4 or data[:8] != MAGIC:
        raise ValueError("不是 ZVLOOK01 滤镜包（magic 不匹配）")
    _, version, count, entry_size = struct.unpack_from("<8sIII", data, 0)
    if version != 1 or entry_size != ENTRY_SIZE:
        raise ValueError(f"不支持的版本/条目尺寸: version={version} entry_size={entry_size}")
    if count < 1 or count > 18:
        raise ValueError(f"滤镜数量 {count} 超出 1..18")
    expect = HEADER_SIZE + count * ENTRY_SIZE + 4
    if len(data) != expect:
        raise ValueError(f"长度 {len(data)} != 期望 {expect}")
    file_crc = struct.unpack_from("<I", data, len(data) - 4)[0]
    calc = zlib.crc32(data[:-4]) & 0xFFFFFFFF
    if file_crc != calc:
        raise ValueError(f"整包 CRC32 不符: 存 0x{file_crc:08x} 算 0x{calc:08x}")
    looks = []
    for i in range(count):
        off = HEADER_SIZE + i * ENTRY_SIZE
        e = data[off:off + ENTRY_SIZE]
        stored = struct.unpack_from("<I", e, 2152)[0]
        if stored != (zlib.crc32(e[:2152]) & 0xFFFFFFFF):
            raise ValueError(f"第 {i + 1} 条 CRC32 不符")
        look_id = e[0:32].split(b"\0", 1)[0].decode("utf-8")
        name = e[32:96].split(b"\0", 1)[0].decode("utf-8")
        revision, flags = struct.unpack_from("<II", e, 96)
        gamma = struct.unpack_from("<96I", e, 148)
        grid = struct.unpack_from("<405I", e, 532)
        if any(v > 1023 for v in gamma) or any(gamma[j] > gamma[j + 1] for j in range(95)):
            raise ValueError(f"{look_id}: gamma96 非法")
        if any(w & ~GRID_MASK for w in grid):
            raise ValueError(f"{look_id}: grid 保留位非 0")
        looks.append({"id": look_id, "name": name, "revision": revision, "grid": bool(flags & 1)})
    return {"count": count, "file_crc32": f"0x{file_crc:08x}", "looks": looks}


def collect(root: Path) -> list[dict]:
    packs = []
    for p in sorted((root / "packs").glob("*.bin"), key=lambda x: (x.stem.upper(), x.name)):
        data = p.read_bytes()
        info = parse_bundle(data)
        stem = p.stem
        meta = PACK_META.get(stem, {})
        packs.append({
            "stem": stem,
            "file": p.name,
            "path": f"packs/{p.name}",
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "file_crc32": info["file_crc32"],
            "count": info["count"],
            "looks": info["looks"],
            "title": meta.get("title") or stem,
            "desc": meta.get("desc", ""),
            "color": meta.get("color", DEFAULT_COLOR),
        })
    if not packs:
        raise SystemExit("packs/ 下没有 .bin")
    return packs


def render_html(packs: list[dict], today: str) -> str:
    total_looks = sum(p["count"] for p in packs)
    total_bytes = sum(p["size"] for p in packs)
    cards = []
    for idx, p in enumerate(packs, 1):
        chips = "".join(
            f'<li><span class="n">{i:02d}</span><span class="nm">{html.escape(lk["name"])}</span>'
            + ("" if lk["grid"] else '<span class="ng" title="无 405 残差网格">纯矩阵</span>')
            + "</li>"
            for i, lk in enumerate(p["looks"], 1)
        )
        cards.append(f'''
    <article class="card" id="{html.escape(p['stem'])}" style="--pc:{p['color']}">
      <div class="card-top">
        <div class="badge">{idx}</div>
        <div class="title">
          <h2>{html.escape(p['title'])}</h2>
          <code>{html.escape(p['file'])}</code>
        </div>
        <div class="count"><b>{p['count']}</b><span>条滤镜</span></div>
      </div>
      <p class="desc">{html.escape(p['desc'])}</p>
      <div class="tags">
        <span class="tag on">整包 · {p['count']} 条合一</span>
        <span class="tag">{p['size']:,} B</span>
        <span class="tag">CRC {p['file_crc32']}</span>
        <span class="tag">ZVLOOK01 v1</span>
      </div>
      <ol class="looks">{chips}</ol>
      <div class="dl">
        <a class="btn primary" href="{html.escape(p['path'])}" download="{html.escape(p['file'])}">⬇ 下载整包 {html.escape(p['file'])}（{p['size']:,} B · {p['count']} 条）</a>
      </div>
      <p class="sha" title="SHA-256">sha256: {p['sha256']}</p>
    </article>''')
    return f'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VSCO 1–5 · SD 卡直读整包下载</title>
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
  .summary {{ display:flex; flex-wrap:wrap; gap:10px; margin:18px 0 24px; }}
  .pill {{ display:inline-flex; align-items:center; gap:6px; padding:6px 12px; border-radius:999px; background:var(--panel); border:1px solid var(--line); font-size:13px; color:var(--dim); }}
  .pill b {{ color:var(--txt); }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(340px,1fr)); gap:16px; }}
  .card {{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:16px; display:flex; flex-direction:column; gap:12px; }}
  .card-top {{ display:flex; align-items:center; gap:12px; }}
  .badge {{ font:800 16px/1 ui-monospace,Consolas,monospace; color:#08131a; background:var(--pc); border-radius:10px; padding:10px 11px; }}
  .title {{ min-width:0; flex:1; }}
  .title h2 {{ margin:0; font-size:16.5px; }}
  .title code {{ color:var(--dim); font-size:12px; }}
  .count {{ text-align:center; color:var(--dim); font-size:11px; line-height:1.2; }}
  .count b {{ display:block; color:var(--pc); font-size:22px; }}
  .desc {{ margin:0; color:#b7c3cf; font-size:13px; min-height:38px; }}
  .tags {{ display:flex; gap:6px; flex-wrap:wrap; }}
  .tag {{ font-size:11px; padding:2px 8px; border-radius:999px; border:1px solid var(--line); color:var(--dim); }}
  .tag.on {{ border-color:#2e6b4a; color:var(--acc2); }}
  .looks {{ list-style:none; margin:0; padding:10px 12px; background:#0b0e12; border:1px solid var(--line); border-radius:10px;
            display:grid; grid-template-columns:1fr; gap:4px 14px; font-size:12.5px; }}
  .looks li {{ display:flex; align-items:baseline; gap:7px; min-width:0; color:#cfd8e3; }}
  .looks .n {{ color:#5e6b7a; font:11px/1 ui-monospace,Consolas,monospace; flex:none; }}
  .looks .nm {{ overflow-wrap:anywhere; }}
  .looks .ng {{ margin-left:auto; flex:none; font-size:10px; color:#8b98a8; border:1px solid var(--line); border-radius:999px; padding:0 6px; }}
  .dl {{ display:flex; gap:8px; flex-wrap:wrap; margin-top:auto; }}
  .btn {{ display:inline-flex; align-items:center; justify-content:center; gap:6px; padding:10px 14px; border-radius:10px;
          border:1px solid var(--line); background:#1b222b; color:var(--txt); text-decoration:none; font-size:13.5px; }}
  .btn:hover {{ border-color:var(--pc,var(--acc)); color:var(--pc,var(--acc)); }}
  .btn.primary {{ width:100%; background:var(--pc,var(--acc)); border-color:var(--pc,var(--acc)); color:#07131b; font-weight:700; }}
  .btn.primary:hover {{ filter:brightness(1.1); color:#07131b; }}
  .sha {{ margin:0; color:#64707e; font:10.5px/1.4 ui-monospace,Consolas,monospace; word-break:break-all; }}
  footer {{ margin-top:26px; color:var(--dim); font-size:12.5px; border-top:1px solid var(--line); padding-top:14px; }}
  footer code {{ color:#b7c3cf; word-break:break-all; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>VSCO 1–5 · 整包下载</h1>
    <p>共 <b>{len(packs)} 个完整滤镜包</b>，每个 <code>.bin</code> 都是机内 LookPicker 模组可直接读取的 <code>ZVLOOK01</code> 整包——<b>一次下载、一次导入，包内全部滤镜都在</b>（不再拆成单条包）。</p>
    <div class="steps">
      <b>用法：</b>点下方「下载整包」→ 把 <code>.bin</code> 复制到 SD 卡根目录 <code>ZVC\\</code>（没有就新建）→ 插回相机 → <code>MENU → Mods → Look Picker → 导入</code> → 选中包按 OK → 回 <code>滤镜</code> 页切换。
      5 个包可全拷（模组最多扫描 12 个 <code>.bin</code>），也可只拷想要的包；同一个包里的滤镜共享一次导入。
    </div>
  </header>
  <div class="summary">
    <span class="pill"><b>{len(packs)}</b> 个整包</span>
    <span class="pill"><b>{total_looks}</b> 条滤镜（含跨包重复）</span>
    <span class="pill">最大包 <b>18</b> 条</span>
    <span class="pill">合计 <b>{total_bytes:,} B</b></span>
    <span class="pill">RAW 保持原始</span>
  </div>
  <div class="grid">{''.join(cards)}
  </div>
  <footer>
    包格式：<code>ZVLOOK01 v1</code> · 20 B 文件头 + count×2,156 B 记录 + 4 B CRC32 · 整包 CRC 与逐条 CRC 均已校验。
    文件放 <code>ZVC\\</code> 即可，无需改相机系统；滤镜版权归原作者所有，仅供个人使用。
  </footer>
</div>
</body>
</html>
'''


def render_README(packs: list[dict]) -> str:
    rows = []
    for i, p in enumerate(packs, 1):
        rows.append(f"| {i} | **{p['stem']}** | {p['title']} | {p['count']} 条 | {p['size']:,} B | [packs/{p['file']}](packs/{p['file']}) |")
    details = []
    for p in packs:
        names = "、".join(lk["name"] for lk in p["looks"])
        details.append(f"### {p['stem']} · {p['title']}（{p['count']} 条 · {p['size']:,} B）\n\n"
                       f"{p['desc']}\n\n"
                       f"- 下载：[{p['file']}](packs/{p['file']})\n"
                       f"- SHA-256：`{p['sha256']}`\n"
                       f"- 整包 CRC32：`{p['file_crc32']}`\n"
                       f"- 包内滤镜：{names}\n")
    return f"""# VSCO 1–5 · 整包下载（SD 卡直读 `.bin`）

{len(packs)} 个可直接被 A7C LookPicker 模组读取的 `ZVLOOK01` 整包（`.bin`）。**整包下载、整包导入**，不再拆单条。

下载菜单：<https://chanhf.github.io/zvlook-curves/>

| # | 包 | 说明 | 滤镜数 | 大小 | 整包下载 |
|---|----|------|--------|------|----------|
{chr(10).join(rows)}

## 拷到 SD 卡直接用

1. 相机上取卡插电脑，在 SD 卡根目录建 **`ZVC`** 文件夹（已有就跳过）。
2. 把要用的整包 `.bin` 复制进 **`ZVC\\`**（5 个全拷也可以，模组最多列出 12 个 `.bin`）。
3. 插回相机 → `MENU` → `Mods` → **Look Picker** → **导入** 页 → 选中包按 `OK` 热导入。
4. 回到 `滤镜` 页即可在该包内切换全部滤镜（包内顺序即网页列表顺序）。

## 包内容与校验

{chr(10).join(details)}
所有包均为 `ZVLOOK01 v1`：20 B 文件头（magic / version=1 / count / entry_size=2156）+ count×2,156 B 记录 + 4 B 整包 CRC32；整包 CRC 与逐条 CRC 校验通过。网页与 README 由 [tools/build_site.py](tools/build_site.py) 扫描 `packs/` 自动生成。
"""


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    packs = collect(root)
    (root / "index.html").write_text(render_html(packs, ""), encoding="utf-8")
    (root / "README.md").write_text(render_README(packs), encoding="utf-8")
    print(f"wrote {root/'index.html'} / README.md · packs={len(packs)} · looks={sum(p['count'] for p in packs)}")
    for p in packs:
        print(f"  {p['file']} count={p['count']} size={p['size']} sha256={p['sha256'][:16]}…")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
