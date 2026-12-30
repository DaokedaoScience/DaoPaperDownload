# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""没有正文可看的论文，本人是不是通讯作者、共同第一作者：到公开的网页上逐篇查。
先看 PMC 的全文数据（写得最清楚），再看期刊的文章网页（要订阅的论文，网页上一般也写着谁是通讯作者、谁和谁贡献相同）。
两处都没有写的，不猜，如实说没有查到。"""
import html, re, time
from concurrent.futures import ThreadPoolExecutor
import fetch
from common import flat, plain
from pdfcheck import SYM

BLOCK = r"(?i)</?(?:p|div|li|ul|ol|h\d|section|br|tr|td|dd|dt|dl|table|article|header|footer|aside)\b[^>]*>"
CORR = re.compile(r"(?i)correspondence(?! to the)|corresponding authors?|to whom (?:all )?correspondence|通[讯信]作者")
SAME = re.compile(r"(?i)contribut\w*\s+equally|equal(?:ly)? contribut\w*|co-?first authors?|joint first authors?|同等贡献|共同第一作者")


def words_of(t):
    """网页 → 文字。一块一段：段和段之间空一行，免得把下一位作者的名字连进来。参考文献不要。"""
    t = re.sub(r"(?is)<(script|style|noscript|svg|template)\b.*?</\1>|<!--.*?-->", "", t)
    t = re.split(r"(?i)<(?:section|div|ol|h2)[^>]*(?:id|data-title)=\"(?:references|bibliography|Bib1|reference-list|html-references_list)\"", t)[0] + "\n" + " ".join(re.findall(r"(?is)<[^>]+id=\"(?:author-information|corresponding-author|article-info)[^\"]*\".{0,20000}", t)[:2])
    t = html.unescape(re.sub(r"<[^<>]*>", "", re.sub(BLOCK, "\n\n", t)))
    return re.sub(r"[ \t\r\f\v\u00a0]+", " ", re.sub(r"\s*\n\s*\n\s*", "\n\n", t))


def named(s, authors, i):
    """这一小段文字里提到了哪几位别的作者（按姓名全写，或者名字缩写）。"""
    f = flat(s)
    return {k for k, a in enumerate(authors) if k != i and len(flat(a)) > 4 and flat(a) in f}


def marks(t, pattern):
    """名字后面跟着的上标：* † # 这些。"""
    out = set()
    for m in re.finditer(rf"(?:{pattern})((?:[\s,;\d]|{SYM}|\b[a-z]\b){{1,24}})", t):
        out |= set(re.findall(SYM, m.group(m.lastindex)))
    return out


def tell(t, me, i, authors, raw=""):
    """从一篇论文的网页文字里看：(是不是通讯作者, 是不是共同第一作者)。True、False，None 是没有写。raw：网页源码。"""
    t = re.sub(r"[∗⁎＊]", "*", t)
    own = "|".join([me.initials()] + [r"\.?\s+".join(re.escape(x.strip(".")) for x in authors[i].split())] * (i < len(authors) and len(authors[i]) > 5))      # 加上这篇论文上的署名：带中间名缩写的
    mine = re.compile(own)
    if not mine.search(t):
        return None, None                               # 网页上连本人的名字都没有：不是文章页面
    others = [re.escape(a) for k, a in enumerate(authors) if k != i and len(a) > 5]

    def look(pat, before):
        yes, no, sym = False, False, set()
        for m in pat.finditer(t):
            s = t[m.start():m.start() + 700].split("\n\n")[0]
            s = re.split(r"(?i)contributed equally|received[ :]|copyright|©", s)[0] if pat is CORR else re.split(r"(?<=[a-z)])\.\s", s)[0]
            a = t[max(0, m.start() - 300):m.start()].split("\n\n")[-1] if before else ""
            a = re.split(r"(?<=[a-z)])\.\s(?=[A-Z][a-z])", a)[-1]
            z = a + " " + s
            mail = pat is CORR and any(me.owns(x) for x in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", s))
            if mine.search(z) or mail:
                yes = True
            elif named(z, authors, i):
                no = True
            else:                                       # 「* 通讯作者」这样只写了记号是什么意思的
                g = re.search(rf"({SYM})\W{{0,6}}(?:author|these|those|both|equal|contribut|the first)?[^\n]{{0,40}}$", t[max(0, m.start() - 60):m.start()].split("\n\n")[-1], re.I)
                sym |= {g.group(1)} if g else set()
        if not yes and sym:
            if marks(t, own) & sym:
                yes = True
            elif others and marks(t, "|".join(others)) & sym:
                no = True
        return True if yes else False if no else None

    corr, same = look(CORR, False), look(SAME, True)
    if "to whom correspondence should be addressed" in raw:      # MDPI：* 和 † 是什么意思，写在网页的脚本里
        sign = lambda c: True if c in marks(t, own) else False if others and c in marks(t, "|".join(others)) else None
        corr, same = sign("*") if corr is None else corr, sign("†") if same is None and SAME.search(raw) else same
    n = {int(x) for x in re.findall(r"id=\"authCorresponding-(\d+)\"", raw)}      # PLOS：网页上每位作者一个小框
    if n:
        corr = i in n
    m = re.findall(r'data-author-search="[^"]*"( data-corresp-id="[^"]*")?', raw)      # Springer Nature：作者名字旁边的信封
    if len(m) >= len(authors) and any(m[:len(authors)]):
        corr = bool(m[i])
    if same is None and corr is not None:
        same = False                                    # 写了谁是通讯作者、没提谁和谁贡献相同的：没有共同第一作者
    return corr, same and 0 < i <= 7 if same else same


def jats(t, me, i, authors):
    """PMC 的全文数据（JATS XML）：每位作者一段，通讯作者、贡献相同都有专门的记号。"""
    s = re.search(r"<article-meta\b.*?</article-meta>", t, re.S)
    s = s.group(0) if s else ""
    C = [c for c in re.findall(r"<contrib\b.*?</contrib>", re.split(r"</contrib-group>", s)[0], re.S) if 'contrib-type="author"' in c[:200] or "contrib-type" not in c[:200]]
    who = lambda c: " ".join(plain("".join(re.findall(rf"<{k}\b[^>]*>(.*?)</{k}>", c, re.S)[:1])) for k in ("given-names", "surname"))
    L = [k for k, c in enumerate(C) if me.match(who(c))]
    k = i if i in L else L[0] if len(L) == 1 else None
    if k is None:
        return None, None
    foot = {a: ("同" if SAME.search(plain(b)) or 'fn-type="equal"' in h else "通" if CORR.search(plain(b)) else "") for h, a, b in re.findall(r"(<fn\b[^>]*\bid=\"([^\"]+)\"[^>]*>)(.*?)</fn>", s, re.S)}
    foot.update({a: "通" for a in re.findall(r"<corresp\b[^>]*\bid=\"([^\"]+)\"", s)})
    refs = lambda c: {foot.get(r, "") for x in re.findall(r"rid=\"([^\"]+)\"", c) for r in x.split()}
    a, b = [re.search(r'\bcorresp="yes"', c[:300]) is not None or "通" in refs(c) or 'ref-type="corresp"' in c for c in C], [re.search(r'\bequal-contrib="yes"', c[:300]) is not None or "同" in refs(c) for c in C]
    corr, same = a[k] if any(a) else None, b[k] if sum(b) > 1 else None
    x, y = tell(re.sub(r"\n\n+", "\n\n", html.unescape(re.sub(r"<[^<>]*>", "", re.sub(r"</?(?:fn|corresp|p|contrib|aff|author-notes)\b[^>]*>", "\n\n", s)))), me, i, authors)      # 有的只在脚注里写了名字
    corr, same = x if corr is None else corr, y if same is None else same
    return corr, False if same is None and corr is not None else same and 0 < k <= 7 if same else same


def look(net, p, me):
    """查一篇。返回 (是不是通讯作者, 是不是共同第一作者, 从哪里查到的)；没有查到返回 None。"""
    A = p.get("authors") or []
    if p.get("pmcid"):
        u = next((u for n, z, u in fetch.s3_list(net, p) if n.endswith(".xml")), "")
        t = net.text(u, tries=2, days=30)[0] if u else ""
        a, b = jats(t, me, p["me"], A) if t else (None, None)
        if a is not None or b:
            return a, b, "PMC 的全文数据"
    if p.get("doi") and not re.match(r"10\.(48550|2139|1109)/", p["doi"]):      # arXiv、SSRN 的网页不写作者分工，IEEE 不接待脚本
        t, u = net.text("https://doi.org/" + p["doi"], tries=1, timeout=25, days=30)
        a, b = tell(words_of(t), me, p["me"], A, t) if t else (None, None)
        if a is not None or b:
            return a, b, "期刊网页"
    return None


def settle(net, papers, me, halt=None, sec=150, most=150):
    """逐篇查清作者类型。只查没有从正文里看明白的；查过、网页上没写的，30 天内不再问。返回查清了几篇。"""
    main = lambda p: any("第一" in x or "通讯" in x for x in p.get("role") or [])
    L = [p for p in papers if p["status"] == "确认" and not p.get("web") and not main(p) and p["nauth"] > 1 and not p.get("many") and (not p.get("role2") or p.get("last"))]
    L.sort(key=lambda p: (not (p.get("maybe") or p.get("last")), -(p.get("year") or 0)))      # 最可能是主要作者的先查
    end, n = time.time() + sec, [0]

    def one(p):
        if time.time() > end or halt and halt():
            return
        r = look(net, p, me)
        if r:
            corr, same, src = r
            p["role"] = ["共同第一作者"] * bool(same) + ["通讯作者"] * bool(corr)
            p["web"] = src
            p.pop("last", None)
            n[0] += 1
    with ThreadPoolExecutor(8) as ex:
        for f in [ex.submit(one, p) for p in L[:most]]:
            try:
                f.result()
            except Exception:                           # 一篇查不成，不耽误别的
                pass
    return n[0]
