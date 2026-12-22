import io, threading, unittest
from unittest.mock import patch,call
import foxpen as f

class Tests(unittest.TestCase):
    def test_pressure(self):
        self.assertEqual(f.sample(b'P 0 1 .5 1',1),(0,32767,2048,1))
        self.assertEqual(f.sample(b'P .5 .5 1 0',1),(16384,16384,0,0))
        self.assertEqual(f.sample(b'P 1 1 1 1',1)[2],4095)
        self.assertGreater(f.sample(b'P 0 0 .5 1',.7)[2],2048)
    def test_invalid(self):
        for data in (b'P nan 0 0 1',b'P 1 0 1.1 1',b'P 0 -1 1 0',b'P 0 0 1 2',b'X'):
            with self.assertRaises(ValueError): f.sample(data,1)
    def test_frame(self):
        data=bytes.fromhex('ffd80102ffd9')
        self.assertEqual(f.frame(data),bytes.fromhex('00000006')+data)
        with self.assertRaises(ValueError): f.frame(b'')
    def test_disconnect(self):
        ready,stop=threading.Event(),threading.Event()
        with patch.object(f,'emit') as emit:
            f.receive(io.BytesIO(b'OK\nP 1 0 1 1\n'),ready,stop,'ui',1)
            self.assertEqual(emit.call_args_list,[call('ui',(32767,0,4095,1)),call('ui',(32767,0,0,0))])
        self.assertTrue(stop.is_set())
if __name__=='__main__': unittest.main()
