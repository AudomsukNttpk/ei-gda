"""MHESI pilot acceptance tests. SQLite in a temp folder, synthetic DEMO data only, no model calls.

Each test class maps to one pass criterion in docs/PILOT_HANDOFF.md.
"""
import io
import re
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from config import Config

ROOT = Path(__file__).resolve().parents[1]
_TEMPLATE = {}


def _build_template():
    """Seed the DEMO once into a template database; each test copies it (seeding takes seconds)."""
    if _TEMPLATE:
        return _TEMPLATE
    work = tempfile.mkdtemp(prefix='pilot-template-')
    with patch.multiple(Config, SQLALCHEMY_DATABASE_URI=f'sqlite:///{work}/demo.db', SQLALCHEMY_ENGINE_OPTIONS={}, THAID_ENABLED=False,
                        GEMINI_API_KEY='', LOCAL_MODEL_API_URL='', UPLOAD_FOLDER=f'{work}/uploads', REPORT_FOLDER=f'{work}/reports', DEMO_MODE=True):
        from app import create_app
        app = create_app()
        app.config.update(TESTING=True, SECRET_KEY='pilot-test-only')
        from migrate_mhesi_pilot import run
        run(app)
        from services.pilot_demo import seed
        _TEMPLATE.update(seed(app, 'Demo-Pilot-2569'), work=work)
        from extensions import db
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
    return _TEMPLATE


class PilotBase(unittest.TestCase):
    def setUp(self):
        template = _build_template()
        self.work = tempfile.mkdtemp(prefix='pilot-test-')
        shutil.copy(f"{template['work']}/demo.db", f'{self.work}/demo.db')
        shutil.copytree(f"{template['work']}/uploads", f'{self.work}/uploads')
        self.patcher = patch.multiple(Config, SQLALCHEMY_DATABASE_URI=f'sqlite:///{self.work}/demo.db', SQLALCHEMY_ENGINE_OPTIONS={},
                                      THAID_ENABLED=False, GEMINI_API_KEY='', LOCAL_MODEL_API_URL='', UPLOAD_FOLDER=f'{self.work}/uploads',
                                      REPORT_FOLDER=f'{self.work}/reports', DEMO_MODE=True)
        self.patcher.start()
        from app import create_app
        self.app = create_app()
        self.app.config.update(TESTING=True, SECRET_KEY='pilot-test-only', UPLOAD_FOLDER=f'{self.work}/uploads')
        self.ctx = self.app.app_context()
        self.ctx.push()
        from extensions import db
        self.db = db
        self.case_a, self.case_b = template['case_a'], template['case_b']

    def tearDown(self):
        self.db.session.remove()
        self.db.engine.dispose()
        self.ctx.pop()
        self.patcher.stop()
        shutil.rmtree(self.work, ignore_errors=True)

    def user(self, key):
        from models import User
        return User.query.filter_by(email=f'{key}@demo.invalid').first()

    def client(self, key):
        from services import access_policy as ap
        user = self.user(key)
        client = self.app.test_client()
        from models import OrganizationMembership
        rows = OrganizationMembership.query.filter_by(user_id=user.id, is_active=True).all()
        with client.session_transaction() as s:
            s.update(user_id=user.id, role=user.role, email=user.email, full_name=user.full_name, org_id=rows[0].organization_id if rows else None)
        return client

    def assessment(self, aid):
        from models import DomainAssessment
        self.db.session.expire_all()
        return self.db.session.get(DomainAssessment, aid)

    def b_file(self):
        from models import DocumentFile
        return DocumentFile.query.filter_by(check_id=self.assessment(self.case_b).check_id).first()

    def post(self, client, path, **data):
        return client.post(path, data=data)

    # Case B through the real routes, as the browser would do it.
    def submit_b(self):
        a = self.assessment(self.case_b)
        r = self.post(self.client('buu.staff'), f'/assessments/{a.id}/workflow/submit', version=a.workflow_version, note='ส่งงาน')
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True)[:400])

    def assign_b(self, committee='committee1'):
        a = self.assessment(self.case_b)
        r = self.post(self.client('ops.coordinator'), f'/assessments/{a.id}/workflow/assign', version=a.workflow_version, committee_user_id=self.user(committee).id)
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True)[:400])

    def start_b(self, committee='committee1'):
        a = self.assessment(self.case_b)
        self.assertEqual(self.post(self.client(committee), f'/assessments/{a.id}/workflow/start-review', version=a.workflow_version).status_code, 302)


class TimeZoneDisplay(PilotBase):
    """Times are stored as naive UTC; every page must show them in the pilot's time zone (Asia/Bangkok, UTC+7)."""

    def test_workflow_and_notification_pages_show_thai_time(self):
        from models import Notification, WorkflowEvent
        self.app.config['APP_TIMEZONE'] = 'Asia/Bangkok'  # not the machine's .env value
        self.submit_b()
        a = self.assessment(self.case_b)
        event = WorkflowEvent.query.filter_by(assessment_id=a.id).order_by(WorkflowEvent.id.desc()).first()
        event.created_at = datetime(2026, 12, 4, 6, 20)
        a.submitted_at = datetime(2026, 12, 4, 6, 20)
        note = Notification.query.order_by(Notification.id.desc()).first()
        note.created_at = datetime(2026, 12, 4, 6, 20)
        recipient = self.db.session.get(__import__('models').User, note.user_id).email.split('@')[0]
        self.db.session.commit()
        for key, path in (('buu.staff', f'/assessments/{a.id}/workflow'), (recipient, '/notifications')):
            html = self.client(key).get(path).get_data(as_text=True)
            self.assertIn('2026-12-04 13:20', html, path)
            self.assertNotIn('2026-12-04 06:20', html, path)

    def test_today_is_the_thai_date_not_the_server_date(self):
        from datetime import timezone
        from utils import local_today
        # 19:00 UTC on the 16th is already 02:00 on the 17th in Thailand: a due date of the 16th is overdue.
        late_evening_utc = datetime(2026, 12, 16, 19, 0, tzinfo=timezone.utc)
        self.assertEqual(local_today(late_evening_utc), date(2026, 12, 17))
        self.assertEqual(local_today(datetime(2026, 12, 16, 16, 59, tzinfo=timezone.utc)), date(2026, 12, 16))
        from services import workflow as wf
        with patch('services.workflow.local_today', return_value=date(2026, 12, 17)):
            self.assertTrue(wf.is_overdue(date(2026, 12, 16), 'in_review'))
            self.assertFalse(wf.is_overdue(date(2026, 12, 17), 'in_review'))

    def test_admin_audit_log_shows_thai_time(self):
        from models import AuditLog
        self.app.config['APP_TIMEZONE'] = 'Asia/Bangkok'
        row = AuditLog(user_id=self.user('admin').id, actor_email='admin@demo.invalid', action='tz_probe', created_at=datetime(2026, 12, 4, 6, 20, 5))
        self.db.session.add(row)
        self.db.session.commit()
        html = self.client('admin').get('/admin/logs').get_data(as_text=True)
        self.assertIn('2026-12-04 13:20:05', html)
        self.assertNotIn('2026-12-04 06:20:05', html)

    def test_submit_forms_tell_the_user_the_wait_is_minutes(self):
        html = self.client('buu.staff').get(f'/assessments/{self.assessment(self.case_b).id}/workflow').get_data(as_text=True)
        form = html[html.index("workflow/submit"):][:600]
        self.assertIn('data-loading-message', form)
        self.assertIn('หลายนาที', form)

    def test_no_template_prints_a_stored_time_without_converting_it(self):
        offenders = [f'{p}:{n}' for p in Path('templates').rglob('*.html') for n, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1) if '.strftime(' in line]
        self.assertEqual(offenders, [], 'use |localtime instead of strftime so the page shows Thai time')


class UsabilityPolish(PilotBase):
    """Buttons a user needs next must be visible without hunting for a folded section."""

    def test_start_assessment_form_is_open_even_when_the_round_already_has_work(self):
        self.assertTrue(self.assessment(self.case_b))  # the round already has an assessment for this organization
        html = self.client('buu.coordinator').get('/rounds').get_data(as_text=True)
        head = html[:html.index('เริ่มงานประเมินในรอบนี้')]
        self.assertTrue(head[head.rindex('<details'):].startswith('<details class="acc mt-2" open>'))


class WorkflowGuidance(PilotBase):
    """The workflow page tells the reviewer what blocks "confirm" and the coordinator when nobody is reviewing."""

    def _open_critical_issue(self, a):
        self.submit_b(); self.assign_b(); self.start_b()
        staff_id = self.user('buu.staff').id
        r = self.post(self.client('committee1'), f'/assessments/{a.id}/workflow/raise-issue', control_id='HED-03', severity='critical',
                      reason='ยังไม่พบช่องทางขอทบทวนผล', evidence_required='ประกาศช่องทางขอทบทวน', responsible_user_id=staff_id,
                      due_on=str(date.today() + timedelta(days=7)))
        self.assertEqual(r.status_code, 302)

    def test_confirm_form_lists_what_is_still_missing_and_matches_the_server_rule(self):
        a = self.assessment(self.case_b)
        self._open_critical_issue(a)
        page = self.client('committee1').get(f'/assessments/{a.id}/workflow').get_data(as_text=True)
        self.assertIn('ยังต้องทำก่อนยืนยัน', page)
        self.assertIn('ปิดประเด็นสำคัญมากที่ยังเปิด', page)
        self.assertIn('HED-03', page[page.index('confirmTodo'):][:900])
        a = self.assessment(a.id)
        refused = self.post(self.client('committee1'), f'/assessments/{a.id}/workflow/confirm', version=a.workflow_version)
        self.assertEqual(refused.status_code, 400)  # the list is exactly what the server enforces
        self.assertIn('HED-03', refused.get_data(as_text=True))

    def test_rows_that_need_a_judgement_are_marked_and_come_first(self):
        a = self.assessment(self.case_b)
        self._open_critical_issue(a)
        page = self.client('committee1').get(f'/assessments/{a.id}/workflow').get_data(as_text=True)
        self.assertIn('ต้องบันทึกก่อนยืนยัน', page)
        marked = page.index('ต้องบันทึกก่อนยืนยัน')
        first_row = page.index('<tr id="f-', page.index('resHead'))
        self.assertLess(first_row, marked)  # the marked row is the first one in the table
        self.assertLess(marked - first_row, 900)

    def test_owner_gets_a_link_from_an_issue_to_the_evidence_it_asks_for(self):
        a = self.assessment(self.case_b)
        self._open_critical_issue(a)
        a = self.assessment(a.id)
        self.assertEqual(self.post(self.client('committee1'), f'/assessments/{a.id}/workflow/request-changes', version=a.workflow_version).status_code, 302)
        owner = self.client('buu.staff')
        page = owner.get(f'/assessments/{a.id}/workflow').get_data(as_text=True)
        self.assertIn('แนบหลักฐานของข้อนี้', page)
        link = re.search(r'href="(/assessments/\d+/step/5#ev-[^"]+)"', page)
        self.assertIsNotNone(link, 'each requirement of the issue\'s control should be linked')
        target = link.group(1).split('#')[1]
        step = owner.get(link.group(1).split('#')[0]).get_data(as_text=True)
        self.assertIn(f'id="{target}"', step)  # the anchor the link points at exists on the evidence page

    def test_owner_reads_an_issue_as_soon_as_it_is_raised_not_when_changes_are_requested(self):
        # The "owner sees this immediately" label on the issues section depends on this.
        a = self.assessment(self.case_b)
        self._open_critical_issue(a)
        page = self.client('buu.staff').get(f'/assessments/{a.id}/workflow').get_data(as_text=True)
        self.assertEqual(self.assessment(a.id).workflow_status, 'in_review')
        self.assertIn('ยังไม่พบช่องทางขอทบทวนผล', page)

    def test_coordinator_is_warned_when_every_reviewer_was_revoked(self):
        a = self.assessment(self.case_b)
        self.submit_b(); self.assign_b()
        coord = self.client('ops.coordinator')
        self.assertNotIn('noReviewer', coord.get(f'/assessments/{a.id}/workflow').get_data(as_text=True))
        self.post(coord, f'/assessments/{a.id}/workflow/revoke', committee_user_id=self.user('committee1').id, note='กรรมการไม่ว่างรับงานนี้')
        page = coord.get(f'/assessments/{a.id}/workflow').get_data(as_text=True)
        self.assertIn('noReviewer', page)
        self.assertIn('ต้องมอบหมายกรรมการใหม่', page)
        self.assign_b()  # assigning again clears it
        self.assertNotIn('noReviewer', coord.get(f'/assessments/{a.id}/workflow').get_data(as_text=True))


class ModelCallHoldsNoWriteLock(PilotBase):
    """A minute-long model call must not sit inside an open write transaction (SQLite would block every other writer)."""

    def test_no_transaction_is_open_while_the_model_runs_and_submit_stays_one_commit(self):
        from services import domain_orchestrator as orch
        seen = {}
        real = orch._call_model

        def spy(*args, **kwargs):
            seen['in_transaction'] = self.db.session().in_transaction()
            seen['status'] = self.assessment(a.id).workflow_status
            return real(*args, **kwargs)

        a = self.assessment(self.case_b)
        with patch.object(orch, '_call_model', side_effect=spy):
            self.submit_b()
        self.assertEqual(seen.get('in_transaction'), False, 'the write transaction must be committed before the model is called')
        self.assertEqual(seen.get('status'), 'draft')  # the status change had not happened yet, so it cannot be half-applied if the call fails
        self.assertEqual(self.assessment(a.id).workflow_status, 'submitted')

    def test_every_run_scores_the_standards_with_hybrid_kg_and_holds_no_lock(self):
        from services import domain_orchestrator as orch
        calls = []

        def fake(text, items, evidence_map=None, instruction=None):
            calls.append(('controls' if instruction else 'standards', self.db.session().in_transaction()))
            return {'used': True, 'items': []}

        a = self.assessment(self.case_b)
        with patch.object(orch, 'local_model_enabled', return_value=True), patch.object(orch, 'score_with_local_model', side_effect=fake):
            self.assertEqual(self.client('buu.staff').post(f'/assessments/{a.id}/run').status_code, 302)  # no checkbox to tick
        self.assertEqual([c[0] for c in calls], ['controls', 'standards'], self.assessment(a.id).run_note)
        self.assertEqual(calls[1][1], False)
        self.assertIn('Hybrid KG:', self.assessment(a.id).run_note)

    def test_a_failed_standards_run_does_not_leave_the_earlier_score_on_screen(self):
        from services import domain_orchestrator as orch
        from models import DocumentCheck
        down = []

        def fake(text, items, evidence_map=None, instruction=None):
            if down and not instruction:
                return {'used': False, 'error': 'timed out', 'items': []}
            return {'used': True, 'items': [{'item_code': i['item_code'], 'score': 5} for i in items]}

        a = self.assessment(self.case_b)
        owner = self.client('buu.staff')
        with patch.object(orch, 'local_model_enabled', return_value=True), patch.object(orch, 'score_with_local_model', side_effect=fake):
            owner.post(f'/assessments/{a.id}/run')
            check = self.db.session.get(DocumentCheck, self.assessment(a.id).check_id)
            old = f'{check.compliance_score}%'
            self.assertTrue(check.compliance_results_json)
            down.append(1)
            owner.post(f'/assessments/{a.id}/run')
        check = self.db.session.get(DocumentCheck, self.assessment(a.id).check_id)
        self.assertEqual((check.compliance_results_json, check.standard_summary_json, check.compliance_score, check.maturity_level), (None, None, 0.0, None))
        page = owner.get(f'/assessments/{a.id}/results').get_data(as_text=True)
        self.assertIn('ไม่มีผลจากระบบ', page)
        self.assertNotIn(old, page)
        for url in (f'/check/{check.id}', f'/check/{check.id}/comparison'):
            r = owner.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertIn('ไม่มีผลจากระบบ', r.get_data(as_text=True), url)

    def test_a_file_added_while_submitting_stops_the_submission(self):
        from services import domain_orchestrator as orch
        from models import DocumentFile, SubmissionRevision
        check_id = self.assessment(self.case_b).check_id
        added = []

        def fake(text, items, evidence_map=None, instruction=None):
            if not added:  # a colleague attaches a file while the first submit is being scored
                added.append(1)
                self.db.session.add(DocumentFile(check_id=check_id, original_filename='late.pdf', stored_filename='late.pdf', page_count=1,
                                                 content_hash='late', disclosure_class='open'))
                self.db.session.commit()
            return {'used': True, 'items': []}

        a = self.assessment(self.case_b)
        with patch.object(orch, 'local_model_enabled', return_value=True), patch.object(orch, 'score_with_local_model', side_effect=fake):
            r = self.post(self.client('buu.staff'), f'/assessments/{a.id}/workflow/submit', version=a.workflow_version)
        self.assertEqual((len(added), r.status_code), (1, 409))
        self.assertEqual(self.assessment(a.id).workflow_status, 'draft')
        self.assertEqual(SubmissionRevision.query.filter_by(assessment_id=a.id).count(), 0)

    def test_a_second_submit_that_loses_the_race_keeps_the_submitted_standards_score(self):
        from services import domain_orchestrator as orch
        from models import DocumentCheck
        check_id = self.assessment(self.case_b).check_id
        won = []

        def fake(text, items, evidence_map=None, instruction=None):
            if instruction and not won:  # while this submit scores the Controls, another one finishes first
                won.append(1)
                a = self.assessment(self.case_b)
                a.workflow_status, a.workflow_version = 'submitted', a.workflow_version + 1
                check = self.db.session.get(DocumentCheck, check_id)
                check.compliance_results_json, check.compliance_score = '[{"item_code": "WINNER"}]', 77.0
                self.db.session.commit()
            return {'used': True, 'items': []} if instruction else {'used': False, 'error': 'timed out', 'items': []}

        a = self.assessment(self.case_b)
        with patch.object(orch, 'local_model_enabled', return_value=True), patch.object(orch, 'score_with_local_model', side_effect=fake):
            r = self.post(self.client('buu.staff'), f'/assessments/{a.id}/workflow/submit', version=a.workflow_version)
        self.assertEqual(r.status_code, 409)
        self.db.session.expire_all()
        check = self.db.session.get(DocumentCheck, check_id)
        self.assertEqual((check.compliance_results_json, check.compliance_score), ('[{"item_code": "WINNER"}]', 77.0))

    def _model_calls_during(self, fn):
        from services import domain_orchestrator as orch
        calls = []
        real = orch._call_model

        def spy(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        with patch.object(orch, '_call_model', side_effect=spy):
            response = fn()
        return response, len(calls)

    def test_a_refused_submit_or_resubmit_never_starts_the_model(self):
        a = self.assessment(self.case_b)
        owner = self.client('buu.staff')
        # Stale version on a draft: refused with 409 and no model run.
        r, calls = self._model_calls_during(lambda: self.post(owner, f'/assessments/{a.id}/workflow/submit', version=a.workflow_version + 5))
        self.assertEqual((r.status_code, calls), (409, 0))
        self.submit_b(); self.assign_b(); self.start_b()
        a = self.assessment(a.id)
        # Wrong status (already in review): submit and resubmit are both refused with 400 and no model run.
        for action in ('submit', 'resubmit'):
            r, calls = self._model_calls_during(lambda: self.post(owner, f'/assessments/{a.id}/workflow/{action}', version=a.workflow_version))
            self.assertEqual((r.status_code, calls), (400, 0), action)
        a.workflow_status = 'confirmed'
        self.db.session.commit()
        a = self.assessment(a.id)
        r, calls = self._model_calls_during(lambda: self.post(owner, f'/assessments/{a.id}/workflow/submit', version=a.workflow_version))
        self.assertEqual((r.status_code, calls), (400, 0))
        self.assertEqual(self.assessment(a.id).workflow_status, 'confirmed')


class CrossOrganizationIsolation(PilotBase):
    """University A cannot open, view, search or export university B's evidence, even with direct links."""

    def test_other_university_is_blocked_on_every_path(self):
        a = self.assessment(self.case_b)
        f = self.b_file()
        rpu = self.client('rpu.coordinator')
        for path in (f'/assessments/{a.id}/results', f'/assessments/{a.id}/step/5', f'/assessments/{a.id}/report', f'/assessments/{a.id}/report.csv', f'/assessments/{a.id}/report.pdf',
                     f'/assessments/{a.id}/report.json', f'/assessments/{a.id}/kg.json', f'/assessments/{a.id}', f'/assessments/{a.id}/workflow'):
            self.assertEqual(rpu.get(path).status_code, 403, path)
        for path in (f'/check/{a.check_id}', f'/check/{a.check_id}/source/{f.id}', f'/check/{a.check_id}/report', f'/check/{a.check_id}/comparison',
                     f'/check/{a.check_id}/domain-review'):
            response = rpu.get(path)
            self.assertIn(response.status_code, (302, 403), path)
            self.assertNotIn(b'%PDF', response.data, path)
        self.assertNotIn(f.original_filename, rpu.get('/evidence').get_data(as_text=True))
        self.assertNotIn(a.name, rpu.get('/search?q=' + a.name[:6]).get_data(as_text=True))
        self.assertNotIn(a.name, rpu.get('/assessments').get_data(as_text=True))
        self.assertEqual(rpu.post(f'/assessments/{a.id}/workflow/submit', data={'version': a.workflow_version}).status_code, 403)
        from models import AuditLog
        self.assertGreater(AuditLog.query.filter_by(action='access_denied').count(), 5)

    def test_reuse_of_another_organizations_file_is_refused(self):
        from models import DomainAssessment
        rpu_user = self.user('rpu.coordinator')
        mine = DomainAssessment(user_id=rpu_user.id, domain_slug='higher_education', name='RPU', organization_name='RPU', profile_json='{}', status='draft',
                                current_step=5)
        from models import OrganizationMembership
        mine.organization_id = OrganizationMembership.query.filter_by(user_id=rpu_user.id).first().organization_id
        mine.workflow_status, mine.data_classification, mine.config_snapshot_json = 'draft', 'open', '{}'
        self.db.session.add(mine)
        self.db.session.commit()
        response = self.client('rpu.coordinator').post(f'/assessments/{mine.id}/evidence/reuse', data={'file_id': self.b_file().id})
        self.assertEqual(response.status_code, 403)

    def test_owner_university_still_works(self):
        a = self.assessment(self.case_b)
        staff = self.client('buu.staff')
        self.assertEqual(staff.get(f'/assessments/{a.id}/results').status_code, 200)
        response = staff.get(f'/check/{a.check_id}/source/{self.b_file().id}')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data.startswith(b'%PDF'))
        self.assertEqual(response.headers['X-Frame-Options'], 'SAMEORIGIN')  # the committee page frames it
        self.assertEqual(staff.get('/overview').headers['X-Frame-Options'], 'DENY')
        from models import AuditLog
        row = AuditLog.query.filter_by(action='file_open').order_by(AuditLog.id.desc()).first()
        self.assertEqual(row.target_id, str(self.b_file().id))
        self.assertNotIn('ร่างนโยบาย', row.detail or '')

    def test_membership_ends_access_and_name_match_grants_nothing(self):
        from models import OrganizationMembership, User
        a = self.assessment(self.case_b)
        outsider = User(full_name='Outsider', email='outsider@demo.invalid', password_hash='x', role='user', organization=a.organization_name)
        self.db.session.add(outsider)
        self.db.session.commit()
        client = self.app.test_client()
        with client.session_transaction() as s:
            s.update(user_id=outsider.id, role='user', email=outsider.email)
        self.assertEqual(client.get(f'/assessments/{a.id}/results').status_code, 403)
        staff = self.user('buu.staff')
        OrganizationMembership.query.filter_by(user_id=staff.id).update({'is_active': False})
        self.db.session.commit()
        self.assertEqual(self.client('buu.staff').get(f'/assessments/{a.id}/results').status_code, 403)
        self.assertIn(self.client('buu.staff').get(f'/check/{a.check_id}/source/{self.b_file().id}').status_code, (302, 403))


class CommitteeScope(PilotBase):
    """Committee members review only assigned work, and the right ends when revoked."""

    def test_unassigned_committee_is_blocked_and_revocation_ends_access(self):
        a = self.assessment(self.case_b)
        self.submit_b()
        c2 = self.client('committee2')
        self.assertEqual(c2.get(f'/assessments/{a.id}/results').status_code, 403)
        self.assertIn(c2.get(f'/check/{a.check_id}/source/{self.b_file().id}').status_code, (302, 403))
        self.assign_b('committee2')
        self.assertEqual(c2.get(f'/assessments/{a.id}/results').status_code, 200)
        self.assertEqual(c2.get(f'/check/{a.check_id}/source/{self.b_file().id}').status_code, 200)
        r = self.post(self.client('ops.coordinator'), f'/assessments/{a.id}/workflow/revoke', committee_user_id=self.user('committee2').id, note='เปลี่ยนตัวกรรมการ')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(c2.get(f'/assessments/{a.id}/results').status_code, 403)
        self.assertIn(c2.get(f'/check/{a.check_id}/source/{self.b_file().id}').status_code, (302, 403))
        self.assertEqual(self.post(c2, f'/assessments/{a.id}/workflow/start-review', version=self.assessment(a.id).workflow_version).status_code, 403)
        from models import AuditLog
        self.assertEqual(AuditLog.query.filter_by(action='permission_review_revoke').count(), 1)
        self.assertIn('สิทธิ์ที่สิ้นสุดแล้ว', c2.get('/review-queue').get_data(as_text=True))

    def test_owner_cannot_review_own_work(self):
        a = self.assessment(self.case_b)
        self.submit_b()
        self.assign_b()
        self.assertEqual(self.post(self.client('buu.staff'), f'/assessments/{a.id}/workflow/start-review', version=self.assessment(a.id).workflow_version).status_code, 403)


class OversightScope(PilotBase):
    """Round coordinators and executives see what their scope allows; originals need a separate grant."""

    def test_coordinator_sees_status_not_originals_until_granted(self):
        a = self.assessment(self.case_b)
        coord = self.client('ops.coordinator')
        rnd = a.round_id
        self.assertEqual(coord.get(f'/rounds/{rnd}/dashboard').status_code, 200)
        self.assertEqual(coord.get(f'/assessments/{a.id}/workflow').status_code, 200)
        self.assertEqual(coord.get(f'/assessments/{a.id}/results').status_code, 403)
        self.assertIn(coord.get(f'/check/{a.check_id}/source/{self.b_file().id}').status_code, (302, 403))
        from models import OrganizationMembership
        OrganizationMembership.query.filter_by(user_id=self.user('ops.coordinator').id, role='round_coordinator').update({'can_read_source': True})
        self.db.session.commit()
        self.assertEqual(self.client('ops.coordinator').get(f'/assessments/{a.id}/results').status_code, 200)

    def test_executive_gets_summary_only(self):
        a = self.assessment(self.case_b)
        execu = self.client('mhesi.executive')
        page = execu.get(f'/rounds/{a.round_id}/dashboard')
        self.assertEqual(page.status_code, 200)
        self.assertIn('ไม่รวมรายละเอียดประเด็น', page.get_data(as_text=True))
        csv_text = execu.get(f'/rounds/{a.round_id}/dashboard.csv').get_data(as_text=True)
        self.assertNotIn('open_controls', csv_text)
        self.assertEqual(execu.get(f'/assessments/{a.id}/results').status_code, 403)
        self.assertEqual(execu.get(f'/assessments/{a.id}/report.csv').status_code, 403)
        self.assertEqual(execu.get(f'/rounds/{a.round_id}/export/dsv.json').status_code, 403)
        self.assertIn(execu.get(f'/check/{a.check_id}/source/{self.b_file().id}').status_code, (302, 403))
        status_page = execu.get(f'/assessments/{a.id}/workflow').get_data(as_text=True)
        self.assertNotIn('ผลเบื้องต้นของระบบ และผลที่กรรมการยืนยัน', status_page)

    def test_admin_manages_accounts_but_does_not_read_org_evidence(self):
        a = self.assessment(self.case_b)
        admin = self.client('admin')
        self.assertEqual(admin.get('/admin/organizations').status_code, 200)
        self.assertEqual(admin.get(f'/assessments/{a.id}/results').status_code, 403)
        self.assertIn(admin.get(f'/check/{a.check_id}/source/{self.b_file().id}').status_code, (302, 403))
        self.assertNotIn(self.b_file().original_filename, admin.get('/evidence').get_data(as_text=True))

    def test_committee_comments_reach_owner_and_admin_only_when_confirmed(self):
        import json
        from models import CommitteeAssignment, CommitteeReview, DocumentCheck
        a = self.assessment(self.case_b)
        check = self.db.session.get(DocumentCheck, a.check_id)
        evidence = [{'file_id': 1, 'page': 1, 'filename': 'secret-evidence.pdf', 'snippet': 's'}]
        check.compliance_results_json = json.dumps([{'item_code': 'X-1', 'title': 't', 'standard': 'S', 'score': 2, 'evidence': evidence},
                                                    {'item_code': 'X-2', 'title': 't', 'standard': 'S', 'score': 2, 'evidence': evidence}])
        member = self.user('committee1')
        assignment = CommitteeAssignment.query.filter_by(check_id=check.id, committee_user_id=member.id).first()
        if assignment is None:
            assignment = CommitteeAssignment(check_id=check.id, committee_user_id=member.id, is_active=True)
            self.db.session.add(assignment)
            self.db.session.flush()
        self.db.session.add(CommitteeReview(assignment_id=assignment.id, committee_user_id=member.id, check_id=check.id, scores_json=json.dumps({
            '1': {'item_code': 'X-1', 'score': 4, 'comment': 'CONFIRMED-COMMENT', 'confirmed': True},
            '2': {'item_code': 'X-2', 'score': 1, 'comment': 'DRAFT-COMMENT', 'confirmed': False},
            '3': {'item_code': 'X-3', 'title': 'no system result', 'standard': 'S', 'score': 3, 'comment': 'ORPHAN-COMMENT', 'confirmed': True}})))
        a.workflow_status = 'in_review'
        self.db.session.commit()
        url = f'/check/{check.id}/comparison'
        for key in ('admin', 'buu.staff'):  # still under review: nothing to read yet
            page = self.client(key).get(url)
            self.assertEqual(page.status_code, 200, key)
            self.assertNotIn('CONFIRMED-COMMENT', page.get_data(as_text=True), key)
            self.assertIn('รอกรรมการยืนยันผล', page.get_data(as_text=True), key)
        self.assertNotIn('รอกรรมการยืนยันผล', self.client('committee1').get(url).get_data(as_text=True))  # reviewers are never made to wait
        a.workflow_status = 'confirmed'
        self.db.session.commit()
        admin_page = self.client('admin').get(url).get_data(as_text=True)
        self.assertIn('CONFIRMED-COMMENT', admin_page)
        self.assertNotIn('รอกรรมการยืนยันผล', admin_page)
        self.assertIn('ORPHAN-COMMENT', admin_page)  # the system never scored X-3, the committee comment still shows
        self.assertNotIn(member.email, admin_page)  # names only: the owner and admin do not get the reviewer's address
        self.assertNotIn('DRAFT-COMMENT', admin_page)  # unconfirmed items are the system score by default, not a committee view
        self.assertNotIn('secret-evidence.pdf', admin_page)
        self.assertIn(self.client('admin').get(f'/check/{check.id}').status_code, (302, 403))  # the evidence page stays closed
        owner_page = self.client('buu.staff').get(url).get_data(as_text=True)
        self.assertIn('CONFIRMED-COMMENT', owner_page)
        self.assertIn('ORPHAN-COMMENT', owner_page)
        self.assertNotIn(member.email, owner_page)
        self.assertNotIn('secret-evidence.pdf', owner_page)  # the comparison page carries no evidence column
        self.assertIn('CONFIRMED-COMMENT', self.client('buu.staff').get(f'/check/{check.id}').get_data(as_text=True))

    def _committee_review(self, scores):
        """Seed committee1's review for case B's check; scores = {item_code: (score, comment, confirmed)}."""
        import json
        from models import CommitteeAssignment, CommitteeReview
        a = self.assessment(self.case_b)
        member = self.user('committee1')
        assignment = CommitteeAssignment.query.filter_by(check_id=a.check_id, committee_user_id=member.id).first()
        if assignment is None:
            assignment = CommitteeAssignment(check_id=a.check_id, committee_user_id=member.id, is_active=True)
            self.db.session.add(assignment)
            self.db.session.flush()
        self.db.session.add(CommitteeReview(assignment_id=assignment.id, committee_user_id=member.id, check_id=a.check_id, comments='OVERALL-NOTE',
                                            scores_json=json.dumps({str(i): {'item_code': c, 'title': 't-' + c, 'score': v[0], 'comment': v[1], 'confirmed': v[2]}
                                                                    for i, (c, v) in enumerate(scores.items(), 1)})))
        a.summary_json = ('{"risk": {"status": "pass", "inherent": "low"}, "critical_gate": {"open": [], "status": "passed", "total": 0}, "pending_review": 0, '
                          '"compliance": {}, "confidence": {"high": 0, "medium": 0, "low": 0}, "rubric": {}, "suites": [], "maturity_label": "-"}')
        a.workflow_status = 'in_review'
        self.db.session.commit()
        return a

    def test_results_box_says_it_only_lists_low_scores_and_counts_the_comments_it_hides(self):
        a = self._committee_review({'X-1': (1, 'LOW-COMMENT', True), 'X-2': (5, 'HIGH-COMMENT', True), 'X-3': (4, 'HIGH-TWO', True)})
        a.workflow_status = 'confirmed'
        self.db.session.commit()
        page = self.client('buu.staff').get(f'/assessments/{a.id}/results').get_data(as_text=True)
        self.assertIn('LOW-COMMENT', page)
        self.assertNotIn('HIGH-COMMENT', page)
        self.assertIn('ให้คะแนน 2 หรือต่ำกว่า', page)  # the box names its own filter
        self.assertIn('อีก 2 รายการ', page)  # and says two comments on higher-scored items are elsewhere

    def test_committee_review_page_does_not_show_zero_percent_when_the_system_scored_nothing(self):
        a = self._committee_review({'X-1': (1, 'c', True)})
        page = self.client('committee1').get(f'/committee/check/{a.check_id}/review').get_data(as_text=True)
        self.assertIn('ไม่มีผลจากระบบ', page)
        self.assertNotIn('0.0%', page)

    def test_review_page_tells_the_committee_when_the_owner_will_see_their_scores(self):
        a = self._committee_review({'X-1': (3, 'c', True)})
        url = f'/committee/check/{a.check_id}/review'
        page = self.client('committee1').get(url).get_data(as_text=True)
        self.assertIn('เจ้าของงานเห็นหลังยืนยันผล', page)
        self.assertNotIn('เจ้าของงานเห็นทันที', page)
        a.workflow_status = 'confirmed'
        self.db.session.commit()
        page = self.client('committee1').get(url).get_data(as_text=True)
        self.assertIn('เจ้าของงานเห็นทันที', page)
        self.assertNotIn('เจ้าของงานเห็นหลังยืนยันผล', page)

    def test_owner_does_not_wait_for_a_check_outside_the_workflow(self):
        from models import DocumentCheck, Template
        from services.committee_feedback import owner_waits
        check = DocumentCheck(user_id=self.user('buu.staff').id, template_id=Template.query.first().id, original_filename='old.pdf',
                              stored_filename='old.pdf', selected_standard_ids_json='[]', compliance_results_json='[]')
        self.db.session.add(check)
        self.db.session.commit()
        self.assertFalse(owner_waits(check))
        self.assertTrue(owner_waits(self.assessment(self.case_b).check))

    def test_workflow_page_labels_what_the_owner_sees_immediately_for_reviewers_only(self):
        a = self._committee_review({'X-1': (3, 'c', True)})
        self.assertIn('เจ้าของงานเห็นทันที', self.client('committee1').get(f'/assessments/{a.id}/workflow').get_data(as_text=True))
        self.assertNotIn('เจ้าของงานเห็นทันที', self.client('buu.staff').get(f'/assessments/{a.id}/workflow').get_data(as_text=True))

    def test_results_page_shows_committee_review_to_owner_only_after_confirm(self):
        a = self._committee_review({'X-1': (1, 'LOW-COMMENT', True), 'X-2': (5, 'HIGH-COMMENT', True), 'X-3': (1, 'DRAFT-COMMENT', False)})
        url = f'/assessments/{a.id}/results'
        page = self.client('buu.staff').get(url)
        self.assertEqual(page.status_code, 200)
        text = page.get_data(as_text=True)
        self.assertIn('รอกรรมการยืนยันผล', text)
        for hidden in ('LOW-COMMENT', 'HIGH-COMMENT', 'OVERALL-NOTE'):
            self.assertNotIn(hidden, text)
        a.workflow_status = 'confirmed'
        self.db.session.commit()
        text = self.client('buu.staff').get(url).get_data(as_text=True)
        self.assertNotIn('รอกรรมการยืนยันผล', text)
        self.assertIn('OVERALL-NOTE', text)
        self.assertIn('LOW-COMMENT', text)          # score 1 of 5: needs fixing
        self.assertNotIn('HIGH-COMMENT', text)      # score 5 is not a to-fix item
        self.assertNotIn('DRAFT-COMMENT', text)     # not ticked, so not sent to the owner

    def test_results_page_groups_both_sets_in_one_section_without_changing_who_sees_what(self):
        a = self._committee_review({'X-1': (1, 'LOW-COMMENT', True)})
        for key in ('buu.staff', 'committee1'):
            text = self.client(key).get(f'/assessments/{a.id}/results').get_data(as_text=True)
            section = text[text.index('id="bothHead"'):]
            section = section[:section.index('class="offcanvas')]
            self.assertLess(section.index('หมวด A · ผล Control'), section.index('ผลราย Control'), key)
            self.assertLess(section.index('ผลราย Control'), section.index('หมวด B · ข้อมาตรฐาน'), key)
            self.assertIn('ผลรีวิวกรรมการ', section[section.index('id="catB"'):], key)
            self.assertEqual('LOW-COMMENT' in section, key == 'committee1', key)  # grouping does not move the confirm gate
        a.workflow_status = 'draft'  # nothing from the committee to show: category B still says so instead of vanishing
        self.db.session.commit()
        self.assertIn('ยังไม่มีคะแนนจากกรรมการ', self.client('buu.staff').get(f'/assessments/{a.id}/results').get_data(as_text=True))

    def test_workflow_page_never_shows_committee_comments_to_status_only_roles(self):
        a = self._committee_review({'X-1': (1, 'LOW-COMMENT', True)})
        for status in ('in_review', 'confirmed'):
            a.workflow_status = status
            self.db.session.commit()
            for key in ('admin', 'ops.coordinator', 'mhesi.executive'):
                page = self.client(key).get(f'/assessments/{a.id}/workflow')
                self.assertEqual(page.status_code, 200, (key, status))
                self.assertNotIn('LOW-COMMENT', page.get_data(as_text=True), (key, status))

    def test_confirm_form_warns_when_committee_has_not_sent_results(self):
        import json
        from models import CommitteeAssignment
        a = self.assessment(self.case_b)
        self.db.session.add(CommitteeAssignment(check_id=a.check_id, committee_user_id=self.user('committee1').id, is_active=True))
        a.workflow_status = 'in_review'
        self.db.session.commit()
        self.assertIn('ยังไม่มีกรรมการส่งคะแนนรายข้อมาตรฐานเลย', self.client('committee1').get(f'/assessments/{a.id}/workflow').get_data(as_text=True))
        a = self._committee_review({'X-1': (3, 'c', True), 'X-2': (3, 'c', False)})
        self.db.session.get(__import__('models').DocumentCheck, a.check_id).compliance_results_json = json.dumps(
            [{'item_code': 'X-1', 'score': 2}, {'item_code': 'X-2', 'score': 2}])
        self.db.session.commit()
        page = self.client('committee1').get(f'/assessments/{a.id}/workflow').get_data(as_text=True)
        self.assertNotIn('ยังไม่มีกรรมการส่งคะแนนรายข้อมาตรฐานเลย', page)
        self.assertIn('ส่งผลแล้ว 1 จาก 2 ข้อ', page)  # X-2 is not ticked, so it does not count
        self.db.session.get(__import__('models').DocumentCheck, a.check_id).compliance_results_json = json.dumps([{'item_code': 'X-1', 'score': 2}])
        self.db.session.commit()
        self.assertNotIn('ส่งผลแล้ว', self.client('committee1').get(f'/assessments/{a.id}/workflow').get_data(as_text=True))  # all sent: no warning

    def test_results_page_has_no_waiting_box_while_owner_still_edits(self):
        a = self._committee_review({'X-1': (1, 'LOW-COMMENT', True)})
        a.workflow_status = 'draft'
        self.db.session.commit()
        self.assertNotIn('รอกรรมการยืนยันผล', self.client('buu.staff').get(f'/assessments/{a.id}/results').get_data(as_text=True))

    def test_committee_hint_is_only_for_checks_in_the_workflow(self):
        a = self._committee_review({'X-1': (1, 'c', True)})
        url = f'/committee/check/{a.check_id}/review'
        self.assertIn(f'/assessments/{a.id}/workflow', self.client('committee1').get(url).get_data(as_text=True))
        a.organization_id, a.workflow_status = None, None
        self.db.session.commit()
        self.assertNotIn(f'/assessments/{a.id}/workflow', self.client('committee1').get(url).get_data(as_text=True))

    def test_reports_page_lists_only_work_the_viewer_may_open(self):
        a = self.assessment(self.case_b)
        a.summary_json = '{"risk": {"status": "pass"}, "critical_gate": {"open": []}, "pending_review": 0}'
        self.db.session.commit()
        for key in ('admin', 'mhesi.executive'):  # status only: a row would carry a link that is a 403 and a summary they may not read
            page = self.client(key).get('/reports')
            self.assertEqual(page.status_code, 200, key)
            self.assertNotIn(f'/assessments/{a.id}/results', page.get_data(as_text=True), key)
        self.assertIn(f'/assessments/{a.id}/results', self.client('buu.staff').get('/reports').get_data(as_text=True))

    def test_committee_is_not_shown_the_standards_tree_button_it_cannot_open(self):
        committee = self.client('committee1')
        self.assertEqual(committee.get('/test-suites/tree').status_code, 403)
        self.assertNotIn('/test-suites/tree', committee.get('/regulations').get_data(as_text=True).split('<main')[1])  # the sidebar is outside <main>
        self.assertIn('/test-suites/tree', self.client('admin').get('/regulations').get_data(as_text=True).split('<main')[1])

    def test_bell_menu_never_links_status_only_roles_to_the_results_page(self):
        a = self.assessment(self.case_b)
        a.status = 'pending_review'
        self.db.session.commit()
        for key in ('admin', 'mhesi.executive'):
            page = self.client(key).get('/overview').get_data(as_text=True)
            self.assertIn(f'href="/assessments/{a.id}"', page, key)  # the "waiting for reviewer" bell entry exists
            self.assertNotIn(f'/assessments/{a.id}/results', page, key)  # /results is a 403 for them

    def test_status_only_user_opening_an_assessment_is_sent_to_the_workflow_page(self):
        a = self.assessment(self.case_b)
        for key in ('admin', 'mhesi.executive'):
            r = self.client(key).get(f'/assessments/{a.id}')
            self.assertEqual(r.status_code, 302, key)
            self.assertTrue(r.headers['Location'].endswith(f'/assessments/{a.id}/workflow'), key)
        self.assertEqual(self.client('admin').get('/assessments/999999').status_code, 404)


class SubmittedWorkStaysAsItWas(PilotBase):
    """Once work is submitted or confirmed, no older page or slow request may change what was reviewed."""

    def _score(self):
        from models import DocumentCheck
        a = self.assessment(self.case_b)
        check = self.db.session.get(DocumentCheck, a.check_id)
        return check.compliance_score, check.compliance_results_json, check.domain_review_json

    def test_old_check_page_cannot_rescore_linked_work(self):
        self.submit_b()
        a, before = self.assessment(self.case_b), self._score()
        staff = self.client('buu.staff')
        with patch('app.local_model_enabled', return_value=True), patch('app.score_with_local_model') as local:
            for call in (staff.post, staff.get):
                self.assertIn(f'/assessments/{a.id}/results', call(f'/check/{a.check_id}/run-compliance').headers['Location'])
            local.assert_not_called()
        self.assertEqual(self._score(), before)
        page = staff.get(f'/check/{a.check_id}').get_data(as_text=True)
        self.assertNotIn('run-compliance', page)
        self.assertIn(f'/assessments/{a.id}/results', page)

    def test_manual_evidence_review_is_read_only_after_submit(self):
        a = self.assessment(self.case_b)
        staff, url = self.client('buu.staff'), f'/check/{a.check_id}/domain-review'
        self.assertIn('type="submit">Save', staff.get(url).get_data(as_text=True))  # still a draft: editable
        with staff.session_transaction() as s:
            token = s['domain_review_csrf']
        self.submit_b()
        before = self._score()
        self.assertEqual(staff.post(url, data={'csrf_token': token}).status_code, 403)
        self.assertEqual(self._score(), before)
        self.assertNotIn('type="submit">Save', staff.get(url).get_data(as_text=True))

    def test_committee_cannot_change_a_confirmed_review(self):
        from models import CommitteeReview
        a = self._committee_review({'X-1': (1, 'LOW-COMMENT', True)})
        committee, url = self.client('committee1'), f'/committee/check/{a.check_id}/review'

        def save(text):
            self.assertEqual(committee.post(url, data={'comments': text}).status_code, 302)
            self.db.session.expire_all()
            return CommitteeReview.query.filter_by(check_id=a.check_id).one().comments

        self.assertEqual(save('BEFORE-CONFIRM'), 'BEFORE-CONFIRM')
        a = self.assessment(a.id)
        a.workflow_status = 'confirmed'
        self.db.session.commit()
        self.assertEqual(save('CHANGED-AFTER-CONFIRM'), 'BEFORE-CONFIRM')
        page = committee.get(url).get_data(as_text=True)
        self.assertNotIn('Save Committee Review', page)
        self.assertNotIn('ต้องไปกด', page)
        self.assertIn('ดูสถานะได้ที่', page)  # the lock note is at the top, before anyone fills in scores

    def test_committee_save_is_dropped_when_confirm_lands_first(self):
        from sqlalchemy import update
        from models import CommitteeReview, DomainAssessment
        from services import workflow as wf
        a = self._committee_review({'X-1': (1, 'c', True)})
        real = wf.hold_if_unchanged

        def confirmed_meanwhile(assessment, status, version):  # someone confirms after the page checked the status
            self.db.session.execute(update(DomainAssessment).where(DomainAssessment.id == assessment.id)
                                    .values(workflow_status='confirmed').execution_options(synchronize_session=False))
            return real(assessment, status, version)

        with patch.object(wf, 'hold_if_unchanged', confirmed_meanwhile):
            self.client('committee1').post(f'/committee/check/{a.check_id}/review', data={'comments': 'LATE'})
        self.db.session.expire_all()
        self.assertEqual(CommitteeReview.query.filter_by(check_id=a.check_id).one().comments, 'OVERALL-NOTE')

    def test_a_new_run_drops_the_old_system_pdf(self):
        from models import DocumentCheck
        check_id = self.assessment(self.case_b).check_id
        self.db.session.get(DocumentCheck, check_id).report_pdf_path = 'old.pdf'
        self.db.session.commit()
        self.client('buu.staff').post(f'/assessments/{self.case_b}/run')
        self.db.session.expire_all()
        self.assertIsNone(self.db.session.get(DocumentCheck, check_id).report_pdf_path)

    def test_issue_cannot_be_reopened_after_confirm(self):
        from models import RevisionRequest
        a = self.assessment(self.case_b)
        self.submit_b(); self.assign_b(); self.start_b()
        committee = self.client('committee1')
        self.post(committee, f'/assessments/{a.id}/workflow/raise-issue', control_id='HED-03', severity='critical', reason='ยังไม่พบช่องทางขอทบทวนผล',
                  evidence_required='ประกาศช่องทางขอทบทวน', responsible_user_id=self.user('buu.staff').id, due_on=str(date.today() + timedelta(days=7)))
        a = self.assessment(a.id)
        issue = RevisionRequest.query.filter_by(assessment_id=a.id).one()
        issue.status, a.workflow_status = 'responded', 'confirmed'
        self.db.session.commit()
        r = self.post(committee, f'/assessments/{a.id}/issues/{issue.id}/reopen', version=issue.version, note='เปิดอีกครั้งหลังยืนยัน')
        self.assertEqual(r.status_code, 400)
        self.db.session.expire_all()
        self.assertEqual(self.db.session.get(RevisionRequest, issue.id).status, 'responded')

    def test_a_slow_run_does_not_overwrite_work_submitted_while_it_waited(self):
        from services import domain_orchestrator as orch
        level, submitted = [1], []

        def fake(text, items, evidence_map=None, instruction=None):
            if not submitted:  # a colleague submits while the first run is still waiting for the model
                submitted.append(1)
                level[0] = 5
                with self.app.app_context():
                    self.submit_b()
                    submitted.append(self._score())
                level[0] = 1
            return {'used': True, 'items': [{'item_code': i['item_code'], 'score': level[0]} for i in items]}

        a = self.assessment(self.case_b)
        with patch.object(orch, 'local_model_enabled', return_value=True), patch.object(orch, 'score_with_local_model', side_effect=fake):
            r = self.client('buu.staff').post(f'/assessments/{a.id}/run')
        self.assertEqual(r.status_code, 302)
        self.assertIn(f'/assessments/{a.id}/workflow', r.headers['Location'])
        self.assertEqual(self._score(), submitted[1])
        self.assertEqual(self.assessment(a.id).workflow_status, 'submitted')

    def test_results_page_does_not_claim_there_is_no_committee_score(self):
        from models import User
        a = self._committee_review({'X-1': (1, 'LOW-COMMENT', True)})
        a.workflow_status = 'changes_requested'
        self.db.session.commit()
        page = self.client('buu.staff').get(f'/assessments/{a.id}/results').get_data(as_text=True)
        self.assertIn('คะแนนกรรมการจะแสดงหลังยืนยันผล', page)
        self.assertNotIn('ยังไม่มีคะแนนจากกรรมการ', page)
        self.assertNotIn('LOW-COMMENT', page)
        owner = self.db.session.get(User, a.user_id).email.split('@')[0]
        a.organization_id, a.workflow_status = None, None  # legacy work: no confirm step, so its owner reads the scores now
        self.db.session.commit()
        self.assertIn('LOW-COMMENT', self.client(owner).get(f'/assessments/{a.id}/results').get_data(as_text=True))

    _committee_review = OversightScope._committee_review


class FullLoopAndRevisions(PilotBase):
    """Case B end to end through the routes, keeping every revision and the evidence that closed the issue."""

    def test_case_b_loop_through_routes(self):
        from models import DocumentFile, RevisionRequest, SubmissionRevision, WorkflowEvent
        from services.pilot_demo import TEXT_B2, make_pdf
        a = self.assessment(self.case_b)
        self.submit_b()
        self.assign_b()
        self.start_b()
        committee = self.client('committee1')
        staff_id = self.user('buu.staff').id
        r = self.post(committee, f'/assessments/{a.id}/workflow/raise-issue', control_id='HED-03', severity='critical', reason='ยังไม่พบช่องทางขอทบทวนผล',
                      evidence_required='ประกาศช่องทางขอทบทวนและบันทึกคำร้อง', responsible_user_id=staff_id, due_on=str(date.today() + timedelta(days=7)))
        self.assertEqual(r.status_code, 302)
        issue = RevisionRequest.query.filter_by(assessment_id=a.id).one()
        a = self.assessment(a.id)
        self.assertEqual(self.post(committee, f'/assessments/{a.id}/workflow/confirm', version=a.workflow_version).status_code, 400)  # critical issue open
        self.assertEqual(self.post(committee, f'/assessments/{a.id}/workflow/request-changes', version=a.workflow_version).status_code, 302)
        staff = self.client('buu.staff')
        self.assertIn('ขอหลักฐานเพิ่ม', staff.get('/notifications').get_data(as_text=True))
        upload = staff.post(f'/assessments/{a.id}/evidence', content_type='multipart/form-data',
                            data={'pdf_files': (io.BytesIO(make_pdf(TEXT_B2)), 'appeal_channel.pdf'), 'disclosure_class': 'public', 'personal_data': 'none'})
        self.assertEqual(upload.status_code, 302)
        a = self.assessment(a.id)
        self.assertEqual(self.post(staff, f'/assessments/{a.id}/workflow/resubmit', version=a.workflow_version).status_code, 400)  # response missing
        self.assertEqual(self.post(staff, f'/assessments/{a.id}/issues/{issue.id}/respond', note='แนบประกาศช่องทางขอทบทวนแล้ว').status_code, 302)
        self.assertEqual(self.post(staff, f'/assessments/{a.id}/workflow/resubmit', version=a.workflow_version, note='ฉบับแก้ไข').status_code, 302)
        self.assertIn('ฉบับแก้ไขใหม่', committee.get('/notifications').get_data(as_text=True))
        self.assertIn('หลักฐานใหม่', committee.get('/review-queue').get_data(as_text=True))
        self.start_b()
        new_file = DocumentFile.query.filter_by(check_id=a.check_id, original_filename='appeal_channel.pdf').one()
        issue = self.db.session.get(RevisionRequest, issue.id)
        other = self.client('committee2')
        self.assertEqual(self.post(other, f'/assessments/{a.id}/issues/{issue.id}/close', version=issue.version, note='ปิดโดยคนอื่น', evidence=str(new_file.id)).status_code, 403)
        r = self.post(committee, f'/assessments/{a.id}/issues/{issue.id}/close', version=issue.version, note='มีช่องทางขอทบทวนและบันทึกคำร้องจริง', evidence=str(new_file.id), page='1')
        self.assertEqual(r.status_code, 302)
        a = self.assessment(a.id)
        from models import DomainFinding
        for finding in DomainFinding.query.filter_by(assessment_id=a.id).all():
            if finding.state != 'not_applicable' and (finding.critical or finding.control_id == 'HED-03'):
                self.assertEqual(self.post(committee, f'/assessments/{a.id}/findings/{finding.id}/judge', judgement='sufficient', reason='กรรมการตรวจหลักฐานแล้ว').status_code, 302)
        a = self.assessment(a.id)
        self.assertEqual(self.post(committee, f'/assessments/{a.id}/workflow/confirm', version=a.workflow_version, note='ยืนยัน').status_code, 302)
        a = self.assessment(a.id)
        self.assertEqual(a.workflow_status, 'confirmed')
        revisions = SubmissionRevision.query.filter_by(assessment_id=a.id).order_by(SubmissionRevision.revision_no).all()
        self.assertEqual([r.revision_no for r in revisions], [1, 2])
        import json
        self.assertEqual(len(json.loads(revisions[0].files_json)), 1)
        self.assertEqual([f['filename'] for f in json.loads(revisions[1].diff_json)['added']], ['appeal_channel.pdf'])
        issue = self.db.session.get(RevisionRequest, issue.id)
        closing = json.loads(issue.closing_evidence_json)
        self.assertEqual((closing[0]['file_id'], closing[0]['page']), (new_file.id, 1))
        self.assertEqual(closing[0]['content_hash'], new_file.content_hash)
        actions = [e.action for e in WorkflowEvent.query.filter_by(assessment_id=a.id).order_by(WorkflowEvent.id).all()]
        self.assertEqual(actions, ['submit', 'assign', 'start_review', 'request_changes', 'resubmit', 'start_review', 'close_issue', 'confirm'])
        dash = self.client('ops.coordinator').get(f'/rounds/{a.round_id}/dashboard').get_data(as_text=True)
        self.assertIn('ยืนยันผลแล้ว', dash)
        # Both revisions' files remain readable to the owner after confirmation.
        for f in json.loads(revisions[1].files_json):
            self.assertEqual(self.client('buu.staff').get(f"/check/{a.check_id}/source/{f['file_id']}").status_code, 200)
        # System result and committee result are stored separately.
        hed = DomainFinding.query.filter_by(assessment_id=a.id, control_id='HED-03').one()
        self.assertIsNotNone(hed.proposed_level)
        self.assertEqual(hed.judgement, 'sufficient')

    def test_evidence_is_locked_while_in_review(self):
        from services.pilot_demo import TEXT_B2, make_pdf
        a = self.assessment(self.case_b)
        self.submit_b()
        staff = self.client('buu.staff')
        r = staff.post(f'/assessments/{a.id}/evidence', content_type='multipart/form-data',
                       data={'pdf_files': (io.BytesIO(make_pdf(TEXT_B2)), 'late.pdf'), 'disclosure_class': 'public', 'personal_data': 'none'})
        self.assertEqual(r.status_code, 302)
        self.assertIn('/workflow', r.headers['Location'])
        from models import DocumentFile
        self.assertIsNone(DocumentFile.query.filter_by(original_filename='late.pdf').first())


class CriteriaVersionPinning(PilotBase):
    """Changing the criteria later does not change submitted work: it keeps its version and evidence."""

    def test_live_pack_change_does_not_alter_pinned_assessment(self):
        import json
        from models import CriteriaSet, DomainProfile
        a = self.assessment(self.case_b)
        self.submit_b()
        before = json.loads(a.config_snapshot_json)
        profile = self.db.session.get(DomainProfile, 'higher_education')
        pack = json.loads(profile.payload_json)
        pack['controls'] = [c for c in pack['controls'] if c['id'] != 'HED-03']
        pack['pack_version'] = '99.0.0'
        profile.payload_json, profile.pack_version = json.dumps(pack, ensure_ascii=False), '99.0.0'
        self.db.session.add(CriteriaSet(code='MHESI-HED-PILOT', version='2569.2', title='ฉบับใหม่', domain_slug='higher_education', status='published', snapshot_json='{}'))
        self.db.session.commit()
        a = self.assessment(a.id)
        page = self.client('buu.staff').get(f'/assessments/{a.id}/results').get_data(as_text=True)
        self.assertIn('HED-03', page)
        self.assertIn('2569.1', self.client('buu.staff').get(f'/assessments/{a.id}/workflow').get_data(as_text=True))
        self.assertEqual(json.loads(a.config_snapshot_json)['pack_version'], before['pack_version'])
        self.assertEqual(a.criteria_version, '2569.1')
        self.assertEqual(self.client('buu.staff').get(f'/check/{a.check_id}/source/{self.b_file().id}').status_code, 200)

    def test_round_needs_published_criteria_and_demo_approval_is_labelled(self):
        from models import CriteriaSet, Organization
        draft = CriteriaSet(code='X', version='1', title='ร่าง', domain_slug='higher_education', status='draft', snapshot_json='{}', is_demo=True)
        self.db.session.add(draft)
        self.db.session.commit()
        ops = Organization.query.filter_by(code='DEMO-OPS').one()
        coord = self.client('ops.coordinator')
        coord.post('/rounds/new', data={'owner_org_id': ops.id, 'criteria_set_id': draft.id, 'code': 'R-X', 'title': 'x'})
        from models import AssessmentRound
        self.assertIsNone(AssessmentRound.query.filter_by(code='R-X').first())
        page = self.client('criteria.approver').get('/criteria').get_data(as_text=True)
        self.assertIn('DEMO', page)
        self.assertIn('ไม่ใช่การรับรองจาก อว. หรือ สป.อว.', page)

    def test_criteria_approval_needs_a_second_person(self):
        from models import CriteriaSet, OrganizationMembership
        admin = self.client('admin')
        admin.post('/criteria/new', data={'domain_slug': 'ops_mhesi', 'code': 'NEW', 'version': '1', 'title': 'ทดลอง'})
        row = CriteriaSet.query.filter_by(code='NEW').one()
        self.assertTrue(row.snapshot_json and 'common_aidg' in row.snapshot_json)
        admin.post(f'/criteria/{row.id}/submit')
        approver = self.user('criteria.approver')
        # An approver who submitted the set cannot approve it.
        row.submitted_by = approver.id
        self.db.session.commit()
        self.assertEqual(self.client('criteria.approver').post(f'/criteria/{row.id}/approve', data={'note': 'อนุมัติชุดเกณฑ์'}).status_code, 403)
        row.submitted_by = self.user('admin').id
        self.db.session.commit()
        self.assertEqual(self.client('criteria.approver').post(f'/criteria/{row.id}/approve', data={'note': 'อนุมัติชุดเกณฑ์'}).status_code, 302)
        self.assertEqual(self.client('criteria.approver').post(f'/criteria/{row.id}/publish').status_code, 302)
        self.db.session.expire_all()
        self.assertEqual(self.db.session.get(CriteriaSet, row.id).status, 'published')


class ModelGate(PilotBase):
    """Documents without a processing right are blocked on the domain path, the legacy path and every retry."""

    def _restricted_assessment(self):
        from models import DocumentFile
        a = self.assessment(self.case_b)
        f = self.b_file()
        f.disclosure_class, f.personal_data, f.is_redacted = 'restricted', 'unknown', False
        self.db.session.commit()
        return a

    def test_domain_legacy_and_retry_paths_do_not_call_any_model(self):
        from models import DocumentFile
        a = self._restricted_assessment()
        staff = self.client('buu.staff')
        with patch('services.domain_orchestrator.gemini_enabled', return_value=True), patch('services.domain_orchestrator.local_model_enabled', return_value=True), \
                patch('services.domain_orchestrator.score_with_gemini') as gemini, patch('services.domain_orchestrator.score_with_local_model') as local, \
                patch('app.gemini_enabled', return_value=True), patch('app.local_model_enabled', return_value=True), \
                patch('app.score_with_gemini') as legacy_gemini, patch('app.score_with_local_model') as legacy_local:
            for _ in range(2):  # first run and retry
                self.assertEqual(staff.post(f'/assessments/{a.id}/run').status_code, 302)
            run_note, check_id = self.assessment(a.id).run_note, a.check_id
            a.check_id = None  # the old route only scores a check that no assessment owns
            DocumentFile.query.filter_by(check_id=check_id).first().disclosure_class = 'secret'  # no round rule applies there: use a class no model may read
            self.db.session.commit()
            from models import AuditLog
            blocks = AuditLog.query.filter_by(action='model_gate_blocked', target_type='document_check', target_id=str(check_id))
            before = blocks.count()
            for _ in range(2):
                self.assertEqual(staff.post(f'/check/{check_id}/run-compliance').status_code, 302)
            self.assertEqual(blocks.count() - before, 2)  # the old route blocked both tries itself
            gemini.assert_not_called(); local.assert_not_called(); legacy_gemini.assert_not_called(); legacy_local.assert_not_called()
        from models import AuditLog, DocumentCheck
        self.assertGreaterEqual(AuditLog.query.filter_by(action='model_gate_blocked').count(), 4)
        blocked = AuditLog.query.filter_by(action='model_gate_blocked').first()
        self.assertNotIn('Draft AI', blocked.detail)
        self.assertIn('ไม่ส่งเอกสารให้โมเดล', run_note)

    def test_applicant_data_goes_to_the_internal_model_never_gemini(self):
        a = self.assessment(self.case_b)  # case B uses applicant data (personal), so the seeded classification is confidential
        self.assertEqual(a.data_classification, 'confidential')
        staff = self.client('buu.staff')
        with patch('services.domain_orchestrator.gemini_enabled', return_value=True), patch('services.domain_orchestrator.local_model_enabled', return_value=True), \
                patch('services.domain_orchestrator.score_with_gemini') as gemini, \
                patch('services.domain_orchestrator.score_with_local_model', return_value={'used': True, 'items': []}) as local:
            staff.post(f'/assessments/{a.id}/run')
            gemini.assert_not_called()
            self.assertEqual(local.call_count, 2)

    def test_submitting_an_older_open_assessment_with_applicant_data_never_reaches_gemini(self):
        a = self.assessment(self.case_b)
        a.data_classification = 'open'  # saved as open before the rule existed; the workflow re-scores on submit
        self.db.session.commit()
        with patch('services.domain_orchestrator.gemini_enabled', return_value=True), patch('services.domain_orchestrator.local_model_enabled', return_value=True), \
                patch('services.domain_orchestrator.score_with_gemini') as gemini, \
                patch('services.domain_orchestrator.score_with_local_model', return_value={'used': True, 'items': []}) as local:
            self.submit_b()
            gemini.assert_not_called()
            local.assert_called()
        self.assertEqual(self.assessment(self.case_b).data_classification, 'confidential')

    def test_allowed_public_document_still_reaches_the_configured_provider_only(self):
        from utils import json_dumps, json_loads
        a = self.assessment(self.case_b)
        # This test is about a public document: give the case public data, the only data that may be open.
        a.profile_json = json_dumps({**json_loads(a.profile_json, default={}), 'data_categories': ['HED.DATA.PUBLISHED']})
        a.data_classification = 'open'
        from services.classification import record_external_consent
        record_external_consent(a, 'test')  # an open assessment always carries the owner's confirmation
        self.db.session.commit()
        staff = self.client('buu.staff')
        with patch('services.domain_orchestrator.gemini_enabled', return_value=True), patch('services.domain_orchestrator.local_model_enabled', return_value=True), \
                patch('services.domain_orchestrator.score_with_gemini', return_value={'used': True, 'items': []}) as gemini, \
                patch('services.domain_orchestrator.score_with_local_model') as local:
            staff.post(f'/assessments/{a.id}/run')
            self.assertEqual(gemini.call_count, 2)
            local.assert_not_called()

    def test_round_scope_blocks_unredacted_internal_files_even_for_local_model(self):
        a = self.assessment(self.case_b)
        a.data_classification = 'confidential'
        f = self.b_file()
        f.disclosure_class, f.personal_data, f.is_redacted = 'internal', 'none', False
        self.db.session.commit()
        with patch('services.domain_orchestrator.local_model_enabled', return_value=True), patch('services.domain_orchestrator.score_with_local_model') as local:
            self.client('buu.staff').post(f'/assessments/{a.id}/run')
            local.assert_not_called()

    def test_disabled_rule_means_deny(self):
        from models import ModelProcessingRule
        ModelProcessingRule.query.filter_by(provider='gemini').update({'is_active': False})
        self.db.session.commit()
        a = self.assessment(self.case_b)
        with patch('services.domain_orchestrator.gemini_enabled', return_value=True), patch('services.domain_orchestrator.score_with_gemini') as gemini:
            self.client('buu.staff').post(f'/assessments/{a.id}/run')
            gemini.assert_not_called()

    def test_secret_and_unsafe_files_are_not_stored(self):
        from models import DocumentFile
        from services.pilot_demo import TEXT_B2, make_pdf
        a = self.assessment(self.case_b)
        staff = self.client('buu.staff')
        staff.post(f'/assessments/{a.id}/evidence', content_type='multipart/form-data',
                   data={'pdf_files': (io.BytesIO(make_pdf(TEXT_B2)), 'secret.pdf'), 'disclosure_class': 'secret', 'personal_data': 'none'})
        bad = make_pdf(TEXT_B2).replace(b'%%EOF', b'/JavaScript (app.alert(1))\n%%EOF')
        staff.post(f'/assessments/{a.id}/evidence', content_type='multipart/form-data',
                   data={'pdf_files': (io.BytesIO(bad), 'script.pdf'), 'disclosure_class': 'public', 'personal_data': 'none'})
        staff.post(f'/assessments/{a.id}/evidence', content_type='multipart/form-data',
                   data={'pdf_files': (io.BytesIO(make_pdf(TEXT_B2)), 'unlabelled.pdf')})
        for name in ('secret.pdf', 'script.pdf', 'unlabelled.pdf'):
            self.assertIsNone(DocumentFile.query.filter_by(original_filename=name).first(), name)


class ConcurrentTransitions(PilotBase):
    """Double submits and parallel status changes leave one consistent record and one audit trail."""

    def test_stale_version_is_rejected(self):
        from models import SubmissionRevision, WorkflowEvent
        a = self.assessment(self.case_b)
        version = a.workflow_version
        staff1, staff2 = self.client('buu.staff'), self.client('buu.staff')
        self.assertEqual(self.post(staff1, f'/assessments/{a.id}/workflow/submit', version=version).status_code, 302)
        self.assertEqual(self.post(staff2, f'/assessments/{a.id}/workflow/submit', version=version).status_code, 409)
        self.assertEqual(SubmissionRevision.query.filter_by(assessment_id=a.id).count(), 1)
        self.assertEqual(WorkflowEvent.query.filter_by(assessment_id=a.id, action='submit').count(), 1)

    def test_parallel_threads_produce_one_transition(self):
        from models import DomainAssessment, WorkflowEvent
        self.submit_b()
        self.assign_b()
        a = self.assessment(self.case_b)
        version = a.workflow_version
        results = []
        clients = [self.client('committee1') for _ in range(4)]

        def attempt(client):
            results.append(client.post(f'/assessments/{a.id}/workflow/start-review', data={'version': version}).status_code)
        threads = [threading.Thread(target=attempt, args=(c,)) for c in clients]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results).count(302), 1, results)
        self.assertEqual(WorkflowEvent.query.filter_by(assessment_id=a.id, action='start_review').count(), 1)
        self.assertEqual(self.assessment(a.id).workflow_version, version + 1)


class LegacyCompatibility(PilotBase):
    """Work without organization_id keeps the original access rule."""

    def test_legacy_assessment_and_check_keep_old_rules(self):
        from models import DocumentCheck, DocumentFile, DomainAssessment, Template, User
        owner = User(full_name='Legacy', email='legacy@demo.invalid', password_hash='x', role='user', organization=self.assessment(self.case_b).organization_name)
        other = User(full_name='Other', email='other@demo.invalid', password_hash='x', role='user')
        self.db.session.add_all([owner, other])
        self.db.session.flush()
        check = DocumentCheck(user_id=owner.id, template_id=Template.query.first().id, original_filename='old.pdf', stored_filename='old.pdf',
                              selected_standard_ids_json='[]', compliance_results_json='[]')
        self.db.session.add(check)
        self.db.session.flush()
        shutil.copy(next(Path(self.work, 'uploads').glob('*.pdf')), Path(self.work, 'uploads', 'old.pdf'))
        doc = DocumentFile(check_id=check.id, original_filename='old.pdf', stored_filename='old.pdf', page_count=1)
        legacy = DomainAssessment(user_id=owner.id, domain_slug='general', name='Legacy work', organization_name=owner.organization, profile_json='{}', status='draft', current_step=1)
        self.db.session.add_all([doc, legacy])
        self.db.session.commit()
        self.assertIsNone(legacy.organization_id)
        def as_(user):
            c = self.app.test_client()
            with c.session_transaction() as s:
                s.update(user_id=user.id, role=user.role, email=user.email)
            return c
        self.assertEqual(as_(owner).get(f'/assessments/{legacy.id}/step/1').status_code, 200)
        self.assertEqual(as_(owner).get(f'/check/{check.id}/source/{doc.id}').status_code, 200)
        self.assertEqual(as_(other).get(f'/assessments/{legacy.id}/step/1').status_code, 403)
        self.assertEqual(as_(other).get(f'/check/{check.id}/source/{doc.id}').status_code, 302)
        self.assertEqual(self.client('admin').get(f'/check/{check.id}/source/{doc.id}').status_code, 200)
        # Organization members with the same organization name gain nothing.
        self.assertEqual(self.client('buu.staff').get(f'/assessments/{legacy.id}/step/1').status_code, 403)


class Migration(unittest.TestCase):
    """The migration works on a fresh database and on a copy of a pre-pilot database, and can run twice."""

    def _app(self, url):
        with patch.multiple(Config, SQLALCHEMY_DATABASE_URI=url, SQLALCHEMY_ENGINE_OPTIONS={}, THAID_ENABLED=False):
            from app import create_app
            app = create_app()
        app.config.update(TESTING=True, SECRET_KEY='pilot-test-only')
        return app

    def test_existing_database_copy(self):
        from migrate_mhesi_pilot import run
        work = tempfile.mkdtemp()
        path = f'{work}/legacy.db'
        con = sqlite3.connect(path)
        con.executescript((ROOT / 'tests' / 'fixtures' / 'legacy_v16_schema.sql').read_text())
        con.executescript("""
            INSERT INTO users (id, full_name, email, organization, password_hash, role, is_active, auth_provider) VALUES (1,'Old owner','old@example.invalid','มหาวิทยาลัยบูรพา','x','user',1,'local');
            INSERT INTO templates (id, display_order, name, prompt_structure, sections_json, pass_threshold, is_enabled) VALUES (1,1,'AI Governance & Management','','[]',70,1);
            INSERT INTO document_checks (id, user_id, template_id, original_filename, stored_filename, selected_standard_ids_json, data_classification, processing_provider, domain_slug, compliance_score)
                VALUES (1,1,1,'old.pdf','old.pdf','[]','open','gemini','general',55);
            INSERT INTO document_files (id, check_id, original_filename, stored_filename, page_count) VALUES (1,1,'old.pdf','old.pdf',2);
            INSERT INTO domain_assessments (id, user_id, domain_slug, name, organization_name, status, current_step, check_id) VALUES (1,1,'general','Old work','มหาวิทยาลัยบูรพา','completed',7,1);
        """)
        con.commit()
        con.close()
        app = self._app(f'sqlite:///{path}')
        first = run(app)
        self.assertIn('domain_assessments.organization_id', first['columns_added'])
        self.assertIn('document_files.disclosure_class', first['columns_added'])
        self.assertEqual(first['before'], {k: v for k, v in first['after'].items() if k in first['before']})
        self.assertEqual(first['org_scoped_assessments'], 0)
        second = run(app)
        self.assertEqual(second['columns_added'], [])
        con = sqlite3.connect(path)
        self.assertEqual(con.execute('SELECT organization_id, workflow_status, workflow_version FROM domain_assessments').fetchone(), (None, None, 0))
        self.assertEqual(con.execute('SELECT organization_id FROM document_checks').fetchone(), (None,))
        self.assertEqual(con.execute('SELECT disclosure_class FROM document_files').fetchone(), (None,))
        self.assertEqual(con.execute('SELECT COUNT(*) FROM organizations').fetchone(), (0,))
        self.assertGreater(con.execute('SELECT COUNT(*) FROM model_processing_rules').fetchone()[0], 0)
        con.close()
        client = app.test_client()
        with client.session_transaction() as s:
            s.update(user_id=1, role='user', email='old@example.invalid')
        with app.app_context():
            self.assertEqual(client.get('/assessments/1').status_code, 302)  # old owner still reaches the work
            self.assertEqual(client.get('/assessments').status_code, 200)
        shutil.rmtree(work, ignore_errors=True)

    def test_fresh_database(self):
        from migrate_mhesi_pilot import run
        work = tempfile.mkdtemp()
        report = run(self._app(f'sqlite:///{work}/fresh.db'))
        self.assertEqual(report['catalog']['domains'], 8)
        self.assertGreater(report['catalog']['model_rules_added'], 0)
        shutil.rmtree(work, ignore_errors=True)


class CatalogRules(PilotBase):
    def test_curriculum_notice_is_never_basis_for_applicant_screening(self):
        import json
        from services.domain_catalog import read_registry_file, validate_pack_references
        config = json.loads(self.assessment(self.case_b).config_snapshot_json)
        refs = {r['source_id']: r for r in config['references']}
        for source in ('MHESI-AI-CURRICULUM-2568', 'MHESI-SKILLS-2569'):
            if source in refs:
                self.assertEqual(refs[source]['status'], 'not_applicable')
                self.assertIn('คัดกรองผู้สมัคร', refs[source]['reason_th'])
        hed03 = next(c for c in config['controls'] if c['id'] == 'HED-03')
        self.assertFalse({'MHESI-AI-CURRICULUM-2568', 'MHESI-SKILLS-2569'} & set(hed03['references']))
        bad = {'slug': 'x', 'use_cases': [{'id': 'HED.UC.ADMISSION_SCREEN'}], 'controls': [{'id': 'X-1', 'references': ['MHESI-AI-CURRICULUM-2568']}]}
        with self.assertRaises(ValueError):
            validate_pack_references(bad, read_registry_file()['references'])

    def test_new_controls_cover_pilot_topics_without_id_collisions(self):
        from services.domain_catalog import DOMAIN_SLUGS, LAYER_SLUGS, read_pack_file, read_registry_file
        ids = [c['id'] for s in DOMAIN_SLUGS + LAYER_SLUGS for c in read_pack_file(s)['controls']]
        self.assertEqual(len(ids), len(set(ids)))
        registry = {r['source_id']: r for r in read_registry_file()['references']}
        for slug in ('common_aidg', 'ops_mhesi', 'higher_education'):
            for control in read_pack_file(slug)['controls']:
                for key in ('scope_th', 'requirement_type', 'reference_clauses', 'evidence_policy', 'evidence_practice', 'decision_method_th', 'version'):
                    self.assertTrue(control.get(key), (control['id'], key))
                for ref in control['references']:
                    self.assertIn(ref, registry, (control['id'], ref))
        new_refs = [r for r in registry.values() if r['source_id'].startswith(('MHESI-', 'OPS-MHESI-', 'TH-HED-', 'TH-OFFICIAL-SECRET', 'ETDA-GENAI'))]
        self.assertGreaterEqual(len(new_refs), 12)
        self.assertTrue(all(r['verification_status'] == 'pending_verification' for r in new_refs))
        self.assertEqual(registry['MHESI-GOVERNANCE-2569']['supersedes'], ['MHESI-GOVERNANCE-PREV'])
        self.assertTrue(registry['MHESI-GOVERNANCE-PREV']['historical_only'])
        self.assertTrue(registry['MHESI-DISCLOSURE-2565']['enforcement_hold'])


class PagesRender(PilotBase):
    def test_pilot_pages_render_for_every_demo_role(self):
        a = self.assessment(self.case_b)
        pages = ['/rounds', '/notifications', '/ai-registry', f'/assessments/{a.id}/workflow', '/review-queue', '/overview', '/assessments', '/evidence', '/regulations']
        expected = {'buu.staff': {}, 'rpu.coordinator': {f'/assessments/{a.id}/workflow': 403}, 'ops.coordinator': {}, 'mhesi.executive': {},
                    'committee1': {f'/assessments/{a.id}/workflow': 403}, 'admin': {}, 'criteria.approver': {f'/assessments/{a.id}/workflow': 403}}
        for key, exceptions in expected.items():
            client = self.client(key)
            for path in pages:
                status = client.get(path).status_code
                self.assertEqual(status, exceptions.get(path, 200), (key, path))
        for key in ('ops.coordinator', 'mhesi.executive'):
            self.assertEqual(self.client(key).get(f'/rounds/{a.round_id}/dashboard').status_code, 200)
        self.assertEqual(self.client('ops.coordinator').get(f'/rounds/{a.round_id}').status_code, 200)
        self.assertEqual(self.client('admin').get('/integrations').status_code, 200)
        self.assertEqual(self.client('criteria.approver').get('/criteria').status_code, 200)
        self.assertIn('DEMO', self.client('buu.staff').get('/rounds').get_data(as_text=True))
        for step in (2, 3, 5, 6):  # step 4 was merged into 3 and now redirects
            self.assertEqual(self.client('buu.staff').get(f'/assessments/{a.id}/step/{step}').status_code, 200, step)

    def test_dsv_export_is_prepared_not_sent_and_unsigned(self):
        a = self.assessment(self.case_b)
        data = self.client('ops.coordinator').get(f'/rounds/{a.round_id}/export/dsv.json').get_json()
        self.assertEqual(data['delivery'], 'not_sent')
        self.assertEqual(data['integration_status'], 'prepared')
        self.assertTrue(all(i['report_signature'] == 'unsigned' and i['institution_ref_verified'] is False for i in data['items']))

    def test_round_cannot_close_complete_with_open_work(self):
        a = self.assessment(self.case_b)
        coord = self.client('ops.coordinator')
        self.assertEqual(coord.post(f'/rounds/{a.round_id}/close', data={'mode': 'complete'}).status_code, 400)
        self.assertEqual(coord.post(f'/rounds/{a.round_id}/close', data={'mode': 'incomplete', 'reason': 'ปิดรอบสาธิตก่อนกำหนด'}).status_code, 302)


if __name__ == '__main__':
    unittest.main()
