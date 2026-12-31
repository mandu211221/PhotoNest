"""사람·동물 교차 검사와 수동 분류 회귀 테스트."""
import sqlite3
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai
import db


class PetFilter(unittest.TestCase):
    def test_mixed(self):
        person = dict(label="person", x=0, y=0, w=.8, h=1, conf=.95)
        dog = dict(label="dog", x=.3, y=.4, w=.4, h=.5, conf=.85)
        regions = [person, dog]
        face = dict(x=.3, y=.1, w=.2, h=.2, score=.85)
        self.assertTrue(ai.is_human_face(face, regions, .03))
        self.assertFalse(ai.is_human_face(dict(face, y=.55), regions, .1))
        self.assertFalse(ai.is_human_face(face, [], .93))

    def test_real_photos(self):
        engine, detector = ai.AnimalEngine(), ai.FaceEngine()
        for name, expected, human in [("0100", {"cat"}, False), ("0102", {"dog"}, False),
                                      ("0001", set(), True)]:
            rgb = ai.load_rgb(str(ROOT / "test_lib/photos" / f"IMG_{name}.jpg"))
            regions = engine.detect_regions(rgb)
            animals = engine.animals(rgb, regions)
            faces = engine.classify_faces(rgb, detector.detect(rgb), regions, animals)
            self.assertEqual({a["label"] for a in animals}, expected)
            self.assertEqual(bool(faces), human)

    def test_correction(self):
        c = sqlite3.connect(":memory:")
        c.executescript("""
            CREATE TABLE animals(photo_id, label, conf);
            CREATE TABLE ai_done(photo_id, has_animal);
            INSERT INTO animals VALUES(1,'bear',.7),(1,'cat',.9),(2,'bear',.6);
            INSERT INTO ai_done VALUES(1,1),(2,1);
        """)
        db.correct_animal(c, [1, 2], "bear", "dog")
        self.assertEqual(c.execute("SELECT count(*) FROM animals WHERE label='dog'").fetchone()[0], 2)
        db.correct_animal(c, [1, 2], "dog", None)
        self.assertEqual(c.execute("SELECT * FROM ai_done ORDER BY photo_id").fetchall(), [(1, 1), (2, 0)])
        self.assertEqual(c.execute("SELECT label FROM animals").fetchall(), [("cat",)])
        c.close()


if __name__ == "__main__":
    unittest.main()
