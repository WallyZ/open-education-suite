# Content Ingestion

The suite ingests learning content from sibling repositories. This keeps the teaching engine stable while individual subjects evolve independently.

## Local Source Registry

`content-sources.json` is the core registry. Each entry provides:

- `id`: stable source identifier used by the suite
- `title`: human-readable content repo name
- `localPath`: path from this repo to the sibling content repo
- `contentManifest`: manifest file inside the content repo
- `status`: seeding or readiness note

`learner-preview-sources.json` registers optional sibling checkouts for the
live adult learner catalog and search. Suite skips an absent checkout and
validates any checkout that is present. A preview requires audience metadata
in `audience-sources.json`, confirmation of adult status, and explicit opt-in.
Preview registration does not add the source to the main registry or to
offline teaching packages.

PSY-105 is registered as a draft preview. With the psychology checkout beside
Suite, follow the [dedicated local adult session instructions](learner-state-privacy.md#dedicated-local-adult-catalog-session)
and choose **Run session**. The **Lecture** tab presents the authored lesson,
the official MIT segment and transcript links, and the lab. The **Assessment**
tab presents the practice forms, feedback, and rubric. Draft responses stay on
the page until it closes or reloads. These self-checks produce no mastery
records.

The preview registry can list the exact Markdown files for a lesson, source
notes, and practice assessment. Suite reads those documents from the sibling
checkout and serves them only for a course in the active filtered catalog.
External lecture media stays on the provider site.

GitHub Actions runs `./scripts/codex-verify.ps1 -Mode learner-audience-ci`
against synthetic sibling checkouts. It checks audience filtering, optional
checkout handling, and authored preview rendering without curriculum
credentials. Use `./scripts/codex-verify.ps1 -Mode learner-audience` to check
the installed content locally.

## Content Repo Contract

Each content repo should include:

```text
content-repo.json
study-plans/
resources/
generated-lectures/   # optional subject-owned generated lecture packages
```

The manifest should identify the repo, declare its platform role, and list the folders the suite may ingest.

## Program Pack Template Contract

World-class subject packs should follow the program-pack standard in `docs/program-pack-template.md`: benchmark dossier, competency map, diagnostics, pathways, resources, assessments, rubrics, teaching supports, provenance, quality record, and maintenance plan. The suite owns that standard as a content-agnostic interface. Subject repos own the concrete pack files and any local template copies.

When a subject pack uses richer YAML/JSON structures than the scanner imports directly, it should add suite adapter Markdown under `study-plans/`, `study-plans/courses/`, `resources/`, `objectives/`, `assessments/`, and `misconceptions/`. The adapter should summarize and link to the pack source of truth instead of duplicating the full course body.

## First Ingestion Target

The read-only scanner is:

```powershell
.\scripts\ingestion\scan-content-sources.ps1
```

It:

1. Reads `content-sources.json`.
2. Resolves and validates each content repo.
3. Reads each `content-repo.json`.
4. Indexes Markdown files under declared content folders and `lecture-video.json` files under optional `generatedLectures`.
5. Emits a report of imported objects, skipped files, and validation errors.

## Rules

- Do not mutate content repos during ingestion.
- Do not copy domain content back into this core repo.
- Store generated lectures, lecture manifests, rendered media metadata, and subject-specific materials in the owning content repo, such as `F:\dev\open-education-game-development\generated-lectures\...` for game development.
- Store generated indexes or cache files under `.codex-cache\tmp\` or a future ignored runtime cache.
- Keep source paths and attribution with each imported object.

See `content-package-format.md` for the local/offline package contract.
