// Lesson 009: the small tools behind most frontend performance fixes.
import { useState } from "react";

// --- Debounce: wait until the input goes quiet ---------------------------------

export type Debounced<A extends unknown[]> = ((...args: A) => void) & { cancel(): void };

/**
 * Call `fn` only after `ms` have passed without another call; use the latest arguments.
 * Typical use: search-as-you-type (one request after the user stops typing).
 */
export function debounce<A extends unknown[]>(fn: (...args: A) => void, ms: number): Debounced<A> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const debounced = (...args: A) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      timer = undefined;
      fn(...args);
    }, ms);
  };
  debounced.cancel = () => {
    clearTimeout(timer);
    timer = undefined;
  };
  return debounced;
}

// --- Throttle: at most once per interval ----------------------------------------

/**
 * Call `fn` at most once every `ms`. The first call runs immediately (leading edge);
 * calls during the wait are collapsed into ONE trailing call with the latest arguments.
 * Typical use: scroll / resize / mousemove handlers.
 */
export function throttle<A extends unknown[]>(fn: (...args: A) => void, ms: number): (...args: A) => void {
  let lastRun = -Infinity;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let pending: A | undefined;

  return (...args: A) => {
    const remaining = ms - (Date.now() - lastRun);
    if (remaining <= 0 && timer === undefined) {
      lastRun = Date.now();
      fn(...args);
      return;
    }
    pending = args;
    if (timer === undefined) {
      timer = setTimeout(() => {
        timer = undefined;
        lastRun = Date.now();
        const a = pending!;
        pending = undefined;
        fn(...a);
      }, Math.max(remaining, 0));
    }
  };
}

// --- Memoize the last call ------------------------------------------------------

/**
 * Cache the result for the most recent arguments (compared with Object.is).
 * This is the idea behind React's useMemo and React.memo: skip work when inputs are unchanged.
 */
export function memoizeOne<A extends unknown[], R>(fn: (...args: A) => R): (...args: A) => R {
  let lastArgs: A | undefined;
  let lastResult: R;
  return (...args: A) => {
    if (lastArgs && lastArgs.length === args.length && args.every((a, i) => Object.is(a, lastArgs![i]))) {
      return lastResult;
    }
    lastResult = fn(...args);
    lastArgs = args;
    return lastResult;
  };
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
  const totalHeight = itemCount * itemHeight;
  const first = Math.floor(scrollTop / itemHeight);
  const last = Math.ceil((scrollTop + viewportHeight) / itemHeight);
  const start = Math.max(0, Math.min(itemCount, first - overscan));
  const end = Math.min(itemCount, Math.max(0, last + overscan));
  return { start, end, offsetY: start * itemHeight, totalHeight };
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
