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
  // TODO:
  // 1. Already aborted? throw abortError().
  // 2. const reader = body.getReader(); const decoder = new TextDecoder();
  // 3. On signal "abort": reader.cancel(signal.reason) (ignore its promise's errors).
  // 4. Loop: const { done, value } = await reader.read();
  //      if the signal is aborted now -> throw abortError()
  //      if done -> break
  //      text = decoder.decode(value, { stream: true }); add to `full`, call onText(text)
  //    After the loop, decoder.decode() (no args) flushes leftovers: add/emit those too.
  // 5. finally: removeEventListener and reader.releaseLock().
  void body;
  void onText;
  void abortError;
  throw new Error("TODO: readTextStream");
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
  // TODO: keep `buffer`, `eventType` and `data: string[]` in the closure.
  // push(text): buffer += text; while the buffer contains "\n", cut off one line
  // (strip a trailing "\r") and handle it:
  //   ""            -> if data.length: onEvent({ event: eventType || "message", data: data.join("\n") }); reset
  //   ":..."        -> comment, ignore
  //   "field: value" -> split at the FIRST colon, drop one leading space from value;
  //                    "data" -> data.push(value), "event" -> eventType = value
  // Whatever is left in the buffer is an incomplete line: wait for the next push.
  void onEvent;
  return {
    push() {
      throw new Error("TODO: createSSEParser");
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
  // TODO:
  // - !res.ok or no res.body -> throw new Error(`Request failed (${res.status})`)
  // - make a parser whose onEvent:
  //     event "error"  -> remember new Error(JSON.parse(data).message) (stop emitting after it)
  //     data "[DONE]"  -> ignore
  //     otherwise      -> onDelta(JSON.parse(data).text)
  // - await readTextStream(res.body, text => parser.push(text), signal)
  // - then throw the remembered error, if any
  void res;
  void onDelta;
  void signal;
  throw new Error("TODO: streamCompletion");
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
    // TODO: abort the in-flight request. ask() already turns that into status "stopped".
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
