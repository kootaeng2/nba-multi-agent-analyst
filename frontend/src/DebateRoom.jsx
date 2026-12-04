import { useEffect, useRef, useState } from "react";
import Sprite from "./Sprite.jsx";
import { useTyped } from "./useTyped.js";

const VOTER = { stats: "스탯", depth: "뎁스", injury: "부상", schedule: "일정", matchup: "상성" };
const LEAN = { home: "홈", away: "원정", neutral: "중립" };
const STRENGTH = { weak: "약", moderate: "중", strong: "강" };

// 토론실을 누르면 뜨는 창. 저장된 토론을 클릭할 때마다 한 마디씩 넘기며 본다. 홈은 왼쪽, 원정은 오른쪽 열에 박스로 쌓인다.
// pip이면 별도 창(win) 안에 꽉 채워 그리고, 아니면 화면 위 모달로 그린다.
export default function DebateRoom({ report, home, away, onClose, pip = false, win = window }) {
  const g = report.game;
  // 라운드마다 주장(홈, 원정) -> 반박(홈, 원정) -> 인정(홈, 원정). 비어 있는 단계는 건너뛴다.
  const turns = report.debate.flatMap((d) =>
    [["주장", (x) => x.argument], ["반박", (x) => x.rebuttals?.join(" ")], ["인정", (x) => x.concession]].flatMap(([kind, pick]) =>
      [["home", d.home], ["away", d.away]]
        .map(([side, x]) => ({ side, round: d.round, kind, text: pick(x) }))
        .filter((t) => t.text),
    ),
  );
  const votes = Object.entries(report.analysts).map(([k, a]) => ({ name: VOTER[k] || k, lean: a.lean, strength: a.strength }));
  const tally = (lean) => votes.filter((v) => v.lean === lean).length;

  const [i, setI] = useState(0);
  const [revealed, setRevealed] = useState(false); // 타이핑 중에 눌러 글을 한 번에 펼침
  const [auto, setAuto] = useState(false);
  const done = i >= turns.length;
  const turn = turns[Math.min(i, turns.length - 1)];
  const { out, talking } = useTyped(turn.text, !done && !revealed);

  // 라운드 탭: 기본은 지금 진행 중인 라운드를 따라가고, 탭을 누르면 지난 라운드를 다시 본다.
  const rounds = report.debate.map((d) => d.round);
  const [view, setView] = useState(null);
  useEffect(() => setView(null), [turn.round]);
  const shown = view ?? turn.round;
  const reached = (r) => done || r <= turn.round;

  // 타이핑 중이면 글을 펼치고, 다 나왔으면 다음 발언으로.
  const next = () => {
    if (done) return;
    setView(null); // 지난 라운드를 보고 있었어도 진행 중인 라운드로 돌아온다
    if (talking) return setRevealed(true);
    setI((k) => k + 1);
    setRevealed(false);
  };
  const restart = () => {
    setI(0);
    setRevealed(false);
  };

  useEffect(() => {
    if (!auto || done || talking) return;
    const id = setTimeout(() => (setI((k) => k + 1), setRevealed(false)), 1600);
    return () => clearTimeout(id);
  }, [auto, i, talking, done]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
      else if ([" ", "Enter", "ArrowRight"].includes(e.key)) (e.preventDefault(), next());
    };
    win.addEventListener("keydown", onKey);
    return () => win.removeEventListener("keydown", onKey);
  });

  const side = (who, look, name, team) => {
    const active = !done && turn.side === who;
    const mine = [...turns.slice(0, i).map((t) => ({ ...t, live: false })), ...(done ? [] : [{ ...turn, text: out, live: true }])]
      .filter((t) => t.side === who && t.round === shown);
    return <Side key={who} who={who} look={look} name={name} team={team} active={active} talking={active && talking} msgs={mine} />;
  };

  const panel = (
      <div className={pip ? "dm pip" : "dm"} role="dialog" aria-label="토론실" onClick={(e) => e.stopPropagation()}>
        <div className="dm-h">
          <strong>토론실</strong>
          <span className="muted small">
            {done ? "토론 종료" : `${turn.round}라운드 · ${turn.kind} · ${i + 1}/${turns.length}`}
          </span>
          <span className="dm-btns">
            <button onClick={next} disabled={done}>{talking ? "한번에 보기" : "다음"}</button>
            <button onClick={() => setAuto((a) => !a)} className={auto ? "on" : ""}>자동 넘김 {auto ? "끄기" : "켜기"}</button>
            <button onClick={restart}>처음부터</button>
            <button onClick={onClose}>닫기</button>
          </span>
        </div>
        <div className="dm-votes">
          <span className="muted small">분석관 의견</span>
          {votes.map((v) => (
            <span key={v.name} className={`vote ${v.lean}`}>{v.name} {LEAN[v.lean]}({STRENGTH[v.strength]})</span>
          ))}
          <span className="small">홈 {tally("home")} : 원정 {tally("away")} : 중립 {tally("neutral")}</span>
          {done && <strong className="small">수석 결정 {report.chief.winner === "home" ? g.home : g.away}</strong>}
        </div>
        <div className="dm-tabs">
          {rounds.map((r) => (
            <button key={r} className={r === shown ? "tab on" : "tab"} disabled={!reached(r)} onClick={() => setView(r)}>
              {r}라운드
            </button>
          ))}
        </div>
        <div className="dm-cols" onClick={next}>
          {side("home", home, "홈팀 대변인", g.home)}
          {side("away", away, "원정팀 대변인", g.away)}
        </div>
        <p className="muted small dm-tip">화면을 누르거나 Space / → 키로 다음 발언을 볼 수 있습니다.</p>
      </div>
  );
  return pip ? panel : <div className="dm-back" onClick={onClose}>{panel}</div>;
}

function Side({ who, look, name, team, active, talking, msgs }) {
  const ref = useRef(null);
  useEffect(() => {
    ref.current?.scrollTo({ top: ref.current.scrollHeight });
  }, [msgs.length, msgs[msgs.length - 1]?.text]);
  return (
    <div className={`dm-side ${who}${active ? " on" : ""}${talking ? " talking" : ""}`}>
      <div className="dm-who">
        <div className="dm-sp"><Sprite look={look} delay={who === "home" ? 0 : 0.7} /></div>
        <div className="dm-name">{name} <span className="muted">{team}</span></div>
      </div>
      <div className="dm-list" ref={ref}>
        {msgs.map((t, k) => (
          <div key={k} className={`msg ${who}${t.live ? " live" : ""}`}>
            <div className="msg-h">{t.round}라운드 <b className="dm-kind">{t.kind}</b></div>
            {t.text}{t.live && <span className="caret" />}
          </div>
        ))}
      </div>
    </div>
  );
}
