import pytest

from apps.crm.models import Lead
from apps.crm.notifications import ConsoleSMSBackend
from apps.crm.services import change_status, classify_source, normalize_phone

from .conftest import lead_payload

URL = "/api/v1/public/leads/"


def test_phone_normalisation():
    assert normalize_phone("(555) 123-4567") == "+15551234567"
    assert normalize_phone("+91 98765 43210") == "+919876543210"


@pytest.mark.parametrize("src,med,ref,expected", [
    ("google", "cpc", "", "paid"), ("google", "", "", "organic"), ("", "", "https://www.bing.com/", "organic"),
    ("facebook", "social", "", "social"), ("", "", "https://blog.example.com", "referral"), ("", "", "", "direct"),
])
def test_source_classification(src, med, ref, expected):
    assert classify_source(src, med, ref) == expected


def test_lead_created_assigned_and_sms_sent(api, agent, django_capture_on_commit_callbacks):
    agent.phone = "+15550000001"
    agent.save()
    ConsoleSMSBackend.sent.clear()
    with django_capture_on_commit_callbacks(execute=True):
        r = api.post(URL, lead_payload(), format="json")
    assert r.status_code == 201, r.json()
    lead = Lead.objects.get()
    assert lead.assigned_to == agent
    assert lead.origin == "JFK" and lead.phone == "+15551234567"
    assert lead.source == "organic"
    assert lead.sla_due_at is not None
    assert {to for to, _ in ConsoleSMSBackend.sent} == {"+15551234567", "+15550000001"}


def test_least_loaded_agent_gets_the_lead(api, db):
    from apps.accounts.models import User

    busy = User.objects.create_user("busy", password="x" * 12, role="agent")
    free = User.objects.create_user("free", password="x" * 12, role="agent")
    Lead.objects.create(full_name="a", phone="+1", assigned_to=busy)
    api.post(URL, lead_payload(), format="json")
    assert Lead.objects.latest("id").assigned_to == free


def test_paused_agent_gets_nothing(api, agent):
    agent.accepting_leads = False
    agent.save()
    api.post(URL, lead_payload(), format="json")
    assert Lead.objects.get().assigned_to is None


def test_duplicate_submission_merges(api, agent):
    api.post(URL, lead_payload(), format="json")
    r = api.post(URL, lead_payload(phone="555-123-4567"), format="json")
    assert r.status_code == 200 and r.json()["created"] is False
    assert Lead.objects.count() == 1
    assert Lead.objects.get().activities.filter(kind="duplicate").exists()


def test_consent_required(api, db):
    r = api.post(URL, lead_payload(contact_consent=False), format="json")
    assert r.status_code == 400
    assert "contact_consent" in r.json()["error"]["details"]


def test_honeypot_silently_drops_bots(api, db):
    r = api.post(URL, lead_payload(website="http://spam"), format="json")
    assert r.status_code == 201
    assert Lead.objects.count() == 0


def test_lead_endpoint_rate_limited(api, db, monkeypatch):
    from apps.crm.views import LeadThrottle

    monkeypatch.setattr(LeadThrottle, "THROTTLE_RATES", {"leads": "2/hour"})
    codes = [api.post(URL, lead_payload(phone=f"555123456{i}"), format="json").status_code for i in range(3)]
    assert codes == [201, 201, 429]


def test_status_machine(agent):
    lead = Lead.objects.create(full_name="x", phone="+1")
    with pytest.raises(ValueError):
        change_status(lead, Lead.Status.WON, actor=agent)
    change_status(lead, Lead.Status.CONTACTED, actor=agent)
    assert lead.first_contacted_at is not None


def test_agents_only_see_their_leads(agent_api, agent, admin_user, api):
    from apps.accounts.models import User

    other = User.objects.create_user("other", password="x" * 12, role="agent")
    mine = Lead.objects.create(full_name="mine", phone="+1", assigned_to=agent)
    Lead.objects.create(full_name="theirs", phone="+2", assigned_to=other)
    ids = [row["id"] for row in agent_api.get("/api/v1/leads/").json()["results"]]
    assert ids == [mine.id]
    api.force_authenticate(admin_user)
    assert api.get("/api/v1/leads/").json()["count"] == 2


def test_customers_cannot_access_crm(api, customer):
    api.force_authenticate(customer)
    assert api.get("/api/v1/leads/").status_code == 403
    assert api.get("/api/v1/analytics/summary/").status_code == 403


def test_transition_endpoint(agent_api, agent):
    lead = Lead.objects.create(full_name="x", phone="+1", assigned_to=agent)
    r = agent_api.post(f"/api/v1/leads/{lead.id}/transition/", {"status": "won"}, format="json")
    assert r.status_code == 409
    r = agent_api.post(f"/api/v1/leads/{lead.id}/transition/", {"status": "contacted", "note": "called"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "contacted"


def test_analytics(admin_user, api, agent):
    Lead.objects.create(full_name="a", phone="+1", source="organic", status="won", assigned_to=agent)
    Lead.objects.create(full_name="b", phone="+2", source="paid", status="new", assigned_to=agent)
    api.force_authenticate(admin_user)
    d = api.get("/api/v1/analytics/summary/").json()
    assert d["funnel"]["total"] == 2 and d["funnel"]["won"] == 1
    assert d["conversion_rate"] == 50.0
    assert {r["source"] for r in d["by_source"]} == {"organic", "paid"}
