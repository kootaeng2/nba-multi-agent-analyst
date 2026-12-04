import { useEffect, useState } from "react";
import { api, kst, pct } from "./api.js";
import Ask from "./Ask.jsx";

const ANALYST = { stats: "스탯", depth: "뎁스", injury: "부상", schedule: "일정", matchup: "상성" };
const LEAN = { home: "홈 유리", away: "원정 유리", neutral: "중립" };
const STRENGTH = { weak: "약함", moderate: "보통", strong: "강함" };

function Bar({ home }) {
  return (
    <div className="bar-prob" title={`홈 ${pct(home)}`}>
      <div style={{ width: `${home * 100}%` }} />
    </div>
  );
}

export default function Detail({ id, onBack }) {
  const [p, setP] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.prediction(id).then(setP).catch((e) => setError(e.message));
  }, [id]);

  if (error) return <p className="error">{error}</p>;
  if (!p) return <p className="muted">불러오는 중…</p>;

  const r = p.report;
  const trail = r.probability_trail;
  const flags = r.risk.flags;

  return (
    <section>
      <button className="link" onClick={onBack}>
        ← 목록
      </button>

      <h2>
        {p.away} @ {p.home} <span className="muted">{p.date_et} (ET)</span>
      </h2>
      <p>
        예측 <strong>{p.winner}</strong> 승, 확신도 {r.prediction.confidence_pct}%
        {p.home_score != null && <> · 실제 {p.away_score} - {p.home_score} ({p.status === "hit" ? "적중" : p.status === "miss" ? "빗나감" : p.status})</>}
      </p>

      {r.model?.expected_total != null && (
        <p className="muted">
          모델 예상 스코어 {p.away} {r.model.expected_away_pts} - {p.home} {r.model.expected_home_pts} (총 {r.model.expected_total}점)
        </p>
      )}

      <h3>확률 흐름 (홈 승률)</h3>
      <table className="trail">
        <tbody>
          <tr>
            <td>모델 (코드 계산)</td>
            <td className="num">{pct(trail.model_home_prob)}</td>
            <td><Bar home={trail.model_home_prob} /></td>
          </tr>
          <tr>
            <td>수석 분석관 조정 {trail.chief_adjustment_pp >= 0 ? "+" : ""}{trail.chief_adjustment_pp}%p</td>
            <td className="num">{pct(trail.chief_home_prob)}</td>
            <td><Bar home={trail.chief_home_prob} /></td>
          </tr>
          <tr>
            <td>리스크 축소 {pct(trail.risk_shrink)}</td>
            <td className="num"><strong>{pct(trail.final_home_prob)}</strong></td>
            <td><Bar home={trail.final_home_prob} /></td>
          </tr>
        </tbody>
      </table>

      <h3>수석 분석관</h3>
      <p>{r.chief.summary}</p>
      <ol>
        {r.chief.key_reasons.map((k, i) => (
          <li key={i}>{k}</li>
        ))}
      </ol>
      {r.chief.adjustment_reason && <p className="muted">조정 사유: {r.chief.adjustment_reason}</p>}

      <h3>분석관</h3>
      {Object.entries(r.analysts).map(([k, a]) => (
        <details key={k}>
          <summary>
            <strong>{ANALYST[k] || k}</strong>
            <span className="muted">{LEAN[a.lean]} · {STRENGTH[a.strength]}</span>
          </summary>
          <p>{a.summary}</p>
          <ul>
            {a.points.map((pt, i) => (
              <li key={i}>
                {pt.claim} <span className="muted">({LEAN[pt.favors]})</span>
              </li>
            ))}
          </ul>
          {a.caveats.length > 0 && <p className="muted">주의: {a.caveats.join(" / ")}</p>}
        </details>
      ))}

      <h3>토론</h3>
      {r.debate.map((d) => (
        <details key={d.round}>
          <summary><strong>{d.round}라운드</strong></summary>
          <p><strong>홈 대변인</strong> {d.home.argument}</p>
          <p><strong>원정 대변인</strong> {d.away.argument}</p>
        </details>
      ))}

      <h3>리스크</h3>
      <p>{r.risk.assessment.assessment}</p>
      {flags.length === 0 ? (
        <p className="muted">코드가 찾은 리스크 플래그 없음</p>
      ) : (
        <ul>
          {flags.map((f, i) => (
            <li key={i}>
              {f.detail} <span className="muted">(-{pct(f.shrink)})</span>
            </li>
          ))}
        </ul>
      )}

      <Ask key={id} id={id} />

      <p className="muted small">
        생성 {kst(p.generated_utc)} (KST) · 모델 {p.llm_model} · 부상 리포트 {r.data_as_of.injury_report_et || "없음"}
        {Object.keys(r.grounding).length > 0 && ` · FACTS에 없는 숫자 감지: ${JSON.stringify(r.grounding)}`}
      </p>
    </section>
  );
}
