<div align="center">

# NBA Multi-Agent Analyst

**숫자는 코드가 계산하고, LLM은 해석만 한다.**

NBA 경기의 홈팀 승리 확률을 모델로 계산하고, 5명의 분석관과 토론하는 에이전트 팀이 그 근거를 해석하는 분석 백엔드

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Claude](https://img.shields.io/badge/LLM-Claude%20%7C%20Gemini-D97757)
![Tests](https://img.shields.io/badge/tests-126%20passing-2EA44F)

</div>

> 이 프로젝트는 공개 통계에 기반한 분석·예측 정보를 제공하며 배팅 권유가 아닙니다.
> 부상·라인업 정보는 경기 직전까지 바뀔 수 있습니다.

---

## 작동 방식

```mermaid
flowchart LR
    A[nba_api<br/>공식 부상 리포트 PDF] --> B[FACTS<br/>코드가 계산한 숫자]
    B --> C[승률 모델<br/>model_home_prob]
    B --> D[분석관 5명<br/>병렬]
    D --> E[대변인 토론<br/>2라운드]
    E --> F[수석 분석관<br/>±5%p 조정]
    C --> F
    F --> G[리스크 체커<br/>확률 축소]
    G --> H[(SQLite<br/>예측 이력)]
    H --> I[정확도 채점]
```

확률은 세 단계를 거치며, 단계마다 DB에 저장됩니다. 그래서 에이전트가 정확도에 실제로 기여했는지 나중에 측정할 수 있습니다.

| 단계 | 담당 | 하는 일 |
|:---|:---|:---|
| `model_home_prob` | 코드 | 레이팅, 부상, 홈코트, 피로도로 계산한 기준 승률 |
| `chief_home_prob` | 수석 분석관 | 모델이 놓친 근거가 있을 때만 **±5%p** 안에서 조정 (코드가 범위를 강제) |
| `final_home_prob` | 리스크 체커 | 데이터 결함 플래그만큼 0.5 쪽으로 축소 (수치는 코드가 계산) |

### 승률 모델

```
P(홈 승) = Φ( 예상 마진 / 13.8 )
예상 마진 = (홈 − 원정 넷 레이팅) × 페이스/100  +  부상 영향  +  홈코트 1.7점  +  피로도 차이
```

예상 득점은 승률과 별개로 코드가 계산해 화면에 보여주는 참고 값입니다: `총점 = 페이스/100 × (홈 공격 + 원정 수비 + 원정 공격 + 홈 수비) / 2`, 팀별 점수는 총점과 예상 마진으로 나눕니다. 부상은 반영하지 않으며 아직 채점하지 않고, 배당·기준선과 비교하지 않습니다.

### 신뢰성 장치

- **grounding 검사**: 에이전트가 쓴 숫자가 FACTS에 없으면 1회 재시도하고, 끝내 남은 항목은 리포트에 기록
- **tip-off 검증**: 경기 시작 이후에 만들어진 입력이나 리포트는 저장 거부
- **중복 제거**: 같은 경기는 마지막 예측만 채점, 일정이 바뀐 경기는 채점 제외
- **데이터 폴백**: nba_api 호출 실패 시 재시도, 이후 오래된 캐시를 쓰되 `failures`에 기록

---

## 에이전트 팀

| 역할 | 보는 데이터 |
|:---|:---|
| 스탯 분석관 | 오펜시브/디펜시브/넷 레이팅, 페이스, 최근 폼 |
| 뎁스 분석관 | 로테이션 7인, 벤치 격차, 결장 시뮬레이션, 포지션 커버리지 |
| 부상 분석관 | 공식 부상 리포트, 로테이션 영향, expected/worst 레이팅 변화 |
| 일정 분석관 | 백투백, 4일 3경기, 이동 거리, 시차, 피로도 |
| 상성 분석관 | 맞대결 기록, Four Factors, 예상 페이스 |
| 홈/원정 대변인 | 각 팀의 승리 논거를 2라운드 동안 상대 주장에 반박 |
| 수석 분석관 | 보고서와 토론을 종합해 승자와 조정치 결정 |
| 리스크 체커 | 코드가 찾은 리스크 플래그로 신뢰도 설명 |

한 경기당 LLM 호출은 약 11회입니다.

---

## 빠른 시작

요구 사항: Python 3.11 이상 (3.13에서 개발)

```bash
cd backend
python -m venv ../.venv
../.venv/Scripts/activate          # macOS/Linux: source ../.venv/bin/activate
pip install -r requirements.txt

cp ../.env.example ../.env         # ANTHROPIC_API_KEY 또는 GEMINI_API_KEY 입력
python -m pytest                   # LLM·네트워크 없이 통과
```

### 예측 실행

```bash
# 데이터와 모델만 확인 (LLM 호출 없음)
python scripts/predict.py BOS@ORL --facts-only

# 전체 파이프라인 실행 후 DB에 저장 (경기 시작 전에만 저장됨)
python scripts/predict.py BOS@ORL

# 하루 한 번: DB 백업 -> 결과 갱신 -> 오늘 경기 전부 예측 (daily.bat도 동일)
python scripts/daily.py

# 결과 갱신과 정확도 확인
python scripts/track.py update
python scripts/track.py accuracy
```

### 웹 화면

Windows에서는 루트의 `start.bat`을 더블클릭하면 백엔드·프런트엔드가 각각 새 창에서 뜨고 브라우저가 열립니다. 종료는 두 창을 닫으면 됩니다. 수동 실행:

```bash
# 터미널 1: API 서버 (http://127.0.0.1:8000/docs)
cd backend && uvicorn app.api.main:app --reload

# 터미널 2: 프런트엔드 (http://localhost:5173)
cd frontend && npm install && npm run dev
```

개발 서버가 `/api`, `/ws`를 백엔드(8000)로 프록시합니다. 포트 5173은 백엔드 CORS 허용 목록과 맞춰져 있어 바꾸면 WebSocket이 막힙니다.

<details>
<summary><b>엔드포인트 목록</b></summary>

| 메서드 | 경로 | 설명 |
|:---|:---|:---|
| `GET` | `/api/games?day=` | 해당 날짜(ET) 경기와 예측 가능 여부 |
| `GET` | `/api/depth/{team}` | 팀 뎁스 리포트 |
| `POST` | `/api/predictions` | 예측 작업 시작 (202) |
| `GET` | `/api/jobs/{id}` | 작업 상태 |
| `WS` | `/ws/jobs/{id}` | 에이전트 진행 이벤트 스트림 |
| `GET` | `/api/predictions`, `/api/predictions/{id}` | 저장된 예측과 전체 리포트 |
| `POST` | `/api/predictions/{id}/ask` | 저장된 예측에 대한 질문 (예측당 5회, 답변 숫자 grounding 검사) |
| `POST` | `/api/results/update` | 최종 점수 갱신 |
| `GET` | `/api/accuracy` | 정확도, 베이스라인 비교, 보정 곡선 |

인증이 없으므로 로컬에서만 실행하거나, 외부에 노출하기 전에 앞단에 인증을 두세요.

</details>

<details>
<summary><b>환경 변수</b></summary>

| 이름 | 설명 |
|:---|:---|
| `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` | LLM 키. 둘 다 있으면 Anthropic 우선 |
| `LLM_PROVIDER` | `anthropic` 또는 `gemini` 강제 지정 |
| `GEMINI_MODEL_STRONG` | 수석 분석관 호출 전용 Gemini 모델 (비우면 `GEMINI_MODEL` 사용) |
| `GEMINI_MAX_CONCURRENCY` | Gemini 동시 호출 수 (무료 티어는 낮게) |
| `MAX_PREDICTIONS_PER_DAY` | API의 일일 예측 실행 상한 (UTC 기준) |
| `NBA_CACHE_TTL_SECONDS` | nba_api 캐시 유효 시간 (기본 6시간) |
| `NBA_REQUEST_DELAY_SECONDS` | nba_api 요청 간격 |

</details>

---

## 프로젝트 구조

```
backend/
├─ app/
│  ├─ data/       nba_api 래퍼(캐시·재시도), 부상 리포트 PDF 파서, 경기장 좌표
│  ├─ analysis/   뎁스, 부상 영향, 일정 피로도, 팀 레이팅 (순수 함수)
│  ├─ model/      승률 모델, 리스크 플래그
│  ├─ agents/     FACTS 생성, 프롬프트, 파이프라인, grounding, LLM 어댑터
│  ├─ services/   예측 작업 큐, 결과 갱신, 정확도 채점
│  ├─ db/         SQLite 저장소
│  └─ api/        FastAPI (REST + WebSocket)
├─ scripts/       predict · track · calibrate · depth_report · game_context
└─ tests/
frontend/         Vite + React (경기, 픽셀 사무실, 예측 이력, 상세, 정확도 화면)
```

## 현황과 한계

- [x] 데이터 수집, 뎁스·부상·일정 분석, 승률 모델
- [x] 멀티 에이전트 파이프라인과 grounding 검사
- [x] REST/WebSocket API, 예측 이력 저장, 정확도 채점
- [x] 프런트엔드 (경기 목록·예측 실행, 픽셀 사무실 실시간 뷰, 이력, 상세, 정확도, 질문칸, 라이트/다크 테마)
- [ ] 예측 이력 기반 모델 보정

`INJURY_EFFECT_SCALE`과 `FATIGUE_POINTS_PER_UNIT`은 아직 예측 이력으로 보정되지 않은 임시 값입니다.
채점은 30경기 이상 쌓여야 의미가 있어서, 그 전에는 `small_sample`로 표시됩니다.
