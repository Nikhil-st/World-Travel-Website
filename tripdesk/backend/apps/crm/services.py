from __future__ import annotations

import re
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from .models import Lead, LeadActivity
from .notifications import notify_new_lead

User = get_user_model()

SEARCH_ENGINES = ("google", "bing", "yahoo", "duckduckgo")
SOCIAL = ("facebook", "instagram", "twitter", "x.com", "linkedin", "youtube", "pinterest")


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:  # US number without country code
        digits = "1" + digits
    return "+" + digits if digits else ""


def classify_source(utm_source: str, utm_medium: str, referrer: str) -> str:
    utm_source, utm_medium, referrer = (utm_source or "").lower(), (utm_medium or "").lower(), (referrer or "").lower()
    if utm_medium in {"cpc", "ppc", "paid", "paidsearch"}:
        return Lead.Source.PAID
    if any(s in utm_source or s in referrer for s in SOCIAL):
        return Lead.Source.SOCIAL
    if any(s in utm_source or s in referrer for s in SEARCH_ENGINES):
        return Lead.Source.ORGANIC
    if referrer:
        return Lead.Source.REFERRAL
    return Lead.Source.DIRECT


def pick_agent():
    """Least-loaded available agent (fewest open leads), ties broken by longest idle.

    Fairer than plain round-robin when agents close leads at different speeds.
    """
    open_statuses = [Lead.Status.NEW, Lead.Status.CONTACTED, Lead.Status.QUOTED]
    return (
        User.objects.filter(role__in=["agent", "admin"], is_active=True, accepting_leads=True)
        .annotate(open_leads=Count("leads", filter=Q(leads__status__in=open_statuses)))
        .order_by("open_leads", "last_login", "id")
        .first()
    )


@transaction.atomic
def create_lead(data: dict, referrer: str = "") -> tuple[Lead, bool]:
    """Create a lead, or merge into a recent open lead from the same phone.

    Returns (lead, created). Duplicate submissions (customer double-clicks, or
    comes back an hour later) become an activity on the existing lead, so two
    agents never call the same customer.
    """
    data = dict(data)
    data["phone"] = normalize_phone(data["phone"])
    window = timezone.now() - timedelta(hours=24)
    existing = (
        Lead.objects.select_for_update()
        .filter(phone=data["phone"], created_at__gte=window)
        .exclude(status__in=[Lead.Status.WON, Lead.Status.LOST])
        .first()
    )
    if existing:
        LeadActivity.objects.create(
            lead=existing, kind=LeadActivity.Kind.DUPLICATE,
            message=f"Re-submitted: {data.get('origin', '')}->{data.get('destination', '')} {data.get('depart_date', '')}",
        )
        return existing, False

    data["source"] = classify_source(data.get("utm_source"), data.get("utm_medium"), referrer)
    lead = Lead.objects.create(**data, sla_due_at=timezone.now() + timedelta(minutes=settings.LEAD_SLA_MINUTES))
    LeadActivity.objects.create(lead=lead, kind=LeadActivity.Kind.CREATED, message=f"Source: {lead.source}")
    agent = pick_agent()
    if agent:
        assign(lead, agent, actor=None)
    transaction.on_commit(lambda: notify_new_lead(lead))
    return lead, True


def assign(lead: Lead, agent, actor=None):
    lead.assigned_to = agent
    lead.save(update_fields=["assigned_to", "updated_at"])
    LeadActivity.objects.create(lead=lead, actor=actor, kind=LeadActivity.Kind.ASSIGNED,
                                message=f"Assigned to {agent.get_username()}")


ALLOWED = {
    Lead.Status.NEW: {Lead.Status.CONTACTED, Lead.Status.LOST},
    Lead.Status.CONTACTED: {Lead.Status.QUOTED, Lead.Status.LOST},
    Lead.Status.QUOTED: {Lead.Status.WON, Lead.Status.LOST, Lead.Status.CONTACTED},
    Lead.Status.LOST: {Lead.Status.CONTACTED},
    Lead.Status.WON: set(),
}


def change_status(lead: Lead, new_status: str, actor=None, note: str = "") -> Lead:
    if new_status == lead.status:
        return lead
    if new_status not in ALLOWED[lead.status]:
        raise ValueError(f"Cannot move lead from {lead.status} to {new_status}")
    old = lead.status
    lead.status = new_status
    fields = ["status", "updated_at"]
    if new_status == Lead.Status.CONTACTED and not lead.first_contacted_at:
        lead.first_contacted_at = timezone.now()
        fields.append("first_contacted_at")
    lead.save(update_fields=fields)
    LeadActivity.objects.create(lead=lead, actor=actor, kind=LeadActivity.Kind.STATUS,
                                message=f"{old} -> {new_status}" + (f": {note}" if note else ""))
    return lead
