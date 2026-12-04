// 백엔드 호출. 실패는 서버의 detail 메시지를 그대로 담은 Error로 던진다.
async function request(path, options) {
  const res = await fetch(path, options);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `요청 실패 (${res.status})`);
  return body;
}

export const api = {
  games: (day) => request(`/api/games${day ? `?day=${day}` : ""}`),
  predictions: (limit = 200) => request(`/api/predictions?limit=${limit}`),
  prediction: (id) => request(`/api/predictions/${id}`),
  ask: (id, question) =>
    request(`/api/predictions/${id}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    }),
  accuracy: () => request("/api/accuracy"),
  updateResults: () => request("/api/results/update", { method: "POST" }),
  predict: (date, home, away) =>
    request("/api/predictions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ date, home, away }),
    }),
};

export function watchJob(jobId, onEvent, onClose) {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${scheme}://${location.host}/ws/jobs/${jobId}`);
  ws.onmessage = (m) => onEvent(JSON.parse(m.data));
  ws.onclose = onClose;
  return () => ws.close();
}

export const pct = (p) => `${(p * 100).toFixed(1)}%`;

export const kst = (iso) =>
  iso
    ? new Date(iso).toLocaleString("ko-KR", {
        month: "numeric",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : "-";
