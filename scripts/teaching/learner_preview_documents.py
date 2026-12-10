"""Render the learner-facing Markdown files approved for a draft course."""

from html import escape
from pathlib import Path
import re
from urllib.parse import urlsplit

from content_catalog_adapter import LEARNER_PREVIEW_REGISTRY, load_json


def inline(text):
    parts = re.split(r"(\[[^\]\n]+\]\([^)\s]+\)|`[^`]+`|\*[^*]+\*)", text)
    output = []
    for index, part in enumerate(parts):
        if index % 2 == 0:
            output.append(escape(part))
        elif part.startswith("["):
            label, target = part[1:-1].split("](", 1)
            url = urlsplit(target)
            if url.scheme == "https" and url.hostname:
                output.append(f'<a href="{escape(target)}" target="_blank" rel="noopener noreferrer">{escape(label)}</a>')
            else:
                output.append(escape(label))
        else:
            tag = "code" if part.startswith("`") else "em"
            output.append(f"<{tag}>{escape(part[1:-1])}</{tag}>")
    return "".join(output)


def render_markdown(markdown):
    html = []
    lines = iter(markdown.splitlines())
    line = next(lines, None)
    while line is not None:
        heading = re.fullmatch(r"(#{1,6}) (.+)", line)
        if heading:
            level = len(heading[1])
            html.append(f"<h{level}>{inline(heading[2])}</h{level}>")
        elif line.startswith("|"):
            rows = []
            while line is not None and line.startswith("|"):
                rows.append([cell.strip() for cell in line.strip("|").split("|")])
                line = next(lines, None)
            headings = "".join(f'<th scope="col">{inline(cell)}</th>' for cell in rows[0])
            data = "".join(
                "<tr>" + "".join(f"<td>{inline(cell)}</td>" for cell in row) + "</tr>"
                for row in rows[2:]
            )
            html.append(f'<div class="table-scroll"><table><thead><tr>{headings}</tr></thead><tbody>{data}</tbody></table></div>')
            continue
        elif re.match(r"(?:- |\d+\. )", line):
            ordered = not line.startswith("- ")
            marker = r"\d+\. " if ordered else r"- "
            tag = "ol" if ordered else "ul"
            items = []
            while line is not None and re.match(marker, line):
                item = re.sub("^" + marker, "", line)
                line = next(lines, None)
                while line is not None and line.startswith("  "):
                    item += " " + line.strip()
                    line = next(lines, None)
                items.append(f"<li>{inline(item)}</li>")
            html.append(f"<{tag}>{''.join(items)}</{tag}>")
            continue
        elif line.strip():
            paragraph = []
            while line is not None and line.strip() and not line.startswith(("#", "|", "- ")):
                paragraph.append(line.strip())
                line = next(lines, None)
            if paragraph:
                html.append(f"<p>{inline(' '.join(paragraph))}</p>")
                continue
            html.append(f"<p>{inline(line)}</p>")
        line = next(lines, None)
    return "".join(html)


def practice_section(prompt, feedback, name):
    return (
        render_markdown(prompt)
        + f'<label>Draft for {name}<textarea rows="5" autocomplete="off"></textarea></label>'
        + "<details><summary>Show feedback</summary>"
        + render_markdown(feedback)
        + "</details>"
    )


def render_assessment(assessment, lesson):
    practice, transfer = assessment.split("## Immediate transfer form", 1)
    immediate, delayed = transfer.split("## Delayed solo practice", 1)
    delayed, rubric = delayed.split("## Analytic rubric and follow-up", 1)
    immediate, immediate_feedback = immediate.split("### Feedback after submission", 1)
    delayed, delayed_feedback = delayed.split("### Delayed feedback", 1)
    _, lab = lesson.split("### 3. Worked coding lab", 1)
    lab, _ = lab.split("## Quizzes", 1)
    _, practice_key = practice.split("## Practice key", 1)
    return (
        "<h1>Observation pilot assessment</h1>"
        "<p>These are self-checks. Drafts are temporary in this page. Copy work you want to keep."
        " Compare with the feedback after making your own attempt.</p>"
        + practice_section("## Worked coding lab" + lab, practice_key, "worked coding lab")
        + practice_section("## Immediate transfer form" + immediate, immediate_feedback, "immediate transfer")
        + practice_section("## Delayed solo practice" + delayed, delayed_feedback, "delayed solo practice")
        + render_markdown("## Analytic rubric and follow-up" + rubric)
    )


def preview_document(repo_root: Path, catalog: dict, course_id: str, view: str) -> str | None:
    if view not in ("lesson", "assessment"):
        return None
    selection = next(
        ((source, course) for source in catalog["sources"] for course in source["courses"]
         if course["id"] == course_id and course.get("authoredPreview")),
        None,
    )
    if selection is None:
        return None
    source, course = selection
    registry = load_json(repo_root / LEARNER_PREVIEW_REGISTRY)
    entry = next((record for record in registry["contentSources"] if record["id"] == source["sourceId"]), None)
    if not entry or entry["delivery"]["lesson"] != course["sourcePath"]:
        return None
    source_root = (repo_root / entry["localPath"]).resolve()

    def read_material(kind):
        path = (source_root / entry["delivery"][kind]).resolve()
        if not path.is_relative_to(source_root) or path.suffix != ".md":
            raise ValueError("Preview materials must be Markdown files inside the content checkout.")
        return path.read_text(encoding="utf-8-sig")

    lesson = read_material("lesson")
    if view == "lesson":
        body = render_markdown(lesson) + render_markdown(read_material("sources"))
    else:
        body = render_assessment(read_material("assessment"), lesson)
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(course['title'])}</title>"
        "<style>body{color:#19233a;background:#fff;font:1rem/1.6 system-ui,sans-serif;"
        "max-width:74ch;margin:auto;padding:1rem}code{overflow-wrap:anywhere}a{color:#174bb3}table{border-collapse:collapse}"
        ".table-scroll{overflow:auto}th,td{border:1px solid #69758a;text-align:left;padding:.4rem}"
        "textarea{display:block;width:100%;box-sizing:border-box;font:inherit}"
        "summary{cursor:pointer}details{margin:.8rem 0 1.5rem}</style>"
        f"<main>{body}</main></html>"
    )
