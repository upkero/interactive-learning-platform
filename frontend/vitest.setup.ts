import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

// Polyfill for HTMLDialogElement in jsdom (which doesn't support showModal/close)
if (
  typeof HTMLDialogElement !== "undefined" &&
  !HTMLDialogElement.prototype.showModal
) {
  HTMLDialogElement.prototype.showModal = vi.fn(function (
    this: HTMLDialogElement
  ) {
    this.open = true;
    this.dispatchEvent(new Event("show"));
  });
  HTMLDialogElement.prototype.close = vi.fn(function (
    this: HTMLDialogElement,
    returnValue?: string
  ) {
    this.open = false;
    this.returnValue = returnValue ?? "";
    this.dispatchEvent(new Event("close"));
  });
}

afterEach(cleanup);
