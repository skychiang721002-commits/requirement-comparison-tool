import io
from pathlib import Path

from openpyxl import Workbook, load_workbook

REPO_ROOT = Path(__file__).resolve().parents[2]
SA_CSV = REPO_ROOT / "sample_data" / "historical_sa_sample.csv"
INCOMING_CSV = REPO_ROOT / "sample_data" / "incoming_customer_req_sample.csv"


def _make_sample_sa_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "SA"
    ws.append(
        [
            "ID",
            "A_CustomerObjectID",
            "Specification Analysis",
            "SA_Chinese",
            "A_Category_SA",
            "A_CategorySupport",
            "A_ObjectType",
            "A_ASIL",
            "A_CySec",
            "A_SystemFeature",
            "A_Target_Doc",
            "QA_Question",
            "QA_Answer",
        ]
    )
    ws.append(
        [
            "SA001", "", "1.0 Power Heading", "電源標題", "", "",
            "Heading", "", "", "", "", "", "",
        ]
    )
    ws.append(
        [
            "SA002",
            "XLSX-PWR-01",
            "Device shall operate from 9.0 V to 16.0 V DC across -40°C to +85°C.",
            "電源與溫度規格",
            "HW",
            "TE",
            "Non Functional Requirement, product relevant",
            "not safety relevant",
            "No",
            "Power Management",
            "HW Spec",
            "Any derating above 75°C?",
            "20% luminance derating permitted.",
        ]
    )
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_csv_single_and_batch_compare_export(test_client) -> None:
    sa_bytes = SA_CSV.read_bytes()

    # 1. Preview historical SA CSV
    preview = test_client.post(
        "/api/v1/imports/preview",
        files={"file": ("historical_sa_sample.csv", sa_bytes, "text/csv")},
    )
    assert preview.status_code == 200
    prev_data = preview.json()
    assert prev_data["suggested_mapping"]["content"] == "Specification Analysis"
    assert prev_data["suggested_mapping"]["category_sa"] == "A_Category_SA"
    assert prev_data["total_rows"] == 15

    # 2. Commit historical SA CSV (3 Heading rows skipped, 12 requirements imported)
    commit = test_client.post(
        "/api/v1/imports/commit",
        files={"file": ("historical_sa_sample.csv", sa_bytes, "text/csv")},
        data={
            "source_project": "SYN_SA_2026",
            "skip_headings": "true",
        },
    )
    assert commit.status_code == 200
    commit_data = commit.json()
    assert commit_data["imported_count"] == 12
    assert commit_data["skipped_count"] == 3
    assert commit_data["qa_created_count"] == 12
    assert commit_data["embedded_count"] == 12

    # 3. Single compare (should retrieve UTE-80-811 requirement with Q&A)
    compare = test_client.post(
        "/api/v1/compare",
        json={
            "query": (
                "Electronic reliability prediction must follow UTE-80-811 temperature profile."
            ),
            "top_k": 3,
        },
    )
    assert compare.status_code == 200
    matches = compare.json()["matches"]
    assert len(matches) == 3
    top = matches[0]
    assert top["requirement"]["customer_object_id"] == "SYN-REL-001(A)"
    assert top["requirement"]["category_sa"] == "HW"
    assert len(top["requirement"]["qa_items"]) == 1
    assert top["requirement"]["section_heading"] == "1.2 Environmental & Mechanical Validation"

    # 4. Batch compare incoming customer CSV (1 Heading skipped, 6 rows compared)
    inc_bytes = INCOMING_CSV.read_bytes()
    batch = test_client.post(
        "/api/v1/compare/batch",
        files={"file": ("incoming_customer_req_sample.csv", inc_bytes, "text/csv")},
        data={"skip_headings": "true", "top_k": "3"},
    )
    assert batch.status_code == 200
    batch_data = batch.json()
    assert batch_data["compared_rows"] == 6
    assert batch_data["skipped_headings"] == 1
    assert batch_data["rows"][0]["customer_object_id"] == "NEW-DISP-001(0)"
    assert len(batch_data["rows"][0]["matches"]) == 3

    # 5. Export batch comparison as .xlsx workbook
    export = test_client.post(
        "/api/v1/compare/batch/export",
        files={"file": ("incoming_customer_req_sample.csv", inc_bytes, "text/csv")},
        data={"skip_headings": "true", "top_k": "2"},
    )
    assert export.status_code == 200
    assert "spreadsheetml" in export.headers["content-type"]
    wb = load_workbook(io.BytesIO(export.content))
    assert "Comparison_Results" in wb.sheetnames
    assert "Summary" in wb.sheetnames
    assert wb["Comparison_Results"].max_row == 7  # header + 6 rows


def test_import_xlsx_and_template_download(test_client) -> None:
    tpl = test_client.get("/api/v1/imports/template")
    assert tpl.status_code == 200
    tpl_wb = load_workbook(io.BytesIO(tpl.content))
    assert "SA" in tpl_wb.sheetnames

    xlsx_bytes = _make_sample_sa_xlsx()
    commit = test_client.post(
        "/api/v1/imports/commit",
        files={
            "file": (
                "synthetic_sa.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"source_project": "XLSX_PROJ", "skip_headings": "true"},
    )
    assert commit.status_code == 200
    assert commit.json()["imported_count"] == 1
    assert commit.json()["skipped_count"] == 1

    listed = test_client.get("/api/v1/requirements", params={"source_project": "XLSX_PROJ"})
    assert listed.status_code == 200
    item = listed.json()["items"][0]
    assert item["section_heading"] == "1.0 Power Heading"
    assert item["customer_object_id"] == "XLSX-PWR-01"
    assert len(item["qa_items"]) == 1
