"""Questionnaire ingestion and export that does NOT depend on fixed column names or wording.

The question column is detected statistically (how many cells look like questions/requests),
the answer column is the header that looks like a response field, else the next free column."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

_Q_START = re.compile(r"^\s*(\d+[\).\s]+)?(what|which|who|when|where|how|does|do|did|is|are|was|were|has|have|can|will|describe|explain|provide|report|state|list|indicate|disclose|total|number|please|percentage|quantity|amount|give|specify|detail|confirm|enter|mention|count|size|aggregate|proportion|frequency|instances|complaints|weight|volume|output|annual|overall|female|renewable|diesel|natural|water|grid|direct|purchased|indirect|combined|effluent|reportable|waste|energy|electricity|employee|gender|hours|hectares|lost|women)\b", re.I)
_ANS_HDR = re.compile(r"answer|response|reply|value|input|disclosure response|your", re.I)


def _is_q(t: str) -> bool:
    t = (t or "").strip()
    if len(t) < 10 or not re.search(r"[A-Za-z]{3}", t):
        return False
    return t.endswith("?") or bool(_Q_START.match(t)) or len(t.split()) >= 6


def _is_item(t: str) -> bool:
    """Looser test used INSIDE the detected question column: any substantive line item."""
    t = (t or "").strip()
    return len(t) >= 8 and len(t.split()) >= 2 and bool(re.search(r"[A-Za-z]{3}", t))


def _pick_cols(grid: list[list[str]]):
    """Return (q_col, header_row_idx, ans_col) from a rectangular grid of strings."""
    if not grid:
        return None
    ncols = max(len(r) for r in grid)
    best, qcol = -1, None
    for c in range(ncols):
        vals = [r[c] for r in grid if c < len(r) and r[c]]
        score = sum(2 if v.strip().endswith("?") else (1 if _is_q(v) else 0) for v in vals) + 0.01 * sum(len(v) for v in vals) / max(1, len(vals))
        if score > best:
            best, qcol = score, c
    if qcol is None:
        return None
    first_q = next((i for i, r in enumerate(grid) if qcol < len(r) and _is_q(r[qcol])), 0)
    hdr = None
    for i in range(first_q - 1, -1, -1):
        if any(grid[i]):
            hdr = i
            break
    acol = None
    if hdr is not None:
        for c, h in enumerate(grid[hdr]):
            if c != qcol and h and _ANS_HDR.search(h):
                acol = c
                break
    if acol is None:
        acol = qcol + 1
        # first column right of qcol whose body cells are all empty
        for c in range(qcol + 1, ncols + 1):
            if all((c >= len(r) or not r[c]) for r in grid[(hdr or 0) + 1:]):
                acol = c
                break
    return qcol, hdr, acol


def parse(path: str | Path, filename: str | None = None) -> dict:
    path = Path(path)
    suf = path.suffix.lower()
    qs = []
    layout = {"type": suf}
    if suf in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(path)
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            grid = [[("" if c.value is None else str(c.value).strip()) for c in row] for row in ws.iter_rows()]
            pc = _pick_cols(grid)
            if not pc:
                continue
            qcol, hdr, acol = pc
            n = 0
            for ri, row in enumerate(grid):
                if hdr is not None and ri <= hdr:
                    continue
                if qcol < len(row) and _is_item(row[qcol]):
                    qs.append({"text": row[qcol], "sheet": ws.title, "cell": f"{ws.cell(ri + 1, qcol + 1).coordinate}", "row": ri + 1, "qcol": qcol + 1, "acol": acol + 1})
                    n += 1
            layout[ws.title] = {"qcol": qcol + 1, "acol": acol + 1, "header_row": (hdr + 1) if hdr is not None else None, "n": n}
    elif suf == ".csv":
        grid = [[c.strip() for c in row] for row in csv.reader(io.StringIO(path.read_bytes().decode("utf-8", errors="ignore")))]
        pc = _pick_cols(grid)
        if pc:
            qcol, hdr, acol = pc
            for ri, row in enumerate(grid):
                if hdr is not None and ri <= hdr:
                    continue
                if qcol < len(row) and _is_item(row[qcol]):
                    qs.append({"text": row[qcol], "sheet": "csv", "cell": f"row{ri + 1}", "row": ri + 1, "qcol": qcol + 1, "acol": acol + 1})
            layout["csv"] = {"qcol": qcol + 1, "acol": acol + 1, "header_row": (hdr + 1) if hdr is not None else None}
    elif suf == ".docx":
        import docx
        d = docx.Document(str(path))
        for ti, t in enumerate(d.tables, 1):
            grid = [[c.text.strip() for c in r.cells] for r in t.rows]
            pc = _pick_cols(grid)
            if pc:
                qcol, hdr, acol = pc
                for ri, row in enumerate(grid):
                    if hdr is not None and ri <= hdr:
                        continue
                    if _is_item(row[qcol]):
                        qs.append({"text": row[qcol], "sheet": f"table{ti}", "cell": f"row{ri + 1}", "row": ri + 1, "qcol": qcol + 1, "acol": acol + 1})
        for pi, p in enumerate(d.paragraphs, 1):
            if p.text.strip().endswith("?") or re.match(r"^\s*\d+[\).]\s+\S", p.text):
                if _is_q(p.text):
                    qs.append({"text": re.sub(r"^\s*\d+[\).]\s+", "", p.text.strip()), "sheet": "doc", "cell": f"para{pi}", "row": pi, "qcol": 0, "acol": 0})
    elif suf == ".pdf":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            for pi, pg in enumerate(pdf.pages, 1):
                for li, ln in enumerate((pg.extract_text() or "").splitlines(), 1):
                    if _is_q(ln):
                        qs.append({"text": re.sub(r"^\s*\d+[\).]\s+", "", ln.strip()), "sheet": f"p{pi}", "cell": f"line{li}", "row": li, "qcol": 0, "acol": 0})
    else:  # txt / md
        for li, ln in enumerate(path.read_bytes().decode("utf-8", errors="ignore").splitlines(), 1):
            if _is_q(ln):
                qs.append({"text": re.sub(r"^\s*\d+[\).]\s+", "", ln.strip()), "sheet": "txt", "cell": f"line{li}", "row": li, "qcol": 0, "acol": 0})
    return {"questions": qs, "layout": layout}


def export(src: str | Path, out: str | Path, rows: list[dict]) -> Path:
    """rows: [{sheet,row,qcol,acol,answer,source,confidence,status}] -> filled copy of the original file."""
    src, out = Path(src), Path(out)
    suf = src.suffix.lower()
    if suf in (".xlsx", ".xlsm"):
        import openpyxl
        from openpyxl.styles import PatternFill
        wb = openpyxl.load_workbook(src)
        fills = {"answered": "C6EFCE", "conflict": "FFEB9C", "insufficient": "F4CCCC", "needs_review": "FFEB9C"}
        done = set()
        for r in rows:
            ws = wb[r["sheet"]]
            a = r["acol"]
            ws.cell(r["row"], a).value = r["answer"]
            ws.cell(r["row"], a + 1).value = r["source"]
            ws.cell(r["row"], a + 2).value = f"{r['confidence']:.2f}" if r["confidence"] is not None else ""
            ws.cell(r["row"], a + 3).value = r["status"]
            ws.cell(r["row"], a).fill = PatternFill("solid", fgColor=fills.get(r["status"], "FFFFFF"))
            if ws.title not in done:
                hr = r["row"] - 1
                for off, h in ((1, "Source / evidence"), (2, "Confidence"), (3, "Status")):
                    if hr >= 1 and not ws.cell(hr, a + off).value:
                        ws.cell(hr, a + off).value = h
                ws.column_dimensions[ws.cell(1, a).column_letter].width = 40
                ws.column_dimensions[ws.cell(1, a + 1).column_letter].width = 50
                done.add(ws.title)
        wb.save(out)
    elif suf == ".csv":
        grid = [list(r) for r in csv.reader(io.StringIO(src.read_bytes().decode("utf-8", errors="ignore")))]
        w = max(len(r) for r in grid)
        for r in grid:
            r += [""] * (w - len(r))
        acol = rows[0]["acol"] - 1 if rows else w
        for g in grid:
            g.extend(["", "", ""]) if len(g) < acol + 4 else None
        for r in rows:
            g = grid[r["row"] - 1]
            g[acol], g[acol + 1], g[acol + 2], g[acol + 3] = r["answer"], r["source"], f"{r['confidence']:.2f}" if r["confidence"] is not None else "", r["status"]
        hdr = (grid[0] if grid else [])
        if hdr and len(hdr) > acol + 3:
            hdr[acol + 1], hdr[acol + 2], hdr[acol + 3] = "Source / evidence", "Confidence", "Status"
        with open(out, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(grid)
    else:
        out = out.with_suffix(".csv")
        with open(out, "w", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            wr.writerow(["Question", "Answer", "Source", "Confidence", "Status"])
            for r in rows:
                wr.writerow([r.get("question", ""), r["answer"], r["source"], r["confidence"], r["status"]])
    return out
