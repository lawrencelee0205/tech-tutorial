import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TARGET } from "../../load";
import type { SSEEvent } from "./solution/streaming";

const m: typeof import("./solution/streaming") = await import(`./${TARGET}/streaming.tsx`);

/** A fake network body: the test decides when each chunk arrives. No real API involved. */
function fakeStream() {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const state = { cancelled: false };
  const stream = new ReadableStream<Uint8Array>({
    start(c) {
      controller = c;
    },
    cancel() {
      state.cancelled = true;
    },
  });
  const encoder = new TextEncoder();
  return {
    stream,
    state,
    pushText: (s: string) => controller.enqueue(encoder.encode(s)),
    pushBytes: (bytes: number[]) => controller.enqueue(new Uint8Array(bytes)),
    close: () => controller.close(),
  };
}

const sse = (text: string) => `data: ${JSON.stringify({ text })}\n\n`;
const tick = () => new Promise((r) => setTimeout(r, 0));

describe("readTextStream", () => {
  test("emits text as chunks arrive and resolves with the whole text", async () => {
    const f = fakeStream();
    const seen: string[] = [];
    const done = m.readTextStream(f.stream, (t) => seen.push(t));
    f.pushText("Hello, ");
    await tick();
    expect(seen).toEqual(["Hello, "]); // incremental: before the stream ends
    f.pushText("world");
    f.close();
    await expect(done).resolves.toBe("Hello, world");
    expect(seen.join("")).toBe("Hello, world");
  });

  test("handles a multi-byte character split across chunks", async () => {
    const f = fakeStream();
    const done = m.readTextStream(f.stream, () => {});
    // "café" in UTF-8: 63 61 66 C3 A9; the é is split in two chunks
    f.pushBytes([0x63, 0x61, 0x66, 0xc3]);
    f.pushBytes([0xa9]);
    f.close();
    await expect(done).resolves.toBe("café");
  });

  test("abort cancels the stream and rejects with AbortError", async () => {
    const f = fakeStream();
    const controller = new AbortController();
    const done = m.readTextStream(f.stream, () => {}, controller.signal);
    f.pushText("partial");
    await tick();
    controller.abort();
    await expect(done).rejects.toMatchObject({ name: "AbortError" });
    expect(f.state.cancelled).toBe(true); // tells the server to stop generating (and billing)
  });
});

describe("createSSEParser", () => {
  function collect(chunks: string[]) {
    const events: SSEEvent[] = [];
    const p = m.createSSEParser((e) => events.push(e));
    chunks.forEach((c) => p.push(c));
    return events;
  }

  test("parses data events; default type is message", () => {
    expect(collect(["data: hello\n\ndata: world\n\n"])).toEqual([
      { event: "message", data: "hello" },
      { event: "message", data: "world" },
    ]);
  });

  test("events and lines can be split anywhere across chunks", () => {
    expect(collect(["da", "ta: hel", "lo\n", "\nevent: er", "ror\ndata: x\n", "\n"])).toEqual([
      { event: "message", data: "hello" },
      { event: "error", data: "x" },
    ]);
  });

  test("joins multi-line data, ignores comments, handles \\r\\n, waits for the blank line", () => {
    expect(collect([": keep-alive\r\ndata: a\r\ndata: b\r\n\r\ndata: incomplete\n"])).toEqual([
      { event: "message", data: "a\nb" },
    ]);
  });

  test("removes only one space after the colon", () => {
    expect(collect(["data:no-space\n\ndata:  two\n\n"])).toEqual([
      { event: "message", data: "no-space" },
      { event: "message", data: " two" },
    ]);
  });
});

describe("streamCompletion", () => {
  const response = (body: string, status = 200) =>
    new Response(body, { status, headers: { "Content-Type": "text/event-stream" } });

  test("emits text deltas until [DONE]", async () => {
    const deltas: string[] = [];
    await m.streamCompletion(response(sse("Hel") + sse("lo") + "data: [DONE]\n\n"), (d) => deltas.push(d));
    expect(deltas).toEqual(["Hel", "lo"]);
  });

  test("rejects on an error event, after emitting what came before", async () => {
    const deltas: string[] = [];
    const body = sse("Partial") + 'event: error\ndata: {"message":"overloaded"}\n\n';
    await expect(m.streamCompletion(response(body), (d) => deltas.push(d))).rejects.toThrow("overloaded");
    expect(deltas).toEqual(["Partial"]);
  });

  test("rejects on a non-2xx response", async () => {
    await expect(m.streamCompletion(response("rate limited", 429), () => {})).rejects.toThrow("429");
  });
});

describe("<StreamingChat>", () => {
  function setup() {
    const f = fakeStream();
    let signal!: AbortSignal;
    const send = vi.fn(async (_prompt: string, s: AbortSignal) => {
      signal = s;
      return new Response(f.stream, { headers: { "Content-Type": "text/event-stream" } });
    });
    render(<m.StreamingChat send={send} />);
    return { f, send, getSignal: () => signal, user: userEvent.setup() };
  }

  test("renders the answer incrementally, then finishes", async () => {
    const { f, send, user } = setup();
    await user.type(screen.getByLabelText("Prompt"), "Explain SSE");
    await user.click(screen.getByRole("button", { name: "Ask" }));
    expect(send).toHaveBeenCalledWith("Explain SSE", expect.anything());

    const answer = screen.getByRole("region", { name: "Answer" });
    expect(answer).toHaveAttribute("aria-busy", "true");

    await act(async () => {
      f.pushText(sse("Server-Sent "));
      await tick();
    });
    expect(answer).toHaveTextContent("Server-Sent"); // visible before the stream ends

    await act(async () => {
      f.pushText(sse("Events stream text.") + "data: [DONE]\n\n");
      f.close();
      await tick();
    });
    expect(answer).toHaveTextContent("Server-Sent Events stream text.");
    expect(answer).toHaveAttribute("aria-busy", "false");
    expect(screen.getByRole("button", { name: "Ask" })).toBeInTheDocument();
  });

  test("Stop cancels the stream and keeps the partial answer", async () => {
    const { f, user, getSignal } = setup();
    await user.type(screen.getByLabelText("Prompt"), "Write a long essay");
    await user.click(screen.getByRole("button", { name: "Ask" }));
    await act(async () => {
      f.pushText(sse("Once upon"));
      await tick();
    });

    await user.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(screen.getByText("Stopped")).toBeInTheDocument());
    expect(getSignal().aborted).toBe(true);
    expect(f.state.cancelled).toBe(true);
    expect(screen.getByRole("region", { name: "Answer" })).toHaveTextContent("Once upon");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument(); // stopping is not an error
  });

  test("shows an error from the stream", async () => {
    const { f, user } = setup();
    await user.type(screen.getByLabelText("Prompt"), "hi");
    await user.click(screen.getByRole("button", { name: "Ask" }));
    await act(async () => {
      f.pushText('event: error\ndata: {"message":"model overloaded"}\n\n');
      f.close();
      await tick();
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Error: model overloaded");
  });
});
