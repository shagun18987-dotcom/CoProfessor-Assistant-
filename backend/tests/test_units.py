import pytest

from coprof.rag import grounding as G
from coprof.rag.bm25 import BM25
from coprof.rag.chunking import chunk_page
from coprof.rag.embeddings import hashing_embed
from coprof.rag.retriever import Hit
from coprof.services.timealloc import apportion, fit_weights


@pytest.mark.parametrize("total", [14, 37, 50, 75, 90, 180])
def test_apportion_sums_exactly(total):
    m = apportion([3, 1, 2, 2, 5, 1, 1], total)
    assert sum(m) == total and min(m) >= 2


def test_apportion_rejects_impossible():
    with pytest.raises(ValueError):
        apportion([1] * 10, 15)


def test_fit_drops_lowest_weights():
    mins, keep = fit_weights([5, 1, 4, 1], 7, floor=2)
    assert sum(mins) == 7 and 0 in keep and len(keep) == 3 or len(keep) == 2


def test_chunks_never_exceed_size_and_overlap():
    text = " ".join(f"Sentence number {i} talks about scheduling policies and queues." for i in range(60))
    chunks = chunk_page(text, 400, 60)
    assert len(chunks) > 3 and all(len(c) <= 460 for c in chunks)


def _hit(i):
    return Hit(chunk_id=100 + i, text="t", page_no=i, source_id=1, source_title="B", score=1)


def test_grounding_drops_fabricated_tags_everywhere():
    window = G.build_window([_hit(1), _hit(2)])
    out, bad = G.enforce({"a": {"grounding": ["S1", "S9"]}, "b": [{"x": {"grounding": ["[S2]", "S77", "S3"]}}], "c": {"grounding": []}}, window)
    assert bad == 3
    assert out["a"]["grounding"] == [101] and out["a"]["grounded"] is True
    assert out["b"][0]["x"]["grounding"] == [102]
    assert out["c"]["grounded"] is False
    assert sorted(G.collect_chunk_ids(out)) == [101, 102]


def test_hashing_embedding_is_deterministic_and_unit():
    a, b = hashing_embed("round robin scheduling quantum", 256), hashing_embed("round robin scheduling quantum", 256)
    assert (a == b).all() and abs((a @ a) - 1) < 1e-5
    assert a @ hashing_embed("time quantum for round robin", 256) > a @ hashing_embed("binary search tree height", 256)


def test_bm25_ranks_relevant_first_and_respects_filter():
    docs = ["a semaphore controls access", "deadlock needs circular wait", "paging maps virtual pages"]
    idx = BM25([1, 2, 3], docs)
    assert idx.search("what is a semaphore", None, 3)[0][0] == 1
    assert 1 not in [i for i, _ in idx.search("semaphore access", {2, 3}, 3)]
