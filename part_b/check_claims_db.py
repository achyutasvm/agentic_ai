"""
Claims database: check the SQLite databases against the 5 loader rules, then run some example queries.

  Rule 1  one table per file, primary + foreign keys   -> check 2 (foreign keys valid)
  Rule 2  no lists in a text column                    -> check 4 (+ child-table row counts in check 1)
  Rule 3  dates stored as ISO text (YYYY-MM-DD)        -> check 5
  Rule 4  re-runnable: same row counts every run       -> check 1
  Rule 5  parameterised inserts                        -> not testable here; see the "?" inserts in load_claims.py

  Extra   check 3: customers.policy_id agrees with policies.customer_id
          check 6: the answer key (expected_decisions) is kept out of claims.db

Run:  .venv/bin/python part_b/check_claims_db.py
"""
import json
import sqlite3

from load_claims import ANSWER_KEY_DB, CLAIMS_DB, DATA_DIR

TODAY = "2026-10-15"   # fixed 'today' of the sample data, used for the 12-month history window

# (table, column) pairs that hold dates
DATE_COLUMNS = [
    ("customers", "date_of_birth"), ("customers", "customer_since"),
    ("policies", "purchase_date"), ("policies", "start_date"), ("policies", "end_date"),
    ("claim_history", "incident_date"),
    ("test_claims", "incident_date"), ("test_claims", "filed_date"),
]


def scalar(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()[0]


def show(conn, title, sql, params=()):
    """Run a query and print it as a small table."""
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    print(f"\n>> {title}")
    print("   " + " | ".join(cols))
    for r in rows:
        print("   " + " | ".join(str(v) for v in r))
    print(f"   ({len(rows)} rows)")


def main():
    conn = sqlite3.connect(CLAIMS_DB)
    results = []

    def check(name, ok, detail=""):
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}{'  - ' + detail if detail else ''}")

    # 1. Row counts match the JSON files
    load = lambda f: json.load(open(DATA_DIR / f, encoding="utf-8"))
    policies_json, claims_json = load("policies.json"), load("test_claims.json")
    expected = {
        "customers": len(load("customers.json")),
        "policies": len(policies_json),
        "claim_history": len(load("claim_history.json")),
        "test_claims": len(claims_json),
        "policy_exclusions": sum(len(p["exclusions"]) for p in policies_json),
        "claim_documents": sum(len(c["documents"]) for c in claims_json),
    }
    for table, n in expected.items():
        got = scalar(conn, f"SELECT COUNT(*) FROM {table}")
        check(f"row count {table}", got == n, f"{got} (JSON has {n})")

    # 2. Every foreign key points to a real parent row
    broken = conn.execute("PRAGMA foreign_key_check").fetchall()
    check("foreign keys all valid", not broken, f"{len(broken)} broken" if broken else "")

    # 3. customers.policy_id and policies.customer_id agree (the link we couldn't enforce)
    mismatch = scalar(conn, """SELECT COUNT(*) FROM customers c
                               LEFT JOIN policies p ON p.policy_id = c.policy_id
                               WHERE p.customer_id IS NOT c.customer_id""")
    check("customer <-> policy links agree", mismatch == 0)

    # 4. No lists hiding in text columns
    lists = scalar(conn, "SELECT COUNT(*) FROM policy_exclusions WHERE exclusion LIKE '%[%' OR exclusion LIKE '%,%'") \
        + scalar(conn, "SELECT COUNT(*) FROM claim_documents WHERE document LIKE '%[%' OR document LIKE '%,%'")
    check("exclusions/documents are one item per row", lists == 0)

    # 5. Every date is real ISO text: SQLite's date() returns the same string only for valid YYYY-MM-DD
    for table, col in DATE_COLUMNS:
        bad = scalar(conn, f"SELECT COUNT(*) FROM {table} WHERE {col} IS NOT date({col})")
        check(f"ISO dates {table}.{col}", bad == 0, f"{bad} bad" if bad else "")

    # 6. The answer key is NOT in the agent's database
    in_claims_db = scalar(conn, "SELECT COUNT(*) FROM sqlite_master WHERE name = 'expected_decisions'")
    check("answer key kept out of claims.db", in_claims_db == 0)
    with sqlite3.connect(ANSWER_KEY_DB) as key:
        check("answer key in answer_key.db", scalar(key, "SELECT COUNT(*) FROM expected_decisions") == 11)

    print(f"\n{sum(results)}/{len(results)} checks passed")

    # ---------------------------------------------------------------------
    # Example queries: the kind of question the claims agent will ask later.
    # Note the "?" placeholders: values are passed separately, never pasted into SQL.
    # ---------------------------------------------------------------------
    print("\n" + "=" * 80 + "\nEXAMPLE QUERIES\n" + "=" * 80)

    show(conn, "Filter on ONE exclusion: how many policies exclude 'intoxication'?",
         "SELECT COUNT(*) AS policies FROM policy_exclusions WHERE exclusion = ?", ("intoxication",))

    show(conn, "Date comparison: was the policy active on the incident date? Filed within 90 days?",
         """SELECT t.claim_id, t.incident_date, p.start_date, p.end_date,
                   t.incident_date BETWEEN p.start_date AND p.end_date            AS policy_active,
                   CAST(julianday(t.filed_date) - julianday(t.incident_date) AS INT) AS days_to_file
            FROM test_claims t JOIN policies p ON p.policy_id = t.policy_id
            ORDER BY t.claim_id""")

    show(conn, "Child table: documents attached to each test claim",
         """SELECT claim_id, GROUP_CONCAT(document, ', ') AS documents
            FROM claim_documents GROUP BY claim_id ORDER BY claim_id""")

    show(conn, f"History: each test claimant's past claims in the 12 months before {TODAY}",
         """SELECT t.claim_id, t.customer_id,
                   COUNT(h.history_id)                                  AS claims_last_12m,
                   SUM(CASE WHEN h.decision = 'DENIED' THEN 1 ELSE 0 END) AS denied
            FROM test_claims t
            LEFT JOIN claim_history h
                   ON h.customer_id = t.customer_id
                  AND h.incident_date >  date(?, '-12 months')
                  AND h.incident_date <= ?
            GROUP BY t.claim_id ORDER BY t.claim_id""", (TODAY, TODAY))
    conn.close()


if __name__ == "__main__":
    main()
