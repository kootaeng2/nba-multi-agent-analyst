import { useState } from "react";
import { api } from "./api.js";

// 저장된 예측 하나에 대한 질문칸. 예측 상세와 사무실 화면이 같이 쓴다.
export default function Ask({ id, compact = false }) {
  const [q, setQ] = useState("");
  const [log, setLog] = useState([]); // { q, a, bad } 또는 { q, error }
  const [busy, setBusy] = useState(false);
  const [left, setLeft] = useState(null);

  async function submit(e) {
    e.preventDefault();
    const question = q.trim();
    if (question.length < 2 || busy) return;
    setBusy(true);
    try {
      const r = await api.ask(id, question);
      setLog((l) => [...l, { q: question, a: r.answer, bad: r.ungrounded }]);
      setLeft(r.asks_left);
      setQ("");
    } catch (err) {
      setLog((l) => [...l, { q: question, error: err.message }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {!compact && <h3>질문하기</h3>}
      <div className="ask-log">
      {log.map((m, i) => (
        <div key={i} className="ask-item">
          <p><strong>Q.</strong> {m.q}</p>
          {m.error ? <p className="error">{m.error}</p> : <p><strong>A.</strong> {m.a}</p>}
          {m.bad?.length > 0 && <p className="muted small">근거 자료에 없는 숫자 포함: {m.bad.join(", ")}</p>}
        </div>
      ))}
      </div>
      <form className="ask" onSubmit={submit}>
        <input value={q} onChange={(e) => setQ(e.target.value)} maxLength={300} disabled={busy}
               placeholder="이 예측에 대해 질문하세요 (예: 왜 홈팀이 유리한가?)" />
        <button disabled={busy || q.trim().length < 2}>{busy ? "답변 중…" : "질문"}</button>
      </form>
      <p className="muted small">이 예측의 분석 자료만 근거로 답합니다.{left != null && ` 남은 질문 ${left}회`}</p>
    </>
  );
}
