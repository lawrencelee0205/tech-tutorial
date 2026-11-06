# 012 · Streaming AI responses in a UI

> Track: `frontend` · Level: advanced · Time: ~35 min

## Why it matters (2 min)
An LLM answer can take 10–30 seconds to finish, but the first words are ready in under a second. Streaming them is the difference between a UI that feels alive and one that looks broken. It's also where everything in this track comes together: fetch and cancellation (003), effects-style cleanup (006), your own backend as a proxy (007), performance (009), accessibility (010) and deterministic tests (011). A Stop button that actually stops generation saves real money, and getting that right is an engineering judgment, not boilerplate.

## Core concepts (8–10 min)

**Never call the model API from the browser.** Your API key would be visible to every user. The browser calls *your* backend (auth, rate limits, prompt assembly), which calls the model with streaming on and relays the stream:

```
browser ──POST /api/chat──► your backend ──stream: true──► model API
   ◄── text/event-stream ──      ◄──────── SSE events ────────
```

**`res.body` is a `ReadableStream` of bytes.** Read it chunk by chunk instead of `await res.json()`:

```ts
const reader = res.body.getReader();
const decoder = new TextDecoder();
for (;;) {
  const { done, value } = await reader.read();      // value: Uint8Array, arbitrary size
  if (done) break;
  render(decoder.decode(value, { stream: true })); // stream: true keeps half a "é" for the next chunk
}
```

Chunk boundaries are arbitrary: they can split a UTF-8 character, a line or an event. Your code must buffer.

**Server-Sent Events (SSE)** is the usual wire format. It's plain text: `field: value` lines, events separated by a blank line:

```
data: {"text":"Hel"}

data: {"text":"lo"}

event: error
data: {"message":"overloaded"}

: keep-alive comment

data: [DONE]
```

The browser's `EventSource` only supports GET without custom headers, so for `POST` with a body and an `Authorization` header you parse SSE yourself on top of `fetch`, as here. Model APIs use the same idea with richer events; for example, Anthropic's Messages API sends `content_block_delta` events whose `delta.text` holds the next piece. Your backend can translate those into a simpler format for the UI, as this lesson assumes.

**Cancellation end to end.** The Stop button calls `controller.abort()`. That rejects the pending `fetch`/`read`, and `reader.cancel()` closes the connection, which lets your backend notice and cancel the upstream model request (no more tokens billed). "Stopped by user" is not an error: keep the partial answer and don't show an alert.

**Rendering incrementally.**
- Append with a functional update, `setAnswer(prev => prev + delta)`, since many updates arrive between renders.
- Very fast streams can trigger hundreds of renders a second; batch deltas per animation frame if profiling shows it matters (lesson 009).
- For accessibility, mark the answer region `aria-busy="true"` while streaming. Be careful with `aria-live` on fast streams: announcing every token is noise. Many apps announce only when the answer completes.
- Render model output as text (React escapes it) or through a sanitizing Markdown renderer, never via `dangerouslySetInnerHTML` on raw output (lesson 001).

## Hands-on (10–15 min)
In `exercise/streaming.tsx`, implement:

1. `readTextStream`: read bytes, decode with `{ stream: true }`, support abort.
2. `createSSEParser`: an incremental parser that copes with events split anywhere.
3. `streamCompletion`: glue the two together and handle `[DONE]` and `error` events.
4. `stop()` in `StreamingChat` (the rest of the component is given).

```bash
cd tracks/frontend
npx vitest run 3-advanced/012-streaming-ai-responses-in-a-ui
```

Done = all tests pass. The tests build a fake `ReadableStream` and push chunks by hand (no API key or network needed); see `fakeStream()` in `lesson.test.tsx`. Stuck for 10+ minutes? Look at `solution/`.

Bonus (end to end): add a `/api/chat` endpoint to a backend from the [ai-engineering track](../../../ai-engineering/) that streams the model's answer as SSE in the format above, and point `StreamingChat`'s `send` at it with `fetch("/api/chat", { method: "POST", body, signal })`.

## Check yourself
1. Why `decoder.decode(value, { stream: true })` and not `new TextDecoder().decode(value)` per chunk?
2. The user clicks Stop. List what should happen, from the button to the model provider.
3. Why does the SSE parser keep a buffer between `push()` calls?

<details>
<summary>Answers</summary>

1. A multi-byte UTF-8 character can be split across two chunks. A fresh decoder per chunk turns each half into a replacement character (`�`); one decoder with `stream: true` holds the partial bytes until the rest arrives.
2. `controller.abort()` → the pending read rejects and `reader.cancel()` closes the HTTP connection → the UI keeps the partial text and shows "Stopped" (not an error) → your backend sees the client disconnect and cancels its upstream streaming request, so the provider stops generating and billing.
3. Network chunks don't respect line or event boundaries; a chunk can end mid-line (`"da"` + `"ta: hello"`). The parser only processes complete lines and keeps the remainder for the next push.

</details>

## Go deeper (optional)
- [MDN: Using readable streams](https://developer.mozilla.org/en-US/docs/Web/API/Streams_API/Using_readable_streams)
- [MDN: Using server-sent events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events)
- [MDN: TextDecoder.decode (`stream` option)](https://developer.mozilla.org/en-US/docs/Web/API/TextDecoder/decode)
- [HTML spec: parsing an event stream](https://html.spec.whatwg.org/multipage/server-sent-events.html#event-stream-interpretation)
- [Anthropic docs: Streaming messages](https://platform.claude.com/docs/en/build-with-claude/streaming)

## Next
That's the end of the frontend track. You can now build, test and ship a UI for your own backends and AI features, end to end. Pick a project that combines a backend lesson with this track, and build it for real. Back to the [track overview](../../README.md).
