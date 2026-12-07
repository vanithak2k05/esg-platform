"""Universal document extraction: digital/scanned PDF, DOCX, multi-sheet XLSX
(merged cells, hidden sheets, formulas), CSV/TXT/HTML and images (OCR).

Output of `extract_file`:
  segments : retrieval chunks  [{ref, text, facility, period}]
  metrics  : normalised ESG metrics [{metric, value, unit, norm_value, norm_unit, year,
             facility, ref, confidence, basis, boundary, snippet, pillar}]
  meta     : {pages, ocr_used, ocr_confidence, company, period, warnings[]}
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from . import ontology as ont

YEAR_RE = re.compile(r"\b(?:FY\s*)?((?:19|20)\d{2})\s*[-–/]\s*((?:19|20)?\d{2})\b|\bFY\s*'?(\d{2,4})\b|\b((?:19|20)\d{2})\b", re.I)
NUM_RE = r"-?\d[\d,]*(?:\.\d+)?"
FAC_LINE_RE = re.compile(r"\b(?:facility|site|plant|location|unit name|factory)\s*[:\-]\s*([A-Za-z0-9][\w .\-/&]{1,40})", re.I)
FAC_IN_RE = re.compile(r"\b(?:at|for|in)\s+(?:the\s+)?([A-Z][\w\-]+(?:\s+[A-Z][\w\-]+){0,3}\s+(?i:plant|facility|site|factory|mill|campus))\b")
FAC_HDR_RE = re.compile(r"[-–|,]\s*([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2}\s+(?i:plant|facility|site|factory))\s*$")
ESTIMATE_RE = re.compile(r"\b(estimat\w*|approx\w*|assumed|projected|extrapolat\w*)\b", re.I)

# synonym index: longest phrases first so specific metrics win
_SYN = sorted(((s, k) for k, d in ont.METRICS.items() for s in d["syn"]), key=lambda x: -len(x[0]))


def fac_key(s: str | None) -> str | None:
    """Canonical facility key: 'Pune Plant' == 'pune' == 'Pune facility'."""
    if not s:
        return None
    if re.fullmatch(r"\s*(all|group|company|total|consolidated|overall)(\s+(plants|sites|facilities|units|locations|operations))?\s*", s, re.I):
        return None
    k = re.sub(r"\b(plant|facility|site|factory|unit|mill|campus|location)\b", "", s.lower())
    k = re.sub(r"[^a-z0-9 ]", " ", k)
    k = re.sub(r"\s+", " ", k).strip()
    return k or None


def norm_year(s: str | None) -> str | None:
    """Return canonical FY label like 'FY2023-24' or 'FY2024' (calendar)."""
    if not s:
        return None
    m = YEAR_RE.search(s)
    if not m:
        return None
    if m.group(1):
        a = int(m.group(1))
        b = m.group(2)
        b = int(b[-2:])
        return f"FY{a}-{b:02d}"
    if m.group(3):
        y = m.group(3)
        y = int("20" + y) if len(y) == 2 else int(y)
        return f"FY{y}"
    return f"FY{m.group(4)}"


def strict_period(s: str | None) -> str | None:
    """Only accept explicit FY labels / ranges (not bare years inside filenames like 'Apr2024')."""
    if not s:
        return None
    m = re.search(r"\bFY\s*'?((?:19|20)\d{2})\s*[-–/]\s*((?:19|20)?\d{2})\b|\b((?:19|20)\d{2})\s*[-–/]\s*(\d{2})\b|\bFY\s*'?((?:19|20)?\d{2})\b", s, re.I)
    if not m:
        return None
    return norm_year(m.group(0))


def match_metric(label: str) -> str | None:
    low = " " + re.sub(r"[\s_]+", " ", label.lower()) + " "
    for syn, key in _SYN:
        if re.search(r"(?<![a-z0-9])" + re.escape(syn) + r"(?![a-z0-9])", low):
            if key == "scope2_emissions":
                if "market" in low:
                    return "scope2_market"
                if "location" in low:
                    return "scope2_location"
            return key
    return None


def parse_number(s: str) -> float | None:
    s = s.strip().replace(",", "").replace(" ", "")
    s = re.sub(r"[^\d.\-]", "", s)
    if s in ("", "-", ".", "-."):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _unit_in(text: str) -> str | None:
    m = re.search(r"(?<![A-Za-z0-9])(" + ont.UNIT_RE + r")(?![A-Za-z0-9])", text, re.I)
    return m.group(1) if m else None


def _make_metric(key, value, unit, year, facility, ref, conf, snippet, basis="actual", boundary=None, extra_note=None):
    d = ont.METRICS[key]
    fam = d["family"]
    unit_clean = (unit or "").strip()
    if fam == "percent":
        unit_clean = "%"
    n = ont.normalise(value, unit_clean, fam)
    if n is None:
        return None
    return {"metric": key, "pillar": d["pillar"], "value": value, "unit": unit_clean or ont.canon_unit(fam),
            "norm_value": round(n[0], 6), "norm_unit": n[1], "year": year, "facility": facility, "ref": ref,
            "confidence": round(min(conf, 0.99), 3), "basis": basis, "boundary": boundary,
            "snippet": (snippet[:300] + (f" [{extra_note}]" if extra_note else "")).strip()}


# ----------------------------------------------------------------- text scanning
def scan_line(line: str, ref: str, ctx: dict, base_conf=0.8) -> list[dict]:
    out = []
    if len(line) < 6:
        return out
    year_ctx = norm_year(line) or ctx.get("year")
    fm = FAC_LINE_RE.search(line)
    if fm:
        ctx["facility"] = fm.group(1).strip(" .")
    fm2 = FAC_IN_RE.search(line)
    facility = (fm2.group(1) if fm2 else None) or ctx.get("facility")
    low = line.lower()
    basis = "estimated" if ESTIMATE_RE.search(line) else "actual"
    boundary = "consolidated" if "consolidated" in low else ("standalone" if "standalone" in low else ctx.get("boundary"))
    masked = YEAR_RE.sub(lambda m: " " * len(m.group(0)), line)
    masked = re.sub(r"\bno(?=\s+(?:confirmed\s+|reported\s+|recorded\s+)?(?:incidents?|cases?|fatalit|breach|deaths?|injur))", "0 ", masked, flags=re.I)
    masked = re.sub(r"\b(zero|nil)\b", lambda m: "0" + " " * (len(m.group(0)) - 1), masked, flags=re.I)  # hide FY2023-24 etc so they are not read as values
    used_spans = []
    for syn, key in _SYN:
        for lm in re.finditer(r"(?<![a-z0-9])" + re.escape(syn) + r"(?![a-z0-9])", low):
            s, e = lm.span()
            if any(not (e <= a or s >= b) for a, b in used_spans):
                continue
            k2 = key
            if key == "scope2_emissions":
                window = low[max(0, s - 25):e + 30]
                k2 = "scope2_market" if "market" in window else ("scope2_location" if "location" in window else key)
            fam = ont.METRICS[k2]["family"]
            val = unit = None
            pre = masked[max(0, s - 45):s]
            m2 = re.search(r"(" + NUM_RE + r")\s*(%|" + ont.UNIT_RE + r")?\s*(?:of\s+|in\s+)?(?:the\s+)?(?:total\s+)?(?:number of\s+)?$", pre, re.I)
            if m2 and not re.search(r"scope\s*$", pre[:m2.start()], re.I):
                val, unit = parse_number(m2.group(1)), (m2.group(2) or "")
            if val is None:
                rest = masked[e:e + 110]
                m = re.search(r"(" + NUM_RE + r")\s*(%|" + ont.UNIT_RE + r")?(?![A-Za-z0-9])", rest, re.I)
                if m and not re.search(r"[.;]\s", rest[:m.start()]):
                    val, unit = parse_number(m.group(1)), (m.group(2) or "")
            if val is None:
                continue
            if not unit:
                u = _unit_in(masked[max(0, s - 20):e + 80])
                unit = u if u and ont.unit_family_of(u) == fam else ""
            if fam in ("energy", "mass", "emissions", "water", "electricity", "volume_fuel", "gas_volume") and not unit:
                continue
            rec = _make_metric(k2, val, unit, year_ctx, facility, ref, base_conf * (0.9 if basis == "estimated" else 1) * (1 if year_ctx else 0.85), line.strip(), basis, boundary)
            if rec:
                out.append(rec)
                used_spans.append((s, e))
            break
    return out


# ----------------------------------------------------------------- table scanning
_HDR_WORDS = re.compile(r"metric|parameter|indicator|particular|description|item|kpi|unit|uom|facility|site|plant|location|value|quantity|amount|fy|year|scope|current|previous|period", re.I)


def scan_table(rows: list[list[tuple[str, str]]], ref_prefix: str, ctx: dict, base_conf=0.9, sheet_title="") -> tuple[list[dict], list[dict]]:
    """rows: list of rows, each a list of (text, coord). Returns (metrics, chunks)."""
    metrics, chunks = [], []
    hdr_i = None
    for i, r in enumerate(rows[:8]):
        texts = list(dict.fromkeys(t for t, _ in r if t))
        if len(texts) >= 2 and sum(bool(_HDR_WORDS.search(t)) or bool(YEAR_RE.search(t)) for t in texts) >= 2 \
                and sum(parse_number(t) is not None and not YEAR_RE.fullmatch(t.strip()) and len(t) < 14 and re.fullmatch(r"[\d,.\-]+", t.strip()) is not None for t in texts) == 0:
            hdr_i = i
            break
    headers = [t for t, _ in rows[hdr_i]] if hdr_i is not None else []
    label_col = unit_col = fac_col = year_col = basis_col = None
    year_cols: dict[int, str] = {}
    value_cols: list[int] = []
    for ci, h in enumerate(headers):
        hl = h.lower().strip()
        if re.search(r"metric|parameter|indicator|particular|description|item|kpi|disclosure|topic", hl) and label_col is None:
            label_col = ci
        elif re.fullmatch(r"unit|units|uom|unit of measure(ment)?", hl):
            unit_col = ci
        elif re.search(r"facility|site|plant|location|factory|entity", hl):
            fac_col = ci
        elif re.fullmatch(r"(reporting )?(fy|year|period)", hl):
            year_col = ci
        elif re.search(r"basis|type|actual|estimate", hl) and not YEAR_RE.search(hl):
            basis_col = ci
        elif YEAR_RE.search(h):
            year_cols[ci] = norm_year(h)
        elif re.search(r"value|quantity|amount|current|reporting|result|data", hl):
            value_cols.append(ci)
    if label_col is None:
        label_col = 0
    start = (hdr_i + 1) if hdr_i is not None else 0
    cur_fac = ctx.get("facility") or (sheet_title if re.search(r"plant|site|facility|unit|factory", sheet_title, re.I) else None)
    for r in rows[start:]:
        cells = [t for t, _ in r]
        if not any(cells):
            continue
        label = cells[label_col] if label_col < len(cells) else ""
        if not label:
            # facility banner row (merged) e.g. "Plant: Pune"
            fm = FAC_LINE_RE.search(" ".join(cells))
            if fm:
                cur_fac = fm.group(1).strip()
            continue
        fm = FAC_LINE_RE.search(label)
        if fm and len([c for c in cells if c]) <= 2:
            cur_fac = fm.group(1).strip()
            continue
        key = match_metric(label)
        facility = (cells[fac_col] if fac_col is not None and fac_col < len(cells) and cells[fac_col] else None) or cur_fac
        unit_cell = cells[unit_col] if unit_col is not None and unit_col < len(cells) else ""
        unit_lbl = _unit_in(label) or ""
        row_basis = "estimated" if (basis_col is not None and basis_col < len(cells) and re.search("estimat", cells[basis_col], re.I)) or ESTIMATE_RE.search(" ".join(cells)) else "actual"
        row_year = norm_year(cells[year_col]) if year_col is not None and year_col < len(cells) else None
        pairs = []  # (col_idx, year)
        if year_cols:
            pairs = [(ci, y) for ci, y in year_cols.items()]
        elif value_cols:
            pairs = [(ci, row_year or ctx.get("year")) for ci in value_cols]
        else:  # no header: first numeric cell after the label
            for ci, (t, _) in enumerate(r):
                if ci != label_col and re.fullmatch(r"\s*" + NUM_RE + r"\s*%?\s*(?:" + ont.UNIT_RE + r")?\s*", t or "", re.I):
                    pairs.append((ci, row_year or ctx.get("year")))
                    break
        # natural-language chunk for retrieval
        desc_bits = []
        for ci, y in pairs:
            if ci < len(cells) and cells[ci]:
                desc_bits.append(f"{(y or headers[ci] if ci < len(headers) else y) or 'value'} = {cells[ci]}")
        if desc_bits:
            chunk_txt = f"{label} {'(' + unit_cell + ')' if unit_cell else ''}: " + "; ".join(desc_bits) + (f" [Facility: {facility}]" if facility else "")
            coord0 = r[0][1]
            chunks.append({"ref": f"{ref_prefix}{coord0}", "text": chunk_txt, "facility": facility, "period": row_year or ctx.get("year")})
        if not key:
            continue
        for ci, y in pairs:
            if ci >= len(cells) or not cells[ci]:
                continue
            vtxt = cells[ci]
            val = parse_number(vtxt) if re.search(r"\d", vtxt) else None
            if val is None:
                continue
            unit = unit_cell or _unit_in(vtxt) or unit_lbl
            if not unit and re.search("%", vtxt):
                unit = "%"
            fam = ont.METRICS[key]["family"]
            if fam in ("energy", "mass", "emissions", "water", "electricity", "volume_fuel", "gas_volume") and not unit:
                continue
            coord = r[ci][1] if ci < len(r) else r[0][1]
            conf = base_conf * (1 if y else 0.85) * (0.9 if row_basis == "estimated" else 1)
            rec = _make_metric(key, val, unit, y, facility, f"{ref_prefix}{coord}", conf,
                               f"{label} | {' | '.join(c for c in cells if c)}", row_basis, ctx.get("boundary"))
            if rec:
                metrics.append(rec)
    return metrics, chunks


# ----------------------------------------------------------------- formula evaluation
_CELL = re.compile(r"(?:'([^']+)'|([A-Za-z_][\w ]*))?!?\$?([A-Z]{1,3})\$?(\d+)")


def _eval_formula(formula: str, get, sheet: str, depth=0):
    """Evaluate simple Excel formulas: + - * / ( ) SUM AVERAGE MIN MAX over refs/ranges."""
    from openpyxl.utils import get_column_letter, column_index_from_string
    if depth > 6:
        return None
    expr = formula.lstrip("=").strip()

    def cell_val(sh, col, row):
        v = get(sh, f"{col}{row}", depth + 1)
        return float(v) if isinstance(v, (int, float)) else 0.0

    def rng(m):
        sh = (m.group(1) or m.group(2) or sheet).strip("'")
        c1, r1, c2, r2 = m.group(3), int(m.group(4)), m.group(5), int(m.group(6))
        vals = []
        for ci in range(column_index_from_string(c1), column_index_from_string(c2) + 1):
            for ri in range(r1, r2 + 1):
                vals.append(cell_val(sh, get_column_letter(ci), ri))
        return "[" + ",".join(repr(v) for v in vals) + "]"

    expr = re.sub(r"(?:'([^']+)'!|([A-Za-z_]\w*)!)?\$?([A-Z]{1,3})\$?(\d+):\$?([A-Z]{1,3})\$?(\d+)", rng, expr)

    def single(m):
        sh = (m.group(1) or m.group(2) or sheet).strip("'")
        return repr(cell_val(sh, m.group(3), int(m.group(4))))

    expr = re.sub(r"(?:'([^']+)'!|([A-Za-z_]\w*)!)?\$?\b([A-Z]{1,3})\$?(\d+)\b", single, expr)
    expr = re.sub(r"\b(SUM|AVERAGE|MIN|MAX|ROUND)\b", lambda m: "_" + m.group(1).lower(), expr, flags=re.I)
    if not re.fullmatch(r"[\d\s.+\-*/(),\[\]_a-z]*", expr):
        return None
    env = {"_sum": lambda *a: sum(sum(x) if isinstance(x, list) else x for x in a),
           "_average": lambda *a: (lambda l: sum(l) / len(l) if l else 0)([y for x in a for y in (x if isinstance(x, list) else [x])]),
           "_min": lambda *a: min(y for x in a for y in (x if isinstance(x, list) else [x])),
           "_max": lambda *a: max(y for x in a for y in (x if isinstance(x, list) else [x])),
           "_round": lambda x, n=0: round(x, int(n))}
    try:
        return eval(expr, {"__builtins__": {}}, env)  # noqa: S307 - charset validated above
    except Exception:  # noqa: BLE001
        return None


# ----------------------------------------------------------------- per-format readers
def _looks_tabular(line: str) -> bool:
    return len(re.findall(r"\d[\d,]*\.?\d*", YEAR_RE.sub(" ", line))) >= 2 and len(line) < 70


def _group_text(lines: list[tuple[str, str]], size=450) -> list[dict]:
    """Group consecutive text lines into retrieval chunks keeping first/last ref."""
    chunks, buf, refs = [], [], []
    for text, ref in lines:
        if not text.strip():
            continue
        buf.append(text.strip())
        refs.append(ref)
        if sum(len(b) for b in buf) >= size:
            chunks.append({"ref": refs[0] if refs[0] == refs[-1] else f"{refs[0]}–{refs[-1]}", "text": " ".join(buf)})
            buf, refs = [], []
    if buf:
        chunks.append({"ref": refs[0] if refs[0] == refs[-1] else f"{refs[0]}–{refs[-1]}", "text": " ".join(buf)})
    return chunks


def _ocr_image(img) -> tuple[str, float]:
    import pytesseract
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    words, confs, lines = [], [], {}
    for i, w in enumerate(data["text"]):
        if w.strip():
            c = float(data["conf"][i])
            if c >= 0:
                confs.append(c)
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines.setdefault(key, []).append(w)
    text = "\n".join(" ".join(v) for _, v in sorted(lines.items()))
    return text, (sum(confs) / len(confs) / 100 if confs else 0.0)


def _read_pdf(path, res):
    import pdfplumber
    import pypdfium2 as pdfium
    ocr_confs = []
    with pdfplumber.open(path) as pdf:
        res["meta"]["pages"] = len(pdf.pages)
        for pi, page in enumerate(pdf.pages, 1):
            txt = page.extract_text() or ""
            ocr = False
            if len(txt.strip()) < 40:
                try:
                    pil = pdfium.PdfDocument(str(path))[pi - 1].render(scale=3).to_pil()
                    txt, oc = _ocr_image(pil)
                    ocr_confs.append(oc)
                    ocr = True
                    res["meta"]["ocr_used"] = True
                except Exception as e:  # noqa: BLE001
                    res["meta"]["warnings"].append(f"OCR failed on page {pi}: {e}")
            res["pages_text"].append((pi, txt, ocr, ocr_confs[-1] if ocr else None))
            if not ocr:
                try:
                    for ti, tbl in enumerate(page.extract_tables(), 1):
                        rows = [[((c or "").replace("\n", " ").strip(), f"p{pi} table{ti} row{ri}") for c in row] for ri, row in enumerate(tbl, 1)]
                        res["tables"].append((rows, "", ocr))
                except Exception as e:  # noqa: BLE001
                    res["meta"]["warnings"].append(f"table extraction failed p{pi}: {e}")
    if ocr_confs:
        res["meta"]["ocr_confidence"] = round(sum(ocr_confs) / len(ocr_confs), 3)


def _read_image(path, res):
    from PIL import Image
    img = Image.open(path)
    txt, oc = _ocr_image(img)
    res["pages_text"].append((1, txt, True, oc))
    res["meta"].update(pages=1, ocr_used=True, ocr_confidence=round(oc, 3))


def _read_docx(path, res):
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(str(path))
    n_p = n_t = 0
    lines = []
    for child in d.element.body.iterchildren():
        if child.tag.endswith("}p"):
            p = Paragraph(child, d)
            n_p += 1
            if p.text.strip():
                lines.append((p.text, f"para {n_p}"))
        elif child.tag.endswith("}tbl"):
            n_t += 1
            t = Table(child, d)
            rows = []
            for ri, row in enumerate(t.rows, 1):
                seen, cells = set(), []
                for ci, cell in enumerate(row.cells, 1):
                    if id(cell._tc) in seen:  # merged cell repeated
                        cells.append(("", f"r{ri}c{ci}"))
                        continue
                    seen.add(id(cell._tc))
                    cells.append((cell.text.replace("\n", " ").strip(), f"row{ri}"))
                rows.append(cells)
            res["tables"].append((rows, f"table{n_t} ", False))
    res["pages_text"].append((1, None, False, None))
    res["docx_lines"] = lines
    res["meta"]["pages"] = max(1, n_p // 40 + 1)


def _read_xlsx(path, res):
    import openpyxl
    wb_f = openpyxl.load_workbook(path, data_only=False)
    wb_v = openpyxl.load_workbook(path, data_only=True)
    res["meta"]["pages"] = len(wb_f.sheetnames)
    cache: dict = {}

    def getter(sheet_name, coord, depth=0):
        k = (sheet_name, coord)
        if k in cache:
            return cache[k]
        if sheet_name not in wb_f.sheetnames:
            return None
        v = wb_v[sheet_name][coord].value
        f = wb_f[sheet_name][coord].value
        if v is None and isinstance(f, str) and f.startswith("="):
            v = _eval_formula(f, getter, sheet_name, depth)
        elif v is None:
            v = f if not (isinstance(f, str) and f.startswith("=")) else None
        cache[k] = v
        return v

    for ws in wb_f.worksheets:
        hidden = ws.sheet_state != "visible"
        if hidden:
            res["meta"]["warnings"].append(f"hidden sheet read: {ws.title}")
        merged_fill = {}
        for rng in ws.merged_cells.ranges:
            tl = ws.cell(rng.min_row, rng.min_col).value
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    merged_fill[(r, c)] = tl
        rows = []
        formulas = set()
        for r in range(1, ws.max_row + 1):
            row = []
            for c in range(1, ws.max_column + 1):
                coord = ws.cell(r, c).coordinate
                raw = ws.cell(r, c).value
                if (r, c) in merged_fill and raw is None:
                    v = merged_fill[(r, c)]
                else:
                    v = getter(ws.title, coord)
                    if isinstance(raw, str) and raw.startswith("="):
                        formulas.add(coord)
                if isinstance(v, float):
                    v = round(v, 6)
                    v = int(v) if v == int(v) else v
                row.append(("" if v is None else str(v).strip(), f"{('[hidden] ' if hidden else '')}{ws.title}!{coord}"))
            if any(t for t, _ in row):
                rows.append(row)
        res["sheets"].append({"title": ws.title, "rows": rows, "hidden": hidden, "formulas": formulas})


def _read_text(path, res, suffix):
    raw = Path(path).read_bytes().decode("utf-8", errors="ignore")
    if suffix in (".html", ".htm"):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(raw, "html.parser")
        for t in soup(["script", "style", "noscript", "nav", "footer"]):
            t.decompose()
        for ti, t in enumerate(soup.find_all("table"), 1):
            rows = [[(c.get_text(" ", strip=True), f"table{ti} row{ri}") for c in tr.find_all(["td", "th"])] for ri, tr in enumerate(t.find_all("tr"), 1)]
            res["tables"].append((rows, "", False))
            t.decompose()
        raw = soup.get_text("\n", strip=True)
    if suffix == ".csv":
        rows = [[(c.strip(), f"row{ri}") for c in row] for ri, row in enumerate(csv.reader(io.StringIO(raw)), 1)]
        res["tables"].append((rows, "", False))
        res["pages_text"].append((1, None, False, None))
    else:
        res["pages_text"].append((1, raw, False, None))
    res["meta"]["pages"] = 1


def detect_company(text: str) -> str | None:
    m = re.search(r"(?:company|organisation|organization|entity)\s*[:\-]\s*([A-Z][\w&.,' \-]{2,60}?(?:Limited|Ltd\.?|Inc\.?|Corporation|Corp\.?|Pvt\.? Ltd\.?|LLP|Private Limited))", text)
    if m:
        return m.group(1).strip(" .,")
    m = re.search(r"\b([A-Z][A-Za-z&.\-]+(?:\s+[A-Z][A-Za-z&.\-]+){0,4}\s+(?i:limited|ltd\.?|inc\.?|corporation|pvt\.? ltd\.?|private limited))", text[:3000])
    return m.group(1).strip(" .,") if m else None


def extract_file(path: str | Path, filename: str, company: str | None = None, period: str | None = None) -> dict:
    path = Path(path)
    suffix = path.suffix.lower()
    res = {"meta": {"pages": 0, "ocr_used": False, "ocr_confidence": None, "warnings": [], "company": company, "period": period},
           "pages_text": [], "tables": [], "sheets": []}
    if suffix == ".pdf":
        _read_pdf(path, res)
    elif suffix in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"):
        _read_image(path, res)
    elif suffix == ".docx":
        _read_docx(path, res)
    elif suffix in (".xlsx", ".xlsm"):
        _read_xlsx(path, res)
    elif suffix in (".txt", ".md", ".csv", ".html", ".htm"):
        _read_text(path, res, suffix)
    else:
        raise ValueError(f"Unsupported file type: {suffix}")

    all_text = "\n".join(t for _, t, _, _ in res["pages_text"] if t) + "\n".join(t for t, _ in res.get("docx_lines", []))
    all_text = all_text or " ".join(t for sh in res["sheets"] for row in sh["rows"][:6] for t, _ in row)
    if not res["meta"]["company"]:
        res["meta"]["company"] = detect_company(all_text)
    if not res["meta"]["period"]:
        res["meta"]["period"] = strict_period(all_text[:3000]) or strict_period(filename) or norm_year(all_text[:1500]) or norm_year(filename)
    doc_year = res["meta"]["period"]
    company = res["meta"]["company"]
    segments, metrics = [], []

    def add(m_list, c_list, base_ctx_period=None):
        metrics.extend(m_list)
        for c in c_list:
            c.setdefault("period", base_ctx_period or doc_year)
            c.setdefault("facility", None)
            segments.append(c)

    # text pages
    for pi, txt, ocr, ocr_c in res["pages_text"]:
        if not txt:
            continue
        ctx = {"year": doc_year, "facility": None, "boundary": None}
        raw_lines = [l.strip() for l in txt.splitlines() if l.strip()]
        joined: list[str] = []
        for l in raw_lines:  # re-join wrapped sentences (previous line long and not terminated)
            if joined and len(joined[-1]) >= 55 and not re.search(r"[.:;!?]$", joined[-1]) and not _looks_tabular(l):
                joined[-1] += " " + l
            else:
                joined.append(l)
        lines = [(ln, f"p{pi}") for ln in joined]
        found = []
        conf_mult = (0.6 + 0.4 * (ocr_c or 0)) if ocr else 1.0
        for ln, ref in lines:
            hm = FAC_HDR_RE.search(ln)
            if hm and not match_metric(ln):
                ctx["facility"] = hm.group(1)
            if y := norm_year(ln) if re.search(r"(?i)\b(fy|financial year|reporting (period|year)|for the year)\b", ln) and not match_metric(ln) else None:
                ctx["year"] = y
            if "consolidated" in ln.lower() and not match_metric(ln):
                ctx["boundary"] = "consolidated"
            elif "standalone" in ln.lower() and not match_metric(ln):
                ctx["boundary"] = "standalone"
            for rec in scan_line(ln, ref + (" (OCR)" if ocr else ""), ctx, 0.8 * conf_mult):
                found.append(rec)
        for c in _group_text(lines):
            c["facility"] = None
            c["period"] = doc_year
            segments.append(c)
        metrics.extend(found)
    # docx paragraphs
    if res.get("docx_lines"):
        ctx = {"year": doc_year, "facility": None, "boundary": None}
        for ln, ref in res["docx_lines"]:
            if re.search(r"(?i)\b(fy|financial year|reporting (period|year))\b", ln) and not match_metric(ln) and norm_year(ln):
                ctx["year"] = norm_year(ln)
            metrics.extend(scan_line(ln, ref, ctx, 0.82))
        for c in _group_text(res["docx_lines"]):
            c["period"], c["facility"] = doc_year, None
            segments.append(c)
    # tables (pdf/docx/html/csv)
    for rows, prefix, ocr in res["tables"]:
        ctx = {"year": doc_year, "facility": None, "boundary": None}
        m, c = scan_table(rows, prefix, ctx, 0.88)
        add(m, c)
    # spreadsheets
    for sh in res["sheets"]:
        ctx = {"year": doc_year, "facility": None, "boundary": None}
        # sheet-level year in title rows
        for row in sh["rows"][:3]:
            joined = " ".join(t for t, _ in row)
            if norm_year(joined) and not match_metric(joined) and not ctx.get("year"):
                ctx["year"] = norm_year(joined)
        m, c = scan_table(sh["rows"], "", ctx, 0.9 if not sh["hidden"] else 0.78, sheet_title=sh["title"])
        for rec in m:
            if any(rec["ref"].endswith(f) or rec["ref"].split("!")[-1] == f for f in sh["formulas"]):
                rec["confidence"] = round(rec["confidence"] * 0.95, 3)
                rec["snippet"] += " [formula-derived]"
        add(m, c)
        # sheet-level facility from title
    # de-duplicate identical metrics within the document (merge refs)
    seen, uniq = {}, []
    for m in metrics:
        k = (m["metric"], m["year"], fac_key(m["facility"]), m["basis"], round(m["norm_value"], 4))
        if k in seen:
            seen[k]["boundary"] = seen[k]["boundary"] or m["boundary"]
            if m["ref"] not in seen[k]["ref"]:
                seen[k]["ref"] += "; " + m["ref"]
            seen[k]["confidence"] = max(seen[k]["confidence"], m["confidence"])
            continue
        seen[k] = m
        uniq.append(m)
    for s in segments:
        s["company"] = company
    return {"segments": segments, "metrics": uniq, "meta": res["meta"]}
