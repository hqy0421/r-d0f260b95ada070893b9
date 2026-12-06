"""Production documents share the local SQLite file, with independent revision checks."""

import json
from contextlib import closing
from datetime import datetime, timezone

from practiceturn.session import Conflict


class ProductionStore:
    def __init__(self, existing):
        self.existing = existing
        with existing.connection(write=True) as database:
            database.execute(
                "CREATE TABLE IF NOT EXISTS production ("
                "category TEXT NOT NULL, name TEXT NOT NULL, revision INTEGER NOT NULL, "
                "updated TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(category, name))"
            )

    @staticmethod
    def previous(database, category, name, default):
        with closing(database.execute(
            "SELECT revision, updated, body FROM production WHERE category=? AND name=?", (category, name)
        )) as cursor:
            row = cursor.fetchone()
        if row is None:
            return {"revision": 0, "updated": None, "data": default}
        return {"revision": row[0], "updated": row[1], "data": json.loads(row[2])}

    def read(self, category, name, default):
        with self.existing.connection() as database:
            return self.previous(database, category, name, default)

    def update(self, category, name, revision, default, convert):
        with self.existing.connection(write=True) as database:
            prior = self.previous(database, category, name, default)
            if type(revision) is not int or prior["revision"] != revision:
                raise Conflict("已有新修改，先刷新这张工作单。")
            data = convert(prior["data"])
            stamp = datetime.now(timezone.utc).isoformat()
            document = json.dumps(data, ensure_ascii=False)
            if len(document.encode("utf-8")) > 480_000:
                raise ValueError("本地工作资料超过可保存的大小。")
            result = prior["revision"] + 1
            database.execute(
                "INSERT INTO production VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(category, name) DO UPDATE SET revision=excluded.revision, "
                "updated=excluded.updated, body=excluded.body",
                (category, name, result, stamp, document),
            )
        return {"revision": result, "updated": stamp, "data": data}
