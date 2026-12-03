"""Read-only test bridge: executes prepared SELECT queries using Python SQLite."""
import json
import os
import sqlite3
import sys
from pathlib import Path

request = json.load(sys.stdin)
if not request["sql"].lstrip().upper().startswith("SELECT "):
    raise RuntimeError("Only SELECT is permitted in the M08 characterization bridge.")
uri = Path(os.environ["M08_DB"]).resolve().as_uri() + "?mode=ro"
with sqlite3.connect(uri, uri=True) as db:
    db.row_factory = sqlite3.Row
    rows = db.execute(request["sql"], request["params"]).fetchall()
    json.dump([dict(r) for r in rows], sys.stdout, ensure_ascii=True)
