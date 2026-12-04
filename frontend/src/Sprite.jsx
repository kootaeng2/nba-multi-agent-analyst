// 책상에 앉은 인물 (10x11 픽셀). 글자 하나가 한 칸. 눈 깜빡임·입·타이핑 손은 따로 그려 CSS로 움직인다.
const HEAD = {
  short: ["...HHHH...", "..HHHHHH..", "..HSSSSH..", "..SKSSKS..", "..SSSSSS..", "...SSSS..."],
  long: ["..HHHHHH..", ".HHHHHHHH.", ".HHSSSSHH.", ".HSKSSKSH.", ".HSSSSSSH.", "..HSSSSH.."],
  spiky: ["..H.HH.H..", "..HHHHHH..", "..HSSSSH..", "..SKSSKS..", "..SSSSSS..", "...SSSS..."],
  cap: ["..AAAAAA..", "..AAAAAA..", ".AAAAAAAA.", "..SKSSKS..", "..SSSSSS..", "...SSSS..."],
};
const BODY = [".CCCCCCCC.", "CCCCTTCCCC", "CCCCCCCCCC", "WWWWWWWWWW", "XXXXXXXXXX"];

const SKIN = "#e8c39e";

export default function Sprite({ look, delay = 0 }) {
  const { style = "short", hair, shirt, accent = "#d9822b", tie } = look;
  const pal = { H: hair, S: SKIN, K: "#1c1c1a", C: shirt, A: accent, T: tie || shirt, W: "#8a6a45", X: "#6b5236" };
  const rows = [...HEAD[style], ...BODY];
  return (
    <svg className="spr" viewBox="0 0 10 11" width="60" height="66" shapeRendering="crispEdges" aria-hidden="true"
         style={{ "--d": `${delay}s` }}>
      {rows.flatMap((row, y) =>
        [...row].map((c, x) => (pal[c] && c !== "." ? <rect key={`${x}-${y}`} x={x} y={y} width="1" height="1" fill={pal[c]} /> : null)),
      )}
      <rect className="lid" x="3" y="3" width="1" height="1" fill={SKIN} />
      <rect className="lid" x="6" y="3" width="1" height="1" fill={SKIN} />
      <rect className="mouth" x="4" y="4" width="2" height="1" fill="#8a4b3a" />
      <rect className="screen" x="4" y="8" width="2" height="1" fill="#7fd49a" />
      <rect className="hand l" x="3" y="8" width="1" height="1" fill={SKIN} />
      <rect className="hand r" x="6" y="8" width="1" height="1" fill={SKIN} />
    </svg>
  );
}
