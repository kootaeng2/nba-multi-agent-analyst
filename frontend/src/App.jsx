import { useEffect, useState } from "react";
import Games from "./Games.jsx";
import Office from "./Office.jsx";
import History from "./History.jsx";
import Accuracy from "./Accuracy.jsx";
import Detail from "./Detail.jsx";
import { useJob } from "./useJob.js";

const TABS = [
  ["games", "경기"],
  ["office", "사무실"],
  ["history", "예측 이력"],
  ["accuracy", "정확도"],
];

export default function App() {
  const [tab, setTab] = useState("games");
  const [openId, setOpenId] = useState(null);
  // 예측이 새로 저장되면 이력 화면이 다시 불러오도록 키를 올린다.
  const [version, setVersion] = useState(0);
  const { job, start, busy } = useJob(() => setVersion((v) => v + 1));

  // 사무실 탭만 어두운 테마를 쓴다.
  useEffect(() => {
    document.documentElement.classList.toggle("floor", tab === "office");
  }, [tab]);

  const show = (id) => {
    setOpenId(id);
    setTab("history");
  };
  const run = (date, home, away) => {
    start(date, home, away);
    setTab("office");
  };

  return (
    <div className={tab === "office" ? "page wide" : "page"}>
      <header>
        <h1>NBA Analyst</h1>
        <nav>
          {TABS.map(([key, label]) => (
            <button key={key} className={tab === key ? "tab on" : "tab"} onClick={() => setTab(key)}>
              {label}
            </button>
          ))}
        </nav>
      </header>

      <main>
        {tab === "games" && <Games onRun={run} busy={busy} onOpen={show} version={version} />}
        {tab === "office" && <Office job={job} version={version} onOpen={show} />}
        {tab === "history" &&
          (openId ? (
            <Detail id={openId} onBack={() => setOpenId(null)} />
          ) : (
            <History onOpen={setOpenId} version={version} />
          ))}
        {tab === "accuracy" && <Accuracy version={version} />}
      </main>

      <footer>
        공개 통계에 기반한 분석·예측 정보이며 배팅 권유가 아닙니다. 부상·라인업 정보는 경기 직전까지 바뀔 수 있습니다.
      </footer>
    </div>
  );
}
