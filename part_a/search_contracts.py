"""
Contract search: search the contracts, with an optional carrier filter, and run 4 retrieval checks.

Run:  .venv/bin/python part_a/search_contracts.py
"""
# Import our settings FIRST: it configures SSL + Hugging Face before those libraries load.
from contracts_common import COLLECTION, EMBED_MODEL, QDRANT_PATH

from qdrant_client import QdrantClient, models



def search(client, query, carrier=None, limit=3):
    """Semantic search. `carrier` (e.g. "Nimbus") restricts results to one contract."""
    query_filter = None
    if carrier:
        query_filter = models.Filter(must=[
            models.FieldCondition(key="carrier", match=models.MatchValue(value=carrier.capitalize()))
        ])
    result = client.query_points(
        collection_name=COLLECTION,
        query=models.Document(text=query, model=EMBED_MODEL),   # the query is embedded the same way
        query_filter=query_filter,
        limit=limit,
        with_payload=True,
    )
    return result.points


def cite(p):
    pl = p.payload
    pages = f"page {pl['page_start']}" if pl["page_start"] == pl["page_end"] \
        else f"pages {pl['page_start']}–{pl['page_end']}"
    return f"{pl['carrier']}, Section {pl['section_number']} {pl['section_title']}, {pages}"


CHECKS = [
    # (query, carrier filter, expected carrier or None for "any", expected section number)
    ("early termination fee per line", "Nimbus", "Nimbus", 6),
    ("network availability target and service credits", "Vertex", "Vertex", 4),
    ("which state's law governs the agreement", None, None, 9),
    ("late payment interest", "Quillon", "Quillon", 5),
]


def main():
    client = QdrantClient(path=str(QDRANT_PATH))
    passed = 0
    for query, carrier, exp_carrier, exp_section in CHECKS:
        hits = search(client, query, carrier)
        top = hits[0].payload
        ok = top["section_number"] == exp_section and (exp_carrier is None or top["carrier"] == exp_carrier)
        passed += ok
        print(f"\n{'PASS' if ok else 'FAIL'}  \"{query}\"  (filter: {carrier or 'none'})")
        for rank, h in enumerate(hits, 1):
            print(f"   {rank}. [{h.score:.3f}] {cite(h)}")
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    client.close()


if __name__ == "__main__":
    main()
