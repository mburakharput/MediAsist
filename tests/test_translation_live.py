"""Offline translation contract tests; no real keys or requests."""
import os,sys,json,unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uygulama'))
from AltyaziCeviriBaglantisi import Connection,translate_text
class Response(BytesIO):
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
class TranslationTests(unittest.TestCase):
    def test_microsoft_translation_and_headers(self):
        def send(req,timeout=0):
            self.assertIn('to=tr',req.full_url)
            self.assertEqual(req.get_header('Ocp-apim-subscription-key'),'not-a-real-key')
            self.assertEqual(json.loads(req.data)[0]['Text'],'Hello')
            return Response(b'[{"translations":[{"text":"Merhaba"}]}]')
        self.assertEqual(translate_text(Connection('microsoft','not-a-real-key'),'Hello',request=send),'Merhaba')
    def test_gemini_translation_and_payload(self):
        def send(req,timeout=0):
            self.assertIn('generateContent',req.full_url)
            self.assertEqual(req.get_header('X-goog-api-key'),'not-a-real-key')
            self.assertIn('Hello',req.data.decode())
            return Response(b'{"candidates":[{"content":{"parts":[{"text":"Merhaba"}]}}]}')
        self.assertEqual(translate_text(Connection('gemini','not-a-real-key'),'Hello',request=send),'Merhaba')
    def test_reject_empty_without_network(self):
        with self.assertRaises(ValueError):translate_text(Connection('gemini','not-a-real-key'),' ',request=lambda *_:self.fail('network'))
if __name__=='__main__':unittest.main()
