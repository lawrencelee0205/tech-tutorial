// Lesson 009: the small tools behind most frontend performance fixes.
import { useState } from "react";

// --- Debounce: wait until the input goes quiet ---------------------------------

export type Debounced<A extends unknown[]> = ((...args: A) => void) & { cancel(): void };

/**
 * Call `fn` only after `ms` have passed without another call; use the latest arguments.
 * Typical use: search-as-you-type (one request after the user stops typing).
 */
export function debounce<A extends unknown[]>(fn: (...args: A) => void, ms: number): Debounced<A> {
  // TODO: keep one timer in the closure. Each call: clearTimeout(timer) and start a new
  // setTimeout that calls fn(...args) after `ms`. Attach a .cancel() that clears the timer:
  //   const debounced = (...args: A) => { ... };
  //   debounced.cancel = () => { ... };
  //   return debounced;
  void fn;
  void ms;
  throw new Error("TODO: debounce");
}

// --- Throttle: at most once per interval ----------------------------------------

/**
 * Call `fn` at most once every `ms`. The first call runs immediately (leading edge);
 * calls during the wait are collapsed into ONE trailing call with the latest arguments.
 * Typical use: scroll / resize / mousemove handlers.
 */
export function throttle<A extends unknown[]>(fn: (...args: A) => void, ms: number): (...args: A) => void {
  // TODO: remember `lastRun` (Date.now() of the last real call), a trailing `timer`
  // and the `pending` (latest) args.
  //   - if at least `ms` passed since lastRun and no timer is waiting: run now
  //   - otherwise store the args as pending; if no timer yet, schedule one for the
  //     remaining time that runs fn(...pending) and updates lastRun
  // (Tests use vi.useFakeTimers(), which also fakes Date.now().)
  void fn;
  void ms;
  throw new Error("TODO: throttle");
}

// --- Memoize the last call ------------------------------------------------------

/**
 * Cache the result for the most recent arguments (compared with Object.is).
 * This is the idea behind React's useMemo and React.memo: skip work when inputs are unchanged.
 */
export function memoizeOne<A extends unknown[], R>(fn: (...args: A) => R): (...args: A) => R {
  // TODO: keep lastArgs and lastResult. If the new args have the same length and every
  // arg is Object.is-equal to the last ones, return lastResult; else call fn and store.
  void fn;
  throw new Error("TODO: memoizeOne");
}

// --- Virtualization math --------------------------------------------------------

export type RangeInput = {
  scrollTop: number;
  viewportHeight: number;
  itemHeight: number;
  itemCount: number;
  /** Extra rows rendered above and below the viewport so fast scrolling doesn't show gaps. */
  overscan?: number;
};

export type Range = {
  /** First index to render (inclusive). */
  start: number;
  /** Last index to render (exclusive). */
  end: number;
  /** How far down to shift the rendered rows: start * itemHeight. */
  offsetY: number;
  /** Height of the full list, so the scrollbar looks right. */
  totalHeight: number;
};

/** Which rows of a fixed-height list are visible? Only those get rendered. */
export function visibleRange({ scrollTop, viewportHeight, itemHeight, itemCount, overscan = 0 }: RangeInput): Range {
  // TODO:
  //   first visible row = floor(scrollTop / itemHeight)
  //   last visible row  = ceil((scrollTop + viewportHeight) / itemHeight)   (exclusive)
  //   widen both by `overscan`, then clamp to [0, itemCount]
  //   offsetY = start * itemHeight; totalHeight = itemCount * itemHeight
  void scrollTop;
  void viewportHeight;
  void itemHeight;
  void itemCount;
  void overscan;
  throw new Error("TODO: visibleRange");
}

/** A minimal virtualized list built on visibleRange. (Given.) */
export function VirtualList({
  items,
  itemHeight,
  height,
  overscan = 3,
}: {
  items: string[];
  itemHeight: number;
  height: number;
  overscan?: number;
}) {
  const [scrollTop, setScrollTop] = useState(0);
  const { start, end, offsetY, totalHeight } = visibleRange({
    scrollTop,
    viewportHeight: height,
    itemHeight,
    itemCount: items.length,
    overscan,
  });

  return (
    <div
      data-testid="viewport"
      style={{ height, overflowY: "auto" }}
      onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}
    >
      <div style={{ height: totalHeight, position: "relative" }}>
        <ul aria-label="Items" style={{ transform: `translateY(${offsetY}px)`, margin: 0 }}>
          {items.slice(start, end).map((item, i) => (
            <li key={start + i} style={{ height: itemHeight }}>
              {item}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
