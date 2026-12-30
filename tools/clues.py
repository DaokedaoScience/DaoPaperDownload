# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""找线索和对账。论文说自己有哪些附件、数据和代码；下回来的文件是不是真的、里面是什么；两边一对，就知道还缺哪些。
下回来的文件是别人的东西，不可信：只读里面的字，不打开、不解压到硬盘、不运行；读多少都有上限。"""
import hashlib, os, re, tarfile, zipfile
from common import MB, plain

# ---------- 论文说了什么 ----------
HEAD = re.compile(r"(?im)^[^\w\n]{0,4}(?:\d{1,2}(?:\.\d+)*\.?\s+)?((?:(?:data|code|software|materials?|resources?)(?:\s*(?:,|and|&|/)\s*(?:and\s+)?(?:data|code|software|materials?|resources?)){0,3}\s+(?:availability|accessibility|sharing|access|deposition)|availability\s+(?:of\s+)?(?:supporting\s+)?(?:the\s+)?(?:data|code|materials?)[\w ,&]{0,40}|accession\s+(?:codes?|numbers?)|data\s+(?:deposition|archiving)|deposited\s+data|数据(?:和代码)?可用性(?:声明)?|数据获取|作者?数据声明)(?:\s+statement)?)[ \t]*[.:：—–|\n]")
NEXT = re.compile(r"(?i)\n\s*(?:\d{1,2}\.?\s+)?(references|acknowledge?ments?|author contributions?|contributors|competing (financial )?interests?|conflicts? of interest|declaration of|funding|ethics|supplementa(ry|l) (information|material|data)|supporting information|additional information|publisher['’]s note|online content|reporting summary|received|orcid|methods|abbreviations|appendix|致谢|参考文献|作者贡献|利益冲突)\b")


def statement(text, limit=700):
    """论文里的数据声明、代码声明（Data availability、Code availability……）：原文照抄，太长的截断。"""
    out, H = [], list(HEAD.finditer(text or ""))
    for i, m in enumerate(H):
        s = text[m.end():min(m.end() + 2500, H[i + 1].start() if i + 1 < len(H) else len(text))]
        n = NEXT.search(s)
        s = re.sub(r"\s+", " ", s[:n.start()] if n else s).strip(" .:：")
        if re.match(r"(?i)lead contact\b", s):          # Cell 出版社的大标题「Resource availability」：下面分的小标题才是声明
            continue
        if len(s) >= 25 and not any(s[:60] in x for x in out):
            out.append(re.sub(r"\s+", " ", m.group(1)).strip() + "：" + (s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + "……"))
    return out[:4]


KINDS = (("Table", r"tables?|tbls?"), ("Fig.", r"fig(?:ure)?s?\.?"), ("Movie", r"movies?|videos?"), ("Data", r"data(?:\s?(?:sets?|files?))?"), ("File", r"files?"), ("Note", r"(?:notes?|texts?)"), ("Code", r"codes?|software"), ("Audio", r"audios?"), ("Scheme", r"schemes?"), ("Appendix", r"appendi(?:x|ces)"))
NUM = r"S?\s?\d{1,3}[A-Za-z]?"
ITEM = re.compile(r"(?i)\b(supplementa(?:ry|l)|supporting|suppl?\.|additional|online|extended\s+data)?\s*\b(" + "|".join(r for _, r in KINDS) + r")\s*(" + NUM + r"(?:\s*(?:[–—‐-]|to|through|,?\s*and|,|&)\s*" + NUM + r"(?![\d.]*\d))*)")
AT = {"Table", "Fig.", "Note", "Scheme"}               # 这几类常常合在一个 PDF、Word 里；别的（视频、数据、代码、音频）都是单独的文件


def numbers(s):
    """「S1–S3, S5 and 7a」→ {1, 2, 3, 5, 7}"""
    out, last, to = set(), 0, False
    for t in re.findall(r"[–—‐-]|\bto\b|\bthrough\b|S?\s?\d{1,3}", s, re.I):
        d = re.search(r"\d+", t)
        if not d:
            to = True
            continue
        n = int(d.group())
        out |= set(range(last, n + 1)) if to and 0 < last < n <= last + 60 else {n}
        last, to = n, False
    return {n for n in out if 0 < n < 200}


BACK = re.compile(r"(?<![A-Za-z\d])S\s?(\d{1,3}(?:\s*(?:[–—‐-]|to|,?\s*and|,|&)\s*S\s?\d{1,3})*)\s+(tables?|fig(?:ure)?s?|movies?|videos?|data(?:sets?|\s?files?)?|files?|texts?|notes?|codes?|audios?|appendi(?:x|ces))\b(?!\s?\d)", re.I)      # PLOS 的写法是倒过来的：S1 Table、S2 Fig
SUFFIX = {"sd": "Data", "sm": "Movie", "st": "Table"}      # PNAS 的附件叫 pnas.2012345.sd01.xlsx（数据）、sm01（视频）、st01（表）


def kind_of(word):
    """fig / figs / figures → "Fig."。"""
    w = word.lower().rstrip(".")
    return next(k for k, r in KINDS if re.fullmatch(r, w + "." if w in ("fig", "figs") else w) or re.fullmatch(r, w))


ELSE = re.compile(r"\W{0,3}(?:of|in|from|by) (?:(?:that|their|his|her|its|the (?:original|previous|cited))\b|(?-i:[A-Z])[\w'’-]+ ?(?:et al|and\b|&|[\[(]\d))", re.I)      # 「Supplementary Table 2 of An et al.」：那是别人论文的附件


def core(text):
    """去掉 Nature 系论文最后那张《报告摘要》表格：里面都是重复的话，期刊还装错过别的论文的。正文里没有数据声明的才留着。"""
    m = re.search(r"(?i)nature (portfolio|research) wishes to improve the reproducibility", text)
    k = max(text.rfind("Corresponding author(s)", max(0, m.start() - 900), m.start()), 0) or m.start() if m else 0
    return text[:k] if m and statement(text[:k]) else text


def items(text, loose=False):
    """文字里提到的附件条目：{"Table": {1, 2, 3}, "Movie": {1}}。只认写着 Supplementary 的，或者编号带 S 的（Table S1）。loose：附件的叫法和文件名，不用这么严。"""
    text, out = re.sub(r"[\s_]+", " ", text or ""), {}
    for m in [m for m in BACK.finditer(text) if m.group(2)[0].isupper()]:
        out.setdefault(kind_of(m.group(2)), set()).update(numbers(m.group(1)))
    for m in ITEM.finditer(text):
        lead, word, num = (m.group(1) or "").lower(), m.group(2).lower().rstrip("."), m.group(3)
        if lead.startswith("extended") or not (lead or loose or re.match(r"(?i)S\s?\d", num)) or lead == "online" and not word.startswith("append"):
            continue                                    # Extended Data 就印在正文 PDF 里
        if ELSE.match(text, m.end()) or re.match(r"[^.;]{0,160}\b(?:of|in|from) (?:that|their|the (?:original|previous|cited)) (?:paper|study|work|publication|article)\b", text[m.end():m.end() + 240]):
            continue
        k = kind_of(word)
        if word not in ("tables", "figs", "figures", "movies", "videos", "files", "notes", "texts", "schemes", "codes", "audios", "appendices") and not word.startswith("data"):
            num = re.split(r"(?i)\s*(?:,|&|\band\b)(?!\s*S)", num)[0]      # 「Supplementary Table 1 and 14 patients」：单数的，后面跟的不是编号
        if k == "File" and lead not in ("additional", "supplementary", "supplemental") and not loose:
            continue
        out.setdefault(k, set()).update(numbers(num))
    return out


PART = re.compile(r"(?i)(?<![a-z])(extended[ _-]*data[ _-]*|ext\.?[ _-]*data[ _-]*|ED[ _.-]*|supp?l?(?:ementa(?:ry|l))?[ _.-]*|S)?(fig(?:ure)?s?|tab(?:le)?s?)[ _.-]*(S|ED)?[ _.-]*(\d{1,2})(?!\d)")


def parts(names):
    """叫法、工作表名、压缩包里的文件名上写着的图号和表号（Source Data Fig. 1、Fig2b.csv、ED_Fig3）→ 「正文图 1–5、扩展数据图 1–3」。"""
    out = {}
    for m in PART.finditer(re.sub(r"(?i)source[ _-]*data", " ", "\n".join(names))):
        a = (m.group(1) or m.group(3) or "").lower()
        k = ("扩展数据" if a.startswith("e") else "附" if a else "正文") + ("图" if m.group(2)[0] in "fF" else "表")
        out.setdefault(k, set()).add(int(m.group(4)))
    return "、".join(f"{k} {spans(out[k])}" for k in ("正文图", "正文表", "扩展数据图", "扩展数据表", "附图", "附表") if k in out)


def headings(text, kinds, bare):
    """写在行首的图题、表题：{"Table": {1, 2}}。bare：不带 S、不写 Supplementary 的也认（附件里常常就写 Table 1）。一句话里提到它、碰巧排在行首的不算。"""
    r, out = "|".join(r for k, r in KINDS if k in kinds), {}
    for m in re.finditer(r"(?im)^\W{0,3}((?:supplementa(?:ry|l)|supporting|suppl\.?|additional|appendix)\W{0,2})?(" + r + r")\W{0,2}(S\s?)?(\d{1,3})(?:[A-Za-z]?\s*[.:|–—-]\s*\S|[ \t]+(?-i:[A-Z(])|[ \t]*$)", text or ""):
        k = kind_of(m.group(2))
        if not (bare or m.group(1) or m.group(3)) or k not in ("Movie", "Data", "Code") and re.search(r"(?i)[a-z]s\.?$", m.group(2)):      # 「Figures 2, 5 and …」不是图题
            continue
        e = text.rfind("\n", 0, max(0, m.start()))
        if not re.search(r"(?i)(\b(in|see|and|of|from|to|with|by|the|our|also|as|or|on|for|at|are|is|that)|[,(;–-])\s*$", text[max(0, text.rfind("\n", 0, max(0, e)) + 1):max(0, e)] if e >= 0 else ""):
            out.setdefault(k, set()).add(int(m.group(4)))
    return out


def captions(text):
    """附件的 PDF、Word、Excel 里真的印着哪些图和表。"""
    return headings(text, AT, True)


# ---------- 下回来的是什么 ----------
MAGIC = {".pdf": (b"%PDF",), ".xlsx": (b"PK", b"\xd0\xcf"), ".docx": (b"PK", b"\xd0\xcf"), ".pptx": (b"PK", b"\xd0\xcf"), ".xlsm": (b"PK",), ".zip": (b"PK",), ".gz": (b"\x1f\x8b",), ".tgz": (b"\x1f\x8b",), ".bz2": (b"BZh",), ".xz": (b"\xfd7zXZ",), ".rar": (b"Rar!",), ".7z": (b"7z\xbc\xaf",),
         ".png": (b"\x89PNG",), ".jpg": (b"\xff\xd8",), ".jpeg": (b"\xff\xd8",), ".gif": (b"GIF8",), ".h5": (b"\x89HDF",), ".hdf5": (b"\x89HDF",), ".xls": (b"\xd0\xcf", b"PK", b"\x09\x08", b"\x09\x04", b"\x09\x00"), ".doc": (b"\xd0\xcf", b"PK", b"{\\rtf", b"\xdb\xa5"), ".ppt": (b"\xd0\xcf", b"PK")}
LFS = b"version https://git-lfs.github.com/spec/"


def fake(path):
    """下回来的是不是真文件。有的网站文件没了、要登录，照样回一个「下载成功」，存下来的其实是网页或者报错。真的返回空，假的返回原因。"""
    ext = os.path.splitext(path)[1].lower()
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            b = f.read(2048)
    except OSError:
        return ""
    if not size:
        return "空文件"
    low = b.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if b.startswith(LFS):
        return "只是 Git LFS 的占位文件，里面没有数据"
    if ext not in (".html", ".htm", ".xhtml", ".mhtml", ".xml", ".svg", ".nxml") and low.startswith((b"<!doctype html", b"<html")) and not (ext in (".xls", ".doc") and b"<table" in low or b"urn:schemas-microsoft-com" in low):
        return "内容是网页，不是文件"
    if size < 3000 and re.match(rb'\{\s*"(error|message|status|errors)"', low) and ext not in (".json",) or low.startswith(b"<?xml") and b"<error>" in low[:200]:
        return "内容是网站的报错"
    if ext in MAGIC and not (b.startswith(MAGIC[ext]) or ext == ".pdf" and b"%PDF" in b[:1100]):
        if ext in (".xls", ".doc", ".ppt") and b"\x00" not in b:
            return ""                                   # 用 .xls 存的文字表格：不规范，但是真的
        return "文件头对不上，不是 " + ext[1:]
    if ext in (".xlsx", ".docx", ".pptx", ".xlsm", ".zip") and b.startswith(b"PK") and not zipfile.is_zipfile(path):
        return "压缩包不完整"
    return ""


def _part(z, name, cap):
    """压缩包里的一个文件，最多读 cap 字节。"""
    with z.open(name) as f:
        return f.read(cap)


def inside(path, cap=3 * MB):
    """文件里面是什么：(一句话, 里面的文字)。只读，不解压到硬盘；读不了的返回空。"""
    ext, low = os.path.splitext(path)[1].lower(), path.lower()
    try:
        if ext in (".xlsx", ".xlsm"):
            with zipfile.ZipFile(path) as z:
                N = set(z.namelist())
                S = [plain(x) for x in re.findall(r'<sheet\b[^>]*?\bname="([^"]*)"', _part(z, "xl/workbook.xml", MB).decode("utf-8", "replace"))] if "xl/workbook.xml" in N else []
                t = re.sub(r"<[^>]+>", "", _part(z, "xl/sharedStrings.xml", cap).decode("utf-8", "replace").replace("</si>", "\n")) if "xl/sharedStrings.xml" in N else ""      # 一个格子一行
            named = [s for s in S if not re.fullmatch(r"(?i)(sheet|工作表)\s*\d*", s)]
            return (f"工作表：{listing(named, 10)}" if named else ""), "\n".join(S) + "\n" + t
        if ext == ".docx":
            with zipfile.ZipFile(path) as z:
                t = _part(z, "word/document.xml", 4 * cap).decode("utf-8", "replace")
            return "", re.sub(r"<[^>]+>", "", re.sub(r"</w:p>|<w:br/>|</w:tc>", "\n", t))
        if ext == ".zip" or low.endswith((".tar.gz", ".tgz", ".tar")):
            if ext == ".zip":
                with zipfile.ZipFile(path) as z:
                    L = [i.filename for i in z.infolist() if not i.is_dir() and not re.search(r"(^|/)(__MACOSX|\.DS_Store|\.git)", i.filename)]
                    R = sorted((n for n in L if re.search(r"(?i)(^|/)readme[^/]*$|data.?availability[^/]*$", n)), key=lambda n: n.count("/"))[:3]
                    t = "\n".join(_part(z, n, MB // 4).decode("utf-8", "replace") for n in R)
            else:
                L, t = [], ""
                with tarfile.open(path) as z:
                    for i in z:
                        L += [i.name] * i.isfile()
                        if i.offset > 500 * MB:         # 解开以后特别大的：看前面一段就够了
                            break
                        if i.isfile() and len(t) < MB // 2 and re.search(r"(?i)(^|/)readme[^/]*$", i.name):
                            t += "\n" + z.extractfile(i).read(MB // 4).decode("utf-8", "replace")
                        if len(L) > 5000:
                            break
            top = {n.split("/")[0] for n in L}
            S = [n.split("/", 1)[1] if len(top) == 1 and "/" in n else n for n in L]
            return f"压缩包，里面有 {len(L)} 个文件：{listing(S, 8)}", "\n".join(L) + "\n" + t
        if ext == ".pdf":
            from pdfcheck import read
            P = read(path)[0] or []
            return f"{len(P)} 页" if P else "", "\n".join(P[:400])
        if ext in (".txt", ".md", ".csv", ".tsv", ".rtf", ".json", ".xml", ".html", ".htm", ".r", ".py", ".ipynb", ".m", ".do") or re.search(r"(?i)readme", os.path.basename(path)):
            with open(path, "rb") as f:
                t = f.read(MB // 4).decode("utf-8", "replace")
            return columns(t) if ext in (".txt", ".csv", ".tsv") else "", t
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, tarfile.TarError, RuntimeError, NotImplementedError, EOFError):
        pass
    return "", ""


def columns(t):
    """纯文字的表格：各列叫什么。第一行不像表头的返回空。"""
    R = [x for x in t[:20000].lstrip("\ufeff").splitlines()[:5] if x.strip()]
    s = max("\t,;", key=R[0].count) if len(R) > 1 else ""
    H = [x.strip(" \"'") for x in R[0].split(s)] if s else []
    named = [x for x in H if x and not re.fullmatch(r"[-+\d.,eE%/: ]+", x)]
    even = s and (abs(R[0].count(s) - R[1].count(s)) <= 1 if s == "\t" else len({x.count(s) for x in R}) == 1 and (len(H) > 2 or s + " " not in R[0]))      # 一句话里碰巧有逗号的，不算表格
    return f"表格，各列是：{listing(named, 8)}" if even and len(H) > 1 and len(named) * 2 > len(H) and max(map(len, H)) <= 60 else ""


def listing(L, n):
    """最多列 n 个，每个不超过 40 个字，后面写还有几个。"""
    return "、".join(x if len(x) <= 40 else "…" + x[-38:] for x in L[:n]) + (f"……等 {len(L)} 个" if len(L) > n else "")


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(MB), b""):
            h.update(b)
    return h.hexdigest()


def lfs(path):
    """代码压缩包里有哪些文件只是 Git LFS 的占位：[(路径, 真正的大小)]。"""
    out = []
    try:
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                if 90 < i.file_size < 200 and len(out) < 500:
                    b = _part(z, i, 200)
                    m = re.search(rb"size (\d+)", b)
                    if b.startswith(LFS) and m:
                        out.append((i.filename.split("/", 1)[-1], int(m.group(1))))
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        pass
    return out


def embedded(path, folder, one):
    """PDF 里夹带的附件（右侧小回形针那种）：存到 folder 里。可执行的文件不存。返回 [(名字, 大小)]。"""
    import pymupdf
    from common import safe_name
    from pdfcheck import LOCK
    got = []
    with LOCK:
        try:
            with pymupdf.open(path) as d:
                L = [(n, lambda n=n: d.embfile_get(n)) for n in d.embfile_names()[:50]]
                for pg in d:
                    L += [(a.file_info.get("filename") or "附件", lambda a=a: a.get_file()) for a in pg.annots(types=[pymupdf.PDF_ANNOT_FILE_ATTACHMENT]) or []]
                for n, get in L[:50]:
                    a, b = os.path.splitext(os.path.basename(n.replace("\\", "/")))
                    if re.fullmatch(r"(?i)\.(exe|dll|bat|cmd|com|scr|vbs?|js|jse|wsf|ps1|msi|lnk|jar|hta|reg|cpl|sh)", b):
                        continue
                    v = get()
                    if v and len(v) <= one:
                        os.makedirs(folder, exist_ok=True)
                        f = os.path.join(folder, safe_name(a, 80) + b[:8])
                        with open(f, "wb") as h:
                            h.write(v)
                        got.append((os.path.basename(f), len(v)))
        except Exception:                               # PDF 本身有毛病：正文照用，夹带的附件不要了
            pass
    return got


def links(path):
    """PDF 里能点的链接。正文里换行断开的网址，从这里能拿到完整的。"""
    import pymupdf
    from pdfcheck import LOCK
    with LOCK:
        try:
            with pymupdf.open(path) as d:
                return list(dict.fromkeys(l["uri"] for pg in d for l in pg.get_links() if str(l.get("uri") or "").startswith("http")))[:3000]
        except Exception:
            return []


# ---------- 对账 ----------
def spans(N):
    """{1, 2, 3, 5} → 「1–3、5」"""
    out, L = [], sorted(N)
    while L:
        k = 1
        while k < len(L) and L[k] == L[0] + k:
            k += 1
        out.append(str(L[0]) if k == 1 else f"{L[0]}–{L[k - 1]}" if k > 2 else f"{L[0]}、{L[1]}")
        L = L[k:]
    return "、".join(out)


HERE = "正文 PDF 的后面"                                 # 附图、附表没有单独的文件，就印在正文后面
REFS = re.compile(r"(?im)^\W*(?:\d+\W+)?(?:references(?: and notes| cited)?|bibliography|literature cited|参考文献)\W*$")


def printed(text):
    """作者手稿、预印本常把附图、附表印在参考文献后面：看那里有没有它的图题、表题。"""
    m = list(REFS.finditer(text or ""))
    return headings(text[m[-1].start():], ("Table", "Fig."), False) if m else {}


PLURAL = re.compile(r"(?i)(figs|figures|tables|movies|videos|datasets)(?![a-z])(?![\W_]*S?\s?\d)")      # 「Supplementary Tables.xlsx」：没写几号，就是全部
FILM, SHEET = r"(?i)\.(mp4|mov|avi|mpe?g|wmv|m4v|mkv|webm|gif)$", r"(?i)\.(xlsx?|xlsm|csv|tsv|ods)$"


def tally(text, files, guess=None):
    """论文提到的附件条目，和下回来的文件对一下。files：[(文件名, 叫法, 里面的一句话, 里面的文字)]。
    返回 [(条目, 编号, 在哪个文件里)]；就印在正文后面的，第三项是 HERE；没找到的是空。guess：放按先后顺序推断出来的文件名。"""
    want, here, out = items(text), printed(text), []
    have, head, weak, wide, free = [], [], [], [], []
    for name, label, note, body in files:
        # 审稿意见、清单、「附加文件说明」里也会提到「附图 2」，图不在那里面；Source Data 是作图用的数字，也不是附图
        aside = re.search(r"(?i)peer.?review|review.?history|reporting.?summary|check.?list|reviewer|source.?data|description of", name + " " + label)
        L, body = items(" ".join((label, name, note)), loose=True), "" if aside else body
        L = {k: v for k, v in L.items() if k == "File" or not aside}
        m = re.search(r"(?i)\b(sd|sm|st)(\d\d)\.\w+$", name)
        if m:
            L.setdefault(SUFFIX[m.group(1).lower()], set()).add(int(m.group(2)))
        m = re.search(r"MOESM(\d+)_ESM|(?:^|[^a-z])s(\d{3})\.", name, re.I)
        if m and "File" not in L:                       # BMC、PLOS：Additional file 3 就是 MOESM3、s003
            L["File"] = {int(m.group(1) or m.group(2))}
        W = captions(body)
        for k, v in items(body if re.search(r"(?i)\.(zip|t?gz|tar|xlsx?|xlsm)$", name) else "", loose=True).items():      # 压缩包里的文件名、表格的工作表名
            W.setdefault(k, set()).update(v)
        have.append((name, L))
        head.append((name, headings(body[:500], [k for k, _ in KINDS], False)))      # 打开第一行就写着「Data S1: …」
        weak.append((name, W))
        wide.append((name, {kind_of(x): want.get(kind_of(x), set()) for x in PLURAL.findall(name + " " + label)}))
        free += [name] * (not aside and not set(L) - {"File"})
    for k, _ in KINDS:
        left = set(want.get(k, ()))
        for X in (have, head, weak, wide):              # 名字上写着的先认，再看里面印着什么：说明里提到「见附数据 1」的，不等于它就是附数据 1
            for name, L in sorted(X, key=lambda x: -len(left & x[1].get(k, set()))):
                hit = left & L.get(k, set())
                if hit:
                    same = next((i for i, o in enumerate(out) if o[0] == k and o[2] == name), None)
                    if same is None:
                        out.append((k, hit, name))
                    else:
                        out[same] = (k, out[same][1] | hit, name)
                    left -= hit
        hit = left & here.get(k, set())
        out += [(k, hit, HERE)] * bool(hit) + [(k, left - hit, "")] * bool(left - hit)
    # 爱思唯尔的附件只叫 mmc2.xlsx、mmc3.xlsx，看不出是哪一个：没认出来的表格、视频，个数正好和缺的一样多，就按先后顺序对上，并注明是推断的
    free = sorted((x for x in free if x not in {o[2] for o in out}), key=lambda x: [int(y) if y.isdigit() else y.lower() for y in re.split(r"(\d+)", x)])
    for ext, K in ((FILM, ("Movie",)), (SHEET, ("Table", "Data")), (SHEET, ("Table",)), (SHEET, ("Data",))):
        F, L = [x for x in free if re.search(ext, x)], [(k, i) for k in K for o in out if o[0] == k and not o[2] for i in sorted(o[1])]
        if F and len(F) == len(L) and all(max(want[k]) == len(want[k]) for k in {k for k, _ in L}):
            out = [o for o in out if o[0] not in K or o[2]] + [(k, {i}, x) for (k, i), x in zip(L, F)]
            free = [x for x in free if x not in F]
            if guess is not None:
                guess.update(F)
    return out
