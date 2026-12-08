import styles from "./PartCover.module.css";

export function PartCover({ index }: { index: number }) {
  return (
    <span className={styles.cover} data-color={index % 3} aria-hidden="true">
      {String(index + 1).padStart(2, "0")}
    </span>
  );
}
