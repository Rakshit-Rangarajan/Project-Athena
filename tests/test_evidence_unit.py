"""Isolated input normalization tests; no database or service calls."""
import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('evidence',Path(__file__).parents[1]/'app/evidence.py')
e=importlib.util.module_from_spec(spec);spec.loader.exec_module(e)

def record(**changes):
    result={'external_id':'message-1','text':'Please deliver the report.','occurred_at':'2026-10-14T17:00:00+05:30','source_ref':'source:message-1'}
    result.update(changes)
    return result

class EvidenceUnitTest(unittest.TestCase):
    def test_normalizes_time_without_mutating_source(self):
        original=record(text='ಸುದ್ದಿ — café')
        result=e.normalize_record(original)
        self.assertEqual(result['occurred_at'],'2026-10-14T11:30:00+00:00')
        self.assertEqual(result['text'],original['text'])
        self.assertEqual(original['occurred_at'],'2026-10-14T17:00:00+05:30')

    def test_rejects_wrong_shapes_and_unexpected_metadata(self):
        for invalid in (None,[],{},dict(record(),credentials='must not be accepted')):
            with self.assertRaises(ValueError):e.normalize_record(invalid)

    def test_rejects_invalid_or_naive_time(self):
        for timestamp in ('2026-10-14T17:00:00','not-a-time'):
            with self.assertRaises(ValueError):e.normalize_record(record(occurred_at=timestamp))

    def test_text_validation_and_provider_normalization(self):
        self.assertEqual(e.provider_name(' Outlook '),'Outlook')
        self.assertEqual(e.text('','cursor',10),'')
        for value in (None,1,'',' '*5,'x'*81):
            with self.assertRaises(ValueError):e.provider_name(value)
        for field,limit in (('external_id',240),('text',100000),('occurred_at',100),('source_ref',2000)):
            for value in (None,'','x'*(limit+1)):
                with self.assertRaises(ValueError):e.normalize_record(record(**{field:value}))

