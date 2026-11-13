#!/usr/bin/env python3
"""Convert recorded source PDFs' extracted text into scoped question Markdown."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "work/source-inventory-2021-2026.json"

TASK_START = {
    2021: re.compile(r"(?m)(?:^[ \t]*|(?<=\f)[ \t]*)三、作答要求[ \t]*$"),
    2022: re.compile(r"(?m)(?:^[ \t]*|(?<=\f)[ \t]*)问题一[ \t]*$"),
    2023: re.compile(r"(?m)(?:^[ \t]*|(?<=\f)[ \t]*)(?:三、作答要求|【问题一】)[ \t]*$"),
    2024: re.compile(r"(?m)(?:^[ \t]*|(?<=\f)[ \t]*)作答要求[ \t]*$"),
    2025: re.compile(r"(?m)(?:^[ \t]*|(?<=\f)[ \t]*)作答要求[ \t]*$"),
    2026: re.compile(r"(?m)(?:^[ \t]*|(?<=\f)[ \t]*)作答要求[ \t]*[:：]?[ \t]*$"),
}

ANSWER_START = {
    2021: re.compile(r"(?m)^\s*20\d{2}\s*年.*申论.*参考答案\s*$"),
    2022: re.compile(r"(?m)^\s*参考答案\s*$"),
    2023: re.compile(r"(?m)^\s*(?:【试题一】参考答案|20\d{2}\s*年.*申论.*参考答案)\s*$"),
    2024: re.compile(r"(?m)^\s*20\d{2}\s*年.*申论.*参考答案\s*$"),
    2025: re.compile(r"(?m)^\s*20\d{2}\s*年.*申论.*参考答案\s*$"),
    2026: re.compile(r"(?m)^\s*(?:20\d{2}\s*年.*申论.*参考答案|参考答案)\s*$"),
}

SHORT_ONLY_CUT = re.compile(
    r"(?m)^[ \t]*(?:[（(]四[）)]|问题[四五]|四、)[ \t]*"
)

CN_NUMS = "一二三四五六七八九十"


def first_match(pattern: re.Pattern[str], text: str, label: str) -> re.Match[str]:
    match = pattern.search(text)
    if not match:
        raise ValueError(f"Could not locate {label}")
    return match


def page_num_at(text: str, position: int) -> int:
    return text[:position].count("\f") + 1


def split_before_answer(raw: str, year: int, source_pages: int) -> tuple[str, int]:
    match = ANSWER_START[year].search(raw)
    if not match:
        # Some candidate-recall PDFs contain the question paper only.
        return raw, source_pages + 1
    # The heading regex may consume the form-feed immediately before the
    # heading as whitespace; use its end position to get the actual PDF page.
    return raw[: match.start()], page_num_at(raw, match.end())


def strip_exam_headers(lines: list[str], year: int) -> list[str]:
    cleaned: list[str] = []
    for line in lines:
        s = line.strip()
        if not s:
            cleaned.append("")
            continue
        # Repeated title lines, page counters and printed footer numbers are
        # represented by our invisible PDF page comments instead.
        if re.search(rf"{year}\s*年.*申论.*(?:A|B|C)?\s*卷", s):
            continue
        if s in ("A卷", "B卷", "C卷"):
            continue
        if re.match(rf"^{year}\s*年.*申论.*(?:试卷|真题|《申论》题)", s):
            continue
        if re.fullmatch(r"(?:第\s*)?\d+\s*(?:页(?:\s*共\s*\d+\s*页)?|/\s*\d+)?", s):
            continue
        if re.fullmatch(r"[-—–]\s*\d+\s*[-—–]", s):
            continue
        if re.fullmatch(r"\d+\s*/\s*\d+", s):
            continue
        cleaned.append(s)
    return cleaned


def replace_body_headings(lines: list[str], year: int) -> list[str]:
    out: list[str] = []
    for line in lines:
        s = line.strip()
        if s in ("一、注意事项", "注意事项"):
            out.extend(["## 注意事项", ""])
            continue
        if s in ("二、给定资料", "二、给定材料", "给定资料", "给定材料"):
            out.extend(["## 给定资料", ""])
            continue
        if year == 2026:
            numbered = re.match(r"^([1-9])\.[ \t]*(\S.*)$", s)
            if numbered:
                out.extend([f"### 给定资料 {numbered.group(1)}", "", numbered.group(2)])
                continue
        bracketed = re.fullmatch(rf"【材料([{CN_NUMS}])】\s*(.*)", s)
        if bracketed:
            out.extend([f"### 给定资料 {bracketed.group(1)}", ""])
            if bracketed.group(2):
                out.append(bracketed.group(2))
            continue
        m = re.fullmatch(r"(?:给定)?(?:材料|资料)\s*([一二三四五六七八九十\d]+)", s)
        if not m:
            m = re.fullmatch(r"给定(?:材料|资料)\s*([一二三四五六七八九十\d]+)", s)
        if m:
            out.extend([f"### 给定资料 {m.group(1)}", ""])
            continue
        out.append(s)
    return out


def replace_task_headings(lines: list[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        s = line.strip()
        heading = s.rstrip("：:")
        if heading in ("三、作答要求", "作答要求"):
            out.extend(["## 作答要求", ""])
            continue
        m = re.match(rf"^[（(]([{CN_NUMS}])[）)]\s*(\S.*)$", s)
        if m:
            out.extend([f"### 小题{m.group(1)}", m.group(2), ""])
            continue
        m = re.fullmatch(rf"[（(]([{CN_NUMS}])[）)]", s)
        if m:
            out.extend([f"### 小题{m.group(1)}", ""])
            continue
        m = re.fullmatch(rf"问题([{CN_NUMS}])", s)
        if m:
            out.extend([f"### 小题{m.group(1)}", ""])
            continue
        m = re.fullmatch(rf"【问题([{CN_NUMS}])】", s)
        if m:
            out.extend([f"### 小题{m.group(1)}", ""])
            continue
        m = re.fullmatch(rf"([{CN_NUMS}])、", s)
        if m:
            out.extend([f"### 小题{m.group(1)}", ""])
            continue
        m = re.match(rf"^([{CN_NUMS}])、(\S.*)$", s)
        if m:
            out.extend([f"### 小题{m.group(1)}", m.group(2), ""])
            continue
        out.append(s)
    return out


def reflow(lines: list[str]) -> str:
    paragraphs: list[str] = []
    current: list[str] = []

    def flush() -> None:
        nonlocal current
        if current:
            value = "".join(current).strip()
            if value:
                paragraphs.append(value)
        current = []

    for line in lines:
        s = line.strip()
        if not s:
            flush()
            continue
        if s.startswith("## ") or s.startswith("### ") or s.startswith("<!--"):
            flush()
            paragraphs.append(s)
            continue
        if s.startswith("> **范围**"):
            flush()
            paragraphs.append(s)
            continue
        if current and re.match(r"^(?:要求[:：]|\([1-9]\)|（[1-9]）|\d+[.．、])", s):
            flush()
        # pdftotext line wraps are visual wraps within a paragraph. Join them
        # without adding spaces between Chinese characters.
        if current and current[-1][-1:].isascii() and s[:1].isascii() and current[-1][-1:].isalnum() and s[:1].isalnum():
            current.append(" ")
        current.append(s)
    flush()
    return "\n\n".join(paragraphs)


def convert_one(entry: dict) -> dict:
    year = int(entry["exam_year"])
    cls = entry["class"]
    source_pdf_path = ROOT / entry["relative_path"]
    extracted = subprocess.run(
        ["pdftotext", "-layout", str(source_pdf_path), "-"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    raw = extracted.stdout
    questions_text, answer_page = split_before_answer(raw, year, int(entry["pages"]))
    task_match = first_match(TASK_START[year], questions_text, f"{year}-{cls} task start")
    task_start = task_match.start()

    essay_omitted = cls in ("A", "B")
    if essay_omitted:
        essay_match = SHORT_ONLY_CUT.search(questions_text, task_start)
        if not essay_match:
            raise ValueError(f"Could not locate final writing task in {year}-{cls}")
        questions_text = questions_text[: essay_match.start()]

    raw_pages = questions_text.split("\f")
    # pdftotext terminates extracted text with a form-feed, which creates one
    # extra empty split item. Do not emit a page comment for that sentinel.
    while raw_pages and not raw_pages[-1].strip():
        raw_pages.pop()
    output_lines: list[str] = []
    page_offset = 0
    for page_index, page in enumerate(raw_pages, start=1):
        output_lines.append(f"<!-- 原PDF第 {page_index} 页 -->")
        local_task_start = min(max(task_start - page_offset, 0), len(page))
        body_page = page[:local_task_start] if page_offset < task_start else ""
        task_page = page[local_task_start:] if page_offset + len(page) >= task_start else ""
        body_lines = replace_body_headings(strip_exam_headers(body_page.splitlines(), year), year) if body_page else []
        task_lines = replace_task_headings(strip_exam_headers(task_page.splitlines(), year)) if task_page else []
        needs_task_heading = year == 2022 or (year == 2023 and cls == "C")
        if needs_task_heading and page_offset <= task_start <= page_offset + len(page):
            # The 2022 papers begin the task section directly at "问题一".
            task_lines.insert(0, "")
            task_lines.insert(0, "## 作答要求")
        output_lines.extend(body_lines)
        output_lines.extend(task_lines)
        output_lines.append("")
        page_offset += len(page) + 1

    if "## 给定资料" not in output_lines:
        for index, line in enumerate(output_lines):
            if line.startswith("### 给定资料 "):
                output_lines[index:index] = ["## 给定资料", ""]
                break

    body = reflow(output_lines)
    source_pdf = entry["relative_path"]
    source_filename = entry["source_filename"]
    question_end_page = max(1, answer_page - 1)
    note = (
        f"{cls} 卷保留短题，按要求省略最后的 40 分写作题。"
        if essay_omitted
        else "C 卷保留全部题目，包括最后的写作题。"
    )
    source_name = entry.get("source_name", "夸克网盘")
    source_url = entry.get("source_url")
    source_status = entry.get("source_status")
    source_link = f" [来源页]({source_url})" if source_url else ""
    exam_date = f"exam_date: {entry['exam_date']}\n" if entry.get("exam_date") else ""
    status_line = f"source_status: \"{source_status}\"\n" if source_status else ""
    frontmatter = (
        "---\n"
        f"exam_year: {year}\n"
        f"class: {cls}\n"
        f"{exam_date}"
        f"source_name: \"{source_name}\"\n"
        f"{status_line}"
        f"source_file: \"{source_filename}\"\n"
        f"source_pdf_pages: {entry['pages']}\n"
        f"question_and_task_pages: 1-{question_end_page}\n"
        "answers_transcribed: false\n"
        "---\n\n"
        f"# {year} 江苏省考申论 {cls} 类\n\n"
        f"> 来源：{source_name}。原件见 [PDF 原件](<../../{source_pdf}>){source_link}。原 PDF 页码通过文中 HTML 注释定位。\n"
        f"> 转写范围：{note}参考答案页未转写；答案如需核对，请查阅原始 PDF。\n\n"
    )
    target = ROOT / f"题库/{year}/{year}-{cls}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(frontmatter + body.strip() + "\n", encoding="utf-8")
    return {
        "exam_year": year,
        "class": cls,
        "markdown": str(target.relative_to(ROOT)),
        "source_pdf": source_pdf,
        "source_sha256": entry["sha256"],
        "source_pages": entry["pages"],
        "answer_start_pdf_page": answer_page,
        "question_task_pages": f"1-{question_end_page}",
        "omitted_AB_essay": essay_omitted,
        "characters_question_body": len(body),
    }


def main() -> None:
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    results = [convert_one(entry) for entry in inventory["files"]]
    out = ROOT / "work/conversion-manifest-2021-2026.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"converted": len(results), "outputs": results}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
