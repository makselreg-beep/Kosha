# SPDX-License-Identifier: AGPL-3.0-or-later
"""KOMPAS document types and BOM source metadata used by Abelle assembly import."""


def test_kompas_cad_extensions_are_typed():
    from kosha.cad.process import doc_type, CAD_LABEL

    assert doc_type("housing.m3d") == "part"
    assert doc_type("machine.a3d") == "assembly"
    assert CAD_LABEL["m3d"] == "KOMPAS-3D part"
    assert CAD_LABEL["a3d"] == "KOMPAS-3D assembly"


def test_kompas_bom_source_is_preserved(kosha):
    eng = kosha.client()
    root = eng.call("GET", "/api/folders")["folders"][0]["id"]
    parent = eng.call("POST", "/api/items", {
        "part_number": "KOMPAS-A3D-001", "description": "Test assembly", "item_type": "assembly"
    })["item"]
    child = eng.call("POST", "/api/items", {
        "part_number": "KOMPAS-M3D-001", "description": "Test part", "item_type": "part"
    })["item"]
    eng.call("PATCH", f"/api/items/{parent['id']}/folder", {"folder_id": root})
    bom = eng.call("POST", "/api/boms", {"item_id": parent["id"], "source": "kompas_v21"})
    eng.call("PUT", f"/api/boms/{bom['bom_id']}/lines", {
        "source": "kompas_v21",
        "lines": [{"item_id": child["id"], "qty": 2, "uom": "Nos", "find_number": "1"}]
    })
    result = eng.call("GET", f"/api/boms/{bom['bom_id']}")
    assert result["bom"]["source"] == "kompas_v21"
    assert len(result["lines"]) == 1
    assert result["lines"][0]["part_number"] == "KOMPAS-M3D-001"
    assert result["lines"][0]["qty"] == 2
