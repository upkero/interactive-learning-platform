"use client";

import { useEffect, useRef } from "react";

type Painter = (
  context: CanvasRenderingContext2D,
  width: number,
  height: number,
  elapsed: number,
  delta: number,
  reduced: boolean
) => void;

export function useVisibleCanvas(
  makePainter: (canvas: HTMLCanvasElement) => Painter
) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const canvas = ref.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;

    const draw = makePainter(canvas);
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let visible = false;
    let frame = 0;
    let previous: number | undefined;
    let elapsed = 0;

    function paint(now: number) {
      if (!canvas || !context) return;
      const delta =
        previous === undefined ? 0 : Math.min((now - previous) / 1000, 0.1);
      previous = now;
      if (!motion.matches) elapsed += delta;
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      if (
        canvas.width !== Math.round(width * ratio) ||
        canvas.height !== Math.round(height * ratio)
      ) {
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
      }
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.clearRect(0, 0, width, height);
      if (width && height)
        draw(context, width, height, elapsed, delta, motion.matches);
    }

    function tick(now: number) {
      if (!visible || document.hidden || motion.matches) {
        frame = 0;
        return;
      }
      if (previous === undefined || now - previous >= 30) paint(now);
      frame = requestAnimationFrame(tick);
    }

    function sync() {
      cancelAnimationFrame(frame);
      frame = 0;
      previous = undefined;
      if (!visible || document.hidden) return;
      if (motion.matches) paint(performance.now());
      else frame = requestAnimationFrame(tick);
    }

    const intersection = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting && entry.intersectionRatio > 0;
      sync();
    });
    intersection.observe(canvas);
    const resize = new ResizeObserver(sync);
    resize.observe(canvas);
    document.addEventListener("visibilitychange", sync);
    motion.addEventListener("change", sync);
    return () => {
      cancelAnimationFrame(frame);
      intersection.disconnect();
      resize.disconnect();
      document.removeEventListener("visibilitychange", sync);
      motion.removeEventListener("change", sync);
    };
  }, [makePainter]);

  return ref;
}
