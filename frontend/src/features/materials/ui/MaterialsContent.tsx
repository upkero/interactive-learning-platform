"use client";

import type { KeyboardEvent } from "react";
import { useMaterials } from "@/entities/document";
import { useTranslations } from "next-intl";
import { useRouter, useSearchParams } from "@/shared/i18n/navigation-client";
import { DocumentList } from "./DocumentList";
import { QuotaCard } from "./QuotaCard";
import styles from "./MaterialsContent.module.css";

const FILTERS = [
  { value: "all", labelKey: "filterAll" },
  { value: "mine", labelKey: "filterMine" },
  { value: "shared", labelKey: "filterShared" },
] as const;

type Filter = (typeof FILTERS)[number]["value"];

export function MaterialsContent({
  renderShareAction,
}: {
  renderShareAction?: (
    documentId: string,
    className: string,
    title: string
  ) => React.ReactNode;
}) {
  const t = useTranslations("materials");
  const searchParams = useSearchParams();
  const router = useRouter();
  const mine = useMaterials("mine").data;
  const shared = useMaterials("shared").data;
  const total =
    mine && shared
      ? new Set([...mine, ...shared].map(({ document_id }) => document_id)).size
      : undefined;
  const counts = { all: total, mine: mine?.length, shared: shared?.length };

  const filterValue = searchParams.get("filter");
  const currentFilter =
    filterValue === "mine" || filterValue === "shared" ? filterValue : "all";

  function changeFilter(filter: Filter) {
    const params = new URLSearchParams(searchParams.toString());
    params.set("filter", filter);
    router.push(`/materials?${params.toString()}`, { scroll: false });
  }

  function handleTabKey(
    event: KeyboardEvent<HTMLButtonElement>,
    index: number
  ) {
    const last = FILTERS.length - 1;
    let next: number;
    switch (event.key) {
      case "ArrowRight":
        next = index === last ? 0 : index + 1;
        break;
      case "ArrowLeft":
        next = index === 0 ? last : index - 1;
        break;
      case "Home":
        next = 0;
        break;
      case "End":
        next = last;
        break;
      default:
        return;
    }
    event.preventDefault();
    event.currentTarget.parentElement
      ?.querySelectorAll<HTMLButtonElement>('[role="tab"]')
      [next]?.focus();
    changeFilter(FILTERS[next].value);
  }

  return (
    <section
      className={styles.container}
      aria-labelledby="materials-collection"
    >
      <h2 className={styles.heading} id="materials-collection">
        {t("collection")}
        {total !== undefined && (
          <span aria-hidden="true">{String(total).padStart(2, "0")}</span>
        )}
      </h2>
      <div className={styles.toolbar}>
        <div
          className={styles.filterTabs}
          aria-label={t("filterLabel")}
          role="tablist"
        >
          {FILTERS.map(({ value, labelKey }, index) => (
            <button
              key={value}
              type="button"
              role="tab"
              aria-selected={currentFilter === value}
              aria-controls={`panel-${value}`}
              id={`tab-${value}`}
              tabIndex={currentFilter === value ? 0 : -1}
              className={styles.filterTab}
              onClick={() => {
                changeFilter(value);
              }}
              onKeyDown={(event) => {
                handleTabKey(event, index);
              }}
            >
              {t(labelKey)}
              {counts[value] !== undefined && (
                <sup aria-hidden="true">{counts[value]}</sup>
              )}
            </button>
          ))}
        </div>
        <div className={styles.summary}>
          <QuotaCard />
          <span className={styles.order}>
            <span aria-hidden="true">↓ </span>
            {t("recentlyUpdated")}
          </span>
        </div>
      </div>
      {FILTERS.map(({ value }) => (
        <div
          key={value}
          role="tabpanel"
          id={`panel-${value}`}
          aria-labelledby={`tab-${value}`}
          tabIndex={0}
          hidden={currentFilter !== value}
        >
          {currentFilter === value && (
            <DocumentList scope={value} renderShareAction={renderShareAction} />
          )}
        </div>
      ))}
    </section>
  );
}
