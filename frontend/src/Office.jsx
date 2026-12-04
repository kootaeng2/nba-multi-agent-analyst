import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, pct } from "./api.js";
import Ask from "./Ask.jsx";
import Sprite from "./Sprite.jsx";
import DebateRoom from "./DebateRoom.jsx";
import { useTyped } from "./useTyped.js";

// 사무실 한 층을 1500x600 좌표로 그리고, 화면 크기에 맞춰 통째로 확대/축소한다.
// 가운데 1000폭의 농구 코트가 분석실이고, 양옆에 토론실·휴게실(왼쪽)과 결정실(오른쪽)이 룸으로 붙는다.
const W = 1500;
const H = 600;
const CX = 250; // 코트가 시작하는 x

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
const ORDER = Object.keys(AGENTS);

// 자리(서 있는 캐릭터의 왼쪽 위 좌표). 분석관 5명은 코트 위 책상, 대변인 둘은 토론실 탁자 양옆, 수석과 리스크는 결정실.
const HOME = {
  stats: { x: CX + 155, y: 110 }, depth: { x: CX + 315, y: 110 }, injury: { x: CX + 475, y: 110 },
  schedule: { x: CX + 635, y: 110 }, matchup: { x: CX + 795, y: 110 },
  home_advocate: { x: 30, y: 150 }, away_advocate: { x: 170, y: 150 },
  chief: { x: 1330, y: 180 }, risk: { x: 1330, y: 360 },
};
const DESKS = ["stats", "depth", "injury", "schedule", "matchup", "chief", "risk"];

// 한가할 때 들르는 곳과 거기서 하는 말. 숫자나 승부 예측은 넣지 않는다.
const SPOTS = [
  { x: 30, y: 465, lines: ["커피 한 잔 어때요?", "에스프레소 한 잔 더"] },
  { x: 110, y: 465, lines: ["물 한 잔 하고 올게요", "머리 좀 식히고 올게요"] },
  { x: CX + 860, y: 150, lines: ["창밖 구경 중이에요", "오늘도 경기 많네요"] },
  { x: CX + 920, y: 290, lines: ["화분에 물 줄 시간이네요"] },
  { x: CX + 410, y: 440, lines: ["잠깐 스트레칭", "걸으면서 생각 정리 중"] },
];
const VISIT = ["뭐 보고 계세요?", "그 지표 저도 볼게요", "점심 뭐 드실래요?", "오늘 경기 어때요?"];
const pick = (a) => a[Math.floor(Math.random() * a.length)];

function pickSpot(id) {
  if (Math.random() < 0.4) {
    const other = pick(ORDER.filter((k) => k !== id));
    const h = HOME[other];
    return { x: h.x + (Math.random() < 0.5 ? 60 : -60), y: h.y + 20, line: pick(VISIT) };
  }
  const s = pick(SPOTS);
  return { x: s.x, y: s.y, line: pick(s.lines) };
}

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
// 한 명의 캐릭터. 일하는 중이면 책상에 앉고, 한가하면 돌아다닌다.
function Agent({ id, status, text, settled, typed, pinned, onPin }) {
  const a = AGENTS[id];
  const home = HOME[id];
  const [p, setP] = useState({ x: home.x, y: home.y, face: 1, walking: false, dur: 0, line: "" });
  const posRef = useRef({ x: home.x, y: home.y });
  const timers = useRef([]);
  const atDesk = status === "working" || (status === "done" && !settled);

  const clear = () => {
    timers.current.forEach(clearTimeout);
    timers.current = [];
  };
  const later = (fn, ms) => timers.current.push(setTimeout(fn, ms));
  const walk = (to, speed, then) => {
    const from = posRef.current;
    const dist = Math.hypot(to.x - from.x, to.y - from.y);
    if (dist < 4) return then && then();
    const dur = dist / speed;
    posRef.current = { x: to.x, y: to.y };
    setP((q) => ({ ...q, x: to.x, y: to.y, face: to.x < from.x ? -1 : 1, walking: true, dur, line: "" }));
    later(() => {
      setP((q) => ({ ...q, walking: false }));
      then && then();
    }, dur * 1000);
  };

  useEffect(() => {
    clear();
    if (atDesk) {
      walk(home, 170);
      return clear;
    }
    const visit = () => {
      const s = pickSpot(id);
      walk(s, 70, () => {
        setP((q) => ({ ...q, line: s.line }));
        later(() => {
          setP((q) => ({ ...q, line: "" }));
          walk(home, 70, () => later(visit, 2000 + Math.random() * 5000));
        }, 3600 + Math.random() * 2000);
      });
    };
    later(visit, 800 + Math.random() * 4000);
    return clear;
  }, [atDesk]);

  const seated = atDesk && !p.walking;
  const { out, talking } = useTyped(text || "", typed && seated && status === "done");

  let bubble = null;
  if (status === "working" && seated) bubble = <div className="bubble pop"><span className="dots">분석 중</span></div>;
  else if (status === "done" && seated) bubble = <div className="bubble pop" title={text}>{seated && typed ? out : text}</div>;
  else if (p.line) bubble = <div className="bubble pop chat">{p.line}</div>;

  const cls = ["agent", status, p.walking ? "walking" : "", seated ? "seated" : "", pinned ? "picked" : "", talking ? "talking" : "", status === "done" ? "clickable" : ""].join(" ");
  return (
    <div className={cls}
         style={{ left: p.x, top: p.y, transition: p.walking ? `left ${p.dur}s linear, top ${p.dur}s linear` : "none" }}>
      <div className="body" style={{ "--face": p.face }} onClick={() => status === "done" && onPin(id)}>
        <Sprite look={a.look} delay={(ORDER.indexOf(id) % 5) * 0.7} />
        {status === "working" && seated && <><i className="spark s1" /><i className="spark s2" /><i className="spark s3" /></>}
      </div>
      <div className="say">{bubble}</div>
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

// 재생: 실제 진행처럼 순서대로 일하고 말하게 한다. [시작 ms, 끝 ms, id]
const SCRIPT = [
  ...["stats", "depth", "injury", "schedule", "matchup"].map((id, i) => [200 + i * 150, 3600 + i * 700, id]),
  [7000, 9600, "home_advocate"],
  [7200, 10800, "away_advocate"],
  [11400, 14400, "chief"],
  [14800, 17400, "risk"],
];
const VERDICT_AT = 17800;

function Verdict({ report, final, shown }) {
  const pred = shown ? report?.prediction || final : null;
  if (!pred) return <div className="verdict"><div className="v-label">최종 판정</div><div className="v-wait">판정 대기 중</div></div>;
  const trail = report?.probability_trail;
  const g = report?.game;
  const m = report?.model;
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
            <dt>홈 승률</dt><dd className="strong">{pct(trail.final_home_prob)}</dd>
            {m?.expected_total != null && (
              <>
                <dt>예상 스코어</dt><dd>{g.away} {m.expected_away_pts} - {m.expected_home_pts} {g.home}</dd>
                <dt>예상 총점</dt><dd>{m.expected_total}</dd>
              </>
            )}
          </dl>
        </>
      )}
      {report && report.risk.flags.length > 0 && (
        <ul>{report.risk.flags.map((f, i) => <li key={i}>{f.detail}</li>)}</ul>
      )}
    </div>
  );
}

// 캐릭터를 눌렀을 때 그 발언 전문을 보여 주는 패널. 뎁스/부상 분석관은 두 팀 표를 덧붙인다.
const OUT = new Set(["Out", "Doubtful"]);

function Teams({ report, render }) {
  const g = report?.game;
  const teams = report?.facts?.teams;
  if (!g || !teams) return null;
  return [g.away, g.home].map((t) => (
    <div className="nt" key={t}>
      <div className="nt-h">{t}{t === g.home ? " (홈)" : " (원정)"}</div>
      {render(teams[t])}
    </div>
  ));
}

function Lineup({ team }) {
  const rot = team.depth.rotation;
  const out = new Set(team.injuries.listed.filter((p) => OUT.has(p.status)).map((p) => p.player));
  const starters = rot.filter((r) => r.role === "starter");
  const left = starters.filter((r) => !out.has(r.name));
  return (
    <>
      <ul className="plist">
        {starters.map((r) => (
          <li key={r.name} className={out.has(r.name) ? "gone" : ""}>
            <span>{r.name}</span><span>{r.mpg}분 · {r.rating}</span>
          </li>
        ))}
      </ul>
      {left.length < starters.length && (
        <p className="muted small">Out·Doubtful 제외 시 {left.length}명 — 빈 자리 {starters.length - left.length}</p>
      )}
    </>
  );
}

function Injuries({ team }) {
  const list = team.injuries.listed;
  if (!list.length) return <p className="muted small">등재된 선수 없음</p>;
  return (
    <ul className="plist">
      {list.map((p) => (
        <li key={p.player} title={p.reason}>
          <span>{p.player}{p.in_rotation ? " ·로테이션" : ""}</span>
          <span className={OUT.has(p.status) ? "bad" : "muted"}>{p.status}</span>
        </li>
      ))}
    </ul>
  );
}

function Note({ id, text, report }) {
  const a = id && AGENTS[id];
  return (
    <div className="note">
      <div className="v-label">{a ? `${a.name} · ${a.role}` : "분석 풀이"}</div>
      {a ? <p>{text}</p> : <p className="muted">작업이 끝난 캐릭터를 누르면 분석 내용이 여기에 표시됩니다.</p>}
      {id === "depth" && (
        <>
          <div className="v-label gap">시즌 기준 주전 (공식 선발 아님) · 출전분 · 레이팅</div>
          <Teams report={report} render={(t) => <Lineup team={t} />} />
        </>
      )}
      {id === "injury" && (
        <>
          <div className="v-label gap">부상자 명단 ({report?.facts?.data_as_of?.injury_report_et || "시각 미상"})</div>
          <Teams report={report} render={(t) => <Injuries team={t} />} />
        </>
      )}
    </div>
  );
}

const STATUS_KO = { hit: "적중", miss: "빗나감", pending: "대기", rescheduled: "일정 변경" };

// 고정 크기(W x H) 장면을 담긴 영역에 맞춰 비율을 유지한 채 확대/축소한다.
function Stage({ children, overlay }) {
  const ref = useRef(null);
  const [s, setS] = useState({ k: 1, x: 0 });
  useEffect(() => {
    const el = ref.current;
    const fit = () => {
      const k = Math.min(el.clientWidth / W, el.clientHeight / H);
      setS({ k, x: (el.clientWidth - W * k) / 2 });
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return (
    <div className="stage" ref={ref}>
      <div className="world" style={{ transform: `scale(${s.k})`, left: s.x }}>{children}</div>
      {overlay}
    </div>
  );
}

export default function Office({ job, version, onOpen }) {
  const [saved, setSaved] = useState([]);
  const [sel, setSel] = useState("live"); // "live" 또는 저장된 예측 id
  const [replay, setReplay] = useState(null);
  const [play, setPlay] = useState(null); // 재생 중: { states: {id: status}, verdict: bool }
  const [pinned, setPinned] = useState(null);
  const [debateOpen, setDebateOpen] = useState(false);
  const [pipWin, setPipWin] = useState(null); // 토론 장면을 띄운 PiP 창

  useEffect(() => () => pipWin?.close(), [pipWin]); // 화면을 떠나면 PiP 창도 닫는다

  // 토론 장면: 지원하는 브라우저(Chrome/Edge)에서는 항상 위에 뜨는 PiP 창, 아니면 화면 위 모달.
  const openDebate = async () => {
    if (pipWin || !("documentPictureInPicture" in window)) return setDebateOpen(true);
    try {
      const w = await documentPictureInPicture.requestWindow({ width: 1000, height: 720 });
      w.document.documentElement.dataset.theme = document.documentElement.dataset.theme;
      for (const sheet of document.styleSheets) {
        const el = w.document.createElement("style");
        try {
          el.textContent = [...sheet.cssRules].map((r) => r.cssText).join("");
        } catch {
          continue; // 읽을 수 없는 외부 스타일시트는 건너뛴다
        }
        w.document.head.appendChild(el);
      }
      w.addEventListener("pagehide", () => setPipWin(null));
      setPipWin(w);
    } catch {
      setDebateOpen(true);
    }
  };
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
    setPinned(null);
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
  // 작업이 끝났거나 저장된 예측을 보는 중이면 자리를 떠나 돌아다닌다. 발언은 캐릭터를 눌러 본다.
  const settled = live ? !!job.report : !play;
  const typed = !!live || !!play;
  const m = report?.model;
  // 판정이 나오면 벽의 간판이 모델 예상 스코어보드로 바뀐다. 이전 예측에는 값이 없어 그대로 둔다.
  const board = m?.expected_total != null && report.game
    ? `${report.game.away} ${m.expected_away_pts}  :  ${m.expected_home_pts} ${report.game.home}  · 예상 총점 ${m.expected_total}`
    : null;
  const predId = live ? job.predictionId : replay?.id;
  const title = live ? job.key : replay ? `${replay.away}@${replay.home} ${replay.date_et}` : "";
  const phase = live ? job.error || job.phase : play ? "재생 중" : replay ? "저장된 예측" : "";
  const busy = Object.values(agents).some((s) => s?.status === "working");

  const startPlay = () => {
    stopPlay();
    setPinned(null);
    setPlay({ states: {}, verdict: false });
    const set = (id, s) => setPlay((p) => p && { ...p, states: { ...p.states, [id]: s } });
    for (const [from, to, id] of SCRIPT) {
      timers.current.push(setTimeout(() => set(id, "working"), from), setTimeout(() => set(id, "done"), to));
    }
    timers.current.push(setTimeout(() => setPlay((p) => p && { ...p, verdict: true }), VERDICT_AT));
    timers.current.push(setTimeout(() => setPlay(null), VERDICT_AT + 1500));
  };

  const tape = saved
    .filter((p) => p.status !== "pending")
    .slice(0, 12)
    .map((p) => `${p.away}@${p.home}  ${p.winner} 예측  ${p.home_score != null ? `${p.away_score}-${p.home_score}  ` : ""}${STATUS_KO[p.status]}`);

  return (
    <section className="floor-root">
      <div className="hud">
        <div className="hud-title">
          <span className={`live-dot${busy ? " on" : ""}`} /> NBA ANALYST FLOOR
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
      </div>

      <div className="office">
        <div className="main-col">
        <Stage overlay={<div className="clocks"><div><span>ET</span>{et}</div><div><span>KST</span>{kst}</div></div>}>
          <Scenery agents={agents} board={verdictShown ? board : null} onDebate={report?.debate && verdictShown ? openDebate : null} />
          {ORDER.map((id) => (
            <Agent key={id} id={id} status={agents[id]?.status || "idle"} text={agents[id]?.text} settled={settled}
                   typed={typed} pinned={pinned === id} onPin={(k) => setPinned((c) => (c === k ? null : k))} />
          ))}
        </Stage>
        {predId && <div className="ask-bar"><Ask key={predId} id={predId} compact /></div>}
        </div>
        <div className="side">
          <Verdict report={report} final={live ? job.final : null} shown={verdictShown} />
          <Note id={pinned} text={pinned && agents[pinned]?.text} report={report} />
        </div>
      </div>
      <p className="hint">한가할 때 캐릭터들은 돌아다닙니다. 작업이 끝난 뒤에는 캐릭터를 누르면 발언을, 토론실을 누르면 토론 장면을 볼 수 있습니다.</p>
      {pipWin && report?.debate && createPortal(
        <DebateRoom report={report} home={AGENTS.home_advocate.look} away={AGENTS.away_advocate.look}
                    pip win={pipWin} onClose={() => pipWin.close()} />,
        pipWin.document.body,
      )}
      {debateOpen && report?.debate && (
        <DebateRoom report={report} home={AGENTS.home_advocate.look} away={AGENTS.away_advocate.look}
                    onClose={() => setDebateOpen(false)} />
      )}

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

function Eq({ on }) {
  return on ? <span className="eq on"><b /><b /><b /><b /></span> : null;
}

// 바닥, 벽, 책상, 소품. 캐릭터 뒤에 깔리는 배경이다.
function Scenery({ agents, board, onDebate }) {
  const working = (ids) => ids.some((id) => agents[id]?.status === "working");
  return (
    <>
      <div className="wall" style={{ left: CX }}><span className={board ? "sign score" : "sign"}>{board || "ANALYSIS COURT"}</span></div>
      <Window left={CX + 70} />
      <Window left={CX + 860} />

      <div className="frame" style={{ left: CX }}><Court /></div>
      <div className="label" style={{ left: CX + 14, top: 56 }}>분석실 <Eq on={working(["stats", "depth", "injury", "schedule", "matchup"])} /></div>

      {/* 코트 바깥 룸: 코트 쪽 면은 열어 둔다 */}
      <div className={`room left${onDebate ? " click" : ""}`} style={{ left: 8, top: 60, width: 232, height: 244 }}
           onClick={onDebate || undefined} title={onDebate ? "눌러서 토론 보기" : undefined} />
      <div className="room left" style={{ left: 8, top: 314, width: 232, height: 276 }} />
      <div className="room right" style={{ left: 1260, top: 60, width: 232, height: 530 }} />
      <div className={`label${onDebate ? " click" : ""}`} style={{ left: 16, top: 68 }} onClick={onDebate || undefined}>토론실 <Eq on={working(["home_advocate", "away_advocate"])} /></div>
      <div className="label" style={{ left: 16, top: 322 }}>휴게실</div>
      <div className="label" style={{ left: 1268, top: 68 }}>결정실 <Eq on={working(["chief", "risk"])} /></div>

      <div className="table v" style={{ left: 100, top: 160 }}>
        <i className="mug m1"><u /><u /></i>
      </div>
      <div className="coffee" style={{ left: 30, top: 412 }}><i /><u /><u /></div>
      <div className="cooler" style={{ left: 110, top: 408 }}><i /></div>
      <div className="plant" style={{ left: 190, top: 520 }} />
      <div className="plant" style={{ left: 1440, top: 520 }} />
      <div className="plant" style={{ left: CX + 20, top: 195 }} />
      <div className="plant" style={{ left: CX + 940, top: 195 }} />

      {DESKS.map((id) => (
        <div key={id} className={`desk${agents[id]?.status === "working" ? " active" : ""}`}
             style={{ left: HOME[id].x - 25, top: HOME[id].y + 38 }}>
          <i className="laptop"><b /></i>
        </div>
      ))}
    </>
  );
}

// 바닥에 깔리는 농구 코트 선. 장식이라 가구 아래에 깔린다.
function Court() {
  const half = (flip) => (
    <g transform={flip ? "translate(1000 0) scale(-1 1)" : undefined}>
      <rect x="14" y="252" width="170" height="140" fill="#4a6a7e" fillOpacity="0.3" />
      <rect x="14" y="252" width="170" height="140" />
      <path d="M184 272a50 50 0 0 1 0 100" />
      <path d="M184 272a50 50 0 0 0 0 100" strokeDasharray="5 6" />
      <path d="M14 134H92a190 190 0 0 1 0 376H14" />
      <path d="M14 300H34M14 344H34" />
      <path d="M34 306v32" stroke="#1c1c1a" strokeWidth="4" />
      <circle cx="48" cy="322" r="7" stroke="#c4571f" strokeWidth="2.5" />
    </g>
  );
  return (
    <svg className="court" viewBox="0 0 1000 600" width="1000" height="600" aria-hidden="true">
      <rect x="14" y="62" width="972" height="524" />
      <path d="M500 62V586" />
      <circle cx="500" cy="324" r="62" fill="#4a6a7e" fillOpacity="0.3" />
      <circle cx="500" cy="324" r="20" />
      {half(false)}
      {half(true)}
    </svg>
  );
}

function Window({ left }) {
  return (
    <svg className="window" style={{ left }} viewBox="0 0 24 16" width="96" height="64" shapeRendering="crispEdges" aria-hidden="true">
      <rect width="24" height="16" fill="#8fc2d9" />
      <rect x="17" y="2" width="3" height="3" fill="#f2dc7a" />
      <rect x="1" y="7" width="4" height="9" fill="#44505a" />
      <rect x="6" y="4" width="5" height="12" fill="#39444d" />
      <rect x="12" y="8" width="4" height="8" fill="#4d5a64" />
      <rect x="17" y="6" width="6" height="10" fill="#39444d" />
      <path d="M12 0v16M0 8h24" stroke="#1c1c1a" strokeWidth="1" />
      <rect width="24" height="16" fill="none" stroke="#1c1c1a" strokeWidth="1.5" />
    </svg>
  );
}
