import random
import unittest
import stat_generator as g

class GeneratorTests(unittest.TestCase):
    def test_levels_strengths_and_bounds(self):
        for role in g.BASES:
            previous=0
            for level in g.LEVELS:
                values=g.generate(role,level,rng=random.Random(1))
                total=sum(values[k][1] for k in g.STATS)
                self.assertGreater(total,previous)
                previous=total
                for key,(start,maximum,curve) in values.items():
                    self.assertTrue(0<start<=maximum)
                    self.assertLessEqual(maximum,255 if key in g.STATS else 65535)
                    self.assertIn(curve,(1,2,4))
            normal=g.generate(role,'Bon',rng=random.Random(2))
            speed=g.generate(role,'Bon',['Vitesse'],rng=random.Random(2))
            self.assertGreater(speed['Vitesse'][1],normal['Vitesse'][1])
            self.assertLessEqual(abs(sum(speed[k][1]-normal[k][1] for k in g.STATS)),4)
            dribble=g.generate(role,'Bon',['Dribble'],rng=random.Random(2))
            for key in ('Precision','Puissance'):self.assertGreater(dribble[key][1],normal[key][1])

    def test_rerolls_are_small_and_preserve_profile(self):
        profiles=[g.generate('FW','Très bon',['Vitesse','Frappe'],random.Random(i)) for i in range(30)]
        self.assertGreater(len({tuple(v[k][1] for k in g.STATS) for v in profiles}),1)
        for key in g.STATS:
            values=[v[key][1] for v in profiles]
            self.assertLessEqual(max(values)-min(values),9)
        self.assertTrue(all(v['Frappe'][1]>v['Defense'][1] for v in profiles))

if __name__=='__main__':unittest.main(verbosity=2)
