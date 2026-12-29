def test_health_and_requirements_qa_crud(test_client) -> None:
    health = test_client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["requirement_count"] == 0
    assert health.json()["embedding_provider"] == "mock"

    # Create
    create_resp = test_client.post(
        "/api/v1/requirements",
        json={
            "source_project": "ProjA",
            "customer_object_id": "SYN-001",
            "content": "Display shall support 2560x1440 resolution in landscape mode.",
            "content_zh": "顯示器須支援 2560x1440 橫向解析度。",
            "category_sa": "System",
            "category_support": "HW",
            "object_type": "Functional Requirement",
            "asil": "not safety relevant",
            "cysec": "No",
            "qa_items": [
                {
                    "question": "Is portrait mode required?",
                    "answer": "No, landscape only.",
                }
            ],
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    req_id = created["id"]
    assert created["has_embedding"] is True
    assert len(created["qa_items"]) == 1

    # Filter options
    filters = test_client.get("/api/v1/requirements/filters")
    assert filters.status_code == 200
    assert "ProjA" in filters.json()["source_projects"]
    assert "System" in filters.json()["categories_sa"]

    # Update requirement
    patch_resp = test_client.patch(
        f"/api/v1/requirements/{req_id}",
        json={"category_sa": "HW"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["category_sa"] == "HW"

    # Add second Q&A item
    qa_resp = test_client.post(
        f"/api/v1/requirements/{req_id}/qa",
        json={"question": "Frame rate target?", "answer": "60 Hz minimum."},
    )
    assert qa_resp.status_code == 201
    qa_id = qa_resp.json()["id"]

    # Update Q&A item
    qa_patch = test_client.patch(
        f"/api/v1/requirements/{req_id}/qa/{qa_id}",
        json={"answer": "60 Hz nominal, 50 Hz min."},
    )
    assert qa_patch.status_code == 200
    assert "50 Hz" in qa_patch.json()["answer"]

    # Rebuild embeddings
    rebuild = test_client.post("/api/v1/index/rebuild")
    assert rebuild.status_code == 200
    assert rebuild.json()["rebuilt_count"] == 1

    # Delete Q&A item
    qa_del = test_client.delete(f"/api/v1/requirements/{req_id}/qa/{qa_id}")
    assert qa_del.status_code == 204

    # Delete requirement
    req_del = test_client.delete(f"/api/v1/requirements/{req_id}")
    assert req_del.status_code == 204

    missing = test_client.get(f"/api/v1/requirements/{req_id}")
    assert missing.status_code == 404
