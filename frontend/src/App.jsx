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
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("theme", theme);
  }, [theme]);
  const [openId, setOpenId] = useState(null);
  // 예측이 새로 저장되면 이력 화면이 다시 불러오도록 키를 올린다.
  const [version, setVersion] = useState(0);
  const { job, start, busy } = useJob(() => setVersion((v) => v + 1));

  // 화면 이동마다 history에 쌓아, 브라우저 뒤로가기가 사이트를 떠나지 않고 이전 화면으로 돌아오게 한다.
  const go = (nextTab, nextId = null) => {
    const cur = history.state;
    if (cur?.tab !== nextTab || (cur?.openId ?? null) !== nextId) history.pushState({ tab: nextTab, openId: nextId }, "");
    setTab(nextTab);
    setOpenId(nextId);
  };
  useEffect(() => {
    history.replaceState({ tab: "games", openId: null }, "");
    const onPop = (e) => {
      setTab(e.state?.tab || "games");
      setOpenId(e.state?.openId ?? null);
    };
    addEventListener("popstate", onPop);
    return () => removeEventListener("popstate", onPop);
  }, []);

  const show = (id) => go("history", id);
  const run = (date, home, away) => {
    start(date, home, away);
    go("office");
  };

  return (
    <div className={tab === "office" || (tab === "history" && openId) ? "page wide" : "page"}>
      <header>
        <h1>
          <button className="link home" onClick={() => go("games")}>NBA Analyst</button>
        </h1>
        <nav>
          {TABS.map(([key, label]) => (
            <button key={key} className={tab === key ? "tab on" : "tab"} onClick={() => go(key)}>
              {label}
            </button>
          ))}
          <button className="theme" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? "라이트" : "다크"}
          </button>
        </nav>
      </header>

      <main>
        {tab === "games" && <Games onRun={run} busy={busy} onOpen={show} version={version} />}
        {tab === "office" && <Office job={job} version={version} onOpen={show} />}
        {tab === "history" &&
          (openId ? (
            <Detail id={openId} onBack={() => go("history")} />
          ) : (
            <History onOpen={show} version={version} />
          ))}
        {tab === "accuracy" && <Accuracy version={version} />}
      </main>

      <footer>
        공개 통계에 기반한 분석·예측 정보이며 배팅 권유가 아닙니다. 부상·라인업 정보는 경기 직전까지 바뀔 수 있습니다.
      </footer>
    </div>
  );
}
