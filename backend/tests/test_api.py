import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.agents.facts import GameFacts
from app.agents.llm import LLMError
from app.api import main as api
from app.clock import today_et
from app.db.store import Store
from tests.test_agents import FakeLLM, facts_fixture
from tests.test_tracking import FakeClient, frame

NOW = datetime.now(timezone.utc)
TIPOFF = (NOW + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
DAY = today_et()


def schedule_frame(status=1, tipoff=TIPOFF):
    df = frame(status=status, day=DAY.strftime("%m/%d/%Y 00:00:00"), game_id="0022600001")
    df["gameDateTimeUTC"] = tipoff
    return df


def fake_facts(client, home, away, day):
    facts = facts_fixture()
    facts["game"] |= {"game_id": "0022600001", "date_et": str(day), "tipoff_utc": TIPOFF, "home": home,
                      "away": away, "matchup": f"{away}@{home}"}
    facts["teams"] = {home: facts["teams"]["BOS"], away: facts["teams"]["ORL"]}
    facts["data_as_of"]["built_utc"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    facts["edges_home_minus_away"] = {"net_rating_diff": 2.0}
    return GameFacts("0022600001", str(day), home, away, facts, {}, {})


@pytest.fixture
def make_client(tmp_path):
    opened = []

    def make(df=None, llm=FakeLLM, facts=fake_facts):
        services = api.Services(store=Store(tmp_path / "t.sqlite3"),
                                client=FakeClient(df if df is not None else schedule_frame()),
                                llm_factory=llm, facts_builder=facts)
        c = TestClient(api.create_app(lambda: services))
        c.__enter__()
        opened.append(c)
        return c
    yield make
    for c in opened:
        c.__exit__(None, None, None)


BODY = {"date": str(DAY), "home": "BOS", "away": "MIL"}


def events_of(client, job_id, **kw):
    out = []
    with client.websocket_connect(f"/ws/jobs/{job_id}", **kw) as ws:
        try:
            while True:
                out.append(ws.receive_json())
        except WebSocketDisconnect:
            pass
    return out


def test_games_lists_predictability_and_freshness(make_client):
    body = make_client().get("/api/games").json()
    assert body["games"][0]["predictable"] and body["data_as_of_utc"] and body["disclaimer"]


def test_prediction_streams_events_then_is_stored(make_client):
    c = make_client()
    job = c.post("/api/predictions", json=BODY)
    assert job.status_code == 202
    events = events_of(c, job.json()["job_id"])
    assert [e["seq"] for e in events] == list(range(len(events)))
    assert [e["phase"] for e in events if e["type"] == "phase"] == ["data", "analysis", "debate", "decision", "risk"]
    assert events[-1]["type"] == "saved"
    # A late subscriber gets the same history.
    assert events_of(c, job.json()["job_id"]) == events
    detail = c.get(f"/api/predictions/{events[-1]['prediction_id']}").json()
    assert detail["status"] == "pending" and detail["counted"] and len(detail["report"]["debate"]) == 2
    assert c.get("/api/accuracy").json()["games_pending"] == 1


@pytest.mark.parametrize("df", [schedule_frame(status=2), schedule_frame(status=3),
                                schedule_frame(tipoff="2020-01-01T00:00:00Z")])
def test_started_games_are_refused(make_client, df):
    assert make_client(df).post("/api/predictions", json=BODY).status_code == 409


def test_unknown_game_and_bad_input(make_client):
    c = make_client()
    assert c.post("/api/predictions", json=BODY | {"home": "LAL"}).status_code == 404
    assert c.post("/api/predictions", json=BODY | {"home": "lakers"}).status_code == 422
    assert c.get("/api/predictions/999").status_code == 404
    assert c.get("/api/depth/XXX").status_code == 404


def test_llm_failure_reaches_the_socket_and_stores_nothing(make_client):
    def broken():
        raise LLMError("no key")
    c = make_client(llm=broken)
    events = events_of(c, c.post("/api/predictions", json=BODY).json()["job_id"])
    assert events[-1]["type"] == "error" and "no key" in events[-1]["message"]
    assert c.get("/api/predictions").json()["predictions"] == []


def test_same_game_shares_one_running_job(make_client):
    gate = threading.Event()

    def slow(*a):
        gate.wait(5)
        return fake_facts(*a)
    c = make_client(facts=slow)
    first = c.post("/api/predictions", json=BODY).json()["job_id"]
    # Data gathering holds the NBA lock here; the repeat request must not wait for it.
    second = c.post("/api/predictions", json=BODY).json()["job_id"]
    gate.set()
    assert first == second
    events_of(c, first)


def test_daily_limit(make_client, monkeypatch):
    monkeypatch.setenv("MAX_PREDICTIONS_PER_DAY", "0")
    assert make_client().post("/api/predictions", json=BODY).status_code == 429


def test_foreign_origin_socket_refused(make_client):
    c = make_client()
    job = c.post("/api/predictions", json=BODY).json()["job_id"]
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect(f"/ws/jobs/{job}", headers={"origin": "https://evil.test"}):
            pass
    assert events_of(c, job, headers={"origin": "http://localhost:5173"})[-1]["type"] == "saved"


def test_results_update_route(make_client):
    c = make_client()
    events_of(c, c.post("/api/predictions", json=BODY).json()["job_id"])
    assert len(c.post("/api/results/update").json()["not_final"]) == 1


class AskLLM(FakeLLM):
    """Answers questions; the first answer carries a number that is in neither FACTS nor the report."""

    async def complete_json(self, *, system, user, schema, effort):
        if schema is not api.prompts.ASK_SCHEMA:
            return await super().complete_json(system=system, user=user, schema=schema, effort=effort)
        self.calls.append("ask")
        return {"answer": "답변 라인업 9999" if "[수정 요청]" not in user else "답변"}


def test_ask_answers_retries_ungrounded_and_limits(make_client):
    c = make_client(llm=AskLLM)
    pid = events_of(c, c.post("/api/predictions", json=BODY).json()["job_id"])[-1]["prediction_id"]
    r = c.post(f"/api/predictions/{pid}/ask", json={"question": "왜 홈팀이 유리한가?"})
    assert r.status_code == 200 and r.json()["answer"] == "답변" and r.json()["ungrounded"] == []
    for _ in range(api.MAX_ASKS_PER_PREDICTION - 1):
        c.post(f"/api/predictions/{pid}/ask", json={"question": "또 질문"})
    assert c.post(f"/api/predictions/{pid}/ask", json={"question": "초과"}).status_code == 429
    assert c.post("/api/predictions/999/ask", json={"question": "없는 예측"}).status_code == 404
