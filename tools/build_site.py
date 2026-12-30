#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描 packs/ 下的 ZVLOOK01 整包，生成「整包下载」菜单页 index.html、sw.js（离线/秒开缓存）与 README.md。

用法：
    python build_site.py [站点根目录，默认本脚本上一级]

每个 packs/*.bin 就是一个完整滤镜包（1..18 条），网页只提供整包下载（不拆单条）。
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import struct
import sys
import zlib
from pathlib import Path
from urllib.parse import quote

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
        "author": "Evan",
    },
    "VSCO2": {
        "title": "VSCO 2 · 人像负片 / 宝丽来 / 反转片",
        "desc": "Portra 400 系列、Polaroid 690/669、Fuji Astia / Provia / Velvia 等人像与反转片 18 条。",
        "color": "#ff8f9a",
        "author": "Evan",
    },
    "VSCO3": {
        "title": "VSCO 3 · 反转片精选",
        "desc": "Kodak E200 / E100G / E100VS、Fuji Velvia / Provia / Astia 等 10 条反转片。",
        "color": "#7cf29a",
        "author": "Evan",
    },
    "VSCO4": {
        "title": "VSCO 4 · 消费负片与宝丽来",
        "desc": "Agfa Vista、Kodak Ektar / Gold / UltraMax、Polaroid、灯光片等 18 条。",
        "color": "#6ecbff",
        "author": "Evan",
    },
    "VSCO5": {
        "title": "VSCO 5 · 经典负片与灯光片",
        "desc": "Agfa Ultra / Optima、Portra 100T、Ektachrome 64T、Sensia 等 18 条。",
        "color": "#c39bff",
        "author": "Evan",
    },
    "日夜胶卷": {
        "title": "日夜胶卷 · 13 款电影与胶卷模拟",
        "desc": "5207 Daylight / 5219 Tungsten、Portra 400、Gold 200、Ektar 100、Provia 100F 等 13 款日夜胶卷风格。",
        "color": "#ffa94d",
        "author": "小红书：郑星星儿",
    },
    "GLOAM": {
        "title": "GLOAM · 16 款胶片与理光风格",
        "desc": "T3 5205E / 5207 / 5219、GRD 理光正片 / 负片 / 经典 / 黑白、FX、U2 等 16 款。",
        "color": "#a78bfa",
        "author": "小红书：郑星星儿",
    },
    "星星净色集-6款": {
        "title": "星星净色集 · 6 款清透色调",
        "desc": "白瓷 / 晴昼 / 初芽 / 海盐 / 麦光 / 疏云，6 款清透自然的低饱和色彩。",
        "color": "#7dd3fc",
        "author": "小红书：郑星星儿",
    },
    "午饭饭预设1": {
        "title": "午饭饭预设 1 · 夜景 / 人像 18 款",
        "desc": "祖木子弘前车站、抚子天台夜景橙蓝、绮太郎新宿夜景、飞飞陆家嘴落日、思宁逆光焦糖色等 18 款。",
        "color": "#f472b6",
        "author": "午饭饭",
    },
    "午饭饭预设2": {
        "title": "午饭饭预设 2 · 日景 / 逆光 18 款",
        "desc": "飞飞稻田下午、蘑菇兮稻田草莓、罪音子夕阳、二胡丸子东海逆光、沫茉小白云、哑宝银杏侧光等 18 款。",
        "color": "#2dd4bf",
        "author": "午饭饭",
    },
}

DEFAULT_COLOR = "#4cc2ff"
# 整包下载走 jsDelivr CDN 加速直链（源文件仍在仓库 packs/ 下，CDN 从仓库读取）
CDN_BASE = "https://cdn.jsdelivr.net/gh/chanhf/zvlook-curves@main/packs/"
CDN_MIRROR = "https://cdn.jsdmirror.com/gh/chanhf/zvlook-curves@main/packs/"
FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
           "%3Crect width='64' height='64' rx='14' fill='%230f1216'/%3E"
           "%3Ctext x='32' y='45' font-size='36' font-family='sans-serif' font-weight='800' "
           "text-anchor='middle' fill='%234cc2ff'%3EV%3C/text%3E%3C/svg%3E")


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
    order = {k: i for i, k in enumerate(PACK_META)}
    packs = []
    for p in sorted((root / "packs").glob("*.bin"), key=lambda x: (order.get(x.stem, len(order)), x.name)):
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
            "author": meta.get("author", ""),
        })
    if not packs:
        raise SystemExit("packs/ 下没有 .bin")
    return packs


def minify_html(s: str) -> str:
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r">\s+<", "><", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\n\s*", "\n", s)
    return s.strip()


def render_html(packs: list[dict]) -> str:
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
<div class="title"><h2>{html.escape(p['title'])}</h2><code>{html.escape(p['file'])}</code></div>
<div class="count"><b>{p['count']}</b><span>条滤镜</span></div>
</div>
<p class="desc">{html.escape(p['desc'])}</p>
<div class="author">作者：<b>{html.escape(p['author'])}</b></div>
<div class="tags"><span class="tag on">整包 · {p['count']} 条合一</span><span class="tag">{p['size']:,} B</span><span class="tag">CRC {p['file_crc32']}</span><span class="tag">ZVLOOK01 v1</span></div>
<ol class="looks">{chips}</ol>
<div class="dl"><a class="btn primary" href="{CDN_BASE}{quote(p['file'])}" rel="noopener">⬇ 下载 {html.escape(p['file'])}（{p['count']} 条）</a><a class="btn alt" href="{CDN_MIRROR}{quote(p['file'])}" rel="noopener" title="jsDelivr 国内镜像（cdn.jsdmirror.com）">国内<br>镜像</a></div>
<p class="sha" title="SHA-256">sha256: {p['sha256']}</p>
</article>''')
    page = f'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0f1216">
<meta name="description" content="A7C 滤镜包整包下载：VSCO 1–5（作者 Evan）、日夜胶卷 / GLOAM / 星星净色集（作者 小红书：郑星星儿）、午饭饭预设 1–2（作者 午饭饭），ZVLOOK01 .bin，复制到 SD 卡 ZVC 即可被 LookPicker 读取。">
<title>A7C 滤镜包 · SD 卡直读整包下载</title>
<link rel="icon" href="{FAVICON}">
<style>
:root{{--bg:#0f1216;--panel:#171c23;--line:#2a323d;--txt:#e6edf3;--dim:#8b98a8;--acc:#4cc2ff;--acc2:#7cf29a}}
*{{box-sizing:border-box}}
html{{-webkit-text-size-adjust:100%}}
body{{margin:0;padding:28px 20px 60px;background:var(--bg);color:var(--txt);font:15px/1.55 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}}
.wrap{{max-width:1180px;margin:0 auto}}
header h1{{margin:0 0 6px;font-size:26px}}
header p{{margin:0;color:var(--dim)}}
.steps{{margin:16px 0 0;padding:12px 16px;background:var(--panel);border:1px solid var(--line);border-radius:12px;color:var(--dim);font-size:13.5px}}
.steps b{{color:var(--txt)}}
.steps code{{color:var(--acc)}}
.summary{{display:flex;flex-wrap:wrap;gap:10px;margin:18px 0 24px}}
.pill{{display:inline-flex;align-items:center;gap:6px;padding:6px 12px;border-radius:999px;background:var(--panel);border:1px solid var(--line);font-size:13px;color:var(--dim)}}
.pill b{{color:var(--txt)}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:16px}}
.card{{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;display:flex;flex-direction:column;gap:12px;content-visibility:auto;contain-intrinsic-size:auto 780px}}
.card-top{{display:flex;align-items:center;gap:12px}}
.badge{{font:800 16px/1 ui-monospace,Consolas,monospace;color:#08131a;background:var(--pc);border-radius:10px;padding:10px 11px}}
.title{{min-width:0;flex:1}}
.title h2{{margin:0;font-size:16.5px}}
.title code{{color:var(--dim);font-size:12px}}
.count{{text-align:center;color:var(--dim);font-size:11px;line-height:1.2}}
.count b{{display:block;color:var(--pc);font-size:22px}}
.desc{{margin:0;color:#b7c3cf;font-size:13px;min-height:38px}}
.author{{font-size:12.5px;color:var(--dim)}}
.author b{{color:var(--pc);font-weight:700}}
.tags{{display:flex;gap:6px;flex-wrap:wrap}}
.tag{{font-size:11px;padding:2px 8px;border-radius:999px;border:1px solid var(--line);color:var(--dim)}}
.tag.on{{border-color:#2e6b4a;color:var(--acc2)}}
.looks{{list-style:none;margin:0;padding:10px 12px;background:#0b0e12;border:1px solid var(--line);border-radius:10px;display:grid;grid-template-columns:1fr;gap:4px 14px;font-size:12.5px}}
.looks li{{display:flex;align-items:baseline;gap:7px;min-width:0;color:#cfd8e3}}
.looks .n{{color:#5e6b7a;font:11px/1 ui-monospace,Consolas,monospace;flex:none}}
.looks .nm{{overflow-wrap:anywhere}}
.looks .ng{{margin-left:auto;flex:none;font-size:10px;color:#8b98a8;border:1px solid var(--line);border-radius:999px;padding:0 6px}}
.dl{{display:flex;gap:8px;flex-wrap:wrap;margin-top:auto}}
.btn{{display:inline-flex;align-items:center;justify-content:center;gap:6px;padding:10px 14px;border-radius:10px;border:1px solid var(--line);background:#1b222b;color:var(--txt);text-decoration:none;font-size:13.5px}}
.btn:hover{{border-color:var(--pc,var(--acc));color:var(--pc,var(--acc))}}
.btn.primary{{flex:1;min-width:0;background:var(--pc,var(--acc));border-color:var(--pc,var(--acc));color:#07131b;font-weight:700}}
.btn.alt{{flex:none;width:54px;padding:6px 4px;font-size:11px;line-height:1.25;text-align:center;color:var(--dim)}}
.btn.primary:hover{{filter:brightness(1.1);color:#07131b}}
.sha{{margin:0;color:#64707e;font:10.5px/1.4 ui-monospace,Consolas,monospace;word-break:break-all}}
footer{{margin-top:26px;color:var(--dim);font-size:12.5px;border-top:1px solid var(--line);padding-top:14px}}
footer code{{color:#b7c3cf;word-break:break-all}}
@media (prefers-reduced-motion:reduce){{*{{transition:none!important}}}}
</style>
</head>
<body>
<div class="wrap">
<header>
<h1>A7C 滤镜包 · 整包下载</h1>
<p>共 <b>{len(packs)} 个完整滤镜包</b>：VSCO 1–5（作者 Evan）、日夜胶卷 / GLOAM / 星星净色集（作者 小红书：郑星星儿）、午饭饭预设 1–2（作者 午饭饭）。每个 <code>.bin</code> 都是机内 LookPicker 模组可直接读取的 <code>ZVLOOK01</code> 整包——<b>一次下载、一次导入，包内全部滤镜都在</b>（不再拆成单条包）。</p>
<div class="steps"><b>用法：</b>点下方「下载整包」（走 jsDelivr CDN 加速直链，国内打不开就用右侧「国内镜像」）→ 把 <code>.bin</code> 复制到 SD 卡根目录 <code>ZVC\\</code>（没有就新建）→ 插回相机 → <code>MENU → Mods → Look Picker → 导入</code> → 选中包按 OK → 回 <code>滤镜</code> 页切换。全部 {len(packs)} 个包可全拷（模组最多扫描 12 个 <code>.bin</code>），也可只拷想要的包；同一个包里的滤镜共享一次导入。</div>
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
<footer>包格式：<code>ZVLOOK01 v1</code> · 20 B 文件头 + count×2,156 B 记录 + 4 B CRC32 · 整包 CRC 与逐条 CRC 均已校验。文件放 <code>ZVC\\</code> 即可，无需改相机系统；下载通过 jsDelivr CDN 加速直链（cdn.jsdelivr.net / 国内镜像 cdn.jsdmirror.com）指向仓库 <code>packs/</code> 原包。滤镜版权归原作者所有（VSCO 1–5：Evan；日夜胶卷 / GLOAM / 星星净色集：小红书：郑星星儿；午饭饭预设 1–2：午饭饭），仅供个人使用。</footer>
</div>
<script>
(() => {{
  const pf = a => {{
    if (!a || a.dataset.pf) return; a.dataset.pf = '1';
    const l = document.createElement('link'); l.rel = 'prefetch'; l.href = a.getAttribute('href'); document.head.appendChild(l);
  }};
  const hit = e => pf(e.target && e.target.closest && e.target.closest('.dl a'));
  document.addEventListener('pointerover', hit, {{ passive: true }});
  document.addEventListener('touchstart', hit, {{ passive: true }});
  document.addEventListener('focusin', hit);
  addEventListener('load', () => {{
    const reg = () => {{ if ('serviceWorker' in navigator) navigator.serviceWorker.register('./sw.js').catch(() => {{}}); }};
    if (window.requestIdleCallback) requestIdleCallback(reg, {{ timeout: 1500 }}); else setTimeout(reg, 900);
  }});
}})();
</script>
</body>
</html>
'''
    return minify_html(page)


def render_sw(version: str) -> str:
    return f"""/* 自动生成：页面缓存秒开 + 整包缓存优先。版本号随页面/包内容变化自动更新。 */
const CACHE = 'zvlook-{version}';
const CORE = ['./', './index.html'];

self.addEventListener('install', e => {{
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(CORE)).then(() => self.skipWaiting()));
}});

self.addEventListener('activate', e => {{
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
}});

self.addEventListener('fetch', e => {{
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (/\\/packs\\/[^/]+\\.bin$/i.test(url.pathname)) {{
    // 整包文件内容不变：命中缓存直接返回，未命中再走网络并回填
    e.respondWith(caches.match(req).then(hit => hit || fetch(req).then(res => {{
      if (res && res.ok) {{ const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)); }}
      return res;
    }})));
    return;
  }}
  // 页面 / 文本：缓存优先秒开，同时后台刷新最新版本
  e.respondWith(caches.match(req).then(hit => {{
    const net = fetch(req).then(res => {{
      if (res && res.ok) {{ const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)); }}
      return res;
    }}).catch(() => hit);
    return hit || net;
  }}));
}});
"""


def render_README(packs: list[dict]) -> str:
    rows = []
    for i, p in enumerate(packs, 1):
        q = quote(p['file'])
        rows.append(f"| {i} | **{p['stem']}** | {p['title']} | {p['author']} | {p['count']} 条 | {p['size']:,} B | [CDN 下载]({CDN_BASE}{q}) · [国内镜像]({CDN_MIRROR}{q}) |")
    details = []
    for p in packs:
        names = "、".join(lk["name"] for lk in p["looks"])
        q = quote(p['file'])
        details.append(f"### {p['stem']} · {p['title']}（{p['count']} 条 · {p['size']:,} B · 作者：{p['author']}）\n\n"
                       f"{p['desc']}\n\n"
                       f"- 作者：{p['author']}\n"
                       f"- 下载（CDN 加速）：{CDN_BASE}{q}（国内镜像：{CDN_MIRROR}{q}）\n"
                       f"- 仓库源文件：[packs/{p['file']}](packs/{q})\n"
                       f"- SHA-256：`{p['sha256']}`\n"
                       f"- 整包 CRC32：`{p['file_crc32']}`\n"
                       f"- 包内滤镜：{names}\n")
    return f"""# A7C 滤镜包 · 整包下载（SD 卡直读 `.bin`）

{len(packs)} 个可直接被 A7C LookPicker 模组读取的 `ZVLOOK01` 整包（`.bin`）：VSCO 1–5（作者 **Evan**）、日夜胶卷 / GLOAM / 星星净色集（作者 **小红书：郑星星儿**）、午饭饭预设 1–2（作者 **午饭饭**）。**整包下载、整包导入**，不再拆单条。

下载菜单：<https://chanhf.github.io/zvlook-curves/>　CDN 总目录：<https://cdn.jsdelivr.net/gh/chanhf/zvlook-curves@main/packs/>

| # | 包 | 说明 | 作者 | 滤镜数 | 大小 | 整包下载 |
|---|----|------|------|--------|------|----------|
{chr(10).join(rows)}

## 拷到 SD 卡直接用

1. 相机上取卡插电脑，在 SD 卡根目录建 **`ZVC`** 文件夹（已有就跳过）。
2. 把要用的整包 `.bin` 复制进 **`ZVC\\`**（{len(packs)} 个全拷也可以，模组最多列出 12 个 `.bin`）。
3. 插回相机 → `MENU` → `Mods` → **Look Picker** → **导入** 页 → 选中包按 `OK` 热导入。
4. 回到 `滤镜` 页即可在该包内切换全部滤镜（包内顺序即网页列表顺序）。

## 包内容与校验

{chr(10).join(details)}
所有包均为 `ZVLOOK01 v1`：20 B 文件头（magic / version=1 / count / entry_size=2156）+ count×2,156 B 记录 + 4 B 整包 CRC32；整包 CRC 与逐条 CRC 校验通过。网页、sw.js 与 README 由 [tools/build_site.py](tools/build_site.py) 扫描 `packs/` 自动生成。

> 加载优化：页面单文件内联、无外部请求、favicon 内联、gzip 后约 3 KB；鼠标悬停或手指按下下载按钮会预取对应整包；Service Worker 会缓存页面与已下载的整包，第二次打开可秒开/离线查看。
"""


def render_index_json(packs: list[dict]) -> str:
    """App「在线滤镜库」直接读取的 manifest（packs/index.json）。
    包含作者/标题/说明/大小/SHA-256 与主/镜像下载地址，避免 App 在 GitHub API 或 raw README 不可达时丢失作者。"""
    items = []
    for p in packs:
        q = quote(p["file"])
        if p["stem"].upper().startswith("VSCO"):
            tags = ["VSCO", "整包"]
        else:
            tags = ([p["author"], "整包"] if p["author"] else ["整包"])
        items.append({
            "name": p["stem"],
            "title": p["title"],
            "description": p["desc"],
            "author": p["author"],
            "file": q,
            "urls": [CDN_BASE + q, CDN_MIRROR + q],
            "size": p["size"],
            "sha256": p["sha256"],
            "tags": tags,
        })
    obj = {
        "name": "A7C 滤镜整包库",
        "description": f"{len(packs)} 个 ZVLOOK01 整包：VSCO 1–5（Evan）、日夜胶卷 / GLOAM / 星星净色集（小红书：郑星星儿）、午饭饭预设 1–2（午饭饭）",
        "updated": "2026-12-30",
        "packs": items,
    }
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    packs = collect(root)
    page = render_html(packs)
    ver = hashlib.sha256(page.encode("utf-8") + b"".join(
        bytes.fromhex(p["sha256"]) for p in packs)).hexdigest()[:10]
    (root / "index.html").write_text(page, encoding="utf-8")
    (root / "sw.js").write_text(render_sw(ver), encoding="utf-8")
    (root / "README.md").write_text(render_README(packs), encoding="utf-8")
    (root / "packs" / "index.json").write_text(render_index_json(packs), encoding="utf-8")
    print(f"wrote {root/'index.html'} ({len(page.encode('utf-8'))} B) / sw.js ({ver}) / README.md / packs/index.json · packs={len(packs)} · looks={sum(p['count'] for p in packs)}")
    for p in packs:
        print(f"  {p['file']} count={p['count']} size={p['size']} sha256={p['sha256'][:16]}…")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())