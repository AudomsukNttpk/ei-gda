"""Which committee scores and comments a viewer may see, per item."""
from models import CommitteeReview
from services import access_policy as ap
from services import workflow as wf
from utils import json_loads


def review_changes(old, new):
    """Audit text for a re-saved review: each item whose score, comment or confirmation changed (comment text is not copied)."""
    lines = []
    for key, now in new.items():
        before = old.get(key, {})
        parts = []
        if before.get('score') != now['score']:
            parts.append(f"score {before.get('score', '-')}->{now['score']}")
        if (before.get('comment') or '') != now['comment']:
            parts.append('comment edited')
        if before.get('confirmed', True) != now['confirmed']:  # no flag = saved before the flag existed = confirmed
            parts.append(f"confirmed {before.get('confirmed', True)}->{now['confirmed']}")
        if parts:
            lines.append(f"{now['item_code']}: " + ', '.join(parts))
    return lines


def owner_waits(check):
    """True while a workflow assessment is unconfirmed: the owner cannot read committee scores yet. Old checks outside the workflow never wait."""
    assessment = ap.assessment_for_check(check)
    return assessment is not None and wf.in_workflow(assessment) and assessment.workflow_status != 'confirmed'


def committee_feedback(check, perms):
    """Return (reviews oldest first, {item_code: [{name, score, comment, title, standard}]}, waiting) for one check.

    Reviewers see their own working copy. Everyone else sees nothing while a workflow assessment is
    still being reviewed (waiting=True), and only the items the committee confirmed.
    """
    if ap.REVIEW not in perms and owner_waits(check):
        return [], {}, True
    reviews = CommitteeReview.query.filter_by(check_id=check.id).order_by(CommitteeReview.updated_at.asc()).all()
    by_item = {}
    for review in reviews:
        for payload in json_loads(review.scores_json, default={}).values():
            code = str(payload.get('item_code') or '')
            # A missing flag means the review was saved before the flag existed: it was submitted, so it counts.
            if not code or not payload.get('confirmed', True):
                continue
            try:
                score = float(payload.get('score', 0))
            except (TypeError, ValueError):
                score = 0.0
            by_item.setdefault(code, []).append({'name': review.committee.full_name if review.committee else 'Committee',
                                                 'score': score, 'comment': payload.get('comment', ''),
                                                 'title': payload.get('title', ''), 'standard': payload.get('standard', '')})
    return reviews, by_item, False
