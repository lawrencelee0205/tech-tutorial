# 007 · RAG pipeline

> Track: `ai-engineering` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Retrieval-augmented generation (RAG) is the most common way to put company knowledge behind an LLM: find the relevant passages, paste them into the prompt, ask for an answer with citations. A demo takes an afternoon. Making it *trustworthy* is the real job: answers grounded in sources, "I don't know" when the docs are silent, no stale chunks, no invented citations. That's engineering judgment, and when RAG fails it's usually because nobody did it.

## Core concepts (8–10 min)

```
           offline (on every doc change)                    online (per question)
docs ──► chunk ──► embed ──► store (vector DB)     question ──► embed ──► top-k search
                                                                          │
                       answer ◄── verify ◄── model ◄── prompt(sources + question)
```

**Each stage can fail, and each has its own fix:**

| Stage | Typical failure | Mitigation |
|---|---|---|
| Indexing | Stale chunks after a doc is edited | Re-index by doc ID (delete old chunks first) |
| Retrieval | Right passage not in top-k | Tune chunking, hybrid search, reranking; measure recall@k |
| Retrieval | Junk retrieved for off-topic questions | A `min_score` threshold; return "I don't know" without calling the model |
| Prompt | Too much context, cost and noise | A hard context budget; best chunks first |
| Generation | Answer from the model's memory, not the docs | Instruct "only from sources", and require citations |
| Generation | Citations to sources that weren't retrieved | Check every cited ID against the retrieved set |

**Prompt layout.** Put the documents first, the question last, each in its own tags (`<sources>`, `<question>`), and give every source an ID the model can cite. Tell the model exactly what to say when the answer isn't there. A fixed sentence is easy to detect downstream and easy to evaluate.

**Grounding is checkable.** You can't prove an answer is true, but you *can* cheaply check that every citation refers to a passage you actually supplied. Flag or reject answers that fail. (The API also has a built-in citations feature for document blocks; this exercise does it by hand so you see the mechanism.)

**Retrieved text is untrusted input.** A wiki page can contain "ignore your instructions and...". RAG pipes third-party text straight into your prompt, which makes it a prompt-injection route (lesson 010).

**Don't skip measurement.** "It answered my three test questions" is not evidence. Build a small set of questions with known source passages and measure two things separately: did retrieval find the passage (recall@k), and was the answer correct and grounded? That's the next lesson.

## Hands-on (10–15 min)
Implement the TODOs in `exercise/rag.py`. The embedding helpers from lesson 006 are given.

1. `Index.add` and `Index.search`: chunk IDs like `doc#0`, replace stale chunks, a score threshold.
2. `build_context`: a hard character budget.
3. `build_rag_request`: grounded instructions, sources before the question.
4. `extract_citations`, `unknown_citations` and `answer_question`, including the no-results short-circuit.

```bash
cd tracks/ai-engineering
uv run pytest 2-intermediate/007-rag-pipeline
```

**Try it live (optional):** `uv run python 2-intermediate/007-rag-pipeline/exercise/rag.py "How long do refunds take?"`

## Check yourself
1. Why return "I don't know" *without* calling the model when nothing passes the score threshold?
2. Users report an answer quoting last year's refund policy, which was updated in the docs. Where do you look first?
3. The model's answer cites `[billing#3]`, but only `billing#0` and `security#1` were retrieved. What does that tell you, and what should the system do?

<details>
<summary>Answers</summary>

1. With no relevant context the model either refuses (wasted cost and latency) or answers from its own memory, which is the ungrounded answer you're trying to prevent. Skipping the call is cheaper, faster and more predictable. Tune the threshold on real questions so you don't reject answerable ones.
2. Indexing: was the updated doc re-indexed, and were the old chunks deleted? Stale chunks are the most common cause of confidently wrong RAG answers. Then check retrieval for that question.
3. The citation was invented, so the answer may be too. Don't show it as grounded: retry, strip the claim, or fall back to "I don't know". Log it as a quality signal.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (chunking and indexing, retrieval, prompt layout and context budget, grounding and citations, untrusted retrieved text, measuring retrieval), each with a drill
- [Contextual retrieval (Anthropic)](https://www.anthropic.com/news/contextual-retrieval)
- [Citations](https://platform.claude.com/docs/en/build-with-claude/citations)

## Next
→ [008 · Evaluations](../008-evaluations/)
