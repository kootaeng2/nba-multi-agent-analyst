import { useEffect, useState } from "react";
import { api, pct } from "./api.js";

// 에이전트 id는 백엔드 파이프라인과 같다. hair/shirt는 캐릭터 구분용 색.
const AGENTS = {
  stats: { name: "스탯 분석관", hair: "#3b2a1e", shirt: "#5b7f95" },
  depth: { name: "뎁스 분석관", hair: "#6b4a2b", shirt: "#7d9a5a" },
  injury: { name: "부상 분석관", hair: "#1c1c1a", shirt: "#b5564a" },
  schedule: { name: "일정 분석관", hair: "#8a6a2d", shirt: "#c4963d" },
  matchup: { name: "상성 분석관", hair: "#4a3a33", shirt: "#6a8f8a" },
  home_advocate: { name: "홈팀 대변인", hair: "#2b1d14", shirt: "#a8603b" },
  away_advocate: { name: "원정팀 대변인", hair: "#59534a", shirt: "#4d6b52" },
  chief: { name: "수석 분석관", hair: "#c9c4b8", shirt: "#2a2a28" },
  risk: { name: "리스크 체커", hair: "#3a3a36", shirt: "#8a8a82" },
};

const ROOMS = [
  { title: "분석실", ids: ["stats", "depth", "injury", "schedule", "matchup"] },
  { title: "토론실", ids: ["home_advocate", "away_advocate"] },
  { title: "결정실", ids: ["chief", "risk"] },
];

// 책상에 앉은 인물 (10x11 픽셀). 글자 하나가 한 칸.
const SPRITE = [
  "...HHHH...",
  "..HHHHHH..",
  "..HSSSSH..",
  "..SKSSKS..",
  "..SSSSSS..",
  "...SSSS...",
  ".CCCCCCCC.",
  "CCCCCCCCCC",
  "CCCCGGCCCC",
  "WWWWWWWWWW",
  "XXXXXXXXXX",
];

function Sprite({ hair, shirt }) {
  const pal = { H: hair, S: "#e8c39e", K: "#1c1c1a", C: shirt, G: "#7fd49a", W: "#8a6a45", X: "#6b5236" };
  return (
    <svg viewBox="0 0 10 11" width="60" height="66" shapeRendering="crispEdges" aria-hidden="true">
      {SPRITE.flatMap((row, y) =>
        [...row].map((c, x) => <rect key={`${x}-${y}`} x={x} y={y} width="1" height="1" fill={pal[c]} />),
      )}
    </svg>
  );
}

function Agent({ id, state }) {
  const a = AGENTS[id];
  const { status = "idle", text = "" } = state || {};
  return (
    <div className={`agent ${status}`}>
      <div className="bubble" title={text}>
        {status === "working" ? <span className="dots">분석 중</span> : text}
      </div>
      <div className="sprite">
        <Sprite hair={a.hair} shirt={a.shirt} />
      </div>
      <div className="plate">{a.name}</div>
    </div>
  );
}

// 저장된 리포트에서 각 에이전트의 마지막 발언을 꺼낸다.
function agentsFromReport(r) {
  const out = {};
  for (const [k, a] of Object.entries(r.analysts)) out[k] = { status: "done", text: a.summary };
  const last = r.debate[r.debate.length - 1];
  out.home_advocate = { status: "done", text: last.home.argument };
  out.away_advocate = { status: "done", text: last.away.argument };
  out.chief = { status: "done", text: r.chief.summary };
  out.risk = { status: "done", text: r.risk.assessment.assessment };
  return out;
}

function Verdict({ report, final, home, away }) {
  const pred = report?.prediction || final;
  if (!pred) return <div className="verdict"><div className="v-label">최종 판정</div><div className="v-wait">대기 중</div></div>;
  const trail = report?.probability_trail;
  return (
    <div className="verdict">
      <div className="v-label">최종 판정</div>
      <div className="v-winner">{pred.winner}</div>
      <div className="v-sub">
        {home && `${away} @ ${home} · `}확신도 {pred.confidence_pct}%{pred.filtered ? " · 신뢰도 낮음" : ""}
      </div>
      {trail && (
        <dl>
          <dt>모델 (코드)</dt><dd>{pct(trail.model_home_prob)}</dd>
          <dt>수석 조정</dt><dd>{trail.chief_adjustment_pp >= 0 ? "+" : ""}{trail.chief_adjustment_pp}%p</dd>
          <dt>리스크 축소</dt><dd>{pct(trail.risk_shrink)}</dd>
          <dt>홈 승률 (최종)</dt><dd className="strong">{pct(trail.final_home_prob)}</dd>
        </dl>
      )}
      {report && report.risk.flags.length > 0 && (
        <ul>
          {report.risk.flags.map((f, i) => (
            <li key={i}>{f.detail}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function Office({ job, version, onOpen }) {
  const [saved, setSaved] = useState([]);
  const [sel, setSel] = useState("live"); // "live" 또는 저장된 예측 id
  const [replay, setReplay] = useState(null);

  useEffect(() => {
    api.predictions(50).then((r) => setSaved(r.predictions)).catch(() => {});
  }, [version]);

  // 새 작업이 시작되면 실시간 화면으로, 작업이 없으면 가장 최근 예측을 보여준다.
  useEffect(() => {
    if (job) setSel("live");
  }, [job?.key]);
  useEffect(() => {
    if (!job && sel === "live" && saved.length) setSel(saved[0].id);
  }, [saved, job]);

  useEffect(() => {
    if (sel === "live") return setReplay(null);
    api.prediction(sel).then(setReplay).catch(() => setReplay(null));
  }, [sel]);

  const live = sel === "live" && job;
  const agents = live ? job.agents : replay ? agentsFromReport(replay.report) : {};
  const report = live ? job.report : replay?.report;
  const g = report?.game;
  const title = live ? job.key : replay ? `${replay.away}@${replay.home} ${replay.date_et}` : "";
  const phase = live ? job.error || job.phase : replay ? "저장된 예측" : "";

  return (
    <section className="office-wrap">
      <div className="bar">
        <label>
          보기
          <select value={sel} onChange={(e) => setSel(e.target.value === "live" ? "live" : Number(e.target.value))}>
            {job && <option value="live">실시간 · {job.key}</option>}
            {saved.map((p) => (
              <option key={p.id} value={p.id}>
                {p.date_et} {p.away}@{p.home}
              </option>
            ))}
          </select>
        </label>
        <strong>{title}</strong>
        <span className={live && job.error ? "error" : "muted"}>{phase}</span>
        {replay && (
          <button className="link" onClick={() => onOpen(replay.id)}>
            상세 보기
          </button>
        )}
      </div>

      {!live && !replay && <p className="muted">저장된 예측이 없습니다. 경기 탭에서 예측을 실행하면 여기서 진행 과정을 볼 수 있습니다.</p>}

      <div className="office">
        <div className="rooms">
          {ROOMS.map((room) => (
            <div className="room" key={room.title}>
              <div className="room-title">{room.title}</div>
              <div className="desks" style={{ gridTemplateColumns: `repeat(${room.ids.length}, 1fr)` }}>
                {room.ids.map((id) => (
                  <Agent key={id} id={id} state={agents[id]} />
                ))}
              </div>
            </div>
          ))}
        </div>
        <Verdict report={report} final={live ? job.final : null} home={g?.home} away={g?.away} />
      </div>
    </section>
  );
}
