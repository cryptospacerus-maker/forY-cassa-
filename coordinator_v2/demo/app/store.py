"""Synthetic inventory command used by the V2 lab."""

import json
import sys


def select(items, category):
    if category == "all":
        return items
    return [item for item in items if item.get("category") == category]


if __name__ == "__main__":
    query = json.load(sys.stdin)
    print(json.dumps(select(query["items"], query["category"])))
