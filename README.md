# Agentic AI data layer: contract search (Qdrant) and claims database (SQLite)

The data layer for two agents: a **contract search** that finds the right clause in carrier contracts, and a **claims database** that a claims-triage agent can query. All the data is fictional sample data.

| Component                                             | Status                    |
| ----------------------------------------------------- | ------------------------- |
| **Contract search**: 4 carrier contracts → Qdrant vector store | ✅ Working. 4/4 retrieval checks pass |
| **Claims database**: claims JSON → SQLite             | ✅ Working. 19/19 data checks pass |

## Project layout

```
agentic_ai/
├── README.md
├── requirements.txt
├── .gitignore
├── docs/                         source data (committed)
│   ├── part_A/                   the 4 contract PDFs
│   └── part_B/claims_triage/
│       ├── data/                 the 5 claims JSON files
│       └── forms/, *.pdf, *.py   claim forms, the project brief and the scripts that generated the sample data
├── part_a/                       contract search: PDFs → Qdrant
├── part_b/                       claims database: JSON → SQLite
├── stores/                       GENERATED, not in git: what the agents query
│   ├── qdrant_data/              the contracts vector store
│   └── claims.db                 the claims database
└── eval/                         GENERATED, not in git
    └── answer_key.db             expected decisions, used only for evaluation; never given to the agent
```

Everything in `stores/` and `eval/` is rebuilt by the load scripts, so it's left out of git (see `.gitignore`), and so is `.venv/`.

## Getting started

```bash
# 1. Create the Python environment (Python 3.12)
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. Build the stores (the first run downloads a ~130 MB embedding model)
.venv/bin/python part_a/ingest_contracts.py
.venv/bin/python part_b/load_claims.py

# 3. Check everything
.venv/bin/python part_a/search_contracts.py    # 4/4 checks passed
.venv/bin/python part_b/check_claims_db.py     # 19/19 checks passed
```

> Tip: running `source .venv/bin/activate` once in a terminal lets you type `python` instead of `.venv/bin/python`.

---

# 1. Contract search (Qdrant)

## The pipeline in one picture

```
 4 PDFs (docs/part_A/)
   │
   │  STEP 1  read the text out of each PDF (pypdf)
   ▼
 raw text, page by page
   │
   │  STEP 2  delete the "Fictional sample contract… | Page N" line,
   │          tag every remaining line with its page number
   ▼
 clean lines  [("6. Early Termination", page 2), ("6.1 Early termination fee…", page 2), …]
   │
   │  STEP 3  split ONLY at top-level headers like "6. Early Termination"
   │          (not at "6.1"); the opening paragraph becomes Section 0 "Parties"
   ▼
 11 sections per contract (0–10)
   │
   │  STEP 4  drop Section 10 (Signatures), put "Nimbus Wireless – Section 6. Early Termination"
   │          at the top of each chunk, attach metadata, give it an ID like nimbus-s06
   ▼
 40 chunks (4 contracts × 10 sections)
   │
   │  STEP 5  turn each chunk's text into 384 numbers (an "embedding") that represent its meaning
   ▼
 40 vectors + metadata
   │
   │  STEP 6  save them in Qdrant (stores/qdrant_data/)
   ▼
 vector store
   │
   │  STEP 7  search: embed the question, find the chunks whose numbers are closest,
   │          optionally only among one carrier's chunks
   ▼
 "Nimbus, Section 6 Early Termination, page 2"
```

## Why Qdrant (local mode)

A hosted vector database such as Pinecone needs an account, an API key and an index created in the cloud. This setup needs none of that:

1. **Qdrant runs inside the Python script.** `QdrantClient(path="stores/qdrant_data")` doesn't connect to a server. The `qdrant-client` library _is_ the database, and it saves to that folder like a file. There's no account, no API key and nothing to start up.
2. **The embedding model runs locally.** `fastembed` downloads a small free model (`BAAI/bge-small-en-v1.5`, about 130 MB) from Hugging Face on the first run and caches it. Embedding runs on the CPU, so there's no API key or cost.
3. **The only setup is a Python environment** with the packages in `requirements.txt`.

### Behind a corporate HTTPS proxy

Some company networks inspect HTTPS traffic, and that can block the one-time model download. `part_a/contracts_common.py` handles this in two lines:

- `truststore.inject_into_ssl()` makes Python trust the same certificates the operating system trusts. Certificate checking stays on.
- `HF_HUB_DISABLE_XET=1` makes Hugging Face use a plain HTTPS download instead of its newer "Xet" download method, which some proxies block.

## Files

| File                         | What it does                                                                   |
| ---------------------------- | ------------------------------------------------------------------------------ |
| `part_a/contracts_common.py` | Shared settings: file paths, collection name, embedding model, proxy handling  |
| `part_a/ingest_contracts.py` | **The main script.** Runs steps 1–6 and loads all chunks into Qdrant           |
| `part_a/search_contracts.py` | The `search(query, carrier=None)` function, plus 4 retrieval checks            |
| `part_a/explore_steps.py`    | Shows the output of any one step, to see what each step does                   |
| `stores/qdrant_data/`        | The vector store itself (created by the ingest script)                         |

## Run it

From the project folder:

```bash
# Load the contracts (safe to run as often as you like)
.venv/bin/python part_a/ingest_contracts.py

# Run the 4 retrieval checks
.venv/bin/python part_a/search_contracts.py
```

Expected output: `Read 4 PDFs -> 40 chunks`, `Collection 'contracts' now holds 40 chunks`, then `4/4 checks passed`.

## Walk through each step

`explore_steps.py` runs one step and prints what it produced. Steps 1–5 only read the PDFs and never change the store. Add `--carrier Vertex` (or `Quillon` or `Harborline`) to look at a different contract. The default is Nimbus.

### Step 1: what's inside the PDF

```bash
.venv/bin/python part_a/explore_steps.py 1
```

**Look for:** the `Fictional sample contract… NW-BSA-2027-0418 | Page 1` line at the top of each page. If it stayed in, it would appear inside every chunk and make all chunks look alike to the search. Also notice that Section 5 starts at the bottom of page 1 and continues on page 2.

### Step 2: removing the boilerplate

```bash
.venv/bin/python part_a/explore_steps.py 2
```

**Look for:** the boilerplate line is gone, and each line shows its page (`p1` or `p2`). Lines marked `<-- top-level header` are where the contract will be split. Lines like `6.1 Early termination fee…` are _not_ marked, because sub-clauses don't start a new chunk.

### Step 3: splitting into sections

```bash
.venv/bin/python part_a/explore_steps.py 3
```

**Look for:** 11 rows, numbered 0 to 10. Row 5 "Billing and Payment" shows pages `1-2`, so sections that cross a page break are handled.

### Step 4: the final chunks

```bash
.venv/bin/python part_a/explore_steps.py 4
```

**Look for:** 10 chunks (no Signatures). Each has its citation metadata (carrier, agreement_no, effective_date, file, section_number, section_title, page_start, page_end) and a `text` that starts with a context line such as `Nimbus Wireless – Section 6. Early Termination`.

### Step 5: what an embedding is

```bash
.venv/bin/python part_a/explore_steps.py 5 --query "late payment interest"
```

**Look for:** the question becomes 384 numbers. Then each Nimbus chunk gets a **cosine similarity** score, a measure of how close two meanings are (higher = closer). "Billing and Payment" should be first. Try other questions with `--query "..."`.

### Step 6: what's stored in Qdrant

```bash
.venv/bin/python part_a/explore_steps.py 6
```

**Look for:** 40 points. Each one has a readable ID (`nimbus-s06`), the UUID Qdrant actually uses, and a vector of 384 numbers.

### Step 7: searching

```bash
# across all 4 contracts
.venv/bin/python part_a/explore_steps.py 7 --query "how much does each line cost per month"

# only the Vertex contract
.venv/bin/python part_a/explore_steps.py 7 --query "how much does each line cost per month" --carrier Vertex
```

**Look for:** without a filter, the top 4 results are the Section 2 "Services and Pricing" of all 4 carriers. With `--carrier Vertex`, every result comes from Vertex.

### Check: re-running doesn't add duplicates

```bash
.venv/bin/python part_a/ingest_contracts.py
.venv/bin/python part_a/ingest_contracts.py
.venv/bin/python part_a/explore_steps.py 6 | head -5
```

**Look for:** still 40. The ID `nimbus-s06` always turns into the same UUID (`uuid.uuid5`), so the second run overwrites each record instead of adding a new one.

## Retrieval checks: results

| Query                                           | Filter  | Expected first result | Got                                               |     |
| ----------------------------------------------- | ------- | --------------------- | ------------------------------------------------- | --- |
| early termination fee per line                  | Nimbus  | Nimbus §6, p.2        | Nimbus §6 Early Termination, p.2 (0.833)          | ✅  |
| network availability target and service credits | Vertex  | Vertex §4, p.1        | Vertex §4 Service Levels and Support, p.1 (0.775) | ✅  |
| which state's law governs the agreement         | none    | §9, any carrier       | Quillon §9 General Terms, p.2 (0.735)             | ✅  |
| late payment interest                           | Quillon | Quillon §5, pp.1–2    | Quillon §5 Billing and Payment, pp.1–2 (0.710)    | ✅  |
| Re-run ingest                                   | —       | count unchanged       | 40 → 40                                           | ✅  |

## Design: how the chunking works

| Rule                            | How it's done (in `ingest_contracts.py`)                                                                                                                                                                           |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Split only at top-level headers | Regex `^(\d{1,2})\. ([A-Z].*)$`. `6. Early…` matches, `6.1 Early…` doesn't (no space after `6.`). A header also has to be the _next_ section number, so a wrapped line starting with a number can't cause a split. |
| Sections can cross a page break | The whole document is read first, and every line keeps its page number. A section's pages are the lowest and highest page among its lines.                                                                         |
| Remove boilerplate              | Any line starting with `Fictional sample contract for training use only` is dropped. The `Page N` header is on that same line.                                                                                     |
| Section 0 "Parties"             | Everything before `1. Term and Renewal` goes into section 0.                                                                                                                                                       |
| Skip Section 10                 | Section 10 (Signatures) is skipped.                                                                                                                                                                                |
| Context line at the start       | `"{Carrier} {Wireless/Mobile} – Section {n}. {title}"` goes at the top of each chunk.                                                                                                                              |
| Deterministic ID                | `nimbus-s06` → `uuid.uuid5(fixed_namespace, "nimbus-s06")`                                                                                                                                                         |
| ISO effective date              | `"January 1, 2027"` → `2027-01-01`                                                                                                                                                                                 |
| Optional carrier filter         | `search()` adds a Qdrant `FieldCondition(key="carrier", …)` only when a carrier is given.                                                                                                                          |

## Experiments (optional)

Try breaking things to see why each design choice matters. Re-run `ingest_contracts.py` and `search_contracts.py` after each change, then undo it.

1. **Leave the boilerplate in:** in `read_lines_with_pages`, comment out `or BOILERPLATE.match(line)`. Look at chunk texts with step 4 and see whether the search scores change.
2. **Remove the context line:** in `build_chunks`, change the text to just `"\n".join(s["lines"])`. Search "which state's law governs the agreement" and look at the result. Can you still tell which carrier it's from?
3. **Search without the filter:** no code change needed. Run `explore_steps.py 7 --query "early termination fee per line"` with and without `--carrier Nimbus`. Without the filter, all 4 carriers' Section 6 chunks compete, and Nimbus may not come first. That's why the agent needs the filter.

If you change _how_ chunks are built, delete `stores/qdrant_data/` before ingesting again, so that old records don't stay behind.

## Troubleshooting

| Problem                                                                       | Cause and fix                                                                                                               |
| ----------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| `Storage folder ... is already accessed by another instance of Qdrant client` | Local mode lets only **one** Python process open the folder at a time. Close the other script or notebook that has it open. |
| `CERTIFICATE_VERIFY_FAILED` or `403 Forbidden` while downloading the model    | An HTTPS proxy. Make sure `from contracts_common import …` is the **first** import in any new script.                       |
| `ModuleNotFoundError: qdrant_client`                                          | You're using the system Python. Use `.venv/bin/python` or run `source .venv/bin/activate`.                                  |
| Want to start completely fresh                                                | Delete `stores/qdrant_data/` and run `ingest_contracts.py` again.                                                           |

---

# 2. Claims database (SQLite)

## What it contains

The 5 JSON files in `docs/part_B/claims_triage/data/` are loaded into **SQLite**, a database stored in a single file. It's built into Python, so there's nothing to install or sign up for.

```
 claims.db  (the agent will be allowed to query this)
 ┌──────────────┐        ┌──────────────┐        ┌────────────────────┐
 │  customers   │◄───────│   policies   │◄───────│ policy_exclusions  │  one row per exclusion
 │ customer_id  │  PK/FK │ policy_id    │        │ policy_id, exclusion│
 └──────────────┘        └──────────────┘        └────────────────────┘
     ▲      ▲                   ▲
     │      │                   │
     │  ┌───┴──────────┐   ┌────┴─────────┐      ┌────────────────────┐
     │  │claim_history │   │ test_claims  │◄─────│  claim_documents   │  one row per document
     │  │ history_id   │   │ claim_id     │      │ claim_id, document │
     │  └──────────────┘   └──────────────┘      └────────────────────┘
     └──────────────────────────┘  (test_claims.customer_id → customers)

 answer_key.db  (NEVER given to the agent)
 ┌────────────────────┐
 │ expected_decisions │
 └────────────────────┘
```

| Table | Rows | Primary key | Links to (foreign key) |
|---|---|---|---|
| customers | 50 | customer_id | — |
| policies | 50 | policy_id | customer_id → customers |
| policy_exclusions | 250 | (policy_id, exclusion) | policy_id → policies |
| claim_history | 46 | history_id | customer_id → customers |
| test_claims | 11 | claim_id | customer_id → customers, policy_id → policies |
| claim_documents | 17 | (claim_id, document) | claim_id → test_claims |
| expected_decisions *(in answer_key.db)* | 11 | claim_id | — |

## Files

| File | What it does |
|---|---|
| `part_b/load_claims.py` | **The main script.** Creates the tables and loads the JSON (safe to run again) |
| `part_b/check_claims_db.py` | Runs 19 data checks, then 4 example queries |
| `stores/claims.db` | The database the agent will use |
| `eval/answer_key.db` | The expected decisions, kept separate |

## Run it

```bash
.venv/bin/python part_b/load_claims.py        # load (run it twice: the counts stay the same)
.venv/bin/python part_b/check_claims_db.py    # 19/19 checks passed + example queries
```

## Design: loader rules

| Rule | How it's done |
|---|---|
| **1. One table per file, with primary and foreign keys** | Each file has its own table, with a `PRIMARY KEY` and `REFERENCES` to its parent. `PRAGMA foreign_keys = ON` turns on checking (SQLite skips it by default), so a policy pointing at a customer that doesn't exist is rejected. |
| **2. No lists in a text column** | `exclusions` (5 per policy) becomes 250 rows in `policy_exclusions`. `documents` becomes 17 rows in `claim_documents`. Now `WHERE exclusion = 'intoxication'` works. |
| **3. ISO dates** | Each date goes through `date.fromisoformat()` before insert. A bad date stops the load instead of being stored as-is. |
| **4. Re-runnable** | Each run drops the tables and creates them again, all in **one transaction**. If anything fails halfway, nothing changes. |
| **5. Parameterised inserts** | Every insert uses `?` placeholders, as in `executemany("INSERT … VALUES (?, ?)", rows)`. Values are never pasted into the SQL text. |

### Two design decisions
1. **The expected decisions are in a separate file.** `expected_decisions.json` holds the correct decision for each test claim, which is only for scoring the agent. If it were a table in `claims.db`, an agent with a SQL tool could run `SELECT * FROM expected_decisions` and copy the answers. Keeping it in `eval/answer_key.db` makes that impossible. Only an evaluation script will open it.
2. **`customers.policy_id` has no foreign key.** Customers point to policies *and* policies point to customers. If both had a foreign key, neither table could be loaded first. `policies.customer_id → customers` is the enforced link, and `check_claims_db.py` verifies that the other direction agrees.

## Try it

### 1. Run the loader twice and compare the counts
```bash
.venv/bin/python part_b/load_claims.py
.venv/bin/python part_b/load_claims.py
```
Both runs print 50 / 50 / 250 / 46 / 11 / 17 and 11.

### 2. Open the database and run SQL
Use any SQLite viewer (for example TablePlus or DB Browser for SQLite), or the `sqlite3` command-line tool:
```bash
sqlite3 -header -column stores/claims.db
```
Then type queries at the `sqlite>` prompt (end each with `;`, quit with `.quit`):
```sql
.tables                                   -- list the tables
.schema policies                          -- show how a table was created

-- the exclusions of one policy (one row each, not one long string)
SELECT * FROM policy_exclusions WHERE policy_id = 'P-1001';

-- filter on a single exclusion
SELECT COUNT(*) FROM policy_exclusions WHERE exclusion = 'intoxication';

-- was each policy active on the incident date? (works because dates are ISO text)
SELECT t.claim_id, t.incident_date, p.start_date, p.end_date,
       t.incident_date BETWEEN p.start_date AND p.end_date AS active
FROM test_claims t JOIN policies p ON p.policy_id = t.policy_id;

-- days between incident and filing (the 90-day rule)
SELECT claim_id, julianday(filed_date) - julianday(incident_date) AS days FROM test_claims;
```

### 3. Watch the foreign key protect the data
In `sqlite3`, try to add a policy for a customer who doesn't exist:
```sql
PRAGMA foreign_keys = ON;
INSERT INTO policies VALUES ('P-9999','CU-999','x','2026-01-01','2026-01-01','2026-12-31',100,'active');
```
→ an error ending in `FOREIGN KEY constraint failed`. That's the protection working. (Run `load_claims.py` again afterwards to reset the database anyway.)

### 4. See why ISO dates matter
```sql
SELECT '2026-10-02' > '2026-09-30';   -- 1 (true): ISO text sorts like real dates
SELECT '10/02/2026' > '9/30/2026';    -- 0 (false!): US-style text compares the wrong way
```

### 5. See why parameterised inserts matter
In Python, `f"... WHERE name = '{name}'"` with a name like `O'Brien` breaks the SQL. A value like `x' OR '1'='1` changes what the query does, which is called SQL injection. With `?` placeholders, SQLite treats the value as plain data, whatever characters it contains.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `database is locked` | Another program has the file open in a write transaction (for example a `sqlite3` window). Quit it with `.quit` and run again. |
| Want to start fresh | Delete `stores/claims.db` and `eval/answer_key.db`, then run `load_claims.py`. |
| `FOREIGN KEY constraint failed` during load | A JSON row points at an ID that doesn't exist. SQLite doesn't say which one, so look at the line number in the Python error to see which insert failed, then search that file for the bad ID. |
