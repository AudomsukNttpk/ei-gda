import json
import unittest
from datetime import datetime
from html import unescape
from unittest.mock import patch

from config import Config
from extensions import db
from models import AuditLog, CommitteeAssignment, CommitteeReview, DocumentCheck, Standard, StandardItem, Template
from services.catalog_update import update_catalog
from services.domain_catalog import CORE_SUITES
from test_v16_domain import Base, make_pdf
from utils import json_loads

PREFIX = 'Individual Test: '


class IndividualTestTests(Base):
    def setUp(self):
        super().setUp()
        update_catalog(db.session)
        db.session.commit()
        self.suite = Template.query.filter_by(name='AI Governance & Management').one()
        self.iso = Standard.query.filter_by(code='ISO42001').one()
        self.owner_client = self.client_for(self.owner)

    def post_upload(self, client, standards=None, classification='open', ack=None, files=True, **extra):
        data = {'individual_test': '1', 'return_to': '/individual-test/ISO42001', 'test_suite_id': str(self.suite.id),
                'standard_ids': [str(x) for x in (standards or [self.iso.id])], 'domain_slug': 'general',
                'data_classification': classification, 'classification_acknowledged': classification if ack is None else ack, **extra}
        if files:
            data['pdf_files'] = (make_pdf('AI policy approved by management. Internal audit plan.'), 'doc.pdf')
        return client.post('/upload', data=data, content_type='multipart/form-data')

    def test_index_groups_standards_by_suite_and_greys_out_empty_ones(self):
        StandardItem.query.filter(StandardItem.standard_id == Standard.query.filter_by(code='ISO42112').one().id).update({'is_enabled': False})
        db.session.commit()
        html = unescape(self.owner_client.get('/individual-test').get_data(as_text=True))
        for _, name in CORE_SUITES:
            self.assertIn(name, html)
        self.assertIn('/individual-test/ISO42001', html)
        self.assertIn('/individual-test/ISO38507', html)
        self.assertNotIn('/individual-test/ISO42112', html)
        self.assertIn('ยังไม่มีเกณฑ์', html)
        self.assertIn('>Individual Test</span>', html)  # sidebar link

    def test_index_groups_references_into_standard_law_and_guideline_tabs(self):
        def page(query=''):
            return unescape(self.owner_client.get('/individual-test' + query).get_data(as_text=True))
        html = page()  # default tab is Standard (ISO)
        for label in ('Standard (ISO)', 'กฎหมาย (Law)', 'Guideline'):
            self.assertIn(label, html)
        self.assertIn('/individual-test/ISO42001', html)
        self.assertNotIn('/individual-test/TH_PDPA_2562', html)
        self.assertNotIn('/individual-test/ETDA_AI_GOV', html)
        law = page('?type=law')
        self.assertIn('/individual-test/TH_PDPA_2562', law)
        self.assertIn('/individual-test/EU_AI_ACT_2024', law)  # international regulation counts as a law
        self.assertNotIn('/individual-test/ISO42001', law)
        self.assertNotIn('/individual-test/NIST_AI_RMF', law)
        guide = page('?type=guideline')
        for code in ('ETDA_AI_GOV', 'NIST_AI_RMF', 'OECD_AI', 'DGA_DGF'):  # guideline, framework, principles, Thai standard
            self.assertIn('/individual-test/' + code, guide)
        self.assertNotIn('/individual-test/TH_PDPA_2562', guide)
        self.assertEqual(page('?type=nonsense'), html)  # unknown tab falls back to the default
        # Suites without laws are hidden on the law tab, and the TS numbers stay the real ones.
        self.assertIn('>TS04</span><h2 class="ov-h" id="it-suite-%d">AI Risk, Security & Privacy' % Template.query.filter_by(name='AI Risk, Security & Privacy').one().id, law)
        self.assertNotIn('TS01', law)

    def test_only_a_draft_standard_shows_a_status_badge(self):
        def tiles():
            return unescape(self.owner_client.get('/individual-test').get_data(as_text=True))
        html = tiles()
        self.assertIn('ฉบับร่าง', html)  # ISO42007 and others are drafts
        self.assertNotIn('ประกาศใช้แล้ว', html)
        Standard.query.filter_by(source_type='international_standard_draft').update({'source_type': 'international_standard'})
        db.session.commit()
        self.assertNotIn('ฉบับร่าง', tiles())  # final standards carry no badge

    def test_same_law_in_several_suites_keeps_the_suite_it_was_opened_from(self):
        risk = Template.query.filter_by(name='AI Risk, Security & Privacy').one()
        data_suite = Template.query.filter_by(name='AI Data Quality & Governance').one()
        for suite in (risk, data_suite):
            self.assertIn('TH_PDPA_2562', json_loads(suite.applicable_framework_codes_json))
        html = self.owner_client.get(f'/individual-test/TH_PDPA_2562?suite={data_suite.id}').get_data(as_text=True)
        self.assertIn(f'name="test_suite_id" value="{data_suite.id}"', html)
        self.assertIn(f'/individual-test?type=law#it-suite-{data_suite.id}', html)
        html = self.owner_client.get('/individual-test/TH_PDPA_2562?suite=999999').get_data(as_text=True)  # not a suite of this law
        self.assertNotIn('value="999999"', html)
        self.assertIn('id="individualForm"', html)

    def test_law_check_runs_through_the_same_individual_flow(self):
        pdpa = Standard.query.filter_by(code='TH_PDPA_2562').one()
        risk = Template.query.filter_by(name='AI Risk, Security & Privacy').one()
        response = self.post_upload(self.owner_client, standards=[pdpa.id], test_suite_id=str(risk.id),
                                    return_to='/individual-test/TH_PDPA_2562')
        self.assertIn('/run-compliance', response.headers['Location'])
        check = DocumentCheck.query.filter_by(assessment_use_case=PREFIX + 'TH_PDPA_2562').one()
        self.assertEqual((check.template_id, json_loads(check.selected_standard_ids_json)), (risk.id, [pdpa.id]))
        html = self.owner_client.get(f'/check/{check.id}').get_data(as_text=True)
        self.assertIn(f'/individual-test/TH_PDPA_2562?suite={risk.id}', html)  # back link keeps the suite

    def test_detail_page_groups_cases_and_unknown_code_is_404(self):
        html = self.owner_client.get('/individual-test/ISO42001').get_data(as_text=True)
        self.assertIn('EIGDA-ISO42001-01', html)
        self.assertIn('id="individualForm"', html)
        self.assertEqual(self.owner_client.get('/individual-test/NOPE').status_code, 404)
        admin_html = self.client_for(self.admin).get('/individual-test/ISO42001').get_data(as_text=True)
        self.assertNotIn('id="individualForm"', admin_html)
        self.assertEqual(self.client_for(self.committee).get('/individual-test').status_code, 403)

    def test_upload_takes_exactly_one_standard_and_marks_the_check(self):
        other = Standard.query.filter_by(code='ISO38507').one()
        response = self.post_upload(self.owner_client, standards=[self.iso.id, other.id])
        self.assertEqual((response.status_code, response.headers['Location']), (302, '/individual-test/ISO42001'))
        self.assertEqual(DocumentCheck.query.filter(DocumentCheck.assessment_use_case.like(PREFIX + '%')).count(), 0)
        response = self.post_upload(self.owner_client)
        self.assertIn('/run-compliance', response.headers['Location'])
        check = DocumentCheck.query.filter_by(assessment_use_case=PREFIX + 'ISO42001').one()
        self.assertEqual(json_loads(check.selected_standard_ids_json), [self.iso.id])
        self.assertEqual(check.template_id, self.suite.id)

    def test_errors_return_to_the_individual_page_only(self):
        self.assertEqual(self.post_upload(self.owner_client, files=False).headers['Location'], '/individual-test/ISO42001')
        self.assertEqual(self.post_upload(self.owner_client, ack='confidential').headers['Location'], '/individual-test/ISO42001')
        hostile = self.post_upload(self.owner_client, files=False, return_to='//evil.example/x')
        self.assertTrue(hostile.headers['Location'].endswith('/dashboard'))
        self.assertEqual(DocumentCheck.query.count(), 1)  # only the fixture check

    def test_standard_without_cases_is_rejected(self):
        StandardItem.query.filter_by(standard_id=self.iso.id).update({'is_enabled': False})
        db.session.commit()
        self.post_upload(self.owner_client)
        self.assertEqual(DocumentCheck.query.filter(DocumentCheck.assessment_use_case.like(PREFIX + '%')).count(), 0)

    def test_confidential_individual_check_never_reaches_gemini(self):
        self.post_upload(self.owner_client, classification='confidential')
        check = DocumentCheck.query.filter_by(assessment_use_case=PREFIX + 'ISO42001').one()
        with patch('app.score_with_gemini', side_effect=AssertionError('sent to Gemini')) as gemini, \
                patch('app.gemini_enabled', return_value=True), \
                patch('app.local_model_enabled', return_value=True), \
                patch('app.score_with_local_model', return_value={'used': True, 'items': []}) as local:
            self.owner_client.post(f'/check/{check.id}/run-compliance')
        gemini.assert_not_called()
        local.assert_called_once()

    def test_derived_criteria_carry_a_note(self):
        html = unescape(self.owner_client.get('/individual-test/ISO42001').get_data(as_text=True))
        self.assertIn('ไม่ใช่ข้อกำหนดทางการ', html)
        self.assertNotIn('EIGDA-ISO42001-01 ', unescape(self.owner_client.get('/individual-test/ISO38507').get_data(as_text=True)))

    def test_retired_legacy_criteria_are_not_listed_or_scored(self):
        html = self.owner_client.get('/individual-test/ISO42001').get_data(as_text=True)
        self.assertIn('20 เกณฑ์ตรวจ', html)
        self.assertNotIn('>4.1</strong>', html)

    def test_committee_sees_result_without_dead_back_button(self):
        self.post_upload(self.owner_client)
        check = DocumentCheck.query.filter_by(assessment_use_case=PREFIX + 'ISO42001').one()
        db.session.add(CommitteeAssignment(check_id=check.id, committee_user_id=self.committee.id, is_active=True))
        db.session.commit()
        html = self.client_for(self.committee).get(f'/check/{check.id}').get_data(as_text=True)
        self.assertIn('Individual Test', html)
        self.assertNotIn('กลับไป Individual Test', html)

    def test_committee_review_saves_confirmed_and_counts_old_reviews_as_confirmed(self):
        self.post_upload(self.owner_client)
        check = DocumentCheck.query.filter_by(assessment_use_case=PREFIX + 'ISO42001').one()
        db.session.add(CommitteeAssignment(check_id=check.id, committee_user_id=self.committee.id, is_active=True))
        db.session.commit()
        first, second = StandardItem.query.filter_by(standard_id=self.iso.id, is_enabled=True).order_by(StandardItem.order_index).limit(2).all()
        committee, url = self.client_for(self.committee), f'/committee/check/{check.id}/review'
        committee.post(url, data={f'score_{first.id}': '3', f'ack_{first.id}': '1', f'comment_{first.id}': 'SHOWN-AT-ONCE', f'score_{second.id}': '2', f'ack_{second.id}': '0', f'comment_{second.id}': 'STILL-DRAFT'})
        review = CommitteeReview.query.filter_by(check_id=check.id).one()
        saved = json_loads(review.scores_json)
        self.assertIs(saved[str(first.id)]['confirmed'], True)
        self.assertIs(saved[str(second.id)]['confirmed'], False)
        # An Individual Test has no workflow, so the owner reads each confirmed item right away and never waits.
        check.compliance_results_json = json.dumps([{'item_code': saved[str(first.id)]['item_code'], 'title': 't', 'standard': 'ISO42001', 'score': 2}])
        db.session.commit()  # the comparison page lists the system's items, so the check needs a result to hang comments on
        owner_page = self.owner_client.get(f'/check/{check.id}/comparison').get_data(as_text=True)
        self.assertIn('SHOWN-AT-ONCE', owner_page)
        self.assertNotIn('STILL-DRAFT', owner_page)
        self.assertNotIn('รอกรรมการยืนยันผล', owner_page)
        # A review saved before the flag existed has no 'confirmed' key; its items were submitted, so they show as confirmed.
        for entry in saved.values():
            entry.pop('confirmed')
        review.scores_json = json.dumps(saved)
        db.session.commit()
        html = committee.get(url).get_data(as_text=True)
        self.assertIn(f'name="ack_{first.id}" value="1"', html)
        self.assertIn(f'name="ack_{second.id}" value="1"', html)

    def test_resaving_a_committee_review_logs_what_changed_without_the_comment_text(self):
        self.post_upload(self.owner_client)
        check = DocumentCheck.query.filter_by(assessment_use_case=PREFIX + 'ISO42001').one()
        db.session.add(CommitteeAssignment(check_id=check.id, committee_user_id=self.committee.id, is_active=True))
        db.session.commit()
        first, second = StandardItem.query.filter_by(standard_id=self.iso.id, is_enabled=True).order_by(StandardItem.order_index).limit(2).all()
        committee, url = self.client_for(self.committee), f'/committee/check/{check.id}/review'
        committee.post(url, data={f'score_{first.id}': '3', f'ack_{first.id}': '1', f'score_{second.id}': '2', f'ack_{second.id}': '0'})
        self.assertIn('first save', AuditLog.query.filter_by(action='save_committee_review').one().detail)
        committee.post(url, data={f'score_{first.id}': '4', f'ack_{first.id}': '1', f'score_{second.id}': '2', f'ack_{second.id}': '1', f'comment_{second.id}': 'PRIVATE-TEXT'})
        detail = AuditLog.query.filter_by(action='save_committee_review').order_by(AuditLog.id.desc()).first().detail
        self.assertIn('score 3->4', detail)
        self.assertIn('confirmed False->True', detail)
        self.assertIn('comment edited', detail)
        self.assertNotIn('PRIVATE-TEXT', detail)

    def test_dashboard_form_cannot_fake_the_individual_marker(self):
        data = {'test_suite_id': str(self.suite.id), 'standard_ids': [str(self.iso.id)], 'domain_slug': 'general',
                'data_classification': 'open', 'classification_acknowledged': 'open',
                'assessment_use_case': PREFIX + 'ISO42001', 'pdf_files': (make_pdf('AI policy.'), 'doc.pdf')}
        self.owner_client.post('/upload', data=data, content_type='multipart/form-data')
        check = DocumentCheck.query.order_by(DocumentCheck.id.desc()).first()
        self.assertEqual(check.assessment_use_case, '')

    def test_recent_times_are_shown_in_the_local_time_zone(self):
        self.post_upload(self.owner_client)
        check = DocumentCheck.query.filter_by(assessment_use_case=PREFIX + 'ISO42001').one()
        self.app.config['APP_TIMEZONE'] = 'Asia/Bangkok'  # not the machine's .env value
        check.created_at = datetime(2026, 12, 4, 6, 20)  # stored as UTC
        db.session.commit()
        for path in ('/individual-test', '/individual-test/ISO42001'):
            html = self.owner_client.get(path).get_data(as_text=True)
            self.assertIn('2026-12-04 13:20', html, path)  # Asia/Bangkok is UTC+7
            self.assertNotIn('2026-12-04 06:20', html, path)

    def test_result_page_has_back_link_instead_of_domain_review(self):
        self.post_upload(self.owner_client)
        check = DocumentCheck.query.filter_by(assessment_use_case=PREFIX + 'ISO42001').one()
        html = self.owner_client.get(f'/check/{check.id}').get_data(as_text=True)
        self.assertIn('กลับไป Individual Test', html)
        self.assertNotIn('Domain Evidence Review', html)
        recent = self.owner_client.get('/individual-test').get_data(as_text=True)
        self.assertIn(f'/check/{check.id}', recent)


class TimeZoneSettingTests(unittest.TestCase):
    def test_unknown_time_zone_stops_the_app_at_start(self):
        from app import create_app
        with patch.multiple(Config, SQLALCHEMY_DATABASE_URI='sqlite://', SQLALCHEMY_ENGINE_OPTIONS={},
                            THAID_ENABLED=False, APP_TIMEZONE='Mars/Olympus'):
            with self.assertRaises(KeyError):  # ZoneInfoNotFoundError is a KeyError
                create_app()
