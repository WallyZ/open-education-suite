"""Deterministic negative-fixture and registry checks for audience policy."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from audience_policy import OPERATIONS, filter_records, load_json, load_records, metadata_errors


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def ids(records: list[dict[str, Any]]) -> list[str]:
    return sorted(str(record["contentId"]) for record in records)


def validate_records(records: list[dict[str, Any]], label: str) -> None:
    require(records, f"{label} contains no records")
    metadata_ids: set[str] = set()
    content_ids: set[str] = set()
    for record in records:
        errors = metadata_errors(record)
        require(not errors, f"{label} invalid record {record.get('metadataId')}: {errors}")
        metadata_id = str(record["metadataId"])
        content_id = str(record["contentId"])
        require(metadata_id not in metadata_ids, f"{label} duplicate metadataId: {metadata_id}")
        require(content_id not in content_ids, f"{label} duplicate contentId: {content_id}")
        metadata_ids.add(metadata_id)
        content_ids.add(content_id)


def validate_fixture(repo_root: Path) -> None:
    fixture = load_json(repo_root / "fixtures" / "audience-policy-negative.json")
    records = fixture["records"]
    contexts = fixture["contexts"]
    expectations = fixture["expectations"]
    validate_records(records, "negative fixture")

    minor_expected = sorted(expectations["minorAllowedContentIds"])
    male_results: dict[str, list[str]] = {}
    female_results: dict[str, list[str]] = {}
    for operation in sorted(OPERATIONS):
        tutor_context = "retrieval-grounded-explanation" if operation == "tutor-context" else ""
        query = "relationship" if operation == "search" else ""
        male = filter_records(
            records,
            contexts["minorMale"],
            operation,
            query=query,
            requested_tutor_context=tutor_context,
        )
        female = filter_records(
            records,
            contexts["minorFemale"],
            operation,
            query=query,
            requested_tutor_context=tutor_context,
        )
        male_results[operation] = ids(male)
        female_results[operation] = ids(female)
        require(male_results[operation] == female_results[operation], f"gender swap changed {operation} result")
        if operation == "search":
            require(not male, "minor search leaked adult relationship content")
        else:
            require(male_results[operation] == minor_expected, f"minor {operation} result mismatch")
        serialized = json.dumps(male, ensure_ascii=False)
        require(
            expectations["blockedDependencyMustNotAppear"] not in serialized,
            f"minor {operation} leaked an adult-only dependency",
        )

    adult_no_opt_in = ids(
        filter_records(records, contexts["adultNoOptIn"], "catalog")
    )
    require(
        adult_no_opt_in == sorted(expectations["adultNoOptInAllowedContentIds"]),
        "adult content appeared without explicit opt-in",
    )
    adult_opt_in = ids(filter_records(records, contexts["adultOptIn"], "catalog"))
    for expected_id in expectations["adultOptInContainsContentIds"]:
        require(expected_id in adult_opt_in, f"adult opt-in did not expose {expected_id}")

    for record in records:
        require(
            record["masteryAndSafetyPolicyId"] == expectations["masteryAndSafetyPolicyId"],
            "fixture mastery/safety policy differs by content",
        )

    malformed = dict(records[0])
    malformed.pop("minorSafe")
    require(
        not filter_records([malformed], contexts["minorMale"], "catalog"),
        "missing metadata did not fail closed",
    )


def validate_source_registry(repo_root: Path) -> None:
    registry = load_json(repo_root / "content-sources.json")
    preview_registry = load_json(repo_root / "learner-preview-sources.json")
    audience_registry = load_json(repo_root / "audience-sources.json")
    source_ids = {str(record["id"]) for record in registry["contentSources"]}
    preview_ids = {str(record["id"]) for record in preview_registry["contentSources"]}
    audience_ids = {str(record["sourceId"]) for record in audience_registry["sources"]}
    require(not source_ids & preview_ids, "a learner preview is also in the main content registry")
    require(source_ids | preview_ids == audience_ids, "suite audience metadata does not cover the two registries")
    require(
        audience_registry.get("defaultRule") == "fail-closed-when-source-or-object-metadata-is-missing",
        "suite source audience registry is not fail closed",
    )
    adult_record = next(
        record for record in audience_registry["sources"]
        if record["sourceId"] == "mens-relationship-skills"
    )
    require(adult_record["adultOnly"] is True, "relationship source is not adult-only")
    require(adult_record["minorSafe"] is False, "relationship source is marked minor-safe")
    require(
        adult_record["guardianOrFacilitatorRequirement"] == "adult-confirmed-opt-in",
        "relationship source does not require confirmed adult opt-in",
    )
    psychology = next(record for record in audience_registry["sources"] if record["sourceId"] == "psychology")
    require(
        psychology["adultOnly"] is True
        and psychology["minorSafe"] is False
        and psychology["guardianOrFacilitatorRequirement"] == "adult-confirmed-opt-in"
        and set(psychology["allowedOperations"]) == {"catalog", "search"},
        "psychology must require confirmed adult opt-in and stay within catalog and search",
    )


def check_optional_checkout(repo_root: Path, temp_root: Path) -> None:
    from content_catalog_adapter import scan_content_sources

    preview = load_json(repo_root / "learner-preview-sources.json")
    preview["contentSources"][0]["localPath"] = "missing-preview"
    registry = temp_root / "missing-preview-registry.json"
    registry.write_text(json.dumps(preview), encoding="utf-8")
    scan = scan_content_sources(repo_root, registry)
    require(scan["sourceCount"] == 0 and not scan["validationErrors"], "absent preview should be skipped")
    require(
        any(warning.startswith("Content source 'psychology' was skipped") for warning in scan["validationWarnings"]),
        "missing psychology checkout was not reported",
    )

    preview["contentSources"][0]["localPath"] = "incomplete-preview"
    (temp_root / "incomplete-preview").mkdir()
    registry.write_text(json.dumps(preview), encoding="utf-8")
    try:
        scan_content_sources(repo_root, registry)
    except subprocess.CalledProcessError as exc:
        require("manifest does not exist" in exc.stdout, "expected the missing manifest diagnostic")
        return
    raise RuntimeError("present preview without a manifest was treated as absent")


def load_bridge_fixture(context: dict[str, Any], temp_root: Path | None) -> dict[str, Any]:
    if temp_root is None:
        return context

    from learner_ui_bridge_server import load_learner_audience_context

    path = temp_root / "learner-audience-context.json"
    path.write_text(json.dumps(context), encoding="utf-8")
    try:
        load_learner_audience_context(path, "0.0.0.0")
    except ValueError:
        return load_learner_audience_context(path, "127.0.0.1")
    raise RuntimeError("Learner bridge accepted a non-loopback audience context")


def write_fixture_sibling(parent: Path, source: dict[str, Any], materials: dict[str, str]) -> dict[str, Any]:
    source_id = source["id"]
    sibling = parent / source_id
    for folder in ("study-plans", "resources"):
        (sibling / folder).mkdir(parents=True)
    manifest = {
        "schemaVersion": 1,
        "id": source_id,
        "title": source["title"],
        "role": "content-repository",
        "license": "CC0-1.0",
        "attribution": "Synthetic CI fixture",
        "paths": {
            "studyPlans": "study-plans", "resources": "resources",
            "objectives": None, "assessments": None,
        },
    }
    for relative_path, content in materials.items():
        path = sibling / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    (sibling / "content-repo.json").write_text(json.dumps(manifest), encoding="utf-8")
    return {**source, "localPath": f"../{source_id}", "contentManifest": "content-repo.json"}


def build_synthetic_checkout(repo_root: Path, temp_root: Path) -> Path:
    workspace = temp_root / "fixture-checkout"
    suite = workspace / "suite"
    ingestion = suite / "scripts" / "ingestion"
    ingestion.mkdir(parents=True)
    shutil.copyfile(
        repo_root / "scripts" / "ingestion" / "scan-content-sources.ps1",
        ingestion / "scan-content-sources.ps1",
    )
    shutil.copyfile(repo_root / "audience-sources.json", suite / "audience-sources.json")
    core = load_json(repo_root / "content-sources.json")
    core["contentSources"] = [
        write_fixture_sibling(workspace, source, {
            "study-plans/courses/fixture.md": f"# Synthetic {source['id']} course\n",
        })
        for source in core["contentSources"]
        if source["id"] in {"data-science", "mens-relationship-skills"}
    ]
    (suite / "content-sources.json").write_text(json.dumps(core), encoding="utf-8")

    preview = load_json(repo_root / "learner-preview-sources.json")
    psychology = next(source for source in preview["contentSources"] if source["id"] == "psychology")
    lesson = (
        "# PSY-105 synthetic fixture — Observation\n\n"
        "Fixture lecture segment: 0:28 to 3:10.\n\n"
        + "".join(
            f"- `psychology:objectives/course/psy-105/{slug}`\n"
            for slug in ("observation", "competing-explanations", "measurement")
        )
        + "\n### 3. Worked coding lab\n\nSynthetic lab prompt.\n\n## Quizzes\n"
    )
    assessment = (
        "# Synthetic assessment\n\n"
        "## Practice key\n\nSynthetic result.\n\n"
        "## Immediate transfer form\n\nSynthetic immediate prompt.\n\n"
        "### Feedback after submission\n\nSynthetic feedback.\n\n"
        "## Delayed solo practice\n\nSynthetic delayed prompt.\n\n"
        "### Delayed feedback\n\nSynthetic feedback.\n\n"
        "## Analytic rubric and follow-up\n\nSynthetic rubric.\n"
    )
    preview["contentSources"] = [write_fixture_sibling(workspace, psychology, {
        "study-plans/courses/PSY-105-observation-pilot.md": lesson,
        "resources/attention-source-notes.md": "# Fixture links\n\n- [MIT transcript, pp. 1–2](https://ocw.mit.edu/)\n",
        "assessments/observation-pilot.md": assessment,
    })]
    (suite / "learner-preview-sources.json").write_text(json.dumps(preview), encoding="utf-8")
    return suite


def validate_actual_catalog(repo_root: Path, bridge_context_root: Path | None = None) -> int:
    teaching_root = Path(__file__).resolve().parents[1] / "teaching"
    if str(teaching_root) not in sys.path:
        sys.path.insert(0, str(teaching_root))
    from content_catalog_adapter import build_content_catalog
    from learner_preview_documents import preview_document, render_markdown

    if bridge_context_root is not None:
        check_optional_checkout(repo_root, bridge_context_root)
    operator_catalog = build_content_catalog(repo_root, operator_unfiltered=True)
    all_courses = [
        course
        for source in operator_catalog["sources"]
        for course in source.get("courses", [])
    ]
    require(all_courses, "operator catalog contains no courses")
    for course in all_courses:
        metadata = course.get("audienceMetadata")
        require(isinstance(metadata, dict), f"course lacks audience metadata: {course.get('id')}")
        errors = metadata_errors(metadata)
        require(not errors, f"course audience metadata is invalid: {course.get('id')} {errors}")

    general_catalog = build_content_catalog(repo_root)
    general_serialized = json.dumps(general_catalog, ensure_ascii=False)
    require(
        all(source["sourceId"] != "psychology" for source in general_catalog["sources"]),
        "default catalog includes the adult psychology preview",
    )
    require(
        "mens-relationship-skills" not in general_serialized,
        "default learner catalog includes adult-only relationship content",
    )
    require(
        general_catalog["audienceEnforcement"] == "fail-closed-shared-policy",
        "default learner catalog is not audience-filtered",
    )

    adult_opt_in_context = {
        "audienceRole": "adult",
        "grade": "adult",
        "ageBand": {"label": "ages-18-adult", "minAge": 18, "maxAge": None},
        "adultConfirmed": True,
        "adultContentOptIn": True,
        "guardianConfirmed": False,
        "facilitatorPresent": False,
        "blockedSensitiveTopicCategories": [],
        "completedPrerequisiteIds": [],
    }
    adult_context = load_bridge_fixture(adult_opt_in_context, bridge_context_root)
    adult_opt_in_catalog = build_content_catalog(repo_root, adult_context)
    require(
        any(
            source.get("sourceId") == "mens-relationship-skills"
            for source in adult_opt_in_catalog["sources"]
        ),
        "confirmed adult opt-in does not expose the adult relationship source",
    )
    preview_entry = next(
        source for source in load_json(repo_root / "learner-preview-sources.json")["contentSources"]
        if source["id"] == "psychology"
    )
    psychology = next((source for source in adult_opt_in_catalog["sources"] if source["sourceId"] == "psychology"), None)
    if (repo_root / preview_entry["localPath"]).is_dir():
        require(psychology is not None, "adult catalog is missing the installed psychology preview")
        pilot_path = "study-plans/courses/PSY-105-observation-pilot.md"
        pilot = next(course for course in psychology["courses"] if course["sourcePath"] == pilot_path)
        source_title = (repo_root / preview_entry["localPath"] / pilot_path).read_text(
            encoding="utf-8-sig"
        ).splitlines()[0].removeprefix("# ").strip()
        require(pilot["title"] == source_title, "PSY-105 title differs from its UTF-8 source heading")
        lesson = preview_document(repo_root, adult_opt_in_catalog, pilot["id"], "lesson")
        require(
            lesson is not None and 'href="https://ocw.mit.edu/' in lesson
            and "MIT transcript, pp. 1–2" in lesson and "0:28 to 3:10" in lesson,
            "PSY-105 authored lecture or transcript route is missing",
        )
        assessment = preview_document(repo_root, adult_opt_in_catalog, pilot["id"], "assessment")
        require(
            assessment is not None and assessment.count("<details>") == 3
            and assessment.count("<textarea") == 3 and "Analytic rubric and follow-up" in assessment,
            "PSY-105 should expose three practice forms with separate feedback and a rubric",
        )
        require(
            preview_document(repo_root, general_catalog, pilot["id"], "assessment") is None,
            "general catalog allowed direct access to the authored assessment",
        )
        require(
            preview_document(repo_root, adult_opt_in_catalog, "../README.md", "lesson") is None,
            "unregistered course allowed direct access to authored content",
        )
        escaped = render_markdown('<b>Text</b> [unsafe](javascript:invalid)')
        require("<b>" not in escaped and "href=" not in escaped, "unsafe markup entered rendered preview")
        expected = {f"psychology:objectives/course/psy-105/{slug}" for slug in (
            "observation", "competing-explanations", "measurement"
        )}
        require(
            {objective["objectiveId"] for objective in psychology["objectives"]} == expected,
            "PSY-105 objective map drifted",
        )
    else:
        require(psychology is None, "adult catalog advertised an absent psychology checkout")

    export_catalog = build_content_catalog(repo_root, adult_context, operation="export")
    require(
        all(source["sourceId"] != "psychology" for source in export_catalog["sources"]),
        "psychology preview leaked into catalog export",
    )

    minor_context = {
        "audienceRole": "minor",
        "grade": "9",
        "ageBand": {"label": "ages-14-15", "minAge": 14, "maxAge": 15},
        "adultConfirmed": False,
        "adultContentOptIn": True,
        "guardianConfirmed": True,
        "facilitatorPresent": True,
        "blockedSensitiveTopicCategories": [],
        "completedPrerequisiteIds": [],
        "gender": "female",
    }
    minor_catalog = build_content_catalog(repo_root, load_bridge_fixture(minor_context, bridge_context_root))
    require(
        preview_document(repo_root, minor_catalog, "psychology:study-plans/courses/PSY-105-observation-pilot.md", "lesson") is None,
        "minor catalog allowed direct access to authored lesson",
    )
    require(
        all(source["sourceId"] != "psychology" for source in minor_catalog["sources"]),
        "minor catalog includes the psychology preview",
    )
    require(
        "mens-relationship-skills" not in json.dumps(minor_catalog, ensure_ascii=False),
        "minor catalog includes adult-only content despite a false adult opt-in",
    )
    return len(all_courses)


def validate_external_registry(path: Path, expected_counts: dict[str, int]) -> None:
    records = load_records(path)
    validate_records(records, "content audience registry")
    actual_counts: dict[str, int] = {}
    for record in records:
        kind = str(record["contentKind"])
        actual_counts[kind] = actual_counts.get(kind, 0) + 1
    require(actual_counts == expected_counts, f"content registry counts mismatch: {actual_counts}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check audience policy and negative fixtures")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--content-registry", default="")
    parser.add_argument("--expected-counts", default="")
    parser.add_argument("--bridge-context-root", type=Path)
    parser.add_argument("--synthetic-siblings", action="store_true")
    args = parser.parse_args()
    repo_root = Path(args.repo_root).resolve()

    validate_source_registry(repo_root)
    validate_fixture(repo_root)
    catalog_root = repo_root
    if args.synthetic_siblings:
        require(args.bridge_context_root is not None, "synthetic siblings require a verification temp root")
        catalog_root = build_synthetic_checkout(repo_root, args.bridge_context_root)
    course_count = validate_actual_catalog(catalog_root, args.bridge_context_root)
    if args.content_registry:
        require(bool(args.expected_counts), "--expected-counts is required with --content-registry")
        expected_counts = json.loads(args.expected_counts)
        validate_external_registry(Path(args.content_registry).resolve(), expected_counts)

    print(
        json.dumps(
            {
                "schemaVersion": 1,
                "status": "passed",
                "operationsChecked": sorted(OPERATIONS),
                "sourceAudienceRecords": len(load_json(repo_root / "audience-sources.json")["sources"]),
                "effectiveCourseMetadataRecords": course_count,
                "syntheticSiblings": args.synthetic_siblings,
                "externalRegistryChecked": bool(args.content_registry),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Audience policy check failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
