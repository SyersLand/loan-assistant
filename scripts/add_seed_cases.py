"""Add planted synthetic cases that an older database does not have yet (for example L026 and L027), without wiping anything.

    venv\\Scripts\\python scripts\\add_seed_cases.py                 # your current database (LOAN_DB_PATH or the default)
    venv\\Scripts\\python scripts\\add_seed_cases.py --db other.db   # a specific database file

Existing applicants, applications, documents, approvals and the audit log are not touched. New cases are added
as ordinary "submitted" applications and the addition is written to the audit log. Running it twice does nothing
the second time. A case is skipped (and reported) if its loan id or applicant id is already used. Stop the app
first if you can: it keeps the database open, although adding rows is safe while it runs.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import db, seed  # noqa: E402


def main(argv=None, out=print) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", metavar="FILE", help="database file (default: LOAN_DB_PATH or the app's own)")
    args = parser.parse_args(argv)

    path = Path(args.db) if args.db else db.db_path()
    if not path.exists():
        out(f"No database at {path}. Nothing to add to (the app creates it with all cases on first start).")
        return 2
    conn = db.connect(path)
    try:
        db.init_schema(conn)
        if conn.execute("SELECT 1 FROM applicants LIMIT 1").fetchone() is None:
            out("The database has no synthetic data yet. Start the app once, or run the demo; it seeds everything.")
            return 2
        added, skipped = seed.add_missing_cases(conn)
    finally:
        conn.close()
    out(f"Database: {path}")
    out(f"Added: {', '.join(added) if added else 'nothing (already up to date)'}")
    for loan_id, reason in skipped.items():
        out(f"Skipped {loan_id}: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
