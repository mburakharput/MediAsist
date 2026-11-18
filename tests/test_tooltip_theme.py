"""Tooltip visual regression checks for both application themes."""
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]/'uygulama'
UI=(ROOT/'ModernArayuz.py').read_text(encoding='utf8')
SETTINGS=(ROOT/'UygulamaAyarlari.py').read_text(encoding='utf8')
class TooltipThemeTests(unittest.TestCase):
 def test_soft_compact_tooltips(self):
  self.assertIn('QToolTip { background: #f0f7fa;',UI)
  self.assertIn('padding: 5px 8px; font-size: 9pt;',UI)
  self.assertNotIn('QToolTip { background: #315e70; color: white;',UI)
 def test_dark_theme_has_distinct_soft_tooltip_colors(self):
  self.assertIn("background: #203444; color: #dceaf3;",SETTINGS)
  self.assertIn("if theme=='Koyu' else 'QToolTip",SETTINGS)
if __name__=='__main__':unittest.main()
