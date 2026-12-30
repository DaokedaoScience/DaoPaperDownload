# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""列目录、合并重复、逐篇判断是不是本人的论文、判断作者类型。全部由脚本完成，不花 token。"""
import collections, functools, math, re
from concurrent.futures import ThreadPoolExecutor
from common import doi_of, flat, plain, words
from who import OA, Name

SEL = "id,doi,title,publication_date,publication_year,type,authorships,primary_location,locations,open_access,ids,referenced_works,primary_topic,has_content,is_paratext,biblio,cited_by_count,is_retracted"
SEL_ORG = "id,doi,title,publication_date,publication_year,type,authorships,primary_location,locations,open_access,ids,referenced_works_count,has_content,is_paratext,biblio,cited_by_count,is_retracted"     # 按机构列目录不用引用关系，省流量
KEEP = {"article", "review", "preprint", "letter", "book-chapter", "conference-paper", "proceedings-article", "short-communication", "case-report", "data-paper"}
PRE = re.compile(r"^10\.(1101/(\d{6}|\d{4}\.)|64898/|21203/rs|48550/|26434/|20944/preprints|2139/ssrn|3386/w\d|65215/|31219/|31234/|22541/au|36227/techrxiv|14293/|32942/|12688/f1000research\.\d+\.1$)")
SERIES = re.compile(r"(?i)\b(working|discussion) papers?\b|\bssrn\b|\brepec\b|\bpreprints?\b")      # 工作论文、讨论稿系列：经济学里的「预印本」，论文库常把它登记成普通文章
NOTPAPER = re.compile(r"(?i)^\W*(correction|erratum|corrigendum|retraction|retracted|author correction|publisher correction|publisher's note|addendum|expression of concern|editorial expression|faculty opinions recommendation|supplementa(l|ry) |decision letter|author response|reviewer|table of contents|cover (image|picture|feature)|inside (front|back)?\s?cover|frontispiece)\b")
PULLED = re.compile(r"(?i)^\W*(retracted|withdrawn|temporary removal|removed)( article| paper| chapter| publication)?\b\W*(?=\w.{14})")      # 「RETRACTED: 题目」：论文自己被撤了，不是撤回通知
ABSTRACT_SRC = re.compile(r"(?i)^(biophysical journal|microscopy and microanalysis|the faseb journal|acta crystallographica section a|blood|journal of clinical oncology|cancer research|journal of the american college of cardiology|circulation|gastroenterology|annals of oncology)")
NODATE = 1900                                           # 论文库不知道哪年发表时填的占位数
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/"


def tail(u):
    return (u or "").rsplit("/", 1)[-1]


def tidy(w):
    """撤稿的论文，题目前面常被加上「RETRACTED:」：去掉它，免得当成撤回通知漏掉，也免得和原来的题目对不上；另外记一笔。"""
    t = plain(w.get("title"))
    if PULLED.match(t):
        w["title"], w["pulled"] = PULLED.sub("", t), True
    return w


def pull(net, flt, pages=5, days=2):
    """按条件列出论文，一页 200 条，最多 pages 页。额度按页扣（按署名搜的一页 10 个，别的 1 个），所以每页尽量多取。"""
    out = []
    for p in range(1, pages + 1):
        r = net.json(OA + "works", {"filter": flt, "select": SEL, "per-page": 200, "page": p}, days=days, timeout=60)
        if not r:
            return out, r is not None
        out += map(tidy, r["results"])
        if len(out) >= r["meta"]["count"] or not r["results"]:
            break
    return out, True


def beyond(id=None, name="", institutions=()):
    """论文库的列表每篇只给前 100 位作者。要找的人（或机构）排在后面的，用这一条补在名单最后。"""
    return dict(author=dict(id=id, display_name=name), raw_author_name=name, institutions=list(institutions), cut=True)


def many(A):
    """这份作者名单是不是只有前 100 位、没有给全。"""
    return len(A) == 100 or bool(A and A[-1].get("cut"))


def first(C, n):
    """出现最多的 n 个。并列的按编号排：每次运行的次序都一样，同样的查询才用得上缓存，不白花额度。"""
    return sorted(C, key=lambda k: (-C[k], k))[:n]


def ax(w):
    """这条记录的 arXiv 编号。网址里带着的也认：…/arXiv:0705.1634.pdf、NASA ADS 的 2020arXiv200504857W。"""
    for s in [w.get("doi")] + [l.get(k) for l in w.get("locations") or [] for k in ("landing_page_url", "pdf_url")]:
        m = re.search(r"(?i)arxiv(?:\.org/(?:abs|pdf)/|[.:])((?:[a-z\-]+(?:\.[a-z]{2})?/)?\d{4,7}(?:\.\d{4,5})?)(?!\d)", s or "")
        b = re.search(r"\b\d{4}arXiv(\d{4})(\d{4,5})[A-Z]\b", s or "")
        if m or b:
            return m.group(1) if m else f"{b.group(1)}.{b.group(2)}"
    return ""


def twins(net, L):
    """预印本后来发表在哪里：把 arXiv、Crossref（bioRxiv、medRxiv、Research Square 等）登记的正式版 DOI 记进 w["twin"]，发表时改过题目的也能并进正式发表的那一篇。成批地问，不花额度；没问成就算了。"""
    T, L, B = collections.defaultdict(list), list(L), {}
    known = {flat(w.get("title")) for w in L if not is_pre(w)}
    for w in L:
        if is_pre(w) and ax(w):
            T[ax(w)].append(w)
        elif is_pre(w) and re.match(r"10\.(1101|64898|21203|26434|20944|31219|31234|36227|22541)/", doi_of(w.get("doi"))) and flat(w.get("title")) not in known:
            B[doi_of(w["doi"])] = w                     # 题目和正式版一样的，本来就并得上，不用问
    K = list(B)[:200]
    for i in range(0, len(K), 40):
        r = net.json("https://api.crossref.org/works", {"filter": ",".join("doi:" + d for d in K[i:i + 40]), "select": "DOI,relation", "rows": 60}, days=7, timeout=40)
        for m in ((r or {}).get("message") or {}).get("items", []):
            d = next((doi_of(x.get("id")) for x in (m.get("relation") or {}).get("is-preprint-of") or [] if x.get("id-type") == "doi"), "")
            if d and str(m.get("DOI")).lower() in B:
                B[str(m["DOI"]).lower()]["twin"] = d
    I = list(T)[:500]
    for i in range(0, len(I), 100):
        t = net.text("https://export.arxiv.org/api/query", {"id_list": ",".join(I[i:i + 100]), "max_results": 100}, tries=1, days=7, timeout=25)[0]
        for x in re.findall(r"(?s)<entry>(.*?)</entry>", t):
            k, d = re.search(r"arxiv\.org/abs/([^<]+?)(?:v\d+)?</id>", x), re.search(r"<arxiv:doi[^>]*>([^<]+)<", x)
            for w in T.get(k.group(1), []) if k and d else []:
                w["twin"] = doi_of(d.group(1))
    return {w["twin"] for w in L if w.get("twin")}


def epmc(net, query, pages=3):
    out, cur = [], "*"
    for _ in range(pages):
        r = net.json(EPMC + "search", {"query": query, "format": "json", "resultType": "core", "pageSize": 200, "cursorMark": cur}, days=5, timeout=60)
        L = ((r or {}).get("resultList") or {}).get("result", [])
        out += L
        if len(L) < 200 or not r.get("nextCursorMark"):
            break
        cur = r["nextCursorMark"]
    return out


def gather(net, who, say):
    """从几个论文库把候选论文取齐。返回 (OpenAlex 记录, Europe PMC 记录, 本人主页文字, 主页里的 PDF 链接, 没查成的库)。"""
    me, miss, W, E = Name(who["zh"], who["en"]), [], {}, {}

    def by_dois(ds):
        ds = [d for d in ds if d and not re.search(r"[|,\s]", d)]
        with ThreadPoolExecutor(3) as ex:
            for r, ok in ex.map(lambda i: pull(net, "doi:" + "|".join(ds[i:i + 50]), 1), range(0, len(ds), 50)):
                W.update((w["id"], w) for w in r)
                if not ok:
                    miss.append("OpenAlex（按 DOI 补查）")
    have = lambda: {doi_of(w.get("doi")) for w in W.values()}
    jobs, sure = {}, set()
    with ThreadPoolExecutor(6) as ex:
        if who["ids"]:
            jobs["OpenAlex（作者编号）"] = ex.submit(pull, net, "author.id:" + "|".join(sorted(who["ids"])), 13)
        for e in who["rare"][:2]:                       # 极少见的写法：直接按署名搜，能捞回被拆到别的编号里的论文
            jobs[f"OpenAlex（署名 {e}）"] = ex.submit(pull, net, f'raw_author_name.search:"{e}"', 3)
        cr = ex.submit(net.json, "https://api.crossref.org/works", {"filter": "orcid:" + who["orcid"], "rows": 1000, "select": "DOI"}, None, 5) if who["orcid"] else None
        q = ([f'AUTHORID:"{who["orcid"]}"'] if who["orcid"] else []) + [f'AUTH:"{e}"' for e in who["rare"][:2]]
        ep = ex.submit(epmc, net, " OR ".join(q)) if q else None
        pg = [ex.submit(net.text, u) for u in who["pages"]]
        for k, f in jobs.items():
            r, ok = f.result()
            W.update((w["id"], w) for w in r)
            sure |= {w["id"] for w in r} if "作者编号" in k else set()
            if not ok:
                miss.append(k)
        more = set(who["orcid_dois"])
        if cr:
            c = cr.result()
            miss += [] if c else ["Crossref"]
            who["crossref_dois"] = sorted(x["DOI"].lower() for x in ((c or {}).get("message") or {}).get("items", []))
            more |= set(who["crossref_dois"])
        for x in (ep.result() if ep else []):
            if x.get("doi"):
                E[x["doi"].lower()] = x
                more.add(x["doi"].lower())
        page, links = "", []
        for u, f in zip(who["pages"], pg):
            t, final = f.result()
            if t:
                page += flat(t)
                more |= {doi_of(x) for x in re.findall(r"10\.\d{4,9}/[^\s\"'<>&?]+", t)}
                from urllib.parse import urljoin
                links += [(flat(m.group(2)) + " " + flat(t[max(0, m.start() - 600):m.start()])[-400:], urljoin(final, m.group(1))) for m in re.finditer(r'(?is)<a\s[^>]*href=["\']([^"\']+?\.pdf[^"\']*)["\'][^>]*>(.*?)</a>', t)]
    by_dois(sorted((more | twins(net, W.values())) - have()))
    for w in W.values():                                # 上百人署名的论文：论文库说有他，名单里却没给到他那一位
        A, k = w["authorships"], w["id"] in sure
        if len(A) >= 100 and (k or doi_of(w.get("doi")) in more) and (not any(tail(a["author"].get("id")) in who["ids"] for a in A) if k else mine(w, who, me) is None):
            A.append(beyond(who["ids"][0] if k else None, who["en"][0]))
    say(f"  论文库取回 {len(W)} 条记录")
    return me, W, E, page, links, miss


def enrich(net, dois, E):
    """按 DOI 去 Europe PMC 补 PMC 编号、出版社登记的 ORCID、单位里的邮箱。"""
    need = [d for d in dois if d and d not in E and '"' not in d]
    with ThreadPoolExecutor(4) as ex:
        for L in ex.map(lambda i: epmc(net, " OR ".join(f'DOI:"{d}"' for d in need[i:i + 40]), 1), range(0, len(need), 40)):
            for x in L:
                if x.get("doi"):
                    E.setdefault(x["doi"].lower(), x)


def mine(w, who, me):
    """目标人在作者名单里的位置（从 0 数）；不在返回 None。"""
    A = w["authorships"]
    hit = [i for i, a in enumerate(A) if tail(a["author"].get("id")) in who["ids"]]
    if not hit:
        s = [max(me.match(a.get("raw_author_name")), me.match(a["author"].get("display_name")) if not a.get("raw_author_name") else 0) for a in A]
        top = max(s, default=0)
        hit = [i for i, x in enumerate(s) if x == top and x > 0]
    if len(hit) > 1:                                    # 同一篇里有两个同名的人：看谁挂着本人的单位
        near = [i for i in hit if any(tail(x["id"]) in who["span"] for x in A[i]["institutions"])]
        hit = near or hit
    return hit[0] if hit else None


class Profile:
    """由已确认的论文汇总出来的「线索」：合作者、单位和年份、研究方向、引用关系。"""

    def __init__(self, items):
        self.co, self.sf, self.dm, self.inst, self.ids, self.ref = (collections.Counter(), collections.Counter(), collections.Counter(), {}, set(), collections.Counter())
        for w, i in items:
            c = self.mates(w, i)
            if len(c) <= 40:                            # 几百人的大合作论文不算合作者证据
                self.co.update(c)
            t = w.get("primary_topic") or {}
            self.sf[(t.get("subfield") or {}).get("id")] += 1
            self.dm[(t.get("domain") or {}).get("id")] += 1
            self.ids.add(w["id"])
            self.ref.update(set(w.get("referenced_works") or []))
            y = w["publication_year"] or 0
            for x in w["authorships"][i]["institutions"] if y > NODATE else ():
                a, b = self.inst.get(x["id"], (y, y))
                self.inst[x["id"]] = (min(a, y), max(b, y))

    @staticmethod
    def mates(w, i):
        return {a["author"]["id"] for j, a in enumerate(w["authorships"]) if j != i and a["author"].get("id")}

    def evidence(self, w, i, who):
        c, t, y = self.mates(w, i), w.get("primary_topic") or {}, w["publication_year"] or 0
        own = 1 if w["id"] in self.ids else 0           # 自己给自己作证不算
        n = 0 if len(c) > 40 else sum(self.co[x] > own for x in c)
        cite = len(set(w.get("referenced_works") or []) & (self.ids - {w["id"]})) + self.ref[w["id"]]
        # base：单位在已确认的论文里出现过，或者就是用户说的机构。unit 还算上论文库给的履历：它是由这条作者记录名下的论文拼出来的，混进来的论文会自己给自己作证，不能单靠它
        base = [x["display_name"] for x in w["authorships"][i]["institutions"] if x["id"] in self.inst and self.inst[x["id"]][0] - 1 <= y <= self.inst[x["id"]][1] + 3 and not (own and self.inst[x["id"]] == (y, y)) or tail(x["id"]) in who["home"]]
        unit = base or [x["display_name"] for x in w["authorships"][i]["institutions"] if tail(x["id"]) in who["span"] and who["span"][tail(x["id"])][0] - 1 <= y <= who["span"][tail(x["id"])][1] + 3]
        return dict(n=n, cite=cite, unit=unit, base=base, topic=self.sf[(t.get("subfield") or {}).get("id")] >= 2 + own, dom=self.dm[(t.get("domain") or {}).get("id")] > own,
                    same=tail(w["authorships"][i]["author"].get("id")) in who["ids"])


def enough(e, rare):
    """自动确认的条件。rare：署名写法很少见，而且这篇写的是全名。"""
    back = bool(e["unit"] or e["topic"])
    return ((e["cite"] >= 1 and e["n"] >= 1 and back) or (e["same"] and (e["n"] >= 1 or e["cite"] >= 1) and back)
            or rare and ((e["same"] or e["n"] >= 1) and bool(e["base"] or e["topic"]) or e["cite"] >= 1 and bool(e["base"] and e["topic"])))


def attribute(net, who, me, W, E, page, say, miss):
    """给每条记录定：确认 / 待核 / 排除，并写明依据。返回 {OpenAlex 编号: (位置, 状态, 依据)}。没查成的库记进 miss。"""
    out, seeds, listed, odd = {}, {}, set(who["orcid_dois"]), Name(who["zh"], who["rare"])
    rare = lambda w, i: bool(who["rare"]) and odd.match(w["authorships"][i].get("raw_author_name") or w["authorships"][i]["author"].get("display_name")) == 2
    pub, mine_ = set(who.get("crossref_dois", [])), {who["orcid"], *(who.get("orcids") or [])}

    def direct(w, i):
        d, ow = doi_of(w.get("doi")), ""
        x = E.get(d)
        if x and who["orcid"]:
            L = (x.get("authorList") or {}).get("author", [])
            o = [(a.get("authorId") or {}).get("value") for a in L if me.match(f"{a.get('firstName') or a.get('initials') or ''} {a.get('lastName') or ''}")]
            o = [v for v in o if v]
            if who["orcid"] in o:
                return "出版社登记的 ORCID 是本人", ""
            if o and not set(o) & set(who.get("orcids") or []):      # 本人名下的另一个 ORCID：是按单位和方向并进来的，不当直接证据，也不拿它排除
                ow = "出版社登记的 ORCID 是别人（" + o[0] + "）"
        if d in listed:
            return "在本人的 ORCID 论文清单里", ""
        if d in pub:
            return "出版社登记的 ORCID 是本人", ""
        ft = flat(w["title"])
        if page and len(ft) >= 25 and ft in page:
            return "在本人主页的论文清单里", ""
        return "", ow

    pos = {}

    def look(ws):
        for w in ws:
            if w["id"] in out or w["id"] in seeds:
                continue
            i = mine(w, who, me)
            if i is None:
                out[w["id"]] = (None, "排除", "作者名单里没有这个人")
                continue
            pos[w["id"]] = i
            yes, other = direct(w, i)
            if yes:
                seeds[w["id"]] = yes
            elif other and not rare(w, i):
                out[w["id"]] = (i, "排除", other)
    look(W.values())
    base = len(seeds)
    if base < 5:                                        # 没有 ORCID 清单可用：先拿「作者编号 + 所在机构」都对得上的当线索
        for k, i in pos.items():
            a = W[k]["authorships"][i]
            if k not in seeds and k not in out and tail(a["author"].get("id")) in who["ids"] and any(tail(x["id"]) in who["home"] for x in a["institutions"]):
                seeds[k] = ""

    def settle():
        for _ in range(6):
            P, new = Profile([(W[k], pos[k]) for k in seeds]), 0
            for k, i in pos.items():
                if seeds.get(k) or k in out:
                    continue
                e = P.evidence(W[k], i, who)
                if enough(e, rare(W[k], i)):
                    a = W[k]["authorships"][i]["author"]
                    o = tail(a.get("orcid"))
                    if not e["same"] and o and who["orcid"] and o not in mine_ and not rare(W[k], i):
                        continue                        # 论文库把它记在另一个有 ORCID 的同名者名下：不自动收，留到待核
                    seeds[k] = "；".join(([f"和已确认的论文有 {e['cite']} 处互相引用"] if e["cite"] else []) + ([f"{e['n']} 位共同合作者"] if e["n"] else []) + ([f"单位是 {e['unit'][0]}"] if e["unit"] else []) + (["研究方向一致"] if e["topic"] else []) + (["论文库的作者编号一致"] if e["same"] else []))
                    new += 1
            if not new:
                return P
        return Profile([(W[k], pos[k]) for k in seeds])
    P = settle()
    if not who["rare"] and P.co:                        # 重名多：按「同名 + 老合作者」再搜一遍，补回被记到别人编号里的
        r, ok = pull(net, f'raw_author_name.search:"{who["en"][0]}",author.id:' + "|".join(tail(c) for c in first(P.co, 60)), 2)
        if not ok:
            miss.append("OpenAlex（和老合作者一起署名的论文）")
        r = [w for w in r if w["id"] not in W]
        if r:
            W.update((w["id"], w) for w in r)
            enrich(net, [doi_of(w.get("doi")) for w in r], E)
            look(r)
            P = settle()
    lone = []
    for k, i in pos.items():
        if k in out:
            continue
        if seeds.get(k):
            out[k] = (i, "确认", seeds[k])
            continue
        e = P.evidence(W[k], i, who)
        got = ([f"{e['n']} 位共同合作者"] if e["n"] else []) + (["有互相引用"] if e["cite"] else []) + (["单位对得上"] if e["base"] else []) + (["方向一致"] if e["topic"] else []) + (["作者编号一致"] if e["same"] else [])
        o = tail(W[k]["authorships"][i]["author"].get("orcid"))
        link, else_ = bool(e["n"] or e["cite"]), bool(o and who["orcid"] and o not in mine_ and not e["same"])      # else_：论文库把它记在另一个有 ORCID 的同名者名下
        if (e["n"] and (e["cite"] or e["unit"] and e["topic"]) or e["n"] >= 2 and (e["unit"] or e["topic"])) if else_ else (link and (e["unit"] or e["topic"] or e["same"]) or e["same"] or (e["unit"] and e["topic"])):
            out[k] = (i, "待核", "只有：" + "、".join(got))
            if not link:
                lone.append(k)
        else:
            out[k] = (i, "排除", "只有名字一样" if not got else ("记在另一位同名者名下（ORCID " + o + "），只有：" if else_ else "证据太少，只有：") + "、".join(got))
    # 实测：本人的真论文里，和其他论文既没有共同合作者、又没有互相引用的只占 1–13%。这种「孤零零」的多得离谱，就是论文库把同名的人混进来了
    if not who["rare"] and base >= 20 and len(lone) > max(10, .3 * len(seeds)):
        for k in lone:
            out[k] = (out[k][0], "排除", "和本人其他论文没有共同合作者、也没有互相引用，" + out[k][2])
    who["mates"] = first(P.co, 300)
    n = collections.Counter(v[1] for v in out.values())
    say(f"  归属：确认 {n['确认']} 条，待核 {n['待核']} 条，排除 {n['排除']} 条（有直接证据的 {base} 条）")
    return out


def role(w, i):
    """只看论文库的登记：(已知的类型, 要不要下载 PDF 再确认)。"""
    A = w["authorships"]
    r = []
    if i == 0:
        r.append("第一作者")
    if A[i].get("is_corresponding"):
        r.append("通讯作者")
    maybe = not r and (i == len(A) - 1 and not many(A) or 0 < i <= 3)      # 最后一位可能是通讯，第 2–4 位可能是共同第一：下载后看正文脚注
    return r, maybe


def is_pre(w):
    d = doi_of(w.get("doi"))
    s = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
    return bool(w.get("type") == "preprint" or PRE.match(d) or SERIES.search(s))


def met(w):
    """登记的是 arXiv 的 DOI，其实已经正式发表了：NeurIPS、ICML、ICLR、JMLR 不给论文编 DOI。"""
    l = w.get("primary_location") or {}
    s = l.get("source") or {}
    return bool(doi_of(w.get("doi")).startswith("10.48550/") and l.get("version") == "publishedVersion" and s.get("type") in ("conference", "journal") and w.get("type") != "preprint" and not SERIES.search(s.get("display_name") or ""))


def drop(w):
    """不是论文的记录（数据集、更正、会议摘要……）返回原因。"""
    t, s, b = plain(w.get("title")), ((w.get("primary_location") or {}).get("source") or {}), w.get("biblio") or {}
    if not t:
        return "没有题目"
    if w.get("is_paratext") or NOTPAPER.search(t):
        return "更正、点评、封面之类"
    if w["type"] not in KEEP:
        return {"dataset": "数据集", "dissertation": "学位论文", "erratum": "更正", "editorial": "社论", "book": "图书", "peer-review": "审稿意见"}.get(w["type"], w["type"])
    f, l = str(b.get("first_page") or ""), str(b.get("last_page") or "")
    refs = w.get("referenced_works") or w.get("referenced_works_count")
    if (re.fullmatch(r"\d+a", f) or (ABSTRACT_SRC.search(s.get("display_name") or "") and (f == l or not l) and not refs and not re.match(r"(?i)e\d", f)) or re.fullmatch(r"(?i)(s|a|c|p|lb)\d+(\.\d+)?", f) and not refs):
        return "会议摘要"
    if re.match(r"10\.(5281|6084|5061|17632|2210|3410)/", doi_of(w.get("doi"))):
        return "数据集或转存副本"
    L = [x.get("landing_page_url") or "" for x in w.get("locations") or []]
    if L and not w.get("doi") and all("jglobal.jst.go.jp" in u for u in L) and re.search(r"[\u3040-\u30ff]", t) and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s.get("display_name") or ""):
        return "日文题录（把别处发表的论文译成日文登记的，不是另一篇论文）"
    return ""


def places(w):
    """论文库登记的、能去下载的地址。网页地址本身就是 PDF 的（《财经研究》等期刊的官网）常常没标成公开，也去试：more 表示这种。"""
    out, i = [], ax(w)
    for l in w.get("locations") or []:
        u, f = l.get("landing_page_url") or "", l.get("pdf_url")
        more = not f and bool(re.search(r"(?i)\.pdf($|[?#])|arxiv\.org/pdf/", u))
        if f or l.get("is_oa") or more:
            out.append(dict(pdf=f or (u if more else None), page=u or None, oa=l.get("is_oa"), ver=l.get("version") or "", lic=l.get("license") or "", more=more))
    if i and not any("arxiv.org/" in (l["pdf"] or "") for l in out):
        out.append(dict(pdf="https://arxiv.org/pdf/" + i, page="https://arxiv.org/abs/" + i, oa=True, ver="submittedVersion", lic="", more=False))
    return out


FEW = set("of the and in for on by with from to an at is are as via using its their into during between through".split())


@functools.lru_cache(maxsize=20000)
def bag(t):
    """题目里的实词，和里面的数字。"""
    return frozenset(x for x in words(t) if x not in FEW), frozenset(re.findall(r"\d+(?:\.\d+)*", plain(t)))


def akin(a, b, df={}, N=2):
    """两个题目有多像（0 = 不像）。虚词不算；编号、数字对不上的（Nav1.5 和 Nav1.2）是两篇。
    df、N：每个词在多少篇的题目里出现过、一共多少篇。同一个团队的题目里常有的词（「某某的结构基础」）分量轻，少见的词分量重。"""
    (x, n), (y, m) = bag(a or ""), bag(b or "")
    both = x & y
    if min(len(x), len(y)) < 3 or len(both) < .5 * min(len(x), len(y)) or n and m and not (n <= m or m <= n):
        return 0
    k, p, q = (sum(math.log(1 + N / max(1, df.get(t, 1) - (t in both))) for t in z) for z in (both, x, y))
    return k / min(p, q) + k / max(p, q) if k >= .7 * min(p, q) and k >= .5 * max(p, q) else 0


def crew(w):
    """每位作者的几种写法：编号，姓加名的第一个字母（姓在前、名在前都算）。"""
    L = [(a["author"].get("id"), words(a.get("raw_author_name") or a["author"].get("display_name"), 1)) for a in w["authorships"]]
    return [({i} if i else set()) | ({t[-1] + t[0][0], t[0] + t[-1][0]} if t else set()) for i, t in L]


def same(w, v, df={}, N=2):
    """题目改过的预印本 w 和正式发表的 v 是不是同一篇，有多像（0 = 不是）：题目很像，预印本在前、相差不到 3 年，最后一位作者相同，六成以上的作者相同。"""
    s = akin(w["title"], v["title"], df, N)
    if not s or abs((v["publication_year"] or 0) - (w["publication_year"] or 0)) > 3 or (w.get("publication_date") or "")[:7] > (v.get("publication_date") or "9")[:7]:
        return 0
    a, b = crew(w), crew(v)
    return s if a and b and a[-1] & b[-1] and sum(any(x & y for y in b) for x in a) >= .6 * min(len(a), len(b)) else 0


def merge(W, att, E, all_roles, say, role=role, drop=drop, apart=None):
    """把确认和待核的记录合并成一篇篇论文：预印本并入正式版，重复的合并。role：怎么从论文库的登记看作者类型（按机构下载时换一种看法）。
    drop：哪些不算论文（用户在清单里点了名的，放宽一些）。apart：题目一样、却不是同一篇的，靠它分开（「引言」「深度学习」这样的题目，不同的人都写过）；写了它，说明这些是用户点名要的，题目不一样的一律不并。"""
    rows, other = [], []
    for k, (i, st, why) in att.items():
        w = W[k]
        if st == "排除":
            if i is not None and why != "只有名字一样" and not drop(w):
                other.append((w, i, st, "多半是同名的人：" + why))
            continue
        d = drop(w)
        (other.append((w, i, st, d)) if d else rows.append((w, i, st, why)))
    G, X = collections.defaultdict(list), {}
    for x in rows:
        G[flat(x[0]["title"])[:140] + (apart(x[0]) if apart else "")].append(x)
    groups = list(G.values())
    pub, pre = ([g for g in groups if any(not is_pre(x[0]) for x in g) is v] for v in (True, False))
    for g in pub + pre:
        for x in g:
            X.setdefault(ax(x[0]), g)
    for g in list(pre):                                 # 只有预印本的：和别的记录是同一个 arXiv 编号，就是同一篇（几个版本的题目可以不同）
        h = next((X[ax(x[0])] for x in g if ax(x[0]) and X[ax(x[0])] is not g), None)
        if h:
            h.extend(g)
            X.update({k: h for k, v in X.items() if v is g})
            groups.remove(g)
            pre.remove(g)
    df = collections.Counter(t for g in groups for t in bag(g[0][0]["title"] or "")[0])
    for g in pre:                                       # 预印本换过题目
        tw = {x[0].get("twin") for x in g} - {None, ""}
        h = next((h for h in pub if tw and tw & {doi_of(x[0].get("doi")) for x in h}), None)      # 登记了正式发表的 DOI
        if not h and not tw and not apart and not any(met(x[0]) for x in g):      # 没有登记的，看题目、作者、日期，挑最像的那一篇；拿不准就不并（多下一份，好过漏掉一篇）
            h = max(((same(g[0][0], next(x[0] for x in h if not is_pre(x[0])), df, len(groups)), -k, h) for k, h in enumerate(pub)), key=lambda t: t[:2], default=(0, 0, None))
            h = h[2] if h[0] else None
        if h:
            h.extend(g)
            groups.remove(g)
    out = []
    for g in groups:
        formal = [x for x in g if not is_pre(x[0])] or [x for x in g if met(x[0])][:1]
        heads, seen = [], set()
        for x in sorted(formal or g[:1], key=lambda x: (not x[0].get("doi"), "ange." in (x[0].get("doi") or ""), -(len(x[0].get("referenced_works") or []) or x[0].get("referenced_works_count") or 0))):
            s = ((x[0].get("primary_location") or {}).get("source") or {})
            j = s.get("display_name") or ""
            if heads and (not j or j in seen or not x[0].get("doi") or "ange." in x[0]["doi"] or s.get("type") == "repository"):
                continue                                # 同一篇的重复记录；会议版和期刊版刊物不同，各算一篇
            seen.add(j)
            heads.append(x)
        for h in heads:
            w, i, st, why = h
            if w.get("publication_year") == NODATE:
                w = dict(w, publication_year=None, publication_date="")
            best = min(g, key=lambda x: {"确认": 0, "待核": 1}[x[2]])
            if best[2] == "确认" and st != "确认":
                st, why = "确认", best[3] + "（同一篇的另一条记录）"
            r, maybe = role(w, i)
            d, src = doi_of(w.get("doi")), ((w.get("primary_location") or {}).get("source") or {})
            x = E.get(d) or {}
            pre = [doi_of(y[0].get("doi")) for y in g if is_pre(y[0]) and y[0].get("doi")]
            locs = [l for y in ([h] + [z for z in g if z is not h and (is_pre(z[0]) or z in heads and len(heads) == 1)]) for l in places(y[0])]
            out.append(dict(title=plain(w["title"]), doi=d, kind=w.get("type") or "", journal=plain(src.get("display_name")) or ("预印本" if is_pre(w) else ""), issn=src.get("issn") or [], date=w.get("publication_date") or "", year=w.get("publication_year"),
                            is_pre=is_pre(w) and not formal, pre=pre, oa=tail(w["id"]), oa_all=[tail(y[0]["id"]) for y in g if (y[0].get("has_content") or {}).get("pdf")], pdf_all={tail(y[0]["id"]): is_pre(y[0]) for y in g},
                            pmid=tail((w.get("ids") or {}).get("pmid")) or x.get("pmid", ""), pmcid=next((p for p in [x.get("pmcid")] + [(E.get(q) or {}).get("pmcid") for q in pre] + [(re.search(r"PMC\d+", str((y[0].get("ids") or {}).get("pmcid"))) or [""])[0] for y in g] if p), ""),
                            free=bool((w.get("open_access") or {}).get("is_oa")), locs=locs, links=[(u.get("url"), u.get("documentStyle")) for u in (x.get("fullTextUrlList") or {}).get("fullTextUrl", []) if u.get("availabilityCode") in ("OA", "F")],
                            authors=[plain(a.get("raw_author_name") or a["author"].get("display_name")) for a in w["authorships"]][:200], me=i, nauth=len(w["authorships"]), many=many(w["authorships"]),
                            pages=_pages(w.get("biblio") or {}), units=[y["display_name"] for a in w["authorships"][i:i + 1] for y in a["institutions"]][:3], role=r, maybe=maybe, ncorr=sum(bool(a.get("is_corresponding")) for a in w["authorships"]), status=st, why=why,
                            src_id=[tail(src["id"])] if src.get("id") else [], cited=sum(y[0].get("cited_by_count") or 0 for y in ([h] + [z for z in g if z is not h and (is_pre(z[0]) or len(heads) == 1)])), book=plain((w.get("primary_location") or {}).get("raw_source_name")), oaret=any(y[0].get("is_retracted") for y in g), pulled=any(y[0].get("pulled") for y in g),
                            alt=list(dict.fromkeys(plain(y[0]["title"]) for y in g if flat(y[0]["title"]) != flat(w["title"])))[:3]))
    out.sort(key=lambda p: (p["date"] or "", p["title"]), reverse=True)
    for n, p in enumerate(out, 1):
        p["n"] = n
    return out, [dict(title=plain(w["title"]), doi=doi_of(w.get("doi")), kind=d, year=w.get("publication_year"), oa=tail(w["id"])) for w, i, st, d in other]


def _pages(b):
    a, z = re.sub(r"\D", "", str(b.get("first_page") or "")), re.sub(r"\D", "", str(b.get("last_page") or ""))
    return int(z) - int(a) + 1 if a and z and 0 <= int(z) - int(a) < 300 else 0


def mails(E, papers, me):
    """已确认论文里，本人署名那一栏登记的邮箱。"""
    out = set()
    for p in papers:
        x = E.get(p["doi"]) if p["status"] == "确认" else None
        for a in ((x or {}).get("authorList") or {}).get("author", []):
            if me.match(f"{a.get('firstName') or a.get('initials') or ''} {a.get('lastName') or ''}"):
                s = " ".join(y.get("affiliation") or "" for y in (a.get("authorAffiliationDetailsList") or {}).get("authorAffiliation", []))
                out |= {m.lower().rstrip(".") for m in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", s) if me.owns(m)}
    return sorted(out)


def fill(net, papers):
    """8.0 和以前列的目录里没有被引次数、撤稿标记、期刊编号：补上。50 篇合成一次问，一次一个额度。"""
    L = [p for p in papers if p.get("cited") is None and p.get("oa")]
    for i in range(0, len(L), 50):
        r = net.json(OA + "works", {"filter": "openalex:" + "|".join(p["oa"] for p in L[i:i + 50]), "select": "id,cited_by_count,is_retracted,primary_location", "per-page": 50}, days=7)
        W = {tail(w["id"]): w for w in (r or {}).get("results") or []}
        for p in L[i:i + 50]:
            w = W.get(p["oa"])
            if w:
                p.update(cited=w.get("cited_by_count") or 0, oaret=bool(w.get("is_retracted")), src_id=[tail(s["id"]) for s in [(w.get("primary_location") or {}).get("source") or {}] if s.get("id")])


def late(net, papers):
    """按机构下载时，目录里没有 PMC 编号：开始下载前给选中的论文补上（有它才能走 PMC 这条最稳的路）。"""
    L, E = [p for p in papers if p["doi"] and not p.get("ep")], {}
    enrich(net, [p["doi"] for p in L], E)
    for p in L:
        x = E.get(p["doi"]) or {}
        p["ep"] = 1
        p["pmid"] = p.get("pmid") or x.get("pmid", "")
        p["pmcid"] = p.get("pmcid") or x.get("pmcid") or ""
        if not p.get("links"):
            p["links"] = [(u.get("url"), u.get("documentStyle")) for u in (x.get("fullTextUrlList") or {}).get("fullTextUrl", []) if u.get("availabilityCode") in ("OA", "F")]
