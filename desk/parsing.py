import codecs
import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from charset_normalizer import from_bytes
from defusedxml.ElementTree import fromstring
from markdown_it import MarkdownIt
from openpyxl import load_workbook
from pypdf import PdfReader

from .models import Kind

SUPPORTED = {".md", ".txt", ".csv", ".docx", ".xlsx", ".pdf"}
ENCODINGS = ("utf-8-sig", "gb18030", "big5", "utf-16", "cp1252")
MAX_FRAGMENTS = 3000
MAX_CELL = 16000
FIELDS = {
    "english": ("英文", "英语", "词条", "英文表达", "english", "term", "front", "word", "expression"),
    "chinese": ("中文", "释义", "翻译", "中文含义", "中文释义", "chinese", "meaning", "translation", "zh"),
    "kind": ("类型", "分类", "type", "kind", "category"),
    "example": ("例句", "原句", "example", "context"),
    "collocation": ("常见搭配", "常用搭配", "collocation", "common collocation", "common collocations"),
    "prompt": ("题干", "题目", "prompt", "question"),
    "options": ("选项", "options", "choices"),
    "answer": ("答案", "answer"),
    "explanation": ("解析", "explanation", "rationale"),
    "tags": ("标签", "tags"),
    "grammar": ("词性", "pos", "part of speech", "音标"),
    "question_type": ("题型", "question type", "question_type"),
}
KINDS = {label: key for key, label in Kind.choices} | {
    key: key for key in Kind.values
} | {"知识": Kind.KNOWLEDGE, "题": Kind.QUESTION, "词组": Kind.PHRASE, "练习": Kind.QUESTION}
CHINESE = re.compile(r"[\u3400-\u9fff]")
ENGLISH = re.compile(r"[A-Za-z]")
WORDS = re.compile(r"[A-Za-z][A-Za-z’'-]*")
QUESTION = re.compile(r"^(?:练习|题目|英语题|题干|填空|翻译题|选择题|翻译|选择|quiz|exercise|translate|fill in)\s*[:：.、]?\s*", re.I)
ANSWER = re.compile(r"(?:参考答案|答案|answer)\s*[:：]\s*(.+)", re.I)
EXPLANATION = re.compile(r"(?:解析|explanation)\s*[:：]\s*(.+)", re.I)
GLOSS = re.compile(r"\s+[—–-]\s+|\s*[—–=：]\s*|\s+:\s+|\t+")
LABEL = re.compile(r"^(?:生词|词汇|词组|短语|例句|搭配|用法|翻译|释义)\s*[：:]\s*")
RECOMMENDED = re.compile(r"^(?:推荐(?:表达)?|自然表达|推荐改写|recommended(?: wording)?|suggested wording)\s*[：:]\s*(.+)$", re.I)
ORIGINAL = re.compile(r"^(?:原表达|原句|原写法|original(?: wording)?)\s*[：:]", re.I)
SENTENCE_END = re.compile(r"[.!?][\"'’”)\]]*$")
LINK = re.compile(r"^(?:https?://\S+|<https?://\S+>|\[[^\]]+\]\(https?://[^)]+\))$")
FILL = re.compile(r"_{2,}|\.{4,}|\(\s*\)")
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ParseError(ValueError):
    pass


@dataclass
class Row:
    location: str
    text: str
    cells: list = field(default_factory=list)
    table: str = ""
    number: int = 0
    heading: bool = False
    word_table: bool = False


def clean(value):
    return str(value).replace("\x00", "").strip()[:MAX_CELL] if value is not None else ""


def row_cells(values):
    return [str(value).replace("\x00", "") if value is not None else "" for value in values]


def decode(raw, encoding):
    if encoding:
        if encoding not in ENCODINGS:
            raise ParseError("请选择列表中的文本编码。")
        try:
            return raw.decode(encoding)
        except UnicodeError as exc:
            raise ParseError("此编码无法读取文件，请选择其他编码后重试。") from exc
    for bom, codec in ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if raw.startswith(bom):
            return raw.decode(codec)
    try:
        value = raw.decode("utf-8")
        if "\x00" not in value:
            return value
    except UnicodeError:
        pass
    guess = from_bytes(raw).best()
    if guess and guess.encoding in {"gb18030", "gbk", "big5", "cp950", "utf_16_le", "utf_16_be"} and guess.coherence >= .2:
        return str(guess)
    raise ParseError("无法确定文本编码。请选择 UTF-8、GB18030（简体中文）、Big5、UTF-16 或 Windows-1252 后查看预览。")


def check_archive(raw, suffix):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) > 5000 or sum(entry.file_size for entry in entries) > 100 * 1024**2:
                raise ParseError("文件解压后超过安全上限，请拆分文档。")
            names = {entry.filename.casefold() for entry in entries}
            if any("vbaproject" in name for name in names):
                raise ParseError("文件包含宏，请先另存为无宏格式。")
            required = "word/document.xml" if suffix == ".docx" else "xl/workbook.xml"
            if required not in names or any(entry.flag_bits & 1 for entry in entries):
                raise ParseError("文件类型不匹配或包含加密，另存为对应新版格式后再上传。")
    except zipfile.BadZipFile as exc:
        raise ParseError("无法打开 Office 文档，请检查文件或重新另存。") from exc


def xlsx_rows(raw):
    book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        for sheet in book.worksheets:
            if sheet.max_column and sheet.max_column > 256:
                raise ParseError("工作表超过 256 列，请删除多余列后重试。")
            for number, cells in enumerate(sheet.iter_rows(max_col=sheet.max_column or 256), 1):
                if number > MAX_FRAGMENTS * 4:
                    raise ParseError("工作表行数过多，请拆分文件。")
                values = row_cells([cell.value for cell in cells])
                safe = ["" if cell.data_type == "f" else value for cell, value in zip(cells, values)]
                if any(value.strip() for value in values):
                    yield Row(f"{sheet.title} · 第 {number} 行", " | ".join(safe), values, sheet.title, number)
    finally:
        book.close()


def w(name):
    return WORD_NS + name


def docx_rows(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        root = fromstring(archive.read("word/document.xml"))
    body = root.find(w("body"))
    section, paragraph, table = "", 0, 0

    def paragraph_text(node):
        controls = {w("br"): "\n", w("cr"): "\n", w("tab"): "\t"}
        return clean("".join((el.text or "") if el.tag == w("t") else controls.get(el.tag, "") for el in node.iter()))

    for block in body:
        if block.tag == w("p"):
            paragraph += 1
            body_text = paragraph_text(block)
            style = block.find(f"{w('pPr')}/{w('pStyle')}")
            outline = block.find(f"{w('pPr')}/{w('outlineLvl')}")
            heading = bool(style is not None and re.search(r"heading|title|标题", style.get(w("val"), ""), re.I))
            if outline is not None and re.fullmatch(r"[0-8]", outline.get(w("val"), "")):
                heading = True
            if heading:
                section = body_text[:150]
            if body_text:
                yield Row(f"{section + ' · ' if section else ''}段落 {paragraph}", body_text, heading=heading)
        elif block.tag == w("tbl"):
            table += 1
            table_name = f"表格 {table}"
            for number, tr in enumerate(block.findall(w("tr")), 1):
                cells = ["\n".join(filter(None, (paragraph_text(p) for p in cell.findall(w("p"))))) for cell in tr.findall(w("tc"))]
                if any(cells):
                    yield Row(f"{section + ' · ' if section else ''}{table_name} · 第 {number} 行",
                              " | ".join(cells), cells, table_name, number, word_table=True)


def markdown_rows(text):
    lines = text.splitlines()
    parsed = MarkdownIt().enable("table").parse(text)
    skipped, table_lines = set(), {}
    table_number = 0
    for token in parsed:
        if token.type in {"fence", "code_block", "html_block"} and token.map:
            skipped.update(range(*token.map))
        if token.type == "table_open" and token.map:
            table_number += 1
            for number, line in enumerate(range(*token.map), 1):
                if number == 2:
                    skipped.add(line)
                else:
                    table_lines[line] = (f"表格 {table_number}", number)
    section = ""
    in_math = False
    for index, line in enumerate(lines):
        value = clean(line)
        if index in skipped:
            continue
        if value.startswith(("$$", r"\[", r"\]")):
            if value in {"$$", r"\[", r"\]"} or value.startswith("$$") and not value.endswith("$$"):
                in_math = not in_math
            continue
        if in_math or not value or LINK.fullmatch(value):
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)", value)
        if heading:
            section = heading[2][:150]
        location = f"{section + ' · ' if section else ''}第 {index + 1} 行"
        if index in table_lines:
            table, number = table_lines[index]
            value = re.sub(r"^(?:>\s*)+", "", value)
            cells = row_cells(re.split(r"(?<!\\)\|", value.strip("|")))
            yield Row(location, " | ".join(cells), cells, table, number)
        else:
            yield Row(location, value)


def read_rows(name, raw, encoding=""):
    suffix = Path(name).suffix.lower()
    if not raw:
        raise ParseError("文件为空，请补充内容后重新上传。")
    if suffix in {".xlsx", ".docx"}:
        check_archive(raw, suffix)
        return xlsx_rows(raw) if suffix == ".xlsx" else docx_rows(raw)
    if suffix == ".pdf":
        if not raw.startswith(b"%PDF-"):
            raise ParseError("文件不是有效 PDF，请重新导出。")
        return pdf_rows(raw)
    if suffix not in SUPPORTED:
        raise ParseError("请选择支持的格式，旧版 DOC、XLS 请先另存。")
    value = decode(raw, encoding)
    if "\x00" in value:
        raise ParseError("文本含有无效字符，请选择正确编码或另存为 UTF-8。")
    if suffix == ".md":
        return markdown_rows(value)
    if suffix == ".csv":
        try:
            dialect = csv.Sniffer().sniff(value[:8192], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        return csv_rows(value, dialect)
    return (Row(f"第 {index} 行", clean(line)) for index, line in enumerate(value.splitlines(), 1)
            if clean(line) and not LINK.fullmatch(clean(line)))


def csv_rows(value, dialect):
    reader = csv.reader(io.StringIO(value), dialect)
    for row in reader:
        values = row_cells(row)
        if any(values):
            yield Row(f"CSV · 第 {reader.line_num} 行", " | ".join(values), values, "CSV", reader.line_num)


def pdf_rows(raw):
    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted:
        raise ParseError("PDF 已加密，请另存为可搜索且无密码的 PDF。")
    if len(reader.pages) > 300:
        raise ParseError("PDF 超过 300 页，请拆分后再上传。")
    for page_number, page in enumerate(reader.pages, 1):
        for index, line in enumerate((page.extract_text() or "").splitlines(), 1):
            if clean(line):
                yield Row(f"第 {page_number} 页 · 文本行 {index}", clean(line))


def map_header(cells):
    normal = [re.sub(r"\s+", " ", cell.casefold()).strip() for cell in cells]
    return {field: index for field, aliases in FIELDS.items()
            for index, value in enumerate(normal) if value in aliases}


def normalize_data(values):
    result = {field: clean(values.get(field, "")) for field in (
        "english", "chinese", "example", "grammar", "answer", "explanation", "question_type")}
    result["kind"] = KINDS.get(clean(values.get("kind", "")).casefold(), "")
    for field, pattern in (("tags", r"[,，;；\n]+"), ("options", r"\n|[;；]|(?=\s+[A-H][.、)）]\s*)")):
        given = values.get(field, [])
        result[field] = [clean(value) for value in (given if isinstance(given, list) else re.split(pattern, clean(given))) if clean(value)][:30]
    if result["kind"] == Kind.QUESTION:
        result["question_type"] = {
            "选择": "choice", "选择题": "choice", "填空": "blank", "填空题": "blank", "翻译": "translation", "翻译题": "translation",
            "choice": "choice", "blank": "blank", "translation": "translation"
        }.get(result["question_type"], "choice" if result["options"] else "blank" if FILL.search(result["english"]) else "translation")
    else:
        result["question_type"] = ""
    return result


def guess_kind(english):
    if len(english.split()) >= 5 or re.search(r"[.?!]$", english) and len(english.split()) >= 3:
        return Kind.SENTENCE
    return Kind.PHRASE if len(english.split()) > 1 else Kind.WORD


def english_sentence(text):
    words = WORDS.findall(text)
    return not CHINESE.search(text) and (len(words) >= 5 or len(words) >= 3 and SENTENCE_END.search(text) is not None)


def word_expression_row(cells):
    if len(cells) != 2:
        return None
    label, example = map(clean, cells)
    if not english_sentence(example):
        return None
    chinese = CHINESE.search(label)
    if not chinese:
        return None
    english = label[:chinese.start()].rstrip(" \t\r\n:：—–")
    if not WORDS.search(english):
        return None
    gloss = label[chinese.start():]
    kind = (Kind.SENTENCE if SENTENCE_END.search(english) else
            Kind.PHRASE if len(WORDS.findall(english)) > 1 else Kind.WORD)
    return normalize_data(dict(kind=kind, english=english, chinese=gloss, example=example))


def word_collocations(text):
    for phrase in re.split(r"[\n;；]+", text or ""):
        phrase = clean(phrase)
        if len(WORDS.findall(phrase)) > 1 and not CHINESE.search(phrase) and not SENTENCE_END.search(phrase):
            yield normalize_data(dict(kind=Kind.PHRASE, english=phrase))


def parse_explicit(text, cells=None):
    text = re.sub(r"^(?:>\s*|[-*+]\s+|\d+[.、]\s+)+", "", text).strip()
    parts = [clean(value) for value in (cells or text.split("|"))]
    if len(parts) >= 2 and parts[0].casefold() in KINDS:
        kind = KINDS[parts[0].casefold()]
        if kind == Kind.QUESTION:
            typed = len(parts) > 2 and parts[1] in {"填空", "选择", "翻译", "blank", "choice", "translation"}
            rest = parts[2 if typed else 1:]
            return normalize_data(dict(kind=kind, english=rest[0], question_type=parts[1] if typed else "",
                                       answer=next((m[1] for value in rest[1:] if (m := ANSWER.match(value))), ""),
                                       explanation=next((m[1] for value in rest[1:] if (m := EXPLANATION.match(value))), ""),
                                       options=[value for value in rest[1:] if re.match(r"^[A-H][.、)）]", value)]))
        return normalize_data(dict(kind=kind, english=parts[1], chinese=parts[2] if len(parts) > 2 else "",
                                   example=parts[3] if len(parts) > 3 else ""))
    if text.startswith("#"):
        return None
    if QUESTION.match(text) or FILL.search(text):
        prompt = QUESTION.sub("", text).strip()
        answer = ANSWER.search(prompt)
        if answer:
            prompt = prompt[:answer.start()].strip(" |")
        return normalize_data(dict(kind=Kind.QUESTION, english=prompt, answer=answer[1] if answer else ""))
    text = LABEL.sub("", text)
    pair = GLOSS.split(text, maxsplit=1)
    if len(pair) == 2 and ENGLISH.search(pair[0]) and not CHINESE.search(pair[0]) and CHINESE.search(pair[1]):
        gloss = re.split(r"\s*(?:[；;]\s*)?(?:例句|原句|例如)\s*[:：]\s*", pair[1], maxsplit=1)
        english = pair[0].strip()
        kind = Kind.KNOWLEDGE if re.search(r"\+|用法|搭配规则|后接|后面接", text) else guess_kind(english)
        return normalize_data(dict(kind=kind, english=english, chinese=gloss[0], example=gloss[1] if len(gloss) > 1 else ""))
    if re.search(r"用法|常见错误|固定搭配|后接|后面可接", text) and CHINESE.search(text) and ENGLISH.search(text):
        title = re.split(r"[：:。；]", text, 1)[0]
        return normalize_data(dict(kind=Kind.KNOWLEDGE, english=title, chinese=text))
    return None


STOP = set("the a an at as and are or but to in on of is was were be been being it its this that these those i we you they he she have has had do does did by from for with will would can could should not so if then than into about our your their some each all any there which what when where how who why may might more most only such between also use used using example".split())
PHRASES = re.compile(r"\b(?:depend(?:s|ed)? on|(?:look|looked) up|(?:carry|carried) out|(?:take|takes) into account|in terms of|as a result|based on|in order to|refer(?:s)? to|focus(?:es)? on|work(?:s)? with|apply to|consist(?:s)? of|deal with|set up|rely on|result(?:s)? in|follow(?:s)? from)\b", re.I)


def discover(text):
    for sentence in re.split(r"(?<=[.!?])\s+|[。；！？]\s*|\n+", text):
        sentence = sentence.strip(" >#-*")
        if not ENGLISH.search(sentence) or LINK.fullmatch(sentence):
            continue
        words = WORDS.findall(sentence)
        if len(words) >= 4 and not CHINESE.search(sentence):
            yield dict(kind=Kind.SENTENCE, english=sentence, example=sentence), False
        for phrase in dict.fromkeys(PHRASES.findall(sentence)):
            yield dict(kind=Kind.PHRASE, english=phrase, example=sentence), False
        for word in list(dict.fromkeys(words))[:25]:
            if len(word) < 2:
                continue
            yield dict(kind=Kind.WORD, english=word, example=sentence), word.casefold() in STOP


def extract(rows, mapping, discovery):
    row_sets = {}
    for index, row in enumerate(rows):
        if row.table:
            row_sets.setdefault(row.table, []).append((index, row))
    tables, consumed, entries = [], set(), []
    for name, group in row_sets.items():
        headers = next(((row, map_header(row.cells)) for _, row in group[:8]
                        if {"english", "prompt"} & map_header(row.cells).keys()), (group[0][1], {}))
        header, columns = headers
        custom = mapping.get(name, {})
        columns = custom.get("columns", columns)
        header_number = custom.get("header", header.number)
        if group[0][1].word_table and not custom and not ({"english", "prompt"} & columns.keys()):
            bilingual = [(index, word_expression_row(row.cells)) for index, row in group]
            clearly_bilingual = sum(data is not None for _, data in bilingual) * 4 >= len(group) * 3
            if clearly_bilingual:
                header_number = 0
                for index, data in bilingual:
                    if data:
                        consumed.add(index)
                        entries.append((data, [index], True, False, False))
                        entries.append((normalize_data(dict(kind=Kind.SENTENCE, english=data["example"])),
                                        [index], False, False, False))
        width = min(max(len(row.cells) for _, row in group), 256)
        tables.append(dict(name=name, columns=columns, header=header_number,
                           cells=[(header.cells[i] if i < len(header.cells) else "") for i in range(width)],
                           preview=[dict(number=row.number, cells=row.cells[:12]) for _, row in group[:4]]))
        if not ({"english", "prompt"} & columns.keys()):
            continue
        for index, row in group:
            consumed.add(index)
            if row.number <= header_number:
                continue
            fields = {field: row.cells[col] for field, col in columns.items()
                      if isinstance(col, int) and 0 <= col < len(row.cells) and not row.cells[col].startswith("=")}
            english = fields.get("prompt") or fields.get("english")
            if not english:
                continue
            fields["english"] = english
            fields["kind"] = fields.get("kind") or (Kind.QUESTION if fields.get("prompt") else guess_kind(english))
            data = normalize_data(fields)
            entries.append((data, [index], bool(data["kind"]), False, False))
            for collocation in word_collocations(fields.get("collocation")):
                entries.append((collocation, [index], False, False, False))
    for index, row in enumerate(rows):
        if index in consumed or row.heading:
            continue
        if not row.table and (recommended := RECOMMENDED.match(row.text)) and english_sentence(recommended[1]):
            evidence = [index]
            if index and not rows[index - 1].table and ORIGINAL.match(rows[index - 1].text):
                evidence.insert(0, index - 1)
            entries.append((normalize_data(dict(kind=Kind.SENTENCE, english=recommended[1])), evidence, True, False, False))
            continue
        data = parse_explicit(row.text, row.cells)
        if data and data["english"]:
            evidence = [index]
            if data["kind"] == Kind.QUESTION:
                for offset in range(index + 1, min(index + 10, len(rows))):
                    if match := ANSWER.match(rows[offset].text):
                        data["answer"] = data["answer"] or match[1]
                    elif match := EXPLANATION.match(rows[offset].text):
                        data["explanation"] = data["explanation"] or match[1]
                    elif re.match(r"^[A-H][.、)）]\s*", rows[offset].text):
                        data["options"].append(rows[offset].text)
                        data["question_type"] = "choice"
                    else:
                        break
                    evidence.append(offset)
            entries.append((data, evidence, True, False, False))
        elif not row.table and ENGLISH.search(row.text) and not CHINESE.search(row.text) and not row.text.startswith("#"):
            for adjacent in (index + 1, index - 1):
                if not 0 <= adjacent < len(rows) or rows[adjacent].table or rows[adjacent].heading or adjacent in consumed:
                    continue
                gloss = rows[adjacent].text
                if (not CHINESE.search(gloss) or gloss.startswith("#") or QUESTION.match(gloss) or parse_explicit(gloss)):
                    continue
                english = re.sub(r"^(?:[-*>]\s+)+", "", row.text)
                entries.append((normalize_data(dict(kind=guess_kind(english), english=english, chinese=gloss)),
                                sorted([index, adjacent]), len(WORDS.findall(english)) >= 4, False, False))
                consumed.add(adjacent)
                break
    if discovery:
        suggestions = []
        for index, row in enumerate(rows):
            if row.heading or row.text.startswith("#") or row.table:
                continue
            sentences = [entry[0].get("example") for entry in entries if entry[1] == [index] and entry[0].get("example")]
            for data, common in discover(" ".join(sentences) if sentences else row.text):
                suggestions.append((normalize_data(data), [index], False, True, common))
                if len(suggestions) >= 3000:
                    break
            if len(suggestions) >= 3000:
                break
        entries.extend(suggestions)
    return tables, [entry for entry in entries if entry[0]["english"] and not LINK.fullmatch(entry[0]["english"])]
