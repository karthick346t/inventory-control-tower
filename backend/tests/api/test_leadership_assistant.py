from datetime import date, datetime
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy.orm import Session

from app.api import leadership
from app.core.llm import AITimeout
from app.features import leadership_assistant
from app.models import Category, ICTUser, LeadershipSnapshot, RoleScreen, UserRSC, Vendor, VendorPerformance
from tests.fixtures.auth import API, AuthenticationFixture

PATH = API + "/leadership/assistant"
FILTERS = {"year": 2024, "month": 2, "regions": ["East"], "rscs": ["RSC-01"], "categories": ["c"]}


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    mocked = AsyncMock(return_value=AIMessage(content="actions"))
    monkeypatch.setattr(leadership_assistant, "invoke_llm", mocked)
    monkeypatch.setattr(leadership_assistant.settings, "ai_enabled", True)
    return mocked


@pytest.fixture
def director(auth_client: AuthenticationFixture, provider: AsyncMock) -> AuthenticationFixture:
    with Session(auth_client.engine) as db, db.begin():
        for model in (LeadershipSnapshot, Vendor, VendorPerformance):
            table = model.__table__
            columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            db.connection().exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")
        db.get(ICTUser, "b").role_id = 103
        db.add(RoleScreen(role_id=103, role_name="Leadership", screen_no="5"))

        for number, region in (("RSC-01", "East"), ("RSC-02", "West")):
            db.add(UserRSC(user_id="other", rsc_number=number, region=region))
        for rsc, category, month, day, recovered in (
            ("RSC-01", "c", 1, 1, 999),
            ("RSC-01", "c", 2, 1, 999),
            ("RSC-01", "c", 2, 2, 90),
            ("RSC-01", "other", 2, 2, 999),
            ("RSC-02", "c", 2, 2, 10),
        ):
            db.add(LeadershipSnapshot(
                report_date=date(2024, month, day), rsc_number=rsc, category_id=category,
                low_inventory_value=5, medium_inventory_value=10, high_inventory_value=20,
                value_recovered=recovered, value_lost=10, markdown_recovered=recovered,
                markdown_lost=10, vendor_return_recovered=0, donate_lost=0, dump_lost=0,
            ))
        for vendor, score in (("VEN001", 100), ("VEN002", 60)):
            db.add(Vendor(vendor_id=vendor, vendor_name="Private " + vendor))
            for rsc, on_time in (("RSC-01", score), ("RSC-02", 0)):
                db.add(VendorPerformance(
                    vendor_id=vendor, rsc_number=rsc, date=date(2024, 2, 1), total_po=1,
                    on_time_delivery_pct=on_time, dump_pct=0, donate_pct=0,
                    vendor_return_pct=0, performance_score=0,
                ))
    assert auth_client.login().status_code == 200
    return auth_client


def ask(user: AuthenticationFixture, question: str, **changes: object):
    body = {"question": question, "filters": FILTERS} | changes
    return user.client.post(PATH, json=body, headers=user.csrf())


def test_requires_screen_and_csrf(auth_client: AuthenticationFixture, provider: AsyncMock) -> None:
    auth_client.login()
    assert ask(auth_client, "Summary").status_code == 403
    assert auth_client.client.post(PATH, json={"question": "Summary", "filters": FILTERS}).status_code == 403
    provider.assert_not_awaited()


def test_summary_and_private_input(director: AuthenticationFixture, provider: AsyncMock) -> None:
    response = ask(director, "Summarise this view for confidential@example.test, $8765")
    assert response.status_code == 200
    answer = response.json()["answer"]
    assert "Total inventory: CAD 35.00" in answer and "Cost at risk: CAD 30.00" in answer
    assert "Value recovered: CAD 90.00 (90.0%)" in answer and "Shrink: CAD 10.00 (10.0%)" in answer
    assert "Markdown: CAD 90.00" in answer and "not separately reported" in answer
    provider.assert_awaited_once()
    prompt = str(provider.await_args.args)
    for private in ("confidential", "8765", "CAD", "90.00", "RSC-01", "East", "2024"):
        assert private not in prompt


@pytest.mark.parametrize("failure", ["timeout", "invalid"])
def test_grounded_fallback(director: AuthenticationFixture, provider: AsyncMock, failure: str) -> None:
    if failure == "timeout":
        provider.side_effect = AITimeout("secret diagnostic")
    else:
        provider.return_value = AIMessage(content="secret diagnostic CAD 99999")
    answer = ask(director, "Summarise this view").json()["answer"]
    assert "High: CAD 20.00" in answer and "secret" not in answer
    provider.assert_awaited_once()


def test_comparison_and_follow_up(director: AuthenticationFixture, provider: AsyncMock) -> None:
    filters = {"year": 2024, "month": 2, "categories": ["c"]}
    first = ask(director, "Compare RSC-01 and RSC-02", filters=filters).json()
    assert first["answer"].startswith("RSC-01: 90.0%")
    assert "RSC-02: 50.0%" in first["answer"]
    second = ask(director, "And bottom?", filters=filters, history=[first["intent"]]).json()
    assert second["answer"].startswith("RSC-02")
    scoped = ask(director, "Compare them", history=[first["intent"]]).json()
    assert "RSC-01" in scoped["answer"] and "RSC-02" not in scoped["answer"]
    provider.assert_not_awaited()


def test_vendor_scores_and_region(director: AuthenticationFixture) -> None:
    filters = FILTERS | {"rscs": [], "categories": ["other"]}
    answer = ask(director, "Compare VEN001 and VEN002", filters=filters).json()["answer"]
    assert "all categories" in answer and "100.0% score" in answer and "90.0% score" in answer
    assert answer.index("VEN001") < answer.index("VEN002")
    assert "Select one month" in ask(director, "vendors", filters={"year": 2024}).json()["answer"]


def test_category_and_empty_data(director: AuthenticationFixture, provider: AsyncMock) -> None:
    assert "Test: CAD 30.00" in ask(director, "Category performance").json()["answer"]
    empty = ask(director, "Summary", filters=FILTERS | {"regions": ["West"]})
    assert "No matching" in empty.json()["answer"]
    assert ask(director, "Write SQL for inventory").json()["intent"] is None
    assert ask(director, "Tell me a joke").json()["intent"] is None
    provider.assert_not_awaited()


@pytest.mark.parametrize("changes", [
    {"question": " "}, {"question": "x" * 501}, {"history": [{"topic": "risk"}] * 5},
    {"filters": {"year": 2024, "month": 13}}, {"filters": FILTERS | {"regions": [" "]}},
    {"history": [{"topic": "sql"}]}, {"recovered": 1},
])
def test_input_limits(director: AuthenticationFixture, changes: dict) -> None:
    payload = {"question": "Inventory", "filters": FILTERS} | changes
    assert director.client.post(PATH, json=payload, headers=director.csrf()).status_code == 422


def test_direct_financial_follow_up_without_inference(
    director: AuthenticationFixture, provider: AsyncMock,
) -> None:
    first = ask(director, "What are the recovery and shrink percentages?").json()
    assert "CAD 90.00 (90.0%)" in first["answer"] and "CAD 10.00 (10.0%)" in first["answer"]
    breakdown = ask(director, "Break it down", history=[first["intent"]]).json()
    assert "Markdown: CAD 90.00" in breakdown["answer"]
    assert "Cost at risk: CAD 30.00" in ask(director, "Total inventory cost at risk").json()["answer"]
    provider.assert_not_awaited()


def test_disabled_provider(director: AuthenticationFixture, provider: AsyncMock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leadership_assistant.settings, "ai_enabled", False)
    assert "High: CAD 20.00" in ask(director, "Summary").json()["answer"]
    provider.assert_not_awaited()


def test_plain_language_and_private_wording(director: AuthenticationFixture, provider: AsyncMock) -> None:
    provider.return_value = AIMessage(content=(
        "In plain terms, [inventory_at_risk] makes up [inventory_at_risk_evidence].\n"
        "[critical] comes to [critical_evidence].\n"
        "[recovery_vs_loss] is higher than [recovery_vs_loss_evidence].\n"
        "Which categories account for the largest share of inventory at risk?"
    ))
    result = ask(director, "Explain this view in simple terms for Alice@private.test $8900").json()
    assert result["intent"]["style"] == "simple"
    answer = result["answer"]
    assert "In plain terms, inventory at medium or high risk makes up CAD 30.00 of the CAD 35.00" in answer
    assert "66.7% of the amount at risk" in answer
    assert "Which categories account for" in answer and "Shrink means" in answer
    assert "Total inventory:" not in answer
    prompt = provider.await_args.args[0][-1].content.lower()
    assert "simple terms" in prompt
    for private in ("alice", "private.test", "8900", "cad", "2024", "east", "rsc-01", "66.7"):
        assert private not in prompt


def test_trend_uses_filtered_year_and_follow_up(director: AuthenticationFixture, provider: AsyncMock) -> None:
    provider.return_value = AIMessage(content=(
        "[recovery] declined from [recovery_evidence].\n"
        "[risk] stayed at [risk_evidence].\n"
        "[shrink] remained at [shrink_evidence].\n"
        "Check [focus]."
    ))
    first = ask(director, "Explain the risk and recovery trend on this dashboard").json()
    assert first["intent"]["topic"] == "trend"
    assert "January to February 2024" in first["answer"]
    assert "Value recovered declined from CAD 999.00 to CAD 90.00" in first["answer"]
    assert "Cost at risk stayed at CAD 30.00" in first["answer"]
    assert "Shrink remained at CAD 10.00" in first["answer"]
    assert "reporting windows may differ" in first["answer"]
    assert "999" not in provider.await_args.args[0][-1].content
    provider.side_effect = AITimeout("private")
    follow = ask(director, "Explain that in simpler terms", history=[first["intent"]]).json()
    assert follow["intent"]["topic"] == "trend"
    assert "went down from CAD 999.00 to CAD 90.00" in follow["answer"]
    assert "private" not in follow["answer"]


@pytest.mark.parametrize("invalid", [
    "[recovery] rose from [recovery_evidence].",
    "[recovery] fell from [risk_evidence].",
    "[recovery] fell from [recovery_evidence] because of poor deliveries.",
    "[recovery] fell from CAD 9000.",
])
def test_reject_invented_relationships_and_causes(
    director: AuthenticationFixture, provider: AsyncMock, invalid: str,
) -> None:
    provider.return_value = AIMessage(content=(
        f"{invalid}\n[risk] stayed at [risk_evidence].\n"
        "[shrink] remained at [shrink_evidence].\nExamine [focus]."
    ))
    answer = ask(director, "Why did recovery decline?").json()["answer"]
    assert "fell from CAD 999.00 to CAD 90.00" in answer
    assert "do not establish a cause" in answer
    assert "poor deliveries" not in answer and "9000" not in answer and "Examine" not in answer
    provider.assert_awaited_once()


def test_action_interpretation_and_recommendation(director: AuthenticationFixture, provider: AsyncMock) -> None:
    result = ask(director, "Explain action-wise outcomes").json()
    assert "largest separately reported shrink is CAD 10.00 for Markdown" in result["answer"]
    assert "cannot establish which action was most effective" in result["answer"]
    advice = ask(director, "What should we focus on next?", history=[result["intent"]]).json()
    assert advice["answer"].startswith("Review the Markdown cases")
    assert advice["intent"]["topic"] == "actions"


def test_sparse_trend_and_scope_intersection(director: AuthenticationFixture, provider: AsyncMock) -> None:
    assert "No matching" in ask(director, "RSC-02 trend").json()["answer"]
    single = ask(director, "Explain the trend", filters=FILTERS | {"categories": ["other"]})
    assert "Only February 2024" in single.json()["answer"]
    provider.assert_not_awaited()
    with Session(director.engine) as db, db.begin():
        db.add(LeadershipSnapshot(
            report_date=date(2024, 4, 30), rsc_number="RSC-01", category_id="c",
            low_inventory_value=0, medium_inventory_value=10, high_inventory_value=30,
            value_recovered=150, value_lost=30, markdown_recovered=150,
            markdown_lost=30, vendor_return_recovered=0, donate_lost=0, dump_lost=0,
        ))
    result = ask(director, "Explain the trend").json()["answer"]
    assert "dipping to CAD 90.00 in February" in result
    assert "Missing months are excluded" in result
    assert "Shrink rose from CAD 10.00 to CAD 30.00" in result


@pytest.mark.parametrize(("question", "style"), [
    ("I need more explanation", "explain"),
    ("Could you unpack the previous answer?", "explain"),
    ("Can you make the wording easier to understand?", "simple"),
    ("Give me the gist in a sentence", "brief"),
    ("Please elabroate", "explain"),
])
def test_semantic_follow_up(
    director: AuthenticationFixture, provider: AsyncMock, question: str, style: str,
) -> None:
    first = ask(director, "Total inventory cost at risk").json()
    provider.assert_not_awaited()
    provider.return_value = AIMessage(content=f'{{"topic":"previous","style":"{style}"}}')
    result = ask(director, question, history=[first["intent"]]).json()
    assert result["intent"]["topic"] == "risk"
    assert result["intent"]["style"] == style
    assert "CAD 30.00" in result["answer"]
    if style == "explain":
        assert "Critical stock is already included" in result["answer"]
    elif style == "brief":
        assert len(result["answer"]) < len(first["answer"])
    else:
        assert "At risk means" in result["answer"]
    provider.assert_awaited_once()
    if "elabroate" in question:
        assert "elaborate" in provider.await_args.args[0][-1].content


def test_semantic_paraphrase_and_privacy(director: AuthenticationFixture, provider: AsyncMock) -> None:
    provider.return_value = AIMessage(content='{"topic":"vendor","style":"direct"}')
    history = [{"topic": "rsc", "ids": ["RSC-02"]}]
    result = ask(director, "How are suppliers performing? jane@example.test East $8765", history=history).json()
    assert "VEN001" in result["answer"] and "100.0% score" in result["answer"]
    prompt = provider.await_args.args[0][-1].content
    assert "rsc/direct" in prompt and "suppliers performing" in prompt
    for secret in ("jane", "example.test", "East", "8765", "RSC-02", "VEN001", "2024"):
        assert secret not in prompt
    provider.assert_awaited_once()


def test_follow_up_keeps_identifiers_local_and_rechecks_filters(
    director: AuthenticationFixture, provider: AsyncMock,
) -> None:
    provider.return_value = AIMessage(content='{"topic":"previous","style":"explain"}')
    history = [{"topic": "rsc", "ids": ["RSC-02"], "bottom": True, "limit": 2}]
    result = ask(director, "Could you unpack those results?", history=history).json()
    assert result["intent"] == history[0] | {"style": "explain"}
    assert "No matching RSC" in result["answer"]
    assert "RSC-02" not in provider.await_args.args[0][-1].content


@pytest.mark.parametrize("content", [
    '{"topic":"database","style":"direct"}',
    '{"topic":"vendor","style":"direct","ids":["VEN001"]}',
    '{"topic":"previous","style":"explain"}',
    '{"topic":"risk","style":"invalid"}',
    'not JSON',
])
def test_invalid_or_unbound_semantic_intent(
    director: AuthenticationFixture, provider: AsyncMock, content: str,
) -> None:
    provider.return_value = AIMessage(content=content)
    result = ask(director, "Where is our exposure concentrated?").json()
    assert result["intent"] is None and result["answer"] == leadership_assistant.UNSUPPORTED
    provider.assert_awaited_once()


def test_classifier_timeout_keeps_context(director: AuthenticationFixture, provider: AsyncMock) -> None:
    provider.side_effect = AITimeout("private diagnostic")
    result = ask(director, "I need more explanation", history=[{"topic": "financial"}]).json()
    assert result["intent"]["topic"] == "financial"
    assert "recovered plus lost value" in result["answer"]
    assert "private" not in result["answer"]
    provider.assert_awaited_once()


def test_no_inference_for_denied_question(
    auth_client: AuthenticationFixture, provider: AsyncMock,
) -> None:
    auth_client.login()
    assert ask(auth_client, "Where is exposure concentrated?").status_code == 403
    provider.assert_not_awaited()


def test_unrelated_follow_up(director: AuthenticationFixture, provider: AsyncMock) -> None:
    history = [{"topic": "summary"}]
    assert ask(director, "Tell me a joke", history=history).json()["intent"] is None
    provider.assert_not_awaited()
    provider.return_value = AIMessage(content='{"topic":"unsupported","style":"direct"}')
    assert ask(director, "Describe a movie about money.", history=history).json()["intent"] is None
    provider.assert_awaited_once()


def test_misspelled_metric_does_not_inherit_previous_topic(
    director: AuthenticationFixture, provider: AsyncMock,
) -> None:
    provider.return_value = AIMessage(content='{"topic":"financial","style":"direct"}')
    result = ask(director, "How much was recvoered?", history=[{"topic": "vendor", "ids": ["VEN002"]}]).json()
    assert result["intent"]["topic"] == "financial" and not result["intent"]["ids"]
    assert "CAD 90.00 (90.0%)" in result["answer"]
    assert "recovered" in provider.await_args.args[0][-1].content
    provider.assert_awaited_once()


@pytest.mark.parametrize("identifier", ["RSC 1", "rsc1", "RSC-01", "Rsc - 0001", "RSC    01"])
def test_rsc_question_override(
    director: AuthenticationFixture, provider: AsyncMock, identifier: str,
) -> None:
    filters = FILTERS | {"rscs": ["RSC-02"]}
    result = ask(director, f"Recovery at {identifier}", filters=filters).json()
    assert "CAD 90.00" in result["answer"]
    assert result["scope_label"] == "February 2024 | East | RSC-01 | Test"
    assert result["intent"]["dashboard"] == filters
    provider.assert_not_awaited()


def test_explicit_comparison_and_conflicting_region(director: AuthenticationFixture) -> None:
    result = ask(director, "Compare RSC 1 and RSC 2 across all regions").json()
    assert "RSC-01: 90.0%" in result["answer"] and "RSC-02: 50.0%" in result["answer"]
    assert "All regions" in result["scope_label"]
    conflict = ask(director, "Show recovery for RSC 2").json()
    assert "No matching" in conflict["answer"]
    assert "East | RSC-02" in conflict["scope_label"]
    override = ask(director, "Show recovery for RSC 2 in West").json()
    assert "CAD 10.00 (50.0%)" in override["answer"]
    assert "West | RSC-02" in override["scope_label"]


def test_named_categories_and_period_follow_up(director: AuthenticationFixture) -> None:
    with Session(director.engine) as db, db.begin():
        db.add(Category(category_id="other", category_name="Frozen Foods"))
    response = ask(director, "Compare Test and frozen foods").json()
    assert "Test: CAD 30.00" in response["answer"] and "Frozen Foods: CAD 30.00" in response["answer"]
    jan = ask(director, "Value recovered for Test in Jan 2024").json()
    assert "CAD 999.00" in jan["answer"]
    assert "January 2024" in jan["scope_label"]
    again = ask(director, "Explain that", history=[jan["intent"]]).json()
    assert "January 2024" in again["scope_label"] and "CAD 999.00" in again["answer"]
    feb = ask(director, "What about February?", history=[jan["intent"]]).json()
    assert "February 2024" in feb["scope_label"] and "CAD 90.00" in feb["answer"]
    dashboard = ask(director, "Summarise this view", history=[jan["intent"]]).json()
    assert "February 2024" in dashboard["scope_label"]


def test_vendor_name_and_ambiguous_reference(director: AuthenticationFixture) -> None:
    response = ask(director, "How did Private VEN002 perform in East?").json()
    assert "VEN002" in response["answer"] and "VEN001" not in response["answer"]
    assert "All categories | Private VEN002" in response["scope_label"]
    with Session(director.engine) as db, db.begin():
        db.add(Vendor(vendor_id="VEN003", vendor_name="Private VEN002"))
    ambiguous = ask(director, "Show Private VEN002").json()
    assert ambiguous["intent"] is None and "ambiguous" in ambiguous["answer"]


@pytest.mark.parametrize("question", [
    "Compare RSC 999 and RSC 1", "Show risk in January and February",
    "Compare Test and Unknown", "Show risk for Unknown", "Show recovery for VEN999", "Show all RSCs and RSC 1", "Category: Unknown",
])
def test_conflicting_or_unknown_entities(
    director: AuthenticationFixture, provider: AsyncMock, question: str,
) -> None:
    response = ask(director, question).json()
    assert response["intent"] is None and "CAD" not in response["answer"]
    provider.assert_not_awaited()


def test_unauthorized_entity_override(auth_client: AuthenticationFixture, provider: AsyncMock) -> None:
    assert auth_client.login().status_code == 200
    assert ask(auth_client, "Recovery in West for RSC 2 and all categories").status_code == 403
    provider.assert_not_awaited()

def test_relative_month_uses_local_clock_and_resets_year(
    director: AuthenticationFixture, monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = Mock()
    clock.now.return_value = datetime(2025, 1, 2)
    monkeypatch.setattr(leadership, "datetime", clock)
    result = ask(director, "Recovery last month").json()
    assert "December 2024" in result["scope_label"]
    assert "No matching" in result["answer"]
