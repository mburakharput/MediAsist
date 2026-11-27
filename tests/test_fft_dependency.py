import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'uygulama'))
from MediAsistFFT import FFTAligner, FailedToFindAlignmentException

class FFTDependencyTests(unittest.TestCase):
    def test_no_ffsubsync_or_auditok_pin(self):
        req = (ROOT/'requirements.txt').read_text()
        self.assertNotIn('ffsubsync',req.lower())
        self.assertNotIn('auditok',req.lower())
        self.assertIn('webrtcvad-wheels',req)
        self.assertIn('numpy',req)

    def test_known_shift(self):
        import numpy as np
        a = np.zeros(1000,dtype=bool)
        a[200:310] = True
        b = np.zeros(1000,dtype=bool)
        b[240:350] = True
        self.assertEqual(FFTAligner(max_offset_samples=200).fit_transform(a,b),-40)

    def test_empty_data_is_rejected(self):
        with self.assertRaises(FailedToFindAlignmentException):
            FFTAligner().fit_transform([], [])

if __name__=='__main__': unittest.main()
