#!/usr/bin/env python3
"""SoundTouch vs AVAudioUnitTimePitch A/B 听感实验。

不接入 momo uta 播放器，只生成可试听的 WAV 和 report.html。

用法：
  .venv/bin/python experiments/native-timepitch/run.py \
    --input "$HOME/Music/网易云音乐/YOASOBI - 群青.mp3" \
    --start 30 --seconds 20

默认测试：
  0.65× / key 0
  0.80× / key 0
  1.25× / key 0
  1.00× / key -4
  1.00× / key -2
  1.00× / key +2
  1.00× / key +4
"""
from __future__ import annotations

import argparse
import html
import json
import json as jsonlib
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
DEFAULT_CASES = ("0.65:0", "0.80:0", "1.25:0", "1.00:-4", "1.00:-2", "1.00:2", "1.00:4")


def run(cmd: list[str], label: str) -> dict:
    t0 = time.perf_counter()
    p = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = time.perf_counter() - t0
    if p.returncode:
        raise SystemExit(f"{label} 失败（{p.returncode}）\n{p.stderr[-2000:]}")
    return {"elapsed": elapsed}


def wav_info(path: Path) -> dict:
    # AVAudioFile 写出的 WAV 头可能还没有最终 frame 数，用 ffprobe 读实际时长。
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=sample_rate,channels:format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"ffprobe 失败：{path}\n{p.stderr[-1000:]}")
    data = jsonlib.loads(p.stdout or "{}")
    stream = (data.get("streams") or [{}])[0]
    return {"duration": float((data.get("format") or {}).get("duration") or 0),
            "rate": int(stream.get("sample_rate") or 0),
            "channels": int(stream.get("channels") or 0),
            "bytes": path.stat().st_size}


def make_excerpt(src: Path, start: float, seconds: float) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    dst = OUT / "original.wav"
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-ss", str(start), "-t", str(seconds), "-i", str(src),
         "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(dst)], "ffmpeg")
    return dst


def soundtouch(src: Path, speed: float, key: int) -> Path:
    dst = OUT / f"soundtouch-{speed:.2f}-{key:+d}.wav"
    cmd = ["soundstretch", str(src), str(dst), f"-tempo={round((speed - 1) * 100, 4)}"]
    if key:
        cmd.append(f"-pitch={key}")
    run(cmd, "soundstretch")
    return dst


def native(src: Path, speed: float, key: int) -> Path:
    dst = OUT / f"native-timepitch-{speed:.2f}-{key:+d}.wav"
    run([str(ROOT / "render"), str(src), str(dst), str(speed), str(key)], "TimePitch")
    return dst


def parse_cases(raw: list[str]) -> list[tuple[float, int]]:
    cases = []
    for item in raw:
        try:
            speed_s, key_s = item.split(":", 1)
            speed, key = float(speed_s), int(key_s)
        except (ValueError, TypeError):
            raise SystemExit(f"case 格式应为 speed:key，例如 0.8:0：{item}")
        if speed <= 0:
            raise SystemExit(f"speed 必须大于 0：{item}")
        if not -12 <= key <= 12:
            raise SystemExit(f"key 超出范围：{item}")
        cases.append((speed, key))
    return cases


def render_case(original: Path, speed: float, key: int) -> dict:
    st_file = soundtouch(original, speed, key)
    st_info = wav_info(st_file)
    st_elapsed = 0.0
    tp_file = native(original, speed, key)
    tp_info = wav_info(tp_file)
    return {
        "speed": speed, "key": key,
        "soundtouch": {"file": st_file, **st_info},
        "native": {"file": tp_file, **tp_info},
    }


def report(cases: list[dict], original: Path, src: Path, start: float) -> None:
    def href(p: Path) -> str:
        return html.escape(p.relative_to(ROOT).as_posix())

    def label(case: dict) -> str:
        return f"{case['speed']:.2f}× · key {case['key']:+d}"

    table = "".join(
        "<tr>"
        f"<td>{html.escape(label(c))}</td>"
        f"<td>{c['soundtouch']['duration']:.3f}s</td>"
        f"<td>{c['native']['duration']:.3f}s</td>"
        "</tr>" for c in cases)
    sections = [
        f"<h2>原曲片段</h2>"
        f"<audio controls preload=\"metadata\" src=\"{href(original)}\"></audio>"
    ]
    for c in cases:
        sections.append(f"<h2>{html.escape(label(c))}</h2>")
        sections.append("<h3>SoundTouch</h3>")
        sections.append(f"<audio controls preload=\"metadata\" src=\"{href(c['soundtouch']['file'])}\"></audio>")
        sections.append("<h3>AVAudioUnitTimePitch</h3>")
        sections.append(f"<audio controls preload=\"metadata\" src=\"{href(c['native']['file'])}\"></audio>")
    doc = f"""<!doctype html>
<meta charset="utf-8">
<title>SoundTouch vs AVAudioUnitTimePitch</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,sans-serif;max-width:980px;
margin:40px auto;padding:0 20px;line-height:1.5;color:#222}}
h1{{margin-bottom:4px}} h2{{margin-top:36px;border-top:1px solid #ddd;padding-top:20px}}
h3{{margin:10px 0 4px;font-size:14px;color:#666}}
.muted{{color:#777}}
audio{{width:100%;max-width:700px;margin:4px 0 12px}}
table{{border-collapse:collapse;width:100%;margin:18px 0}}
th,td{{border-bottom:1px solid #ddd;padding:8px;text-align:left}}
th{{background:#f6f6f6}}
</style>
<h1>SoundTouch vs AVAudioUnitTimePitch</h1>
<p class="muted">源：{html.escape(src.name)} · 片段：{start:.1f}s 起</p>
<p>先听原曲，再按速度/key 对比。建议同一副耳机，重点听人声齿音、瞬态、低频和变调自然度。
TimePitch 末尾有约 0.5s 渲染尾巴。</p>
<table><tr><th>case</th><th>SoundTouch</th><th>TimePitch</th></tr>{table}</table>
{''.join(sections)}
"""
    (ROOT / "report.html").write_text(doc, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, type=Path)
    ap.add_argument("--start", type=float, default=30)
    ap.add_argument("--seconds", type=float, default=20)
    ap.add_argument("--cases", nargs="+", default=list(DEFAULT_CASES),
                    help="speed:key，例如 0.8:0 1.0:-2")
    args = ap.parse_args()
    if not args.input.is_file():
        raise SystemExit(f"输入不存在：{args.input}")
    if not (ROOT / "render").is_file():
        raise SystemExit("先运行 ./experiments/native-timepitch/build.sh")

    original = make_excerpt(args.input, args.start, args.seconds)
    cases = []
    for speed, key in parse_cases(args.cases):
        cases.append(render_case(original, speed, key))

    (ROOT / "metrics.json").write_text(
        json.dumps({"source": str(args.input), "start": args.start,
                    "seconds": args.seconds, "cases": [
                        {"speed": c["speed"], "key": c["key"],
                         "soundtouch": {**c["soundtouch"], "file": c["soundtouch"]["file"].name},
                         "native": {**c["native"], "file": c["native"]["file"].name}}
                        for c in cases]},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    report(cases, original, args.input, args.start)
    print(f"报告：{ROOT / 'report.html'}")
    print(f"输出：{OUT}")


if __name__ == "__main__":
    main()
