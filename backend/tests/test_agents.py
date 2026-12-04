import asyncio
import copy

import pytest

from app.agents import prompts
from app.agents.grounding import collect_numbers, text_of, ungrounded_numbers
from app.agents.llm import Usage
from app.agents.pipeline import Pipeline
from app.model.risk import FILTER_THRESHOLD, MAX_SHRINK, SHRINK, apply_shrink, assess_risk
from app.model.win_prob import HOME_COURT_POINTS, MARGIN_SIGMA, TeamModelInputs, normal_cdf, win_probability


def team_inputs(net=0.0, pace=100.0, inj=0.0, share=0.75, fatigue=0.0):
    return TeamModelInputs(net, pace, inj, share, fatigue)


# ---- win probability ------------------------------------------------------

def test_even_teams_get_home_court_only():
    wp = win_probability(team_inputs(), team_inputs())
    assert wp.expected_margin == pytest.approx(HOME_COURT_POINTS, abs=0.05)
    assert wp.home_win_prob == pytest.approx(normal_cdf(HOME_COURT_POINTS / MARGIN_SIGMA), abs=0.001)


def test_components_sum_to_margin():
    wp = win_probability(team_inputs(net=5, inj=-1.0, fatigue=2.0), team_inputs(net=-2, pace=96))
    assert sum(wp.components.values()) == pytest.approx(wp.expected_margin, abs=0.1)
    assert wp.components["injuries"] < 0 and wp.components["fatigue"] < 0


def test_injuries_and_fatigue_move_probability_the_right_way():
    base = win_probability(team_inputs(net=3), team_inputs()).home_win_prob
    assert win_probability(team_inputs(net=3, inj=-1.5), team_inputs()).home_win_prob < base
    assert win_probability(team_inputs(net=3), team_inputs(fatigue=2.0)).home_win_prob > base


# ---- risk -----------------------------------------------------------------

def facts_fixture(games=20, report="11/01/26 10:45 AM", submitted=True, questionable=0, low=0, missing=()):
    def team(abbr):
        listed = [{"player": f"{abbr} Q{i}", "status": "Questionable", "in_rotation": True, "reason": "x",
                   "mpg": 30.0, "rating": 12.0} for i in range(questionable)]
        rotation = [{"name": f"{abbr}{i}", "role": "starter", "mpg": 30.0, "rating": 10.0,
                     "confidence": "low" if i < low else "high"} for i in range(7)]
        return {"name": abbr, "ratings": {"games": games, "net_rating": 4.2},
                "injuries": {"team_submitted_report": submitted, "listed": listed},
                "depth": {"rotation": rotation}}
    return {
        "game": {"home": "BOS", "away": "ORL", "matchup": "ORL@BOS"},
        "data_as_of": {"injury_report_et": report},
        "teams": {"BOS": team("BOS"), "ORL": team("ORL")},
        "model": {"home_win_prob": 0.7, "home_win_pct": 70.0, "away_win_pct": 30.0, "expected_margin": 7.3},
        "missing_data": list(missing),
    }


def test_clean_game_has_no_flags():
    r = assess_risk(facts_fixture())
    assert r.flags == [] and r.total_shrink == 0 and not r.filtered


def test_risk_flags_accumulate_and_cap():
    r = assess_risk(facts_fixture(games=5, questionable=1))
    assert {f.code for f in r.flags} == {"early_season", "questionable_rotation"}
    assert r.total_shrink == pytest.approx(SHRINK["early_season"] + 2 * SHRINK["questionable_rotation"])

    worst = assess_risk(facts_fixture(games=3, report=None, questionable=3, low=4, missing=("a", "b")))
    assert worst.total_shrink == MAX_SHRINK and worst.filtered


def test_not_submitted_only_flagged_when_report_exists():
    assert {f.code for f in assess_risk(facts_fixture(submitted=False)).flags} == {"report_not_submitted"}
    assert {f.code for f in assess_risk(facts_fixture(report=None, submitted=False)).flags} == {"no_injury_report"}


def test_filter_threshold():
    r = assess_risk(facts_fixture(games=5, missing=("x", "y", "z")))
    assert r.total_shrink >= FILTER_THRESHOLD and r.filtered


def test_apply_shrink_pulls_toward_half():
    assert apply_shrink(0.8, 0.0) == 0.8
    assert apply_shrink(0.8, 0.5) == pytest.approx(0.65)
    assert apply_shrink(0.2, 1.0) == 0.5


# ---- grounding -------------------------------------------------------------

FACTS = {"teams": {"BOS": {"net": 8.83, "efg": 0.558, "games": 5}}, "model": {"pct": 92.4}, "date": "2026-11-01"}


def test_grounded_numbers_pass():
    text = "보스턴 넷 레이팅 8.8점, eFG 55.8%(0.558), 승률 92.4%, 5경기, 3가지 이유, 2026-11-01 경기"
    assert ungrounded_numbers(text, FACTS) == []


def test_invented_numbers_are_caught():
    assert ungrounded_numbers("예상 점수 112-105, 승률 64%", FACTS) == ["112", "105", "64"]


def test_precision_matters():
    assert ungrounded_numbers("넷 레이팅 8.9", FACTS) == ["8.9"]
    assert ungrounded_numbers("넷 레이팅 9", FACTS) == []  # 8.83 rounds to 9


def test_negative_numbers_match_abs():
    assert ungrounded_numbers("마진 -19.8", {"m": -19.8}) == []


def test_collect_numbers_skips_bools_and_reads_strings():
    assert collect_numbers({"a": True, "b": [1, "x 2.5"]}) == [1.0, 2.5]


def test_text_of_walks_strings_only():
    assert text_of({"a": "x", "n": 12, "l": ["y", {"z": "w"}]}) == "x\ny\nw"


# ---- pipeline with a fake LLM ---------------------------------------------

class FakeLLM:
    """Returns canned outputs keyed by the role line of the prompt; can inject one bad number."""

    def __init__(self, adjustment=0, chief_winner="home", bad_once=None):
        self.usage = Usage()
        self.calls: list[str] = []
        self.adjustment = adjustment
        self.chief_winner = chief_winner
        self.bad_once = dict(bad_once or {})

    async def complete_json(self, *, system, user, schema, effort):
        self.usage.calls += 1
        role = user.splitlines()[0]
        self.calls.append(role)
        retry = "[수정 요청]" in user
        bad = "" if retry else self.bad_once.pop(role, "")
        if schema is prompts.ANALYST_SCHEMA:
            return {"summary": f"{role} 요약 {bad}".strip(), "points": [], "lean": "home", "strength": "weak",
                    "caveats": []}
        if schema is prompts.ADVOCATE_SCHEMA:
            return {"argument": f"{role} 주장", "rebuttals": [], "concession": "없음"}
        if schema is prompts.CHIEF_SCHEMA:
            return {"winner": self.chief_winner, "adjustment_pp": self.adjustment, "adjustment_reason": "",
                    "key_reasons": ["a", "b", "c"], "summary": "결론"}
        return {"assessment": "보통", "additional_concerns": []}


def run(llm, facts, events=None):
    return asyncio.run(Pipeline(llm, on_event=(events.append if events is not None else None)).run(facts))


def test_pipeline_order_and_call_count():
    llm, events = FakeLLM(), []
    report = run(llm, facts_fixture(), events)
    assert llm.usage.calls == 5 + 2 * 2 + 1 + 1
    phases = [e["phase"] for e in events if e["type"] == "phase"]
    assert phases == ["analysis", "debate", "decision", "risk"]
    assert events[-1]["type"] == "final"
    assert set(report["analysts"]) == set(prompts.ANALYSTS)
    assert [d["round"] for d in report["debate"]] == [1, 2]


def test_round_two_sees_opponent():
    seen = []

    class Recording(FakeLLM):
        async def complete_json(self, *, system, user, schema, effort):
            seen.append(user)
            return await super().complete_json(system=system, user=user, schema=schema, effort=effort)

    run(Recording(), facts_fixture())
    round2 = [u for u in seen if u.startswith("역할: 홈팀 대변인 (2라운드")]
    assert len(round2) == 1 and "원정팀 대변인 (1라운드" in round2[0]  # away's round-1 argument is quoted
    round1 = [u for u in seen if u.startswith("역할: 홈팀 대변인 (1라운드")]
    assert "상대 대변인의 직전 주장" not in round1[0]


def test_probability_trail_is_code_computed():
    report = run(FakeLLM(adjustment=-5), facts_fixture(games=5))
    trail = report["probability_trail"]
    assert trail["chief_home_prob"] == pytest.approx(0.65)
    assert trail["final_home_prob"] == pytest.approx(apply_shrink(0.65, SHRINK["early_season"]))
    assert report["prediction"]["winner"] == "BOS"
    assert report["prediction"]["confidence_pct"] == pytest.approx(trail["final_home_prob"] * 100, abs=0.05)


def test_inconsistent_chief_winner_is_overridden():
    report = run(FakeLLM(chief_winner="away"), facts_fixture())
    assert report["prediction"]["winner"] == "BOS"
    assert any("chief picked away" in n for n in report["notes"])


def test_ungrounded_number_triggers_one_retry():
    llm = FakeLLM(bad_once={"역할: 스탯 분석관": "승률 64.2%"})
    report = run(llm, facts_fixture())
    assert llm.usage.calls == 12  # one extra call
    assert report["grounding"] == {}
    assert "64.2" not in report["analysts"]["stats"]["summary"]


def test_report_contains_disclaimer_and_input_is_not_mutated():
    facts = facts_fixture()
    before = copy.deepcopy(facts)
    report = run(FakeLLM(), facts)
    assert report["disclaimer"] == prompts.DISCLAIMER
    assert facts == before


# ---- LLM providers --------------------------------------------------------

def test_gemini_schema_converts_integer_enums_only():
    from app.agents.llm import gemini_schema
    out = gemini_schema(prompts.CHIEF_SCHEMA)
    adj = out["properties"]["adjustment_pp"]
    assert "enum" not in adj and (adj["minimum"], adj["maximum"]) == (-5, 5)
    assert out["properties"]["winner"]["enum"] == ["home", "away"]      # string enums untouched
    assert "enum" in prompts.CHIEF_SCHEMA["properties"]["adjustment_pp"]  # original not mutated


def test_make_llm_selection(monkeypatch):
    from app.agents import llm
    for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "LLM_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(llm.LLMError, match="no LLM key"):
        llm.make_llm()
    with pytest.raises(llm.LLMError, match="unknown LLM_PROVIDER"):
        llm.make_llm("openai")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert isinstance(llm.make_llm(), llm.GeminiLLM)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    assert isinstance(llm.make_llm(), llm.AnthropicLLM)            # Anthropic wins when both exist
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    assert isinstance(llm.make_llm(), llm.GeminiLLM)               # explicit choice wins


def test_gemini_requires_key(monkeypatch):
    from app.agents import llm
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(llm.LLMError, match="GEMINI_API_KEY"):
        llm.GeminiLLM()


def _gemini(monkeypatch):
    from app.agents import llm
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(llm, "GEMINI_BACKOFF_SECONDS", 0)
    return llm.GeminiLLM()


class _Resp:
    def __init__(self, text='{"ok": 1}', finish="STOP", candidates=True):
        from types import SimpleNamespace as NS
        self.text = text
        self.candidates = [NS(finish_reason=NS(name=finish))] if candidates else []
        self.prompt_feedback = None
        from google.genai import types  # real SDK class, so a wrong field name fails here too
        self.usage_metadata = types.GenerateContentResponseUsageMetadata(
            prompt_token_count=100, candidates_token_count=20, thoughts_token_count=5,
            cached_content_token_count=0)


def _call(g, responses):
    """Run complete_json with generate_content replaced by a scripted sequence."""
    it = iter(responses)

    async def fake(**kwargs):
        r = next(it)
        if isinstance(r, Exception):
            raise r
        return r

    g.client = type("C", (), {"aio": type("A", (), {"models": type("M", (), {"generate_content": staticmethod(fake)})})})()
    return asyncio.run(g.complete_json(system="s", user="u", schema=prompts.RISK_SCHEMA, effort="low"))


def test_gemini_parses_and_counts_usage(monkeypatch):
    g = _gemini(monkeypatch)
    assert _call(g, [_Resp()]) == {"ok": 1}
    assert (g.usage.calls, g.usage.input_tokens, g.usage.output_tokens) == (1, 100, 25)


def test_gemini_retries_429_then_succeeds(monkeypatch):
    from google.genai import errors
    g = _gemini(monkeypatch)
    rate = errors.ClientError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    assert _call(g, [rate, rate, _Resp()]) == {"ok": 1}


def test_gemini_non_429_client_error_is_not_retried(monkeypatch):
    from google.genai import errors
    from app.agents.llm import LLMError
    g = _gemini(monkeypatch)
    bad = errors.ClientError(400, {"error": {"message": "bad schema", "status": "INVALID_ARGUMENT"}})
    with pytest.raises(LLMError, match="400"):
        _call(g, [bad, _Resp()])


def test_gemini_gives_up_after_retries(monkeypatch):
    from google.genai import errors
    from app.agents.llm import GEMINI_RETRIES, LLMError
    g = _gemini(monkeypatch)
    rate = errors.ClientError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    with pytest.raises(LLMError, match="after"):
        _call(g, [rate] * GEMINI_RETRIES)


@pytest.mark.parametrize("finish,match", [("MAX_TOKENS", "truncated"), ("SAFETY", "blocked")])
def test_gemini_bad_finish_reasons(monkeypatch, finish, match):
    from app.agents.llm import LLMError
    with pytest.raises(LLMError, match=match):
        _call(_gemini(monkeypatch), [_Resp(finish=finish)])


def test_gemini_bad_json_is_retried(monkeypatch):
    g = _gemini(monkeypatch)
    assert _call(g, [_Resp(text="{not json"), _Resp()]) == {"ok": 1}


def test_chief_adjustment_is_clamped_in_pipeline():
    report = run(FakeLLM(adjustment=40), facts_fixture())
    assert report["chief"]["adjustment_pp"] == 5
    assert report["probability_trail"]["chief_home_prob"] == pytest.approx(0.75)


def test_gemini_strong_model_only_for_high_effort(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL_STRONG", "strong-x")
    g = _gemini(monkeypatch)
    assert g._model_for("high") == "strong-x"
    assert g._model_for("medium") == g.model
    g.strong_model = None
    assert g._model_for("high") == g.model


def test_expected_total_and_scores_are_consistent_with_margin():
    home = TeamModelInputs(2.0, 100, 0, 0.7, 0, off_rating=118.0, def_rating=116.0)
    away = TeamModelInputs(-1.0, 98, 0, 0.7, 0, off_rating=112.0, def_rating=113.0)
    wp = win_probability(home, away)
    assert wp.expected_total == pytest.approx(99 / 100 * (118 + 113 + 112 + 116) / 2, abs=0.05)
    assert wp.expected_home_pts - wp.expected_away_pts == pytest.approx(wp.expected_margin, abs=0.1)
    assert win_probability(make_inputs := TeamModelInputs(0, 100, 0, 0.7, 0), make_inputs).expected_total is None
