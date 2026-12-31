import tempfile
import unittest
from pathlib import Path
from threading import Event

from library import Catalogue, scan
from rankings import WatchVisit


class WatchVisitTests(unittest.TestCase):
    def test_pause_seek_and_visit_threshold(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "clips"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"test")
            cat = Catalogue(Path(temp)/"profile")
            try:
                lib = cat.choose(root)["id"]
                scan(cat.path,lib,root,Event(),lambda _: None)
                mid = cat.items(lib)[0]["id"]
                visit = WatchVisit()
                visit.anchor(120000,0)
                visit.sample(123000,3)
                visit.persist(cat,mid)
                visit.origin = None
                visit.anchor(480000,15)
                visit.sample(483000,18)
                visit.persist(cat,mid)
                visit.sample(485000,20)
                visit.persist(cat,mid,True)
                visit.persist(cat,mid,True)
                self.assertEqual(tuple(cat.db.execute("SELECT ms,views FROM watch").fetchone()),(8000,1))
                again = WatchVisit()
                again.anchor(0,100)
                again.sample(3100,103.1)
                again.persist(cat,mid,True)
                self.assertEqual(cat.db.execute("SELECT views FROM watch").fetchone()[0],1)
            finally:
                cat.db.close()


if __name__ == "__main__":
    unittest.main()

