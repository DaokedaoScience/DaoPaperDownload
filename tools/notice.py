# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""核验：论文有没有被撤稿、更正、发过关注声明，有没有同一本期刊上的评论（质疑）和回复。查到的，把通知原文下载到同一篇的文件夹里。

查三个地方，都是免费公开的，40 篇合成一次问：
  Crossref 的 updated-by（出版社登记的，加上 Retraction Watch 撤稿数据库）；
  PubMed 的撤稿标记和「更正、评论」关联（从 Europe PMC 取，内容和 PubMed 一样）；
  OpenAlex：没进 PubMed 的论文，按「引用了它、题目里写着 Comment、Reply」找评论和回复。
没查到记录，不等于保证没有被撤回：登记常常晚几个月，有的期刊根本不登记。所以每次下载都重新查一遍，并写上核验日期。"""
import difflib, os, re, shutil, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlparse
import naming, works
from common import MB, doi_of, flat, move, plain, rm, safe_name, words
from who import OA

KIND = ((r"partial[\W_]*retract", "部分撤回"), (r"reinstat", "恢复"), (r"retract|withdraw|removal", "撤稿"), (r"concern", "关注声明"), (r"addend|clarif", "补充说明"), (r"correct|errat|corrig", "更正"))
FILE = {"撤稿": "撤回通知", "部分撤回": "部分撤回通知", "恢复": "恢复通知", "关注声明": "关注声明", "更正": "勘误", "补充说明": "补充说明", "评论": "评论", "回复": "回复"}
ORDER = list(FILE)
REPLY = re.compile(r"(?i)\b(repl(y|ies)|response|rebuttal)\s+(to|on|from)\b|\brepl(y|ies)\W*$|^\W*(the )?authors?['’]?s?['’]? (reply|response)|\bresponds?\W*$")
DOUBT = re.compile(r"(?i)\bcomments? (on|to|about|regarding)\b|\bmatters? arising\b|\btechnical comment\b|\bletter to the editor\b|^\W*re:|\bcorrespondence\b|\bcritique of\b")
MOST = 20                                               # 一篇最多收几份通知和来信：医学期刊上一篇文章能有几十封来信


def kind(s):
    return next((k for rx, k in KIND if re.search(rx, str(s or ""), re.I)), "")


def cross(net, dois, days, select="DOI,title,type,container-title,published,published-online,published-print,issued,relation,updated-by"):
    """Crossref 里这一批 DOI 的登记：{doi: 记录}。没问成返回 None。"""
    L = [d for d in dict.fromkeys(dois) if d and "," not in d]
    r = net.json("https://api.crossref.org/works", {"filter": ",".join("doi:" + d for d in L), "select": select, "rows": 100}, days=days, tries=3, timeout=60) if L else {}
    return None if r is None else {x["DOI"].lower(): x for x in (r.get("message") or {}).get("items") or []}


def pubmed(net, query, days):
    """Europe PMC 里的 PubMed 记录。没问成返回 None。"""
    r = net.json(works.EPMC + "search", {"query": query, "format": "json", "resultType": "core", "pageSize": 200}, days=days, tries=3, timeout=60)
    return None if r is None else (r.get("resultList") or {}).get("result", [])


def links(x):
    return (x.get("commentCorrectionList") or {}).get("commentCorrection") or []


def kinds(x):
    return {str(t).lower() for t in (x.get("pubTypeList") or {}).get("pubType") or []}


def where(x):
    """哪本期刊：刊号和缩写。"""
    j = (x.get("journalInfo") or {}).get("journal") or {}
    return {str(j.get(k)).lower() for k in ("issn", "essn", "medlineAbbreviation") if j.get(k)}


def parts(x):
    """Crossref 给的发表时间：几栏里挑最早的那个完整日期，没有完整的就挑写得最细的。"""
    L = [[int(n) for n in d[0]] for k in ("published-online", "published-print", "published", "issued") for d in [(x.get(k) or {}).get("date-parts") or []] if d and d[0] and all(str(n).isdigit() for n in d[0])]
    return min([d for d in L if len(d) == 3], default=max(L, key=len, default=[]))


HEAD = re.compile(r"(?i)^\W*((author|publisher|editor(ial)?|technical)['’]?s?\s+)?(corrections?|corrigend(um|a)|errat(um|a)|retraction( note| notice)?|addendum|expression of concern|comments?|matters arising|repl(y|ies)|response|rebuttal)\b"
                  r"(\W*\b(to|on|for|of|from|and|regarding|about|by|the|article|paper|comments?|matters arising))*(\s+[^\W\d][\w\s.,'’\-]{1,40}? et al\.?,?)?\W*")


def told(p, t):
    """这个题目里写的是不是这篇论文的题目：「Comment on “…”」「Erratum: … [Phys. Rev. Lett. 1, 2 (2003)]」「Reply to: …」。个别词不一样的也认；只是开头相同的另一篇不认。"""
    a, t = words(p["title"], 1), plain(t)
    for s in [m.group(1) for m in re.finditer(r"[“\"‘«](.{8,}?)[”\"’»](?!\w)", t)] + [HEAD.sub("", re.sub(r"\s*[\[(][^\[\]()]*(\([^()]*\)[^\[\]()]*)*\b\d+\b[^\[\]]*[\])]\W*$", "", t))]:
        b = words(s, 1)
        if a == b or len(a) >= 5 and abs(len(a) - len(b)) <= max(1, .15 * len(a)) and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= .88:
            return True
    return False


def asks(net, L, days):
    """OpenAlex：引用了这几篇、登在同一本期刊上、题目里写着 Comment 或 Reply 的。{论文的 OpenAlex 编号: [记录]}。一次扣 10 个额度，40 篇合成一次。"""
    src = sorted({s for p in L for s in p.get("src_id") or []})
    r = net.json(OA + "works", {"filter": f"cites:{'|'.join(sorted(p['oa'] for p in L))},primary_location.source.id:{'|'.join(src)},title.search:comment|comments|reply|response|replies", "per-page": 200,
                                "select": "id,doi,title,publication_date,referenced_works,primary_location"}, days=days, timeout=60) if src else {}
    out = {}
    for w in (r or {}).get("results") or []:
        refs, s, t = {works.tail(x) for x in w.get("referenced_works") or []}, works.tail(((w.get("primary_location") or {}).get("source") or {}).get("id")), plain(w.get("title"))
        for p in L:
            if p["oa"] in refs and s in (p.get("src_id") or []) and works.tail(w["id"]) != p["oa"]:
                if told(p, t) and (DOUBT.search(t) or REPLY.search(t)):
                    out.setdefault(p["oa"], []).append(dict(kind="回复" if REPLY.search(t) else "评论", doi=doi_of(w.get("doi")), title=t, date=w.get("publication_date") or "", by="OpenAlex"))
                elif re.fullmatch(r"(?i)[\w\s.,'’&\-]{2,80}\brepl(y|ies)\W*", t):            # 「Wilczek Reply:」：题目里没写回复的是哪篇，要有对得上的评论才算
                    out.setdefault(p["oa"], []).append(dict(kind="回复", doi=doi_of(w.get("doi")), title=t, date=w.get("publication_date") or "", by="OpenAlex", weak=True))
    return out


def add(I, k, doi="", pmid="", title="", date="", by="", **more):
    """往一篇论文的通知清单 I 里添一条。同一份通知几个库都登记了的，合成一条。"""
    doi = (doi or "").lower()
    key = next((y for y, o in I.items() if doi and o["doi"] == doi or pmid and o["pmid"] == pmid), doi or "pmid:" + pmid)
    o = I.setdefault(key, dict(kind=k, doi=doi, pmid=pmid, title="", date="", by=[]))
    if ORDER.index(k) < ORDER.index(o["kind"]):
        o["kind"] = k
    o.update({f: v for f, v in dict(more, doi=doi, pmid=pmid, title=plain(title), date=date).items() if v and not o.get(f)})
    o["by"] += [by] * (by not in o["by"])


def answer(net, p, I):
    """有人写了评论、却没查到回复的：去 Crossref 按题目在同一本期刊里再找一次（Science 的「Response to Comments on …」常常没有和原文关联起来）。"""
    if not p.get("issn") or not any(i["kind"] == "评论" for i in I.values()) or any(i["kind"] == "回复" for i in I.values()):
        return
    r = net.json("https://api.crossref.org/works", {"query.title": "Reply Response to comment on " + p["title"][:200], "filter": "issn:" + p["issn"][0], "rows": 12, "select": "DOI,title,published"}, days=30, tries=2, timeout=40)
    for x in ((r or {}).get("message") or {}).get("items") or []:
        t = plain((x.get("title") or [""])[0])
        if x["DOI"].lower() != p["doi"] and told(p, t) and (DOUBT.search(t) or REPLY.search(t)):
            add(I, "回复" if REPLY.search(t) else "评论", x["DOI"], title=t, date="-".join(f"{n:02d}" for n in parts(x)), by="Crossref")


def look(net, L, other=(), days=.9, pay=True):
    """核验一批论文（最多 40 篇）。每篇写上：news（核验日期、查了哪几个库、有没有撤稿、有哪些通知）、day（查准了的发表时间）、jname（Crossref 登记的刊名）。"""
    today = time.strftime("%Y-%m-%d")
    q = " OR ".join([f'DOI:"{p["doi"]}"' for p in L if p["doi"] and '"' not in p["doi"]] + [f'(EXT_ID:{p["pmid"]} AND SRC:MED)' for p in L if not p["doi"] and p.get("pmid")])
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.submit(cross, net, [p["doi"] for p in L], days), ex.submit(pubmed, net, q, days) if q else None
        C, M = a.result(), b.result() if b else []
    E = {}
    for x in M or []:
        E[str(x.get("doi") or "").lower()] = E["pmid:" + str(x.get("pmid") or "")] = x
    ids = sorted({str(c["id"]) for x in M or [] for c in links(x) if c.get("id") and str(c.get("type") or "").endswith(" in")})
    N = {}
    for i in range(0, len(ids), 100):                   # 通知和评论自己的记录：题目、DOI、是来信还是新闻
        N.update({str(x.get("pmid")): x for x in pubmed(net, "(" + " OR ".join("EXT_ID:" + k for k in ids[i:i + 100]) + ") AND SRC:MED", 30) or []})
    got = {}
    for p in L:
        c, x, I = (C or {}).get(p["doi"]) or {}, E.get(p["doi"] or "-") or E.get(f"pmid:{p.get('pmid') or '-'}") or {}, {}
        for u in c.get("updated-by") or []:
            k = kind(u.get("type")) or kind(u.get("label"))
            if k and u.get("DOI"):
                d = ((u.get("updated") or {}).get("date-parts") or [[]])[0]
                add(I, k, u["DOI"], date="-".join(f"{n:02d}" for n in d if n), by="Crossref")
        same = [N[str(y["id"])] for y in links(x) if str(y.get("type")).startswith("Comment in") and str(y.get("id")) in N and where(N[str(y["id"])]) & where(x)]
        replied = {flat(re.sub(r"(?i)^\W*(repl(y|ies)|response) to\b\W*", "", y.get("title") or "")) for y in same if REPLY.search(y.get("title") or "")}
        for y in links(x):
            t, n = str(y.get("type") or ""), N.get(str(y.get("id"))) or {}
            k = kind(t) if t.endswith(" in") and not t.startswith("Comment") else ""
            if not k and n in same:                     # 同一本期刊上的：只收质疑、来信和回复，不收介绍文章的新闻、评述
                h = plain(n.get("title"))
                k = "回复" if REPLY.search(h) else "评论" if DOUBT.search(h) or "letter" in kinds(n) and not kinds(n) & {"news", "editorial"} or flat(h) in replied else ""
            if k:
                add(I, k, n.get("doi") or doi_of(y.get("reference")), str(y.get("id") or ""), n.get("title") or "", n.get("firstPublicationDate") or "", "PubMed", pmcid=n.get("pmcid") or "", ref=re.sub(r"\s*doi:.*$", "", y.get("reference") or ""))
        for o in other:                                 # 同一个人名下的更正、撤回通知，题目里写着这篇的题目
            k = kind(re.match(r"\W*((author|publisher)\W?s? )?\w*( of concern)?", o["title"]).group(0)) if works.NOTPAPER.search(o["title"]) else ""
            if k and o.get("doi") and o["doi"] != p["doi"] and told(p, o["title"]) and (o.get("year") or 0) >= (p["year"] or 0):
                add(I, k, o["doi"], title=o["title"], date=str(o.get("year") or ""), by="OpenAlex")
        got[p["n"]] = (c, x, I)
    ask = [p for p in L if p.get("oa") and p.get("src_id") and not p["is_pre"] and (not p.get("pmid") or any(i["kind"] == "评论" for i in got[p["n"]][2].values()))]
    W = asks(net, ask, 30) if ask and pay and not net.broke and int(float(net.quota or 1000)) >= 300 else {}
    for p in ask:
        for i in sorted(W.get(p["oa"], []), key=lambda i: "weak" in i):
            near = [int(o["date"][:4]) for o in got[p["n"]][2].values() if o["kind"] == "评论" and o["date"][:4].isdigit()]
            if not i.pop("weak", False) or any(abs(int(i["date"][:4] or 0) - y) <= 1 for y in near):
                add(got[p["n"]][2], i.pop("kind"), **i)
        answer(net, p, got[p["n"]][2])
    lack = sorted({i["doi"] for _, _, I in got.values() for i in I.values() if i["doi"] and not i["title"]})
    T = {}
    for i in range(0, len(lack), 40):
        T.update(cross(net, lack[i:i + 40], 30, "DOI,title,published") or {})
    for p in L:
        c, x, I = got[p["n"]]
        by = ["Crossref"] * bool(c) + ["PubMed"] * bool(x)
        new = {}
        if c or x:
            new["day"] = naming.settle(parts(c), p.get("date"), x.get("firstPublicationDate"))
            new["jname"] = plain((c.get("container-title") or [""])[0]) or p.get("jname") or ""
        if C is not None or M is not None and q:        # 查成了：哪怕两个库里都没有这一篇，也写明查过
            for i in I.values():
                i["title"] = i["title"] or plain((T.get(i["doi"], {}).get("title") or [""])[0])
                i["own"] = bool(i["doi"]) and i["doi"] == p["doi"]      # 有的出版社直接把声明写在论文页面上，没有单独的通知
            was = {i["doi"] or i.get("pmid"): i for i in (p.get("news") or {}).get("items") or []}
            for i in I.values():
                i.update({k: v for k, v in (was.get(i["doi"] or i.get("pmid")) or {}).items() if k in ("file", "state")})
            items = sorted(I.values(), key=lambda i: (ORDER.index(i["kind"]), i["date"]))[:MOST]
            last = lambda k: max((i["date"] or "0" for i in items if i["kind"] == k), default="")
            mark = bool(works.PULLED.match(plain((c.get("title") or [""])[0])) or p.get("pulled") or "retracted publication" in kinds(x))
            out = bool(last("撤稿") or mark) and not (last("恢复") and last("恢复") >= last("撤稿"))
            new["news"] = dict(when=today, by=by, out=out, items=items, odd=bool(p.get("oaret")) and not out, miss=["Crossref"] * (C is None) + ["PubMed"] * (M is None))
        p.update(new)


class Check:
    """在后台一批一批地核验。下载不用等它全部做完：每篇论文起名、收通知之前，等它自己那一批就行。"""

    def __init__(self, net, papers, other=(), halt=None, size=40):
        self.net, self.other, self.halt, today = net, other, halt, time.strftime("%Y-%m-%d")
        q = [p for p in papers if (p.get("news") or {}).get("when") != today or p["news"].get("miss")]
        self.jobs, self.ev = [(q[i:i + size], threading.Event()) for i in range(0, len(q), size)], {}
        for L, e in self.jobs:
            self.ev.update({p["n"]: e for p in L})
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        for k, (L, e) in enumerate(self.jobs):
            try:
                if not (self.halt and self.halt()):
                    look(self.net, L, self.other, pay=k < 10)
            except Exception:                           # 核验不成，不该拖累下载：没有核验日期的，清单里会写明没查成
                pass
            finally:
                e.set()

    def wait(self, p, sec=240):
        """等这一篇的核验结果。最多等 sec 秒；用户叫停了就不等。"""
        e, end = self.ev.get(p["n"]), time.time() + sec
        while e and not e.is_set() and time.time() < end and not (self.halt and self.halt()):
            e.wait(.25)

    def join(self, sec=600):
        for L, _ in self.jobs:
            self.wait(L[0], sec)


# ---------- 把通知下载下来 ----------
def sure(pages, i, p):
    """下回来的是不是这份通知。通知只有一两页，不能照论文那样核对：印着它的 DOI，或者它的题目；或者印着原文的 DOI、题目，同时写着更正、撤回、评论这些字样。"""
    if not pages:
        return False
    head = "\n".join(pages[:3])
    s, F, t = re.sub(r"\s+", "", head).lower(), flat(head), flat(i.get("title"))
    if i["doi"] and i["doi"] in s or len(t) >= 20 and t[:60] in F:
        return True
    return bool((p["doi"] and p["doi"] in s or len(flat(p["title"])) >= 12 and flat(p["title"])[:60] in F) and len(pages) <= 12 and re.search(r"(?i)retract|withdraw|correct|errat|corrigend|concern|comment|repl(y|ies)|response|撤回|更正|勘误", pages[0][:3000]))


def ways(net, i):
    """这份通知的 PDF 可能在哪里：PMC、论文库登记的公开地址、出版社、DOI 页面。"""
    import fetch
    q = dict(doi=i["doi"], pmcid=i.get("pmcid") or "", journal="", is_pre=False)
    for n, z, u in fetch.s3_list(net, q):
        if re.fullmatch(r"PMC\d+\.\d+\.pdf", n):
            yield u
    if q["pmcid"]:
        yield "https://europepmc.org/api/getPdf?pmcid=" + q["pmcid"]
    if i["doi"]:
        w = net.json(OA + "works/doi:" + quote(i["doi"], safe="/"), {"select": "id,locations"}, days=30, tries=2) or {}
        for l in w.get("locations") or []:
            if l.get("pdf_url"):
                yield l["pdf_url"]
        yield fetch.publisher(net, q)
        for l in fetch.meta(net, i["doi"]).get("link", []):
            if "pdf" in l.get("content-type", "") and "api." not in urlparse(l["URL"]).netloc:
                yield l["URL"]
        yield "https://doi.org/" + i["doi"]


def spot(p, i, d):
    """这份通知存成什么名字。题目里已经写着原文题目的，不再重复写一遍。"""
    t = "" if told(p, i.get("title") or "") or len(flat(i.get("title"))) < 15 else "_" + safe_name(i["title"], 60)
    base, used = f"{FILE[i['kind']]}_{i['date'] or '时间不详'}", {o.get("file") for o in p["news"]["items"]}
    return next(x for m in range(1, 99) for x in [(base + t)[:max(12, naming.FULL - len(d) - 6)].rstrip(" .") + (f"（{m}）" if m > 1 else "") + ".pdf"] if x not in used)


def share(papers, folder):
    """评论、回复本身也是这个人的论文、已经下好了的：复制一份过来。返回添了东西的论文。"""
    own, out = {p["doi"]: p for p in papers if p["doi"] and p.get("file") and p.get("dir")}, []
    for p in papers:
        for i in (p.get("news") or {}).get("items") or [] if p.get("file") else ():
            q = own.get(i["doi"])
            a = os.path.join(q["dir"], q["file"]) if q and q is not p and not i.get("file") else ""
            if a and os.path.isfile(a):
                d = folder(p)
                name = spot(p, i, d)
                shutil.copyfile(a, os.path.join(d, name))
                i.update(file=name, state="已下载")
                out += [p] * (p not in out)
    return out


def fetch_all(net, p, d, stage, halt=None):
    """把这篇的撤回通知、勘误、评论和回复下载到它的文件夹 d 里。下不到的写明原因，info.txt 里给出链接。返回新下到几份。"""
    import fetch, pdfcheck
    n = 0
    for k, i in enumerate((p.get("news") or {}).get("items") or []):
        if i.get("file") and os.path.exists(os.path.join(d, i["file"])) or halt and halt():
            continue
        i.pop("file", None)
        if i.get("own") or not i["doi"] and not i.get("pmcid"):
            i["state"] = "声明就在论文自己的网页上，没有单独的文件" if i.get("own") else "没有登记网址"
            continue
        tmp, why, seen = os.path.join(stage, f"{p['n']}_通知{k}.pdf"), "没有找到能下载的 PDF", set()
        todo = list(dict.fromkeys(u for u in ways(net, i) if u))
        while todo and not i.get("file"):
            u = todo.pop(0)
            if u in seen or fetch.PIRATE.search(urlparse(u).netloc) or halt and halt():
                continue
            seen.add(u)
            ok, info = net.save(u, tmp, 50 * MB, pdf=True, tries=2)
            if ok == "网页":
                todo += [x for x in fetch.pdf_links(*info) if x not in seen] if len(seen) < 8 else []
            elif ok == "失败":
                why = str(info)
            elif ok == "好":
                pages = pdfcheck.read(tmp)[0]
                if not sure(pages, i, p):
                    why = "下到的不是这份通知"
                    continue
                name = spot(p, i, d)
                move(tmp, os.path.join(d, name))
                i.update(file=name, state="已下载")
                n += 1
        if not i.get("file"):
            i["state"] = f"没有下载到（{why}）"
        rm(tmp)
    return n
