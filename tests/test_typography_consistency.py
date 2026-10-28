"""Typography regressions: base sizes stay independent of window width."""
from pathlib import Path
import unittest
SOURCE=(Path(__file__).resolve().parents[1]/'uygulama'/'ModernArayuz.py').read_text(encoding='utf-8')

class TypographyTests(unittest.TestCase):
    def test_core_typography_uses_dpi_aware_point_sizes(self):
        for rule in ('font-size: 10pt','font-size: 18pt','font-size: 15pt','font-size: 12pt','font-size: 9pt'):
            self.assertIn(rule,SOURCE)
    def test_window_resize_does_not_change_global_font_size(self):
        block=SOURCE.split('def adapt_layouts(self):',1)[1].split('\n    def ',1)[0]
        self.assertNotIn('setPointSize',block)
        self.assertNotIn('setPixelSize',block)

if __name__=='__main__':unittest.main()
