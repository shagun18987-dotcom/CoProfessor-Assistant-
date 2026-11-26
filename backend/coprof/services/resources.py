"""External resource verification against public catalogues (existence check - not relevance)."""
from __future__ import annotations

import re

import httpx

HEAD = {"User-Agent": "CoProfessor/1.0 (resource verification)"}


class Unverified(ValueError):
    pass


def verify(rtype: str, identifier: str = "", title: str = "") -> dict:
    """Return {title, authors, year, url}; raise Unverified when nothing real is found."""
    try:
        with httpx.Client(timeout=12, follow_redirects=True, headers=HEAD) as c:
            if rtype == "book":
                isbn = re.sub(r"[^0-9Xx]", "", identifier)
                if isbn:
                    r = c.get(f"https://openlibrary.org/api/books?bibkeys=ISBN:{isbn}&format=json&jscmd=data").json()
                    d = r.get(f"ISBN:{isbn}")
                    if d:
                        return {"title": d["title"], "authors": ", ".join(a["name"] for a in d.get("authors", [])),
                                "year": _year(d.get("publish_date", "")), "url": d.get("url", "")}
                if title:
                    docs = c.get("https://openlibrary.org/search.json", params={"title": title, "limit": 1}).json().get("docs", [])
                    if docs:
                        d = docs[0]
                        return {"title": d["title"], "authors": ", ".join(d.get("author_name", [])[:3]), "year": d.get("first_publish_year"),
                                "url": f"https://openlibrary.org{d['key']}"}
            elif rtype == "paper":
                doi = identifier.strip().removeprefix("https://doi.org/")
                if doi:
                    r = c.get(f"https://api.crossref.org/works/{doi}")
                    if r.status_code == 200:
                        m = r.json()["message"]
                        return {"title": (m.get("title") or [title])[0], "authors": ", ".join(f"{a.get('family', '')}" for a in m.get("author", [])[:3]),
                                "year": (m.get("issued", {}).get("date-parts") or [[None]])[0][0], "url": f"https://doi.org/{doi}"}
            elif rtype == "video":
                r = c.get("https://www.youtube.com/oembed", params={"url": identifier, "format": "json"})
                if r.status_code == 200:
                    j = r.json()
                    return {"title": j["title"], "authors": j.get("author_name", ""), "year": None, "url": identifier}
            elif rtype == "web":
                r = c.head(identifier)
                if r.status_code < 400:
                    return {"title": title or identifier, "authors": "", "year": None, "url": identifier}
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise Unverified(f"could not reach the catalogue ({exc.__class__.__name__})") from exc
    raise Unverified("no matching record found in the public catalogue")


def _year(s: str) -> int | None:
    m = re.search(r"(19|20)\d{2}", s or "")
    return int(m.group(0)) if m else None
