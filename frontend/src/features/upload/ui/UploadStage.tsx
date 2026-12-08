import type { ComponentPropsWithoutRef, ReactNode } from "react";
import { useFormatter } from "next-intl";
import styles from "./UploadStage.module.css";

export type UploadFileDetails = Pick<File, "name" | "size">;

export function UploadFileSize({ size }: { size: number }) {
  const format = useFormatter();
  const mebibyte = 1024 ** 2;
  const [value, unit] =
    size >= mebibyte
      ? [size / mebibyte, "MiB"]
      : size >= 1024
        ? [size / 1024, "KiB"]
        : [size, "B"];

  return (
    <>
      {format.number(value, { maximumFractionDigits: 1 })} {unit}
    </>
  );
}

type UploadStageProps = ComponentPropsWithoutRef<"div"> & {
  state?: "idle" | "selected" | "working" | "settled";
  children: ReactNode;
};

export function UploadStage({
  state = "idle",
  children,
  className,
  ...props
}: UploadStageProps) {
  return (
    <div
      {...props}
      className={[styles.stage, className].filter(Boolean).join(" ")}
      data-stage={state}
    >
      <div className={styles.art} aria-hidden="true">
        <div className={styles.stack}>
          <div className={styles.leaf} />
          <div className={styles.leaf} />
          <div className={styles.leaf} />
        </div>
      </div>
      <div className={styles.copy}>{children}</div>
    </div>
  );
}
