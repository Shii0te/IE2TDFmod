"""Plusieurs sorties sur plusieurs maps, pour un unique lieu de carte de ville."""
import copy
import unittest
import ndspy.rom
import worldmap_destination as w
import mapmod


class SharedExitTests(unittest.TestCase):
    def test_add_rebuild_edit_and_remove(self):
        rom=ndspy.rom.NintendoDSRom.fromFile(str(w.prototype.ROOT/'rom/build/test_carte_college_style.nds'))
        config=copy.deepcopy(w.DEFAULT)
        config['extra_exits']=[
            dict(target_map='mr99i05',exit_position=[4,2,7],exit_size=[3,3,3]),
            dict(target_map='mr02b05',exit_position=[1,0,8],exit_size=[3,3,3])]
        original=w.raw_entries(rom,w.MAP_ARCHIVES['mbld'])
        w.validate(config)
        w.apply(rom,config)
        def exits(name):
            data=w.plain(w.raw_entries(rom,w.MAP_ARCHIVES['mbld'])[mapmod.map_key(name)])
            return [x for x in w.check_travel_exit(data) if x['location_id']==12]
        self.assertEqual(len(exits('mr99i05')),2)
        self.assertEqual(len(exits('mr02b05')),1)
        current=w.raw_entries(rom,w.MAP_ARCHIVES['mbld'])
        allowed={mapmod.map_key(name) for name in ['mr99i05','mr02b05']}
        self.assertFalse({key for key in original if original[key]!=current[key]}-allowed)
        before=list(rom.files)
        w.apply(rom,config)
        self.assertEqual(before,rom.files)
        config['extra_exits']=[]
        w.apply(rom,config)
        self.assertEqual(len(exits('mr99i05')),1)
        self.assertEqual(len(exits('mr02b05')),0)
        # The arrival map need not contain an exit; every exit is an equal list item.
        config['exits']=[dict(target_map='mr02b05',exit_position=[1,0,8],exit_size=[3,3,3])]
        config.pop('exit_position')
        config.pop('exit_size')
        w.validate(config)
        w.apply(rom,config)
        self.assertEqual(len(exits('mr99i05')),0)
        self.assertEqual(len(exits('mr02b05')),1)
        config['exits']=[]
        with self.assertRaises(ValueError): w.validate(config)

    def test_duplicate_and_invalid_exit_are_rejected(self):
        for extra in [dict(target_map='bad',exit_position=[0,0,0],exit_size=[3,3,3]),
                      dict(target_map='mr99i05',exit_position=w.DEFAULT['exit_position'],exit_size=[3,3,3]),
                      dict(target_map='mr02b05',exit_position=[0,0,0],exit_size=[-1,3,3])]:
            config=copy.deepcopy(w.DEFAULT)
            config['extra_exits']=[extra]
            with self.assertRaises(ValueError): w.validate(config)


if __name__=='__main__':
    unittest.main(verbosity=2)
