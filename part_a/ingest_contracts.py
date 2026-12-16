"""
Contract search: load the 4 carrier contracts into a local Qdrant vector store.

Pipeline:  PDF -> text lines (with page numbers) -> remove boilerplate
           -> split at top-level section headers -> add context + metadata
           -> embed -> upsert into Qdrant with deterministic IDs

Run:  .venv/bin/python part_a/ingest_contracts.py
"""
import re
import uuid
from datetime import datetime

# Import our settings FIRST: it configures SSL + Hugging Face before those libraries load.
from contracts_common import COLLECTION, EMBED_MODEL, PDF_DIR, QDRANT_PATH

from pypdf import PdfReader
from qdrant_client import QdrantClient, models


# ---------------------------------------------------------------------------
# Regular expressions
# ---------------------------------------------------------------------------
# Page boilerplate: "Fictional sample contract ... NW-BSA-2027-0418  |  Page 1"
BOILERPLATE = re.compile(r"^Fictional sample contract for training use only.*$")
# Top-level header: a number, a full stop, a space, then a capital letter.
# "6. Early Termination" matches; "6.1 Early termination fee" does NOT (no space after "6.").
HEADER = re.compile(r"^(\d{1,2})\. ([A-Z].*)$")
AGREEMENT_NO = re.compile(r"Agreement No\.\s*(\S+)")
EFFECTIVE_DATE = re.compile(r"Effective Date:\s*([A-Z][a-z]+ \d{1,2}, \d{4})")

# A fixed namespace so uuid5("nimbus-s06") is the same UUID on every run.
ID_NAMESPACE = uuid.UUID("6f1c2a52-6b1e-4c1a-9d3e-2b7a0c5e9f10")


def read_lines_with_pages(pdf_path):
    """Read the WHOLE document first. Return a list of (line_text, page_number),
    with the boilerplate line on each page removed."""
    lines = []
    for page_no, page in enumerate(PdfReader(pdf_path).pages, start=1):
        for line in page.extract_text().splitlines():
            line = line.strip()
            if not line or BOILERPLATE.match(line):
                continue
            lines.append((line, page_no))
    return lines


def split_into_sections(lines):
    """Split only at top-level headers. Returns a list of dicts:
    {number, title, lines, page_start, page_end}. Section 0 = Parties (the opening)."""
    sections = [{"number": 0, "title": "Parties", "lines": []}]
    sections[0]["page_list"] = []

    for text, page in lines:
        m = HEADER.match(text)
        # Extra safety: only accept a header if it is the NEXT expected section number.
        # This stops a wrapped line that happens to start with "30. Something" from splitting.
        if m and int(m.group(1)) == sections[-1]["number"] + 1:
            sections.append({"number": int(m.group(1)), "title": m.group(2).strip(),
                             "lines": [], "page_list": []})
        sections[-1]["lines"].append(text)
        sections[-1]["page_list"].append(page)

    for s in sections:
        s["page_start"], s["page_end"] = min(s["page_list"]), max(s["page_list"])
    return sections


def build_chunks(pdf_path):
    lines = read_lines_with_pages(pdf_path)
    full_text = "\n".join(t for t, _ in lines)

    # Contract-level metadata, read from the opening paragraph
    # File name looks like "Nimbus_Wireless_Acme_Agreement.pdf"
    name_parts = pdf_path.stem.split("_")
    carrier = name_parts[0]                                   # "Nimbus"
    carrier_full = " ".join(name_parts[:2])                   # "Nimbus Wireless"
    agreement_no = AGREEMENT_NO.search(full_text).group(1)
    date_text = EFFECTIVE_DATE.search(full_text).group(1)     # "January 1, 2027"
    effective_date = datetime.strptime(date_text, "%B %d, %Y").date().isoformat()

    chunks = []
    for s in split_into_sections(lines):
        if s["number"] == 10:          # Signatures: allowed to skip
            continue
        if s["number"] == 0:
            context = f"{carrier_full} – Section 0. Parties"
        else:
            context = f"{carrier_full} – Section {s['number']}. {s['title']}"
        chunk_id = f"{carrier.lower()}-s{s['number']:02d}"   # e.g. "nimbus-s06"
        chunks.append({
            "id": chunk_id,
            "carrier": carrier,
            "agreement_no": agreement_no,
            "effective_date": effective_date,
            "file": pdf_path.name,
            "section_number": s["number"],
            "section_title": s["title"],
            "page_start": s["page_start"],
            "page_end": s["page_end"],
            # Context line first, so the search knows WHICH carrier "Acme may..." belongs to
            "text": context + "\n" + "\n".join(s["lines"]),
        })
    return chunks


def main():
    pdfs = sorted(PDF_DIR.glob("*.pdf"))
    all_chunks = [c for pdf in pdfs for c in build_chunks(pdf)]
    print(f"Read {len(pdfs)} PDFs -> {len(all_chunks)} chunks")

    client = QdrantClient(path=str(QDRANT_PATH))   # local mode: saved to a folder

    if not client.collection_exists(COLLECTION):
        client.create_collection(
            collection_name=COLLECTION,
            vectors_config=models.VectorParams(
                size=client.get_embedding_size(EMBED_MODEL),
                distance=models.Distance.COSINE,   # compare vectors by angle = similarity of meaning
            ),
        )

    points = [
        models.PointStruct(
            # Qdrant needs an int or UUID; uuid5 turns "nimbus-s06" into the SAME UUID every run,
            # so re-running overwrites the record instead of adding a duplicate.
            id=str(uuid.uuid5(ID_NAMESPACE, c["id"])),
            # models.Document = "embed this text for me with fastembed, locally"
            vector=models.Document(text=c["text"], model=EMBED_MODEL),
            # Metadata stored next to the vector (carrier, section, pages, full text, ...)
            payload={"chunk_id": c["id"], **{k: v for k, v in c.items() if k != "id"}},
        )
        for c in all_chunks
    ]
    client.upsert(collection_name=COLLECTION, points=points)

    count = client.count(COLLECTION, exact=True).count
    print(f"Collection '{COLLECTION}' now holds {count} chunks")

    # Short summary so you can eyeball the split
    for c in all_chunks:
        pages = f"{c['page_start']}" if c["page_start"] == c["page_end"] else f"{c['page_start']}-{c['page_end']}"
        print(f"  {c['id']:<16} p.{pages:<4} {c['section_title']}")
    client.close()


if __name__ == "__main__":
    main()
