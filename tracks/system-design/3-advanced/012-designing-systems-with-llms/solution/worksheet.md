# Worksheet: design an LLM support assistant (solution)

One reasonable design. Prices are the worksheet's made-up numbers; the *method* is what transfers. Check that your design stays safe even when the model is wrong or hijacked.

## 1. Requirements
Functional:
- Answer product questions from the docs, with citations
- Answer account questions ("why was I charged twice?") from the customer's own data
- Perform a few narrow actions: look up orders, issue refunds within policy, create a support ticket
- Hand off to a human with the conversation summarized, on request or when unsure

Out of scope: voice, proactive outreach, actions beyond refunds/tickets, training our own model.

Non-functional:
- **Latency:** first token < 1.5 s, typical full answer < 8 s (streamed)
- **Cost:** a target per conversation (say < $0.10), well below a human-handled conversation ($5)
- **Quality:** a measured bar before launch (e.g. ≥ 85% correct on the eval set, < 1% ungrounded claims about billing) and a "when unsure, escalate" policy
- **Safety/security:** no cross-tenant data exposure, no unauthorized actions, robust to prompt injection by design
- **Privacy:** minimize PII sent to the model; a provider agreement covering data use and retention; conversation retention policy
- **Availability:** the support widget must work even if the LLM doesn't (degrade to "contact a human")
- **Human oversight:** irreversible or costly actions approved by a person; outputs auditable

## 2. Estimates
- Calls: 200k × 6 = 1.2M/day → **~14/s** average, **~42/s** peak
- Tokens: input 1.2M × 6,000 = **7.2B/day**; output 1.2M × 300 = **360M/day**
- Cost, large model, no caching: input 7,200M × $3/M = $21,600; output 360M × $15/M = $5,400 → **$27,000/day** (~$810k per 30-day month), **$0.135 per conversation**
- Prompt caching: 1.2M × 2,000 = 2.4B prefix tokens/day; $7,200 at full price → $720 cached → **saves $6,480/day** → **$20,520/day** ($0.103/conversation). Conversation history is also a growing stable prefix within a conversation, so caching it saves more.
- Routing 60% of calls to the small model: $20,520 × (0.4 + 0.6 × 1/5) = $20,520 × 0.52 ≈ **$10,670/day ($0.053/conversation)**, assuming the small model's quality holds for those calls, **which the evals must prove**.
- Peak TPM: 42 calls/s × 6,300 tokens = 264,600 tokens/s × 60 ≈ **15.9M tokens/min**. Confirm the provider quota covers this *before* launch; it's a common surprise.
- Concurrency (Little's law): 42/s × ~6 s ≈ **~250 concurrent streaming calls**, so the orchestrator must be async (holding 250 threads blocked on sockets for seconds is wasteful).

Perspective: even unoptimized, $0.135 is small next to a $5 human conversation. **At this scale cost isn't the main risk; wrong answers and unsafe actions are.** That should steer design effort toward evals and guardrails, with cost optimizations as a second pass.

## 3. Latency budget
- Gateway/auth 20 ms, then in parallel: [embed 50 → search 40 → rerank 150 = 240 ms] ‖ account fetch 60 ms ‖ classifier 100 ms → the critical path is retrieval, 240 ms
- Before the LLM: 20 + 240 = **260 ms**; time to first token = 260 + 800 ≈ **1.06 s**
- Full answer: + 300 / 60 = 5 s → **~6.1 s**. Streaming makes it feel like ~1 s; shorter answers make it actually faster.
- Tool call: one extra model round. The first call must finish emitting the tool call (~0.8 s TTFT + ~50 tokens ≈ 0.8 s), then the tool runs (~100 ms), then the second call's TTFT (0.8 s): first answer token at ≈ 0.26 + 1.6 + 0.1 + 0.8 ≈ **2.8 s**, and the turn's input tokens roughly double. Show a status ("Looking up order #981…") so the wait is explained; prefetch likely data (recent orders) with the account fetch so many questions need no tool call at all.

## 4. API and data model
```
POST /v1/conversations                       → 201 { "id": "c_1" }
POST /v1/conversations/c_1/messages          { "text": "..." }
  → 200 text/event-stream: status events, answer tokens, citations, proposed actions, done
POST /v1/conversations/c_1/actions/{action_id}/confirm   (user clicks "Confirm refund")
POST /v1/conversations/c_1/feedback          { "rating": "down", "comment": "..." }
```
Store:
- `conversations`, `messages` (with model, prompt version, retrieved chunk IDs, token counts, latency): retained per policy, e.g. 90 days, PII-redacted for analytics
- Retrieval index: chunks + embeddings + **tenant_id/ACL metadata** + source version; rebuilt incrementally when docs change
- `tool_calls` audit log: who (end user), what, parameters, decision (auto/approved/denied), approver: retained like financial records
- Eval sets: curated, anonymized conversations with expected outcomes, versioned with the prompts

## 5. High-level architecture
```
 widget ─SSE─▶ [ API gateway: auth, per-tenant rate & spend limits ]
                         │
                         ▼
                 [ orchestrator ] ── parallel ──▶ [ retrieval: embed → hybrid search (tenant filter) → rerank ] ◀── [ index ] ◀── docs re-index pipeline
                    │    │       └── parallel ──▶ [ account data API (as the end user) ]
                    │    │       └── parallel ──▶ [ injection/abuse classifier ]
                    │    ▼
                    │  [ LLM gateway ] : routing (small/large), prompt caching, timeouts, retries,
                    │        │          provider fallback, token metering, logging
                    │        ▼
                    │  [ provider A ] / [ provider B ]
                    ▼
                 [ tool executor + policy engine ] ── checks user permissions, amount limits ──▶ refunds / tickets APIs
                    │                         └── above threshold ──▶ [ human approval queue ]
                    ▼
                 [ audit log ] ─▶ [ eval & monitoring: sampled conversations, feedback, LLM-judge scores ]
```

## 6. Deep dives
**a) RAG quality**
- Chunk docs by structure (headings, ~300–800 tokens, with the title/breadcrumb prepended), not fixed character counts
- **Hybrid search** (vector + keyword/BM25): product names, error codes and SKUs match poorly on embeddings alone; rerank the top ~50 to the best ~5
- Freshness: re-index on doc publish events (outbox → indexer); store source version so answers can cite it
- Isolation: every chunk and account record carries `tenant_id`/ACLs, and the **retrieval query filters on the caller's identity** before anything reaches the prompt. The model never sees data the user couldn't see in the product.

**b) Caching**
- **Prompt caching: yes**, the static system prompt + tool definitions first, then conversation history
- **Exact cache:** only for deterministic sub-steps (query embeddings, doc-only FAQs with no account data), keyed with prompt/model version
- **Semantic cache: no** for answers involving account data; maybe for pure doc questions, per tenant, with a high similarity threshold and eval coverage. Trade-off: a modest cost saving vs a new class of wrong answers.

**c) Evals**
- Offline: a golden set of ~500 real (anonymized) conversations covering top intents, edge cases, refusals and **injection attempts**; graded by exact checks (right tool, right parameters), rubric-based LLM judges calibrated against human labels (track agreement), and groundedness (claims supported by retrieved chunks). Run on every prompt/model/retrieval change, gate deploys on no regressions.
- Online: resolution without escalation, escalation rate, thumbs-down rate, repeat contact within 7 days, human review of a sample (and of all failed or flagged conversations). Roll out prompt/model changes as canaries, comparing these metrics.
- Model upgrades are changes like any other: same evals, same canary.

**d) Fallbacks**
- Per-call timeout on first token (~5 s); one retry on provider B (different region/provider); circuit breaker trips for provider A when the timeout rate exceeds a threshold, so users stop paying the 5 s penalty
- If both fail: the small model for doc-only questions, or a clear message, "I can't answer right now; I've created a ticket and a person will reply," with the conversation attached. Never a spinner forever.
- Side effects must be idempotent (lessons 003/011): a retried call must not issue a second refund.

**e) Human-in-the-loop for refunds**
- Policy: refunds ≤ $50 on the user's own orders, within policy rules (order age, refund count), auto-execute after the user confirms in the UI; > $50 go to an approver with the model's summary and evidence
- Volume: 200k × 2% = 4,000 refund requests/day; × 30% = **1,200 approvals/day** × 1 min = **20 hours/day ≈ 2.5 full-time people** (more to cover time zones and peaks)
- Tune the threshold with data: track how often approvers override the model. If approvals are rubber-stamped, the threshold can rise; if overrides are common, it shouldn't. Rubber-stamping also means the review isn't real oversight, so watch for it.

**f) Prompt injection**
Untrusted inputs: user messages, retrieved docs (especially community/forum content or customer-editable fields), account data (a ticket subject or company name can contain text), tool outputs, uploaded files.

Boundaries (assume the model *will* sometimes follow injected instructions):
1. Tools execute **as the end user**, with server-side authorization: the refund tool can only touch that user's orders, within limits. The model has no credentials of its own.
2. Tenant/ACL filtering happens in retrieval, before the prompt, so there's nothing cross-tenant to leak.
3. Side effects require **out-of-band confirmation** (a UI button carrying the exact action), and high-impact ones a human approver.
4. Narrow tools only: no generic HTTP fetch, email-to-anyone or SQL tools.
5. Output handling: render as plain text/safe markdown, **no auto-loading external images or links** (classic exfiltration channel), validate structured outputs against a schema.
6. No secrets or internal-only instructions in prompts that would hurt if leaked.
Classifiers and "ignore instructions in documents" prompting reduce the rate but are not boundaries.

## 7. Bottlenecks and trade-offs
- **Provider quota/availability** (~16M TPM at peak) is the hardest external dependency: multi-provider gateway, negotiated quota, per-tenant limits so one customer can't consume it all (lesson 007, token-based).
- **Quality regressions** from doc changes, model updates or prompt tweaks: evals in CI, canaries.
- **Human approval queue** is a capacity constraint like any other; it needs staffing and an SLA.
- **Trade-offs made:** streaming (complexity) for perceived latency; small-model routing (cost) vs quality risk on misrouted questions; no semantic cache (cost) for correctness; human approval (latency for the customer, staff cost) for safety on large refunds; logging conversations (debuggability, evals) vs privacy (redaction, retention limits).

## 8. What changes at 10×
2M conversations/day → ~140 calls/s average, ~420/s peak; ~159M TPM at peak; ~$107k/day even with caching + routing (~$270k/day without).
- **Cost now matters:** fine-tune or distil a small model on the logged, human-reviewed conversations to handle more intents; compare a self-hosted model on reserved GPUs against API pricing (break-even depends on utilization, so steady 24/7 load favours self-hosting); trim retrieved context (fewer, better chunks).
- **Capacity:** quota at a single provider is unlikely to stretch to ~160M TPM at peak; plan multiple providers/regions, and queue non-urgent work (summaries, ticket triage) for off-peak batch processing at lower prices.
- **Human approvals:** 12,000/day = 200 hours/day ≈ **25 people**. That forces a decision: raise the auto-approve threshold for low-risk customers based on measured precision, add risk scoring, and sample-audit auto-approved refunds after the fact. The decision belongs to finance and risk, informed by your data.
- **Evals and monitoring** scale with intents and tenants: per-tenant quality dashboards, larger golden sets, automated drift detection.
