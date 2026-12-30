# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""下载正文：一条路不通换下一条，每个文件都验真；先拿到预印本就留着，继续找正式版。
只用正规来源。不绕过付费墙，不破解人机验证：碰到就停用那个网站，换别的来源。
一路上顺便记下「谁说这里有公开的全文」：脚本自己下不动的（网站要人机验证、拒绝脚本、连不上），最后把题目和网址列给用户，由用户自己去点。"""
import difflib, os, re, threading, time
from urllib.parse import quote, unquote, urljoin, urlparse
import pdfcheck
from common import HOME, MB, PIRATE, doi_of, flat, key, plain, read_json, words, write_json, rm

S3 = "https://s3.amazonaws.com/pmc-oa-opendata/"
RANK = {"正式版": 4, "扫描件，没法核对文字": 3, "版本待核": 2, "作者手稿": 2, "预印本": 1}
TEMP = re.compile(r"连不上|中断|没下完整|故障|暂时|停下")
SKIP = re.compile(r"(?i)(^|\.)(pubmed\.ncbi\.nlm\.nih\.gov|scholar\.google\.|researchgate\.net|academia\.edu|semanticscholar\.org|openalex\.org|altmetric\.com|wikipedia\.org|x-mol\.|xplorestaging\.ieee\.org)")
# 只有摘要、题录，或者要登录、要花钱才看得到全文的网站：这里的网址不算公开全文
ABSTRACT = re.compile(r"(?i)(^|\.)(ideas\.repec\.org|econpapers\.repec\.org|econbiz\.\w+|libkey\.io|mendeley\.com|aminer\.\w+|x-mol\.\w+|bohrium\.\w+|dp\.tech|scholar\.google\.[\w.]+|semanticscholar\.org|openalex\.org|scopus\.com|webof(science|knowledge)\.com"
                      r"|pubmed\.ncbi\.nlm\.nih\.gov|scilit\.\w+|dimensions\.ai|scite\.ai|altmetric\.com|wikipedia\.org|academia\.edu|cnki\.(net|com|com\.cn)|wanfangdata\.com(\.cn)?|cqvip\.com|jstor\.org|vlex\.com|deepdyve\.com|proquest\.com|ebsco(host)?\.com|worldcat\.org|jglobal\.jst\.go\.jp)$")
# 出版社自己的网站：要订阅的文章，网页上照样有「下载 PDF」的按钮。这里有没有公开，只看论文库和 Crossref 的登记
PAY = re.compile(r"(?i)(^|\.)(sciencedirect\.com|elsevier\.com|cell\.com|thelancet\.com|wiley\.com|springer(nature)?\.com|nature\.com|tandfonline\.com|sagepub\.com|acs\.org|rsc\.org|science(mag)?\.org|pnas\.org|oup\.com|cambridge\.org|ieee\.org|acm\.org|emerald\.com"
                 r"|degruyter(brill)?\.com|brill\.com|worldscientific\.com|iop\.org|aip\.org|aps\.org|annualreviews\.org|muse\.jhu\.edu|journals\.uchicago\.edu|informs\.org|karger\.com|thieme(-connect)?\.(com|de)|jamanetwork\.com|nejm\.org|bmj\.com|lww\.com|ahajournals\.org|royalsocietypublishing\.org|inderscience(online)?\.com|igi-global\.com)$")
SCIENCE = re.compile(r"10\.1126/(science|scisignal|scitranslmed|sciimmunol|scirobotics)\.")       # 这几种期刊官网写明：1997 年以来的研究论文，发表满一年后免费看，要先注册（也免费）
LOGIN = re.compile(r"(?i)(^|\.)ncpssd\.(cn|org)$")        # 国家哲学社会科学文献中心：全文免费，要先注册
FILE = re.compile(r"(?i)\.pdf($|[?#])|/pdf/|/bitstreams?/|viewcontent\.cgi|delivery\.cfm|/download(file)?(/|$|[?#])|/content/qt\w+")      # 看网址就知道是文件，不是网页
OPEN = re.compile(r"(?i)creativecommons\.org/(licenses|publicdomain)|elsevier\.com/open-access/userlicense|pnas\.org/.*licen|authorchoice|OA_License")      # Crossref 里登记的许可证：谁都能免费看全文的那几种
OFF = re.compile(r"没有可下载的 PDF|没有这个页面|不是(这一篇|全文)")       # 脚本打开看过：那里没有这篇的全文。其余的失败（要人机验证、拒绝脚本、连不上）是脚本下不动，不等于没有
SERVER = re.compile(r"(?i)(^|\.)((ar|bior|medr|chemr|psyar|socar|earthar|edar|engr|chinar?)xiv\.\w+|ssrn\.com|researchsquare\.com|preprints\.org|osf\.io|langtaosha\.org\.cn|nber\.org|iza\.org|cepr\.org|econstor\.eu|mpra\.ub\.uni-muenchen\.de)$")      # 预印本、工作论文的网站
MEET = re.compile(r"(?i)//(proceedings\.(mlr\.press|neurips\.cc|iclr\.cc)|papers\.n(eur)?ips\.cc|raw\.githubusercontent\.com/mlresearch|openaccess\.thecvf\.com|(ojs|cdn)\.aaai\.org|drops\.dagstuhl\.de|(www\.)?(aclanthology\.org|aclweb\.org/anthology|jmlr\.org|ijcai\.org|ecva\.net|cv-foundation\.org/openaccess|usenix\.org/system/files|roboticsproceedings\.org|isca-archive\.org|vldb\.org/pvldb))/")      # 会议自己的论文集网站：从这里下到的就是正式版，PDF 上不一定印着会议名
VER = {"publishedVersion": "正式版", "acceptedVersion": "作者手稿", "submittedVersion": "预印本"}
# DOI 开头 → 这家出版社的 PDF 地址
PUB = [("10.1038/", "https://www.nature.com/articles/{s}.pdf"), ("10.1126/", "https://www.science.org/doi/pdf/{d}?download=true"), ("10.1073/", "https://www.pnas.org/doi/pdf/{d}?download=true"),
       ("10.1002/", "https://onlinelibrary.wiley.com/doi/pdfdirect/{d}?download=true"), ("10.1111/", "https://onlinelibrary.wiley.com/doi/pdfdirect/{d}?download=true"), ("10.15252/", "https://www.embopress.org/doi/pdf/{d}?download=true"),
       ("10.1021/", "https://pubs.acs.org/doi/pdf/{d}?download=true"), ("10.1007/", "https://link.springer.com/content/pdf/{d}.pdf"), ("10.1186/", "https://link.springer.com/content/pdf/{d}.pdf"), ("10.1140/", "https://link.springer.com/content/pdf/{d}.pdf"),
       ("10.1080/", "https://www.tandfonline.com/doi/pdf/{d}?download=true"), ("10.1177/", "https://journals.sagepub.com/doi/pdf/{d}?download=true"), ("10.1146/", "https://www.annualreviews.org/doi/pdf/{d}"),
       ("10.1128/", "https://journals.asm.org/doi/pdf/{d}?download=true"), ("10.1088/", "https://iopscience.iop.org/article/{d}/pdf"), ("10.1098/", "https://royalsocietypublishing.org/doi/pdf/{d}"),
       ("10.1371/", "https://journals.plos.org/plosone/article/file?id={d}&type=printable"), ("10.3389/", "https://www.frontiersin.org/articles/{d}/pdf"), ("10.7554/elife.", "https://elifesciences.org/articles/{e}.pdf"),
       ("10.1101/20", "https://www.biorxiv.org/content/{d}.full.pdf"), ("10.1101/0", "https://www.biorxiv.org/content/{d}.full.pdf"), ("10.1101/1", "https://www.biorxiv.org/content/{d}.full.pdf"), ("10.64898/", "https://www.biorxiv.org/content/{d}.full.pdf"),
       ("10.48550/arxiv.", "https://arxiv.org/pdf/{a}")]
CELL = re.compile(r"(?i)^(cell|molecular cell|neuron|structure|immunity|cancer cell|cell (reports|metabolism|stem cell|host.*|chemical biology|systems|genomics).*|current biology|developmental cell|chem|joule|matter|med|one earth|iscience|trends in .*|the american journal of human genetics|biophysical journal|heliyon|patterns|stem cell reports|the lancet.*)$")


def pii(net, p):
    """Elsevier 的文章编号（从 Crossref 取）。"""
    if "pii" not in p:
        m = meta(net, p["doi"])
        a = [x for x in m.get("alternative-id", []) if re.fullmatch(r"S\d{15}[\dX]", x)] + [x for l in m.get("link", []) for x in re.findall(r"PII:(S\d{15}[\dX])", l.get("URL", ""))]
        p["pii"] = a[0] if a else ""
    return p["pii"]


def meta(net, doi):
    r = net.json("https://api.crossref.org/works/" + quote(doi, safe="/"), days=30) if doi else None
    return (r or {}).get("message") or {}


def arnumber(net, p):
    """IEEE 的文章编号（Crossref 登记的链接里带着）。"""
    if "arn" not in p:
        m = [x.group(1) for l in meta(net, p["doi"]).get("link", []) for x in [re.search(r"arnumber=(\d+)", l.get("URL", ""))] if x]
        p["arn"] = m[0] if m else ""
    return p["arn"]


def publisher(net, p, browser=False):
    """出版社的 PDF 地址。browser=True 时给浏览器用，一定返回一个能打开的网页。"""
    d = p["doi"]
    if d.startswith("10.1109/") and arnumber(net, p):   # IEEE：DOI 页面上没有 PDF 链接，要用文章编号
        return f"https://ieeexplore.ieee.org/stamp/stamp.jsp?tp=&arnumber={p['arn']}" if browser else f"https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber={p['arn']}&ref="
    if d.startswith("10.1016/") or d.startswith(("10.1074/", "10.1194/")):
        x = pii(net, p)
        if x and (CELL.match(p["journal"]) or not d.startswith("10.1016/")):
            y = f"S{x[1:5]}-{x[5:9]}({x[9:11]}){x[11:16]}-{x[16]}"
            host = "www.cell.com" if d.startswith("10.1016/") else "www.jbc.org"
            host = "www.thelancet.com" if p["journal"].lower().startswith("the lancet") else host
            return f"https://{host}/action/showPdf?pii={quote(y)}"
        if x:
            return f"https://www.sciencedirect.com/science/article/pii/{x}/pdfft?isDTMRedir=true&download=true"
    m = re.fullmatch(r"10\.18653/v1/([a-z]\d\d-\d{4}|\d{4}\.[\w-]+\.\d+)", d)
    if m:                                               # ACL、EMNLP、NAACL 这些会议：论文集网站全部公开，网址就是 DOI 的后半截，早年的编号第一个字母大写
        return f"https://aclanthology.org/{m[1][0].upper() + m[1][1:]}.pdf"
    for pre, u in PUB:
        if d.startswith(pre):
            return u.format(d=quote(d, safe="/.;()"), s=d.split("/", 1)[1], e=d.rsplit(".", 1)[-1], a=d.split("arxiv.", 1)[-1])
    return "https://doi.org/" + d if browser and d else ""


def official(net, p, u):
    """这个网址是不是出版社、会议自己放这篇 PDF 的地方（互联网档案馆存的那一份也算）：从那里下到的就是正式版，PDF 上印没印刊名都一样。"""
    u = re.sub(r"^https?://web\.archive\.org/web/\w+/", "", u)
    a, b = (urlparse(x).netloc.lower() for x in (u, publisher(net, p) if named(p) and not MEET.search(u) else ""))
    return not p["is_pre"] and "/am/pii/" not in u and bool(MEET.search(u) or b and a == b)      # /am/：Elsevier 公开的作者手稿


def named(p):
    """出版社给这篇编的 DOI。NeurIPS、ICLR 这些会议不编 DOI，登记的是 arXiv 的，不算。"""
    return "" if p["doi"].startswith("10.48550/") and not p["is_pre"] else p["doi"]


def page_of(net, p):
    """给人用的网址：浏览器打开就是正式版，要么直接是 PDF，要么是文章页面。"""
    d = p["doi"]
    if d.startswith("10.1109/") and arnumber(net, p):
        return "https://ieeexplore.ieee.org/document/" + p["arn"]
    u = publisher(net, p)
    if "www.sciencedirect.com" in u:                    # 直接开它的 PDF 地址容易出错，给文章页面，上面有「View PDF」
        return "https://www.sciencedirect.com/science/article/pii/" + p["pii"]
    return re.sub(r"\?download=true$", "", u).replace("/doi/pdfdirect/", "/doi/pdf/") or ("https://doi.org/" + d if d else "")


def licensed(net, doi):
    """按 Crossref 登记的许可证，出版社网站上现在公开的是哪个版本：正式版、作者手稿，或者 ''（没有公开）。没查成返回 None。"""
    m, out = meta(net, doi), ""
    if not m:
        return None
    for l in m.get("license") or []:
        u, k = l.get("URL") or "", l.get("content-version")
        if OPEN.search(u) and ((l.get("start") or {}).get("timestamp") or 0) / 1000 <= time.time():      # 有的要满半年、一年才公开：看日子到了没有
            if k != "am":
                return "正式版"
            if "elsevier.com" in u:
                out = "作者手稿"
    return out


def ssrn(u):
    """SSRN 的文章页面。它只给交了全文 PDF 的论文编 DOI；没有 DOI 的多半只有摘要，不算。"""
    m = re.search(r"10\.2139/ssrn\.(\d+)", u or "")
    return "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=" + m.group(1) if m else ""


def science(net, p):
    """Science 和它的几种子刊：1997 年以来、发表满一年的研究论文。综述、评论不在内：只有一两页、参考文献又少的是评论；研究论文有时纸版也只印一页摘要，参考文献却不少。"""
    old = time.strftime("%Y-%m-%d", time.localtime(time.time() - 366 * 86400))
    return bool(SCIENCE.match(p["doi"]) and "1997" <= (p["date"] or "")[:10] < old and p.get("kind", "article") == "article"
                and (p.get("pages", 0) not in (1, 2) or (meta(net, p["doi"]).get("reference-count") or 0) >= 20))


def spot(net, p, l, lic):
    """论文库登记为公开的一个位置 → 一条记录：v 版本、u 给人用的网址、by 谁说的、s 是不是有许可证作证、t 脚本试的是哪几个网址。靠不住的返回 None。lic：licensed() 的结果。"""
    u = l.get("pdf") or l.get("page") or ""
    h, d, ver, home = urlparse(u).netloc.lower(), named(p), VER.get(l.get("ver"), "全文"), publisher(net, p) if named(p) else ""
    t = [x for x in (l.get("pdf"), l.get("page")) if x]
    if not l.get("oa") or not h or PIRATE.search(h):
        return None
    m = re.search(r"(?i)ssrn\.com/.*?(?:abstract(?:_?id)?=|ssrn_id)(\d+)", u)
    if ssrn(u) or m:                                    # 只给了 SSRN 的网页：去 Crossref 看它有没有 DOI，没有的多半只有摘要
        y = ssrn(u) or (ssrn("10.2139/ssrn." + m.group(1)) if meta(net, "10.2139/ssrn." + m.group(1)) else "")
        return dict(v="预印本", u=y, by="SSRN", s=True, t=t) if y else None
    dx, own = h in ("doi.org", "dx.doi.org"), l in p["locs"] or l.get("live")      # own：OpenAlex、Unpaywall 现在的登记。别家的登记多半是从它们那里抄来的旧数据
    tail, v = d.split("/", 1)[-1], re.sub(r"[()\-]", "", unquote(u))
    if d and (doi_of(unquote(u)) == d if dx else len(tail) > 5 and tail in unquote(u).lower() or bool(p.get("pii")) and p["pii"] in v or own and ver == "正式版" and bool(PAY.search(h) or h == urlparse(home).netloc)):
        # 就是这篇自己的出版社网站（同一个网站上的更正、别的文章不算）
        if "/article/am/pii/" in u:                     # Elsevier 放出来的作者手稿
            return dict(v="作者手稿", u=u, by="出版社公开的作者手稿", s=lic == "作者手稿", t=t)
        good = lic == "正式版" or bool(re.match(r"cc|public-domain|pd", l.get("lic") or ""))
        if not good and (not own or lic == "" and d.startswith("10.1016/")):             # Elsevier 家公开的都在 Crossref 登记了许可证：没登记的，多半只是临时开放过
            return None
        return dict(v="正式版", u=page_of(net, p) if good else l.get("pdf") or page_of(net, p), by="出版社公开（有许可证）" if good else "论文库登记为公开", s=good, t=t + [home, "https://doi.org/" + d])
    if PAY.search(h) or ABSTRACT.search(h) or home and h == urlparse(home).netloc or "ncbi.nlm.nih.gov" in h or "europepmc.org" in h:
        return None                                     # 别家出版社网站上的同题记录多半是会议摘要；PMC 另外单独记
    if dx and VER.get(l.get("ver")) != "预印本" and not pdfcheck.PRE.search(doi_of(unquote(u))):
        return None                                     # 另一个 DOI，又看不出是预印本：可能是数据、章节、会议摘要
    if ver != "正式版" and re.search(r"xiv\.\w+$|(^|\.)(researchsquare\.com|preprints\.org)$", h):
        ver = "预印本"                                  # 预印本网站上的就是预印本，不管论文库写的是什么
    elif ver == "预印本" and not SERVER.search(h) and not pdfcheck.PRE.search(u):
        ver = "版本不明"                                # 论文库不知道是哪个版本时也写成 submittedVersion：机构库、小期刊自己的网页常常这样
    return dict(v=ver, u=u, by="论文库登记为公开", s=False, t=t)


def by_hand(p):
    """脚本没拿到，可是普通人用浏览器就能免费拿到全文的：挑一个最好的网址。没有就返回 None。要订阅的、只有摘要的都不算。"""
    saw, L = p.get("saw") or {}, []
    for i, e in enumerate(p.get("pub") or []):
        W, u = [saw[x] for x in e["t"] if x in saw], e["u"]
        if not e["s"] and (any("要订阅或登录" in w for w in W) or W and all(OFF.search(w) for w in W)):
            continue                                    # 脚本打开看过，不是那么回事
        if p.get("file") and any(w.startswith("拿到") for w in W):
            continue                                    # 脚本已经从这里下到了：手上的不比它差
        if e["s"] and W and all(OFF.search(w) for w in W):
            if e["v"] != "正式版" or not p["doi"]:
                continue
            u = "https://doi.org/" + p["doi"]           # 有许可证作证，只是网址变了或者网页要靠点按钮：给文章页面
        L.append((1.5 if e.get("login") else {"正式版": 0 if e["s"] else 2, "作者手稿": 3, "预印本": 5}.get(e["v"], 1 if e["by"] == "PMC" else 4), i, dict(ver=e["v"], url=u, by=e["by"], login=bool(e.get("login")))))
    L += [(2, 99, dict(ver="全文", url=u, by="网页搜索", login=bool(LOGIN.search(urlparse(u).netloc)))) for u in p.get("said") or []]
    return min(L, key=lambda x: x[:2])[2] if L else None


def same(p, title, names):
    """是不是同一篇论文的另一个版本：题目一样（或只差一两个词），作者至少一半对得上。"""
    a, b, v, w = flat(p["title"]), flat(title), words(p["title"]), words(title)
    if SIDE.match(title or "") and not SIDE.match(p["title"]):
        return False
    if a[:120] != b[:120] and (min(len(v), len(w)) < 4 or difflib.SequenceMatcher(None, v, w, autojunk=False).ratio() < .9):
        return False

    def forms(n):                                       # 「Xiao-Ming Zhang」「Zhang Xiaoming」「X. Zhang」都认
        t = words(n, 1)
        return {"".join(t), "".join(t[-1:] + t[:-1]), "".join(t[1:] + t[:1]), t[0][0] + t[-1], t[-1][0] + t[0]} if t else {flat(n)}
    A, B = [forms(n) for n in p["authors"][:12]], [forms(n) for n in names]
    return bool(A and B) and sum(any(x & y for y in B) for x in A) >= .5 * len(A)


LOOK = threading.Lock()
SIDE = re.compile(r"(?i)\W*((publisher|author)('s)? )?(correction|erratum|corrigendum|retraction|comments? on|reply to|response to|(replication )?data for|supplement)")


def elsewhere(net, p, ctx):
    """同一篇论文的其它版本（工作论文、预印本、机构库里的手稿）：论文库没把它们和正式版连在一起，按题目再找一遍。返回一组位置，格式和 p["locs"] 一样。"""
    import works
    out = []
    if len(flat(p["title"])) < 25:
        return out
    r = net.json("https://api.crossref.org/works", {"query.bibliographic": p["title"][:300], "filter": "type:posted-content,type:report,type:report-component", "rows": 6, "select": "DOI,title,author"}, days=15, tries=2)
    for x in ((r or {}).get("message") or {}).get("items") or []:
        d = (x.get("DOI") or "").lower()
        if d and d != p["doi"] and same(p, plain((x.get("title") or [""])[0]), [f"{a.get('given', '')} {a.get('family') or a.get('name') or ''}" for a in x.get("author") or []]):
            out.append(dict(pdf="", page="https://doi.org/" + d, oa=True, ver="submittedVersion", lic=""))
    with LOOK:                                          # 按题目搜 OpenAlex 一次要扣 10 个额度（没密钥时一天 1000 个），实测又很少搜得到新的：一次任务最多搜 10 篇，额度不多了就不搜
        ok = ctx.setdefault("look", 0) < 10 and int(float(net.quota or 1000)) >= 300
        ctx["look"] += ok
    if ok:
        q = re.sub(r"\s+", " ", re.sub(r"[^\w\s\-]", " ", re.sub(r"['’]s\b", "", p["title"]))).strip()
        r = net.json("https://api.openalex.org/works", {"filter": "title.search:" + q, "per-page": 10, "select": "id,doi,title,authorships,locations"}, days=15, tries=2)
        for w in (r or {}).get("results") or []:
            if w["id"].rsplit("/", 1)[-1] not in p["pdf_all"] and same(p, plain(w["title"]), [a.get("raw_author_name") or a["author"].get("display_name") or "" for a in w.get("authorships") or []]):
                out += [l for l in works.places(w) if not (l["more"] and PAY.search(urlparse(l["pdf"]).netloc.lower()))]
    return out


def s3_list(net, p):
    """PMC 云端数据集里这篇的全部文件（最新一版）：[(文件名, 大小, 网址)]。"""
    if not p.get("pmcid"):
        return []
    if "s3" not in p:
        r = net.request(f"{S3}?list-type=2&prefix={p['pmcid']}.&max-keys=1000")
        if r is None or not r.ok:
            return []
        L = [(k, int(z)) for k, z in re.findall(r"<Key>([^<]+)</Key>.*?<Size>(\d+)</Size>", r.text)]
        v = max((int(k.split("/")[0].split(".")[1]) for k, _ in L if re.match(r"PMC\d+\.\d+/", k)), default=0)
        p["s3"] = [[k.split("/", 1)[1], z, S3 + quote(k)] for k, z in L if k.startswith(f"{p['pmcid']}.{v}/")]
    return p["s3"]


def s2_batch(net, papers, done=None):
    """Semantic Scholar：一次问完所有论文的公开 PDF 地址。done：问成了的 DOI 记进这个集合。"""
    out, ds = {}, [p["doi"] for p in papers if p["doi"]]
    h = {"x-api-key": key("S2_API_KEY")} if key("S2_API_KEY") else {}
    for i in range(0, len(ds), 400):
        r = net.json("https://api.semanticscholar.org/graph/v1/paper/batch?fields=externalIds,openAccessPdf", data={"ids": ["DOI:" + d for d in ds[i:i + 400]]}, days=10, headers=h, tries=6)
        if r is not None and done is not None:
            done.update(ds[i:i + 400])
        for d, x in zip(ds[i:i + 400], r or []):
            if x:
                out[d] = ((x.get("openAccessPdf") or {}).get("url") or "", (x.get("externalIds") or {}).get("ArXiv") or "")
    return out


def core_batch(net, papers, done=None):
    """CORE（各国机构库）：30 篇合成一次问。没密钥时每分钟只让问 10 次，一篇一篇问会排长队。done：问成了的 DOI 记进这个集合。"""
    out, ds = {}, [p["doi"] for p in papers if p["doi"] and '"' not in p["doi"]]
    h = {"Authorization": "Bearer " + key("CORE_API_KEY")} if key("CORE_API_KEY") else {}
    for i in range(0, len(ds), 30):
        r = net.json("https://api.core.ac.uk/v3/search/works", {"q": " OR ".join(f'doi:"{d}"' for d in ds[i:i + 30]), "limit": 100}, days=15, headers=h, tries=2, timeout=60)
        if r is not None and done is not None:
            done.update(ds[i:i + 30])
        for x in (r or {}).get("results", []) or []:
            out.setdefault((x.get("doi") or "").lower(), []).extend(u for u in [x.get("downloadUrl")] + (x.get("sourceFulltextUrls") or []) if u)
    return out


def arxiv_batch(net, papers, done=None):
    """arXiv：按题目找预印本，8 篇合成一次问。它每 3 秒只让问一次、回得也慢，一篇一篇问会排很长的队。结果按题目记：{题目（压平）: arXiv 编号}。"""
    out, L = {}, [p for p in papers if len(flat(p["title"])) >= 25]
    for i in range(0, len(L), 8):
        g = {flat(p["title"])[:80]: p for p in L[i:i + 8]}
        q = " OR ".join('ti:"' + re.sub(r'[^\w\s\-]', " ", p["title"])[:180].strip() + '"' for p in g.values())
        t = net.text("https://export.arxiv.org/api/query", {"search_query": q, "max_results": 3 * len(g)}, tries=2, days=7, timeout=45)[0]
        if not t:
            continue
        if done is not None:
            done.update(g)
        for m in re.finditer(r"(?s)<entry>.*?<id>https?://arxiv\.org/abs/([^<]+)</id>.*?<title>(.*?)</title>", t):
            k = flat(m.group(2))[:80]
            if k in g and flat(m.group(2)) == flat(g[k]["title"]):
                out[k] = m.group(1)
    return out


def arx(u):
    """arXiv 网址里的论文编号（不带第几版）。不是 arXiv 的返回空。"""
    m = re.search(r"arxiv\.org/(?:pdf|abs)/((?:[a-z\-]+(?:\.[A-Z]{2})?/)?\d[\d.]*\d)", u or "")
    return m.group(1) if m else ""


def card(net, i):
    """arXiv 自己的登记：(题目, 各位作者, 正式发表的 DOI)。先看论文的网页，打不开再问接口（它常常限流）；都没问成返回 None。"""
    t = net.text("https://arxiv.org/abs/" + i, days=30)[0] or ""
    g = lambda k: [plain(x) for x in re.findall(rf'<meta name="citation_{k}" content="([^"]*)"', t)]
    if g("title"):
        return g("title")[0], g("author"), doi_of((g("doi") or [""])[0])
    x = re.search(r"(?s)<entry>(.*?)</entry>", net.text("https://export.arxiv.org/api/query", {"id_list": i}, tries=2, days=30, timeout=45)[0])
    g = lambda k: [plain(t) for t in re.findall(rf"(?s)<{k}\b[^>]*>(.*?)</{k}>", x.group(1))]
    return ((g("title") or [""])[0], g("name"), doi_of((g("arxiv:doi") or [""])[0])) if x else None


def renamed(net, p, u):
    """arXiv 版下到了，题目却对不上：看 arXiv 自己的登记。登记的正式发表 DOI 就是这一篇；论文库说是同一篇、作者名单也一样；第一版的题目就是这个：都是后来改了题目。返回 arXiv 上现在的题目，不是同一篇返回空，没问成返回 None。"""
    i = arx(u)
    c = card(net, i) if i else ("", [], "")
    if not c or not c[0]:
        return c and ""
    title, B, d = c
    if d and named(p) and not p["is_pre"]:
        return title if d == p["doi"] or d in (p.get("pre") or []) else ""
    A, B = [set(words(a)) for a in p.get("authors") or []], [set(words(a)) for a in B]
    a, b = set(words(title)), set(words(p["title"]))
    same = len(A) >= 2 and len(A) == len(B) and sum(any(m & n for m in A) for n in B) >= .8 * len(B) and len(a & b) >= .4 * min(len(a), len(b))
    if same and any(i in f"{l['pdf']} {l['page']}" for l in p["locs"]):
        return title
    c = card(net, i + "v1")
    return c and (title if flat(c[0]) == flat(p["title"]) else "")


def brave(net, q):
    """网页搜索（要自己的 Brave 密钥，没有就交给 AI 搜）。"""
    k = key("BRAVE_API_KEY")
    r = net.json("https://api.search.brave.com/res/v1/web/search", {"q": q[:390], "count": 10}, headers={"X-Subscription-Token": k}, days=30) if k else None
    return [x["url"] for x in ((r or {}).get("web") or {}).get("results", [])]


def openalex_ok(used=0):
    """OpenAlex 缓存 PDF：每把免费密钥一天约 100 篇，用到 95 篇就停。"""
    f = os.path.join(HOME, "用量.json")
    d, day = read_json(f, {}) or {}, time.strftime("%Y-%m-%d")
    n = d.get("oa", 0) if d.get("day") == day else 0
    if used:
        write_json(f, {"day": day, "oa": n + used})
    return bool(key("OPENALEX_API_KEY")) and n < 95


OLOCK = threading.Lock()


def chain(net, p, ctx, best, pub, saw):
    """按顺序给出 (渠道, 网址, 请求头)。best() 返回目前手上最好的版本，已有正式版就不会再往下走。
    pub：谁说哪里有公开的全文，一路记进去；saw：脚本试过的网址和结果。"""
    seen = set()

    def free(l):
        e = spot(net, p, l, lic) if l else None
        if e and e["u"] not in [x["u"] for x in pub]:
            pub.append(e)

    def new(ch, u, h=None):
        u = re.sub(r"(?i)^https?://openreview\.net/forum\?(?:.*&)?id=([\w-]+).*", r"https://openreview.net/pdf?id=\1", (u or "").strip())      # ICLR 的论文在这里：网页是脚本画的，直接要 PDF
        n = urlparse(u).netloc.lower()
        if n.endswith("europepmc.org") and "/api/" not in u:      # 它的网页要人机验证、下载接口不要：别因为网页把接口也停了
            return []
        if u.startswith("http") and u not in seen and not PIRATE.search(n) and not SKIP.search(n):
            seen.add(u)
            return [(ch, u, h)]
        return []
    d, lic, more = p["doi"], None, []
    for f, z, y in s3_list(net, p):
        if re.fullmatch(r"PMC\d+\.\d+\.pdf", f):
            yield from new("PMC 云端", y)
    order = {"publishedVersion": 0, "acceptedVersion": 1, "submittedVersion": 3}
    L = sorted((l for l in p["locs"] if l["pdf"] and not (l.get("more") and PAY.search(urlparse(l["pdf"]).netloc.lower()))), key=lambda l: order.get(l["ver"], 2))
    for l in L:
        if l["ver"] != "submittedVersion" and "ncbi.nlm.nih.gov" not in l["pdf"] and "europepmc.org" not in l["pdf"]:
            yield from new("开放获取地址", l["pdf"])
    u, ax = ctx["s2"].get(d, ("", ""))
    if u and "doi.org" not in u and "arxiv" not in u:
        yield from new("开放获取地址", u)
    for y, kind in p["links"]:
        if kind == "pdf" and "europepmc.org" not in y and "ncbi.nlm" not in y:
            yield from new("开放获取地址", y)
    if p["pmcid"]:                                      # PMC 的欧洲镜像
        yield from new("Europe PMC", "https://europepmc.org/api/getPdf?pmcid=" + p["pmcid"])
    if key("UNPAYWALL_EMAIL") and d:
        r = net.json("https://api.unpaywall.org/v2/" + quote(d, safe="/"), {"email": key("UNPAYWALL_EMAIL")}, days=15)
        for l in (r or {}).get("oa_locations") or []:
            yield from new("Unpaywall", l.get("url_for_pdf") or l.get("url"))
            more.append(dict(pdf=l.get("url_for_pdf"), page=l.get("url"), oa=True, ver=l.get("version"), lic=l.get("license"), live=True))
    if named(p) and not p["is_pre"]:
        home = publisher(net, p)
        yield from new("出版社网站", home)
        for l in meta(net, d).get("link", []):
            if "pdf" in l.get("content-type", "") or "pdf" in l.get("URL", "").lower():
                if "api.elsevier.com" not in l["URL"] and "api.wiley.com" not in l["URL"]:
                    yield from new("出版社网站", l["URL"])
        if not (home and net.dead(home)):               # 这家网站已经拦过脚本，就不再去敲门
            yield from new("出版社网站", "https://doi.org/" + d)
        if key("ELSEVIER_API_KEY") and d.startswith(("10.1016/", "10.1074/")):
            h = {"X-ELS-APIKey": key("ELSEVIER_API_KEY"), "Accept": "application/pdf"}
            if key("ELSEVIER_INSTTOKEN"):
                h["X-ELS-Insttoken"] = key("ELSEVIER_INSTTOKEN")
            yield from new("Elsevier 官方接口", "https://api.elsevier.com/content/article/doi/" + quote(d, safe="/"), h)
        if key("WILEY_TDM_TOKEN") and d.startswith(("10.1002/", "10.1111/")):
            yield from new("Wiley 官方接口", "https://api.wiley.com/onlinelibrary/tdm/v1/articles/" + quote(d, safe=""), {"Wiley-TDM-Client-Token": key("WILEY_TDM_TOKEN")})
    for l in p["locs"]:                                 # 论文库只登记了网页、没给 PDF 地址的公开论文：打开网页去找
        h = urlparse(l["page"] or "").netloc.lower()
        if l["oa"] and not l["pdf"] and h not in ("", "doi.org", "dx.doi.org") and not PAY.search(h) and not ABSTRACT.search(h) and not h.endswith(("ncbi.nlm.nih.gov", "europepmc.org", "ssrn.com")):
            yield from new("开放获取地址", l["page"])
    for i in p["oa_all"]:                               # 同一篇的正式版在前，预印本在后
        if not p["pdf_all"].get(i) or best() < 1:
            with OLOCK:
                ok = openalex_ok()
                if ok:
                    openalex_ok(1)
            if ok:
                yield from new("OpenAlex 缓存", f"https://content.openalex.org/works/{i}.pdf?api_key=" + key("OPENALEX_API_KEY"))
    T = flat(p["title"])
    for t, y in ctx["links"]:
        if len(T) >= 25 and T[:60] in t or d and d.split("/", 1)[1].replace("/", "") in y:
            yield from new("本人主页", y)
    if d:                                               # 各国机构库、大学库的汇总索引
        r = net.json("https://api.openaire.eu/graph/v2/researchProducts", {"pid": d}, days=15)
        for x in (r or {}).get("results", []) or []:
            for i in x.get("instances", []) or []:
                for y in i.get("urls") or []:
                    if "doi.org" not in y:
                        yield from new("机构库（OpenAIRE）", y)
                        more += [dict(page=y, oa=True)] * ((i.get("accessRight") or {}).get("label") == "OPEN")
        for y in ctx["core"].get(d, []):
            yield from new("机构库（CORE）", y)
            more.append(dict(pdf=y, oa=True))
        r = net.json("https://api.archives-ouvertes.fr/search/", {"q": f'doiId_s:"{d}"', "fl": "fileMain_s", "wt": "json"}, days=15, tries=2)
        for x in ((r or {}).get("response") or {}).get("docs", []):
            yield from new("机构库（HAL）", x.get("fileMain_s"))
            more.append(dict(pdf=x.get("fileMain_s"), oa=True))
    if p["free"] and best() < 4:                        # 本来就免费、只是网站拦脚本的：看互联网档案馆有没有存
        for y in [l["pdf"] for l in L if l["ver"] != "submittedVersion"][:2]:
            r = net.json("https://archive.org/wayback/available", {"url": y}, days=15)
            c = (((r or {}).get("archived_snapshots") or {}).get("closest") or {})
            if c.get("available"):
                yield from new("互联网档案馆", f"https://web.archive.org/web/{c['timestamp']}id_/{y}")
    # 走到这里还没有正式版：把说「这里有公开全文」的都记下来，脚本下不动的，最后请用户自己去点
    lic = licensed(net, d) if named(p) else None
    if lic == "正式版":
        pub.append(dict(v="正式版", u=page_of(net, p), by="出版社公开（有许可证）", s=True, t=[publisher(net, p), "https://doi.org/" + d]))
    elif lic and pii(net, p):
        free(dict(pdf="https://www.sciencedirect.com/science/article/am/pii/" + p["pii"], oa=True))
    if p["pmcid"]:
        pub.append(dict(v="全文", u=f"https://pmc.ncbi.nlm.nih.gov/articles/{p['pmcid']}/", by="PMC", s=True, t=[]))
    if science(net, p):
        pub.append(dict(v="正式版", u=page_of(net, p), by="Science 官网：满一年的研究论文注册后免费", s=True, t=[], login=True))
    for l in p["locs"] + more:
        free(l)
    for x, kind in [(u, "pdf")] * bool(u) + [tuple(x) for x in p["links"]]:
        free({"pdf" if kind == "pdf" else "page": x, "oa": True})
    if key("BRAVE_API_KEY") and best() < 4:
        for q in (f'"{p["title"]}" filetype:pdf', f'"{d}" pdf' if d else "", f'{p["title"]} {p["authors"][0] if p["authors"] else ""} {p["authors"][-1] if p["authors"] else ""} pdf'):
            for y in brave(net, q) if q else []:
                yield from new("全网搜索", y)
        p["searched"] = "脚本"
    if best() < 1:                                      # 还一无所有：预印本也要
        for l in L:
            if l["ver"] == "submittedVersion":
                yield from new("预印本", l["pdf"])
        if ax:
            yield from new("预印本", "https://arxiv.org/pdf/" + ax)
            pub.append(dict(v="预印本", u="https://arxiv.org/pdf/" + ax, by="arXiv", s=True, t=[]))
        for x in p["pre"] + ([d] if p["is_pre"] and d else []) + [r["id"].lower() for r in (meta(net, d).get("relation") or {}).get("has-preprint", []) if r.get("id-type") == "doi"]:
            y = publisher(net, dict(p, doi=x)) or "https://doi.org/" + x
            yield from new("预印本", y)
            pub.append(dict(v="预印本", u=ssrn(x) or "https://doi.org/" + x, by="预印本库", s=True, t=[y]))
        if d not in ctx["s2"] and not p["pre"] and not p["is_pre"]:     # Semantic Scholar 认识的论文，有没有 arXiv 版它已经说了；其余的按题目去 arXiv 找（开头成批问好的）
            a = ctx["arxiv"].get(T[:80])
            if a:
                yield from new("预印本", "https://arxiv.org/pdf/" + a)
                pub.append(dict(v="预印本", u="https://arxiv.org/pdf/" + a, by="arXiv", s=True, t=[]))
        if best() < 1 and not by_hand(dict(p, pub=pub, saw=saw)):           # 手上没有，也没有能请用户自己去下的：按题目再找一遍其它版本
            for l in elsewhere(net, p, ctx):
                yield from new("按题目找到的其它版本", l["pdf"] or l["page"])
                free(l)


def pdf_links(body, base):
    """落地页里的 PDF 地址（citation_pdf_url 是出版社专门写给检索系统看的）。"""
    m = re.findall(r'(?i)<meta[^>]+name=["\'](?:bepress_)?citation_pdf_url["\'][^>]+content=["\']([^"\']+)', body) + re.findall(r'(?i)<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\'](?:bepress_)?citation_pdf_url["\']', body)
    if not m:
        m = [u for u in re.findall(r'(?i)href=["\']([^"\']+?(?:\.pdf(?:\?[^"\']*)?|/pdf/?|/bitstreams?/[^"\']+/download|/viewcontent\.cgi\?[^"\']+|/article/(?:view|download)/[\w\-]+/[\w\-]+))["\']', body) if not re.search(r"(?i)suppl|_esm|supporting|policy|guide|instruction|checklist", u)][:3]
    # 很多期刊用 OJS 系统：/article/view/编号/pdf 打开还是网页，/article/download/编号/pdf 才是文件
    return list(dict.fromkeys(re.sub(r"(/article/)view(/[\w\-]+/[\w\-]+/?)$", r"\1download\2", urljoin(base, plain(u))) for u in m))[:3]


def tidy(s):
    """网址里的密钥不进记录。"""
    return re.sub(r"(api_key=)[^&]+", r"\1***", s)


def get(net, p, ctx, stage, only=None):
    """下载一篇。only：只试给定的网址（AI 或用户找到的）。结果写进 p：file、ver、src、url、tried；返回正文每页文字（没拿到返回 None）。"""
    os.makedirs(stage, exist_ok=True)
    out, tmp = os.path.join(stage, f"{p['n']}.pdf"), os.path.join(stage, f"{p['n']}_试.pdf")
    p["tried"], text = [t for t in p.get("tried", []) if not TEMP.search(t[2])][-30:], None
    have = RANK.get(p.get("ver"), 0) if p.get("file") else 0
    halt = ctx.get("halt") if only is None else None           # 用户叫停、或者这一段时间用完了：试完手上这个网址就放下
    went = (ctx.get("part") or {}).get(str(p["n"])) if only is None else None      # 这一趟里这篇已经试过的网址（上次被打断时记下的），接着做时跳过
    skip, pub = set(went or []), []
    saw = dict(p.get("saw") or {}) if went else {}      # 每个网址试出来的结果

    def test(ch, u, h, deep=True):
        nonlocal have, text
        host = urlparse(u).netloc
        why = net.dead(u)
        if not why:
            ok, info = net.save(u, tmp, 300 * MB, headers=h, pdf=True)
            if ok == "好":
                pages, m = pdfcheck.read(tmp)
                good, ver = pdfcheck.check(pages, p, m) if pages is not None else (False, m)
                moved = p.pop("moved", False)           # 预印本发表时改了题目
                old = renamed(net, p, u) if "arxiv.org/" in u and (moved is True or not good and "对不上" in ver) else ""
                if old and not good:
                    p["alt"] = [*(p.get("alt") or []), old]
                    good, ver = pdfcheck.check(pages, p, m)
                if good and ver == "版本待核":
                    ver = "预印本" if re.search(r"(^|\.)arxiv\.org$", host) else "正式版" if official(net, p, u) else ver
                if good:
                    if RANK[ver] > have:
                        os.replace(tmp, out)
                        have, text = RANK[ver], pages
                        p.update(file=out, ver=ver, src=ch, url=tidy(u), npage=len(pages), named=old or moved)
                    p["tried"].append([ch, host, "拿到" + ver])
                    saw[u] = "拿到" + ver
                    return
                why = ver if re.search("不是(这一篇|全文)", ver) else "不是这一篇：" + ver
                if old is None:
                    why = "题目对不上，arXiv 暂时没有回应，没能核对是不是改过题目"
            elif ok == "网页":
                body, final = info
                if re.search(r"(?i)supp|MediaObjects|mmc\d", body) and "doi.org" in u:
                    p["html"] = [final, body[:1_500_000]]
                L = [x for x in pdf_links(body, final) if x != u and not PIRATE.search(urlparse(x).netloc)] if deep else []
                for x in L:
                    test(ch, x, h, False)
                    if have >= 4:
                        return
                if L:                                   # 网页打开了，上面的 PDF 却下不动：这个网页的结果按 PDF 的算
                    saw[u] = next((saw[x] for x in L if not OFF.search(saw[x])), saw[L[-1]])
                    return
                bare = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>|<[^>]+>|\s+", "", body)
                why = "网页要用浏览器才打得开" if len(bare) < 200 else "网页上没有可下载的 PDF" + ("（要订阅或登录）" if re.search(r"(?i)(get|purchase|buy|institutional|subscri\w+|log ?in|sign ?in).{0,20}(access|article|pdf|to view)", body) else "")
            else:
                why = f"{info}" if ok == "失败" else "文件太大"
        saw[u] = why
        p["tried"].append([ch, host, why])
    at = {arx(p["url"]): "拿到" + p["ver"]} if have and p.get("url") else {}      # arXiv 上的同一篇，换几种网址都是一份：有结论了就不再去那里排队（它一次只许下一篇）
    for ch, u, h in [("全网搜索", u, None) for u in only if not PIRATE.search(urlparse(u).netloc)] if only is not None else chain(net, p, ctx, lambda: have, pub, saw):
        if u in skip:
            continue
        if only is None and arx(u) and at.get(arx(u)):
            saw[u] = at[arx(u)]
            continue
        if halt and halt():
            ctx["cut"].add(p["n"])
            break
        test(ch, u, h)
        if not TEMP.search(saw.get(u, "")):
            at[arx(u)] = saw.get(u)
        if went is not None:
            went.append(u)
        if have >= 4:
            break
    rm(tmp)
    if only is None:
        p["pub"], T = pub, {x for e in pub for x in e["t"]}
        p["saw"] = {k: v for k, v in saw.items() if k in T or p["n"] in ctx["cut"] or any(TEMP.search(x) for x in saw.values())}      # 中途停下的、碰到故障要再试的：试过的都留着，下次接着用
    else:
        ctx.setdefault("saw", {})[p["n"]] = saw
    seen, keep = set(), []
    for t in p["tried"]:
        if tuple(t) not in seen:
            seen.add(tuple(t))
            keep.append(t)
    p["tried"] = keep
    if text is None and p.get("file") and os.path.exists(p["file"]):
        text = pdfcheck.read(p["file"])[0]
    return text


def again(p, net, last=False):
    """值不值得再试一轮：失败原因是暂时的。最后一轮只试这次连通过的网站，一直连不上的不再等。"""
    return RANK.get(p.get("ver"), 0) < 4 and any(TEMP.search(t[2]) and (not last or t[1] in net.alive) for t in p.get("tried", []))
