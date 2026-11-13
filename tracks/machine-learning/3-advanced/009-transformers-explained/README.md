# 009 · Transformers explained

> Track: `machine-learning` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Every LLM you'll call from a backend is a stack of the block you'll build today. Knowing what's inside explains behaviour you'll otherwise find mysterious: why cost and latency grow with context length, why models miscount letters (they see tokens, not characters), why "lost in the middle" happens, and why a KV cache makes generation fast. You don't need to train one to reason about all that, but you do need to have seen the mechanism.

## Core concepts (8–10 min)

```
"the cat"  →  tokens [464, 3797]  →  embeddings (T, d)  +  positions (T, d)
          →  [ attention → MLP ] × N layers  →  logits over vocab for the next token
```

**Tokenization.** Text becomes integer ids. Real models use sub-word schemes (BPE): common words are one token, rare words split into pieces. Today you'll build a character tokenizer, the simplest possible version. Consequence: the model never "sees" letters inside a multi-character token.

**Embeddings.** A learned table of shape `(vocab_size, d)`; a token's vector is just `table[id]`. Training moves related tokens' vectors closer together.

**Attention.** Each position asks a question (query), every position advertises what it has (key) and what it will hand over (value):

```
scores  = Q @ Kᵀ / √d_k        # (T, T): how relevant is token j to token i?
weights = softmax(scores)      # each row sums to 1
output  = weights @ V          # each token becomes a weighted mix of the others
```

The `√d_k` keeps scores from growing with dimension; without it softmax saturates into near one-hot weights and gradients vanish. Q, K, V are linear projections of the same input `X` ("self"-attention), and multi-head attention runs several of these in parallel with different projections.

**Causal mask.** A language model predicting token *i+1* must not look at tokens after *i*. Set those scores to `-inf` before the softmax so their weight is exactly 0. That one lower-triangular matrix is the difference between GPT (causal) and BERT (bidirectional).

**Positional encoding.** Attention is a weighted average over a *set*: shuffle the tokens and the outputs just shuffle along. "dog bites man" = "man bites dog". Adding a position-dependent vector to each embedding breaks that symmetry. You'll implement the original sinusoidal version; modern models use variants like RoPE, same purpose.

**Cost.** The score matrix is `T × T`, so attention's compute and memory grow **quadratically** with context length. That's the root of context-window pricing and limits.

## Hands-on (10–15 min)
Implement `exercise/attention.py` in numpy (the tests compare against PyTorch's built-in attention):

1. `build_char_vocab`, `encode`, `decode`, `embed`.
2. `positional_encoding`.
3. `softmax` (stable), `causal_mask`, `scaled_dot_product_attention`, `self_attention`.

```bash
cd tracks/machine-learning
uv run pytest 3-advanced/009-transformers-explained
```

Read the last two tests: they *prove* that the causal mask hides the future, and that attention is blind to order until you add positions.

## Check yourself
1. Doubling the context from 4k to 8k tokens roughly does what to attention's cost?
2. Why do LLMs struggle to count the r's in "strawberry"?
3. During generation, why can the model cache K and V for earlier tokens instead of recomputing them (the "KV cache")?

<details>
<summary>Answers</summary>

1. Roughly quadruples it: the score matrix is T × T. (The MLP part only doubles, so the total is somewhere between 2× and 4×.)
2. The model sees tokens like `str` + `aw` + `berry`, not individual characters, so letter-level facts must be memorised rather than read off the input.
3. With a causal mask, earlier tokens can't attend to later ones, so their keys and values never change when new tokens are appended. Each new step only computes Q, K, V for the newest token.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (tokenization, embeddings, attention, the causal mask, positional encoding, cost and the KV cache), each with a drill
- [The Illustrated Transformer (Jay Alammar)](https://jalammar.github.io/illustrated-transformer/)
- [Andrej Karpathy: Let's build GPT from scratch (video)](https://www.youtube.com/watch?v=kCc8FmEb1nY)
- [Attention Is All You Need (2017)](https://arxiv.org/abs/1706.03762)

## Next
→ [010 · Fine-tuning basics](../010-fine-tuning-basics/)
