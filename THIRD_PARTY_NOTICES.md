# Third-Party Notices

`momo uta` 原创代码与文档使用 MIT License（见 `LICENSE`）。
本文件由 `scripts/collect_licenses.py` 生成，列出当前随 `/Applications` 版 app 分发的第三方软件与数据；
完整许可证文本位于 `licenses/`（app 内为 `Contents/Resources/licenses/`）。
若本文件与具体许可证文本冲突，以许可证原文为准。

## 数据与内容（Data）

- **JMdict 派生表**：`data/tables/jmdict_*.json` 来自 EDRDG 的 JMdict，按 **CC BY-SA 4.0** 使用；
  署名与修改说明见 `data/tables/NOTICE.md`，许可全文见 `data/tables/LICENSE-CC-BY-SA-4.0.txt`。
  This software uses the JMdict dictionary files, which are the property of the Electronic Dictionary
  Research and Development Group (EDRDG), and are used in conformance with the Group's licence (CC BY-SA 4.0).
  See <https://www.edrdg.org/edrdg/licence.html>.
- **读音统计**：`data/corpus/ndl_reading_stats.json` 由 NDL 青空文庫コーパス的频次数据与 JMdict 派生表生成，来源见 `data/corpus/NOTICE.md`。
- **Aozora 评测数据**（仅仓库，不随 app 分发）：`eval/gold/gold.jsonl`、`plain.txt` 来自青空文庫公有领域文本，书目元数据按 CC BY 4.0；见 `eval/gold/NOTICE.md`。
- **Uta-Net 歌词评测数据**：不在本仓库/发行包中分发；仅存在于本地开发环境。

## 随包 Python 组件

| 组件 | 版本 | 许可证 | 来源 | 许可文本 |
|---|---|---|---|---|
| anyio | 4.16.0 | MIT | <https://pypi.org/project/anyio/> | `packaging/licenses/anyio/` |
| bottle | 0.13.4 | MIT | <https://pypi.org/project/bottle/> | `packaging/licenses/bottle/` |
| certifi | 2026.10.23 | MPL-2.0 | <https://pypi.org/project/certifi/> | `packaging/licenses/certifi/` |
| charset-normalizer | 3.5.2 | MIT | <https://pypi.org/project/charset-normalizer/> | `packaging/licenses/charset-normalizer/` |
| click | 8.5.1 | BSD-3-Clause | <https://pypi.org/project/click/> | `packaging/licenses/click/` |
| demucs | 4.1.0 | MIT | <https://pypi.org/project/demucs/> | `packaging/licenses/demucs/` |
| einops | 0.8.2 | MIT | <https://pypi.org/project/einops/> | `packaging/licenses/einops/` |
| filelock | 4.2.12 | MIT | <https://pypi.org/project/filelock/> | `packaging/licenses/filelock/` |
| fsspec | 2026.9.0 | BSD-3-Clause | <https://pypi.org/project/fsspec/> | `packaging/licenses/fsspec/` |
| h11 | 0.16.0 | MIT | <https://pypi.org/project/h11/> | `packaging/licenses/h11/` |
| hf-xet | 1.8.0 | Apache-2.0 | <https://pypi.org/project/hf-xet/> | `packaging/licenses/hf-xet/` |
| httpcore2 | 2.16.2 | BSD-3-Clause | <https://pypi.org/project/httpcore2/> | `packaging/licenses/httpcore2/` |
| httpx2 | 2.16.2 | BSD-3-Clause | <https://pypi.org/project/httpx2/> | `packaging/licenses/httpx2/` |
| huggingface_hub | 2.4.0 | Apache-2.0 | <https://pypi.org/project/huggingface_hub/> | `packaging/licenses/huggingface-hub/` |
| idna | 3.20 | BSD-3-Clause | <https://pypi.org/project/idna/> | `packaging/licenses/idna/` |
| Jinja2 | 3.1.6 | BSD License | <https://pypi.org/project/Jinja2/> | `packaging/licenses/jinja2/` |
| julius | 0.2.8 | MIT License | <https://pypi.org/project/julius/> | `packaging/licenses/julius/` |
| lameenc | 1.9.0 | LGPL-3.0-or-later | <https://pypi.org/project/lameenc/> | `packaging/licenses/lameenc/` |
| MarkupSafe | 3.0.4 | BSD-3-Clause | <https://pypi.org/project/MarkupSafe/> | `packaging/licenses/markupsafe/` |
| mpmath | 1.3.0 | BSD | <https://pypi.org/project/mpmath/> | `packaging/licenses/mpmath/` |
| networkx | 3.7 | BSD-3-Clause | <https://pypi.org/project/networkx/> | `packaging/licenses/networkx/` |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | <https://pypi.org/project/numpy/> | `packaging/licenses/numpy/` |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | <https://pypi.org/project/packaging/> | `packaging/licenses/packaging/` |
| proxy_tools | 0.1.0 | MIT | <https://pypi.org/project/proxy_tools/> | `packaging/licenses/proxy-tools/` |
| pyobjc-core | 13.0 | MIT | <https://pypi.org/project/pyobjc-core/> | `packaging/licenses/pyobjc-core/` |
| pyobjc-framework-Cocoa | 13.0 | MIT | <https://pypi.org/project/pyobjc-framework-Cocoa/> | `packaging/licenses/pyobjc-framework-cocoa/` |
| pyobjc-framework-UniformTypeIdentifiers | 13.0 | MIT | <https://pypi.org/project/pyobjc-framework-UniformTypeIdentifiers/> | `packaging/licenses/pyobjc-framework-uniformtypeidentifiers/` |
| pyobjc-framework-WebKit | 13.0 | MIT | <https://pypi.org/project/pyobjc-framework-WebKit/> | `packaging/licenses/pyobjc-framework-webkit/` |
| pywebview | 6.2.1 | BSD-3-Clause | <https://pypi.org/project/pywebview/> | `packaging/licenses/pywebview/` |
| PyYAML | 6.0.3 | MIT | <https://pypi.org/project/PyYAML/> | `packaging/licenses/pyyaml/` |
| requests | 2.34.2 | Apache-2.0 | <https://pypi.org/project/requests/> | `packaging/licenses/requests/` |
| safetensors | 0.8.0 | Apache-2.0 | <https://pypi.org/project/safetensors/> | `packaging/licenses/safetensors/` |
| setuptools | 84.2.1 | MIT | <https://pypi.org/project/setuptools/> | `packaging/licenses/setuptools/` |
| sphn | 0.2.1 | Apache-2.0 | <https://pypi.org/project/sphn/> | `packaging/licenses/sphn/` |
| sudachidict-core | 20261015 | Apache-2.0 | <https://pypi.org/project/sudachidict-core/> | `packaging/licenses/sudachidict-core/` |
| SudachiPy | 0.7.0 | Apache-2.0 | <https://pypi.org/project/SudachiPy/> | `packaging/licenses/sudachipy/` |
| sympy | 1.14.0 | BSD | <https://pypi.org/project/sympy/> | `packaging/licenses/sympy/` |
| tinytag | 2.3.4 | MIT | <https://pypi.org/project/tinytag/> | `packaging/licenses/tinytag/` |
| torch | 2.15.0 | Apache-2.0 AND BSD-2-Clause AND BSD-3-Clause AND MIT AND others (see license files) | <https://pypi.org/project/torch/> | `packaging/licenses/torch/` |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | <https://pypi.org/project/tqdm/> | `packaging/licenses/tqdm/` |
| truststore | 0.10.5 | MIT | <https://pypi.org/project/truststore/> | `packaging/licenses/truststore/` |
| typing_extensions | 4.16.0 | PSF-2.0 | <https://pypi.org/project/typing_extensions/> | `packaging/licenses/typing-extensions/` |
| urllib3 | 2.8.0 | MIT | <https://pypi.org/project/urllib3/> | `packaging/licenses/urllib3/` |

注：`torch`、`numpy` 等组件的许可证目录包含其上游第三方许可文本；
`lameenc` 为 LGPL-3.0-or-later，以动态库（`.so`）形式随 demucs 使用，未修改其源码；
`certifi` 与 `tqdm` 含 MPL-2.0 组件，对应源文件可从上游获取；
`tinytag` 为 MIT 许可（用于只读音频时长）；本版本不再包含 GPL 的 `mutagen`。

## Native / 系统库

| 组件 | 版本 | 许可证 | 来源 | 许可文本 |
|---|---|---|---|---|
| Python (CPython) | 3.11 / 3.13 | PSF-2.0 | <https://www.python.org/> | `packaging/licenses/native/python/` |
| PyInstaller bootloader | 6.22.3 | GPL-2.0-or-later with bootloader exception | <https://pyinstaller.org/> | `packaging/licenses/native/pyinstaller/` |
| OpenSSL | 3.5.9 | Apache-2.0 | <https://www.openssl.org/> | `packaging/licenses/native/openssl/` |
| LLVM libomp | bundled with torch | Apache-2.0 WITH LLVM-exception | <https://openmp.llvm.org/> | `packaging/licenses/native/libomp/` |
| liblzma (XZ Utils) | 5.x | 0BSD | <https://tukaani.org/xz/> | `packaging/licenses/native/liblzma/` |
| SQLite | bundled with Python | Public Domain | <https://www.sqlite.org/> | `packaging/licenses/native/sqlite/` |
| libmpdec | bundled with Python | BSD-2-Clause | <https://github.com/python/cpython/tree/3.13/Modules/_decimal/libmpdec> | `packaging/licenses/native/libmpdec/` |

PyInstaller 以 GPL-2.0-or-later 的 bootloader exception 分发；其 COPYING 文本已包含在 `licenses/native/pyinstaller/`。
Apple 系统框架（AppKit/Foundation/WebKit 等）由 macOS 提供，不在本清单内重新分发。

## 历史版本说明

v1.6.x–v1.7.4 的旧 DMG 在本通知机制建立前发布，仍包含 JMdict 派生表、`mutagen`（GPL-2.0-or-later）与 `lameenc`（LGPL-3.0-or-later）；
这些旧资产未重建/未删除，历史版本请结合当前仓库与上表理解其许可与源码获取方式。
