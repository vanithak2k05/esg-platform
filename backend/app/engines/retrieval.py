"""Hybrid retrieval: BM25 (keyword) + TF-IDF/ontology-concept similarity (semantic proxy),
with period / company / facility filters, primary-vs-secondary labelling and
near-duplicate detection so repeated text is never counted as independent confirmation.

NOTE: the semantic component is lexical-semantic (stemming + ESG ontology concept expansion),
not a neural embedding model. It runs offline and deterministically; see README for trade-offs.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict

from . import ontology as ont
from .extract import fac_key


# domain-neutral lexical equivalences applied to BOTH questions and ontology phrases
_CANON = {"female": "women", "woman": "women", "females": "women", "staff": "employee", "personnel": "employee", "employees": "employee",
          "used": "consum", "usage": "consum", "use": "consum", "consumption": "consum", "consumed": "consum", "consume": "consum",
          "fatalities": "fatal", "fatality": "fatal", "deaths": "fatal", "death": "fatal", "fatal": "fatal",
          "manhours": "hour", "hours": "hour", "hour": "hour", "turnover": "revenue", "produced": "produc", "production": "produc", "output": "produc",
          "wastewater": "effluent", "released": "discharg", "discharged": "discharg", "discharge": "discharg"}


def stem(w: str) -> str:
    if w in _CANON:
        return _CANON[w]
    if len(w) > 4:
        w = re.sub(r"(ing|ed|es|s|e|d|ly)$", "", w)
    return _CANON.get(w, w)


def toks(text: str) -> list[str]:
    return [stem(t) for t in ont.tokens(text)]


def norm_text(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def text_hash(t: str) -> str:
    return hashlib.sha1(norm_text(t).encode()).hexdigest()


def shingles(t: str, n=3) -> set:
    w = norm_text(t).split()
    return {" ".join(w[i:i + n]) for i in range(max(1, len(w) - n + 1))}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# concept ids per text, from ontology synonyms & policy keywords
_CONCEPTS = {}
for k, d in ont.METRICS.items():
    _CONCEPTS[k] = [norm_text(s) for s in d["syn"]]
for k, d in ont.POLICY_TOPICS.items():
    _CONCEPTS[k] = [norm_text(s) for s in d["kw"]]


def concepts_in(text: str) -> set[str]:
    nt = " " + norm_text(text) + " "
    return {c for c, syns in _CONCEPTS.items() if any(f" {s} " in nt for s in syns)}


def expand_query(q: str) -> list[str]:
    t = toks(q)
    for c in concepts_in(q):
        d = ont.METRICS.get(c) or ont.POLICY_TOPICS.get(c)
        t += toks(d["desc"])
    return t


class Index:
    def __init__(self, chunks: list[dict]):
        self.chunks = chunks
        self.docs = [toks(c["text"]) for c in chunks]
        self.tf = [Counter(d) for d in self.docs]
        self.dl = [len(d) for d in self.docs]
        self.avg = (sum(self.dl) / len(self.dl)) if self.dl else 1.0
        self.df = Counter()
        for d in self.docs:
            for w in set(d):
                self.df[w] += 1
        self.n = len(chunks)
        self.concepts = [concepts_in(c["text"]) for c in chunks]
        self.postings = defaultdict(list)
        for i, d in enumerate(self.tf):
            for w in d:
                self.postings[w].append(i)
        self.idf = {w: math.log(1 + (self.n - df + 0.5) / (df + 0.5)) for w, df in self.df.items()}

    def _bm25(self, qt: list[str], cand: set[int]) -> dict[int, float]:
        k1, b = 1.5, 0.75
        out = {}
        for i in cand:
            s = 0.0
            for w in set(qt):
                f = self.tf[i].get(w, 0)
                if f:
                    s += self.idf[w] * f * (k1 + 1) / (f + k1 * (1 - b + b * self.dl[i] / self.avg))
            out[i] = s
        return out

    def _sem(self, q: str, qt: list[str], cand: set[int]) -> dict[int, float]:
        qc = concepts_in(q)
        qv = Counter(qt)
        qn = math.sqrt(sum((v * self.idf.get(w, 0)) ** 2 for w, v in qv.items())) or 1.0
        out = {}
        for i in cand:
            dot = sum(v * self.idf.get(w, 0) * self.tf[i].get(w, 0) * self.idf.get(w, 0) for w, v in qv.items())
            dn = math.sqrt(sum((v * self.idf.get(w, 0)) ** 2 for w, v in self.tf[i].items())) or 1.0
            cos = dot / (qn * dn)
            cj = (len(qc & self.concepts[i]) / len(qc | self.concepts[i])) if (qc | self.concepts[i]) else 0.0
            out[i] = 0.5 * cos + 0.5 * cj if qc else cos
        return out

    def search(self, query: str, k=5, period=None, company=None, facility=None, source_type=None) -> list[dict]:
        qt = expand_query(query)
        cand = set()
        for w in set(qt):
            cand.update(self.postings.get(w, ()))
        fk = fac_key(facility)
        keep = set()
        for i in cand:
            c = self.chunks[i]
            if period and c.get("period") and c["period"] != period:
                continue
            if company and c.get("company") and norm_text(company) not in norm_text(c["company"]) and norm_text(c["company"]) not in norm_text(company):
                continue
            if fk and not (fac_key(c.get("facility")) == fk or fk in norm_text(c["text"])):
                continue
            if source_type and c.get("source_type") != source_type:
                continue
            keep.add(i)
        if not keep:
            return []
        bm = self._bm25(qt, keep)
        mx = max(bm.values()) or 1.0
        sem = self._sem(query, qt, keep)
        scored = []
        for i in keep:
            score = 0.5 * (bm[i] / mx) + 0.5 * sem[i]
            scored.append((score, i))
        scored.sort(reverse=True)
        res = []
        for score, i in scored[:k]:
            c = dict(self.chunks[i])
            c["score"] = round(score, 4)
            c["keyword_score"] = round(bm[i] / mx, 4)
            c["semantic_score"] = round(sem[i], 4)
            res.append(c)
        return res


def mark_duplicates(chunks: list[dict], threshold=0.8) -> None:
    """Annotate chunks in-place with dup_of (id of earlier near-identical chunk, any document).
    Earlier = primary sources first, then by document order."""
    order = sorted(range(len(chunks)), key=lambda i: (chunks[i].get("source_type") != "primary", i))
    seen: list[tuple[str, set]] = []
    for i in order:
        c = chunks[i]
        sh = shingles(c["text"])
        dup = None
        for cid, s2 in seen:
            if len(sh) >= 4 and jaccard(sh, s2) >= threshold:
                dup = cid
                break
        c["dup_of"] = dup
        c["text_hash"] = text_hash(c["text"])
        if dup is None:
            seen.append((c["id"], sh))


def independent_sources(evidence: list[dict]) -> int:
    """Count truly independent evidence: distinct non-duplicate chunks from distinct documents."""
    keys = set()
    for e in evidence:
        if e.get("dup_of"):
            continue
        keys.add((e.get("document_id"), e.get("source_type")))
    return len(keys)
