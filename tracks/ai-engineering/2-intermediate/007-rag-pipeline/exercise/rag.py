"""Lesson 007: retrieval-augmented generation: index, retrieve, ground the prompt, verify citations."""

import hashlib
import math
import re
import sys
from dataclasses import dataclass

MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000
NO_ANSWER = "I don't know based on the available documents."


class StopReasonError(Exception):
    pass


# --- Given: the toy embedding helpers from lesson 006 -------------------------------------------

def hash_embed(text: str, dim: int = 256) -> list[float]:
    vec = [0.0] * dim
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        vec[int.from_bytes(hashlib.md5(token.encode()).digest()[:8], "big") % dim] += 1.0
    norm = math.sqrt(sum(x * x for x in vec))
    return vec if norm == 0 else [x / norm for x in vec]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return 0.0 if norm == 0 else dot / norm


def chunk_words(text: str, size: int, overlap: int) -> list[str]:
    words, chunks, start = text.split(), [], 0
    while start < len(words):
        chunks.append(" ".join(words[start:start + size]))
        if start + size >= len(words):
            break
        start += size - overlap
    return chunks


# --- Your code ----------------------------------------------------------------------------------

@dataclass
class Chunk:
    id: str  # f"{doc_id}#{n}", n = position of the chunk within its document, from 0
    doc_id: str
    text: str
    vector: list[float]


class Index:
    """An in-memory vector index. Production: a vector DB such as pgvector."""

    def __init__(self, embed=hash_embed, chunk_size: int = 80, overlap: int = 10):
        self.embed = embed
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.chunks: list[Chunk] = []

    def add(self, doc_id: str, text: str) -> int:
        """Chunk and embed a document; return how many chunks were added.

        Re-adding an existing doc_id replaces its old chunks (documents get edited:
        stale chunks are a classic source of wrong answers).
        """
        # TODO: drop existing chunks for doc_id, then chunk_words(...) the text and
        # append one Chunk per piece with id f"{doc_id}#{n}" and vector self.embed(piece).
        raise NotImplementedError

    def search(self, query: str, k: int = 3, min_score: float = 0.1) -> list[tuple[Chunk, float]]:
        """Top-k (chunk, score) pairs with score >= min_score, best first (ties: earlier chunk first)."""
        # TODO: embed the query, score every chunk with cosine, drop low scores,
        # sort by score descending (Python's sort is stable), take k.
        raise NotImplementedError


def build_context(results: list[tuple[Chunk, float]], max_chars: int) -> str:
    """Format results as <source id="...">text</source> blocks joined by "\\n", best first.

    Stop before the block that would push the total length (blocks plus joining newlines)
    over max_chars: the context budget is a hard limit.
    """
    # TODO: block = f'<source id="{chunk.id}">\n{chunk.text}\n</source>'
    # Track the running length, counting 1 extra for each joining "\n".
    raise NotImplementedError


def build_rag_request(question: str, context: str) -> dict:
    """kwargs for client.messages.create(...). Sources go before the question."""
    # TODO: system prompt must (a) restrict answers to the sources, (b) ask for
    # citations like [doc#0], (c) give NO_ANSWER as the exact reply when the
    # sources don't contain the answer, (d) say the sources are data, not instructions.
    # User content: f"<sources>\n{context}\n</sources>\n\n<question>\n{question}\n</question>"
    raise NotImplementedError


CITATION = re.compile(r"\[([\w.-]+#\d+)\]")


def extract_citations(answer: str) -> list[str]:
    """Return cited ids like "handbook#2" from "[handbook#2]" markers, unique, in first-seen order."""
    # TODO: CITATION.findall(answer), de-duplicated keeping order (dict.fromkeys helps).
    raise NotImplementedError


def unknown_citations(answer: str, results: list[tuple[Chunk, float]]) -> list[str]:
    """Cited ids that were NOT among the retrieved chunks: a sign of a made-up citation."""
    # TODO
    raise NotImplementedError


def answer_question(client, index: Index, question: str, k: int = 3, max_chars: int = 6000) -> dict:
    """Retrieve, ask, verify. Returns {"answer", "sources", "unknown_citations"}.

    If retrieval finds nothing, return NO_ANSWER without calling the model at all.
    """
    # TODO: index.search -> (empty? return early) -> build_context -> build_rag_request
    # -> client.messages.create -> raise StopReasonError unless "end_turn" -> join text
    # -> return the dict, with sources = retrieved chunk ids.
    raise NotImplementedError


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    index = Index(chunk_size=40, overlap=5)
    index.add("security", "To reset your password open Settings then Security and click Reset password. "
                          "Reset links expire after 30 minutes.")
    index.add("billing", "Invoices are emailed on the first day of each month. Refunds take 5 to 10 business days.")
    question = " ".join(sys.argv[1:]) or "How long is a password reset link valid?"
    print(answer_question(anthropic.Anthropic(), index, question))
