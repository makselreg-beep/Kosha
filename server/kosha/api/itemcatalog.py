# SPDX-License-Identifier: AGPL-3.0-or-later
"""Folder-based Item catalogue and explicit version-aware Item/document relationships."""
from __future__ import annotations

from .. import access, db, lifecycle
from ..web import Req, api, bad, conflict, not_found
from .core import DOC_SELECT, _with_preview


def _item_or_404(item_id: int) -> dict:
    item = db.one("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item:
        raise not_found("Item not found")
    access.check_item(item_id)
    return item


def _link_rows(item_id: int) -> list[dict]:
    names = lifecycle.user_names()
    rows = db.rows(
        "SELECT l.id AS link_id, l.item_id, l.document_id, l.role, l.configuration, l.version_policy, "
        "l.version_id, l.created_at AS linked_at, d.filename, d.ext, d.doc_type, d.revision, d.state, "
        "d.latest_version, d.checked_out_by, v.version AS pinned_version, v.revision AS pinned_revision, "
        "v.size AS pinned_size FROM item_documents l JOIN documents d ON d.id = l.document_id "
        "LEFT JOIN versions v ON v.id = l.version_id "
        "WHERE l.item_id = ? AND l.active = 1 AND d.deleted = 0 ORDER BY l.id",
        (item_id,))
    out = []
    for row in rows:
        try:
            lifecycle.doc_or_404(row["document_id"])
        except Exception:
            continue
        row["effective_version"] = row["pinned_version"] if row["version_policy"] == "pinned" else row["latest_version"]
        row["effective_revision"] = row["pinned_revision"] if row["version_policy"] == "pinned" else row["revision"]
        out.append(row)
    return out


@api("GET", "/api/item-catalog")
def item_catalog(req: Req):
    """Return the shared Explorer folder tree with visible Items grouped by folder."""
    sc = access.scope()
    folders = db.rows(
        "SELECT f.id, f.parent_id, f.name, f.created_at, "
        "(SELECT COUNT(*) FROM items i WHERE i.folder_id = f.id" + sc.items() + ") AS item_count "
        "FROM folders f WHERE 1 = 1" + sc.folders() + " ORDER BY f.name COLLATE NOCASE")
    where = ["1 = 1"] + [sc.items()]
    params: list = []
    if req.q("folder_id"):
        where.append("i.folder_id = ?")
        params.append(int(req.q("folder_id")))
    q = (req.q("q") or "").strip()
    if q:
        where.append("(i.part_number LIKE ? OR i.description LIKE ?)")
        params.extend([f"%{q}%"] * 2)
    if req.q("state"):
        where.append("i.state = ?")
        params.append(req.q("state"))
    items = db.rows(
        "SELECT i.id, i.part_number, i.description, i.item_type, i.material, i.revision, i.state, i.make_buy, "
        "i.folder_id, i.updated_at, (SELECT COUNT(*) FROM item_documents l JOIN documents d "
        "ON d.id = l.document_id WHERE l.item_id = i.id AND l.active = 1 AND d.deleted = 0) AS linked_files "
        "FROM items i WHERE " + " AND ".join(where) + " ORDER BY i.part_number LIMIT 1000", params)
    return {"folders": folders, "items": items}


@api("PATCH", "/api/items/{id:int}/folder", role="engineer")
def move_item(req: Req):
    iid = req.int_param("id")
    item = _item_or_404(iid)
    folder_id = req.b("folder_id")
    if folder_id in (None, "", 0, "0"):
        folder_id = None
    else:
        folder_id = int(folder_id)
        lifecycle.folder_or_404(folder_id)
    db.update("items", iid, {"folder_id": folder_id, "updated_at": db.now()})
    db.audit(req.uid, "item_move", "item", iid, f"{item['folder_id']} -> {folder_id}")
    return {"item_id": iid, "folder_id": folder_id}


@api("GET", "/api/items/{id:int}/documents")
def item_documents(req: Req):
    iid = req.int_param("id")
    _item_or_404(iid)
    return {"links": _link_rows(iid)}


@api("POST", "/api/items/{id:int}/documents", role="engineer")
def link_document(req: Req):
    iid = req.int_param("id")
    _item_or_404(iid)
    try:
        did = int(req.b("document_id"))
    except (TypeError, ValueError):
        raise bad("Choose a file to link.")
    doc = lifecycle.doc_or_404(did)
    role = (req.b("role") or "reference").strip().lower()
    if role not in ("model_3d", "drawing", "neutral", "pdf", "specification", "reference"):
        raise bad("Choose a supported file role.")
    configuration = " ".join(str(req.b("configuration") or "").split())[:120]
    policy = req.b("version_policy") or "latest"
    if policy not in ("latest", "pinned"):
        raise bad("Version policy must be latest or pinned.")
    version_id = req.b("version_id")
    if policy == "pinned":
        try:
            version_id = int(version_id)
        except (TypeError, ValueError):
            raise bad("Choose the exact file version to pin.")
        if not db.scalar("SELECT 1 FROM versions WHERE id = ? AND document_id = ?", (version_id, did)):
            raise bad("That version does not belong to this file.")
    else:
        version_id = None
    old = db.one("SELECT * FROM item_documents WHERE item_id = ? AND document_id = ? "
                 "AND configuration = ? AND active = 1", (iid, did, configuration))
    if old:
        raise conflict("This file is already linked to this Item and configuration.")
    now = db.now()
    with db.tx():
        lid = db.insert("item_documents", {"item_id": iid, "document_id": did, "role": role,
            "configuration": configuration, "version_policy": policy, "version_id": version_id, "active": 1,
            "created_by": req.uid, "created_at": now, "updated_by": req.uid, "updated_at": now})
        db.insert("item_document_events", {"link_id": lid, "item_id": iid, "document_id": did,
            "version_id": version_id, "action": "linked", "role": role, "configuration": configuration,
            "version_policy": policy, "user_id": req.uid, "at": now, "note": ""})
        # Keep the legacy primary link populated for old Kosha workflows when it is still free.
        if not doc.get("item_id"):
            db.update("documents", did, {"item_id": iid})
        db.audit(req.uid, "item_document_link", "item", iid, f"document {did}, {configuration or 'default'}")
    return {"link": next(x for x in _link_rows(iid) if x["link_id"] == lid)}


@api("PATCH", "/api/item-document-links/{id:int}", role="engineer")
def update_link(req: Req):
    lid = req.int_param("id")
    link = db.one("SELECT * FROM item_documents WHERE id = ? AND active = 1", (lid,))
    if not link:
        raise not_found("Item/file link not found.")
    _item_or_404(link["item_id"])
    doc = lifecycle.doc_or_404(link["document_id"])
    upd = {}
    if "role" in (req.body or {}):
        role = req.b("role")
        if role not in ("model_3d", "drawing", "neutral", "pdf", "specification", "reference"):
            raise bad("Choose a supported file role.")
        upd["role"] = role
    if "configuration" in (req.body or {}):
        upd["configuration"] = " ".join(str(req.b("configuration") or "").split())[:120]
    if "version_policy" in (req.body or {}):
        policy = req.b("version_policy")
        if policy not in ("latest", "pinned"):
            raise bad("Version policy must be latest or pinned.")
        upd["version_policy"] = policy
        if policy == "latest":
            upd["version_id"] = None
        else:
            try:
                vid = int(req.b("version_id"))
            except (TypeError, ValueError):
                raise bad("Choose the exact file version to pin.")
            if not db.scalar("SELECT 1 FROM versions WHERE id = ? AND document_id = ?", (vid, doc["id"])):
                raise bad("That version does not belong to this file.")
            upd["version_id"] = vid
    if not upd:
        return {"link": link}
    upd.update({"updated_by": req.uid, "updated_at": db.now()})
    with db.tx():
        db.update("item_documents", lid, upd)
        fresh = db.one("SELECT * FROM item_documents WHERE id = ?", (lid,))
        db.insert("item_document_events", {"link_id": lid, "item_id": link["item_id"],
            "document_id": link["document_id"], "version_id": fresh["version_id"],
            "action": "updated", "role": fresh["role"], "configuration": fresh["configuration"],
            "version_policy": fresh["version_policy"], "user_id": req.uid, "at": db.now(),
            "note": ",".join(upd.keys())})
        db.audit(req.uid, "item_document_update", "item", link["item_id"], f"link {lid}: {','.join(upd)}")
    return {"link": next(x for x in _link_rows(link["item_id"]) if x["link_id"] == lid)}


@api("DELETE", "/api/item-document-links/{id:int}", role="engineer")
def unlink_document(req: Req):
    lid = req.int_param("id")
    link = db.one("SELECT * FROM item_documents WHERE id = ? AND active = 1", (lid,))
    if not link:
        raise not_found("Item/file link not found.")
    _item_or_404(link["item_id"])
    lifecycle.doc_or_404(link["document_id"])
    with db.tx():
        db.update("item_documents", lid, {"active": 0, "updated_by": req.uid, "updated_at": db.now()})
        db.insert("item_document_events", {"link_id": lid, "item_id": link["item_id"],
            "document_id": link["document_id"], "version_id": link["version_id"],
            "action": "unlinked", "role": link["role"], "configuration": link["configuration"],
            "version_policy": link["version_policy"], "user_id": req.uid, "at": db.now(), "note": ""})
        # Only clear the compatibility pointer when it points at this Item and no active link remains.
        remaining = db.scalar("SELECT 1 FROM item_documents WHERE document_id = ? AND item_id = ? AND active = 1",
                              (link["document_id"], link["item_id"]))
        if not remaining:
            db.execute("UPDATE documents SET item_id = NULL WHERE id = ? AND item_id = ?",
                       (link["document_id"], link["item_id"]))
        db.audit(req.uid, "item_document_unlink", "item", link["item_id"], f"document {link['document_id']}")
    return {"ok": True}


@api("GET", "/api/items/{id:int}/document-events")
def item_document_events(req: Req):
    iid = req.int_param("id")
    _item_or_404(iid)
    rows = db.rows("SELECT e.*, u.full_name AS user_name FROM item_document_events e LEFT JOIN users u "
                   "ON u.id = e.user_id WHERE e.item_id = ? ORDER BY e.id DESC LIMIT 200", (iid,))
    return {"events": rows}
