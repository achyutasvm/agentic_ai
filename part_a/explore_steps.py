"""
Look inside the contract-search pipeline one step at a time.

    .venv/bin/python part_a/explore_steps.py 1                     # raw PDF text
    .venv/bin/python part_a/explore_steps.py 2                     # after removing boilerplate
    .venv/bin/python part_a/explore_steps.py 3                     # sections found
    .venv/bin/python part_a/explore_steps.py 4                     # final chunks + metadata
    .venv/bin/python part_a/explore_steps.py 5                     # what an embedding looks like
    .venv/bin/python part_a/explore_steps.py 6                     # what is stored in Qdrant
    .venv/bin/python part_a/explore_steps.py 7 --query "..."       # search (add --carrier Nimbus to filter)

Options:  --carrier Nimbus|Vertex|Quillon|Harborline   (default: Nimbus)
          --query  "your question"                     (step 5 and 7)
Steps 1-5 only read the PDFs; they never change the vector store.
"""
import argparse
import math

from contracts_common import COLLECTION, EMBED_MODEL, PDF_DIR, QDRANT_PATH

from pypdf import PdfReader

import ingest_contracts as ing


def pdf_for(carrier):
    matches = [p for p in PDF_DIR.glob("*.pdf") if p.name.lower().startswith(carrier.lower())]
    if not matches:
        raise SystemExit(f"No PDF found for carrier '{carrier}' in {PDF_DIR}")
    return matches[0]


def banner(title):
    print("\n" + "=" * 80 + f"\n{title}\n" + "=" * 80)


def step1_raw_text(pdf):
    banner(f"STEP 1: raw text pypdf extracts from {pdf.name}  (note the 'Fictional sample...' line on each page)")
    for page_no, page in enumerate(PdfReader(pdf).pages, start=1):
        print(f"\n----- page {page_no} -----")
        print(page.extract_text())


def step2_clean_lines(pdf):
    banner("STEP 2: lines after removing boilerplate, each tagged with its page number")
    for i, (text, page) in enumerate(ing.read_lines_with_pages(pdf), start=1):
        is_header = bool(ing.HEADER.match(text))
        marker = "  <-- top-level header" if is_header else ""
        print(f"{i:3}  p{page}  {text[:90]}{marker}")


def step3_sections(pdf):
    banner("STEP 3: sections found (split ONLY at top-level headers)")
    sections = ing.split_into_sections(ing.read_lines_with_pages(pdf))
    print(f"{'#':>3}  {'title':<30} {'pages':<6} lines")
    for s in sections:
        pages = f"{s['page_start']}" if s["page_start"] == s["page_end"] else f"{s['page_start']}-{s['page_end']}"
        print(f"{s['number']:>3}  {s['title']:<30} {pages:<6} {len(s['lines'])}")
    print("\nSection 10 (Signatures) is found here but skipped in step 4.")


def step4_chunks(pdf):
    banner("STEP 4: final chunks with metadata (this is exactly what gets stored)")
    for c in ing.build_chunks(pdf):
        print(f"\n--- id: {c['id']} ---")
        for k, v in c.items():
            if k not in ("id", "text"):
                print(f"  {k}: {v}")
        print("  text:\n    " + c["text"].replace("\n", "\n    "))


def step5_embedding(pdf, query):
    from fastembed import TextEmbedding
    banner(f"STEP 5: embeddings with {EMBED_MODEL}")
    model = TextEmbedding(EMBED_MODEL)
    chunks = ing.build_chunks(pdf)
    q_vec = list(model.query_embed([query]))[0]
    print(f"Query: \"{query}\"")
    print(f"Its embedding is a list of {len(q_vec)} numbers. First 8: {[round(float(x), 3) for x in q_vec[:8]]}")

    def cosine(a, b):
        dot = sum(float(x) * float(y) for x, y in zip(a, b))
        return dot / (math.sqrt(sum(float(x) ** 2 for x in a)) * math.sqrt(sum(float(y) ** 2 for y in b)))

    chunk_vecs = list(model.embed([c["text"] for c in chunks]))
    print("\nCosine similarity of the query with every chunk (higher = closer in meaning):")
    for c, v in sorted(zip(chunks, chunk_vecs), key=lambda cv: -cosine(q_vec, cv[1])):
        print(f"  {cosine(q_vec, v):.3f}  {c['id']:<14} {c['section_title']}")


def step6_stored():
    from qdrant_client import QdrantClient
    banner("STEP 6: what is stored in Qdrant")
    client = QdrantClient(path=str(QDRANT_PATH))
    print(f"Collection '{COLLECTION}' holds {client.count(COLLECTION, exact=True).count} points\n")
    points, _ = client.scroll(COLLECTION, limit=100, with_vectors=True)
    for p in sorted(points, key=lambda p: p.payload["chunk_id"]):
        print(f"  {p.payload['chunk_id']:<16} uuid={p.id}  vector length={len(p.vector)}")
    client.close()


def step7_search(query, carrier):
    from qdrant_client import QdrantClient
    from search_contracts import cite, search
    banner(f"STEP 7: search  query=\"{query}\"  carrier filter={carrier or 'none'}")
    client = QdrantClient(path=str(QDRANT_PATH))
    for rank, h in enumerate(search(client, query, carrier, limit=5), 1):
        print(f"  {rank}. [{h.score:.3f}] {cite(h)}")
    client.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", type=int, choices=range(1, 8))
    ap.add_argument("--carrier", default=None)
    ap.add_argument("--query", default="early termination fee per line")
    args = ap.parse_args()
    pdf = pdf_for(args.carrier or "Nimbus")

    if args.step == 1: step1_raw_text(pdf)
    elif args.step == 2: step2_clean_lines(pdf)
    elif args.step == 3: step3_sections(pdf)
    elif args.step == 4: step4_chunks(pdf)
    elif args.step == 5: step5_embedding(pdf, args.query)
    elif args.step == 6: step6_stored()
    elif args.step == 7: step7_search(args.query, args.carrier)   # no --carrier = search all


if __name__ == "__main__":
    main()
