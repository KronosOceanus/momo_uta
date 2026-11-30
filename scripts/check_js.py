#!/usr/bin/env python3
"""检查播放器的 ESM 入口、静态依赖和演示脚本语法。"""
from __future__ import annotations

import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src" / "momo_player" / "static"
DEMO = ROOT / "src" / "momo_uta_app" / "demo_driver.js"
ENTRY = "app.js"


class PlayerScripts(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.scripts: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            script: dict[str, str | None] = {}
            for name, value in attrs:
                script.setdefault(name, value)
            self.scripts.append(script)


def check_html_entry() -> bool:
    parser = PlayerScripts()
    parser.feed((STATIC / "player.html").read_text(encoding="utf-8"))
    parser.close()
    external = [script for script in parser.scripts if "src" in script]
    modules = [script for script in parser.scripts
               if (script.get("type") or "").strip().lower() == "module"]
    src = f"/static/{ENTRY}"
    if (len(external) == len(modules) == 1
            and external[0] is modules[0]
            and external[0]["src"] == src):
        return True
    print(f'✗ player.html 需要唯一的脚本入口 <script type="module" src="{src}">')
    return False


NODE_CHECK = r"""
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const [staticDir, demo, entry, ...files] = process.argv.slice(1);
const root = fs.realpathSync(staticDir);
const modules = new Map();
// Feature owners share pure helpers or platform adapters, never instantiated owners.
const crossDomain = new Map([
    ["editor/view.js", new Set(["platform/desktop.js"])],
    ["playback/player.js", new Set(["lyrics/timeline.js"])],
    ["shell.js", new Set(["platform/desktop.js"])],
]);
const domain = name => name.split("/")[0];
const legacyNames = /\b(?:NH|featureStateForTests|draftForTests|draftFields)\b/;

function checkSurface(name, source) {
    if (legacyNames.test(source)) throw new Error(`${name}: 禁止旧的共享运行时和测试导出`);
    if (name === entry && /^\s*export\b/m.test(source)) throw new Error(`${name}: 入口不导出运行时`);
    for (const [symbol, owner] of [["MomoApp", "platform/momo-app.js"],
                                  ["__MOMO_DEMO_API__", "platform/demo-api.js"]]) {
        const globalAccess = new RegExp(`\\b(?:window|globalThis)\\s*(?:\\.\\s*${symbol}\\b|\\[\\s*['"]${symbol}['"]\\s*\\])`);
        const definition = new RegExp(`\\bdefineProperty\\s*\\(\\s*[^,]+,\\s*['"]${symbol}['"]`);
        if (name !== owner && (globalAccess.test(source) || definition.test(source))) {
            throw new Error(`${name}: ${symbol} 只能由 ${owner} 实现`);
        }
    }
    if (/\b(?:window|globalThis)\s*(?:\.\s*[$\w]+|\[[^\]\n]+\])\s*=(?!=|>)/.test(source)) {
        throw new Error(`${name}: 不允许直接创建或改写应用全局`);
    }
}

function resolveImport(from, specifier) {
    const relative = specifier.startsWith("./") || specifier.startsWith("../");
    if (!relative || !specifier.endsWith(".js") || /[?#%\\\s]/.test(specifier)) {
        throw new Error(`${from}: ${JSON.stringify(specifier)} 必须是显式的 .js 相对路径`);
    }
    const name = path.posix.join(path.posix.dirname(from), specifier);
    if (name.startsWith("../")) {
        throw new Error(`${from}: ${JSON.stringify(specifier)} 超出 /static/`);
    }
    if (from !== entry && (name === entry ||
        (domain(from) !== domain(name) && !crossDomain.get(from)?.has(name)))) {
        throw new Error(`${from}: 不允许依赖 ${name}，请经组合根传入端口`);
    }
    return name;
}

function loadModule(name, trail = []) {
    const cycleStart = trail.indexOf(name);
    if (cycleStart !== -1) {
        throw new Error(`循环依赖: ${[...trail.slice(cycleStart), name].join(" -> ")}`);
    }
    if (modules.has(name)) return modules.get(name);

    const filename = path.join(root, name);
    if (!fs.existsSync(filename) || !fs.statSync(filename).isFile()) {
        throw new Error(`缺少模块: ${[...trail, name].join(" -> ")}`);
    }
    if (!fs.realpathSync(filename).startsWith(root + path.sep)) {
        throw new Error(`${name}: 文件超出 /static/`);
    }

    const source = fs.readFileSync(filename, "utf8");
    checkSurface(name, source);
    let module;
    try {
        module = new vm.SourceTextModule(source, { identifier: name });
    } catch (error) {
        throw new Error(`${name}: ${error.message}`);
    }
    modules.set(name, module);
    const dependencies = module.moduleRequests?.map(request => request.specifier)
        ?? module.dependencySpecifiers;
    for (const specifier of dependencies) {
        loadModule(resolveImport(name, specifier), [...trail, name]);
    }
    return module;
}

async function check() {
    const demoSource = fs.readFileSync(demo, "utf8");
    if (/\b(?:NH|MomoApp)\b/.test(demoSource)) throw new Error("demo 只能依赖独立演示接口");
    new vm.Script(demoSource, { filename: path.basename(demo) });
    loadModule(entry);
    for (const name of files) {
        if (!modules.has(name)) throw new Error(`${name}: 未接入页面模块图，删除失效的实现`);
    }

    for (const module of modules.values()) {
        if (module.status !== "unlinked") continue;
        try {
            await module.link((specifier, importer, extra) => {
                const name = resolveImport(importer.identifier, specifier);
                if (Object.keys(extra.attributes ?? extra.assert ?? {}).length) {
                    throw new Error(`${importer.identifier}: ${JSON.stringify(specifier)} 不支持导入属性`);
                }
                return modules.get(name);
            });
        } catch (error) {
            throw new Error(`${module.identifier}: ${error.message}`);
        }
    }
}

check().catch(error => {
    console.error(error.stack);
    process.exitCode = 1;
});
"""


def check_javascript() -> bool:
    files = sorted(p.relative_to(STATIC).as_posix() for p in STATIC.rglob("*.js") if p.is_file())
    result = subprocess.run(
        ["node", "--experimental-vm-modules", "--no-warnings", "-e", NODE_CHECK,
         str(STATIC), str(DEMO), ENTRY, *files],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        print(f"✗ {result.stderr.strip()}")
    return result.returncode == 0


def main() -> int:
    try:
        ok = check_html_entry()
        ok &= check_javascript()
    except (OSError, UnicodeError) as error:
        print(f"✗ {error}")
        return 1
    if ok:
        print("前端检查通过")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
