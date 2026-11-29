#!/usr/bin/env python3
"""SoundTouch vs AVAudioUnitTimePitch A/B 听感实验。

不接入 momo uta 播放器，只生成可试听的 WAV 和 report.html。

用法：
  .venv/bin/python experiments/native-timepitch/run.py \
    --input "$HOME/Music/网易云音乐/YOASOBI - 群青.mp3" \
    --start 30 --seconds 20 --speed 0.8 --key 0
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


def report(rows: list[dict], src: Path, start: float, speed: float, key: int) -> None:
    def href(p: Path) -> str:
        return html.escape(p.relative_to(ROOT).as_posix())

    table = "".join(
        "<tr>"
        f"<td>{html.escape(r['label'])}</td>"
        f"<td>{r['duration']:.3f}s</td>"
        f"<td>{r['elapsed']:.3f}s</td>"
        f"<td>{r['rate']}</td>"
        "</tr>" for r in rows)
    players = "".join(
        f"<h2>{html.escape(r['label'])}</h2>"
        f"<audio controls preload=\"metadata\" src=\"{href(r['file'])}\"></audio>"
        for r in rows)
    doc = f"""<!doctype html>
<meta charset="utf-8">
<title>SoundTouch vs AVAudioUnitTimePitch</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,sans-serif;max-width:980px;
margin:40px auto;padding:0 20px;line-height:1.5;color:#222}}
h1{{margin-bottom:4px}} .muted{{color:#777}}
audio{{width:100%;max-width:700px;margin:8px 0 20px}}
table{{border-collapse:collapse;width:100%;margin:18px 0}}
th,td{{border-bottom:1px solid #ddd;padding:8px;text-align:left}}
th{{background:#f6f6f6}}
</style>
<h1>SoundTouch vs AVAudioUnitTimePitch</h1>
<p class="muted">源：{html.escape(src.name)} · 片段：{start:.1f}s 起 ·
速度：{speed:.2f}× · key：{key:+d}</p>
<p>先听原曲，再对比下面两条。建议用同一副耳机，重点听人声齿音、瞬态、低频和变调自然度。</p>
<table><tr><th>版本</th><th>时长</th><th>处理耗时</th><th>采样率</th></tr>{table}</table>
{players}
"""
    (ROOT / "report.html").write_text(doc, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, type=Path)
    ap.add_argument("--start", type=float, default=30)
    ap.add_argument("--seconds", type=float, default=20)
    ap.add_argument("--speed", type=float, default=0.8)
    ap.add_argument("--key", type=int, default=0)
    args = ap.parse_args()
    if not args.input.is_file():
        raise SystemExit(f"输入不存在：{args.input}")
    if not (ROOT / "render").is_file():
        raise SystemExit("先运行 ./experiments/native-timepitch/build.sh")
    if args.speed <= 0:
        raise SystemExit("speed 必须大于 0")

    original = make_excerpt(args.input, args.start, args.seconds)
    rows = []
    for label, fn, file in (
        ("原曲片段", None, original),
        ("SoundTouch", soundtouch, None),
        ("AVAudioUnitTimePitch", native, None),
    ):
        if fn is None:
            file = original
            timing = {"elapsed": 0.0}
        else:
            t0 = time.perf_counter()
            file = fn(original, args.speed, args.key)
            timing = {"elapsed": time.perf_counter() - t0}
        info = wav_info(file)
        rows.append({"label": label, "file": file, **timing, **info})

    (ROOT / "metrics.json").write_text(
        json.dumps({"source": str(args.input), "start": args.start,
                    "seconds": args.seconds, "speed": args.speed,
                    "key": args.key, "rows": [
                        {**r, "file": r["file"].name} for r in rows]},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    report(rows, args.input, args.start, args.speed, args.key)
    print(f"报告：{ROOT / 'report.html'}")
    print(f"输出：{OUT}")


if __name__ == "__main__":
    main()
