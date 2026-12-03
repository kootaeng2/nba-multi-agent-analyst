# NBA Multi-Agent Analyst

NBA 경기의 홈팀 승리 확률을 계산하고, LLM 에이전트 팀이 근거를 해석하는 분석 백엔드입니다.
공개 통계 기반의 분석·예측 정보이며 배팅 권유가 아닙니다.

## 핵심 원칙

**숫자는 코드가 계산하고, LLM은 해석만 합니다.**

```
model_home_prob  ──(수석 분석관 조정, ±5%p로 코드가 강제)──▶  chief_home_prob
                 ──(리스크 플래그 축소, 0.5 쪽으로 수렴)────▶  final_home_prob
```

- 승률 모델: `P(홈 승) = Φ(예상 마진 / 13.8)`. 마진은 레이팅 차이, 부상 영향, 홈코트(1.7점), 피로도의 합입니다.
- 에이전트가 쓴 숫자가 FACTS에 없으면 1회 재시도하고, 남은 항목은 리포트에 기록합니다.
- 경기 시작 이후에 만들어진 입력·리포트는 저장하지 않습니다.
- 단계별 확률을 모두 저장하므로 에이전트가 정확도에 기여했는지 측정할 수 있습니다.

## 에이전트 파이프라인

분석관 5명(스탯, 뎁스, 부상, 일정, 상성, 병렬) → 홈/원정 대변인 2라운드 토론 → 수석 분석관 → 리스크 체커.
한 경기당 LLM 호출은 약 11회입니다.

## 구조

```
backend/
  app/
    data/       nba_api 래퍼(캐시·재시도), 부상 리포트 PDF 파서, 경기장 좌표
    analysis/   뎁스, 부상 영향, 일정 피로도, 팀 레이팅 (순수 함수)
    model/      승률 모델, 리스크 플래그
    agents/     FACTS 생성, 프롬프트, 파이프라인, grounding 검사, LLM 어댑터
    services/   예측 작업 큐, 결과 갱신, 정확도 채점
    db/         SQLite 저장소
    api/        FastAPI (REST + WebSocket)
  scripts/      predict, track, calibrate, depth_report, game_context
  tests/
```

## 시작하기

요구 사항: Python 3.11+

```bash
cd backend
python -m venv ../.venv
../.venv/Scripts/activate          # macOS/Linux: source ../.venv/bin/activate
pip install -r requirements.txt

cp ../.env.example ../.env         # ANTHROPIC_API_KEY 또는 GEMINI_API_KEY 입력
python -m pytest                   # 테스트 (LLM·네트워크 불필요)
```

### 실행

```bash
# 데이터와 모델 확인 (LLM 호출 없음)
python scripts/predict.py BOS@ORL --facts-only

# 전체 파이프라인 실행 후 DB에 저장 (경기 시작 전에만 저장됨)
python scripts/predict.py BOS@ORL

# 결과 갱신과 정확도 확인
python scripts/track.py update
python scripts/track.py accuracy

# API 서버 (http://127.0.0.1:8000/docs)
uvicorn app.api.main:app --reload
```

### 환경 변수

| 이름 | 설명 |
|---|---|
| `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` | LLM 키. 둘 다 있으면 Anthropic 우선 |
| `LLM_PROVIDER` | `anthropic` 또는 `gemini` 강제 지정 |
| `GEMINI_MAX_CONCURRENCY` | Gemini 동시 호출 수 (무료 티어는 낮게) |
| `MAX_PREDICTIONS_PER_DAY` | API의 일일 예측 실행 상한 (UTC 기준) |
| `NBA_CACHE_TTL_SECONDS`, `NBA_REQUEST_DELAY_SECONDS` | nba_api 캐시와 요청 간격 |

## API

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/games?day=` | 해당 날짜(ET) 경기 목록과 예측 가능 여부 |
| GET | `/api/depth/{team}` | 팀 뎁스 리포트 |
| POST | `/api/predictions` | 예측 작업 시작 (202) |
| GET | `/api/jobs/{id}`, WS `/ws/jobs/{id}` | 작업 상태와 진행 이벤트 |
| GET | `/api/predictions`, `/api/predictions/{id}` | 저장된 예측 |
| POST | `/api/results/update` | 최종 점수 갱신 |
| GET | `/api/accuracy` | 정확도, 베이스라인 비교, 보정 곡선 |

인증이 없으므로 로컬에서만 실행하거나 외부 노출 전에 앞단에 인증을 두세요.

## 상태와 한계

- 승률 모델의 `INJURY_EFFECT_SCALE`, `FATIGUE_POINTS_PER_UNIT`은 아직 예측 이력으로 보정되지 않은 임시 값입니다.
- 채점은 30경기 이상 쌓여야 의미가 있습니다 (그 전에는 `small_sample`로 표시).
- 프런트엔드는 아직 없습니다. `frontend/`에 추가할 예정입니다.
