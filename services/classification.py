"""Document classification of a domain assessment: which model may receive its documents.

Open (Google Gemini, outside the organization) exists only when the owner confirmed it in Step 2. Anything else is confidential
(internal model only). Every path that can send documents to a model goes through ensure_classification, so a stored value that is
too weak, or missing, can never reach a provider.
"""
from flask import session

from extensions import db
from models import AuditLog, DocumentCheck, DocumentFile
from services.applicability import derive_classification
from services.domain_catalog import get_pack
from utils import json_loads


def has_confidential_source(assessment):
    """True when a file of this assessment was already used in one of the same user's confidential assessments."""
    if not assessment.check_id:
        return False
    for row in DocumentFile.query.filter_by(check_id=assessment.check_id).all():
        if not row.content_hash:
            continue
        for other in DocumentFile.query.filter_by(content_hash=row.content_hash).all():
            source = db.session.get(DocumentCheck, other.check_id)
            if source and source.id != assessment.check_id and source.user_id == assessment.user_id and source.data_classification == 'confidential':
                return True
    return False


def _load(assessment, pack, profile):
    pack = pack if pack is not None else get_pack(db.session, assessment.domain_slug, include_inactive=True)
    profile = profile if profile is not None else json_loads(assessment.profile_json, default={})
    return pack, profile


def derived_classification(assessment, pack=None, profile=None):
    """The classification the Step 2 data categories call for, or None. Reads only; confidential source files force confidential."""
    pack, profile = _load(assessment, pack, profile)
    derived = derive_classification((pack or {}).get('data_categories', []), (profile or {}).get('data_categories'))
    if derived == 'open' and has_confidential_source(assessment):
        return 'confidential'
    return derived


def effective_classification(assessment, pack=None, profile=None):
    """What a run will use. Reads only, so a page view never changes data.

    A stored open is raised to confidential when the data categories need the internal model (never lowered), and a missing
    value falls back to confidential. Open is never assumed."""
    stored = assessment.data_classification
    if stored == 'open':
        return 'confidential' if derived_classification(assessment, pack, profile) == 'confidential' else 'open'
    return 'confidential'


def set_classification(assessment, value, source):
    """The single place that writes the classification. Audited, and kept equal on the linked DocumentCheck."""
    previous = assessment.data_classification
    assessment.data_classification = value
    if assessment.check_id:
        check = db.session.get(DocumentCheck, assessment.check_id)
        if check is not None:
            check.data_classification = value
    if previous != value:
        db.session.add(AuditLog(user_id=session.get('user_id'), actor_email=session.get('email'), action='domain_assessment_classification',
                                target_type='domain_assessment', target_id=str(assessment.id), detail=f'{previous or "-"} -> {value} ({source})'[:15000]))


def ensure_classification(assessment):
    """Settle a missing or too-weak classification before documents are used. Does not commit. Returns True when it changed."""
    target = effective_classification(assessment)
    if target == assessment.data_classification:
        return False
    set_classification(assessment, target, 'default_confidential' if not assessment.data_classification else 'raised_to_match_data_categories')
    return True
