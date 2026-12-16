"""
Claims database: load the claims JSON files into SQLite.

    claims.db      -> everything the agent may see (customers, policies, history, test claims)
    answer_key.db  -> expected_decisions only. These are the correct answers, used only to score
                      the agent, so they live in a separate file the agent's database tool will never open.

Run:  .venv/bin/python part_b/load_claims.py     (safe to run again: it rebuilds the tables)
"""
import json
import sqlite3
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "docs" / "part_B" / "claims_triage" / "data"
CLAIMS_DB = PROJECT_ROOT / "stores" / "claims.db"        # the agent's data (generated, not in git)
ANSWER_KEY_DB = PROJECT_ROOT / "eval" / "answer_key.db"   # kept apart from everything the agent reads

# ---------------------------------------------------------------------------
# Schema. Parents are created before children; every child points to its parent
# with a FOREIGN KEY, so SQLite refuses a row whose parent does not exist.
# ---------------------------------------------------------------------------
CLAIMS_SCHEMA = """
CREATE TABLE customers (
    customer_id     TEXT PRIMARY KEY,           -- "CU-001"
    name            TEXT NOT NULL,
    email           TEXT,
    phone           TEXT,
    country         TEXT,
    date_of_birth   TEXT,                       -- ISO date "YYYY-MM-DD"
    customer_since  TEXT,                       -- ISO date
    policy_id       TEXT                        -- see note below: no FOREIGN KEY here on purpose
);

CREATE TABLE policies (
    policy_id       TEXT PRIMARY KEY,           -- "P-1001"
    customer_id     TEXT NOT NULL REFERENCES customers(customer_id),
    plan            TEXT,
    purchase_date   TEXT,                       -- ISO date
    start_date      TEXT NOT NULL,              -- ISO date
    end_date        TEXT NOT NULL,              -- ISO date
    trip_cost_usd   INTEGER,
    status          TEXT,
    CHECK (end_date >= start_date)
);

-- One row per exclusion (instead of a list squeezed into one text column)
CREATE TABLE policy_exclusions (
    policy_id       TEXT NOT NULL REFERENCES policies(policy_id),
    exclusion       TEXT NOT NULL,              -- "intoxication"
    PRIMARY KEY (policy_id, exclusion)
);

CREATE TABLE claim_history (
    history_id      TEXT PRIMARY KEY,           -- "H-0001"
    customer_id     TEXT NOT NULL REFERENCES customers(customer_id),
    claim_type      TEXT,
    transport_mode  TEXT,
    incident_date   TEXT,                       -- ISO date
    amount_usd      INTEGER,
    decision        TEXT                        -- APPROVED / DENIED
);

CREATE TABLE test_claims (
    claim_id        TEXT PRIMARY KEY,           -- "C-101"
    customer_id     TEXT NOT NULL REFERENCES customers(customer_id),
    policy_id       TEXT NOT NULL REFERENCES policies(policy_id),
    transport_mode  TEXT,
    incident_date   TEXT NOT NULL,              -- ISO date
    filed_date      TEXT NOT NULL,              -- ISO date
    amount_usd      INTEGER,
    description     TEXT
);

-- One row per document attached to a claim
CREATE TABLE claim_documents (
    claim_id        TEXT NOT NULL REFERENCES test_claims(claim_id),
    document        TEXT NOT NULL,              -- "carrier_delay_notice"
    PRIMARY KEY (claim_id, document)
);

-- Indexes on the columns the agent will join and filter on
CREATE INDEX idx_policies_customer   ON policies(customer_id);
CREATE INDEX idx_history_customer    ON claim_history(customer_id);
CREATE INDEX idx_exclusions_text     ON policy_exclusions(exclusion);
"""
# Note on customers.policy_id: customers point to policies AND policies point to customers.
# Two foreign keys pointing at each other is a circle: neither table could be loaded first.
# policies.customer_id -> customers is the enforced link;
# customers.policy_id is kept as a plain column, and the checks script verifies it matches.

ANSWER_KEY_SCHEMA = """
CREATE TABLE expected_decisions (
    claim_id           TEXT PRIMARY KEY,        -- matches test_claims.claim_id in claims.db
    expected_decision  TEXT NOT NULL CHECK (expected_decision IN ('APPROVE', 'DENY', 'ESCALATE'))
);
"""

# Drop order = children first, so foreign keys are never left pointing at nothing.
CLAIMS_TABLES = ["claim_documents", "test_claims", "claim_history",
                 "policy_exclusions", "policies", "customers"]


def load_json(name):
    with open(DATA_DIR / name, encoding="utf-8") as f:
        return json.load(f)


def iso_date(value):
    """Return the date as 'YYYY-MM-DD' text. Raises an error if it is not a real date,
    so a bad date stops the load instead of being stored silently."""
    return date.fromisoformat(str(value).strip()).isoformat()


def rebuild(conn, schema, tables):
    """Re-runnable: drop the tables if they exist, then create them fresh."""
    for t in tables:
        conn.execute(f"DROP TABLE IF EXISTS {t}")   # table names are our own constants, not user input
    conn.executescript(schema)


def load_claims_db():
    customers = load_json("customers.json")
    policies = load_json("policies.json")
    history = load_json("claim_history.json")
    claims = load_json("test_claims.json")

    conn = sqlite3.connect(CLAIMS_DB)
    conn.execute("PRAGMA foreign_keys = ON")       # SQLite only checks foreign keys if you ask
    try:
        with conn:                                  # one transaction: all or nothing
            rebuild(conn, CLAIMS_SCHEMA, CLAIMS_TABLES)

            # Parameterised inserts: the "?" placeholders are filled in by SQLite itself,
            # never by pasting values into the SQL string (that is how SQL injection happens).
            conn.executemany(
                "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(c["customer_id"], c["name"], c["email"], c["phone"], c["country"],
                  iso_date(c["date_of_birth"]), iso_date(c["customer_since"]), c["policy_id"])
                 for c in customers],
            )
            conn.executemany(
                "INSERT INTO policies VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(p["policy_id"], p["customer_id"], p["plan"], iso_date(p["purchase_date"]),
                  iso_date(p["start_date"]), iso_date(p["end_date"]), p["trip_cost_usd"], p["status"])
                 for p in policies],
            )
            conn.executemany(
                "INSERT INTO policy_exclusions (policy_id, exclusion) VALUES (?, ?)",
                [(p["policy_id"], e.strip()) for p in policies for e in p["exclusions"]],
            )
            conn.executemany(
                "INSERT INTO claim_history VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(h["history_id"], h["customer_id"], h["claim_type"], h["transport_mode"],
                  iso_date(h["incident_date"]), h["amount_usd"], h["decision"])
                 for h in history],
            )
            conn.executemany(
                "INSERT INTO test_claims VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(t["claim_id"], t["customer_id"], t["policy_id"], t["transport_mode"],
                  iso_date(t["incident_date"]), iso_date(t["filed_date"]), t["amount_usd"],
                  t["description"])
                 for t in claims],
            )
            conn.executemany(
                "INSERT INTO claim_documents (claim_id, document) VALUES (?, ?)",
                [(t["claim_id"], d.strip()) for t in claims for d in t["documents"]],
            )
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in reversed(CLAIMS_TABLES)}
    finally:
        conn.close()


def load_answer_key_db():
    rows = load_json("expected_decisions.json")
    conn = sqlite3.connect(ANSWER_KEY_DB)
    try:
        with conn:
            rebuild(conn, ANSWER_KEY_SCHEMA, ["expected_decisions"])
            conn.executemany(
                "INSERT INTO expected_decisions VALUES (?, ?)",
                [(r["claim_id"], r["expected_decision"]) for r in rows],
            )
        return conn.execute("SELECT COUNT(*) FROM expected_decisions").fetchone()[0]
    finally:
        conn.close()


def main():
    CLAIMS_DB.parent.mkdir(exist_ok=True)       # stores/ and eval/ are not in git, so create them
    ANSWER_KEY_DB.parent.mkdir(exist_ok=True)
    counts = load_claims_db()
    print(f"{CLAIMS_DB.name}:")
    for table, n in counts.items():
        print(f"  {table:<18} {n:>4} rows")
    print(f"{ANSWER_KEY_DB.name}  (never give this file to the agent):")
    print(f"  {'expected_decisions':<18} {load_answer_key_db():>4} rows")


if __name__ == "__main__":
    main()
