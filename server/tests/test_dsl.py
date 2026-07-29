from copy import deepcopy

from app.domain.dsl import ApplicationDSL
from app.services.dsl_service import dsl_json_schema, migrate_dsl, parse_and_validate
from app.services.templates import data_quality_dsl


def test_data_quality_dsl_matches_schema_and_semantics() -> None:
    dsl, result = parse_and_validate(data_quality_dsl())
    assert isinstance(dsl, ApplicationDSL)
    assert result.valid
    assert len(dsl.workflow.nodes) == 8
    assert dsl.workflow.entry == "start"
    assert "properties" in dsl_json_schema()


def test_semantic_validator_rejects_missing_end() -> None:
    raw = data_quality_dsl()
    raw["workflow"]["nodes"] = [
        node for node in raw["workflow"]["nodes"] if node["type"] != "END"
    ]
    dsl, result = parse_and_validate(raw)
    assert dsl is not None
    assert not result.valid
    assert any("End" in error for error in result.errors)


def test_dsl_09_migration_adds_permissions() -> None:
    raw = deepcopy(data_quality_dsl())
    raw["schema_version"] = "0.9"
    raw.pop("permissions")
    migrated = migrate_dsl(raw)
    assert migrated["schema_version"] == "1.0"
    assert migrated["permissions"]["edit"] == ["ADMIN"]
