"use client";

import { useCallback, useId } from "react";
import type { MaterialOut } from "@/entities/document";
import { meshes, projection, staticMeshes } from "../lib/coverGeometry";
import { useVisibleCanvas } from "../lib/useVisibleCanvas";
import styles from "./DocumentList.module.css";

const palettes = [
  styles.lilac,
  styles.peach,
  styles.sage,
  styles.sand,
  styles.blue,
  styles.rose,
];

export function DocumentCover({ doc }: { doc: MaterialOut }) {
  const pattern = useId();
  const seed = Array.from(doc.document_id).reduce(
    (hash, char) => (Math.imul(hash, 31) + char.charCodeAt(0)) >>> 0,
    0
  );
  const palette = seed % palettes.length;
  const kind = palette % meshes.length;
  const makePainter = useCallback(
    (canvas: HTMLCanvasElement) => {
      const card = canvas.closest("article");
      const cover = canvas.parentElement;
      const hover = matchMedia("(hover: hover)");
      let phase = (seed % 31) * 2.39;
      let response = 0;
      return (
        pen: CanvasRenderingContext2D,
        width: number,
        height: number,
        _elapsed: number,
        delta: number,
        reduced: boolean
      ) => {
        if (reduced) return;
        const engaged =
          (hover.matches && card?.matches(":hover")) ||
          card?.matches(":focus-within");
        response +=
          (Number(Boolean(engaged)) - response) * (1 - Math.exp(-delta * 3));
        phase += delta * (0.48 + 0.38 * response);
        const project = projection(kind, phase, 1 + 0.28 * response);
        const scale = Math.max(width / 418, height / 150);
        pen.translate((width - 418 * scale) / 2, (height - 150 * scale) / 2);
        pen.scale(scale, scale);
        pen.strokeStyle = getComputedStyle(canvas).color;
        pen.lineWidth = 0.92;
        for (const line of meshes[kind]) {
          pen.beginPath();
          line.forEach((point, index) => {
            const [x, y] = project(point, index);
            if (index === 0) pen.moveTo(x, y);
            else pen.lineTo(x, y);
          });
          pen.stroke();
        }
        cover?.classList.add(styles.moving);
      };
    },
    [seed, kind]
  );
  const ref = useVisibleCanvas(makePainter);

  return (
    <div className={`${styles.cover} ${palettes[palette]}`}>
      <svg aria-hidden="true" viewBox="0 0 418 150" preserveAspectRatio="xMidYMid slice">
        <defs>
          <pattern
            id={pattern}
            width="9"
            height="9"
            patternUnits="userSpaceOnUse"
          >
            <circle cx="2" cy="2" r=".65" fill="currentColor" opacity=".32" />
          </pattern>
        </defs>
        <rect width="418" height="150" fill={`url(#${pattern})`} />
        <g
          className={styles.figure}
          stroke="currentColor"
          strokeWidth=".92"
          fill="none"
        >
          {staticMeshes[kind].map((path, index) => (
            <path key={index} d={path} />
          ))}
        </g>
      </svg>
      <canvas ref={ref} aria-hidden="true" />
      <span className={styles.format}>{doc.source_type.toUpperCase()}</span>
    </div>
  );
}
