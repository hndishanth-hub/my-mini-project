import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def split_into_chunks(text: str, words_per_chunk: int = 220, overlap: int = 40) -> list[str]:
    words = text.split()
    if not words:
        return []

    step = max(1, words_per_chunk - overlap)
    return [
        " ".join(words[start:start + words_per_chunk])
        for start in range(0, len(words), step)
    ]


class KnowledgeStore:
    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY,
                    owner TEXT NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT,
                    kind TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
                    owner UNINDEXED,
                    source_id UNINDEXED,
                    title,
                    url UNINDEXED,
                    kind UNINDEXED,
                    content,
                    tokenize='porter unicode61'
                )
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _insert_source(
        self,
        connection: sqlite3.Connection,
        owner: str,
        title: str,
        kind: str,
        text: str,
        url: str | None = None,
    ) -> int:
        cursor = connection.execute(
            "INSERT INTO sources (owner, title, url, kind) VALUES (?, ?, ?, ?)",
            (owner, title, url, kind),
        )
        source_id = cursor.lastrowid
        connection.executemany(
            """
            INSERT INTO chunks (owner, source_id, title, url, kind, content)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (owner, source_id, title, url, kind, chunk)
                for chunk in split_into_chunks(text)
            ],
        )
        return source_id

    def add_document(self, owner: str, title: str, text: str) -> int:
        with self._connect() as connection:
            return self._insert_source(connection, owner, title, "document", text)

    def replace_web_results(
        self,
        owner: str,
        results: list[dict[str, str]],
    ) -> None:
        with self._connect() as connection:
            old_sources = connection.execute(
                "SELECT id FROM sources WHERE owner = ? AND kind = 'web'",
                (owner,),
            ).fetchall()
            connection.executemany(
                "DELETE FROM chunks WHERE source_id = ?",
                [(row["id"],) for row in old_sources],
            )
            connection.execute(
                "DELETE FROM sources WHERE owner = ? AND kind = 'web'",
                (owner,),
            )
            for result in results:
                text = result.get("content", "").strip()
                if text:
                    self._insert_source(
                        connection,
                        owner,
                        result["title"],
                        "web",
                        text,
                        result["url"],
                    )

    def retrieve(
        self,
        owner: str,
        query: str,
        kind: str,
        limit: int = 6,
    ) -> list[dict[str, str]]:
        terms = list(dict.fromkeys(re.findall(r"[\w'-]{2,}", query, flags=re.UNICODE)))[:12]
        if not terms:
            return []

        match_query = " OR ".join(f'"{term}"' for term in terms)
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT title, url, kind, content
                FROM chunks
                WHERE chunks MATCH ? AND owner = ? AND kind = ?
                ORDER BY bm25(chunks, 0.0, 0.0, 4.0, 0.0, 1.0)
                LIMIT ?
                """,
                (match_query, owner, kind, limit),
            ).fetchall()

        return [dict(row) for row in rows]

    def list_documents(self, owner: str) -> list[dict[str, str | int]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, title, created_at
                FROM sources
                WHERE owner = ? AND kind = 'document'
                ORDER BY id DESC
                """,
                (owner,),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_document(self, owner: str, source_id: int) -> bool:
        with self._connect() as connection:
            source = connection.execute(
                "SELECT id FROM sources WHERE id = ? AND owner = ? AND kind = 'document'",
                (source_id, owner),
            ).fetchone()
            if source is None:
                return False
            connection.execute("DELETE FROM chunks WHERE source_id = ?", (source_id,))
            connection.execute("DELETE FROM sources WHERE id = ?", (source_id,))
        return True
