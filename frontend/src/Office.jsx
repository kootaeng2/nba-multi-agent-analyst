import { useEffect, useRef, useState } from "react";
import { api, pct } from "./api.js";
import Sprite from "./Sprite.jsx";

// 에이전트 id는 백엔드 파이프라인과 같다.
const AGENTS = {
  stats: { name: "스탯 분석관", role: "레이팅", look: { style: "short", hair: "#3b2a1e", shirt: "#5b7f95" } },
  depth: { name: "뎁스 분석관", role: "로테이션", look: { style: "long", hair: "#7a4a2b", shirt: "#7d9a5a" } },
  injury: { name: "부상 분석관", role: "부상 리포트", look: { style: "spiky", hair: "#1c1c1a", shirt: "#b5564a" } },
  schedule: { name: "일정 분석관", role: "피로도", look: { style: "long", hair: "#c9a24a", shirt: "#c4963d" } },
  matchup: { name: "상성 분석관", role: "맞대결", look: { style: "cap", accent: "#4f8f86", shirt: "#6a8f8a" } },
  home_advocate: { name: "홈팀 대변인", role: "홈 변호", look: { style: "spiky", hair: "#2b1d14", shirt: "#a8603b" } },
  away_advocate: { name: "원정팀 대변인", role: "원정 변호", look: { style: "long", hair: "#59534a", shirt: "#4d6b52" } },
  chief: { name: "수석 분석관", role: "최종 결정", look: { style: "short", hair: "#c9c4b8", shirt: "#2a2a28", tie: "#d6b240" } },
  risk: { name: "리스크 체커", role: "신뢰도", look: { style: "cap", accent: "#e0842b", shirt: "#8a8a82" } },
};

const ROOMS = [
  { key: "analysis", title: "분석실", ids: ["stats", "depth", "injury", "schedule", "matchup"] },
  { key: "debate", title: "토론실", ids: ["home_advocate", "away_advocate"] },
  { key: "decision", title: "결정실", ids: ["chief", "risk"] },
];

// 한가할 때 나오는 잡담. 숫자나 승부 예측은 넣지 않는다.
const CHATTER = {
  stats: ["넷 레이팅은 거짓말을 안 해요", "오늘은 어떤 경기부터 볼까요"],
  depth: ["벤치가 두꺼운 팀이 오래 가죠", "로테이션 점검 끝났습니다"],
  injury: ["부상 리포트는 15분마다 올라와요", "Questionable이 제일 신경 쓰여요"],
  schedule: ["백투백이면 다리가 무겁죠", "이동 거리도 체력입니다"],
  matchup: ["Four Factors 보는 중이에요", "맞대결 기록은 참고만 합시다"],
  home_advocate: ["홈 팬들이 든든하죠", "홈코트 이점은 무시 못 해요"],
  away_advocate: ["원정 승리도 충분히 가능합니다", "로드 트립 정신력을 보세요"],
  chief: ["커피 한 잔 어때요?", "근거 세 가지만 정리해 주세요"],
  risk: ["표본이 작으면 확률을 줄이겠습니다", "데이터는 항상 의심부터"],
};

const ORDER = ["stats", "depth", "injury", "schedule", "matchup", "home_advocate", "away_advocate", "chief", "risk"];

function useClock(zone) {
  const fmt = () => new Date().toLocaleTimeString("en-GB", { timeZone: zone, hour12: false });
  const [t, setT] = useState(fmt);
  useEffect(() => {
    const id = setInterval(() => setT(fmt()), 1000);
    return () => clearInterval(id);
  }, [zone]);
  return t;
}

// 글자가 한 자씩 나타나는 동안 talking = true (입이 움직인다).
function useTyped(text, enabled) {
  const [n, setN] = useState(enabled ? 0 : text.length);
  useEffect(() => {
    if (!enabled) return setN(text.length);
    setN(0);
    const id = setInterval(() => setN((k) => (k >= text.length ? (clearInterval(id), k) : k + 2)), 22);
    return () => clearInterval(id);
  }, [text, enabled]);
  return { out: text.slice(0, n), talking: n < text.length };
}

function Agent({ id, state, typed, chatter }) {
  const a = AGENTS[id];
  const { status = "idle", text = "" } = state || {};
  const { out, talking } = useTyped(text, typed && status === "done");
  const idx = ORDER.indexOf(id);
  const chat = status === "idle" && chatter?.id === id ? chatter.text : "";

  let bubble = null;
  if (status === "working") bubble = <div className="bubble pop"><span className="dots">분석 중</span></div>;
  else if (status === "done") bubble = <div className="bubble pop" title={text}>{out}</div>;
  else if (chat) bubble = <div className="bubble pop chat">{chat}</div>;

  return (
    <div className={`agent ${status}${talking ? " talking" : ""}`}>
      <div className="bubble-slot">{bubble}</div>
      <div className="sprite">
        <Sprite look={a.look} delay={(idx % 5) * 0.7} />
        {status === "working" && (
          <>
            <i className="spark s1" /><i className="spark s2" /><i className="spark s3" />
          </>
        )}
      </div>
      <div className="plate">{a.name}</div>
      <div className="badge">{a.role}</div>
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

// 재생: 실제 진행처럼 순서대로 일하고 말하게 한다. [시작 ms, 끝 ms, id]
const SCRIPT = [
  ...["stats", "depth", "injury", "schedule", "matchup"].map((id, i) => [200 + i * 150, 2400 + i * 700, id]),
  [5600, 8200, "home_advocate"],
  [5800, 9400, "away_advocate"],
  [10000, 13000, "chief"],
  [13400, 16000, "risk"],
];
const VERDICT_AT = 16400;

function Verdict({ report, final, shown }) {
  const pred = shown ? report?.prediction || final : null;
  if (!pred) return <div className="verdict"><div className="v-label">최종 판정</div><div className="v-wait">판정 대기 중</div></div>;
  const trail = report?.probability_trail;
  const g = report?.game;
  return (
    <div className="verdict">
      <div className="v-label">최종 판정</div>
      <div className="v-winner" key={pred.winner}>{pred.winner}</div>
      <div className="v-sub">
        {g && `${g.away} @ ${g.home} · `}확신도 {pred.confidence_pct}%{pred.filtered ? " · 신뢰도 낮음" : ""}
      </div>
      {trail && (
        <>
          <div className="split" title={`홈 ${pct(trail.final_home_prob)}`}>
            <i style={{ width: `${trail.final_home_prob * 100}%` }} />
          </div>
          <div className="split-l"><span>원정 {g?.away}</span><span>홈 {g?.home}</span></div>
          <dl>
            <dt>모델 (코드)</dt><dd>{pct(trail.model_home_prob)}</dd>
            <dt>수석 조정</dt><dd>{trail.chief_adjustment_pp >= 0 ? "+" : ""}{trail.chief_adjustment_pp}%p</dd>
            <dt>리스크 축소</dt><dd>{pct(trail.risk_shrink)}</dd>
            <dt>홈 승률 (최종)</dt><dd className="strong">{pct(trail.final_home_prob)}</dd>
          </dl>
        </>
      )}
      {report && report.risk.flags.length > 0 && (
        <ul>{report.risk.flags.map((f, i) => <li key={i}>{f.detail}</li>)}</ul>
      )}
    </div>
  );
}

const STATUS_KO = { hit: "적중", miss: "빗나감", pending: "대기", rescheduled: "일정 변경" };

export default function Office({ job, version, onOpen }) {
  const [saved, setSaved] = useState([]);
  const [sel, setSel] = useState("live"); // "live" 또는 저장된 예측 id
  const [replay, setReplay] = useState(null);
  const [play, setPlay] = useState(null); // 재생 중: { states: {id: status}, verdict: bool }
  const [chatter, setChatter] = useState(null);
  const timers = useRef([]);
  const et = useClock("America/New_York");
  const kst = useClock("Asia/Seoul");

  const stopPlay = () => {
    timers.current.forEach(clearTimeout);
    timers.current = [];
    setPlay(null);
  };
  useEffect(() => stopPlay, []);

  useEffect(() => {
    api.predictions(50).then((r) => setSaved(r.predictions)).catch(() => {});
  }, [version]);

  // 새 작업이 시작되면 실시간 화면으로, 작업이 없으면 가장 최근 예측을 보여준다.
  useEffect(() => {
    if (job) {
      stopPlay();
      setSel("live");
    }
  }, [job?.key]);
  useEffect(() => {
    if (!job && sel === "live" && saved.length) setSel(saved[0].id);
  }, [saved, job]);

  useEffect(() => {
    stopPlay();
    if (sel === "live") return setReplay(null);
    api.prediction(sel).then(setReplay).catch(() => setReplay(null));
  }, [sel]);

  const live = sel === "live" && job;
  const base = live ? job.agents : replay ? agentsFromReport(replay.report) : {};
  const agents = play
    ? Object.fromEntries(ORDER.map((id) => [id, play.states[id] === "done" ? base[id] : { status: play.states[id] || "idle", text: "" }]))
    : base;
  const report = live ? job.report : replay?.report;
  const verdictShown = live ? !!(job.final || job.report) : play ? play.verdict : !!replay;
  const typed = !!live || !!play;
  const title = live ? job.key : replay ? `${replay.away}@${replay.home} ${replay.date_et}` : "";
  const phase = live ? job.error || job.phase : play ? "재생 중" : replay ? "저장된 예측" : "";
  const anyWorking = Object.values(agents).some((s) => s?.status === "working");

  // 한가할 때만 가끔 한 명이 잡담을 한다.
  useEffect(() => {
    if (anyWorking) return setChatter(null);
    let t1, t2;
    const loop = () => {
      t1 = setTimeout(() => {
        const idle = ORDER.filter((id) => (agents[id]?.status || "idle") === "idle");
        const pool = idle.length ? idle : ORDER;
        const id = pool[Math.floor(Math.random() * pool.length)];
        const lines = CHATTER[id];
        setChatter({ id, text: lines[Math.floor(Math.random() * lines.length)] });
        t2 = setTimeout(() => setChatter(null), 3600);
        loop();
      }, 5000 + Math.random() * 5000);
    };
    loop();
    return () => (clearTimeout(t1), clearTimeout(t2));
  }, [anyWorking, sel]);

  const startPlay = () => {
    stopPlay();
    setPlay({ states: {}, verdict: false });
    const set = (id, s) => setPlay((p) => p && { ...p, states: { ...p.states, [id]: s } });
    for (const [from, to, id] of SCRIPT) {
      timers.current.push(setTimeout(() => set(id, "working"), from), setTimeout(() => set(id, "done"), to));
    }
    timers.current.push(setTimeout(() => setPlay((p) => p && { ...p, verdict: true }), VERDICT_AT));
    timers.current.push(setTimeout(() => setPlay(null), VERDICT_AT + 800));
  };

  const phaseKey = live ? job.phase : "";
  const roomBusy = (room) => room.ids.some((id) => agents[id]?.status === "working");

  const tape = saved
    .slice(0, 12)
    .map((p) => `${p.away}@${p.home}  ${p.winner} 예측  ${p.home_score != null ? `${p.away_score}-${p.home_score}  ` : ""}${STATUS_KO[p.status]}`);

  return (
    <section className="floor-root">
      <div className="hud">
        <div className="hud-title">
          <span className={`live-dot${anyWorking || live ? " on" : ""}`} /> NBA ANALYST FLOOR
        </div>
        <div className="hud-mid">
          <label>
            보기
            <select value={sel} onChange={(e) => setSel(e.target.value === "live" ? "live" : Number(e.target.value))}>
              {job && <option value="live">실시간 · {job.key}</option>}
              {saved.map((p) => (
                <option key={p.id} value={p.id}>{p.date_et} {p.away}@{p.home}</option>
              ))}
            </select>
          </label>
          <strong>{title}</strong>
          <span className={live && job.error ? "error" : "phase"}>{phase}</span>
          {replay && !live && (
            <>
              <button onClick={startPlay} disabled={!!play}>재생</button>
              <button className="link" onClick={() => onOpen(replay.id)}>상세 보기</button>
            </>
          )}
        </div>
        <div className="clocks">
          <div><span>ET</span>{et}</div>
          <div><span>KST</span>{kst}</div>
        </div>
      </div>

      {!live && !replay && <p className="muted">저장된 예측이 없습니다. 경기 탭에서 예측을 실행하면 여기서 진행 과정을 볼 수 있습니다.</p>}

      <div className="office" data-phase={phaseKey}>
        <div className="rooms">
          {ROOMS.map((room) => (
            <div className={`room ${room.key}`} key={room.key}>
              <div className="room-title">
                {room.title}
                <span className={`eq${roomBusy(room) ? " on" : ""}`}><b /><b /><b /><b /></span>
              </div>
              {room.key === "decision" && <Window />}
              {room.key === "debate" && <Table />}
              <div className="desks" style={{ gridTemplateColumns: `repeat(${room.ids.length}, 1fr)` }}>
                {room.ids.map((id) => (
                  <Agent key={id} id={id} state={agents[id]} typed={typed} chatter={chatter} />
                ))}
              </div>
            </div>
          ))}
        </div>
        <Verdict report={report} final={live ? job.final : null} shown={verdictShown} />
      </div>

      {tape.length > 0 && (
        <div className="tape" aria-label="최근 예측 결과">
          <div className="tape-track">
            {[0, 1].map((k) => (
              <span key={k}>{tape.map((t, i) => <em key={i}>{t}</em>)}</span>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

// 소품: 결정실 창문(스카이라인), 토론실 탁자와 커피.
function Window() {
  return (
    <svg className="window" viewBox="0 0 24 16" width="96" height="64" shapeRendering="crispEdges" aria-hidden="true">
      <rect width="24" height="16" fill="#8fc2d9" />
      <rect x="17" y="2" width="3" height="3" fill="#f2dc7a" />
      <rect x="1" y="7" width="4" height="9" fill="#44505a" />
      <rect x="6" y="4" width="5" height="12" fill="#39444d" />
      <rect x="12" y="8" width="4" height="8" fill="#4d5a64" />
      <rect x="17" y="6" width="6" height="10" fill="#39444d" />
      <path d="M12 0v16M0 8h24" stroke="#5a4630" strokeWidth="1" />
      <rect width="24" height="16" fill="none" stroke="#5a4630" strokeWidth="1.5" />
    </svg>
  );
}

function Table() {
  return (
    <div className="table" aria-hidden="true">
      <i className="mug m1"><u /><u /></i>
      <i className="mug m2"><u /><u /></i>
    </div>
  );
}
