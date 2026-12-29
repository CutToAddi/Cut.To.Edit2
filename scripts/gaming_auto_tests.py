import unittest
import numpy as np
from cuttoedit.engine import gaming_auto as auto


class GamingAutoTests(unittest.TestCase):
    def test_sync_both_directions(self):
        rng = np.random.default_rng(5)
        a = rng.normal(size=120000).astype('float32')
        for k in (3120, 21700):
            self.assertAlmostEqual(auto.align(a[k:], a), k/2000)
            self.assertAlmostEqual(auto.align(a, a[k:]), -k/2000)

    def test_no_shared_audio(self):
        with self.assertRaises(ValueError):
            auto.align(np.zeros(5000),np.zeros(5000))

    def test_repeated_hook(self):
        words = list(enumerate("this is easy this is easy".split()))
        self.assertEqual(auto.repeated(words),(0,"THIS IS EASY"))
        self.assertIsNone(auto.repeated(words[:3]))

    def test_continuous(self):
        style = dict(seconds=25,wasted=None)
        info = dict(length=80,events={"full":[]})
        story = auto.choose(info,None,np.ones(1600),style)
        rows=auto.timeline(story,info,style,None)
        self.assertEqual([r["role"] for r in rows],["teamwork"])
        self.assertEqual(rows[0]["frames"],750)

    def test_misses(self):
        hits = [dict(t=i,end=i+1,score=i) for i in (15,22,29,36)]
        story = dict(hits=hits,win=52,end=54)
        for wasted in (None,4.4,17.4):
            rows=auto.timeline(story,dict(length=60),dict(seconds=50,wasted=wasted), (4,"TRY IT AGAIN"))
            self.assertEqual(sum(r["role"]=="teaser" or r.get("wasted",False) for r in rows),int(wasted is not None))
            self.assertEqual(rows[-1]["role"],"finish")
            self.assertTrue(all(r.get("source",0)+r["frames"]/30<=60 for r in rows))

    def test_letterbox_bounds(self):
        frame = np.zeros((720,1280,3),np.uint8)
        self.assertEqual(auto.crop(frame,0,1,1,1080,900).shape,(900,1080,3))


    def test_reaction_keeps_other_face_out_of_closeup(self):
        cam = np.zeros((1920,1080,3),np.uint8)
        cam[:, :451] = 255
        boxes = [(.35,.45,.14,.1),(.65,.45,.14,.1)]
        for full in (True,False):
            frame = auto.reaction_crop(cam,boxes,full)
            self.assertEqual(frame.max(),0)
            self.assertEqual(frame.shape,(1920 if full else 1020,1080,3))
