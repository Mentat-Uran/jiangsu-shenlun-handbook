"""Embed the local question bank and handbook in the standalone study page.

Run from anywhere with Python and markdown-it-py installed:
    python work/build_study.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote, urlsplit
import posixpath

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "江苏省考C类申论母题学习台.html"
HANDBOOK = "江苏C类申论母题手册"
HANZI = "〇一二三四五六七八九"
DOC_PATHS = {
    "guide": f"{HANDBOOK}/入口",
    "lessons": f"{HANDBOOK}/小题精讲",
    "c-short": f"{HANDBOOK}/C类小题逐年练",
    "transfer": f"{HANDBOOK}/AB类迁移练习",
    "writing": f"{HANDBOOK}/C类长写作",
    "trends": f"{HANDBOOK}/考情与逐题索引",
    "methods": f"{HANDBOOK}/方法与复盘",
    "sources": "质量检查/缺失和异常报告",
    "recall25": "题库/2025/缺源说明",
    "recall26": "题库/2026/缺源说明",
    "archive": "题库/索引",
    "readme": "README",
}
PATH_IDS = {v: k for k, v in DOC_PATHS.items()}
WIKI = re.compile(r"\[\[([^\]\n]+)\]\]")
HEADING = re.compile(r"^(#{1,6}) (.+)$", re.M)
QID = r"20\d{2}-[ABC]-[1-4]"
CALLOUT = re.compile(r"^> \[!(\w+)\]([-+]?) (.+)\n((?:^>(?: |$).*\n?)*)", re.M)
MD = MarkdownIt("commonmark", {"html": True, "breaks": True}).enable("table")
CALL_IDS = {"hint": "hint", "example": "analysis", "success": "answer", "check": "check"}


def load(path: str) -> str:
    return (ROOT / (path + ".md")).read_text(encoding="utf-8")


def frontmatter(text: str) -> tuple[str, str]:
    if text.startswith("---\n"):
        _, header, body = text.split("---\n", 2)
        return header, body.strip()
    return "", text.strip()


def slug(heading: str) -> str:
    return re.sub(r"[^\w\u3400-\u9fff-]+", "-", heading.strip()).strip("-").lower()


def num(raw: str) -> int:
    return int(raw) if raw.isdecimal() else HANZI.index(raw)


def wiki_links(text: str, current: str) -> str:
    def link(m: re.Match) -> str:
        value = m[1].replace(r"\|", "|")
        loc, _, label = value.partition("|")
        path, _, section = loc.partition("#")
        paper = re.fullmatch(r"题库/20\d{2}/(20\d{2}-[ABC])", path)
        if paper:
            pid = paper[1]
            if section.startswith("小题"):
                route = f"q/{pid}-{num(section[-1])}"
            elif section.startswith("给定资料 "):
                route = f"paper/{pid}/{num(section.split()[-1])}"
            else:
                route = f"paper/{pid}"
        else:
            doc = PATH_IDS.get(path) if path else current
            if not doc:
                raise ValueError(f"Unmapped wiki link {m[0]}")
            route = f"doc/{doc}" + (f"/{slug(section)}" if section else "")
        caption = label or section or path.split("/")[-1]
        return f"[{caption}](<#{route}>)"

    return WIKI.sub(link, text)


def render(text: str, current: str = "") -> str:
    text = wiki_links(text, current)

    def fold(m: re.Match) -> str:
        kind, default, label, contents = m.groups()
        body = "\n".join(re.sub(r"^> ?", "", line) for line in contents.splitlines())
        return (
            f'\n<details class="fold fold-{CALL_IDS.get(kind, kind)}"'
            f'{" open" if default == "+" else ""}><summary>{MD.renderInline(label)}</summary>'
            f'<div class="fold-body">{MD.render(body)}</div></details>\n\n'
        )

    text = CALLOUT.sub(fold, text)
    result = MD.render(text)
    if current in DOC_PATHS:
        def resolve_relative(match: re.Match) -> str:
            parsed = urlsplit(match[1])
            if parsed.scheme or not parsed.path:
                return match[0]
            path = posixpath.normpath(str(PurePosixPath(DOC_PATHS[current]).parent / unquote(parsed.path)))
            if path.endswith(".md"):
                target = PATH_IDS.get(path[:-3])
                paper = re.fullmatch(r"题库/20\d{2}/(20\d{2}-[ABC])\.md", path)
                if target:
                    return f'href="#doc/{target}"'
                if paper:
                    return f'href="#paper/{paper[1]}"'
            return f'href="{quote(path)}"'

        result = re.sub(r'href="([^"]+)"', resolve_relative, result)
    result = re.sub(
        r"<h([1-6])>([^<>]+)</h\1>",
        lambda m: f'<h{m[1]} id="{slug(m[2])}">{m[2]}</h{m[1]}>',
        result,
    )
    result = re.sub(r'<li>\[([ xX])\] ', r'<li class="checklist"><input type="checkbox" aria-label="自检条目"> ', result)
    return result


def source_sections(text: str, pattern: str) -> list[tuple[str, str]]:
    starts = list(re.finditer(pattern, text, re.M))
    return [(m[1].strip(), text[m.end(): starts[i+1].start() if i+1 < len(starts) else len(text)].strip())
            for i, m in enumerate(starts)]


def clean_pages(text: str) -> str:
    return re.sub(r"<!-- 原PDF第 \d+ 页 -->\n*", "", text).strip()


def question_sections(text: str) -> tuple[str, str]:
    text = clean_pages(text)
    head, sep, rest = re.split(r"(要求\s*[：:；;])", text, maxsplit=1)
    # The text layer can split one Chinese sentence into multiple paragraphs.
    head = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", head)
    head = re.sub(r"\s*\n\s*", " ", head).strip()
    rest = re.sub(r"(?<=[\u3400-\u9fff])\n+(?=[\u3400-\u9fff])", "", rest)
    return head, sep + rest


def materials_for(head: str, pid: str) -> list[int]:
    match = list(re.finditer(r"(?:资料|材料)\s*(\d+)\s*(?:[-—–～~至]\s*(\d+)|[、，,]\s*(\d+))?", head))
    numbers = set()
    for m in match:
        first = int(m[1])
        last = int(m[2] or m[3] or first)
        numbers.update(range(first, last+1))
    if pid == "2021-C-2":
        numbers.add(3)  # The linked material in 小题精讲 locates the quotation.
    return sorted(numbers)


def build() -> dict:
    docs = {key: frontmatter(load(path))[1] for key, path in DOC_PATHS.items()}
    data = {
        "docs": {key: {
            "title": HEADING.search(value)[2],
            "html": render(re.sub(r"^# .+\n+", "", value, count=1, flags=re.M), key),
            "outline": [[slug(m[2]), m[2], len(m[1])] for m in HEADING.finditer(value) if len(m[1]) in (2, 3)],
        } for key, value in docs.items()},
        "papers": {},
        "questions": {},
        "lessons": [],
    }
    answers, alternate, long_topics = {}, {}, {}
    for key in ("lessons", "c-short", "transfer", "writing", "methods"):
        group = ""
        for name, body in source_sections(docs[key], r"^#{2,3} (.+)$"):
            matches = list(CALLOUT.finditer(body))
            if not matches:
                group = name
                continue
            primary = next((m for m in matches if m[1] == "success" and m[3].startswith("示范作答")), None)
            extra = next((m for m in matches if m[1] == "success" and m[3].startswith("对照作答")), None)
            if not primary and not extra:
                continue
            qid = re.search(QID, name) or re.search(QID, body)
            qid = qid[0]
            if extra:
                alternate[qid] = {"title": extra[3], "html": render(extra[0] + "\n", key)}
                check = next((m for m in matches if m[1] == "check"), None)
                if check:
                    alternate[qid]["html"] += render(check[0] + "\n", key)
                continue
            assert qid not in answers, qid
            answers[qid] = {
                "html": render(body, key),
                "title": name[len(qid):].strip() if name.startswith(qid) else "",
                "source": f"{key}/{slug(name)}",
                "count": int(re.search(r"（(\d+) 字符）", primary[3])[1]),
            }
            if key == "writing":
                long_topics[qid] = group
            if key == "lessons":
                lead = re.search(r"^\*\*考场首步\*\*\s*(.+)$", body, re.M)[1]
                data["lessons"].append({"title": name, "id": slug(name), "example": qid, "lead": lead, "html": render(body, key)})

    index = {}
    for line in docs["trends"].splitlines():
        if re.match(r"\| \[\[题库/20.+?\\\|" + QID, line):
            cols = [col.strip().replace("％", "%") for col in re.split(r"(?<!\\)\|", line)[1:-1]]
            index[re.search(QID, cols[0])[0]] = {
                "title": cols[1],
                "points": int(cols[2]),
                "limit": cols[3],
                "type": re.search(r"\\\|(.+)\]\]", cols[4])[1],
                "difficulty": cols[5].split("（")[0],
                "challenge": cols[5],
            }

    sources = json.loads((ROOT / "work/source-inventory-2021-2026.json").read_text())
    for src in sorted(sources["files"], key=lambda s: (s["exam_year"], s["class"])):
        year, kind = src["exam_year"], src["class"]
        paper_id = f"{year}-{kind}"
        raw = load(f"题库/{year}/{paper_id}")
        header, body = frontmatter(raw)
        before, content = body.split("## 给定资料\n", 1)
        content, tasks = content.split("## 作答要求\n", 1)
        sections = source_sections(content, r"^### 给定资料 ([\d一二三四五六七八九]+)\s*$")
        if paper_id == "2024-A":  # This conversion retained the original numbered paragraphs.
            sections = source_sections(content, r"^([1-8])\.(?=\S)")
        materials = []
        for m, passage in sections:
            assert num(m) == len(materials) + 1, paper_id
            passage = clean_pages(passage)
            materials.append({"html": render(passage), "text": passage})
        assert materials, paper_id
        ids = []
        for m, prompt in source_sections(tasks, r"^### 小题([一二三四])\s*$"):
            qid = f"{paper_id}-{num(m)}"
            ids.append(qid)
            head, rules = question_sections(prompt)
            points = int(re.search(r"[（(](\d+)\s*分[）)]", head)[1])
            n = int(re.search(r"(\d+)\s*字", rules)[1])
            answer = answers.pop(qid)
            meta = index.pop(qid, {
                "title": answer["title"], "points": 40, "limit": "1000字左右",
                "type": long_topics.get(qid), "difficulty": "", "challenge": "",
            })
            assert meta["points"] == points and str(n) in meta["limit"] and meta["type"], qid
            refs = materials_for(head, qid)
            assert refs and max(refs) <= len(materials), (qid, refs)
            data["questions"][qid] = {
                **meta, "paper": paper_id, "number": num(m), "target": n,
                "hard": "不超过" in rules, "refs": refs,
                "stem": head, "rules": render(rules), "answer": answer["html"],
                "chapter": answer["source"], "count": answer["count"], "alt": alternate.get(qid),
            }
        pages = re.search(r"^question_and_task_pages:\s*(.+)$", header, re.M)[1]
        notes = before.partition("## 注意事项")[2].strip()
        data["papers"][paper_id] = {
            "year": year, "kind": kind, "questions": ids, "materials": materials,
            "source": src["source_name"], "pdf": src["relative_path"], "pages": pages,
            "notes": render(clean_pages(notes)) if notes else "",
            "raw": raw,
        }
    assert len(data["papers"]) == 18 and len(data["questions"]) == 61
    assert len(data["lessons"]) == 8 and len(alternate) == 2 and not (answers or index)
    return data


if __name__ == "__main__":
    data = json.dumps(build(), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    template = OUTPUT.read_text(encoding="utf-8")
    contents, n = re.subn(
        r'(?<=<script id="study-data" type="application/json">).*?(?=</script>)',
        lambda _: data,
        template, count=1, flags=re.S,
    )
    if n != 1:
        raise ValueError("The study data block is missing")
    temporary = OUTPUT.with_suffix(".html.tmp")
    temporary.write_text(contents, encoding="utf-8")
    temporary.replace(OUTPUT)
    print(f"{OUTPUT.name} · {len(contents.encode('utf-8')):,} bytes")
