import random
import tempfile
import threading
import unittest
from pathlib import Path

from library import Catalogue, Deck, random_start, scan


class MediaLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        self.root = folder / "disk"
        self.root.mkdir()
        self.cat = Catalogue(folder / "profile")
        self.addCleanup(self.cat.db.close)
        self.lib = self.cat.choose(self.root)["id"]

    def scan(self):
        return scan(self.cat.path,self.lib,self.root,threading.Event(),lambda _: None)

    def test_move_keeps_marks_and_star_and_does_not_merge_existing_copy(self):
        old = self.root / "trip.mov"
        old.write_bytes(b"frame" * 4000)
        self.scan()
        mid = self.cat.items(self.lib)[0]["id"]
        self.cat.toggle_star(mid)
        self.cat.mark(mid, 11123, None)
        old.rename(self.root / "renamed.mov")
        self.scan()
        result = self.cat.items(self.lib)[0]
        self.assertEqual((result["id"], result["star"], result["rel"]), (mid,1,"renamed.mov"))
        (self.root / "copy.mov").write_bytes(b"frame" * 4000)
        self.scan()
        self.assertEqual(len(self.cat.items(self.lib)), 2)
        self.assertEqual(sum(r["star"] for r in self.cat.items(self.lib)),1)
        self.cat.toggle_star(mid)
        self.assertEqual(self.cat.bookmarks(self.lib)[0]["ms"],11123)

    def test_deleted_file_keeps_bookmarks_and_reappears(self):
        file = self.root / "sample.mp4"
        file.write_bytes(b"one")
        self.scan()
        mid = self.cat.items(self.lib)[0]["id"]
        self.cat.mark(mid, 9500, None)
        file.unlink()
        self.scan()
        self.assertEqual(len(self.cat.items(self.lib)),0)
        self.assertFalse(self.cat.bookmarks(self.lib)[0]["available"])
        file.write_bytes(b"one")
        self.scan()
        self.assertEqual(self.cat.items(self.lib)[0]["id"], mid)
        self.assertTrue(self.cat.bookmarks(self.lib)[0]["available"])

    def test_replacing_content_does_not_inherit_a_bookmark(self):
        file = self.root / "video.mov"
        file.write_bytes(b"previous")
        self.scan()
        old = self.cat.items(self.lib)[0]["id"]
        self.cat.mark(old, 77000, None)
        file.write_bytes(b"new media")
        self.scan()
        self.assertNotEqual(self.cat.items(self.lib)[0]["id"], old)
        self.assertFalse(self.cat.bookmarks(self.lib)[0]["available"])

    def test_restore_removed_moment_after_id_reuse(self):
        (self.root / "clip.mp4").write_bytes(b"test video")
        self.scan()
        mid = self.cat.items(self.lib)[0]["id"]
        self.cat.toggle_star(mid)
        self.cat.mark(mid,22000,b"original frame")
        with self.cat.db:
            self.cat.db.execute("UPDATE marks SET title='原标记' WHERE media=?", (mid,))
        moment = self.cat.collection(self.lib,"marks")[0]
        picture = self.cat.unsave_card(moment)
        self.cat.mark(mid,47000,b"later frame")
        restored = self.cat.restore_card(moment,picture)
        self.cat.restore_card(moment,picture)
        self.assertNotEqual(restored,moment["id"])
        self.assertEqual(len(self.cat.bookmarks(self.lib)),2)
        self.assertEqual(tuple(self.cat.db.execute(
            "SELECT title,picture FROM marks WHERE id=?", (restored,)).fetchone()),("原标记",b"original frame"))
        self.assertEqual(len(self.cat.collection(self.lib,"stars")),1)
        whole = self.cat.collection(self.lib,"stars")[0]
        self.cat.unsave_card(whole)
        self.assertEqual(len(self.cat.bookmarks(self.lib)),2)
        self.cat.restore_card(whole,None)
        self.assertEqual(len(self.cat.collection(self.lib,"stars")),1)

    def test_random_bounds_and_shuffled_cycle(self):
        deck = Deck()
        groups = {"video":[1,2,3], "image":[4]}
        cycle = [deck.draw(groups,100) for _ in range(3)]
        self.assertEqual(set(cycle),{1,2,3})
        self.assertNotEqual(deck.draw(groups,100,cycle[-1]),cycle[-1])
        self.assertEqual(deck.draw(groups,0),4)
        self.assertEqual(random_start(800),0)
        for _ in range(20):
            self.assertLessEqual(random_start(7200000),7170000)


if __name__ == "__main__":
    unittest.main()
