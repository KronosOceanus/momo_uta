"""人声分离：VAD 统计与缓存路径（不跑 demucs 本体）。"""
import array
import errno
import json
import os
import subprocess
import sys
import math
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from momo_player.core import vocals
from momo_player.core import vocals as vocals_mod


def _write_wav(path: Path, segments):
    """segments: [(秒数, 振幅)]，16k 单声道。"""
    rate = vocals.SAMPLE_RATE
    frames = array.array("h")
    for sec, amp in segments:
        n = int(sec * rate)
        for i in range(n):
            frames.append(int(amp * 32767 * math.sin(2 * math.pi * 220 * i / rate)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames.tobytes())


def _write_stereo_44k(path: Path):
    rate = 44_100
    frames = array.array("h", [0] * (rate // 10 * 2))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames.tobytes())


class TestVocalStats(unittest.TestCase):
    def test_song_with_vocals_has_high_ratio(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "v.wav"
            _write_wav(p, [(1.0, 0.0), (2.0, 0.5), (1.0, 0.0), (2.0, 0.5)])
            s = vocals.analyze(p)
            self.assertGreater(s["ratio"], 0.3)
            self.assertAlmostEqual(s["duration"], 6.0, delta=0.1)

    def test_silence_has_zero_ratio(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "v.wav"
            _write_wav(p, [(3.0, 0.0)])
            s = vocals.analyze(p)
            self.assertEqual(s["ratio"], 0.0)

    def test_status_none_then_meta(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(vocals, "VOCALS", Path(tmp)):
                uid = "abc123"
                self.assertEqual(vocals.status(uid)["state"], "none")
                d, wav, meta = vocals.paths(uid)
                d.mkdir(parents=True)
                generation = "0123456789abcdef01234567"
                vocals_path = d / f"vocals-{generation}.wav"
                accompaniment_path = d / f"accompaniment-{generation}.wav"
                vocals_path.write_bytes(b"vocals")
                accompaniment_path.write_bytes(b"accompaniment")
                meta.write_text(json.dumps({
                    "schema": 2, "cache_generation": generation,
                    "has_vocals": True, "has_accompaniment": True,
                    "files": {"vocals": vocals_path.name,
                              "accompaniment": accompaniment_path.name},
                    "accompaniment": {"format": "wav", "sample_rate": 44100, "channels": 2},
                    "ratio": 0.4, "duration": 10,
                }))
                st = vocals.status(uid)
                self.assertEqual(st["state"], "done")
                self.assertTrue(st["has_vocals"])

    def test_corrupt_meta_is_reported_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(vocals, "VOCALS", Path(tmp)):
                uid = "corrupt"
                d, _wav, meta = vocals.paths(uid)
                d.mkdir(parents=True)
                meta.write_text("{not json", encoding="utf-8")
                self.assertEqual(vocals.cache_state(uid), "invalid")
                self.assertEqual(vocals.status(uid)["cache_state"], "invalid")

    def test_cleanup_removes_corrupt_meta_so_next_state_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(vocals, "VOCALS", Path(tmp)), \
                 patch.object(vocals, "TMP_ROOT", Path(tmp) / "tmp"), \
                 patch.object(vocals, "_states", {}):
                uid = "corrupt-cleanup"
                d, _wav, meta = vocals.paths(uid)
                d.mkdir(parents=True)
                meta.write_text("{not json", encoding="utf-8")
                self.assertEqual(vocals.cache_state(uid), "invalid")
                vocals.cleanup(protected={uid})
                self.assertFalse(d.exists())
                self.assertEqual(vocals.cache_state(uid), "none")

    def test_installed_checks_spec_without_importing_demucs(self):
        with patch.object(vocals_mod.TOOLS, "find_tool", return_value=None), \
             patch("importlib.util.find_spec", return_value=object()), \
             patch("importlib.import_module", side_effect=AssertionError("must not import")):
            self.assertTrue(vocals_mod.installed())


class TestVocalCancel(unittest.TestCase):
    def test_cancel_queued_task_and_retry_stale_entry_is_ignored(self):
        from queue import Queue
        with tempfile.TemporaryDirectory() as tmp:
            q, states = Queue(), {}
            with patch.object(vocals_mod, "VOCALS", Path(tmp) / "vocals"), \
                 patch.object(vocals_mod, "_queue", q), \
                 patch.object(vocals_mod, "_states", states), \
                 patch.object(vocals_mod, "_start_worker", lambda: None):
                first = vocals_mod.ensure("u-cancel", str(Path(tmp) / "a.mp3"))
                first_ticket = first["ticket"]
                self.assertEqual(first["state"], "queued")
                canceled = vocals_mod.cancel("u-cancel", ticket=first_ticket)
                self.assertEqual(canceled["state"], "canceled")
                # Retry remains queued even when old uid-only work item is consumed.
                retry = vocals_mod.ensure("u-cancel", str(Path(tmp) / "a.mp3"))
                retry_ticket = retry["ticket"]
                self.assertIsNot(first_ticket, retry_ticket)
                stale, audio = q.get_nowait()
                self.assertIs(stale, first_ticket)
                self.assertIs(states["u-cancel"], retry_ticket)
                self.assertEqual(vocals_mod.status("u-cancel", ticket=retry_ticket)["state"], "queued")
                # A delayed cancellation for the old generation cannot cancel retry.
                self.assertEqual(vocals_mod.cancel("u-cancel", ticket=first_ticket)["state"], "canceled")
                self.assertEqual(vocals_mod.status("u-cancel")["state"], "queued")

    def test_canceling_occupies_uid_until_output_cleanup_finishes(self):
        import threading
        from queue import Queue
        with tempfile.TemporaryDirectory() as tmp:
            q, states = Queue(), {}
            process_started, release_process = threading.Event(), threading.Event()
            cleanup_started, release_cleanup = threading.Event(), threading.Event()
            def separate(uid, audio, *, ticket=None):
                process_started.set()
                release_process.wait(2)
                raise vocals_mod.Cancelled()
            def discard(uid):
                cleanup_started.set()
                release_cleanup.wait(2)
            with patch.object(vocals_mod, "VOCALS", Path(tmp) / "vocals"), \
                 patch.object(vocals_mod, "_queue", q), \
                 patch.object(vocals_mod, "_states", states), \
                 patch.object(vocals_mod, "_separate", separate), \
                 patch.object(vocals_mod, "_discard_outputs", discard), \
                 patch.object(vocals_mod, "_start_worker", lambda: threading.Thread(
                     target=vocals_mod._run, daemon=True).start()):
                first = vocals_mod.ensure("uid", "audio")
                ticket = first["ticket"]
                self.assertTrue(process_started.wait(1))
                self.assertEqual(ticket._state["state"], "running")
                vocals_mod.cancel("uid", ticket=ticket)
                release_process.set()
                self.assertTrue(cleanup_started.wait(1))
                self.assertEqual(vocals_mod.status("uid")["state"], "canceling")
                # No widening of the queue and no sharing the canceled generation.
                retry = vocals_mod.ensure("uid", "audio")
                self.assertEqual(retry["state"], "canceling")
                self.assertNotIn("ticket", retry)
                self.assertIs(states["uid"], ticket)
                self.assertTrue(q.empty())
                release_cleanup.set()
                deadline = __import__("time").time() + 2
                while vocals_mod.status("uid")["state"] == "canceling" and __import__("time").time() < deadline:
                    __import__("time").sleep(0.01)
                self.assertEqual(vocals_mod.status("uid")["state"], "canceled")


class TestVocalTimeout(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(vocals_mod.TOOLS, "selected_media_backend", return_value="native"))

    def test_begin_commit_callback_can_reject_before_cache_publish(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def fake_run(cmd, **kwargs):
                if "--two-stems=vocals" in cmd:
                    out = Path(cmd[cmd.index("-o") + 1]) / "model" / "song"
                    out.mkdir(parents=True)
                    (out / "vocals.wav").write_bytes(b"raw")
                    (out / "no_vocals.wav").write_bytes(b"raw accompaniment" * 8)
                else:
                    Path(cmd[-1]).write_bytes(b"converted")
                return type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            source = root / "audio"
            source.touch()
            begin_commit = Mock(return_value=False)
            ticket = vocals_mod.Ticket("commit-rejected", begin_commit=begin_commit)
            with patch.object(vocals_mod, "VOCALS", root / "vocals"), \
                 patch.object(vocals_mod, "TMP_ROOT", root / "tmp" / "vocals"), \
                 patch.object(vocals_mod, "installed", return_value=True), \
                 patch.object(vocals_mod, "_demucs_cmd", return_value=["demucs"]), \
                 patch.object(vocals_mod.TOOLS, "find_tool", return_value="ffmpeg"), \
                 patch.object(vocals_mod.MEDIA, "to_wav", side_effect=lambda _src, dst, **_kw: Path(dst).write_bytes(b"converted")), \
                 patch.object(vocals_mod.MEDIA, "to_mono_16k", side_effect=lambda _src, dst, **_kw: Path(dst).write_bytes(b"converted")), \
                 patch.object(vocals_mod, "_run_process", side_effect=fake_run), \
                  patch.object(vocals_mod.MEDIA, "probe", return_value={
                      "duration": 1.0, "sampleRate": 44100.0, "channels": 2}), \
                 patch.object(vocals_mod, "analyze", return_value={
                     "duration": 1, "ratio": 1, "floor": 0, "threshold": 0
                 }):
                with self.assertRaises(vocals_mod.Cancelled):
                    vocals_mod._separate("commit-rejected", str(source), ticket=ticket)
            begin_commit.assert_called_once_with()
            self.assertFalse((root / "vocals" / "commit-rejected" / "meta.json").exists())
            self.assertFalse((root / "vocals" / "commit-rejected" / "vocals.wav").exists())

    def test_queue_timeout_has_stable_code(self):
        import threading
        import time
        from queue import Queue
        with tempfile.TemporaryDirectory() as tmp:
            q, states = Queue(), {}
            ticket = vocals_mod.Ticket("queued-timeout")
            ticket._queued_at -= 60
            with patch.object(vocals_mod, "VOCALS", Path(tmp) / "vocals"), \
                 patch.object(vocals_mod, "_queue", q), \
                 patch.object(vocals_mod, "_states", states), \
                 patch.object(vocals_mod, "VC", {**vocals_mod.VC, "queue_timeout_s": 0.01}):
                states[ticket._uid] = ticket
                q.put((ticket, "audio"))
                worker = threading.Thread(target=vocals_mod._run, daemon=True)
                worker.start()
                deadline = time.time() + 2
                while ticket._state["state"] == "queued" and time.time() < deadline:
                    time.sleep(0.01)
                self.assertEqual(ticket._state["state"], "failed")
                self.assertEqual(ticket._state["error_code"], "timeout")

    def test_demucs_timeout_kills_and_cleans_tmp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.mp3").touch()
            with patch.object(vocals_mod, "VOCALS", root / "vocals"), \
                  patch.object(vocals_mod, "TMP_ROOT", root / "tmp" / "vocals"), \
                  patch.object(vocals_mod, "installed", return_value=True), \
                  patch.object(vocals_mod.MEDIA, "to_wav", side_effect=lambda _src, dst, **_kw: Path(dst).write_bytes(b"converted")), \
                  patch.object(vocals_mod.MEDIA, "probe", return_value={"duration": 1.0}), \
                  patch.object(vocals_mod, "_run_process",
                              side_effect=RuntimeError("人声分离执行超时")):
                with self.assertRaises(RuntimeError) as cm:
                    vocals_mod._separate("uid-timeout", str(root / "a.mp3"))
            self.assertIn("超时", str(cm.exception))
            self.assertEqual(list((root / "tmp" / "vocals").glob("*")), [])

    def test_timeout_kills_child_process_group(self):
        import subprocess
        import sys
        import time
        with tempfile.TemporaryDirectory() as tmp:
            pidfile = Path(tmp) / "child.pid"
            child = "import time; time.sleep(30)"
            parent = ("import subprocess,sys,time;"
                      "p=subprocess.Popen([sys.executable,'-c',%r]);"
                      "open(%r,'w').write(str(p.pid));time.sleep(30)"
                      % (child, str(pidfile)))
            with self.assertRaises(RuntimeError) as cm:
                vocals_mod._run_process([sys.executable, "-c", parent],
                                        timeout=0.6)
            self.assertIn("超时", str(cm.exception))
            self.assertEqual(getattr(cm.exception, "code", None), "timeout")
            deadline = time.time() + 3
            while time.time() < deadline:
                try:
                    pid = int(pidfile.read_text())
                except Exception:
                    time.sleep(0.05); continue
                ps = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                                    capture_output=True, text=True)
                if not ps.stdout.strip() or ps.stdout.strip().startswith("Z"):
                    break
                time.sleep(0.05)
            else:
                self.fail("辅助子进程仍然存活")


class TestVocalCleanup(unittest.TestCase):
    def test_cleanup_keeps_valid_unlisted_cache_and_removes_tmp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals = root / "vocals"
            job = root / "tmp" / "vocals" / "job"
            job.mkdir(parents=True)
            for uid in ("keep", "orphan"):
                d = vocals / uid
                d.mkdir(parents=True)
                (d / "vocals.wav").write_bytes(b"x" * 10)
                (d / "meta.json").write_text('{"created":1,"last_used":1}', encoding="utf-8")
            with patch.object(vocals_mod, "VOCALS", vocals), \
                 patch.object(vocals_mod, "TMP_ROOT", root / "tmp" / "vocals"), \
                 patch.object(vocals_mod, "_states", {}):
                res = vocals_mod.cleanup(protected={"keep"})
            self.assertTrue((vocals / "keep" / "vocals.wav").is_file())
            self.assertTrue((vocals / "orphan" / "vocals.wav").is_file())
            self.assertFalse(job.exists())
            self.assertNotIn("orphan", res["removed"])

    def test_cleanup_keeps_pure_meta_without_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals = root / "vocals"
            d = vocals / "pure"
            d.mkdir(parents=True)
            (d / "meta.json").write_text(
                '{"has_vocals": false, "created": 1, "last_used": 1}', encoding="utf-8")
            with patch.object(vocals_mod, "VOCALS", vocals), \
                 patch.object(vocals_mod, "TMP_ROOT", root / "tmp" / "vocals"), \
                 patch.object(vocals_mod, "_states", {}):
                res = vocals_mod.cleanup(protected={"pure"})
            self.assertTrue((d / "meta.json").is_file())
            self.assertFalse((d / "vocals.wav").exists())
            self.assertNotIn("pure", res["removed"])

    def test_schema2_pure_music_is_meta_only_and_cache_is_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals = root / "vocals"
            d = vocals / "pure-v2"
            d.mkdir(parents=True)
            generation = "0123456789abcdef01234567"
            metadata = {"schema": 2, "cache_generation": generation,
                        "has_vocals": False, "has_accompaniment": False,
                        "files": {}, "created": 1, "last_used": 1}
            (d / "meta.json").write_text(json.dumps(metadata), encoding="utf-8")
            with patch.object(vocals_mod, "VOCALS", vocals):
                self.assertEqual(vocals_mod.cache_files("pure-v2", metadata), {})
                self.assertEqual(vocals_mod.cache_state("pure-v2"), "pure")
                self.assertEqual({p.name for p in d.iterdir()}, {"meta.json"})

    def test_cleanup_removes_orphan_generation_but_keeps_legacy_fixed_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            vocals = Path(tmp) / "vocals"
            d = vocals / "mixed"
            d.mkdir(parents=True)
            current = "0123456789abcdef01234567"
            orphan = "abcdef0123456789abcdef01"
            for name in (f"vocals-{current}.wav", f"accompaniment-{current}.wav",
                         f"vocals-{orphan}.wav", f"accompaniment-{orphan}.wav",
                         "vocals.wav"):
                (d / name).write_bytes(b"wav")
            (d / "meta.json").write_text(json.dumps({
                "schema": 2, "cache_generation": current,
                "has_vocals": True, "has_accompaniment": True,
                "files": {"vocals": f"vocals-{current}.wav",
                          "accompaniment": f"accompaniment-{current}.wav"},
                "accompaniment": {"format": "wav", "sample_rate": 44100, "channels": 2},
            }), encoding="utf-8")
            with patch.object(vocals_mod, "VOCALS", vocals), \
                 patch.object(vocals_mod, "TMP_ROOT", vocals / "tmp"), \
                 patch.object(vocals_mod, "_states", {}):
                vocals_mod.cleanup()
            self.assertTrue((d / f"vocals-{current}.wav").is_file())
            self.assertTrue((d / f"accompaniment-{current}.wav").is_file())
            self.assertTrue((d / "vocals.wav").is_file())
            self.assertFalse((d / f"vocals-{orphan}.wav").exists())
            self.assertFalse((d / f"accompaniment-{orphan}.wav").exists())

    def test_cache_files_rejects_uid_path_traversal_and_uid_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals = root / "vocals"
            vocals.mkdir()
            outside = root / "outside"
            outside.mkdir()
            generation = "0123456789abcdef01234567"
            metadata = {"schema": 2, "cache_generation": generation,
                        "has_vocals": True, "has_accompaniment": True,
                        "files": {"vocals": f"vocals-{generation}.wav",
                                  "accompaniment": f"accompaniment-{generation}.wav"},
                        "accompaniment": {"format": "wav", "sample_rate": 44100,
                                          "channels": 2}}
            (outside / "vocals.wav").write_bytes(b"voice")
            (outside / f"vocals-{generation}.wav").write_bytes(b"voice")
            (outside / f"accompaniment-{generation}.wav").write_bytes(b"music")
            (outside / "meta.json").write_text(json.dumps(metadata), encoding="utf-8")
            try:
                (vocals / "linked").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are unavailable")
            with patch.object(vocals_mod, "VOCALS", vocals):
                self.assertIsNone(vocals_mod.cache_files("../outside", metadata))
                self.assertEqual(vocals_mod.cache_state("../outside"), "invalid")
                self.assertIsNone(vocals_mod.cache_files("linked", metadata))

    def test_touch_after_publish_does_not_overwrite_new_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals = root / "vocals"
            old_generation = "0123456789abcdef01234567"
            new_generation = "abcdef0123456789abcdef01"
            old_meta = {"schema": 2, "cache_generation": old_generation,
                        "has_vocals": False, "has_accompaniment": False,
                        "files": {}, "last_used": 1}
            staged = root / "staged.wav"
            staged.write_bytes(b"new")
            new_meta = {"schema": 2, "cache_generation": new_generation,
                        "has_vocals": False, "has_accompaniment": False,
                        "files": {}, "last_used": 999}
            with patch.object(vocals_mod, "VOCALS", vocals):
                d, _legacy, meta_path = vocals_mod.paths("race")
                d.mkdir(parents=True)
                meta_path.write_text(json.dumps(old_meta), encoding="utf-8")
                touch_started = __import__("threading").Event()

                def touch_old_generation():
                    touch_started.set()
                    vocals_mod._touch("race", old_meta)

                with vocals_mod._lock:
                    thread = __import__("threading").Thread(target=touch_old_generation)
                    thread.start()
                    self.assertTrue(touch_started.wait(1))
                    vocals_mod._publish(d, meta_path, {}, new_meta)
                thread.join(2)
                self.assertFalse(thread.is_alive())
                self.assertEqual(json.loads(meta_path.read_text())[
                    "cache_generation"], new_generation)
                self.assertEqual(json.loads(meta_path.read_text())["last_used"], 999)

    def test_cleanup_holds_maintenance_lock_against_new_ticket(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals = root / "vocals"
            vocals.mkdir()
            cleanup_entered, release_cleanup = threading.Event(), threading.Event()
            ensure_done = threading.Event()
            original_is_dir = Path.is_dir

            def blocked_is_dir(path):
                if path == vocals:
                    cleanup_entered.set()
                    release_cleanup.wait(2)
                    return True
                return original_is_dir(path)

            with patch.object(vocals_mod, "VOCALS", vocals), \
                 patch.object(vocals_mod, "TMP_ROOT", root / "tmp"), \
                 patch.object(vocals_mod, "_states", {}), \
                 patch.object(vocals_mod, "_queue", __import__("queue").Queue()), \
                 patch.object(vocals_mod, "_start_worker", lambda: None), \
                 patch.object(Path, "is_dir", blocked_is_dir):
                cleaner = threading.Thread(target=vocals_mod.cleanup)
                cleaner.start()
                self.assertTrue(cleanup_entered.wait(1))

                def start_ticket():
                    try:
                        vocals_mod.ensure("after-cleanup", "audio")
                    finally:
                        ensure_done.set()

                starter = threading.Thread(target=start_ticket)
                starter.start()
                self.assertFalse(ensure_done.wait(0.05))
                release_cleanup.set()
                cleaner.join(2)
                starter.join(2)
                self.assertTrue(ensure_done.is_set())
                self.assertEqual(vocals_mod.status("after-cleanup")["state"], "queued")

    def test_cleanup_cap_evicts_oldest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals = root / "vocals"
            for uid, used in (("old", 1), ("new", 2)):
                d = vocals / uid
                d.mkdir(parents=True)
                (d / "vocals.wav").write_bytes(b"x" * 100)
                (d / "meta.json").write_text(
                    '{"created":%d,"last_used":%d}' % (used, used), encoding="utf-8")
            with patch.object(vocals_mod, "VOCALS", vocals), \
                 patch.object(vocals_mod, "TMP_ROOT", root / "tmp" / "vocals"), \
                 patch.object(vocals_mod, "_states", {}):
                res = vocals_mod.cleanup(protected={"old", "new"}, max_bytes=150)
            self.assertFalse((vocals / "old").exists())
            self.assertTrue((vocals / "new" / "vocals.wav").is_file())
            self.assertIn("old", res["removed"])


class TestNativeConversionSelection(unittest.TestCase):
    def test_separate_uses_media_facade_without_ffmpeg_lookup(self):
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals_root = root / "vocals"
            tmp_root = root / "tmp" / "vocals"

            def fake_demucs(cmd, **_kwargs):
                out_dir = Path(cmd[cmd.index("-o") + 1])
                self.assertEqual(Path(cmd[-1]).name, "input.wav")
                self.assertTrue(Path(cmd[-1]).is_file())
                source = out_dir / "demucs" / "input" / "vocals.wav"
                source.parent.mkdir(parents=True)
                _write_wav(source, [(0.5, 0.0), (1.0, 0.4), (0.5, 0.0)])
                _write_stereo_44k(source.with_name("no_vocals.wav"))
                return subprocess.CompletedProcess(cmd, 0, "", "")

            def fake_input(src, dst, **kwargs):
                self.assertIn(Path(src).name, {"input.wav", "no_vocals.wav"})
                self.assertEqual(kwargs["rate"], 44_100)
                self.assertEqual(kwargs["channels"], 2)
                Path(dst).write_bytes(b"standard wav" * 8)

            def fake_native(src, dst, **kwargs):
                self.assertTrue(Path(src).is_file())
                self.assertEqual(kwargs["timeout"], float(vocals_mod.VC["run_timeout_s"]))
                _write_wav(Path(dst), [(0.5, 0.0), (1.0, 0.4), (0.5, 0.0)])

            from contextlib import ExitStack
            with ExitStack() as stack:
                stack.enter_context(patch.object(vocals_mod, "VOCALS", vocals_root))
                stack.enter_context(patch.object(vocals_mod, "TMP_ROOT", tmp_root))
                stack.enter_context(patch.object(vocals_mod, "installed", return_value=True))
                stack.enter_context(patch.object(vocals_mod, "_demucs_cmd", return_value=["demucs"]))
                stack.enter_context(patch.object(vocals_mod, "_run_process", side_effect=fake_demucs))
                stack.enter_context(patch.object(vocals_mod.TOOLS, "selected_media_backend",
                                                 return_value="native"))
                stack.enter_context(patch.object(vocals_mod.TOOLS, "find_tool",
                                                 side_effect=AssertionError("FFmpeg lookup forbidden")))
                stack.enter_context(patch.object(vocals_mod.MEDIA, "probe", side_effect=[
                    {"duration": 2.0, "sampleRate": 48_000.0, "channels": 2},
                    {"duration": 2.0, "sampleRate": 48_000.0, "channels": 2},
                    {"duration": 2.0, "sampleRate": 44_100.0, "channels": 2},
                ]))
                input_convert = stack.enter_context(patch.object(vocals_mod.MEDIA, "to_wav",
                                                                 side_effect=fake_input))
                convert = stack.enter_context(patch.object(vocals_mod.MEDIA, "to_mono_16k",
                                                           side_effect=fake_native))
                (root / "input.wav").touch()
                result = vocals_mod._separate("native-test", str(root / "input.wav"))

            self.assertTrue(result["has_vocals"])
            published_meta = json.loads((vocals_root / "native-test" / "meta.json").read_text())
            self.assertEqual(published_meta["schema"], 2)
            self.assertEqual(published_meta["accompaniment"],
                             {"format": "wav", "sample_rate": 44_100, "channels": 2})
            self.assertEqual(input_convert.call_count, 2)
            convert.assert_called_once()

class TestVocalsSymlinkBoundaries(unittest.TestCase):
    def test_unsupported_backend_fails_before_creating_cache_or_tmp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, {"MOMO_MEDIA_BACKEND": "auto"}), \
                 patch.object(vocals_mod, "VOCALS", root / "vocals"), \
                 patch.object(vocals_mod, "TMP_ROOT", root / "tmp"), \
                 patch.object(vocals_mod, "installed", return_value=True):
                source = root / "song.wav"
                source.write_bytes(b"audio")
                with self.assertRaisesRegex(RuntimeError, "仅支持 native"):
                    vocals_mod._separate("song", str(source))
            self.assertFalse((root / "vocals").exists())
            self.assertFalse((root / "tmp").exists())

    def test_cleanup_skips_symlink_uid_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals_root = root / "vocals"
            outside = root / "outside"
            vocals_root.mkdir()
            outside.mkdir()
            (outside / "vocals-deadbeefdeadbeef.wav").write_bytes(b"outside")
            (outside / "meta.json").write_text('{"schema":2}', encoding="utf-8")
            (vocals_root / "linked").symlink_to(outside, target_is_directory=True)
            with patch.object(vocals_mod, "VOCALS", vocals_root), \
                 patch.object(vocals_mod, "TMP_ROOT", root / "tmp"), \
                 patch.object(vocals_mod, "_states", {}):
                vocals_mod.cleanup()
            self.assertTrue((outside / "vocals-deadbeefdeadbeef.wav").exists())

    def test_publish_rejects_symlink_uid_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals_root = root / "vocals"
            outside = root / "outside"
            vocals_root.mkdir()
            outside.mkdir()
            linked = vocals_root / "linked"
            linked.symlink_to(outside, target_is_directory=True)
            with patch.object(vocals_mod, "VOCALS", vocals_root):
                with self.assertRaisesRegex(RuntimeError, "符号链接"):
                    vocals_mod._publish(linked, linked / "meta.json", {},
                                        {"cache_generation":"deadbeefdeadbeef"})

    def test_separate_rejects_symlink_uid_before_tmp_or_meta_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vocals_root = root / "vocals"
            outside = root / "outside"
            vocals_root.mkdir()
            outside.mkdir()
            (outside / "meta.json").write_text('{"schema":2}', encoding="utf-8")
            (vocals_root / "linked").symlink_to(outside, target_is_directory=True)
            source = root / "song.wav"
            source.write_bytes(b"audio")
            with patch.object(vocals_mod, "VOCALS", vocals_root), \
                 patch.object(vocals_mod, "TMP_ROOT", root / "tmp"), \
                 patch.object(vocals_mod, "installed", return_value=True), \
                 patch.object(vocals_mod.TOOLS, "selected_media_backend", return_value="native"):
                with self.assertRaisesRegex(RuntimeError, "符号链接"):
                    vocals_mod._separate("linked", str(source))
            self.assertFalse((root / "tmp").exists())


class TestVocalResilience(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "source.m4a"
        self.source.write_bytes(b"input")
        self.enterContext(patch.object(vocals, "VOCALS", self.root / "vocals"))
        self.enterContext(patch.object(vocals, "TMP_ROOT", self.root / "tmp"))
        self.enterContext(patch.object(vocals, "installed", return_value=True))
        self.enterContext(patch.object(vocals.TOOLS, "selected_media_backend", return_value="native"))
        self.probe = self.enterContext(patch.object(vocals.MEDIA, "probe", return_value={
            "duration": 2.0, "sampleRate": 44_100.0, "channels": 2}))
        self.enterContext(patch.object(vocals, "_demucs_cmd", return_value=["demucs"]))
        self.real_run = vocals._run_process
        self.demucs = self.enterContext(patch.object(vocals, "_run_process", side_effect=self.fake_demucs))
        self.convert = self.enterContext(patch.object(vocals.MEDIA, "to_wav", side_effect=self.fake_wav))
        self.enterContext(patch.object(vocals.MEDIA, "to_mono_16k", side_effect=self.fake_wav))

    def fake_wav(self, _src, dst, **_kwargs):
        _write_wav(Path(dst), [(0.5, 0.0), (1.0, 0.4), (0.5, 0.0)])

    def fake_demucs(self, cmd, **_kwargs):
        out = Path(cmd[cmd.index("-o") + 1])
        shutil.copyfile(cmd[-1], out / "vocals.wav")
        _write_stereo_44k(out / "no_vocals.wav")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def run_job(self, ticket=None):
        return vocals._separate("song", str(self.source), ticket=ticket)

    def assert_clean(self):
        _d, wav, meta = vocals.paths("song")
        self.assertFalse(wav.exists())
        self.assertFalse(meta.exists())
        self.assertEqual(list(vocals.TMP_ROOT.iterdir()), [])

    def test_preflight_rejects_low_space(self):
        with patch.object(vocals.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
            with self.assertRaises(vocals.MEDIA.MediaError) as caught:
                self.run_job()
        self.assertEqual(caught.exception.code, "insufficient_space")

    def test_accompaniment_probe_timeout_keeps_timeout_code(self):
        def probe(src, **_kwargs):
            if Path(src).name == "no_vocals.wav":
                raise vocals.MEDIA.MediaError("timeout", "伴奏 probe 超时")
            return {"duration": 2.0, "sampleRate": 44_100.0, "channels": 2}

        self.probe.side_effect = probe
        with self.assertRaises(vocals.SeparationTimeout) as caught:
            self.run_job()
        self.assertEqual(caught.exception.code, "timeout")
        self.assert_clean()

    def test_final_accompaniment_probe_timeout_keeps_timeout_code(self):
        calls = {"n": 0}

        def probe(_src, **_kwargs):
            calls["n"] += 1
            if calls["n"] == 3:
                raise vocals.MEDIA.MediaError("timeout", "最终校验超时")
            return {"duration": 2.0, "sampleRate": 44_100.0, "channels": 2}

        self.probe.side_effect = probe
        with self.assertRaises(vocals.SeparationTimeout) as caught:
            self.run_job()
        self.assertEqual(caught.exception.code, "timeout")
        self.assert_clean()

    def test_publish_does_not_overwrite_a_newer_cache_generation(self):
        d, _legacy, meta = vocals.paths("song")
        written = {}

        def publish_newer(cmd, **kwargs):
            d.mkdir(parents=True, exist_ok=True)
            newer = "deadbeefdeadbeefdeadbeef"
            (d / f"vocals-{newer}.wav").write_bytes(b"newer")
            meta.write_text(json.dumps({
                "schema": 2, "cache_generation": newer,
                "has_vocals": True, "has_accompaniment": True,
                "files": {"vocals": f"vocals-{newer}.wav",
                          "accompaniment": f"accompaniment-{newer}.wav"},
                "accompaniment": {"format": "wav", "sample_rate": 44100, "channels": 2},
            }), encoding="utf-8")
            written["meta"] = meta.read_bytes()
            return self.fake_demucs(cmd, **kwargs)

        self.demucs.side_effect = publish_newer
        with self.assertRaisesRegex(RuntimeError, "已被其他任务更新"):
            self.run_job()
        self.assertEqual(meta.read_bytes(), written["meta"])
        self.assertEqual(sorted(p.name for p in d.iterdir()),
                         sorted([f"vocals-{'deadbeefdeadbeefdeadbeef'}.wav", "meta.json"]))
        self.assertEqual(list(vocals.TMP_ROOT.iterdir()), [])


    def test_replaced_source_during_demucs_is_not_published(self):
        def replace_source(cmd, **kwargs):
            replacement = self.source.with_suffix(".new")
            replacement.write_bytes(self.source.read_bytes())
            replacement.replace(self.source)
            return self.fake_demucs(cmd, **kwargs)

        self.demucs.side_effect = replace_source
        with self.assertRaises(vocals.AudioChanged):
            self.run_job()
        self.assert_clean()
        self.demucs.side_effect = self.fake_demucs
        self.assertTrue(self.run_job()["has_vocals"])

    def test_publish_failure_rolls_back_or_preserves_cached_pair(self):
        d, _legacy, meta = vocals.paths("song")
        write_error = OSError(errno.ENOSPC, "injected metadata write failure")
        with patch.object(vocals.FS, "atomic_write_json", side_effect=write_error):
            with self.assertRaises(OSError):
                self.run_job()
        self.assert_clean()
        self.run_job()
        # The committed generation remains intact when a replacement's meta
        # pointer fails to publish.
        previous_files = vocals.cache_files("song")
        previous = {key: path.read_bytes() for key, path in previous_files.items()}
        previous_meta = meta.read_bytes()
        with patch.object(vocals.FS, "atomic_write_json", side_effect=write_error):
            with self.assertRaises(OSError):
                self.run_job()
        self.assertEqual(meta.read_bytes(), previous_meta)
        self.assertEqual({key: path.read_bytes() for key, path in vocals.cache_files("song").items()}, previous)
        self.assertCountEqual([p.name for p in d.iterdir()],
                              [meta.name, *(path.name for path in previous_files.values())])
        self.assertEqual(list(vocals.TMP_ROOT.iterdir()), [])

    def test_demucs_nonzero_exit_leaves_no_cache_and_allows_retry(self):
        def crash(cmd, **kwargs):
            dest = str(Path(cmd[cmd.index("-o") + 1]) / "vocals.wav")
            return self.real_run([sys.executable, "-c",
                                  "import pathlib,sys; pathlib.Path(sys.argv[1]).write_bytes(b'partial'); sys.exit(9)",
                                  dest], **kwargs)

        self.demucs.side_effect = crash
        with self.assertRaisesRegex(RuntimeError, "demucs 失败"):
            self.run_job()
        self.assert_clean()
        self.demucs.side_effect = self.fake_demucs
        self.assertTrue(self.run_job()["has_vocals"])

    def test_late_cancel_does_not_remove_committed_cache(self):
        ticket = vocals.Ticket("song")
        ticket._state["state"] = "running"
        self.run_job(ticket)
        vocals.cancel("song", ticket=ticket)
        self.assertFalse(ticket._cancel.is_set())
        files = vocals.cache_files("song")
        self.assertTrue(files and files["vocals"].is_file())
        self.assertTrue(vocals.paths("song")[2].is_file())


if __name__ == "__main__":
    unittest.main()
