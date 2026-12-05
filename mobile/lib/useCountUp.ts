import { useEffect, useRef, useState } from "react";

export function easeOutCubic(t: number): number {
  const clamped = Math.min(1, Math.max(0, t));
  return 1 - (1 - clamped) ** 3;
}

export function useCountUp(target: number | null | undefined, duration = 1100): number {
  const [value, setValue] = useState(0);
  const fromRef = useRef(0);
  useEffect(() => {
    if (target === null || target === undefined) return;
    const from = fromRef.current;
    const started = Date.now();
    let frame = 0;
    const tick = () => {
      const progress = easeOutCubic((Date.now() - started) / duration);
      const next = Math.round(from + (target - from) * progress);
      setValue(next);
      if (progress < 1) frame = requestAnimationFrame(tick);
      else fromRef.current = target;
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, duration]);
  return value;
}
