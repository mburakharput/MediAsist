"""Faz 6 local API and external import contracts; no real network/credentials."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'uygulama'))
from Faz6AltyaziOnerileri import LocalEndpoint, read_report, matching_subtitle, propose_local, validate_proposal, SCHEMA
from Faz6OneriPaneli import SuggestionReportDialog
from PySide6 import QtWidgets as W

class Response(BytesIO):
    headers={}
    def __enter__(self): return self
    def __exit__(self,*_): self.close()

class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = W.QApplication.instance() or W.QApplication([])
    def test_only_loopback_endpoint(self):
        for url in ('https://127.0.0.1:11434/api/chat','http://example.com:11434/api/chat',
                    'http://localhost:11434/api/chat','http://127.0.0.2:11434/api/chat',
                    'http://127.0.0.1:11434/admin','http://user:secret@127.0.0.1:11434/api/chat',
                    'http://127.0.0.1:11434/api/chat?x=1'):
            with self.subTest(url=url),self.assertRaises(ValueError):LocalEndpoint(url,'model')
        self.assertEqual(LocalEndpoint('http://127.0.0.1:11434/api/chat','model').model,'model')
        self.assertEqual(LocalEndpoint('http://[::1]:11434/v1/chat/completions','model').model,'model')
    def test_ollama_explicit_request(self):
        def send(req,timeout):
            self.assertEqual(timeout,25)
            self.assertEqual(req.full_url,'http://127.0.0.1:11434/api/chat')
            payload=json.loads(req.data)
            self.assertFalse(payload['stream'])
            self.assertIn('Selected',payload['messages'][0]['content'].replace('SELECTED','Selected'))
            return Response(b'{"message":{"content":"Merhaba"}}')
        self.assertEqual(propose_local(LocalEndpoint('http://127.0.0.1:11434/api/chat','demo'),'Hello',request=send),'Merhaba')
    def test_openai_compatible(self):
        def send(req,timeout):
            self.assertEqual(json.loads(req.data)['model'],'local')
            return Response(b'{"choices":[{"message":{"content":"Merhaba"}}]}')
        self.assertEqual(propose_local(LocalEndpoint('http://[::1]:1234/v1/chat/completions','local'),'Hello',request=send),'Merhaba')
    def test_preserve_tags_and_lines(self):
        self.assertEqual(validate_proposal('<i>Hello</i>\nWorld','<i>Merhaba</i>\nDunya'),'<i>Merhaba</i>\nDunya')
        for text in ('Merhaba','<b>Merhaba</b>\nDunya',''):
            with self.assertRaises(ValueError):validate_proposal('<i>Hello</i>\nWorld',text)

    def test_tag_order_and_nesting_must_match_source(self):
        source = '<i><b>Hello</b></i>'
        self.assertEqual(validate_proposal(source, '<i><b>Merhaba</b></i>'), '<i><b>Merhaba</b></i>')
        for proposed in ('</i>Hello<i>', '<b><i>Merhaba</i></b>', '<i><b>Merhaba</i></b>', '<i>Merhaba'):
            with self.subTest(proposed=proposed), self.assertRaises(ValueError):
                validate_proposal(source, proposed)
    def test_large_response_rejected(self):
        with self.assertRaises(ValueError):propose_local(LocalEndpoint('http://127.0.0.1:11434/api/chat','model'),'Hello',request=lambda req,timeout:Response(b'a'*131073))
    def test_report_version_and_sha(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);srt=root/'a.srt';srt.write_text('1\n00:00:01,000 --> 00:00:03,000\nHello\n')
            h=hashlib.sha256(srt.read_bytes()).hexdigest()
            obj={'schema':SCHEMA,'subtitle_sha256':h,'source_video_id':'video-1','episode_id':'S01E01',
                'language':'en','model':'external','cues':[{'start_ms':1000,'end_ms':3000,'source_text':'Hello','suggested_text':'Merhaba'}]}
            path=root/'report.json';path.write_text(json.dumps(obj))
            report=read_report(path)
            self.assertTrue(matching_subtitle(report,srt))
            srt.write_text(srt.read_text()+'\n')
            self.assertFalse(matching_subtitle(report,srt))

    def test_report_dialog_filters_status_time_and_kind(self):
        rows = [
            {'start_ms': 100, 'end_ms': 900, 'source_text': 'a', 'suggested_text': 'A',
             'status': 'accepted', 'kind': 'translation'},
            {'start_ms': 1000, 'end_ms': 1800, 'source_text': 'b', 'suggested_text': 'B',
             'status': 'review', 'kind': 'translation'},
            {'start_ms': 1200, 'end_ms': 1900, 'source_text': 'c', 'suggested_text': 'C',
             'status': 'review', 'kind': 'timing'},
        ]
        dialog = SuggestionReportDialog(None, {'cues': rows, 'subtitle_sha256': 'a' * 64})
        try:
            dialog.status_filter.setCurrentIndex(dialog.status_filter.findData('review'))
            dialog.kind_filter.setCurrentIndex(dialog.kind_filter.findData('translation'))
            dialog.from_ms.setValue(900)
            dialog.to_ms.setValue(1800)
            self.assertEqual(dialog.visible_cues, [rows[1]])
            self.assertEqual(dialog.table.rowCount(), 1)
            self.assertIn('Tür: translation', dialog.details.toPlainText())
        finally:
            dialog.close(); dialog.deleteLater(); self.app.processEvents()
    def test_unverified_report_is_readonly(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'r.json';p.write_text(json.dumps({'schema':SCHEMA,'cues':[]}))
            self.assertFalse(matching_subtitle(read_report(p),None))
    def test_reject_unsafe_reports(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name,content in [('bad.json','{"schema":"unsupported","cues":[]}'),
                                 ('time.json',json.dumps({'schema':SCHEMA,'cues':[{'start_ms':2000,'end_ms':1000}]})),
                                 ('huge.json','x'*(4*1024*1024+1))]:
                p=root/name;p.write_text(content)
                with self.subTest(name=name),self.assertRaises(ValueError):read_report(p)
    def test_vtt_and_srt_import(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            srt=root/'source.srt';srt.write_text('1\n00:00:01,000 --> 00:00:02,000\nHello\n')
            vtt=root/'source.vtt';vtt.write_text('WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\n')
            for p in (srt,vtt):
                report=read_report(p)
                self.assertEqual(len(report['cues']),1)
                self.assertEqual(report['cues'][0]['start_ms'],1000)
                self.assertIsNone(report['subtitle_sha256'])
    def test_no_network_on_invalid_text(self):
        with self.assertRaises(ValueError):propose_local(LocalEndpoint('http://127.0.0.1:11434/api/chat','demo'),' ',request=lambda *_:self.fail('network'))

if __name__=='__main__': unittest.main()
