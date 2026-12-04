import { useEffect, useState } from "react";
import { api } from "./api.js";

const f = (v, d = 3) => (v == null ? "-" : v.toFixed(d));
const p1 = (v) => (v == null ? "-" : `${(v * 100).toFixed(1)}%`);

function Score({ label, s }) {
  return (
    <tr>
      <td>{label}</td>
      <td className="num">{s.games}</td>
      <td className="num">{p1(s.accuracy)}</td>
      <td className="num">{f(s.brier, 4)}</td>
      <td className="num">{f(s.log_loss, 4)}</td>
    </tr>
  );
}

export default function Accuracy({ version }) {
  const [a, setA] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.accuracy().then(setA).catch((e) => setError(e.message));
  }, [version]);

  if (error) return <p className="error">{error}</p>;
  if (!a) return <p className="muted">불러오는 중…</p>;

  const head = (
    <thead>
      <tr><th></th><th className="num">경기</th><th className="num">적중률</th><th className="num">Brier</th><th className="num">Log loss</th></tr>
    </thead>
  );

  return (
    <section>
      <div className="stats">
        <div><span className="muted">예측</span><strong>{a.games_predicted}</strong></div>
        <div><span className="muted">채점</span><strong>{a.games_graded}</strong></div>
        <div><span className="muted">대기</span><strong>{a.games_pending}</strong></div>
        <div><span className="muted">일정 변경</span><strong>{a.games_rescheduled}</strong></div>
      </div>
      {a.small_sample && <p className="notice">채점된 경기가 30개 미만이라 아직 의미 있는 수치가 아닙니다.</p>}

      <h3>단계별 성능</h3>
      <table>
        {head}
        <tbody>
          <Score label="모델 (코드)" s={a.stages.model} />
          <Score label="수석 분석관 후" s={a.stages.chief} />
          <Score label="최종 (리스크 반영)" s={a.stages.final} />
        </tbody>
      </table>

      <h3>기준선과 비교</h3>
      <table>
        {head}
        <tbody>
          <tr><td>항상 홈 승</td><td className="num">{a.baselines.always_home.games}</td><td className="num">{p1(a.baselines.always_home.accuracy)}</td><td className="num">-</td><td className="num">-</td></tr>
          <tr><td>넷 레이팅 우위 팀</td><td className="num">{a.baselines.better_net_rating.games}</td><td className="num">{p1(a.baselines.better_net_rating.accuracy)}</td><td className="num">-</td><td className="num">-</td></tr>
          <Score label="동전 던지기 (50%)" s={a.baselines.coin_flip} />
        </tbody>
      </table>

      <h3>리스크 구분</h3>
      <table>
        {head}
        <tbody>
          <Score label="일반" s={a.by_risk.normal} />
          <Score label="필터됨 (신뢰도 낮음)" s={a.by_risk.filtered} />
        </tbody>
      </table>

      <h3>에이전트 효과</h3>
      <p>
        수석 분석관이 모델 확률을 조정한 경기 {a.agent_effect.games_adjusted}개 중 결과 쪽으로 움직인 경기{" "}
        {a.agent_effect.moved_toward_result}개 (Brier 모델 {f(a.agent_effect.model_brier, 4)} → 수석 {f(a.agent_effect.chief_brier, 4)})
      </p>

      <h3>보정 곡선</h3>
      <p className="muted small">우세 팀 예측 확률 구간별로, 실제로 우세 팀이 이긴 비율.</p>
      <table>
        <thead>
          <tr><th>구간</th><th className="num">경기</th><th className="num">예측 평균</th><th className="num">실제</th></tr>
        </thead>
        <tbody>
          {a.calibration.map((b) => (
            <tr key={b.from}>
              <td>{Math.round(b.from * 100)}–{Math.round(b.to * 100)}%</td>
              <td className="num">{b.games}</td>
              <td className="num">{p1(b.predicted)}</td>
              <td className="num">{p1(b.actual)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
