"""
Unit tests for the knowledge-graph layer.

Scope: PURE logic only — name normalization, dedup keys, LLM-output parsing, and
RRF fusion. No database or Ollama is required, so these run in plain CI.

Run:  cd backend && pytest tests/test_knowledge_graph.py -v
"""

import pytest

from app.services.graph_extractor import (
    normalize_name, canonical_key, display_name, parse_extraction,
)
from app.services.pgvector_store import PgVectorStore
from app.services.graph_maintenance import compute_health_score


# ── Normalization & dedup ────────────────────────────────

def test_normalize_strips_punctuation_and_case():
    assert normalize_name("  Dr.  Praveen   BANSAL!! ") == "dr. praveen bansal"


@pytest.mark.parametrize("variant", [
    "IT Department",
    "Information Technology Department",
    "Dept. of IT",
    "department of information technology",
])
def test_department_aliases_collapse_to_one_key(variant):
    """All surface forms of the IT department must share one canonical key."""
    expected = canonical_key("Information Technology Department")
    assert canonical_key(variant) == expected
    assert expected != ""


def test_canonical_key_is_order_independent():
    assert canonical_key("Machine Learning Lab") == canonical_key("Lab of Machine Learning")


def test_different_entities_have_different_keys():
    assert canonical_key("Computer Science Engineering") != canonical_key("Civil Engineering")


def test_display_name_is_readable():
    assert display_name("information technology department") == "Information Technology Department"


def test_empty_name_is_safe():
    assert canonical_key("") == ""
    assert canonical_key("   ") == ""


# ── Extraction parsing / validation ──────────────────────

def test_parse_clean_json():
    raw = '{"entities":[{"name":"Dr. X","type":"faculty"}],' \
          '"relationships":[{"source":"Dr. X","target":"Artificial Intelligence","type":"teaches","confidence":0.9}]}'
    # NB: relationship target must also be an extracted entity → add it.
    raw = '{"entities":[{"name":"Dr. X","type":"faculty"},{"name":"Artificial Intelligence","type":"subject"}],' \
          '"relationships":[{"source":"Dr. X","target":"Artificial Intelligence","type":"teaches","confidence":0.9}]}'
    out = parse_extraction(raw)
    assert len(out["entities"]) == 2
    assert len(out["relationships"]) == 1
    assert out["relationships"][0]["type"] == "teaches"
    assert out["relationships"][0]["confidence"] == 0.9


def test_parse_handles_markdown_fences_and_think_blocks():
    raw = '<think>reasoning...</think>\n```json\n{"entities":[{"name":"CDC","type":"student_service"}],"relationships":[]}\n```'
    out = parse_extraction(raw)
    assert len(out["entities"]) == 1
    assert out["entities"][0]["type"] == "student_service"


def test_invalid_entity_types_are_dropped():
    raw = '{"entities":[{"name":"Foo","type":"alien"},{"name":"CSE","type":"department"}],"relationships":[]}'
    out = parse_extraction(raw)
    assert len(out["entities"]) == 1
    assert out["entities"][0]["name"] == "CSE"


def test_dangling_relationships_are_dropped():
    """A relationship whose endpoint is not an extracted entity is discarded."""
    raw = '{"entities":[{"name":"Dr. X","type":"faculty"}],' \
          '"relationships":[{"source":"Dr. X","target":"Ghost Subject","type":"teaches"}]}'
    out = parse_extraction(raw)
    assert out["relationships"] == []


def test_relationship_synonyms_are_mapped():
    raw = '{"entities":[{"name":"CSE","type":"department"},{"name":"BTech","type":"course"}],' \
          '"relationships":[{"source":"CSE","target":"BTech","type":"provides_course"}]}'
    out = parse_extraction(raw)
    assert out["relationships"][0]["type"] == "offers"


def test_garbage_input_returns_empty():
    out = parse_extraction("not json at all")
    assert out == {"entities": [], "relationships": []}


def test_duplicate_entities_deduped_within_extraction():
    raw = '{"entities":[{"name":"IT Department","type":"department"},{"name":"Dept. of IT","type":"department"}],"relationships":[]}'
    out = parse_extraction(raw)
    assert len(out["entities"]) == 1


# ── RRF fusion with graph signal ─────────────────────────

def _chunk(cid, trust=0.5):
    return {"id": cid, "trust_score": trust, "text": f"chunk {cid}"}


def test_trust_multiplier_tiers():
    assert PgVectorStore._trust_multiplier(1.0) == 1.60
    assert PgVectorStore._trust_multiplier(0.75) == 1.15
    assert PgVectorStore._trust_multiplier(0.6) == 1.00


def test_rrf_fuse_merges_and_dedupes_across_signals():
    store = PgVectorStore()
    semantic = [_chunk("a"), _chunk("b")]
    keyword = [_chunk("b"), _chunk("c")]      # 'b' overlaps → score accumulates
    graph = [{"id": "g1", "trust_score": 0.6, "text": "X teaches AI", "reasoning": {"x": 1}}]

    fused = store._rrf_fuse([(semantic, 0.4), (keyword, 0.3), (graph, 0.3)], top_k=10)
    ids = [c["id"] for c in fused]

    assert set(ids) == {"a", "b", "c", "g1"}
    # 'b' appears in two signals → must outrank singletons.
    assert ids[0] == "b"
    # Graph chunk preserves its reasoning payload through fusion.
    g = next(c for c in fused if c["id"] == "g1")
    assert g["reasoning"] == {"x": 1}
    assert "rrf_score" in g


def test_rrf_zero_weight_signal_ignored():
    store = PgVectorStore()
    fused = store._rrf_fuse([([_chunk("a")], 0.5), ([_chunk("z")], 0.0)], top_k=10)
    assert [c["id"] for c in fused] == ["a"]


def test_golden_knowledge_outranks_web_on_equal_rank():
    store = PgVectorStore()
    # Same rank position in their respective signals; trust boost decides order.
    fused = store._rrf_fuse(
        [([_chunk("web", trust=0.5)], 0.4), ([_chunk("gold", trust=1.0)], 0.4)],
        top_k=10,
    )
    assert fused[0]["id"] == "gold"


# ── Maintenance: graph health score (pure) ───────────────

def test_health_score_empty_graph_is_zero():
    assert compute_health_score(0, 0, 0, 0, 0, 0) == 0.0


def test_health_score_perfect_graph_is_high():
    # 100 entities, well-connected, no orphans/dupes/failures → near 100.
    score = compute_health_score(
        total_entities=100, total_relationships=150,
        orphan_count=0, duplicate_candidates=0,
        failed_extractions=0, total_extractions=200,
    )
    assert score == 100.0


def test_health_score_penalises_orphans_dupes_failures():
    clean = compute_health_score(100, 150, 0, 0, 0, 200)
    messy = compute_health_score(100, 150, 40, 20, 50, 200)
    assert messy < clean
    assert 0.0 <= messy <= 100.0


def test_health_score_is_bounded():
    # Pathological inputs must still clamp to [0, 100].
    s = compute_health_score(10, 0, 100, 100, 100, 100)
    assert 0.0 <= s <= 100.0


def test_health_score_sparse_graph_loses_connectivity_points():
    connected = compute_health_score(100, 100, 0, 0, 0, 100)   # 1 edge/node
    sparse = compute_health_score(100, 5, 0, 0, 0, 100)        # few edges
    assert sparse < connected
