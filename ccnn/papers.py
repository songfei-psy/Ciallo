"""Conservative, anonymous lookup by exact normalized title or matching DOI.
Only bibliographic metadata leaves the device. No login or subscription automation.
"""
from html.parser import HTMLParser
from hashlib import sha256
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import time
import unicodedata
from urllib.parse import quote, unquote, urljoin, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener, Request

from .notice import clean, day_text, InputError

LIMIT = 55 * 1024 * 1024
META = 3 * 1024 * 1024


def norm(s):
    return "".join(x for x in unicodedata.normalize("NFKC", s).casefold() if x.isalnum())


def doi(s):
    match = re.search(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", unquote(s), re.I)
    return match.group().rstrip(".,;").lower() if match else ""


def file_path(folder, plan):
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", plan.title).strip(". ")
    # Two different titles can share a truncated or sanitized filename.
    if stem != plan.title or len(stem.encode("utf-8")) > 190:
        suffix = sha256(plan.title.encode("utf-8")).hexdigest()[:10]
        stem = stem.encode("utf-8")[:177].decode("utf-8", "ignore") + " - " + suffix
    return Path(folder).expanduser() / (day_text(plan.current.day) + " - " + stem + ".pdf")


def entries(plan):
    return [dict(title=p.title, doi=doi(p.link), file="", kind="", error="") for p in plan.papers]


def collect(plan, fetch_one, index=None):
    """Keep failures local to a single title. Rows always follow sheet order."""
    rows = entries(plan)
    if index is not None and (type(index) is not int or not 0 <= index < len(rows)):
        raise InputError("文献序号已失效，请重读排期。")
    for i, row in enumerate(rows):
        if index is not None and i != index:
            continue
        try:
            path, kind = fetch_one(plan.for_paper(i))
            if not path:
                raise InputError("尚未获取 PDF。")
            row.update(file=str(path), kind=kind)
        except InputError as exc:
            row["error"] = str(exc)[:160]
        except Exception:
            row["error"] = "下载未完成，请核对网络或下载目录。"
    return rows


def validate_url(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.port not in (None, 443)
            or "\\" in url or any(ord(c) < 32 for c in url)):
        raise ValueError("需要公开 HTTPS 地址。")
    records = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
    if not records or any(not ipaddress.ip_address(r[4][0]).is_global for r in records):
        raise ValueError("不接受本地或内网地址。")


class SecureRedirect(HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit):
    validate_url(url)
    req = Request(url, headers={"User-Agent": "CCNN-Meeting-Assistant/0.1 (academic reading)",
                                "Accept": "application/pdf, application/json, text/html;q=0.8"})
    with build_opener(SecureRedirect).open(req, timeout=7) as resp:
        data = resp.read(limit + 1)
        if len(data) > limit:
            raise ValueError("回复过大")
        return data


class ArticleMeta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = {}

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            attrs = dict(attrs)
            k = (attrs.get("name") or attrs.get("property") or "").lower()
            self.items[k] = attrs.get("content", "")


def is_pdf(data):
    return data.startswith(b"%PDF-") and b"%%EOF" in data[-4096:] and b"startxref" in data[-4096:]


def write_once(path, data):
    if not is_pdf(data):
        raise ValueError("不是完整 PDF。")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False, suffix=".part") as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink()
            raise
    try:
        # Atomic publication without replacing a user's existing file.
        try:
            os.link(str(temp), str(path))
        except FileExistsError:
            raise
        except OSError:
            with path.open("xb") as dest:
                try:
                    dest.write(data)
                except BaseException:
                    dest.close()
                    path.unlink()
                    raise
    finally:
        temp.unlink()


def lookup(plan, get, progress):
    title, url, code = plan.title, plan.link.strip(), doi(plan.link)
    wanted = norm(title)
    expected_authors = set()

    def metadata(endpoint):
        try:
            obj = json.loads(get(endpoint, META))
            return obj if isinstance(obj, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    if url.startswith("https://") and (urlsplit(url).path.lower().endswith(".pdf") or
                                       "/doi/pdf/" in url):
        yield url, "表内 PDF"
    if code:
        progress("正在核对 DOI 与文献题目…")
        record = metadata("https://api.crossref.org/works/" + quote(code, safe="/")).get("message") or {}
        if isinstance(record, dict):
            if record.get("title") and norm(record["title"][0]) != wanted:
                raise InputError("DOI 与题目不一致，已跳过下载。请核对题目和 DOI。")
            expected_authors.update(norm(a.get("family", "")) for a in record.get("author", []) if a.get("family"))
        paper = metadata("https://api.semanticscholar.org/graph/v1/paper/DOI:" +
                         quote(code, safe="/") + "?fields=title,openAccessPdf")
        if norm(paper.get("title") or "") == wanted:
            yield (paper.get("openAccessPdf") or {}).get("url"), "公开全文"

    progress("正在按题目查找公开全文…")
    q = urlencode({"filter": "title.search:" + title, "per_page": 12,
                   "select": "doi,title,locations,authorships,type"})
    works = metadata("https://api.openalex.org/works?" + q).get("results") or []
    exact = [w for w in works if norm(w.get("title") or "") == wanted]
    if not code:
        alternatives = {doi(w.get("doi") or "") for w in exact if w.get("type") != "preprint"} - {""}
        if len(alternatives) > 1:
            raise InputError("发现多篇同名论文，请在题目后空一格补充 DOI。")
    for work in sorted(exact, key=lambda w: (doi(w.get("doi") or "") != code, w.get("type") == "preprint")):
        candidate = doi(work.get("doi") or "")
        pre = work.get("type") == "preprint" or "osf.io/" in candidate
        if code and candidate != code:
            names = [norm(a.get("author", {}).get("display_name") or "") for a in work.get("authorships", [])]
            if not pre or not expected_authors or not all(any(s in n for n in names) for s in expected_authors):
                continue
        for loc in work.get("locations") or []:
            if loc.get("is_oa"):
                yield loc.get("pdf_url"), "预印本" if pre else "公开全文"
    # Use the supplied landing page only if its public metadata matches the paper.
    if url.startswith("https://") and not urlsplit(url).path.lower().endswith(".pdf"):
        try:
            html = get(url, META)
            parser = ArticleMeta()
            parser.feed(html.decode("utf-8", errors="ignore"))
            info = parser.items
            if norm(info.get("citation_title", "")) == wanted and info.get("citation_pdf_url"):
                yield urljoin(url, info["citation_pdf_url"]), "期刊全文"
        except (OSError, ValueError):
            pass
    progress("正在核对同名公开预印本…")
    q = urlencode({"query.title": title, "rows": 12, "select": "title,author,DOI,type"})
    results = (metadata("https://api.crossref.org/works?" + q).get("message") or {}).get("items", [])
    for work in results:
        if norm((work.get("title") or [""])[0]) != wanted:
            continue
        pre_id = re.fullmatch(r"10\.31234/osf.io/([a-z0-9]{5}(?:_v\d+)?)", work.get("DOI", ""), re.I)
        names = {norm(a.get("family", "")) for a in work.get("author", [])}
        if not pre_id or (code and code != work.get("DOI", "").lower()
                          and not (expected_authors and expected_authors == names)):
            continue
        yield f"https://osf.io/preprints/psyarxiv/{pre_id.group(1)}/download", "预印本"


def download(plan, folder, progress=lambda s: None, request=fetch):
    if not plan.can_download:
        return None, "无需下载"
    if not folder:
        raise InputError("请先选择 PDF 保存位置。")
    path = file_path(folder, plan)
    if path.is_symlink():
        raise InputError("同名路径为链接，请更换保存位置。")
    if path.exists():
        if path.is_file() and path.stat().st_size <= LIMIT and is_pdf(path.read_bytes()):
            return path, "已存在"
        raise InputError("已有同名文件，未覆盖。请检查下载目录。")
    started = time.monotonic()
    responses = [0]
    seen = set()

    def bounded(url, limit):
        if time.monotonic() - started > 50:
            raise InputError("检索超时，可稍后重试。")
        result = request(url, limit)
        responses[0] += 1
        return result

    for url, kind in lookup(plan, bounded, progress):
        if not url or not url.startswith("https://") or url in seen:
            continue
        seen.add(url)
        progress("正在下载" + kind + "…")
        try:
            data = bounded(url, LIMIT)
        except (OSError, ValueError):
            continue
        if not is_pdf(data):
            continue
        write_once(path, data)
        return path, kind
    if responses[0] == 0:
        raise InputError("无法连接文献服务，请检查网络后重试。")
    raise InputError("暂未找到可核实的公开 PDF，可打开原文查看。")
