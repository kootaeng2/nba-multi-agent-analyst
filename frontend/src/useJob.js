import { useState } from "react";
import { api, watchJob } from "./api.js";

export const PHASES = { data: "데이터 수집", analysis: "분석관 보고", debate: "토론", decision: "수석 분석관 결정", risk: "리스크 점검" };

// 예측 작업 하나의 진행 상태. 사무실 화면과 경기 목록이 같이 쓴다.
export function useJob(onSaved) {
  const [job, setJob] = useState(null);

  const patch = (fn) => setJob((j) => (j ? fn(j) : j));

  const onEvent = (ev) =>
    patch((j) => {
      const set = (id, v) => ({ ...j.agents, [id]: { ...j.agents[id], ...v } });
      switch (ev.type) {
        case "phase":
          return { ...j, phase: PHASES[ev.phase] || ev.phase };
        case "agent_start":
        case "agent_retry":
          return { ...j, agents: set(ev.agent, { status: "working" }) };
        case "agent_message":
          return { ...j, agents: set(ev.agent, { status: "done", text: ev.text }) };
        case "final":
          return { ...j, final: ev.prediction };
        case "error":
          return { ...j, error: ev.message };
        case "saved":
          return { ...j, phase: "저장됨", predictionId: ev.prediction_id };
        default:
          return j;
      }
    });

  const start = async (date, home, away) => {
    setJob({ key: `${away}@${home}`, phase: "대기 중", agents: {}, final: null, report: null, error: "", predictionId: null });
    try {
      const started = await api.predict(date, home, away);
      watchJob(started.job_id, async (ev) => {
        onEvent(ev);
        if (ev.type === "saved") {
          onSaved();
          const p = await api.prediction(ev.prediction_id).catch(() => null);
          if (p) patch((j) => ({ ...j, report: p.report }));
        }
      });
    } catch (e) {
      patch((j) => ({ ...j, error: e.message }));
    }
  };

  const busy = !!job && !job.error && !job.predictionId;
  return { job, start, busy };
}
