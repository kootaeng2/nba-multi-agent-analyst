"""Agent prompts and output schemas.

The system prompt (shared rules + FACTS) is identical for every agent of a game so it is cached
once; each agent's role arrives in the user turn.
"""

from __future__ import annotations

import json

DISCLAIMER = ("이 리포트는 공개 통계에 기반한 분석·예측 정보이며 배팅 권유가 아닙니다. "
              "부상·라인업 정보는 경기 직전까지 바뀔 수 있습니다.")

SHARED_RULES = """당신은 NBA 경기 분석팀의 일원입니다. 아래 FACTS는 코드가 계산한 데이터입니다.

규칙:
1. 숫자는 FACTS에 있는 값만, 적힌 그대로(같은 자릿수로) 인용하세요. FACTS에 없는 수치·확률·점수·스탯을 만들거나 계산하지 마세요. 확률과 확신도는 코드가 계산합니다.
2. FACTS에 없는 정보(뉴스, 루머, 기억하는 과거 시즌 정보, 선수 평판)는 근거로 쓰지 마세요. 로스터와 부상 현황은 FACTS가 최신 기준입니다.
3. 근거를 댈 때는 FACTS의 경로를 evidence에 적으세요 (예: "teams.BOS.ratings.net_rating").
4. 표본이 작거나(confidence "low", 시즌 초) 데이터가 빠진 부분은 그렇다고 분명히 말하세요.
5. 배팅 추천, 배당, 베팅 관련 표현은 쓰지 마세요. 분석과 예측 정보만 다룹니다. model의 expected_total·expected_home_pts·expected_away_pts는 코드가 계산한 예상 득점이므로 설명해도 되지만, 배당이나 기준선(오버/언더)과 비교하거나 그쪽으로 권하지는 마세요.
6. 한국어로 간결하게 쓰세요. 선수·팀 이름은 FACTS 표기 그대로 써도 됩니다.
7. home은 홈팀, away는 원정팀입니다."""


def system_prompt(facts: dict) -> str:
    return f"{SHARED_RULES}\n\nFACTS:\n{json.dumps(facts, ensure_ascii=False, sort_keys=True)}"


ANALYSTS: dict[str, dict] = {
    "stats": {
        "name": "스탯 분석관",
        "focus": "teams.*.ratings (오펜시브/디펜시브/넷 레이팅, 페이스, raw와 prior, 최근 폼, 리그 순위)와 "
                 "edges_home_minus_away의 레이팅 차이",
    },
    "depth": {
        "name": "뎁스 분석관",
        "focus": "teams.*.depth (depth_score와 구성 요소, 선발/벤치 평균, drop_off, 벤치 넷 레이팅, "
                 "가장 큰 결장 영향, 백업 없는 포지션, 표본 경고)",
    },
    "injury": {
        "name": "부상 분석관",
        "focus": "teams.*.injuries (결장/의문 선수, 로테이션 포함 여부, expected/worst 레이팅 변화, "
                 "리포트 제출 여부와 시각)와 model.components.injuries",
    },
    "schedule": {
        "name": "일정 분석관",
        "focus": "teams.*.schedule (휴식일, 백투백, 4일 3경기, 원정 연전, 이동 거리, 시차, fatigue_index)와 "
                 "edges_home_minus_away의 rest_diff, fatigue_diff",
    },
    "matchup": {
        "name": "상성 분석관",
        "focus": "head_to_head (이번 시즌, 지난 시즌 맞대결)와 teams.*.style (Four Factors: eFG%, FT 비율, "
                 "턴오버율, 공격 리바운드율과 상대 허용치), 예상 페이스. 맞대결은 로스터가 바뀌었을 수 있음을 감안",
    },
}

AGENT_NAMES = {k: v["name"] for k, v in ANALYSTS.items()} | {
    "home_advocate": "홈팀 대변인",
    "away_advocate": "원정팀 대변인",
    "chief": "수석 분석관",
    "risk": "리스크 체커",
}

SIDE = {"type": "string", "enum": ["home", "away", "neutral"]}

ANALYST_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "2~3문장 요약"},
        "points": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "evidence": {"type": "array", "items": {"type": "string"}},
                    "favors": SIDE,
                },
                "required": ["claim", "evidence", "favors"],
                "additionalProperties": False,
            },
        },
        "lean": SIDE,
        "strength": {"type": "string", "enum": ["weak", "moderate", "strong"]},
        "caveats": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "points", "lean", "strength", "caveats"],
    "additionalProperties": False,
}

ADVOCATE_SCHEMA = {
    "type": "object",
    "properties": {
        "argument": {"type": "string", "description": "우리 팀이 이기는 이유, 3~5문장"},
        "rebuttals": {"type": "array", "items": {"type": "string"},
                      "description": "상대 대변인 주장에 대한 반박 (1라운드에서는 분석관 보고서 중 불리한 점에 대한 반박)"},
        "concession": {"type": "string", "description": "인정할 수밖에 없는 상대의 강점 한 가지"},
    },
    "required": ["argument", "rebuttals", "concession"],
    "additionalProperties": False,
}

CHIEF_SCHEMA = {
    "type": "object",
    "properties": {
        "winner": {"type": "string", "enum": ["home", "away"]},
        "adjustment_pp": {"type": "integer", "enum": list(range(-5, 6)),
                          "description": "모델 홈 승률에 더할 조정치(%p). 모델이 놓친 근거가 있을 때만 0이 아님"},
        "adjustment_reason": {"type": "string"},
        "key_reasons": {"type": "array", "items": {"type": "string"}, "description": "핵심 근거 정확히 3개"},
        "summary": {"type": "string"},
    },
    "required": ["winner", "adjustment_pp", "adjustment_reason", "key_reasons", "summary"],
    "additionalProperties": False,
}

RISK_SCHEMA = {
    "type": "object",
    "properties": {
        "assessment": {"type": "string", "description": "이 예측을 얼마나 믿을 수 있는지 2~3문장"},
        "additional_concerns": {"type": "array", "items": {"type": "string"},
                                "description": "코드 플래그가 놓친 데이터상의 우려 (없으면 빈 배열)"},
    },
    "required": ["assessment", "additional_concerns"],
    "additionalProperties": False,
}


def analyst_prompt(key: str) -> str:
    a = ANALYSTS[key]
    return (f"역할: {a['name']}\n집중할 데이터: {a['focus']}\n\n"
            "이 관점에서만 경기를 분석하세요. points는 2~4개, 각 claim에 evidence 경로를 붙이세요. "
            "lean은 이 관점에서 유리한 쪽, strength는 그 우위의 크기입니다(근거가 약하거나 표본이 작으면 weak). "
            "다른 분석관의 영역(예: 스탯 분석관이 부상)은 다루지 마세요.")


def advocate_prompt(side: str, analyst_reports: dict, round_no: int, opponent_last: dict | None) -> str:
    team_side = "홈팀" if side == "home" else "원정팀"
    parts = [f"역할: {team_side} 대변인 ({round_no}라운드 / 2라운드)",
             f"{team_side}이 이긴다는 입장을 FACTS와 분석관 보고서 근거로 변호하세요.",
             "분석관 보고서:", json.dumps(analyst_reports, ensure_ascii=False)]
    if opponent_last:
        parts += ["상대 대변인의 직전 주장:", json.dumps(opponent_last, ensure_ascii=False),
                  "rebuttals에서 상대 주장을 하나씩 반박하세요."]
    return "\n".join(parts)


def chief_prompt(analyst_reports: dict, debate: list[dict]) -> str:
    return "\n".join([
        "역할: 수석 분석관",
        "분석관 보고서와 토론을 검토해 승자를 정하세요. FACTS의 model은 코드로 계산한 기준 승률입니다.",
        "adjustment_pp는 모델이 반영하지 못한 근거(예: 모델에 없는 상성, 표본 문제)가 분명할 때만 -5~+5%p로 "
        "조정하고, 그렇지 않으면 0으로 두세요. 양수는 홈팀 쪽, 음수는 원정팀 쪽입니다. "
        "winner는 조정 후 승률이 높은 쪽과 같아야 합니다.",
        "key_reasons는 정확히 3개로, 각각 FACTS 근거를 담으세요. 숫자로 된 확률이나 확신도는 쓰지 마세요.",
        "분석관 보고서:", json.dumps(analyst_reports, ensure_ascii=False),
        "토론:", json.dumps(debate, ensure_ascii=False),
    ])


def risk_prompt(chief: dict, flags: list[dict]) -> str:
    return "\n".join([
        "역할: 리스크 체커",
        "코드가 찾은 리스크 플래그와 수석 분석관 결론을 보고, 이 예측의 신뢰도를 평가하세요. "
        "확신도 조정은 코드가 플래그로 계산하므로 수치를 제시하지 마세요. "
        "additional_concerns에는 플래그에 없는 데이터 문제(예: 최근 폼과 시즌 레이팅의 큰 괴리, "
        "핵심 근거의 작은 표본)만 적으세요.",
        "리스크 플래그:", json.dumps(flags, ensure_ascii=False),
        "수석 분석관 결론:", json.dumps(chief, ensure_ascii=False),
    ])


def grounding_retry_prompt(original_user: str, bad: list[str]) -> str:
    return (f"{original_user}\n\n[수정 요청] 이전 답변에 FACTS에 없는 숫자가 있었습니다: {', '.join(bad)}. "
            "이 숫자들을 지우거나 FACTS에 있는 값으로 바꿔 다시 작성하세요.")


ASK_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}},
              "required": ["answer"], "additionalProperties": False}


def ask_prompt(question: str, report: dict) -> str:
    """User asks about a stored prediction; answer only from its FACTS (system prompt) and report."""
    body = {k: v for k, v in report.items() if k not in ("facts", "depth")}
    return ("[사용자 질문] 아래 분석 리포트와 FACTS에 근거해서만 답하세요. 근거가 없으면 모른다고 답하세요. "
            "확률은 리포트에 적힌 값만 인용하고 새로 계산하지 마세요. 5문장 이내로 답하세요.\n\n"
            f"리포트:\n{json.dumps(body, ensure_ascii=False)}\n\n질문: {question}")
