"""Issue #317 (25 Dec 2026): the Monetary Policy Committee CUT the repo rate on 23 Dec,
effective 3 Jan 2027, and the brief told readers it had been HELD on "24 December".

Two things misled the editor. The live corridor row still (correctly) read 9.50, with
nothing saying a cut was announced; and the row's daily restamp date reached it as the
metric's `period`, which the prompt orders it to print. Rates verified 25 Dec 2026 against
the press reports (The Business Standard, 23 Dec: repo 9.50 -> 9.00, SLF 11 -> 10, SDF 7.50
unchanged, from 3 Jan 2027).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from brief import pipeline_v6
from brief.builders import BuilderContext, bb, macro
from brief.econdelta import EconDeltaSnapshot
from brief.history import HistoryRow
from brief.policy_decision import PolicyDecision, decision_for
from brief.validators.prose_numbers import check_metric_sub_numbers, check_policy_hold_claims

ISSUE_317 = date(2026, 12, 25)
EFFECTIVE = date(2027, 1, 3)


class _History:
    def __init__(self, rows):
        self._rows = rows

    def get_latest(self, metric_id, *, table="metric_history"):
        return self._rows.get(metric_id)

    def get_at_or_before(self, metric_id, as_of, *, table="metric_history"):
        return self._rows.get(f"{metric_id}@{as_of.isoformat()}")


def _rows(as_of, repo, sdf, slf):
    return {"policy_rate_repo": HistoryRow("policy_rate_repo", as_of, repo, "BB"),
            "policy_rate_sdf": HistoryRow("policy_rate_sdf", as_of, sdf, "BB"),
            "policy_rate_slf": HistoryRow("policy_rate_slf", as_of, slf, "BB")}


def _ctx(today, rows):
    snap = EconDeltaSnapshot(updated_at=datetime(2026, 12, 25, tzinfo=timezone.utc),
                             sources_status={}, data={"gross_reserves_usd_bn": 34.5})
    return BuilderContext(snapshot=snap, history=None if rows is None else _History(rows), today=today)


def _raw(today, rows):
    section = bb.build(_ctx(today, rows))
    (raw,) = pipeline_v6._to_v6_raw([section], today=today)
    return raw, {m["id"]: m for m in raw["metrics"]}


# ── What the editor is told ─────────────────────────────────────────────────

def test_an_announced_cut_reaches_the_editor_while_the_old_rate_is_still_in_force():
    _, cards = _raw(ISSUE_317, _rows(date(2026, 12, 24), 9.50, 7.50, 11.00))

    repo = cards["bb_policy_rate"]
    assert repo["value"] == 9.50, "the rate in force until 3 Jan is still 9.50"
    note = repo["policy_decision"]["note"]
    assert "cut the policy rate from 9.50% to 9.00% on 23 Dec 2026" in note
    assert "effective 3 Jan 2027" in note
    assert "from 11.00% to 10.00%" in cards["bb_slf"]["policy_decision"]["note"]
    assert "unchanged at 7.50%" in cards["bb_sdf"]["policy_decision"]["note"]


def test_a_confirmation_date_is_never_offered_as_a_decision_date():
    _, cards = _raw(ISSUE_317, _rows(date(2026, 12, 24), 9.50, 7.50, 11.00))
    for mid in ("bb_policy_rate", "bb_sdf", "bb_slf"):
        assert cards[mid]["period"] == "in force on 24 Dec 2026"


@pytest.mark.parametrize("today,repo,expected", [
    (date(2026, 12, 22), 9.50, None),                       # nothing announced yet
    (date(2026, 12, 23), 9.50, "effective 3 Jan 2027"),     # decision day
    (date(2027, 1, 2), 9.50, "effective 3 Jan 2027"),       # last day of the old rate
    (EFFECTIVE, 9.50, "still shows the old 9.50%"),         # in force, our feed lags
    (date(2027, 1, 7), 9.00, None),                         # feed caught up: card speaks for itself
    (date(2027, 1, 7), 8.50, None),                         # a later move: live wins, old note is silent
])
def test_the_note_follows_the_calendar_and_the_live_row(today, repo, expected):
    decision = decision_for("bb_policy_rate", repo, today)
    if expected is None:
        assert decision is None
    else:
        assert expected in decision["note"]


def test_the_live_value_is_never_overwritten_by_the_announcement():
    _, cards = _raw(date(2027, 1, 4), _rows(date(2027, 1, 4), 9.50, 7.50, 11.00))
    assert cards["bb_policy_rate"]["value"] == 9.50


def test_a_row_that_moves_early_is_not_called_in_force():
    _, cards = _raw(ISSUE_317, _rows(date(2026, 12, 24), 9.00, 7.50, 10.00))
    repo = cards["bb_policy_rate"]
    assert repo["period"] == "announced, effective 3 Jan 2027"
    assert repo["policy_decision"]["card_sub"] == "starts 3 Jan 2027 · 9.50% until then"
    assert "9.50% stays in force until then" in repo["policy_decision"]["note"]


# ── What the reader is told, whatever the model wrote ───────────────────────

def _brief(sub="Per Bangladesh Bank's 24 Dec 2026 rate decision", analysis=None, todays_call=None,
           headlines=(), tldr_text=None):
    from brief.v6_schema import MetricV6, NewsItemV6
    section = SimpleNamespace(
        slug="bb", metrics=[MetricV6(label="Policy Rate", value="9.50%", sub=sub)],
        news=[NewsItemV6(headline=h, source="FE") for h in headlines],
        tldr=tldr_text, analysis=analysis, verdict=None, banker_read=None, chart_read=None)
    return SimpleNamespace(brief=SimpleNamespace(todays_call=todays_call), sections=[section])


def test_the_policy_card_states_the_announced_cut_whatever_the_model_wrote():
    raw, _ = _raw(ISSUE_317, _rows(date(2026, 12, 24), 9.50, 7.50, 11.00))
    brief = _brief()
    pipeline_v6._stamp_policy_decision_subs(brief, [raw])
    sub = brief.sections[0].metrics[0].sub
    assert sub == "9.00% from 3 Jan 2027 · cut on 23 Dec"
    assert check_metric_sub_numbers(brief, {"bb": raw}) == [], "our own stamp must not warn"


def test_an_approved_press_card_keeps_its_outlet_credit():
    raw, cards = _raw(ISSUE_317, _rows(date(2026, 12, 24), 9.50, 7.50, 11.00))
    cards["bb_policy_rate"]["source"] = "via The Daily Star (approved)"
    brief = _brief(sub="in force on 24 Dec 2026 · via The Daily Star (approved)")
    pipeline_v6._stamp_policy_decision_subs(brief, [raw])
    assert brief.sections[0].metrics[0].sub.endswith("via The Daily Star (approved)")


def test_the_published_issue_carries_the_stamp_through_every_later_pass(monkeypatch):
    """run_publish end to end with a model that repeats issue #317's false sub."""
    from brief.publication_identity import PublishIdentity
    section = bb.build(_ctx(ISSUE_317, _rows(date(2026, 12, 24), 9.50, 7.50, 11.00)))
    slug, ord_v6, group = pipeline_v6.V5_TO_V6["bb"]
    model = {"brief": {"issue_no": 317, "volume": 1, "brief_date": ISSUE_317.isoformat()},
             "sections": [{"slug": slug, "ord": ord_v6, "title": "BB", "group_key": group,
                           "metrics": [{"label": m.label, "value": "x",
                                        "sub": "Per Bangladesh Bank's 24 Dec 2026 rate decision"}
                                       for m in section.metrics]}]}
    published = []
    for name, fake in {
        "_alert": lambda message: None, "fetch_previous_brief": lambda: None,
        "fetch_recent_news": lambda **kw: [], "fetch_metric_definitions": lambda: [],
        "_fetch_series_summaries": lambda *a, **kw: {}, "_stamp_chart_series": lambda *a, **kw: None,
        "_call_with_retries": lambda *, label, **kw: (
            model if label == "editor_v6" else {"verdict": "pass", "issues": []}),
        "publish_brief": lambda payload, **kw: published.append(payload) or "local",
    }.items():
        monkeypatch.setattr(pipeline_v6, name, fake)
    pipeline_v6.run_publish([section], ISSUE_317, expected_identity=PublishIdentity(317, ISSUE_317))
    subs = {m.label: (m.value, m.sub) for s in published[0].sections if s.slug == slug for m in s.metrics}
    assert subs["Policy Rate"] == ("9.5%", "9.00% from 3 Jan 2027 · cut on 23 Dec")
    assert subs["SLF"] == ("11%", "10.00% from 3 Jan 2027 · cut on 23 Dec")
    assert subs["SDF"] == ("7.5%", "unchanged at the 23 Dec decision")


def test_other_sections_may_cite_the_announced_rate_and_the_size_of_the_cut():
    from brief.validators.prose_numbers import _corridor_anchor_entries
    raw, _ = _raw(ISSUE_317, _rows(date(2026, 12, 24), 9.50, 7.50, 11.00))
    values = [e["normalized_value"] for e in _corridor_anchor_entries({"bb": raw}, exclude_slug="tbond")]
    scale = max(values) / 11.00
    assert pytest.approx(9.00 * scale) in values and pytest.approx(0.50 * scale) in values


@pytest.mark.parametrize("name", ["editor_v6.txt", "editor_v6_friday.txt", "subeditor_v6.txt"])
def test_every_prompt_is_told_the_confirmation_day_is_not_a_decision_date(name):
    from brief.pipeline import _load_prompt
    prompt = _load_prompt(name)
    assert "policy_decision.note" in prompt and "decision date" in prompt


def test_the_sub_editor_never_fails_an_issue_over_the_policy_rate_rule():
    """Five error-severity issues hold the publish; one false date repeated on five
    fields must not reach that."""
    from brief.pipeline import _load_prompt
    (rule,) = [l for l in _load_prompt("subeditor_v6.txt").splitlines() if l.startswith("- POLICY RATE STATE")]
    assert 'ONE issue with severity "warn"' in rule and "**error**" not in rule


def test_no_announcement_leaves_the_models_sub_alone():
    raw, _ = _raw(date(2026, 12, 1), _rows(date(2026, 12, 1), 9.50, 7.50, 11.00))
    brief = _brief(sub="call money sits 12bp under it")
    pipeline_v6._stamp_policy_decision_subs(brief, [raw])
    assert brief.sections[0].metrics[0].sub == "call money sits 12bp under it"


def test_an_outage_card_keeps_its_held_reading_label():
    raw, _ = _raw(ISSUE_317, None)
    brief = _brief(sub="Held reading · 30 Jul 2026 · BB")
    pipeline_v6._stamp_policy_decision_subs(brief, [raw])
    assert brief.sections[0].metrics[0].sub == "Held reading · 30 Jul 2026 · BB"


# ── The tripwire: "held" beside a "rate cut" headline ───────────────────────

CALL_317 = ("Bangladesh Bank's 24 December decision anchored the week, holding the policy rate at "
            "9.50% in a 7.50%–11.00% corridor; The Financial Express flagged thinner depositor returns.")
ANALYSIS_317 = ("Bangladesh Bank's 24 December decision left the policy rate at 9.50% inside a corridor "
                "of SDF 7.50% and SLF 11.00%, and T-bill cut-offs eased at the 21 December auction.")
HEADLINE_317 = "Policy rate cut: Depositors stand to lose"
HEADLINE_316 = "BB cuts policy rate by 50 basis points"


def test_issue_317s_hold_claims_warn_against_its_own_headline():
    found = check_policy_hold_claims(
        _brief(todays_call=CALL_317, analysis=ANALYSIS_317, headlines=[HEADLINE_317]), {})
    assert [w.field_path for w in found] == ["brief.todays_call", "bb.analysis"]
    assert {w.kind for w in found} == {"policy_hold_claim"}
    assert HEADLINE_317 in found[0].describe()


def test_a_hold_claim_warns_on_the_recorded_decision_even_with_no_headline():
    raw, _ = _raw(ISSUE_317, _rows(date(2026, 12, 24), 9.50, 7.50, 11.00))
    found = check_policy_hold_claims(_brief(sub=None, todays_call=CALL_317), {"bb": raw})
    assert ["was held" in w.note for w in found] == [True]


@pytest.mark.parametrize("text", [
    # Real sentences from issue #316, which reported the cut correctly.
    "Bangladesh Bank's 50bp cut takes the repo to 9.0% on today's reporting.",
    "Bangladesh Bank's move cuts the repo to 9.0%, the first easing step after holding at 9.5%.",
    # Issue #317's correct line about a different metric.
    "Non-food stays sticky at 9.26%, so the real policy rate holds just positive at 1.53%.",
    # What the note asks for.
    "The cut leaves the policy rate at 9.50% until 3 Jan 2027, then 9.00%.",
])
def test_honest_sentences_do_not_warn(text):
    assert check_policy_hold_claims(_brief(analysis=text, headlines=[HEADLINE_316]), {}) == []


@pytest.mark.parametrize("text", [
    "Call money held 12bp under the policy rate at 9.38%.",
    "Until 3 Jan the policy rate remains on hold at 9.50%.",
    "Bangladesh Bank did not hold the policy rate; it cut it to 9.00%.",
    "Bangladesh Bank kept the SDF and cut the policy rate to 9.00%.",
    "Call money held close to the policy rate at 9.38%.",
    "Banks are holding more cash in repo ahead of 3 January.",
])
def test_reviewers_honest_sentences_do_not_warn(text):
    raw, _ = _raw(ISSUE_317, _rows(date(2026, 12, 24), 9.50, 7.50, 11.00))
    assert check_policy_hold_claims(_brief(sub=None, analysis=text), {"bb": raw}) == []


@pytest.mark.parametrize("headline", [
    "Fed cuts policy rate by 25bp", "RBI cuts repo rate to 5.25%",
    "Businesses demand policy rate cut", "No policy rate cut this time", "Turkey cuts policy rate to 38%",
    "BB cuts repo auctions to once a week", "BB raises repo tenor to 14 days"])
def test_a_headline_about_someone_else_or_no_move_is_not_evidence(headline):
    brief = _brief(sub=None, todays_call="Bangladesh Bank held the policy rate at 10.00%.", headlines=[headline])
    assert check_policy_hold_claims(brief, {}) == []


@pytest.mark.parametrize("headline", [
    HEADLINE_316, HEADLINE_317, "Policy rate lowered to 9pc", "Repo rate reduced to 9%", "BB cuts policy rates",
    "BB cuts policy rate in May", "BB cuts policy rate ahead of polls"])
@pytest.mark.parametrize("claim", ["Bangladesh Bank kept the repo at 9.50%.", "The policy rate is steady at 9.50%.",
                                   "Bangladesh Bank held its key rate."])
def test_plain_hold_claims_are_caught_against_plain_headlines(headline, claim):
    assert len(check_policy_hold_claims(_brief(sub=None, tldr_text=claim, headlines=[headline]), {})) == 1


def test_a_confirmation_day_called_a_decision_warns():
    raw, _ = _raw(ISSUE_317, _rows(date(2026, 12, 24), 9.50, 7.50, 11.00))
    false = _brief(sub="Per Bangladesh Bank's 24 Dec 2026 rate decision",
                   analysis="Bangladesh Bank's 24 December decision cut the policy rate to 9.00%.")
    assert [w.field_path for w in check_policy_hold_claims(false, {"bb": raw})] == [
        "bb.analysis", "bb.metrics[0].sub"]
    true = _brief(sub=None, analysis="Bangladesh Bank's 23 December decision cut the policy rate to 9.00%.")
    assert check_policy_hold_claims(true, {"bb": raw}) == []


def test_a_recorded_hold_is_not_evidence_of_a_move(monkeypatch):
    monkeypatch.setattr("brief.policy_decision.LATEST", PolicyDecision(
        date(2027, 3, 20), date(2027, 4, 1),
        {"bb_policy_rate": (9.0, 9.0), "bb_sdf": (7.5, 7.5), "bb_slf": (10.0, 9.5)}))
    raw, _ = _raw(date(2027, 3, 22), _rows(date(2027, 3, 21), 9.0, 7.5, 10.0))
    brief = _brief(sub=None, todays_call="Bangladesh Bank held the policy rate at 9.00%.")
    assert check_policy_hold_claims(brief, {"bb": raw}) == []


def test_a_genuine_hold_does_not_warn():
    brief = _brief(todays_call="Bangladesh Bank held the policy rate at 9.50%.",
                   headlines=["BB keeps policy rate unchanged at 9.5%"])
    assert check_policy_hold_claims(brief, {}) == []


def test_the_tripwire_runs_inside_the_publish_gate():
    from tests.validators.test_prose_numbers import _year_ago_brief
    from brief.v6_schema import NewsItemV6
    from brief.validators.prose_numbers import run_prose_number_gate
    brief = _year_ago_brief(CALL_317)
    brief.sections[0].news = [NewsItemV6(headline=HEADLINE_317, source="FE")]
    assert "policy_hold_claim" in {w.kind for w in run_prose_number_gate(brief, [])}


# ── The changeover on 3 January, without another code change ────────────────

def test_the_outage_fallback_changes_over_on_the_effective_date():
    def fallback(today):
        cards = {m.id: m for m in bb.build(_ctx(today, None)).metrics}
        return [(cards[i].value, cards[i].as_of, cards[i].stale)
                for i in ("bb_policy_rate", "bb_sdf", "bb_slf")]
    before, after = fallback(date(2027, 1, 2)), fallback(EFFECTIVE)
    assert before == [(9.50, date(2026, 7, 30), True), (7.50, date(2026, 7, 30), True),
                      (11.00, date(2026, 7, 30), True)]
    assert after == [(9.00, EFFECTIVE, True), (7.50, EFFECTIVE, True), (10.00, EFFECTIVE, True)]


def test_december_inflation_is_paired_with_the_december_rate_after_the_cut():
    """December CPI prints in January, after the live row has moved to 9.00. The rate in
    force in December was 9.50; without the changeover the real rate would read 50bp low
    and be captioned "30 Jul cut"."""
    dec = date(2026, 12, 31)
    rows = {**_rows(date(2027, 1, 8), 9.00, 7.50, 10.00),
            "point_to_point_inflation": HistoryRow("point_to_point_inflation", dec, 8.00, "BBS"),
            "policy_rate_repo@2026-12-31": HistoryRow("policy_rate_repo", dec, 9.50, "BB")}
    value, as_of, note = macro._real_policy_rate(_ctx(date(2027, 1, 8), rows))
    assert (value, as_of) == (pytest.approx(1.50), dec)
    assert "9.50% repo" in note and "cut" not in note


def test_november_inflation_is_paired_with_the_old_rate_even_if_the_row_moves_early():
    nov = date(2026, 11, 30)
    rows = {**_rows(ISSUE_317, 9.00, 7.50, 10.00),
            "point_to_point_inflation": HistoryRow("point_to_point_inflation", nov, 7.97, "BBS")}
    value, _, note = macro._real_policy_rate(_ctx(ISSUE_317, rows))
    assert value == pytest.approx(1.53)
    assert "9.50% repo" in note
    # An approved press row for the coming rate must not be credited with the old one.
    rows["policy_rate_repo"] = HistoryRow("policy_rate_repo", ISSUE_317, 9.00, "media-approved:tbsnews")
    value, _, note = macro._real_policy_rate(_ctx(ISSUE_317, rows))
    assert value == pytest.approx(1.53) and "approved" not in note


def test_january_inflation_is_paired_with_the_new_rate_and_names_that_cut():
    jan = date(2027, 1, 31)
    rows = {**_rows(date(2027, 2, 8), 9.00, 7.50, 10.00),
            "point_to_point_inflation": HistoryRow("point_to_point_inflation", jan, 8.00, "BBS")}
    value, _, note = macro._real_policy_rate(_ctx(date(2027, 2, 8), rows))
    assert value == pytest.approx(1.00)
    assert "9.00% repo (3 Jan cut)" in note
