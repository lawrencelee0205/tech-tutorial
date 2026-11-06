import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TARGET } from "../../load";
import type { Fetcher, User } from "./solution/useFetch";

const m: typeof import("./solution/useFetch") = await import(`./${TARGET}/useFetch.tsx`);

/** A promise you resolve or reject by hand, so tests control the order of responses. */
function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

/** A fetcher whose calls are recorded and answered manually. */
function controlledFetcher<T>() {
  const calls: { key: string; signal: AbortSignal; d: ReturnType<typeof deferred<T>> }[] = [];
  const fetcher = vi.fn((key: string, signal: AbortSignal) => {
    const d = deferred<T>();
    calls.push({ key, signal, d });
    return d.promise;
  });
  return { fetcher, calls };
}

describe("useFetch", () => {
  test("null key: idle and no request", () => {
    const { fetcher } = controlledFetcher<string>();
    const { result } = renderHook(() => m.useFetch(null, fetcher));
    expect(result.current.status).toBe("idle");
    expect(fetcher).not.toHaveBeenCalled();
  });

  test("loading, then success", async () => {
    const { fetcher, calls } = controlledFetcher<string>();
    const { result } = renderHook(() => m.useFetch("a", fetcher));
    expect(result.current.status).toBe("loading");
    expect(calls[0].key).toBe("a");

    await act(async () => calls[0].d.resolve("data for a"));
    expect(result.current).toMatchObject({ status: "success", data: "data for a" });
  });

  test("loading, then error; reload tries again", async () => {
    const { fetcher, calls } = controlledFetcher<string>();
    const { result } = renderHook(() => m.useFetch("a", fetcher));
    await act(async () => calls[0].d.reject(new Error("boom")));
    expect(result.current.status).toBe("error");
    if (result.current.status === "error") expect(result.current.error.message).toBe("boom");

    act(() => result.current.reload());
    expect(result.current.status).toBe("loading");
    expect(fetcher).toHaveBeenCalledTimes(2);
    await act(async () => calls[1].d.resolve("ok"));
    expect(result.current).toMatchObject({ status: "success", data: "ok" });
  });

  test("race condition: a slow old response never overwrites a newer one", async () => {
    const { fetcher, calls } = controlledFetcher<string>();
    const { result, rerender } = renderHook(({ k }) => m.useFetch(k, fetcher), { initialProps: { k: "a" } });
    rerender({ k: "b" });
    expect(calls.map((c) => c.key)).toEqual(["a", "b"]);

    await act(async () => calls[1].d.resolve("B"));
    await act(async () => calls[0].d.resolve("A (stale)"));
    expect(result.current).toMatchObject({ status: "success", data: "B" });
  });

  test("aborts the old request on key change and on unmount", () => {
    const { fetcher, calls } = controlledFetcher<string>();
    const { rerender, unmount } = renderHook(({ k }) => m.useFetch(k, fetcher), { initialProps: { k: "a" } });
    rerender({ k: "b" });
    expect(calls[0].signal.aborted).toBe(true);
    expect(calls[1].signal.aborted).toBe(false);
    unmount();
    expect(calls[1].signal.aborted).toBe(true);
  });

  test("a new fetcher identity (inline arrow) does not refetch", () => {
    const { fetcher } = controlledFetcher<string>();
    const { rerender } = renderHook(() => m.useFetch("a", (k, s) => fetcher(k, s)));
    rerender();
    rerender();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});

describe("<UserCard>", () => {
  const ada: User = { id: "1", name: "Ada Lovelace", email: "ada@example.com" };

  test("idle state", () => {
    render(<m.UserCard userId={null} fetchUser={vi.fn()} />);
    expect(screen.getByText("Pick a user")).toBeInTheDocument();
  });

  test("shows loading, then the user", async () => {
    const fetchUser: Fetcher<User> = () => new Promise((r) => setTimeout(() => r(ada), 10));
    render(<m.UserCard userId="1" fetchUser={fetchUser} />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    expect(await screen.findByRole("heading", { name: "Ada Lovelace" })).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  test("shows an error with a working Retry button", async () => {
    const user = userEvent.setup();
    const fetchUser = vi
      .fn<Fetcher<User>>()
      .mockRejectedValueOnce(new Error("503 Service Unavailable"))
      .mockResolvedValueOnce(ada);
    render(<m.UserCard userId="1" fetchUser={fetchUser} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load user: 503 Service Unavailable");

    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Ada Lovelace" })).toBeInTheDocument());
  });
});
