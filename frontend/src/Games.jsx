import { useEffect, useState } from "react";
import { api, kst, pct } from "./api.js";

// 서버가 날짜를 ET 기준으로 계산하므로, 입력이 비어 있으면 서버 기본값(오늘 ET)을 쓴다.
export default function Games({ onRun, busy, onOpen, version }) {
  const [day, setDay] = useState("");
  const [data, setData] = useState(null);
  const [saved, setSaved] = useState({}); // game_id -> 가장 최근 예측
  const [error, setError] = useState("");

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
                <button disabled={busy} onClick={() => onRun(data.date_et, g.home, g.away)}>
                  {p ? "다시 예측" : "예측 실행"}
                </button>
              ) : (
                <span className="muted">{g.reason}</span>
              )}
            </div>
          </div>
        );
      })}
    </section>
  );
}
