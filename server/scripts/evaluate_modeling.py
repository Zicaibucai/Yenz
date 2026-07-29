#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.services.document_modeling import (
    extract_entities,
    extract_relationships,
    parse_document,
)
from app.services.model_provider import get_model_provider


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate document-to-process node and edge extraction."
    )
    default_corpus = Path(__file__).parents[2] / "examples" / "modeling-eval"
    parser.add_argument("--corpus", type=Path, default=default_corpus)
    parser.add_argument(
        "--provider",
        choices=("deepseek",),
        default="deepseek",
        help="use the configured DeepSeek API",
    )
    parser.add_argument("-o", "--output", type=Path)
    return parser.parse_args()


async def evaluate(corpus: Path, provider_name: str) -> dict[str, Any]:
    provider = get_model_provider()
    documents = corpus / "documents"
    annotations = corpus / "annotations"
    source_manifest = {
        item["document"]: item
        for item in json.loads((corpus / "sources.json").read_text(encoding="utf-8"))
    }
    totals = {
        "nodes": {"tp": 0, "fp": 0, "fn": 0},
        "edges": {"tp": 0, "fp": 0, "fn": 0},
    }
    results: list[dict[str, Any]] = []
    for annotation_path in sorted(annotations.glob("*.json")):
        document_path = documents / f"{annotation_path.stem}.txt"
        print(f"evaluating {document_path.name}", file=sys.stderr, flush=True)
        annotation = json.loads(annotation_path.read_text(encoding="utf-8"))
        content = document_path.read_bytes()
        manifest = source_manifest.get(document_path.name)
        if not manifest:
            raise ValueError(f"source manifest missing: {document_path.name}")
        expected_hash = manifest.get("sha256")
        actual_hash = hashlib.sha256(content).hexdigest()
        if expected_hash and expected_hash != actual_hash:
            raise ValueError(f"source snapshot hash mismatch: {document_path.name}")
        segments = parse_document(content, document_path.name)
        extraction_error: dict[str, str] | None = None
        try:
            entities = await extract_entities(
                provider,
                document_path.name,
                annotation["domain"],
                segments,
            )
            relationships = await extract_relationships(
                provider,
                document_path.name,
                annotation["domain"],
                segments,
                entities.items,
            )
            predicted_nodes = {item.id for item in relationships.steps}
            predicted_edges = {
                f"{item.source_step_id}->{item.target_step_id}" for item in relationships.relations
            }
        except Exception as exc:
            predicted_nodes = set()
            predicted_edges = set()
            extraction_error = {
                "type": type(exc).__name__,
                "message": str(exc),
            }
        expected_nodes = set(annotation["nodes"])
        expected_edges = set(annotation["edges"])
        node_counts = _counts(predicted_nodes, expected_nodes)
        edge_counts = _counts(predicted_edges, expected_edges)
        for metric_name, counts in (("nodes", node_counts), ("edges", edge_counts)):
            for key in ("tp", "fp", "fn"):
                totals[metric_name][key] += counts[key]
        results.append(
            {
                "document": document_path.name,
                "domain": annotation["domain"],
                "sha256": actual_hash,
                "status": "failed" if extraction_error else "success",
                "error": extraction_error,
                "nodes": {**node_counts, **_metrics(node_counts)},
                "edges": {**edge_counts, **_metrics(edge_counts)},
                "predicted_nodes": sorted(predicted_nodes),
                "expected_nodes": sorted(expected_nodes),
                "predicted_edges": sorted(predicted_edges),
                "expected_edges": sorted(expected_edges),
            }
        )
    report = {
        "provider": type(provider).__name__,
        "model": getattr(getattr(provider, "settings", None), "deepseek_model", None),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "corpus_documents": len(results),
        "metric_definition": {
            "accuracy": "TP / (TP + FP + FN)",
            "precision": "TP / (TP + FP)",
            "recall": "TP / (TP + FN)",
            "f1": "2 * precision * recall / (precision + recall)",
        },
        "overall": {
            "nodes": {**totals["nodes"], **_metrics(totals["nodes"])},
            "edges": {**totals["edges"], **_metrics(totals["edges"])},
        },
        "documents": results,
    }
    await provider.aclose()
    return report


def _counts(predicted: set[str], expected: set[str]) -> dict[str, int]:
    return {
        "tp": len(predicted & expected),
        "fp": len(predicted - expected),
        "fn": len(expected - predicted),
    }


def _metrics(counts: dict[str, int]) -> dict[str, float]:
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    accuracy = tp / (tp + fp + fn) if tp + fp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def main() -> None:
    args = _arguments()
    result = asyncio.run(evaluate(args.corpus, args.provider))
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
