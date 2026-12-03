"""A partial OneDrive listing must not empty the library."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from broll_search import database as db
from broll_search.config import Config
from broll_search.indexer import _scan_looks_complete, run_index
from main import web_launch_plan


def _row(root: str, name: str) -> dict:
    path = str(Path(root) / name)
    return {
        "path": path,
        "root": root,
        "relative_path": name,
        "filename": name,
        "extension": ".mp4",
        "shooter": "Aaron",
        "month_name": "October",
        "shoot_year": 2026,
        "shoot_month": 10,
        "shoot_date": "2026-10-01",
        "shot_type": "Wide",
        "parent_folder": "October",
        "folder_path": root,
        "keywords": "water",
        "size_bytes": 10,
        "mtime_ns": 1,
        "date_created": "2026-10-01T00:00:00",
        "date_modified": "2026-10-01T00:00:00",
        "duration_sec": None,
        "width": None,
        "height": None,
        "codec": None,
        "ai_description": None,
        "ai_tags": None,
        "ai_category": None,
        "indexed_at": "2026-10-01T00:00:00",
    }


class IndexSafetyTests(unittest.TestCase):
    def test_small_deletions_are_removed(self):
        self.assertTrue(_scan_looks_complete(30, 32))
        self.assertTrue(_scan_looks_complete(0, 0))

    def test_partial_listing_is_not_a_mass_delete(self):
        self.assertFalse(_scan_looks_complete(1, 1013))
        self.assertFalse(_scan_looks_complete(400, 1013))

    def test_incomplete_scan_keeps_indexed_clips(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "footage"
            root.mkdir()
            keep = root / "keep.mp4"
            keep.write_bytes(b"video")
            db_path = Path(tmp) / "index.db"
            con = db.connect(db_path)
            root_str = str(root)
            try:
                db.upsert_file(con, _row(root_str, "keep.mp4"))
                for i in range(40):
                    db.upsert_file(con, _row(root_str, f"cloud-only-{i}.mp4"))
                con.commit()
            finally:
                con.close()
            config = Config(
                footage_paths=[root_str],
                database_path=str(db_path),
                extract_video_metadata=False,
            )
            result = run_index(config, log=lambda _m: None)
            con = db.connect(db_path)
            try:
                self.assertEqual(db.file_count(con), 41)
            finally:
                con.close()
            self.assertEqual(result.removed, 0)

    def test_gallery_opens_from_the_index_when_the_drive_is_down(self):
        self.assertEqual(web_launch_plan(True, True), (True, True))
        self.assertEqual(web_launch_plan(False, True), (True, False))
        self.assertEqual(web_launch_plan(False, False), (False, False))


if __name__ == "__main__":
    unittest.main()


# --- Regression: a partial listing must not empty a small library ----------
# Shipped guard returned "safe to delete" whenever 25 or fewer rows were
# missing, before any proportional check. A 26-clip library that OneDrive
# listed as 3 therefore lost 23 clips. Worse, once a library had been wiped
# down small, "missing" stayed under the threshold forever, so every later
# scan re-wiped it and the library could never recover.

import pytest
from broll_search.indexer import _scan_looks_complete


@pytest.mark.parametrize(
    "seen,indexed,should_prune,why",
    [
        (1975, 2000, True,  "25 genuinely deleted from a big library"),
        (25,   26,   True,  "one clip genuinely deleted"),
        (2,    4,    True,  "tiny library, half seen, still plausible"),
        (5,    2000, False, "OneDrive showed almost nothing, big library"),
        (3,    26,   False, "OneDrive showed almost nothing, small library"),
        (5,    30,   False, "partial listing, medium library"),
        (0,    3,    False, "already-wiped library must be able to recover"),
    ],
)
def test_scan_completeness_gate(seen, indexed, should_prune, why):
    assert _scan_looks_complete(seen, indexed) is should_prune, why
