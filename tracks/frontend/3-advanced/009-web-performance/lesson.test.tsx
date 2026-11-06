import { fireEvent, render, screen, within } from "@testing-library/react";
import { TARGET } from "../../load";

const m: typeof import("./solution/perf") = await import(`./${TARGET}/perf.tsx`);

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("debounce", () => {
  test("calls once, after the input goes quiet, with the latest args", () => {
    const fn = vi.fn();
    const search = m.debounce(fn, 300);
    search("r");
    vi.advanceTimersByTime(100);
    search("re");
    vi.advanceTimersByTime(100);
    search("react");
    vi.advanceTimersByTime(299);
    expect(fn).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(fn).toHaveBeenCalledTimes(1);
    expect(fn).toHaveBeenCalledWith("react");
  });

  test("cancel() drops the pending call", () => {
    const fn = vi.fn();
    const d = m.debounce(fn, 100);
    d();
    d.cancel();
    vi.advanceTimersByTime(1000);
    expect(fn).not.toHaveBeenCalled();
  });
});

describe("throttle", () => {
  test("leading call runs immediately; a burst collapses into one trailing call", () => {
    const fn = vi.fn();
    const onScroll = m.throttle(fn, 100);
    onScroll(1);
    expect(fn).toHaveBeenLastCalledWith(1);

    onScroll(2);
    onScroll(3);
    vi.advanceTimersByTime(50);
    onScroll(4);
    expect(fn).toHaveBeenCalledTimes(1);

    vi.advanceTimersByTime(50); // 100ms after the first call
    expect(fn).toHaveBeenCalledTimes(2);
    expect(fn).toHaveBeenLastCalledWith(4); // latest args win
  });

  test("never runs more than once per interval during a long burst", () => {
    const fn = vi.fn();
    const t = m.throttle(fn, 100);
    for (let ms = 0; ms < 1000; ms += 10) {
      t(ms);
      vi.advanceTimersByTime(10);
    }
    vi.advanceTimersByTime(200);
    expect(fn.mock.calls.length).toBeGreaterThanOrEqual(10);
    expect(fn.mock.calls.length).toBeLessThanOrEqual(11);
  });

  test("runs immediately again after a quiet period", () => {
    const fn = vi.fn();
    const t = m.throttle(fn, 100);
    t("a");
    vi.advanceTimersByTime(500);
    t("b");
    expect(fn).toHaveBeenCalledTimes(2);
    expect(fn).toHaveBeenLastCalledWith("b");
  });
});

describe("memoizeOne", () => {
  test("skips recomputation for the same args, recomputes when they change", () => {
    const expensive = vi.fn((items: number[], min: number) => items.filter((n) => n >= min));
    const filter = m.memoizeOne(expensive);
    const items = [1, 5, 10];

    const a = filter(items, 5);
    const b = filter(items, 5);
    expect(b).toBe(a); // same reference: React.memo children won't re-render
    expect(expensive).toHaveBeenCalledTimes(1);

    filter(items, 1);
    expect(expensive).toHaveBeenCalledTimes(2);
    filter([1, 5, 10], 1); // equal contents, new array -> recompute (reference equality)
    expect(expensive).toHaveBeenCalledTimes(3);
  });
});

describe("visibleRange", () => {
  const base = { viewportHeight: 300, itemHeight: 30, itemCount: 10_000 };

  test("at the top", () => {
    expect(m.visibleRange({ ...base, scrollTop: 0 })).toEqual({ start: 0, end: 10, offsetY: 0, totalHeight: 300_000 });
  });

  test("scrolled to the middle, partially visible rows included", () => {
    // rows 100..110 are (partly) visible when scrollTop = 3015
    expect(m.visibleRange({ ...base, scrollTop: 3015 })).toEqual({
      start: 100,
      end: 111,
      offsetY: 3000,
      totalHeight: 300_000,
    });
  });

  test("overscan widens the range but is clamped to the list", () => {
    expect(m.visibleRange({ ...base, scrollTop: 0, overscan: 5 })).toMatchObject({ start: 0, end: 15 });
    expect(m.visibleRange({ ...base, scrollTop: 3000, overscan: 5 })).toMatchObject({ start: 95, end: 115, offsetY: 2850 });
    expect(m.visibleRange({ ...base, scrollTop: 299_700, overscan: 5 })).toMatchObject({ start: 9985, end: 10_000 });
  });

  test("short lists", () => {
    expect(m.visibleRange({ ...base, itemCount: 3, scrollTop: 0, overscan: 2 })).toEqual({
      start: 0,
      end: 3,
      offsetY: 0,
      totalHeight: 90,
    });
  });
});

describe("<VirtualList>", () => {
  test("renders only the visible rows of 10,000 and follows the scroll position", () => {
    const items = Array.from({ length: 10_000 }, (_, i) => `Row ${i}`);
    render(<m.VirtualList items={items} itemHeight={30} height={300} overscan={2} />);
    const rows = () => within(screen.getByRole("list", { name: "Items" })).getAllByRole("listitem");

    expect(rows()).toHaveLength(12); // 10 visible + 2 overscan below
    expect(rows()[0]).toHaveTextContent("Row 0");

    fireEvent.scroll(screen.getByTestId("viewport"), { target: { scrollTop: 30_000 } });
    expect(rows()[0]).toHaveTextContent("Row 998");
    expect(rows()).toHaveLength(14);
  });
});
