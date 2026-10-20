#!/usr/bin/env python3
"""Dry-run-first MongoDB export for the compatibility migration."""
import argparse
import json
from datetime import datetime
from pathlib import Path

from bson import json_util
from pymongo import MongoClient


COLLECTIONS = (
    "users", "departments", "years_sems", "courses", "attendance",
    "marks", "messages", "requests", "resources", "announcements",
    "books", "issued_books", "fines", "settings",
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mongo-uri", required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    client = MongoClient(args.mongo_uri)
    database = client[args.database]
    report = {"dry_run": args.dry_run, "collections": {}, "created_at": datetime.utcnow().isoformat()}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)

    for name in COLLECTIONS:
        count = database[name].count_documents({})
        report["collections"][name] = {"source_count": count}
        if not args.dry_run:
            records = list(database[name].find({}))
            target = output / f"{name}.json"
            target.write_text(
                json_util.dumps(records, json_options=json_util.RELAXED_JSON_OPTIONS),
                encoding="utf-8",
            )
            report["collections"][name]["exported"] = len(records)
            report["collections"][name]["file"] = str(target)
    (output / "migration-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
