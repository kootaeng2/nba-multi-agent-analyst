import { useEffect, useState } from "react";
import { api, kst, pct } from "./api.js";
import Ask from "./Ask.jsx";

// 분석관별로 어떤 데이터를 보고 쓴 글인지 같이 보여 준다.
const ANALYST = {
  stats: ["스탯 분석관", "레이팅 · 페이스 · 최근 폼"],
  depth: ["뎁스 분석관", "로테이션 · 벤치 · 결장 시뮬레이션"],
  injury: ["부상 분석관", "공식 부상 리포트"],
  schedule: ["일정 분석관", "백투백 · 이동 · 피로도"],
  matchup: ["상성 분석관", "맞대결 · Four Factors"],
};
const LEAN = { home: "홈 유리", away: "원정 유리", neutral: "중립" };
const STRENGTH = { weak: "약함", moderate: "보통", strong: "강함" };

function Bar({ home }) {
  return (
    <div className="bar-prob" title={`홈 ${pct(home)}`}>
      <div style={{ width: `${home * 100}%` }} />
    </div>
  );
}

// 출처가 보이는 컨테이너: 제목은 방 이름, 부제는 누가 무엇을 보고 쓴 글인지.
function Box({ title, from, wide, children }) {
  return (
    <div className={wide ? "box wide" : "box"}>
      <div className="box-h">
        <strong>{title}</strong>
        <span className="muted small">{from}</span>
      </div>
      {children}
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

  const resultText = p.home_score != null && ` · 실제 ${p.away_score} - ${p.home_score} (${p.status === "hit" ? "적중" : p.status === "miss" ? "빗나감" : p.status})`;

  return (
    <section>
      <button className="link" onClick={onBack}>
        ← 목록
      </button>

      <h2>
        {p.away} @ {p.home} <span className="muted">{p.date_et} (ET)</span>
      </h2>
      <p>
        예측 <strong>{p.winner}</strong> 승, 확신도 {r.prediction.confidence_pct}%{resultText}
        {r.model?.expected_total != null && (
          <span className="muted"> · 모델 예상 {p.away} {r.model.expected_away_pts} - {p.home} {r.model.expected_home_pts} (총 {r.model.expected_total}점)</span>
        )}
      </p>

      <div className="dgrid">
        <Box title="확률 흐름" from="코드 모델 → 수석 조정 → 리스크 축소">
          <table className="trail">
            <tbody>
              <tr>
                <td>모델 (코드 계산)</td>
                <td className="num">{pct(trail.model_home_prob)}</td>
                <td><Bar home={trail.model_home_prob} /></td>
              </tr>
              <tr>
                <td>수석 조정 {trail.chief_adjustment_pp >= 0 ? "+" : ""}{trail.chief_adjustment_pp}%p</td>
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
          <p className="muted small">홈 승률 기준</p>
        </Box>

        <Box title="결정실" from="수석 분석관 · 리스크 체커">
          <p>{r.chief.summary}</p>
          <ol>
            {r.chief.key_reasons.map((k, i) => (
              <li key={i}>{k}</li>
            ))}
          </ol>
          {r.chief.adjustment_reason && <p className="muted">조정 사유: {r.chief.adjustment_reason}</p>}
          <h4>리스크 체커</h4>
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
        </Box>

        <Box title="분석실" from="분석관 5명이 각자 맡은 데이터만 보고 작성" wide>
          <div className="cards">
            {Object.entries(r.analysts).map(([k, a]) => {
              const [name, data] = ANALYST[k] || [k, ""];
              return (
                <div key={k} className="card">
                  <div className="card-h">
                    <strong>{name}</strong>
                    <span className="muted small">{data}</span>
                    <span className="muted small">{LEAN[a.lean]} · {STRENGTH[a.strength]}</span>
                  </div>
                  <p>{a.summary}</p>
                  <ul>
                    {a.points.map((pt, i) => (
                      <li key={i}>
                        {pt.claim} <span className="muted">({LEAN[pt.favors]})</span>
                        {pt.evidence?.length > 0 && <div className="evid">{pt.evidence.join(" · ")}</div>}
                      </li>
                    ))}
                  </ul>
                  {a.caveats.length > 0 && <p className="muted small">주의: {a.caveats.join(" / ")}</p>}
                </div>
              );
            })}
          </div>
        </Box>

        <Box title="토론실" from="홈팀 대변인 vs 원정팀 대변인 · 2라운드" wide>
          {r.debate.map((d) => (
            <div key={d.round} className="round">
              <div className="muted small">{d.round}라운드</div>
              <div className="duo">
                {[["홈팀 대변인", d.home], ["원정팀 대변인", d.away]].map(([who, x]) => (
                  <div key={who} className="card">
                    <div className="card-h"><strong>{who}</strong></div>
                    <p>{x.argument}</p>
                    {x.rebuttals?.length > 0 && <ul>{x.rebuttals.map((t, i) => <li key={i}>{t}</li>)}</ul>}
                    {x.concession && <p className="muted small">인정: {x.concession}</p>}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </Box>

        <Box title="질문하기" from="이 예측의 분석 자료만 근거로 답합니다" wide>
          <Ask key={id} id={id} compact />
        </Box>
      </div>

      <p className="muted small">
        생성 {kst(p.generated_utc)} (KST) · 모델 {p.llm_model} · 부상 리포트 {r.data_as_of.injury_report_et || "없음"}
        {Object.keys(r.grounding).length > 0 && ` · FACTS에 없는 숫자 감지: ${JSON.stringify(r.grounding)}`}
      </p>
    </section>
  );
}
