import { useEffect, useState } from "react";

// 글자가 타자 치듯 나온다. enabled가 false면 처음부터 전부 보여 준다.
export function useTyped(text, enabled) {
  const [n, setN] = useState(enabled ? 0 : text.length);
  useEffect(() => {
    if (!enabled) return setN(text.length);
    setN(0);
    const id = setInterval(() => setN((k) => (k >= text.length ? (clearInterval(id), k) : k + 2)), 22);
    return () => clearInterval(id);
  }, [text, enabled]);
  return { out: text.slice(0, n), talking: n < text.length };
}
