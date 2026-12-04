// 서 있는 인물 (10x14 픽셀). 글자 하나가 한 칸. 책상에 앉은 모습은 책상 그림이 아래쪽을 가려서 만든다.
// 눈 깜빡임·입은 따로 그려 CSS로, 걷기는 다리 프레임 2개를 번갈아 보여 준다.
const HEAD = {
  short: ["...HHHH...", "..HHHHHH..", "..HSSSSH..", "..SKSSKS..", "..SSSSSS..", "...SSSS..."],
  long: ["..HHHHHH..", ".HHHHHHHH.", ".HHSSSSHH.", ".HSKSSKSH.", ".HSSSSSSH.", "..HSSSSH.."],
  spiky: ["..H.HH.H..", "..HHHHHH..", "..HSSSSH..", "..SKSSKS..", "..SSSSSS..", "...SSSS..."],
  cap: ["..AAAAAA..", "..AAAAAA..", ".AAAAAAAA.", "..SKSSKS..", "..SSSSSS..", "...SSSS..."],
};
const BODY = [".CCCCCCCC.", "CCCCTTCCCC", "CCCCCCCCCC", "SCCCCCCCCS"];
const LEGS = {
  stand: ["..PPPPPP..", "..PP..PP..", "..PP..PP..", "..BB..BB.."],
  a: ["..PPPPPP..", ".PP....PP.", ".PP....PP.", ".BB....BB."],
  b: ["..PPPPPP..", "...PPPP...", "...PPPP...", "...BBBB..."],
};

const SKIN = "#e8c39e";

function Grid({ rows, y0, pal }) {
  return rows.flatMap((row, i) =>
    [...row].map((c, x) => (c !== "." ? <rect key={`${x}-${i}`} x={x} y={y0 + i} width="1" height="1" fill={pal[c]} /> : null)),
  );
}

export default function Sprite({ look, delay = 0 }) {
  const { style = "short", hair, shirt, accent = "#d9822b", tie } = look;
  const pal = { H: hair, S: SKIN, K: "#1c1c1a", C: shirt, A: accent, T: tie || shirt, P: "#3a3f4a", B: "#1c1c1a" };
  return (
    <svg className="spr" viewBox="0 0 10 14" width="50" height="70" shapeRendering="crispEdges" aria-hidden="true"
         style={{ "--d": `${delay}s` }}>
      <Grid rows={[...HEAD[style], ...BODY]} y0={0} pal={pal} />
      <g className="legs stand"><Grid rows={LEGS.stand} y0={10} pal={pal} /></g>
      <g className="legs wa"><Grid rows={LEGS.a} y0={10} pal={pal} /></g>
      <g className="legs wb"><Grid rows={LEGS.b} y0={10} pal={pal} /></g>
      <rect className="lid" x="3" y="3" width="1" height="1" fill={SKIN} />
      <rect className="lid" x="6" y="3" width="1" height="1" fill={SKIN} />
      <rect className="mouth" x="4" y="4" width="2" height="1" fill="#8a4b3a" />
    </svg>
  );
}
