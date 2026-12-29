#!/usr/bin/env python3
"""收集随包第三方许可文本并生成 THIRD_PARTY_NOTICES.md。

清单在 packaging/third_party.json；输出：
  packaging/licenses/<pkg>/...   从已安装发行包复制的 license/copying/notice 文件
  packaging/licenses/<pkg>/SOURCE.txt
  THIRD_PARTY_NOTICES.md         根目录总通知（随 app 打包）

运行：
  .venv/bin/python scripts/collect_licenses.py
"""
from __future__ import annotations

import importlib.metadata as md
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LICENSES = ROOT / "packaging" / "licenses"
MANIFEST = ROOT / "packaging" / "third_party.json"
NOTICE = ROOT / "THIRD_PARTY_NOTICES.md"

LICENSE_OVERRIDES = {
    "sphn": "Apache-2.0",
    "safetensors": "Apache-2.0",
    "tinytag": "MIT",
    "proxy_tools": "MIT",
    "pyobjc-framework-UniformTypeIdentifiers": "MIT",
    "torch": "Apache-2.0 AND BSD-2-Clause AND BSD-3-Clause AND MIT AND others (see license files)",
    "numpy": "BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0",
    "lameenc": "LGPL-3.0-or-later",
    "certifi": "MPL-2.0",
    "tqdm": "MPL-2.0 AND MIT",
    "demucs": "MIT",
    "pywebview": "BSD-3-Clause",
    "SudachiPy": "Apache-2.0",
    "sudachidict-core": "Apache-2.0",
}
OVERRIDE_LICENSE_DIR = {
    "proxy_tools": "manual/proxy_tools-MIT.txt",
    "pyobjc-framework-UniformTypeIdentifiers": "pyobjc-core",
}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def license_label(d) -> str:
    name = d.metadata.get("Name")
    if name in LICENSE_OVERRIDES:
        return LICENSE_OVERRIDES[name]
    value = d.metadata.get("License-Expression") or d.metadata.get("License") or ""
    first = value.strip().splitlines()[0].strip() if value.strip() else ""
    if first and len(first) <= 90:
        return first
    classifiers = [c for c in d.metadata.get_all("Classifier") or [] if c.startswith("License ::")]
    if classifiers:
        return classifiers[0].split("::")[-1].strip()
    return "see license files"


def collect_dist(name: str) -> tuple[str, str, str]:
    d = md.distribution(name)
    version = d.version
    label = license_label(d)
    target = LICENSES / slug(name)
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    override = OVERRIDE_LICENSE_DIR.get(name)
    copied = 0
    if override:
        src = LICENSES / override
        if src.is_dir():
            shutil.copytree(src, target, dirs_exist_ok=True)
            copied = sum(1 for p in target.rglob("*") if p.is_file())
        elif src.is_file():
            shutil.copy2(src, target / "LICENSE.txt")
            copied = 1
    if not copied:
        for f in d.files or []:
            rel = str(f)
            low = rel.lower()
            if not any(k in low for k in ("license", "copying", "notice")):
                continue
            p = Path(d.locate_file(f))
            if not p.is_file():
                continue
            dst = target / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            copied += 1
    source_url = f"https://pypi.org/project/{name}/"
    (target / "SOURCE.txt").write_text(
        f"{name} {version}\nLicense: {label}\nSource: {source_url}\n",
        encoding="utf-8",
    )
    if not copied:
        (target / "LICENSE-NOTE.txt").write_text(
            f"{name} {version} is distributed under {label}.\n"
            f"See {source_url} for the upstream license text.\n",
            encoding="utf-8",
        )
    return version, label, str(target.relative_to(ROOT))


def main() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    rows = []
    for name in manifest["python_packages"]:
        rows.append((name, *collect_dist(name)))
    native_rows = []
    for item in manifest["native"]:
        lic_dir = LICENSES / item["license_dir"]
        if not lic_dir.is_dir() or not any(lic_dir.rglob("*")):
            raise SystemExit(f"native license dir missing/empty: {lic_dir}")
        native_rows.append(item)
    lines = [
        "# Third-Party Notices",
        "",
        "`momo uta` 原创代码与文档使用 MIT License（见 `LICENSE`）。",
        "本文件由 `scripts/collect_licenses.py` 生成，列出当前随 `/Applications` 版 app 分发的第三方软件与数据；",
        "完整许可证文本位于 `licenses/`（app 内为 `Contents/Resources/licenses/`）。",
        "若本文件与具体许可证文本冲突，以许可证原文为准。",
        "",
        "## 数据与内容（Data）",
        "",
        "- **JMdict 派生表**：`data/tables/jmdict_*.json` 来自 EDRDG 的 JMdict，按 **CC BY-SA 4.0** 使用；",
        "  署名与修改说明见 `data/tables/NOTICE.md`，许可全文见 `data/tables/LICENSE-CC-BY-SA-4.0.txt`。",
        "  This software uses the JMdict dictionary files, which are the property of the Electronic Dictionary",
        "  Research and Development Group (EDRDG), and are used in conformance with the Group's licence (CC BY-SA 4.0).",
        "  See <https://www.edrdg.org/edrdg/licence.html>.",
        "- **读音统计**：`data/corpus/ndl_reading_stats.json` 由 NDL 青空文庫コーパス的频次数据与 JMdict 派生表生成，来源见 `data/corpus/NOTICE.md`。",
        "- **Aozora 评测数据**（仅仓库，不随 app 分发）：`eval/gold/gold.jsonl`、`plain.txt` 来自青空文庫公有领域文本，书目元数据按 CC BY 4.0；见 `eval/gold/NOTICE.md`。",
        "- **Uta-Net 歌词评测数据**：不在本仓库/发行包中分发；仅存在于本地开发环境。",
        "",
        "## 随包 Python 组件",
        "",
        "| 组件 | 版本 | 许可证 | 来源 | 许可文本 |",
        "|---|---|---|---|---|",
    ]
    for name, version, label, path in rows:
        lines.append(f"| {name} | {version} | {label} | <https://pypi.org/project/{name}/> | `{path}/` |")
    lines += [
        "",
        "注：`torch`、`numpy` 等组件的许可证目录包含其上游第三方许可文本；",
        "`lameenc` 为 LGPL-3.0-or-later，以动态库（`.so`）形式随 demucs 使用，未修改其源码；",
        "`certifi` 与 `tqdm` 含 MPL-2.0 组件，对应源文件可从上游获取；",
        "`tinytag` 为 MIT 许可（用于只读音频时长）；本版本不再包含 GPL 的 `mutagen`。",
        "",
        "## Native / 系统库",
        "",
        "| 组件 | 版本 | 许可证 | 来源 | 许可文本 |",
        "|---|---|---|---|---|",
    ]
    for item in native_rows:
        lines.append(
            f"| {item['name']} | {item['version']} | {item['license']} | <{item['source']}> | `packaging/licenses/{item['license_dir']}/` |"
        )
    lines += [
        "",
        "PyInstaller 以 GPL-2.0-or-later 的 bootloader exception 分发；其 COPYING 文本已包含在 `licenses/native/pyinstaller/`。",
        "Apple 系统框架（AppKit/Foundation/WebKit 等）由 macOS 提供，不在本清单内重新分发。",
        "",
        "## 历史版本说明",
        "",
        "v1.6.x–v1.7.4 的旧 DMG 在本通知机制建立前发布，仍包含 JMdict 派生表、`mutagen`（GPL-2.0-or-later）与 `lameenc`（LGPL-3.0-or-later）；",
        "这些旧资产未重建/未删除，历史版本请结合当前仓库与上表理解其许可与源码获取方式。",
        "",
    ]
    NOTICE.write_text("\n".join(lines), encoding="utf-8")
    print(f"collected {len(rows)} Python packages, {len(native_rows)} native entries -> {NOTICE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
