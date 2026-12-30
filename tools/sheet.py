# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""读清单：从 Word、Excel、PDF、文献软件导出的文件、纯文字里，拆出一条条文献。只读文件，不联网，不花 token。
认出每一条是哪篇论文，是 cite.py 的事。"""
import csv, html, io, json, os, re, zipfile
from xml.etree import ElementTree as ET
from common import plain

HEAD = re.compile(r"(?i)^\W*(?:\d+\.?\s*)?(references?(\s+(and\s+notes|cited|list))?|notes\s+and\s+references|literature(\s+cited)?|bibliography|works\s+cited|reference\s+list|参\s*考\s*文\s*献|主要参考文献|引用文献|文献列表)\s*[:：]?\s*$")
TAIL = re.compile(r"(?i)^\W*(?:\d+\.?\s*)?(acknowledge?ments?|appendix|appendices|supplementa\w+(\s+\w+){0,2}|supporting\s+information|author\s+contributions?|figure\s+legends?|figures?|tables?|extended\s+data.*|additional\s+information|competing\s+interests?|conflicts?\s+of\s+interest|funding|data\s+availability.*|(star\W*|online\s+|materials?\s+and\s+)?methods|key\s+resources?\s+table|publisher.s\s+note.*|about\s+the\s+authors?|(author\s+)?biograph(y|ies)|致\s*谢|附\s*录.*|作者简介|攻读.*期间.*|图表?说明)\s*[:：]?\s*$")
YEAR = re.compile(r"(?<!\d)(1[89]\d\d|20[0-3]\d)(?!\d)")
DOI = re.compile(r"(?i)10\.\d{4,9}/(?:\(sici\)[^\s\"]+|[^\s\"<>{}|\\^\u3000-\u303f\uff00-\uffef\u4e00-\u9fff]+)")
MARK = r"[\[［【]\s*[A-Z]{1,2}(?:\s*/\s*[A-Z]{1,3})?\s*[\]］】]"      # 国标的文献类型：[J] 期刊、[M] 书、[EB/OL] 网页……
SOFT = "\u00ad"                                         # PDF 里一个词断在两行：接上，中间留一个看不见的记号
STOP = "\x01"                                           # PDF 里碰到下一个大标题：前一条到这里为止（不能用空白字符，拼接时会丢）
BIG = 60 * 1024 * 1024
COLUMNS = {"doi": r"doi|doi号|数字对象.*|di", "title": r"(article |paper |document |publication |study )?title|题目|标题|题名|篇名|论文(题目|题名|标题|名称|名)|文献(题目|题名|标题|名称|名)|文章(题目|标题|名称)|ti|name", "pmid": r"pmid|pubmed ?id|pubmed", "ref": r"references?|citation|full (reference|citation)|参考文献|文献|引文|引用",
           "authors": r"authors?|author names?|作者|第一作者|first author|au|作者姓名", "year": r"(publication |pub ?)?year|年份|发表年份|出版年|年|py|date|发表时间|时间", "journal": r"journal|source( title)?|期刊|期刊名|期刊名称|刊名|来源|publication( title)?|so|发表期刊", "url": r"url|link|链接|网址|地址"}


class Bad(Exception):
    """文件读不了：文字是说给用户听的。"""


def dois(s):
    """一段文字里的全部 DOI（小写，去掉网址尾巴和标点）。"""
    out = []
    for m in DOI.finditer(html.unescape(re.sub(r"(?i)%2f", "/", s or ""))):
        d = re.sub(r"[?#&].*$", "", m.group(0)) if "sici" not in m.group(0).lower() else m.group(0)
        while True:
            e = re.sub(r"(?i)(/(full(text)?|abstract|pdf(direct|ft)?|epdf|html|meta|figures?|references|suppl(ementary)?[\w\-]*|download)|\.(pdf|html?|full(\.pdf|\.html|text|-text)?|abstract|short|long|article-info)|[.,;:'’”*_]+)$", "", d)
            for a, b in ("()", "[]"):
                if e.endswith(b) and e.count(a) < e.count(b):
                    e = e[:-1]
            if e == d:
                break
            d = e
        d = re.sub(r"(?i)^(10\.(?:1101|64898|21203|20944|26434)/\S*?[\d.]{6,})v\d+$", r"\1", d) if not d.lower().startswith("10.21203/") else d
        if len(d.split("/", 1)[-1]) > 1 and d.lower() not in out:
            out.append(d.lower())
    return out


# ---------- 各种文件 ----------
def tag(e):
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def part(z, name):
    try:
        if z.getinfo(name).file_size > BIG:
            raise Bad("文件太大，读不了。请只留下参考文献那一部分，另存一份再试。")
        return ET.fromstring(z.read(name))
    except KeyError:
        return None
    except ET.ParseError:
        return None


def targets(z, name):
    """这一份里的超链接：{编号: 网址}。"""
    d, f = name.rsplit("/", 1)
    r = part(z, f"{d}/_rels/{f}.rels")
    return {x.get("Id"): x.get("Target") or "" for x in r} if r is not None else {}


def word(path):
    """Word 文件的每一段文字：(正文和表格里的, 脚注和尾注里的)。藏在链接后面的 DOI 接在那一段的末尾。"""
    body, notes = [], []
    with opened(path) as z:
        for name in ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml"):
            root = part(z, name)
            if root is None:
                continue
            links, out = targets(z, name), body if name.endswith("document.xml") else notes

            def walk(e, S, U):
                for x in e:
                    t = tag(x)
                    if t in ("Fallback", "moveFrom", "del", "instrText", "p"):      # 重复的一份、已经删掉的字、域代码；套在里面的另一段单独算
                        continue
                    if t == "t":
                        S.append(x.text or "")
                    elif t in ("tab", "ptab"):
                        S.append(" ")
                    elif t in ("br", "cr"):
                        S.append("\n")
                    elif t == "noBreakHyphen":
                        S.append("-")
                    else:
                        if t == "hyperlink":
                            U += [v for k, v in x.attrib.items() if k.endswith("}id")]
                        walk(x, S, U)
            up = {c: e for e in root.iter() for c in e}
            for p in root.iter():
                if tag(p) != "p":
                    continue
                q = p
                while q is not None and tag(q) not in ("Fallback", "moveFrom", "del"):
                    q = up.get(q)
                if q is not None:
                    continue
                S, U = [], []
                walk(p, S, U)
                s = "".join(S)
                more = [d for u in U for d in dois(links.get(u, "")) if d not in dois(s)]
                L = [x.strip() for x in s.split("\n") if x.strip()]
                if L:
                    L[-1] += "".join(" doi:" + d for d in more)
                out += L
    return body, notes


def opened(path):
    try:
        return zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        raise Bad("这个文件打不开：可能损坏了、加了密码，或者正被别的程序占着。请另存一份再试。") from None


def excel(path):
    """Excel 的每一张表：[[一行里的各格]]。"""
    T = []
    with opened(path) as z:
        r = part(z, "xl/sharedStrings.xml")
        text = lambda e: "".join(x.text or "" for x in e.iter() if tag(x) == "t") if e is not None else ""
        S = [text(si) for si in r] if r is not None else []
        for name in sorted((n for n in z.namelist() if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)), key=lambda n: [int(x) for x in re.findall(r"\d+", n)]):
            root = part(z, name)
            if root is None:
                continue
            links = targets(z, name)
            L = {h.get("ref", "").split(":")[0]: next((links.get(v, "") for k, v in h.attrib.items() if k.endswith("}id")), "") for h in root.iter() if tag(h) == "hyperlink"}
            rows = []
            for row in (e for e in root.iter() if tag(e) == "row"):
                R = []
                for c in (e for e in row if tag(e) == "c"):
                    ref = c.get("r") or ""
                    k = 0
                    for ch in re.sub(r"\d", "", ref):
                        k = k * 26 + ord(ch) - 64
                    v = next((e.text or "" for e in c if tag(e) == "v"), "")
                    v = (S[int(v)] if v.isdigit() and int(v) < len(S) else "") if c.get("t") == "s" else text(next((e for e in c if tag(e) == "is"), None)) if c.get("t") == "inlineStr" else v
                    u = L.get(ref, "")
                    v = plain(v) + (f" doi:{dois(u)[0]}" if u and dois(u) and not dois(v) else "")
                    R += [""] * (k - 1 - len(R)) if k else []
                    R.append(v)
                if any(R):
                    rows.append(R)
            T.append(rows)
    return T


def decode(b):
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", "replace")
    for c in ("utf-8-sig", "gb18030"):
        try:
            return b.decode(c)
        except UnicodeDecodeError:
            pass
    return b.decode("utf-8", "replace")


# ---------- 表格 ----------
def heads(rows):
    """表头在哪一行、哪一栏是什么：({栏: 第几格}, 行号)。没有表头返回 ({}, -1)。"""
    C, top = {}, -1
    for i, r in enumerate(rows[:15]):
        H = {}
        for k, c in enumerate(r):
            n = re.sub(r"\s+", " ", re.sub(r"[（(].*?[)）]|[*:：_]", " ", c)).strip().lower()
            f = next((f for f, rx in COLUMNS.items() if f not in H and re.fullmatch(rx, n)), None)
            if f:
                H[f] = k
        if any(f in H for f in ("doi", "title", "ref", "pmid")) and len(H) > len(C) and not any(dois(c) for c in r):
            C, top = H, i
    return C, top


def table(rows, strict=False):
    """一张表 → 文献。认得出表头（DOI、题目、作者……）就按栏取；认不出，就每一行取 DOI 或者最长的那一格。strict：没有表头的，只要像文献的行。返回 (文献, 没用上的行)。"""
    (C, top), out, lost = heads(rows), [], []
    for i, r in enumerate(rows):
        g = lambda f: r[C[f]].strip() if f in C and C[f] < len(r) else ""
        if i <= top:
            continue
        if C:
            y = YEAR.search(g("year"))
            it = dict(title=g("title"), doi=(dois(g("doi")) or dois(g("url")) or dois(g("ref")) or [""])[0], authors=people(g("authors")), year=int(y.group()) if y else 0, journal=g("journal"), pmid=(re.search(r"(?<!\d)\d{6,8}(?!\d)", g("pmid")) or [""])[0], raw=g("ref"), url=g("url"))
            if not (it["title"] or it["doi"] or it["pmid"] or it["raw"] or it["url"]):
                it = None
        else:
            s = max(r, key=lambda c: (bool(dois(c)), len(c)), default="")
            it = dict(raw=". ".join(c.strip(" .") for c in r if c.strip(" .")) if dois(s) or YEAR.search(" ".join(r)) else s) if dois(" ".join(r)) or len(re.findall(r"[A-Za-z]{2,}|[\u4e00-\u9fff]", s)) >= 4 and (not strict or like(" ".join(r))) else None
        out.append(it) if it else lost.append(" ".join(c for c in r if c))
    return out, lost


def people(s):
    """一格里的几位作者。"""
    s = re.sub(r"(?i)\bet\s*al\b\.?|等\W*$", "", s or "").strip()
    if not s:
        return []
    L = re.split(r"\s*[;；|、\n]\s*|\s+(?:and|&)\s+", s)
    if len(L) == 1 and (s.count(",") > 1 and not re.match(r"[^,]+,\s*(?:[A-Z]\.?[\s\-]?)+(?:,|$)", s) or re.match(r"[^\s,]+ [A-Z]{1,3},", s)):      # A Smith, B Jones, C Lee；Smith A, Jones B
        L = s.split(",")
    return [x.strip(" ,.") for x in L if x.strip(" ,.")]


# ---------- 文献软件导出的文件 ----------
def record(F):
    """一条题录 {标签: [内容]} → 一条文献。标签的写法几家软件不一样，意思一样的放在一起。"""
    g = lambda *K: next((v.strip() for k in K for v in F.get(k, []) if v.strip()), "")
    allof = lambda *K: next(([v.strip() for v in F[k] if v.strip()] for k in K if F.get(k)), [])
    A = allof("FAU", "AU", "A1", "%A", "author")
    y = YEAR.search(g("PY", "YR", "Y1", "DP", "DA", "%D", "%8", "year", "date"))
    ids = " ".join(v for k in ("DO", "DI", "%R", "doi", "AID", "LID", "UR", "L1", "L2", "L3", "M3", "N1", "%U", "url", "%M") for v in F.get(k, []))
    kind = g("TY", "PT", "RT", "%0", "type").lower()
    ax = re.search(r"(?i)arxiv", g("archiveprefix", "eprinttype", "JO", "journal", "T2")) and re.search(r"\d{4}\.\d{4,5}|[a-z\-]+/\d{7}", g("eprint", "JO", "journal", "T2", "volume"))
    return dict(title=plain(g("TI", "T1", "%T", "title", "CT")), doi=(dois(ids) or [""])[0], authors=[re.sub(r"\s+", " ", a) for x in A for a in re.split(r"\s+and\s+|\s*[;；]\s*", x) if a.strip()], year=int(y.group()) if y else 0, journal=plain(g("JT", "JF", "JO", "T2", "SO", "%J", "journal", "journaltitle", "booktitle", "JA", "TA", "%B")),
                pmid=(re.search(r"\d{5,8}", g("PMID", "pmid")) or [""])[0], arxiv=ax.group() if ax else "", volume=g("VL", "VI", "VO", "%V", "volume"), page=(re.search(r"\w+", g("SP", "BP", "PG", "%P", "pages", "AR")) or [""])[0], url=g("UR", "%U", "url"), kind="book" if re.search(r"^(book|edbook|b$|ebook)", kind) and "chap" not in kind and "section" not in kind else "")


def tagged(text):
    """RIS、PubMed、EndNote、RefWorks、Web of Science 导出的纯文字题录。不是这几种就返回 None。"""
    for start, line, more in ((r"(?m)^TY  - ?", r"([A-Z][A-Z0-9])  ?- ?(.*)", None), (r"(?m)^PMID- ?", r"([A-Z]{2,4}) *- (.*)", r"\s{4,}(\S.*)"), (r"(?m)^%0 ", r"(%\S)\s(.*)", None), (r"(?m)^RT ", r"([A-Z][A-Z0-9]) (.*)", None), (r"(?m)^PT [A-Z]\b", r"([A-Z][A-Z0-9]) (.*)", r"\s{2,}(\S.*)")):
        at = [m.start() for m in re.finditer(start, text)]
        if not at:
            continue
        out = []
        for a, b in zip(at, at[1:] + [len(text)]):
            F, k = {}, ""
            for s in text[a:b].splitlines():
                m, n = re.fullmatch(line, s.rstrip()), more and re.fullmatch(more, s.rstrip())
                if m:
                    k = m[1]
                    F.setdefault(k, []).append(m[2])
                elif n and k in ("AU", "AF", "FAU"):    # Web of Science 的作者一行一个
                    F[k].append(n[1])
                elif k and s.strip() and k != "ER":
                    F[k][-1] += " " + s.strip()
            out.append(record(F))
        return out
    return None


ACCENT = re.compile(r"\\[`'\"^~=.uvHtcdbkr]\s*\{?\s*\\?([A-Za-z])\s*\}?")


def bibtex(text):
    """BibTeX：@article{键, title = {…}, …}。大括号可以一层套一层。"""
    out = []
    for m in re.finditer(r"@\s*(\w+)\s*[{(]\s*([^,\s{}]*)\s*,", text):
        if m[1].lower() in ("comment", "string", "preamble"):
            continue
        i, F = m.end(), {"type": [m[1]]}
        while True:
            k = re.compile(r"[\s,]*([\w\-]+)\s*=\s*").match(text, i)
            if not k:
                break
            i, v = k.end(), ""
            while i < len(text):
                c = text[i]
                if c in "{\"":
                    deep, j = 1, i + 1
                    while j < len(text) and deep:
                        c2 = text[j]
                        deep += (c2 == "{") - (c2 == "}") if c == "{" else -1 if c2 == '"' and text[j - 1] != "\\" and text[i + 1:j].count("{") == text[i + 1:j].count("}") else 0
                        j += 1
                    v += text[i + 1:j - 1]
                    i = j
                else:
                    w = re.compile(r"[^\s,#{}\"]+").match(text, i)
                    if not w:
                        break
                    v += w[0]
                    i = w.end()
                n = re.compile(r"\s*#\s*").match(text, i)
                if not n:
                    break
                i = n.end()
            v = re.sub(r"\\(?:text\w*|emph|url|mathrm|mathbf|em|it|bf|rm)\b\s*", "", ACCENT.sub(r"\1", v))
            F.setdefault(k[1].lower(), []).append(re.sub(r"\s+", " ", re.sub(r"\\([&%$#_])", r"\1", v).replace("{", "").replace("}", "").replace("$", "").replace("~", " ").replace("---", "-").replace("--", "-")).strip())
        out.append(record(F))
    return out


def endnote(text):
    """EndNote 导出的 XML。"""
    out = []
    for r in re.findall(r"(?s)<record>.*?</record>", text):
        g = lambda k: [plain(x) for x in re.findall(rf"(?s)<{k}\b[^>]*>(.*?)</{k}>", r)]
        out.append(record({"TI": g("title"), "AU": g("author"), "PY": g("year"), "JO": g("full-title") or g("secondary-title"), "DO": g("electronic-resource-num"), "UR": g("url"), "VL": g("volume"), "SP": g("pages"), "TY": re.findall(r'<ref-type name="([^"]*)"', r)}))
    return out


def csl(L):
    """Zotero 等导出的 JSON。"""
    out = []
    for x in L if isinstance(L, list) else next((v for k in ("items", "references", "records", "papers", "works") for v in [L.get(k)] if isinstance(v, list)), []) if isinstance(L, dict) else []:
        if isinstance(x, str):
            out.append(dict(raw=x))
        elif isinstance(x, dict):
            low = {k.lower(): v for k, v in x.items()}
            s = lambda *K: next((str(v[0] if isinstance(v, list) and v and not isinstance(v[0], (dict, list)) else v) for k in K for v in [low.get(k)] if v and not isinstance(v, dict)), "")
            A = low.get("author") or low.get("authors") or low.get("creators") or []
            y = YEAR.search(str(low.get("issued") or low.get("year") or low.get("date") or low.get("publication_year") or ""))
            out.append(dict(title=plain(s("title", "display_name")), doi=(dois(s("doi")) or dois(s("url")) or [""])[0], authors=[a if isinstance(a, str) else " ".join(str(a.get(k) or "") for k in ("given", "firstName", "family", "lastName", "name", "literal")).strip() for a in A][:50] if isinstance(A, list) else people(str(A)), year=int(y.group()) if y else 0,
                            journal=plain(s("container-title", "publicationtitle", "journal")), pmid=(re.search(r"\d{5,8}", s("pmid")) or [""])[0], volume=s("volume"), page=(re.search(r"\w+", s("page", "pages")) or [""])[0], url=s("url"), kind="book" if s("type") == "book" else ""))
    return out


# ---------- 一大段文字 ----------
NUMS = (r"[\[［【(（]\s*(\d{1,4})\s*[\]］】)）]\s*[.:：]?\s*", r"(\d{1,4})\s*[.．、)）:：]\s*(?=\S)(?!\d)", r"(\d{1,4})\s+(?=[A-Z\u00c0-\u017f\u4e00-\u9fff“\"‘'])")


def chain(M):
    """[(位置, 号码)] 里最长的一串连号（中间漏认一两个也行）：返回它们的下标。"""
    best = []
    for s in range(len(M)):
        if best and M[s][1] != 1 and s > 40:
            break
        L = [s]
        for j in range(s + 1, len(M)):
            if 1 <= M[j][1] - M[L[-1]][1] <= (1 if len(L) < 3 else 3):
                L.append(j)
        if len(L) > len(best):
            best = L
    return best


def numbered(lines):
    """带编号的文献：按连着的号码切开。返回 [(号码, 文字)]；没有编号返回空。"""
    best = []
    for rx in NUMS:
        r = re.compile(r"\s*" + rx)
        M = [(i, int(m[1]), m.end()) for i, s in enumerate(lines) for m in [r.match(s)] if m]
        C = chain([x[:2] for x in M])
        if C and M[C[0]][1] >= 1000:                    # 行首的 2019、2020 是年份，不是编号
            continue
        if len(C) > len(best) and (len(C) >= 3 or len(C) == 2 and M[C[0]][0] == 0 and M[C[0]][1] == 1):
            best = [M[k] for k in C]
    if best:
        return [(n, glue([lines[i][e:]] + lines[i + 1:j][:14])) for (i, n, e), j in zip(best, [x[0] for x in best[1:]] + [len(lines)])]
    whole = glue(lines)                                 # 一整段里写着 [1] … [2] … 的
    for rx in (r"[\[［【]\s*(\d{1,4})\s*[\]］】]\s*", r"(?:(?<=[\s.。;；])|^)(\d{1,4})\s*[.、)）]\s*(?=[A-Z\u4e00-\u9fff])"):
        M = [(m.start(), int(m[1]), m.end()) for m in re.finditer(rx, whole)]
        C = [M[k] for k in chain([x[:2] for x in M])]
        if len(C) >= 3 and C[0][0] < 200 and C[0][1] < 1000:
            return [(n, whole[e:b].strip()) for (_, n, e), b in zip(C, [x[0] for x in C[1:]] + [len(whole)])]
    return []


def trim(s, usual):
    """最后一条和后面的正文（图注、作者简介）之间没有标题隔开，会把正文带进来。比别的条目长得多的，在 DOI 或者写完页码、年份的那个句号后面截断。"""
    m = re.compile(r"\b10\.\d{4,9}/\S+|\d[\d\-–a-z)]*\.(?=\s+[A-Z\u4e00-\u9fff]|\s*$)").search(s, int(.6 * usual)) if len(s) > 1.6 * usual + 60 else None
    return s[:m.end()] if m else s


def clean(s):
    """去掉看不见的字符：网址里为了能换行塞的零宽空格、行中间的软连字符。"""
    return re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", re.sub(r"(?<=[-‐])\u00ad|\u00ad(?=\s*\S)", "", s.replace("\u00a0", " ")))


def glue(L):
    """把断成几行的一条接起来。断在 DOI、网址中间的直接接上；断在一个词中间的（行末是连字符），接上并留一个看不见的记号。"""
    s = ""
    for x in L:
        x = x.strip()
        if not s or not x:
            s = s or x
        elif re.search(r"(?i)(10\.\d{4,9}/\S*[/.\-_(]|10\.\d{4,9}/?|https?://\S*[/.\-_=?&]|doi\.org/?)$", s):
            s += x
        elif re.search(r"[a-z][-‐\u00ad]$", s) and re.match(r"[a-z]", x):
            s = s[:-1] + SOFT + x
        else:
            s += " " + x
    return re.sub(r"\s+", " ", s).strip()


def like(s):
    """像不像一条文献：有 DOI、PMID、arXiv 编号，或者有年份、长度也够。"""
    return bool(dois(s) or re.search(r"(?i)\bpmid\b|\bPMC\d{5}|arxiv", s) or len(s) >= 30 and YEAR.search(s) and re.search(r"[A-Z][\w'’\-]+|[\u4e00-\u9fff]{2}", s) or re.search(MARK, s))


def broken(L):
    """是不是断了行的文字（从 PDF 复制来的）：后一行以小写字母开头，或者前一行停在半句上；中文的，只有一小半的行带着 [J] 这样的记号。"""
    L = [x.strip() for x in L if x.strip()]
    n = sum(bool(re.match(r"(?!https?:|www\.|doi|arxiv|pmid)[a-z]", b) or re.search(r"([,\-–:(&/]|\b(of|in|and|the|for|an?|to|on|with|by|from|at|as))$", a)) for a, b in zip(L, L[1:]))
    m = sum(bool(re.search(MARK, x)) for x in L)
    return n >= max(1, .12 * len(L)) or 0 < m < .6 * len(L) and m >= 2


def loose(lines, solid):
    """没有编号的：solid 是一段一条（Word、一行一条的清单）；不然是断了行的（从 PDF 复制来的），要接起来。"""
    if solid:
        return [x.strip() for x in lines if x.strip()]
    G = [[]]
    for s in lines:                                     # 空行分开的，一段一条
        G[-1].append(s) if s.strip() else G.append([])
    G = [glue(g) for g in G if g]
    if len(G) >= 3:
        return G
    L, out = [s for s in lines if s.strip()], []
    if sum(like(s) for s in L) >= .6 * len(L):          # 大多数行自己就是完整的一条
        return [s.strip() for s in L]
    for s in L:                                         # 新的一条：上一行收了尾，这一行以姓名开头
        if out and not (re.search(r"[.\d)\]/。]$", out[-1][-1].strip()) and YEAR.search(" ".join(out[-1])) and re.match(r"\s*[A-Z\u00c0-\u017f][\w'’\-]+(,|\s+[A-Z]|\s*&)|\s*[A-Z]\.|\s*[\u4e00-\u9fff]{2,4}[,，.]", s)):
            out[-1].append(s)
        else:
            out.append([s])
    return [glue(g) for g in out]


def cut(lines):
    """从「参考文献」这个标题往后取，到下一个大标题为止。没有这个标题返回 None。"""
    H = [i for i, s in enumerate(lines) if HEAD.match(s) and len(s) < 60]
    best = None
    for i in H:
        L = []
        for s in lines[i + 1:]:
            if TAIL.match(s) and len(s) < 60 and len(L) > 2:
                break
            L.append(s)
        n = sum(like(x) or bool(re.match(NUMS[0] + "|" + NUMS[1], x)) for x in L)
        if n >= 2 and (best is None or n >= best[0]):
            best = n, L
    return best and best[1]


def text(lines, solid=True, sure=True):
    """一堆行 → 一条条文献。sure：这份文件就是清单，每一行都算；不然只收像文献的。返回 (文献, 没用上的行)。"""
    L = cut(lines)
    if L is None:
        L = lines
    else:
        sure = True
    N = numbered([x for x in L if x.strip()])
    R = [dict(raw=s, no=n) for n, s in N if s] if len(N) >= 3 or N and len(N) >= .5 * sum(bool(x.strip()) for x in L) else [dict(raw=s) for s in loose(L, solid)]
    enough = lambda s: len(re.findall(r"[A-Za-z\u00c0-\u024f]{2,}", s)) >= 3 or len(re.findall(r"[\u4e00-\u9fff]", s)) >= 6
    ok = lambda s: like(s) and (sure or len(s) < 500 or bool(dois(s))) or sure and enough(s) and not HEAD.match(s) and not re.match(r"\s*(#|//)", s)      # 没有「参考文献」这个标题的：大段大段的是正文，不是文献
    return [x for x in R if ok(x["raw"])], [x["raw"] for x in R if not ok(x["raw"])]


# ---------- PDF ----------
def pdf(path):
    """PDF 末尾的参考文献：按版面上的行来拆（编号，或者悬挂缩进）。返回 (文献, 没用上的行)。"""
    import pymupdf
    from pdfcheck import LOCK
    P = []
    with LOCK:
        try:
            pymupdf.TOOLS.mupdf_display_errors(False)
            with pymupdf.open(path) as d:
                if d.needs_pass:
                    raise Bad("这个 PDF 加了密码，读不了。")
                for k, g in enumerate(d):
                    for b in g.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]:
                        for l in b.get("lines", []):
                            if abs(l["dir"][0]) < .9:   # 竖着印的（页边的下载水印）
                                continue
                            s = clean("".join(x["text"] for x in l["spans"]))
                            if s.strip():
                                P.append([k, l["bbox"][0], l["bbox"][1], l["bbox"][3], s, g.rect.height, g.rect.width])
        except Bad:
            raise
        except Exception as e:
            raise Bad(f"这个 PDF 打不开（{type(e).__name__}）。") from None
    if sum(len(x[4]) for x in P) < 200:
        raise Bad("这个 PDF 是扫描件，里面没有文字，读不出参考文献。")
    rows = []                                           # 同一行上分开的几块（编号和正文）接起来
    for x in P:
        if rows and rows[-1][0] == x[0] and abs(rows[-1][2] - x[2]) < 3 and 0 <= x[1] - rows[-1][1] < 60 and len(rows[-1][4].strip()) <= 6:
            rows[-1][4] = rows[-1][4].rstrip() + " " + x[4].lstrip()
        else:
            rows.append(list(x))
    seen = {}                                           # 每一页都印着的页眉页脚
    for x in rows:
        seen.setdefault(re.sub(r"\d+", "#", x[4].strip()), set()).add(x[0])
    n = P[-1][0] + 1
    rows = [x for x in rows if not (len(seen[re.sub(r"\d+", "#", x[4].strip())]) >= max(3, .4 * n) and re.search(r"[^\W\d_]{3}", x[4]) and (x[2] < .1 * x[5] or x[3] > .9 * x[5]) or re.fullmatch(r"\s*\d{1,4}\s*", x[4]) and (x[2] < .08 * x[5] or x[3] > .92 * x[5]))]
    T = [x[4] for x in rows]
    H = [i for i, s in enumerate(T) if HEAD.match(s) and len(s) < 60]
    best = ([], [])
    for i in H or [int(.5 * len(T))]:
        L = []
        for x in rows[i + 1:]:
            if TAIL.match(x[4]) and len(x[4].strip()) < 60 and len(L) > 4 and not re.match(NUMS[0], x[4]):
                x = x[:4] + [STOP] + x[5:]              # 大标题：前一条到这里为止，后面也许还接着有（Nature 的方法部分）
            L.append(x)
        N = numbered([x[4] for x in L])
        if len(N) >= 3:
            R = [dict(raw=s.split(STOP)[0].strip()[:900], no=k) for k, s in N]
            R[-1]["raw"] = trim(R[-1]["raw"], sorted(len(x["raw"]) for x in R)[len(R) // 2])
        else:
            stop = next((k for k, x in enumerate(L) if x[4] == STOP), len(L))
            R = [dict(raw=s[:900]) for s in hanging(L[:stop])]
        ok = [x for x in R if like(x["raw"])]
        if len(ok) > len(best[0]):
            keep = (lambda s: len(re.findall(r"[^\W\d_]", s)) > 5) if len(N) >= 5 and len(ok) >= .6 * len(R) else like      # 编号连着的，没写年份的（软件、网页）也算一条
            best = [x for x in R if keep(x["raw"])], [x["raw"] for x in R if not keep(x["raw"])]
    return best


def hanging(L):
    """没有编号的，按版面来拆：每一条的头一行和下面几行，左边差着几个点（悬挂缩进，或者反过来头一行缩进）；没有缩进的，看两条之间空得大不大；再不行，看这一行像不像以作者开头。"""
    side = lambda x: (x[0], x[1] > .45 * x[6])
    fresh = lambda x, y: bool(re.match(r"\s*[A-Z\u00c0-\u017f][\w'’\-]+,?\s+[A-Z]|\s*[A-Z]\.|\s*[\u4e00-\u9fff]{2,4}[,，.]", x[4])) and (y is None or bool(re.search(r"[.\d)\]。]$", y[4].strip())))
    col = {}
    for x in L:
        col.setdefault(side(x), []).append(x[1])
    left = {k: sorted(v)[len(v) // 20] for k, v in col.items()}
    G = [0 if x[1] < left[side(x)] + 3 else 1 if x[1] < left[side(x)] + 40 else 2 for x in L]      # 0 靠最左边，1 往里缩了一点
    prev = [None] + L[:-1]
    n = [sum(g == k for g in G) for k in (0, 1)]
    dots = [bool(re.match(r"\s*[•●▪◦‣·]", x[4])) for x in L]
    if sum(dots) >= max(3, .1 * len(L)):                # 每一条前面有个圆点
        L, new = [x[:4] + [re.sub(r"^\s*[•●▪◦‣·]\s*", "", x[4])] + x[5:] for x in L], dots
    elif min(n) >= .12 * len(L):
        S = [sum(g == k and fresh(x, y) for g, x, y in zip(G, L, prev)) / n[k] for k in (0, 1)]
        head = int(S[1] > S[0])
        new = [g == head for g in G]
    else:
        gap = [x[2] - y[2] if y and side(x) == side(y) and x[2] > y[2] else None for x, y in zip(L, prev)]
        usual = sorted(g for g in gap if g)[len([g for g in gap if g]) // 4] if any(gap) else 0
        wide = [bool(g and g > 1.13 * usual) for g in gap]
        new = [w or g is None and fresh(x, y) for w, g, x, y in zip(wide, gap, L, prev)] if sum(wide) >= .12 * len(L) else [fresh(x, y) for x, y in zip(L, prev)]
        if sum(wide) < .12 * len(L):
            out = []
            for f, x in zip(new, L):                    # 没有版面可看：上一条里得已经写过年份，才另起一条
                out.append([x[4]]) if not out or f and YEAR.search(" ".join(out[-1])) else out[-1].append(x[4])
            return [glue(g) for g in out]
    out = []
    for f, x in zip(new, L):
        out.append([x[4]]) if f or not out else out[-1].append(x[4])
    return [glue(g) for g in out]


# ---------- 总入口 ----------
def rich(rows):
    return re.findall(r"(?is)<tr\b.*?</tr>", rows)


def file(path):
    """一个文件 → (文献, 没用上的行)。"""
    e = os.path.splitext(path)[1].lower()
    try:
        if os.path.getsize(path) > 400 * 1024 * 1024:
            raise Bad("文件太大，读不了。")
        if e == ".pdf":
            return pdf(path)
        with open(path, "rb") as f:
            b = f.read()
    except OSError as x:
        raise Bad(f"这个文件打不开（{type(x).__name__}），可能正被别的程序占着。") from None
    if b[:4] == b"%PDF":
        return pdf(path)
    if b[:4] == b"PK\x03\x04":
        with opened(path) as z:
            N = z.namelist()
        if "word/document.xml" in N:
            A, B = word(path)
            if B and cut(A) is None:                    # 文献都写在脚注、尾注里的论文（文科常见）：正文不要
                a, b = (sum(map(like, L)) for L in (A, B))
                A = B if b >= max(2, .5 * a) else A + B
            return text(A, True, False)
        if any(n.startswith("xl/") for n in N):
            E = [t for t in excel(path) if t]
            R = [table(t, any(heads(x)[0] for x in E)) for t in E]      # 有一张表写着表头，别的表多半是说明、备忘
            return [x for a, _ in R for x in a], [x for _, l in R for x in l]
        raise Bad("压缩包请先解压；这里只认 Word（.docx）、Excel（.xlsx）、PDF、文字和文献软件导出的文件。")
    if b[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise Bad("这是旧格式的 Word 或 Excel 文件（.doc、.xls）。请用 Office 或 WPS 打开，另存为 .docx 或 .xlsx 再给我。")
    if b[:5] == b"{\\rtf":
        raise Bad("这是 RTF 文件。请用 Word 打开，另存为 .docx 再给我。")
    s = decode(b)
    if e == ".json" or s.lstrip()[:1] in "[{" and s.rstrip()[-1:] in "]}":
        try:
            return csl(json.loads(s)), []
        except ValueError:
            pass
    if re.search(r"(?m)^\s*@\s*\w+\s*[{(][^@]*?=", s):
        return bibtex(s), []
    if "<record>" in s and "<title" in s:
        return endnote(s), []
    T = tagged(s)
    if T:
        return T, []
    if re.search(r"(?i)<(html|table|body|p)\b", s[:3000]):
        rows = [[plain(c) for c in re.findall(r"(?is)<t[dh]\b[^>]*>(.*?)</t[dh]>", r)] for r in rich(s)]
        if len(rows) >= 2 and max(map(len, rows)) >= 2:
            return table([r for r in rows if any(r)])
        s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", s)
        return text([plain(x) for x in re.split(r"(?i)</?(?:p|br|li|div|tr|h\d)\b[^>]*>", s) if plain(x)], True, False)
    if e in (".csv", ".tsv", ".tab", ".xls") or "\t" in s.split("\n", 1)[0]:
        d = "\t" if "\t" in s.split("\n", 1)[0] else ";" if s.split("\n", 1)[0].count(";") > s.split("\n", 1)[0].count(",") else ","
        try:
            rows = [[plain(c) for c in r] for r in csv.reader(io.StringIO(s), delimiter=d)]
            if max(map(len, rows), default=0) >= 2 or e != ".txt":
                return table([r for r in rows if any(r)])
        except csv.Error:
            pass
    L = s.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    L = [re.sub(r"^\s*(?:[-*•·●▪]\s+|>\s*)", "", clean(x)) for x in L]
    return text(L, not broken(L), True)


def read(args):
    """命令行上给的：文件，或者直接写的 DOI、题目、网址、整条文献。返回 (文献, 说明文字列表)。每条带上 src（从哪来的）和 no（在那份清单里的号码）。"""
    out, notes, k = [], [], 0
    if len(args) > 2 and sum(bool(re.match(r"[a-z]", a)) for a in args) >= .5 * len(args) and not any(re.search(r"\s|[/\\]|\d{4}", a) or os.path.exists(a) for a in args):
        args = [" ".join(args)]                         # 题目忘了写在引号里，被拆成一个个单词：接回去
    for a in args:
        a = a.strip().strip('"').strip()
        if not a:
            continue
        if os.path.isfile(a):
            R, lost = file(a)
            name = os.path.basename(a)
            for i, x in enumerate(R, 1):
                x["src"] = name
                x.setdefault("no", i)
            out += R
            notes.append(f"{name}：读出 {len(R)} 条" + (f"；有 {len(lost)} 行不像文献，没有算：" + "；".join(plain(x)[:50] for x in lost[:3]) + ("……" if len(lost) > 3 else "") if lost else ""))
        elif os.path.isdir(a):
            raise Bad(f"{a} 是一个文件夹。请给出清单文件本身。")
        elif re.search(r"(?i)^[a-z]:[\\/]|^\.{0,2}[\\/][^\\/]+|\.(docx?|xlsx?|pdf|txt|md|csv|tsv|bib|ris|nbib|enw|xml|json|html?)$", a) and not re.match(r"(?i)https?:", a) and not dois(a):
            raise Bad(f"找不到文件：{a}")
        else:
            for s in a.splitlines():
                if s.strip():
                    k += 1
                    out.append(dict(raw=s.strip(), no=k, src=""))
    return out, notes
