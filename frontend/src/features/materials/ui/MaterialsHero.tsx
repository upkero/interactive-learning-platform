"use client";

import { useCallback, useRef } from "react";
import { useVisibleCanvas } from "../lib/useVisibleCanvas";
import styles from "./MaterialsHero.module.css";

export function MaterialsHero({
  placement = "banner",
}: {
  placement?: "banner" | "panel";
}) {
  const pointer = useRef({ x: 0, y: 0 });
  const isPanel = placement === "panel";
  const createPainter = useCallback(
    function createPainter(canvas: HTMLCanvasElement) {
      const palette = getComputedStyle(canvas);
      const sheets = [0, 1, 2, 3].map((band) =>
        [0, 1, 2].map((stop) =>
          palette
            .getPropertyValue(
              `--g-materials-sheet-${String(band)}-${String(stop)}`
            )
            .trim()
        )
      );
      let px = 0;
      let py = 0;
      return (
        ctx: CanvasRenderingContext2D,
        width: number,
        height: number,
        elapsed: number,
        delta: number,
        reduced: boolean
      ) => {
        const t = reduced ? 0 : elapsed * (isPanel ? 0.42 : 0.6);
        const mobile = width < 570;
        const easing = 1 - Math.exp(-delta * 5);
        px = reduced ? 0 : px + (pointer.current.x - px) * easing;
        py = reduced ? 0 : py + (pointer.current.y - py) * easing;
        const color = (token: string) =>
          palette.getPropertyValue(`--g-materials-hero-${token}`).trim();
        const glowX = isPanel ? width * 0.5 : width * 0.79;
        const glow = ctx.createRadialGradient(
          glowX,
          height * 0.4,
          0,
          isPanel ? glowX : width * 0.7,
          height * 0.5,
          isPanel ? Math.max(width, height) * 0.66 : width * 0.64
        );
        glow.addColorStop(0, color(isPanel ? "panel-glow" : "glow"));
        glow.addColorStop(0.52, color("mid"));
        glow.addColorStop(1, color("shadow"));
        ctx.fillStyle = glow;
        ctx.fillRect(0, 0, width, height);
        ctx.fillStyle = color("dots");
        for (let x = 14; x < width; x += 21)
          for (let y = 13; y < height; y += 21) ctx.fillRect(x, y, 1, 1);
        const scale = isPanel
          ? Math.min(width / 465, height / 325, 2.1)
          : mobile
            ? width / 550
            : Math.min(width / 1090, 1.52);
        ctx.save();
        ctx.translate(
          width * (isPanel ? 0.48 : mobile ? 0.67 : 0.77) + px * 13,
          height * (isPanel || !mobile ? 0.5 : 0.85)
        );
        ctx.scale(scale, scale);
        const turn = 0.32 * Math.sin(t * 0.72) + px * 0.17,
          tilt = Math.sin(t * 0.9) * 0.13 + py * 0.08;
        // Orthographic projection of a bound stack with curling, fanned leaves.
        for (let k = 0; k < 30; k++) {
          const f = k / 29,
            band = Math.floor(k / 8);
          const point = (u: number, v: number): [number, number] => {
            const a = -0.28 + f * 0.79 + turn,
              l = (u - 0.5) * 327,
              d = (v - 0.5) * 149;
            const curl =
              Math.sin(u * 5.7 + f * 2 + t * 0.9) * 24 +
              Math.sin(v * 2.7 + u * 3 + t) * 9;
            return [
              l * Math.cos(a) - d * Math.sin(a) + f * 34,
              l * (-0.32 + tilt) +
                d * (0.58 + f * 0.2) +
                curl -
                (f - 0.5) * 117 +
                (isPanel || reduced
                  ? 0
                  : Math.min(window.scrollY, 400) * 0.045),
            ];
          };
          const path = new Path2D();
          for (let i = 0; i <= 44; i++) {
            const p = point(i / 44, 0);
            if (!i) path.moveTo(...p);
            else path.lineTo(...p);
          }
          for (let i = 1; i <= 16; i++) path.lineTo(...point(1, i / 16));
          for (let i = 44; i >= 0; i--) path.lineTo(...point(i / 44, 1));
          for (let i = 16; i >= 0; i--) path.lineTo(...point(0, i / 16));
          path.closePath();
          const grad = ctx.createLinearGradient(-160, -80, 175, 100),
            cols = sheets[band];
          cols.forEach((c, j) => {
            grad.addColorStop(j * 0.5, c);
          });
          ctx.fillStyle = grad;
          ctx.fill(path);
          ctx.lineWidth = 0.85;
          ctx.strokeStyle = color("line");
          ctx.stroke(path);
          if (k === 29) {
            ctx.strokeStyle = color("rules");
            ctx.lineWidth = 0.75;
            for (let j = 2; j < 19; j++) {
              ctx.beginPath();
              for (let i = 0; i <= 40; i++) {
                const p = point(0.09 + (i / 40) * 0.82, j / 21);
                if (!i) ctx.moveTo(...p);
                else ctx.lineTo(...p);
              }
              ctx.stroke();
            }
          }
        }
        ctx.restore();
      };
    },
    [isPanel]
  );
  const ref = useVisibleCanvas(createPainter);

  return (
    <canvas
      ref={ref}
      className={styles.art}
      aria-hidden="true"
      onPointerMove={({ currentTarget, clientX, clientY }) => {
        const rect = currentTarget.getBoundingClientRect();
        pointer.current = {
          x: (2 * (clientX - rect.left)) / rect.width - 1,
          y: (2 * (clientY - rect.top)) / rect.height - 1,
        };
      }}
      onPointerLeave={() => {
        pointer.current = { x: 0, y: 0 };
      }}
    />
  );
}
