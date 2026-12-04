import { useEffect, useState } from "react";
import { api, kst, pct } from "./api.js";

const STATUS = { pending: "대기", hit: "적중", miss: "빗나감", rescheduled: "일정 변경" };

export default function History({ onOpen, version }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  const load = () =>
    api
      .predictions()
      .then((r) => setRows(r.predictions))
      .catch((e) => setError(e.message));

  useEffect(() => {
    load();
  }, [version]);

  const update = async () => {
    setNote("확인 중…");
    try {
      const r = await api.updateResults();
      setNote(`갱신 ${r.updated.length}건, 진행 중 ${r.not_final.length}건${r.errors.length ? `, 오류 ${r.errors.length}건` : ""}`);
      load();
    } catch (e) {
      setNote(e.message);
    }
  };

  return (
    <section>
      <div className="bar">
        <button onClick={update}>결과 갱신</button>
        <span className="muted">{note}</span>
      </div>
      {error && <p className="error">{error}</p>}
      {rows && rows.length === 0 && <p className="muted">저장된 예측이 없습니다.</p>}
      {rows && rows.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>경기일 (ET)</th>
              <th>경기</th>
              <th>예측</th>
              <th className="num">홈 승률</th>
              <th className="num">결과</th>
              <th>상태</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.id} className="click" onClick={() => onOpen(p.id)}>
                <td>{p.date_et}</td>
                <td>
                  {p.away} @ {p.home}
                </td>
                <td>
                  {p.winner}
                  {p.filtered && <span className="tag">필터</span>}
                  {!p.counted && <span className="tag">집계 제외</span>}
                </td>
                <td className="num">{pct(p.final_home_prob)}</td>
                <td className="num">{p.home_score != null ? `${p.away_score} - ${p.home_score}` : "-"}</td>
                <td className={`status ${p.status}`}>{STATUS[p.status]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
