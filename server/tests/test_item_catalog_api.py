# SPDX-License-Identifier: AGPL-3.0-or-later
"""Folder-based Item catalogue and explicit version-aware Item/document links."""


def test_item_catalog_uses_shared_folder_tree_and_lists_items(kosha):
    eng = kosha.client()
    root = eng.call("GET", "/api/folders")["folders"][0]["id"]
    folder = eng.call("POST", "/api/folders", {"parent_id": root, "name": "Mechanical"})["folder"]["id"]
    item = eng.call("POST", "/api/items", {"part_number": "CAT-0001", "description": "Housing"})["item"]
    eng.call("PATCH", f"/api/items/{item['id']}/folder", {"folder_id": folder})
    result = eng.call("GET", f"/api/item-catalog?folder_id={folder}")
    assert [x["id"] for x in result["items"]] == [item["id"]]
    assert next(x for x in result["folders"] if x["id"] == folder)["item_count"] == 1


def test_item_document_links_can_pin_a_version_and_follow_latest(kosha):
    eng = kosha.client()
    root = eng.call("GET", "/api/folders")["folders"][0]["id"]
    item = eng.call("POST", "/api/items", {"part_number": "CAT-0002", "description": "Bracket"})["item"]
    uploaded = eng.call("POST", "/api/documents/upload",
                        files={"file": ("bracket.txt", b"first revision")},
                        fields={"folder_id": str(root)})["documents"][0]
    doc_id = uploaded["id"]
    versions = eng.call("GET", f"/api/documents/{doc_id}")["versions"]
    first_version_id = versions[0]["id"]

    link = eng.call("POST", f"/api/items/{item['id']}/documents", {
        "document_id": doc_id, "role": "reference", "configuration": "EXEC-01",
        "version_policy": "pinned", "version_id": first_version_id})["link"]
    assert link["effective_version"] == 1
    assert link["configuration"] == "EXEC-01"

    eng.call("POST", f"/api/documents/{doc_id}/checkout")
    eng.call("POST", f"/api/documents/{doc_id}/checkin", files={"file": ("bracket.txt", b"second revision")},
             fields={"comment": "update"})
    pinned = eng.call("GET", f"/api/items/{item['id']}/documents")["links"][0]
    assert pinned["effective_version"] == 1
    assert pinned["version_policy"] == "pinned"

    eng.call("PATCH", f"/api/item-document-links/{link['link_id']}", {"version_policy": "latest"})
    latest = eng.call("GET", f"/api/items/{item['id']}/documents")["links"][0]
    assert latest["effective_version"] == 2
    assert latest["version_policy"] == "latest"

    eng.call("DELETE", f"/api/item-document-links/{link['link_id']}")
    assert eng.call("GET", f"/api/items/{item['id']}/documents")["links"] == []
    assert eng.call("GET", f"/api/documents/{doc_id}")["latest_version"] == 2
