// Lesson 012: consume a streamed (SSE) AI response and render it as it arrives.
import { useRef, useState, type FormEvent } from "react";

const abortError = () => new DOMException("The operation was aborted.", "AbortError");

/**
 * Read a byte stream as text, calling onText for every decoded piece.
 * - use ONE TextDecoder with { stream: true }: a multi-byte character (é, 你, emoji) can be
 *   split across two network chunks
 * - when `signal` aborts: cancel the reader (this tells the server to stop) and reject
 *   with an AbortError
 * Resolves with the full text when the stream ends.
 */
export async function readTextStream(
  body: ReadableStream<Uint8Array>,
  onText: (text: string) => void,
  signal?: AbortSignal,
): Promise<string> {
  if (signal?.aborted) throw abortError();
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const onAbort = () => void reader.cancel(signal?.reason).catch(() => {});
  signal?.addEventListener("abort", onAbort);

  let full = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (signal?.aborted) throw abortError();
      if (done) break;
      const text = decoder.decode(value, { stream: true });
      if (text) {
        full += text;
        onText(text);
      }
    }
    const rest = decoder.decode(); // flush any buffered partial character
    if (rest) {
      full += rest;
      onText(rest);
    }
    return full;
  } finally {
    signal?.removeEventListener("abort", onAbort);
    reader.releaseLock();
  }
}

export type SSEEvent = { event: string; data: string };

/**
 * Incremental Server-Sent Events parser. Text arrives in arbitrary pieces; push() each one.
 *   - lines end with "\n" or "\r\n"; a line may be split across pushes
 *   - "data: x"  -> append "x" to the event's data (several data lines are joined with "\n")
 *   - "event: y" -> the event's type (default "message")
 *   - lines starting with ":" are comments (keep-alives): ignore
 *   - a blank line ends the event: call onEvent if it had any data, then reset
 *   - one optional space after the colon is removed
 */
export function createSSEParser(onEvent: (e: SSEEvent) => void): { push(text: string): void } {
  let buffer = "";
  let eventType = "";
  let data: string[] = [];

  function processLine(line: string) {
    if (line === "") {
      if (data.length > 0) onEvent({ event: eventType || "message", data: data.join("\n") });
      eventType = "";
      data = [];
      return;
    }
    if (line.startsWith(":")) return;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "data") data.push(value);
    else if (field === "event") eventType = value;
    // "id" and "retry" are part of the spec but not needed here.
  }

  return {
    push(text) {
      buffer += text;
      let newline: number;
      while ((newline = buffer.indexOf("\n")) !== -1) {
        let line = buffer.slice(0, newline);
        if (line.endsWith("\r")) line = line.slice(0, -1);
        buffer = buffer.slice(newline + 1);
        processLine(line);
      }
    },
  };
}

/**
 * Our backend's streaming format (similar to most LLM APIs):
 *   data: {"text":"Hel"}          a piece of the answer
 *   event: error                  the model/server failed mid-stream
 *   data: {"message":"overloaded"}
 *   data: [DONE]                  the end
 *
 * Calls onDelta for each text piece. Rejects with Error(message) on an error event.
 */
export async function streamCompletion(
  res: Response,
  onDelta: (text: string) => void,
  signal?: AbortSignal,
): Promise<void> {
  if (!res.ok || !res.body) throw new Error(`Request failed (${res.status})`);
  let streamError: Error | null = null;

  const parser = createSSEParser(({ event, data }) => {
    if (streamError) return;
    if (event === "error") {
      streamError = new Error((JSON.parse(data) as { message: string }).message);
    } else if (data !== "[DONE]") {
      onDelta((JSON.parse(data) as { text: string }).text);
    }
  });

  await readTextStream(res.body, (text) => parser.push(text), signal);
  if (streamError) throw streamError;
}

type Status = "idle" | "streaming" | "done" | "stopped" | "error";

/**
 * A minimal chat box:
 *   - "Prompt" input + "Ask" button; while streaming, a "Stop" button replaces "Ask"
 *   - the answer renders incrementally in a region labelled "Answer"
 *   - Stop aborts the request; the partial answer stays, and "Stopped" is shown
 *   - failures show role="alert" with the message; partial text stays
 */
export function StreamingChat({ send }: { send: (prompt: string, signal: AbortSignal) => Promise<Response> }) {
  const [prompt, setPrompt] = useState("");
  const [answer, setAnswer] = useState("");
  const [status, setStatus] = useState<Status>("idle");
  const [error, setError] = useState("");
  const controllerRef = useRef<AbortController | null>(null);

  async function ask(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!prompt.trim() || status === "streaming") return;
    const controller = new AbortController();
    controllerRef.current = controller;
    setAnswer("");
    setError("");
    setStatus("streaming");
    try {
      const res = await send(prompt, controller.signal);
      await streamCompletion(res, (delta) => setAnswer((prev) => prev + delta), controller.signal);
      setStatus("done");
    } catch (err) {
      if (controller.signal.aborted) {
        setStatus("stopped");
      } else {
        setError(err instanceof Error ? err.message : String(err));
        setStatus("error");
      }
    }
  }

  function stop() {
    controllerRef.current?.abort();
  }

  const streaming = status === "streaming";
  return (
    <div>
      <form onSubmit={ask}>
        <label htmlFor="prompt">Prompt</label>
        <input id="prompt" value={prompt} onChange={(e) => setPrompt(e.target.value)} />
        {streaming ? (
          <button type="button" onClick={stop}>
            Stop
          </button>
        ) : (
          <button type="submit">Ask</button>
        )}
      </form>
      <section aria-label="Answer" aria-live="polite" aria-busy={streaming}>
        {answer}
      </section>
      {status === "stopped" && <p>Stopped</p>}
      {status === "error" && <p role="alert">Error: {error}</p>}
    </div>
  );
}
