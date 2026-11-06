# Worksheet: design an LLM support assistant

Prompt: *"Add an AI assistant to our B2B SaaS product's support widget. It should answer questions from our documentation and the customer's own account data, and handle simple requests such as issuing refunds, escalating to a human when needed."*

Given by the "interviewer" when you ask (all prices are made-up round numbers for practice):
- **200k conversations/day**, **6 user turns** each; one main LLM call per turn. Peak = 3× average.
- Per call: **2,000** tokens of static system prompt + tool definitions, **~4,000** tokens of retrieved docs + account data + history + question (**6,000 input** in total), **300 output** tokens
- Large model: **$3 per 1M input tokens, $15 per 1M output tokens**. Cached input (prompt caching) costs **10%** of the input price. A small model costs **1/5** of the large model's prices.
- Large model: time to first token **0.8 s**, generation **60 tokens/s**
- Pipeline steps before the LLM: gateway/auth 20 ms, query embedding 50 ms, hybrid search 40 ms, reranking 150 ms, account-data fetch 60 ms, injection/abuse classifier 100 ms
- A human-handled support conversation costs about **$5**
- **2%** of conversations ask for a refund; **30%** of those are above $50

## 1. Requirements (5 min)
Functional:

Out of scope:

Non-functional (latency, cost per conversation, quality bar, safety, privacy, availability):

## 2. Estimates (8 min)
LLM calls per second (average, peak):

Input and output tokens per day:

Cost per day and per conversation with the large model, no caching:

Savings per day from prompt-caching the 2,000-token static prefix (ignore cache-write cost):

Cost per day if 60% of calls are routed to the small model (on top of caching):

Peak tokens per minute you need from the provider:

Concurrent in-flight LLM calls at peak (each takes ~6 s):

## 3. Latency budget (3 min)
Which pipeline steps can run in parallel? Time to first token for the user, and time to the complete answer:

What happens to latency when the model decides to call a tool (e.g. look up an order) before answering?

## 4. API and data model (3 min)
The client-facing API (hint: streaming):

What do you store, and for how long? (conversations, retrieval index, eval data, tool-call audit log)

## 5. High-level architecture (5 min)
```



```

## 6. Deep dives (10 min)
**a) RAG quality.** How do you chunk, search and keep the index fresh? How do you make sure customer A's data never reaches customer B's prompt?

**b) Caching.** Which of prompt caching, exact caching and semantic caching do you use, and where?

**c) Evals.** How do you know the assistant is good *before* shipping a prompt or model change, and *after*?

**d) Fallbacks.** The model provider has a partial outage: 30% of calls time out. What does the user see?

**e) Human-in-the-loop for refunds.** Where's the threshold, how many approvals per day does it create, and what does that cost in staff time (assume 1 minute per approval)?

**f) Prompt injection.** List the untrusted inputs, then the boundaries that make a hijacked model harmless.

## 7. Bottlenecks and trade-offs (3 min)

## 8. What changes at 10× (2 min)
2M conversations/day:
