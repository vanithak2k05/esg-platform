"""Agents: Document Extraction, Web Search, Web Scraping."""
from __future__ import annotations

import hashlib
import re
import time
import urllib.robotparser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from .. import config, db, store
from ..engines.extract import extract_file
from ..registry import register
from .base import AgentError, BaseAgent, Ctx


@register
class DocumentExtractionAgent(BaseAgent):
    name = "document_extraction"
    description = ("Universal extraction: digital/scanned PDF (OCR), DOCX, multi-sheet XLSX (merged cells, hidden sheets, formulas), CSV/TXT/HTML, images. "
                   "Normalises each metric with value, unit, year, facility, page/cell reference and confidence; classifies the document; chunks text for retrieval.")
    input_schema = {"document_ids": "list[str] (optional; default: all unprocessed)", "only_web": "bool"}
    output_schema = {"documents": "int", "metrics": "int", "chunks": "int", "ocr_documents": "list[str]", "failures": "list"}
    tools = ["pdfplumber", "pypdfium2+tesseract OCR", "python-docx", "openpyxl (formula evaluator)", "BeautifulSoup"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        ids = params.get("document_ids") or ctx.params.get("document_ids")
        docs = store.docs_in_scope({"document_ids": ids}) if ids else db.query("SELECT * FROM documents")
        if params.get("only_web"):
            docs = [d for d in docs if d.get("url")]
        docs = [d for d in docs if d["status"] != "processed" or params.get("force") or ctx.params.get("force_reextract")]
        tot_m = tot_c = 0
        ocr_docs, failures = [], []
        for d in docs:
            try:
                res = ctx.tool(self.name, "extract_file", d["filename"], extract_file, d["path"], d["filename"], ctx.params.get("company"), None)
                if res["meta"].get("ocr_used"):
                    ocr_docs.append(d["filename"])
                kind = store.classify_kind(d["filename"], res["meta"], len(res["metrics"]))
                out = store.save_extraction(d["id"], res, d["source_type"], kind, ctx.workflow_id)
                tot_m += out["metrics"]
                tot_c += out["chunks"]
                ctx.audit("document", d["id"], "extracted", self.name, {"metrics": out["metrics"], "chunks": out["chunks"], "warnings": res["meta"]["warnings"]})
            except Exception as e:  # noqa: BLE001 - one bad file must not kill the batch
                db.update("documents", d["id"], {"status": "failed", "meta": f'{{"error": {repr(str(e))!r}}}'.replace("'", '"')})
                failures.append({"document": d["filename"], "error": str(e)})
        if docs and len(failures) == len(docs):
            raise AgentError(f"all {len(docs)} documents failed extraction: {failures[0]['error']}")
        return {"documents": len(docs) - len(failures), "metrics": tot_m, "chunks": tot_c, "ocr_documents": ocr_docs, "failures": failures}


# ------------------------------------------------------------------ web helpers
_last_hit: dict[str, float] = {}
_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}


def _rate_limit(host: str):
    wait = config.WEB_RATE_LIMIT_SECONDS - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.time()


def robots_allowed(url: str, client: httpx.Client) -> bool:
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = client.get(base + "/robots.txt", timeout=10)
            if r.status_code == 200:
                rp.parse(r.text.splitlines())
            elif r.status_code in (401, 403):
                rp.disallow_all = True
            else:
                rp.allow_all = True
        except Exception:  # noqa: BLE001 - unreachable robots => be conservative? treat as allow only if site reachable later
            rp = None
        _robots[base] = rp
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(config.USER_AGENT, url)


@register
class WebSearchAgent(BaseAgent):
    name = "web_search"
    description = "Searches the public web for sustainability evidence on gaps found by the Research agent. Records URLs, titles, snippets and retrieval timestamps."
    input_schema = {"queries": "list[str]", "max_results": "int"}
    output_schema = {"results": "list[{url,title,snippet,retrieved_at,query}]", "errors": "list"}
    tools = ["httpx", "DuckDuckGo HTML endpoint (configurable)"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        queries = params.get("queries") or []
        results, errors = [], []
        seen = set()
        with httpx.Client(headers={"User-Agent": config.USER_AGENT}, follow_redirects=True, timeout=15) as client:
            for q in queries[: params.get("max_queries", 4)]:
                host = urlparse(config.SEARCH_ENDPOINT).netloc
                _rate_limit(host)
                try:
                    r = ctx.tool(self.name, "search", q, client.post, config.SEARCH_ENDPOINT, data={"q": q})
                    r.raise_for_status()
                except Exception as e:  # noqa: BLE001 - network may be blocked; report honestly, do not fabricate results
                    errors.append({"query": q, "error": str(e)[:200]})
                    continue
                soup = BeautifulSoup(r.text, "html.parser")
                for a in soup.select("a.result__a")[: params.get("max_results", 5)]:
                    href = a.get("href", "")
                    if "uddg=" in href:
                        href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
                    if href.startswith("//"):
                        href = "https:" + href
                    if not href.startswith("http") or href in seen:
                        continue
                    seen.add(href)
                    sn = a.find_parent(class_="result")
                    snippet = sn.select_one(".result__snippet").get_text(" ", strip=True) if sn and sn.select_one(".result__snippet") else ""
                    results.append({"url": href, "title": a.get_text(" ", strip=True), "snippet": snippet, "retrieved_at": db.now(), "query": q})
        return {"results": results, "errors": errors, "note": "empty results with errors usually means the network blocks the search endpoint"}


@register
class WebScrapingAgent(BaseAgent):
    name = "web_scraping"
    description = ("Fetches sustainability pages/PDFs while respecting robots.txt and per-domain rate limits; follows pagination; falls back to a headless browser for "
                   "JavaScript-rendered pages; stores each page as SECONDARY evidence with URL and retrieval timestamp.")
    input_schema = {"urls": "list[str]", "max_pages": "int"}
    output_schema = {"fetched": "list[{url,status,document_id,robots_allowed,retrieved_at,pages_followed}]", "skipped": "list"}
    tools = ["httpx", "urllib.robotparser", "playwright (JS fallback)"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        urls = params.get("urls") or []
        fetched, skipped, new_ids = [], [], []
        with httpx.Client(headers={"User-Agent": config.USER_AGENT}, follow_redirects=True, timeout=25) as client:
            for url in urls:
                try:
                    if not robots_allowed(url, client):
                        skipped.append({"url": url, "reason": "disallowed by robots.txt"})
                        ctx.log_tool(self.name, "robots", url, "blocked", 0, "disallowed")
                        continue
                    pages, texts, ctype, content = 0, [], "", b""
                    cur = url
                    while cur and pages < params.get("max_pages", config.WEB_MAX_PAGES):
                        if not robots_allowed(cur, client):
                            break
                        _rate_limit(urlparse(cur).netloc)
                        r = ctx.tool(self.name, "fetch", cur, client.get, cur)
                        r.raise_for_status()
                        ctype = r.headers.get("content-type", "")
                        pages += 1
                        if "pdf" in ctype or cur.lower().endswith(".pdf"):
                            content = r.content
                            break
                        html = r.text
                        soup = BeautifulSoup(html, "html.parser")
                        visible = soup.get_text(" ", strip=True)
                        if len(visible) < 200 and soup.find("script"):
                            html2 = self._render_js(ctx, cur)
                            if html2:
                                html = html2
                            else:
                                skipped.append({"url": cur, "reason": "JavaScript-rendered page and no headless browser available"})
                        texts.append(html)
                        nxt = BeautifulSoup(html, "html.parser").select_one("a[rel=next], link[rel=next]")
                        if not nxt:
                            nxt = next((a for a in BeautifulSoup(html, "html.parser").find_all("a") if a.get_text(strip=True).lower() in ("next", "next >", "next ›", "›", "»")), None)
                        cur = urljoin(cur, nxt.get("href")) if nxt and nxt.get("href") else None
                    doc_id = db.new_id("doc")
                    if content:
                        fn = Path(urlparse(url).path).name or "download.pdf"
                        path = config.UPLOAD_DIR / f"{doc_id}_{fn}"
                        path.write_bytes(content)
                    elif texts:
                        fn = (re.sub(r"[^A-Za-z0-9]+", "_", urlparse(url).netloc + urlparse(url).path)[:60] or "page") + ".html"
                        path = config.UPLOAD_DIR / f"{doc_id}_{fn}"
                        path.write_text("\n<!-- PAGE BREAK -->\n".join(texts), encoding="utf-8")
                        content = path.read_bytes()
                    else:
                        continue
                    retrieved = db.now()
                    db.insert("documents", {"id": doc_id, "filename": fn, "path": str(path), "kind": None, "company": ctx.params.get("company"), "period": ctx.params.get("period"),
                                            "source_type": "secondary", "url": url, "retrieved_at": retrieved, "content_hash": hashlib.sha256(content).hexdigest(),
                                            "status": "uploaded", "pages": pages, "uploaded_at": retrieved, "meta": None})
                    new_ids.append(doc_id)
                    fetched.append({"url": url, "status": "ok", "document_id": doc_id, "robots_allowed": True, "retrieved_at": retrieved, "pages_followed": pages})
                except Exception as e:  # noqa: BLE001
                    skipped.append({"url": url, "reason": str(e)[:200]})
        return {"fetched": fetched, "skipped": skipped, "new_document_ids": new_ids}

    @staticmethod
    def _render_js(ctx, url):
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                b = p.chromium.launch()
                pg = b.new_page(user_agent=config.USER_AGENT)
                pg.goto(url, wait_until="networkidle", timeout=30000)
                html = pg.content()
                b.close()
            ctx.log_tool("web_scraping", "playwright_render", url, "ok", 0)
            return html
        except Exception as e:  # noqa: BLE001
            ctx.log_tool("web_scraping", "playwright_render", url, "error", 0, repr(e))
            return None
