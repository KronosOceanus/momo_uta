"""随包许可清单/通知文件完整性。"""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.check_release import inspect_notices

ROOT = Path(__file__).resolve().parent.parent
LICENSES = ROOT / "packaging" / "licenses"


class LicenseNoticeTests(unittest.TestCase):
    def test_manifest_packages_have_license_texts(self):
        manifest = json.loads((ROOT / "packaging" / "third_party.json").read_text(encoding="utf-8"))
        packages = manifest["python_packages"]
        self.assertIn("tinytag", packages)
        self.assertIn("lameenc", packages)
        self.assertNotIn("mutagen", packages)
        for name in packages:
            slug = name.lower().replace("_", "-").replace(".", "-")
            target = LICENSES / slug
            if name == "proxy_tools":
                target = LICENSES / "proxy-tools"
            self.assertTrue(target.is_dir(), f"missing license dir for {name}")
            self.assertTrue(any(p.is_file() for p in target.iterdir()), f"empty license dir for {name}")
            self.assertTrue((target / "SOURCE.txt").is_file(), f"missing SOURCE.txt for {name}")

    def test_native_and_data_notices_present(self):
        manifest = json.loads((ROOT / "packaging" / "third_party.json").read_text(encoding="utf-8"))
        for item in manifest["native"]:
            d = LICENSES / item["license_dir"]
            self.assertTrue(d.is_dir() and any(d.iterdir()), f"missing native license {item['name']}")
        for rel in ("THIRD_PARTY_NOTICES.md", "data/tables/NOTICE.md",
                    "data/tables/LICENSE-CC-BY-SA-4.0.txt", "eval/gold/NOTICE.md",
                    "eval/gold/LICENSE-CC-BY-4.0.txt", "data/corpus/NOTICE.md"):
            self.assertTrue((ROOT / rel).is_file(), rel)
        self.assertFalse((LICENSES / "ffmpeg-GPLv3.txt").exists())
        self.assertTrue((ROOT / "packaging" / "licenses-archive" / "ffmpeg-GPLv3.txt").is_file())

    def test_inspect_notices_checks_bundle_resources(self):
        notice = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "桃歌.app"
            res = app / "Contents" / "Resources"
            res.mkdir(parents=True)
            self.assertFalse(inspect_notices(app, "test"))
            (res / "THIRD_PARTY_NOTICES.md").write_text(notice, encoding="utf-8")
            for rel in ("tinytag", "torch", "demucs", "sudachipy", "lameenc", "numpy",
                        "native/python", "native/pyinstaller", "native/openssl"):
                d = res / "licenses" / rel
                d.mkdir(parents=True)
                (d / "LICENSE").write_text("license", encoding="utf-8")
            (res / "data" / "tables").mkdir(parents=True)
            (res / "data" / "corpus").mkdir(parents=True)
            (res / "data" / "tables" / "NOTICE.md").write_text("JMdict", encoding="utf-8")
            (res / "data" / "tables" / "LICENSE-CC-BY-SA-4.0.txt").write_text("CC", encoding="utf-8")
            (res / "data" / "corpus" / "NOTICE.md").write_text("NDL", encoding="utf-8")
            self.assertTrue(inspect_notices(app, "test"))


if __name__ == "__main__":
    unittest.main()
