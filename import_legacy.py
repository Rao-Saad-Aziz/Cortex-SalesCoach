"""Import starter calls for an explicitly assigned local rep. Keep the starter DB intact."""

import argparse, json, sqlite3
from pathlib import Path
from store import db, migrate
from analysis_engine import WEIGHTS


def migrate_rep(path, old_rep, owner):
    migrate()
    source = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    try:
        with db() as c:
            if not c.execute(
                "SELECT 1 FROM users WHERE name=? AND role='rep'", (owner,)
            ).fetchone():
                raise ValueError("Create the destination rep first.")
            for row in source.execute(
                "SELECT * FROM calls WHERE rep=? AND demo=0", (old_rep,)
            ):
                data = json.loads(row["report"])
                turns = data["transcript"]
                for i, t in enumerate(turns):
                    t["id"] = f"legacy-{i + 1}"
                review = data["review"]

                def translate(item, text):
                    if not item:
                        return None
                    citation = item["evidence"]
                    return {
                        "text": text,
                        "evidence": {
                            "turn": f"legacy-{citation['turn']}",
                            "quote": citation["quote"],
                        },
                    }

                report = {
                    k: None for k in ("goal", "objection", "decision", "next_step")
                }
                for k in WEIGHTS:
                    item = review.get(k)
                    report[k] = (
                        translate(item, "Imported rubric rating.")
                        | {"points": item["points"]}
                        if item
                        else None
                    )
                report["coaching"] = [
                    translate(x, x["action"]) for x in review["coaching"]
                ]
                from analysis_engine import validate

                report = validate(json.dumps(report), turns)
                c.execute(
                    """INSERT OR IGNORE INTO calls_v2(id,title,owner,created,duration,mapping,status,turns,report)
                VALUES(?,?,?,?,?,'mixed','Archived',?,?)""",
                    (
                        row["id"],
                        "Imported call · " + old_rep,
                        owner,
                        row["created_at"],
                        max(t["end"] for t in turns),
                        json.dumps(turns),
                        json.dumps(report),
                    ),
                )
    finally:
        source.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("starter_db")
    p.add_argument("old_rep")
    p.add_argument("new_rep")
    args = p.parse_args()
    migrate_rep(args.starter_db, args.old_rep, args.new_rep)
