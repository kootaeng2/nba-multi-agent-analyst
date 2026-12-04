import { useEffect, useState } from "react";
import { api, kst, pct, watchJob } from "./api.js";

const PHASES = { data: "데이터 수집", analysis: "분석관 보고", debate: "토론", decision: "수석 분석관 결정", risk: "리스크 점검" };

// 서버가 날짜를 ET 기준으로 계산하므로, 입력이 비어 있으면 서버 기본값(오늘 ET)을 쓴다.
export default function Games({ onSaved, onOpen, version }) {
  const [day, setDay] = useState("");
  const [data, setData] = useState(null);
  const [saved, setSaved] = useState({}); // game_id -> 가장 최근 예측 id
  const [error, setError] = useState("");
  const [job, setJob] = useState(null); // {key, phase, log, error, predictionId}

  useEffect(() => {
    setError("");
    Promise.all([api.games(day), api.predictions()])
      .then(([g, p]) => {
        setData(g);
        const latest = {};
        for (const row of [...p.predictions].reverse()) latest[row.game_id] = row; // 오래된 것부터 덮어써 최신만 남김
        setSaved(latest);
      })
      .catch((e) => setError(e.message));
  }, [day, version]);

  const run = async (g) => {
    const key = `${g.away}@${g.home}`;
    setJob({ key, phase: "대기 중", log: [], error: "", predictionId: null });
    try {
      const started = await api.predict(data.date_et, g.home, g.away);
      watchJob(
        started.job_id,
        (ev) =>
          setJob((j) => {
            if (!j) return j;
            if (ev.type === "phase") return { ...j, phase: PHASES[ev.phase] || ev.phase };
            if (ev.type === "agent_message") return { ...j, log: [...j.log, ev] };
            if (ev.type === "error") return { ...j, error: ev.message };
            if (ev.type === "saved") {
              onSaved();
              return { ...j, phase: "저장됨", predictionId: ev.prediction_id };
            }
            return j;
          }),
        () => {},
      );
    } catch (e) {
      setJob((j) => ({ ...j, error: e.message }));
    }
  };

  const busy = job && !job.error && !job.predictionId;

  return (
    <section>
      <div className="bar">
        <label>
          날짜 (ET)
          <input type="date" value={day || data?.date_et || ""} onChange={(e) => setDay(e.target.value)} />
        </label>
        {data && <span className="muted">데이터 기준 {kst(data.data_as_of_utc)}</span>}
      </div>

      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">불러오는 중…</p>}
      {data && data.games.length === 0 && <p className="muted">이 날짜에는 경기가 없습니다.</p>}

      {data?.games.map((g) => {
        const p = saved[g.game_id];
        return (
          <div className="row" key={g.game_id}>
            <div className="match">
              <strong>{g.away}</strong> @ <strong>{g.home}</strong>
              <span className="muted">{kst(g.tipoff_utc)} 시작 (KST)</span>
            </div>
            <div className="score">{g.status === 3 ? `${g.away_score} - ${g.home_score}` : ""}</div>
            <div className="pred">
              {p ? (
                <button className="link" onClick={() => onOpen(p.id)}>
                  {p.winner} 승 {pct(Math.max(p.final_home_prob, 1 - p.final_home_prob))}
                </button>
              ) : (
                <span className="muted">예측 없음</span>
              )}
            </div>
            <div className="act">
              {g.predictable ? (
                <button disabled={busy} onClick={() => run(g)}>
                  {p ? "다시 예측" : "예측 실행"}
                </button>
              ) : (
                <span className="muted">{g.reason}</span>
              )}
            </div>
          </div>
        );
      })}

      {job && (
        <div className="panel">
          <div className="panel-head">
            <strong>{job.key}</strong>
            <span className={job.error ? "error" : "muted"}>{job.error || job.phase}</span>
            {job.predictionId && (
              <button className="link" onClick={() => onOpen(job.predictionId)}>
                결과 보기
              </button>
            )}
          </div>
          <ul className="log">
            {job.log.map((ev, i) => (
              <li key={i}>
                <span className="who">{ev.name}</span>
                {ev.text}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
