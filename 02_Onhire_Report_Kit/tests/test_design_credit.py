"""Exercise design attribution on the files an operator actually opens or prints."""
import re
import sys
import unittest
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from pathlib import Path

from openpyxl import load_workbook

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
import build_showcase
from design_credit import DESIGN_ID
from test_report_regressions import fixture, report, run, temporary_site


class DesignMeta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.identifiers = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'meta' and values.get('name') == 'mygear-design-id':
            self.identifiers.append(values.get('content'))


class DesignCredit(unittest.TestCase):
    def test_customer_outputs_credit_designer_and_preserve_preparer_and_source(self):
        credit = 'Created by Andrew Fisher'
        preparer = 'Example Report Preparer'
        with temporary_site() as base:
            fixture(base)
            with Path(base, 'JOB.txt').open('a', encoding='utf-8') as config:
                config.write(f'author: {preparer}\n')
            directory = run(base)
            workbook = load_workbook(next(directory.glob('*.xlsx')))
            try:
                self.assertEqual(workbook.properties.creator, "Andrew Fisher")
                self.assertEqual(workbook.properties.keywords, DESIGN_ID)
                self.assertIn(credit, str(workbook['Cover']['A1'].value))
                self.assertEqual(workbook['Cover'].oddFooter.left.text, credit)
            finally:
                workbook.close()
            pdf = next(directory.glob('*.pdf')).read_bytes()
            self.assertIn(b'/Author (Andrew Fisher)', pdf)
            self.assertIn(b'/Keywords (' + DESIGN_ID.encode('ascii') + b')', pdf)
            message = BytesParser(policy=policy.default).parsebytes(next(directory.glob('*.eml')).read_bytes())
            self.assertEqual(message["X-Report-Author"], "Andrew Fisher")
            self.assertEqual(str(message["X-MyGear-Design-ID"]).strip(), DESIGN_ID)
            for kind in ('plain', 'html'):
                body = message.get_body(preferencelist=(kind,)).get_content()
                self.assertIn(credit, body)
                self.assertIn(preparer, body)
                self.assertIn('issue transaction', body)
                if kind == 'html':
                    self.assertIn('Built from the SiteIQ exports', body)
                self.assertNotRegex(re.sub(r'<[^>]+>', '', body), r'(?i)powered\s+by\s+siteiq')

            for source in Path(base, 'Data_SiteIQ').glob('*.xlsx'):
                source_book = load_workbook(source)
                source_book['REFERENCE_INFO']['C2'] = '06/11/2026 05:05 AM'
                source_book.save(source)
                source_book.close()
            data = build_showcase.build_data(report, base)
            build_showcase.write_onhire(data, directory)
            for html in (build_showcase.render(data, {}), Path(directory, 'onhire.html').read_text(encoding='utf-8')):
                parser = DesignMeta()
                parser.feed(html)
                self.assertEqual(parser.identifiers, [DESIGN_ID])
                self.assertEqual(html.count(DESIGN_ID), 1)
                self.assertIn(credit, html)
                self.assertIn('SiteIQ pull', html)
            register = load_workbook(directory / 'onhire.xlsx', read_only=True)
            try:
                self.assertEqual(register.properties.keywords, DESIGN_ID)
            finally:
                register.close()
