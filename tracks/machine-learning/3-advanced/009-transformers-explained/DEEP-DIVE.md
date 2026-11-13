# 009 · Deep dive: Transformers explained

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/attention.py` you check with `uv run pytest 3-advanced/009-transformers-explained`, usually after adding a test of your own to `test_lesson.py` (use the `m` fixture, as the existing tests do).

Contents:
1. [Tokenization](#1-tokenization)
2. [Embeddings](#2-embeddings)
3. [Attention](#3-attention)
4. [The causal mask](#4-the-causal-mask)
5. [Positional encoding](#5-positional-encoding)
6. [Cost and the KV cache](#6-cost-and-the-kv-cache)

---

## 1. Tokenization

### The trade-off
A tokenizer chooses the unit the model reads. Every choice trades vocabulary size against sequence length:

| Scheme | Vocabulary | Sequence length | Unknown inputs |
|---|---|---|---|
| Characters (the exercise) | tiny (tens to a few hundred) | long: one token per character | anything outside the vocab fails (`encode` raises `KeyError`) |
| Words | huge (hundreds of thousands), still incomplete | short | every new word, typo or name is unknown |
| Sub-words (BPE, WordPiece, Unigram) | 30k to 200k+ | medium | rare words split into known pieces |
| Bytes | 256 | longest | none |

Attention costs grow with the square of the length (section 6), so short sequences matter. Sub-words are the compromise every production LLM uses.

### How BPE builds its vocabulary
Byte-pair encoding (Sennrich et al., 2016, adapted from a compression algorithm) starts from single symbols and repeats:

1. Count every adjacent pair of symbols in the training corpus.
2. Merge the most frequent pair into a new symbol, and record the merge.
3. Stop when the vocabulary reaches the target size.

To tokenize new text, apply the recorded merges in the same order. GPT-2 runs BPE over **bytes** rather than characters ("byte-level BPE"), so any string, in any language, emoji included, can be encoded: the worst case is one token per byte.

### Consequences you can observe in an LLM
- **Cost depends on language.** English averages roughly 4 characters per token in OpenAI's tokenizers. Languages under-represented in the tokenizer's training data need more tokens for the same text, so they cost more and fit less in the context.
- **Spelling is invisible.** "strawberry" is a few opaque ids. Counting letters, reversing words or rhyming needs memorised facts about tokens.
- **Numbers split oddly.** Digits are grouped by frequency, so `12345` may be `123` + `45`. Arithmetic over such pieces is harder. Some newer tokenizers split numbers into single digits for this reason.
- **Leading spaces are part of the token.** In GPT-2's vocabulary `"cat"` and `" cat"` are different ids. Trailing whitespace in a prompt can change the next token's distribution.
- **The tokenizer is part of the model.** Embeddings are indexed by id, so a model only works with the exact tokenizer it was trained with.

### Special tokens
Real vocabularies reserve ids for markers: end of text, padding, chat-role separators. They are inserted by code, not typed by users. If user text could produce them, a user could forge a "system" turn, which is why tokenizer libraries usually refuse special tokens in raw input unless you allow them.

**Drill:** add `most_frequent_pair(ids: list[int]) -> tuple[int, int]` (count `zip(ids[:-1], ids[1:])` with `collections.Counter`) and `merge(ids, pair, new_id) -> list[int]` (scan left to right; replace each non-overlapping occurrence of `pair` with `new_id`) to `exercise/attention.py`. Test on the classic example `"aaabdaaabac"` with `build_char_vocab` and `encode`: the most frequent pair is `(0, 0)` (that's `"aa"`), and merging it with `new_id=4` gives `[4, 0, 1, 3, 4, 0, 1, 0, 2]`, 9 tokens instead of 11.

---

## 2. Embeddings

### A lookup is a matrix product
`embed(ids, table)` is `table[ids]`. Mathematically it equals `one_hot(ids) @ table`, a linear layer with no bias applied to one-hot inputs. The lookup just skips multiplying by all those zeros. That's also why its gradient is sparse: only the rows of tokens that appeared in the batch get a non-zero gradient.

In PyTorch the table is `nn.Embedding(vocab_size, d)`, initialised from N(0, 1) by default.

### Sizes in practice
The table has `vocab_size × d` parameters. For GPT-2 small (vocabulary 50,257, d = 768) that's about 38.6 million of its roughly 124 million parameters. Large vocabularies make the embedding (and the output layer) a big share of a small model.

### Input and output embeddings
The last layer maps a `d`-vector back to `vocab_size` logits, a matrix of the same shape as the embedding table. Many models **tie** them: the output layer reuses the embedding matrix (transposed), saving those parameters. GPT-2 does this; many larger models don't.

### What "similar vectors" means
Training places tokens used in similar contexts near each other, usually compared by cosine similarity. Two caveats:
- These are **input** embeddings of single tokens, not sentence embeddings. A retrieval system (the ai-engineering track) uses a separate model trained to embed whole passages.
- After the first layer, a token's vector depends on its context. "bank" in "river bank" and "bank account" starts from the same row and ends up somewhere different.

### Gotcha: scale
The original Transformer multiplied embeddings by √d before adding positional encodings, so the learned vectors weren't swamped by the fixed ±1 position values. Implementations differ here, and mixing conventions when porting weights is a classic silent bug.

**Drill:** add a test that checks `m.embed(ids, table)` against two equivalent forms, with `table = rng.normal(size=(5, 3))` and `ids = np.array([2, 0, 2])`: `np.eye(5)[ids] @ table`, and `nn.Embedding.from_pretrained(torch.tensor(table), freeze=False)(torch.tensor(ids))`. Then call `.sum().backward()` on the torch output and assert that `weight.grad` has row 2 equal to 2 (it was used twice), row 0 equal to 1, and rows 1, 3 and 4 all zero.

---

## 3. Attention

### Why √d_k, precisely
If the entries of a query `q` and key `k` are independent with mean 0 and variance 1, then `q · k` is a sum of `d_k` such products, with mean 0 and **variance d_k**. With `d_k = 64` the scores have a standard deviation of 8, the softmax puts nearly all weight on one key, and the gradients through it almost vanish. Dividing by √d_k brings the variance back to 1.

### Multi-head attention
One head produces one weighting per query. Different relations (the previous word, the subject of the sentence, a matching bracket) want different weightings at once. Multi-head attention splits the model width `d_model` into `h` heads of `d_k = d_model / h`:

```
Q, K, V = X Wq, X Wk, X Wv                         # each (T, d_model)
head_i  = attention(Q[:, i-th slice], K[:, i-th slice], V[:, i-th slice])
output  = concat(head_1, ..., head_h) Wo           # (T, d_model)
```

The total cost is about the same as one head of full width. The output projection `Wo` mixes the heads back together.

### The rest of a transformer block
Attention is half of a layer. A GPT-style ("pre-norm") block is:

```
x = x + Attention(LayerNorm(x))
x = x + MLP(LayerNorm(x))        # MLP: Linear(d → 4d), GELU, Linear(4d → d)
```

- **Attention mixes information between positions.** The MLP processes each position on its own. Most of the parameters are in the MLPs.
- **Residual connections** (`x + ...`) let gradients flow straight through a deep stack (lesson 007, section 4).
- **LayerNorm** normalises each position's vector. The original Transformer put it after the residual add ("post-norm"); most modern LLMs put it before ("pre-norm"), which trains more stably when deep.

### PyTorch's mask conventions disagree
This bites everyone once:

| API | Boolean mask `True` means |
|---|---|
| `torch.nn.functional.scaled_dot_product_attention` (PyTorch 2.0+) | this position **may** be attended (same as the exercise) |
| `torch.nn.MultiheadAttention` (`attn_mask`, `key_padding_mask`) | this position is **blocked** |

Pass the exercise's `causal_mask` to `nn.MultiheadAttention` unchanged and you get an anti-causal model that can see *only* the future. Use `~mask`, or `is_causal=True` / `F.scaled_dot_product_attention`, and test it like `test_causal_self_attention_cannot_see_the_future` does.

`F.scaled_dot_product_attention` also picks a fused kernel (FlashAttention or memory-efficient attention) when the hardware and inputs allow, which is why production code calls it instead of writing the three lines by hand.

**Drill:** add `multi_head_attention(X, Wq, Wk, Wv, Wo, n_heads, causal=True)` that projects once, splits the columns of Q, K, V into `n_heads` equal slices, calls your `scaled_dot_product_attention` per head, concatenates and multiplies by `Wo`. Test two things with `T=6, d=8`: with `n_heads=1` it equals `m.self_attention(X, Wq, Wk, Wv) @ Wo`; with `n_heads=2` it matches `nn.MultiheadAttention(8, 2, batch_first=True, dtype=torch.float64)` after you copy `in_proj_weight = concat([Wq.T, Wk.T, Wv.T])`, `out_proj.weight = Wo.T`, zero both biases (inside `torch.no_grad()`), and pass `attn_mask=torch.tensor(~m.causal_mask(6))`.

---

## 4. The causal mask

### Training on every position at once
A causal model is trained to predict token `t+1` from tokens `0..t`, for **every** `t` in the sequence simultaneously. One forward pass over a sequence of length T yields T predictions and T loss terms. The mask is what makes this legal: position `t`'s output can't depend on the answer it's being trained to predict. Without it, the model would learn to copy the next token and be useless at generation time.

| Model family | Mask | Typical use |
|---|---|---|
| Decoder-only (GPT, Llama, Claude) | causal | generating text |
| Encoder-only (BERT) | none (bidirectional) | classification, embeddings, filling in blanks |
| Encoder–decoder (original Transformer, T5) | none in the encoder, causal in the decoder, plus cross-attention from decoder to encoder | translation, summarisation |

### Other masks
- **Padding mask.** Batches pad short sequences to the same length; padded keys must get weight 0. In a batch the final mask is causal AND padding.
- **Sliding window.** Each query sees only the last `w` keys. Cost becomes `T × w` instead of `T²`. Used by Longformer and, in some layers, by several open LLMs. Information still travels further than `w` through stacked layers.
- **Fully masked rows** are a trap. If a query has no allowed key, every score is `-inf`, the max is `-inf`, and `-inf − (-inf)` is NaN. The exercise's `softmax` returns `[nan, nan]` for `[-inf, -inf]`. Real code makes sure every query can see at least one key (with a causal mask, itself).

### Masking is cheap; skipping is cheaper
The exercise computes the full `T × T` score matrix and then throws half of it away. Fused kernels skip the blocks above the diagonal entirely, roughly halving the work of causal attention.

**Drill:** add `sliding_window_mask(T, w)`: `True` where `j <= i` and `j > i - w`. Test that `sliding_window_mask(5, 5)` equals `causal_mask(5)`, that the row sums of `sliding_window_mask(5, 2)` are `[1, 2, 2, 2, 2]`, and (in the style of `test_causal_self_attention_cannot_see_the_future`) that with `w=2` and a random `(6, 8)` input `X`, the output at the last position doesn't change when you rewrite row 0 of `X`.

---

## 5. Positional encoding

### Why sines and cosines
Each pair of columns `(2i, 2i+1)` is a point on a circle rotating with position at angular frequency `ω_i = 1 / 10000^(2i/d)`. The first pair turns about one radian per position; the last pairs turn very slowly. Like the hands of a clock, the fast pairs distinguish nearby positions and the slow pairs distinguish distant ones.

The useful property: moving `k` positions is a fixed **rotation** of each pair:

```
[PE(p+k, 2i)  ]   [cos kω_i   sin kω_i] [PE(p, 2i)  ]
[PE(p+k, 2i+1)] = [−sin kω_i  cos kω_i] [PE(p, 2i+1)]
```

That rotation depends only on `k`, not on `p`. As a consequence, the dot product of two position vectors depends only on their distance:

```
PE(p) · PE(p+k) = Σ_i cos(k · ω_i)
```

### The family of position schemes

| Scheme | How | Used by |
|---|---|---|
| Sinusoidal (the exercise) | add a fixed vector to each embedding | original Transformer |
| Learned absolute | add a learned vector per position (a second embedding table) | BERT, GPT-2 |
| RoPE (rotary) | rotate each pair of Q and K columns by angle `pos · ω_i`, nothing added to X | Llama and many open LLMs |
| ALiBi | add a penalty proportional to distance to the attention scores | BLOOM, among others |

**RoPE in one line of math.** Rotate the query at position `m` by angles `m·ω_i` and the key at position `n` by `n·ω_i`. Rotations preserve length, and the dot product of two rotated vectors depends only on the angle *difference* `(m − n)·ω_i`. So the attention score sees **relative** position directly, which is what language mostly cares about.

### Context length and extrapolation
Learned absolute positions have a hard limit: there is no row for position 2049 if training stopped at 2048. Sinusoidal and rotary encodings produce values for any position, but models still degrade beyond the lengths seen in training, because those angle combinations were never seen. Long-context models use tricks such as rescaling RoPE frequencies plus further training on long sequences. The "lost in the middle" effect (models use the start and end of a long prompt better than the middle) is an observed behaviour of trained models, not a direct consequence of any one encoding.

**Drill:** first add a test that for `pe = m.positional_encoding(50, 16)` and `freq = 1 / 10000 ** (np.arange(0, 16, 2) / 16)`, `pe[p] @ pe[p + 3]` equals `np.cos(3 * freq).sum()` for `p` in `[0, 7, 20]`. Then add `rope(X, base=10000.0)` that rotates each column pair of `X` (shape `(T, d)`) by angle `pos · ω_i`: even column `x1·cos − x2·sin`, odd column `x1·sin + x2·cos`. Test that it preserves each row's norm, and that if a fixed `q` sits at position `a` and a fixed `k` at position `b` (zeros elsewhere), `rope(Q)[a] @ rope(K)[b]` is the same for `(a, b)` = `(5, 2)`, `(15, 12)` and `(25, 22)`.

---

## 6. Cost and the KV cache

### Where the FLOPs go, per layer
For one sequence of length `T`, model width `d` and the usual 4× MLP, counting a multiply-add as 2 FLOPs (forward pass only):

| Part | FLOPs | Grows with |
|---|---|---|
| Q, K, V and output projections | 8·T·d² | T |
| `Q Kᵀ` and `weights @ V` | 4·T²·d | **T²** |
| MLP (d → 4d → d) | 16·T·d² | T |

The quadratic term overtakes the rest (24·T·d²) when `T > 6d`. For a model with d = 4096 that's about 24k tokens. Below that, the MLPs and projections dominate the compute, which is why the README's answer to question 1 says "between 2× and 4×". **Memory** for the naive `T × T` score matrix is the other problem; FlashAttention (Dao et al., 2022) computes exact attention in tiles without ever storing that matrix, so memory grows linearly. It does not reduce the FLOPs.

### Prefill and decode
Generating text has two phases:

1. **Prefill**: run the whole prompt in one parallel pass, like training. Compute-bound. This sets the time to the first token.
2. **Decode**: produce one token at a time. Each step needs Q for the new token only, plus K and V for **all** previous tokens. Because of the causal mask, earlier tokens' K and V never change (Check yourself, question 3), so they are stored: the **KV cache**.

Decode steps are small matrix-vector products that must read all the weights and the whole cache from memory, so they are limited by memory bandwidth, not FLOPs. This is why output tokens are slower and usually priced higher than input tokens.

### KV cache size
Per sequence:

```
bytes = 2 (K and V) × n_layers × n_kv_heads × d_head × T × bytes_per_value
```

For Llama 2 7B (32 layers, 32 heads of size 128, 16-bit values) that's 2 × 32 × 32 × 128 × 2 = 524,288 bytes, **0.5 MiB per token**, or 2 GiB for a 4096-token context. Serve 16 such requests at once and the cache alone is 32 GiB, more than the roughly 13 GB of 16-bit weights. Fixes used in production:

| Technique | Saves | How |
|---|---|---|
| Multi-query / grouped-query attention (MQA, GQA) | cache size | several query heads share one K/V head, so `n_kv_heads` is smaller |
| Paged KV cache (e.g. vLLM's PagedAttention) | wasted memory | allocates the cache in blocks, like virtual memory |
| Quantised KV cache (8-bit or lower) | cache size | fewer bytes per value, small quality cost |
| Prompt (prefix) caching | prefill compute | reuse the cache for a shared prompt prefix across requests; this is what provider "prompt caching" discounts are |

**Drill:** add `attention_with_kv_cache(X, Wq, Wk, Wv)` that processes `X` one row at a time: append `x @ Wk` and `x @ Wv` to growing `K` and `V` arrays, then call `scaled_dot_product_attention(x @ Wq, K, V)` with **no mask** and keep the output row. Test that the stacked rows equal `m.self_attention(X, Wq, Wk, Wv, causal=True)` for a random `(7, 8)` input. Explain in a comment why no mask is needed. Then add `kv_cache_bytes(n_layers, n_kv_heads, d_head, T, bytes_per_value)` and test it returns `2 * 2**30` for `(32, 32, 128, 4096, 2)`.

---

## Further reading
- [Vaswani et al., Attention Is All You Need (2017)](https://arxiv.org/abs/1706.03762)
- [Sennrich, Haddow and Birch, Neural Machine Translation of Rare Words with Subword Units (2016)](https://arxiv.org/abs/1508.07909)
- [Su et al., RoFormer: Enhanced Transformer with Rotary Position Embedding (2021)](https://arxiv.org/abs/2104.09864)
- [Dao et al., FlashAttention (2022)](https://arxiv.org/abs/2205.14135)
- [Kwon et al., Efficient Memory Management for Large Language Model Serving with PagedAttention (2023)](https://arxiv.org/abs/2309.06180)
- [PyTorch: `torch.nn.functional.scaled_dot_product_attention`](https://pytorch.org/docs/stable/generated/torch.nn.functional.scaled_dot_product_attention.html)
- [PyTorch: `torch.nn.MultiheadAttention`](https://pytorch.org/docs/stable/generated/torch.nn.MultiheadAttention.html)
- [Hugging Face: Summary of the tokenizers](https://huggingface.co/docs/transformers/tokenizer_summary)

Back to [the lesson](README.md).
