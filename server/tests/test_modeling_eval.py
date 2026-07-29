from __future__ import annotations

import json
from pathlib import Path


def test_stored_real_public_document_evaluation_report() -> None:
    repository = Path(__file__).parents[2]
    report = json.loads(
        (repository / "docs" / "modeling-eval-results.json").read_text(
            encoding="utf-8"
        )
    )
    sources = {
        item["document"]: item
        for item in json.loads(
            (
                repository / "examples" / "modeling-eval" / "sources.json"
            ).read_text(encoding="utf-8")
        )
    }
    assert report["provider"] == "DeepSeekProvider"
    assert report["model"] == "deepseek-v4-pro"
    assert report["corpus_documents"] == 5
    assert len(report["documents"]) == 5
    assert any(item["status"] == "success" for item in report["documents"])
    for item in report["documents"]:
        assert item["sha256"] == sources[item["document"]]["sha256"]
        assert len(item["sha256"]) == 64
        assert item["status"] in {"success", "failed"}
        for object_name in ("nodes", "edges"):
            metrics = item[object_name]
            assert metrics["tp"] + metrics["fp"] + metrics["fn"] >= 1
            assert all(
                0.0 <= metrics[name] <= 1.0 for name in ("accuracy", "precision", "recall", "f1")
            )
