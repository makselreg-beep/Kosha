# SPDX-License-Identifier: AGPL-3.0-or-later
"""Item catalogue folders and explicit, version-aware Item ↔ document links.

Items live in the existing folder tree so access rules, navigation and folder maintenance stay familiar.
The legacy documents.item_id column remains the primary/compatibility link; item_documents is the authoritative
many-to-many relation and records which CAD configuration and document version an Item uses.
"""
from __future__ import annotations

SQL = """
CREATE TABLE IF NOT EXISTS item_documents (
  id INTEGER PRIMARY KEY,
  item_id INTEGER NOT NULL REFERENCES items(id),
  document_id INTEGER NOT NULL REFERENCES documents(id),
  role TEXT NOT NULL DEFAULT 'reference',
  configuration TEXT NOT NULL DEFAULT '',
  version_policy TEXT NOT NULL DEFAULT 'latest',
  version_id INTEGER REFERENCES versions(id),
  active INTEGER NOT NULL DEFAULT 1,
  created_by INTEGER,
  created_at TEXT NOT NULL,
  updated_by INTEGER,
  updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_item_documents_active
  ON item_documents(item_id, document_id, configuration) WHERE active = 1;
CREATE INDEX IF NOT EXISTS ix_item_documents_item ON item_documents(item_id, active);
CREATE INDEX IF NOT EXISTS ix_item_documents_document ON item_documents(document_id, active);

CREATE TABLE IF NOT EXISTS item_document_events (
  id INTEGER PRIMARY KEY,
  link_id INTEGER,
  item_id INTEGER NOT NULL REFERENCES items(id),
  document_id INTEGER NOT NULL REFERENCES documents(id),
  version_id INTEGER REFERENCES versions(id),
  action TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT '',
  configuration TEXT NOT NULL DEFAULT '',
  version_policy TEXT NOT NULL DEFAULT 'latest',
  user_id INTEGER,
  at TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_item_document_events_item ON item_document_events(item_id, id);
CREATE INDEX IF NOT EXISTS ix_item_document_events_document ON item_document_events(document_id, id);
"""


def up(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(items)").fetchall()}
    if "folder_id" not in cols:
        conn.execute("ALTER TABLE items ADD COLUMN folder_id INTEGER REFERENCES folders(id)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_items_folder ON items(folder_id)")

    # Existing parts inherit the folder of their first live, associated file.
    conn.execute(
        "UPDATE items SET folder_id = (SELECT d.folder_id FROM documents d "
        "WHERE d.item_id = items.id AND d.deleted = 0 ORDER BY d.id LIMIT 1) "
        "WHERE folder_id IS NULL"
    )

    # Backfill the explicit relation from the legacy one-to-many column. Existing links follow the latest version.
    conn.execute(
        "INSERT INTO item_documents(item_id, document_id, role, configuration, version_policy, active, "
        "created_by, created_at, updated_by, updated_at) "
        "SELECT d.item_id, d.id, 'reference', '', 'latest', 1, d.created_by, d.created_at, "
        "d.created_by, d.updated_at FROM documents d "
        "WHERE d.item_id IS NOT NULL AND d.deleted = 0 "
        "AND NOT EXISTS (SELECT 1 FROM item_documents l WHERE l.item_id = d.item_id "
        "AND l.document_id = d.id AND l.configuration = '' AND l.active = 1)"
    )
