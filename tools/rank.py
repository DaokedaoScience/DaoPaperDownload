# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""期刊档次（中科院分区）和影响因子。

中科院期刊分区表的规则：1 区 = 该领域前 5%，2 区 = 前 6%–20%，3 区 = 前 21%–50%，其余是 4 区。文件夹就照它分：4 区和没收录的归 others。
中科院文献情报中心 2026 年 3 月 27 日宣布不再更新这张表，2025 年版是最后一版，各高校现在也多用这一版认定。按顺序查：
中科院分区表（最新一版）→ 往年的中科院分区表（停刊、改名、后来没再收录的期刊）→ 新锐期刊分区表 → JCR 影响因子在本学科的名次 → CCF 推荐目录（计算机的会议和期刊）。
分区表有版权，所以这里一条分区数据都不内置：运行时去查第三方整理的公开表（ShowJCR），只在用户自己的电脑上用；用户可以放自己的表来覆盖，或者填自己的 easyScholar 密钥。
同样的查法另写了一份 JavaScript（cas.js），网页、Node、油猴脚本里都能单独用。"""
import csv, io, os, re, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
from common import HOME, flat, key, plain, read_json, write_json

NAME = {1: "Top5%（1区）", 2: "Top5%~20%（2区）", 3: "Top20%~50%（3区）", 4: "others"}
FORMER = {1: "Top5%", 2: "Top5%~20%", 3: "Top20%~50%"}      # 8.0 和以前的文件夹名
LETTER = {"A": 1, "B": 2, "C": 3, "D": 4}
DIR = os.path.join(HOME, "期刊")
SRC = ("https://raw.githubusercontent.com/hitfyd/ShowJCR/master/", "https://fastly.jsdelivr.net/gh/hitfyd/ShowJCR@master/", "https://cdn.jsdelivr.net/gh/hitfyd/ShowJCR@master/")
PATH = "中科院分区表及JCR原始数据文件/{}.csv"
ISSN = re.compile(r"\d{4}-\d{3}[\dXx]")
T = {}
LAST = 2025                                             # 中科院分区表的最后一版
FORMAT = 4                                              # 整理成的小表是什么格式：变了就重新下载
RULES = 5                                               # 分档的规则：变了，以前分好的重新分一遍


def grab(net, name):
    """取一张表。返回文字；这一年的表还没出返回 ''；连不上返回 None。"""
    for u in SRC:
        r = net.request(u + quote(PATH.format(name)), tries=1, timeout=90)
        if r is None:
            continue
        if r.status_code == 404:
            return ""
        if r.ok and b"<html" not in r.content[:300].lower() and b"," in r.content[:300]:
            return r.content.decode("utf-8-sig", "replace")
    return None


def newest(net, stem, tail, last=0):
    """最新一年的表：(文字, 年份)。已经停更的，最后一版是 last 年。"""
    y = time.localtime().tm_year
    for k in dict.fromkeys([y, y - 1, y - 2, y - 3] + [last] * bool(last)):
        t = grab(net, f"{stem}{k}{tail}")
        if t:
            return t, k
        if t is None:
            return None, 0
    return "", 0


def rows(text):
    R = list(csv.reader(io.StringIO(text or "")))
    if len(R) < 2:
        return []
    H = [c.strip() for c in R[0]]
    return [dict(zip(H, r)) for r in R[1:]]


def zone(s):
    m = re.match(r"\s*([1-4])", str(s or ""))
    return int(m.group(1)) if m else 0


def read_jif(text, src, out):
    """影响因子表（ShowJCR 的，或者用户自己从 JCR 导出的）：认表头里的 ISSN 列和影响因子列。"""
    R = list(csv.reader(io.StringIO(text)))
    head = next((i for i, r in enumerate(R[:10]) if any("ISSN" in c.upper() for c in r)), None)
    if head is None:
        return 0
    H = [c.strip() for c in R[head]]
    col = next((i for i, c in enumerate(H) if re.search(r"(?i)^(\d{4} )?(IF|JIF|影响因子|journal impact factor)\b|^IF\(|^\d{4} JIF$", c)), None)
    if col is None:
        return 0
    y, n, nm = re.search(r"20\d\d", H[col]), 0, next((i for i, c in enumerate(H) if re.fullmatch(r"(?i)(full )?journal( name| title)?|期刊(名称?|全称)?|刊名", c)), None)
    for r in R[head + 1:]:
        if len(r) > col and r[col].strip() not in ("", "N/A", "n/a"):
            if nm is not None and len(flat(r[nm])) >= 4:       # 刊名也记下来：改过名的、论文库没给刊号的，按刊名查
                out[flat(r[nm])] = [r[col].strip(), f"JCR {y.group(0)}" if y else "JCR", src]
            for i, c in enumerate(H):
                if "ISSN" in c.upper() and i < len(r) and ISSN.fullmatch(r[i].strip()):
                    out[r[i].strip().upper()] = [r[col].strip(), f"JCR {y.group(0)}" if y else "JCR", src]
                    n += 1
    return n


def build(net):
    """下载并整理成一张小表。"""
    jobs = {"xr": ("XR", "-UTF8"), "xc": ("XR", "Conferences-UTF8"), "fq": ("FQBJCR", "-UTF8", LAST), "jcr": ("JCR", "-UTF8"), "ccf": ("CCF", "-UTF8")}
    with ThreadPoolExecutor(5) as ex:
        fs = {k: ex.submit(newest, net, *v) for k, v in jobs.items()}
        G = {k: f.result() for k, f in fs.items()}
        ys = [y for y in range(G["fq"][1] - 1, G["fq"][1] - 5, -1)] if G["fq"][1] else []
        old = list(zip(ys, ex.map(lambda y: grab(net, f"FQBJCR{y}-UTF8"), ys)))
    out = dict(format=FORMAT, issn={}, name={}, ccf={}, conf=[], jif={}, src=[], when=time.time(), miss=["old"] * any(t is None for _, t in old) + [k for k, (t, y) in G.items() if t is None])

    def put(issns, names, k, lab, pri):
        """pri：0 中科院分区（最新一版），1 往年的中科院分区，2 新锐分区，3 JCR 名次。同一本刊物几张表都有时，用排在前面的表。"""
        for i in issns:
            i = (i or "").strip().upper()
            if ISSN.fullmatch(i):
                out["issn"].setdefault(i, [k, lab, pri])
        for n in names:
            n = flat(n)
            if len(n) >= 4:
                out["name"].setdefault(n, [k, lab, pri])

    def cas(t, y, pri, note=""):
        for r in rows(t):
            k = zone(r.get("大类分区"))
            if k:
                put((r.get("ISSN/EISSN") or r.get("ISSN") or "").split("/"), [r.get("Journal")], k, f"中科院分区表 {y} 年版{note}：{(r.get('大类') or '').strip()} {k} 区" + ("，Top 期刊" if r.get("Top") == "是" else ""), pri)
    t, y = G["fq"]
    cas(t, y, 0)
    if t:
        out["src"].append(f"中科院分区表 {y} 年版")
    for y, t in old:                                    # 从近到远：用最后一次收录它的那张表
        cas(t, y, 1, "（之后的版本没有收录）")
    t, y = G["xr"]
    for r in rows(t):
        z = sorted((zone(r.get(a)), r.get(b) or "") for a, b in (("大类新锐分区", "大类中文名"), ("大类2新锐分区", "大类2中文名")) if zone(r.get(a)))
        if z:
            put([r.get("ISSN"), r.get("EISSN")], [r.get("Journal"), r.get("刊名")], z[0][0], f"新锐期刊分区表 {y} 年版：{z[0][1]} {z[0][0]} 区" + ("，Top 期刊" if r.get("Top") == "Top" else ""), 2)
    if t:
        out["src"].append(f"新锐期刊分区表 {y} 年版")
    out["zones"], out["cas"] = bool(out["issn"]), bool(G["fq"][0])
    t, y = G["jcr"]
    if t:
        read_jif(t, "第三方整理表 ShowJCR", out["jif"])
        for r in rows(t):
            best = None
            for c, v in r.items():
                m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", v or "") if "Rank" in c else None
                if m and int(m.group(2)) and (best is None or int(m.group(1)) / int(m.group(2)) < best[0]):
                    best = (int(m.group(1)) / int(m.group(2)), m.group(0).strip())
            if best:
                put([r.get("ISSN"), r.get("EISSN")], [r.get("Journal")], 1 if best[0] <= .05 else 2 if best[0] <= .2 else 3 if best[0] <= .5 else 4, f"JCR {y}：影响因子在本学科排第 {best[1]}", 3)
        out["src"].append(f"JCR {y}")
    t, y = G["xc"]
    for r in rows(t):
        if zone(r.get("分区")):
            out["conf"].append([flat(r.get("Journal")), (r.get("会议缩写") or "").strip(), zone(r.get("分区")), f"新锐期刊分区表 {y}：计算机领域重要会议 {zone(r.get('分区'))} 区"])
    t, y = G["ccf"]
    for r in rows(t):
        k = {"A": 1, "B": 2, "C": 3}.get((r.get("CCF推荐类型") or " ")[0].upper())
        if not k:
            continue
        lab = f"CCF 推荐目录 {y}：{(r.get('CCF推荐类型') or '')[0]} 类"
        if "会议" in (r.get("CCF推荐类别（国际学术刊物/会议）") or ""):
            out["conf"].append([flat(r.get("Journal")), (r.get("刊物名称") or "").strip(), k, lab])
        elif len(flat(r.get("Journal"))) >= 4:
            out["ccf"][flat(r.get("Journal"))] = [k, lab]
    if t:
        out["src"].append(f"CCF 推荐目录 {y}")
    return out


def load(net=None, force=False):
    """载入分档表。30 天重新下载一次；没下全的第二天再试；连分区都没有的，每次用到都再试。"""
    if T and not force and (T.get("zones") or net is None):
        return T
    f = os.path.join(DIR, "分档.json")
    d = read_json(f) or {}
    age = time.time() - d.get("when", 0)
    if net is not None and (force or not d.get("issn") or age > 30 * 86400 or d.get("format") != FORMAT or d.get("miss") and age > 86400):
        new = build(net)
        if new["issn"] or not d.get("issn"):
            d = new
            if new["issn"] or new["jif"]:
                try:
                    write_json(f, d)
                except OSError:
                    pass
    T.clear()
    T.update(dict(issn={}, name={}, ccf={}, conf=[], jif={}, src=[], zones=False, cas=False), **d)
    for name, fn in (("影响因子.csv", lambda t: read_jif(t, "用户提供的 JCR 表", T["jif"])), ("期刊分档.csv", mine)):
        q = os.path.join(HOME, name)                    # 用户自己的表，优先
        if os.path.exists(q):
            try:
                with open(q, encoding="utf-8-sig", errors="replace") as fh:
                    fn(fh.read())
            except OSError:
                pass
    return T


def mine(text):
    """用户自己的分档表：每行「ISSN 或刊名,档次」，档次写 1–4、A–D 或 Top5% 这样的文件夹名。"""
    back = {v.lower(): k for d in (FORMER, NAME) for k, v in d.items()} | {f"{k}区": k for k in NAME}
    for r in csv.reader(io.StringIO(text)):
        if len(r) < 2:
            continue
        v = re.sub(r"\s", "", r[1])
        k = int(v) if v in "1234" and v else LETTER.get(v.upper()) or back.get(v.lower())
        if not k:
            continue
        a = r[0].strip()
        (T["issn"] if ISSN.fullmatch(a) else T["name"])[a.upper() if ISSN.fullmatch(a) else flat(a)] = [k, "照用户自己的分区表", -1]
        T["zones"] = T["cas"] = True


# 改过名的期刊：旧名 > 现在的名字。论文库里写的是发表时的刊名，分区表里只有现在的
RENAMED = """
Proceedings of the National Academy of Sciences > Proceedings of the National Academy of Sciences of the United States of America
Nature Structural Biology > Nature Structural & Molecular Biology
Angewandte Chemie > Angewandte Chemie International Edition
Chemistry & Biology > Cell Chemical Biology
Molecular Medicine Today > Trends in Molecular Medicine
European Journal of Biochemistry > FEBS Journal
Journal of Physics A Mathematical and General > Journal of Physics A Mathematical and Theoretical
Acta Crystallographica Section D Biological Crystallography > Acta Crystallographica Section D Structural Biology
Acta Crystallographica Section F Structural Biology and Crystallization Communications > Acta Crystallographica Section F Structural Biology Communications
Physical Review Special Topics - Accelerators and Beams > Physical Review Accelerators and Beams
Journal of Materials Chemistry > Journal of Materials Chemistry A
Journal of the Chemical Society Chemical Communications > Chemical Communications
Journal of the Chemical Society Dalton Transactions > Dalton Transactions
Journal of the Chemical Society Perkin Transactions 1 > Organic & Biomolecular Chemistry
Journal of the Chemical Society Faraday Transactions > Physical Chemistry Chemical Physics
Chinese Science Bulletin > Science Bulletin
Science in China Series A Mathematics > Science China Mathematics
Science in China Series B Chemistry > Science China Chemistry
Science in China Series C Life Sciences > Science China Life Sciences
Science in China Series D Earth Sciences > Science China Earth Sciences
Science in China Series E Technological Sciences > Science China Technological Sciences
Science in China Series F Information Sciences > Science China Information Sciences
Science in China Series G Physics Mechanics and Astronomy > Science China Physics Mechanics & Astronomy
Chinese Physics > Chinese Physics B
High Energy Physics and Nuclear Physics > Chinese Physics C
Frontiers of Physics in China > Frontiers of Physics
Acta Botanica Sinica > Journal of Integrative Plant Biology
Economics of Transition > Economics of Transition and Institutional Change
International Journal of Andrology > Andrology
Journal of Andrology > Andrology
Arthritis & Rheumatism > Arthritis & Rheumatology
Archives of Internal Medicine > JAMA Internal Medicine
Archives of General Psychiatry > JAMA Psychiatry
Archives of Neurology > JAMA Neurology
Archives of Surgery > JAMA Surgery
Archives of Dermatology > JAMA Dermatology
Archives of Ophthalmology > JAMA Ophthalmology
Archives of Pediatrics & Adolescent Medicine > JAMA Pediatrics
Archives of Otolaryngology-Head & Neck Surgery > JAMA Otolaryngology-Head & Neck Surgery
IEEE Transactions on Systems Man and Cybernetics Part A Systems and Humans > IEEE Transactions on Systems Man Cybernetics-Systems
IEEE Transactions on Systems Man and Cybernetics Part B Cybernetics > IEEE Transactions on Cybernetics
IEEE Transactions on Systems Man and Cybernetics Part C Applications and Reviews > IEEE Transactions on Human-Machine Systems
IEEE Transactions on Information Technology in Biomedicine > IEEE Journal of Biomedical and Health Informatics
"""


def _key(s):
    return flat(re.sub(r"(?i)\b(and|the)\b|&", " ", s))


OLD = {_key(a): b for a, b in (x.split(" > ") for x in RENAMED.strip().splitlines())}


def called(j):
    """这本期刊可能的刊名：原样的；改过名的，现在的刊名；「Physical review. D. Particles, fields…」就是 Physical Review D；论文库有时把两个刊名用斜线写在一起。返回 (刊名, 是不是换了名字)。"""
    X = j.split("/")
    for x in X if len({flat(x)[:12] for x in X}) == 1 else [j]:        # 斜线两边是同一本刊物才拆开，「Energy/Environment」不能当成 Energy
        m = re.match(r"(.{4,}?\b[A-Z])\b[\s.,:;-]+\S", x.strip())
        yield from ((b, flat(b) != flat(x)) for b in (x, OLD.get(_key(x)), m and re.sub(r"\W+", " ", m.group(1)).title()) if b)


def heir(j):
    """按刊号和刊名都查不到的：按改名以后的刊名查档次。"""
    for b, new in called(j):
        h = T.get("name", {}).get(flat(b))
        if h:
            return [h[0], h[1] + (f"（改过名，按现在的刊名 {b} 查）" if new else ""), h[2]]
    return None


FILL = "the|of|on|and|for|in|to|annual|international|conference|symposium|colloquium|meeting|proceedings|ieee|acm|cvf|siam|usenix|ifip|society"      # 会议名里可有可无的词
NTH = re.compile(r"(?i)\b(19|20)\d\d\b|\b\d+(st|nd|rd|th)\b|\b((twen|thir|for|fif|six|seven|eigh|nine)ty[- ]?)?(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|\w+teenth|\w+tieth)\b|\bcomputer society\b")

SIDE = re.compile(r"(?i)\b(workshops|companion|adjunct|findings|extended abstracts?|demonstrations?|demos?|posters?|tutorials?|doctoral|student research|shared tasks?)\b")      # 会议的附属论文集，不算主会
# 论文库、出版社写的会议名，和名录里的差得远：他们的写法 > 名录里的缩写
MEET = """
National Conference on Artificial Intelligence > AAAI
Adaptive Agents and Multi-Agents Systems > AAMAS
Conference on Learning Theory > COLT
Knowledge Discovery and Data Mining > SIGKDD
IEEE Conference on Virtual Reality and 3D User Interfaces > VR
IEEE International Conference on Software Maintenance > ICSME
Networked Systems Design and Implementation > NSDI
ACM/IEEE Conference on Supercomputing > SC
International Conference on Multimedia Retrieval > ICMR
Designing Interactive Systems Conference > DIS
European Conference on Speech Communication and Technology > INTERSPEECH
International Conference on Spoken Language Processing > INTERSPEECH
IEEE International Conference on Computer Design: VLSI in Computers and Processors > ICCD
Machine Learning and Knowledge Discovery in Databases > ECML-PKDD
Euro-Par Parallel Processing > Euro-Par
Research in Attacks, Intrusions, and Defenses > RAID
Theory of Cryptography > TCC
Static Analysis > SAS
Compiler Construction > CC
Formal Methods > FM
"""


def _bare(s):
    return re.sub(r"\([^)]*\)", " ", NTH.sub(" ", s))


def core(s):
    """会议名字里有分量的词：年份、届数、主办方、「国际会议」这些不算。"""
    return tuple(x for x in re.findall(r"[a-z0-9]+", _bare(s).lower()) if not re.fullmatch(FILL, x))


ALIAS = {flat(_bare(a)): b.lower() for a, b in (x.split(" > ") for x in MEET.strip().splitlines())}


def meet(j, book=""):
    """一篇会议论文的档次。论文库统一的会议名、论文集的原名（2016 IEEE Conference on … (CVPR)），哪个对得上都行；workshop、扩展摘要、Findings 不算主会。"""
    lncs = flat(j).startswith("lecturenotesin")         # 这套丛书里什么会都有，只看论文集的名字，而且要看得严一点：「Computer Vision」不一定是 ICCV
    said = lncs or re.search(r"(?i)\b(conference|symposium|colloquium|proceedings|workshop|meeting)\b|\([A-Z]", book)      # 看得出是会议的才算：专著也叫「Machine Learning」
    return None if SIDE.search(f"{j} {book}") else (not lncs and venue(j)) or (said and venue(book, lncs)) or None


def venue(j, strict=False):
    """会议在名录里的档次。名字要整个对得上（年份、届数、主办方不算），名字里含着另一个会议名字的不算；缩写相同的，名字也得说得通：好几个会议都叫 CCC。"""
    X = [x for x in j.split("/") if core(x)]
    s, pats = NTH.sub(" ", X[0] if len(X) > 1 and len({core(x) for x in X}) == 1 else j), {}      # 论文库有时把同一个名字写两遍：「A/Proceedings - A/Proceedings」
    a = ALIAS.get(flat(_bare(s)))
    if a and any(c[1].lower() == a for c in T.get("conf", [])):
        return next([k, lab] for _, abbr, k, lab in T["conf"] if abbr.lower() == a)
    ab = {y.strip().upper() for x in re.findall(r"\(([A-Za-z][A-Za-z&+\- ]{1,11})\)", s) for y in [x] + x.split("-")}      # NAACL-HLT 就是 NAACL
    caps = {x.lower() for x in re.findall(r"\b[A-Za-z]*[A-Z][a-z]*[A-Z][A-Za-z]*\b", s)} if s != s.upper() else set()
    t, w = re.findall(r"[a-z0-9]+", _bare(s).lower()), core(s)
    kind = {"conference", "symposium"} & set(t)
    for full, abbr, k, lab in T.get("conf", []):
        a = abbr.lower()
        if "workshop" in t and "workshop" not in full and a.upper() not in ab:
            continue
        own = tuple(x for x in w if x.rstrip("0123456789") != a)      # SC20 这样带年份的缩写也认
        same = bool(a) and (a.upper() in ab or len(own) < len(w))
        if not own:                                     # 只写了缩写
            if same and len(a) >= 3:
                return [k, lab]
            continue
        if len(a) >= 6 and (a.upper() in ab or a in caps and len(own) <= 3 and not a.startswith("sig")):
            return [k, lab]                             # 缩写够长，不会碰巧一样：Advances in Cryptology – CRYPTO 2018。SIGCOMM、SIGMOD 是主办方，它们办的会不止一个
        if strict and not same and len(own) < 3:
            continue
        if own not in pats:
            pats[own] = re.compile(f"(?:{FILL})*" + "".join(x + f"(?:{FILL})*" for x in own))
        if len(full) >= 12 and pats[own].fullmatch(full) and not (kind and any(x in full for x in ("conference", "symposium")) and not any(x in full for x in kind)) \
                or same and 3 * sum(x in full for x in own) >= 2 * len(own):
            return [k, lab]
    return None


def hits(p):
    """分区表里和这篇论文的期刊对得上的记录：先按刊号，再按刊名，都没有就按改名以后的刊名。"""
    j = p.get("journal") or ""
    n = flat(re.sub(r"\b(19|20)\d\d\b", "", j))
    L = [T["issn"][i.upper()] for i in p.get("issn") or [] if i.upper() in T.get("issn", {})] + [T["name"][x] for x in dict.fromkeys((n, flat(j))) if x in T.get("name", {})]
    return L or [h for h in [heir(j)] if h]


def cas(p):
    """这篇论文的期刊在中科院分区表里是几区：(1–4，查不到是 0, 说明)。最新一版里没有的（停刊、改名），用最后一次收录它的那一版。"""
    if p.get("is_pre"):
        return 0, "无（预印本，还没有发表在期刊上）"
    L = [h for h in hits(p) if h[2] <= 1]
    if not L:
        return 0, ("没查到是哪本期刊" if not p.get("journal") else "没查到（分区表没有下载成功）" if not T.get("cas") else "中科院分区表里没有这本期刊")
    k, s, pri = min(L, key=lambda h: h[2])
    m = re.match(r"中科院分区表 (\d{4} 年版)(（[^（）]*）)?：(.*?) ?[1-4] 区(，Top 期刊)?(（.*）)?$", s)
    return k, f"{k} 区（" + ("，".join(x for x in (m[3], m[1] + (m[2] or ""), (m[4] or "").strip("，"), (m[5] or "").strip("（）")) if x) if m else s) + "）"


def books(net, papers):
    """ECCV、MICCAI、CRYPTO 的论文集都叫 Lecture Notes in Computer Science：去 Crossref 查每一篇在哪一本里（Computer Vision – ECCV 2014）。40 篇合成一次问，不花额度。"""
    lncs = lambda s: flat(s).startswith("lecturenotesin")
    L = {p["doi"]: p for p in papers if p.get("doi") and "," not in p["doi"] and lncs(p.get("journal")) and (not p.get("book") or lncs(p["book"]))}
    K = [list(L)[i:i + 40] for i in range(0, min(len(L), 400), 40)]
    ask = lambda D: net.json("https://api.crossref.org/works", {"filter": ",".join("doi:" + d for d in D), "select": "DOI,container-title", "rows": 60}, days=30, tries=2, timeout=40)
    with ThreadPoolExecutor(3) as pool:
        for r in pool.map(ask, K):
            for m in ((r or {}).get("message") or {}).get("items", []):
                b = [plain(x) for x in m.get("container-title") or [] if not lncs(x)]
                if b and str(m.get("DOI")).lower() in L:
                    L[str(m["DOI"]).lower()]["book"] = b[-1]


def easy(net, papers):
    """分档以前，把公开表里查不到的补一补。用户填了自己的 easyScholar 密钥的：查不到中科院分区的期刊，再去那里问。一本期刊只问一次，记 90 天。"""
    books(net, papers)
    k, J = key("EASYSCHOLAR_KEY"), {}
    for p in papers if k else ():
        if p.get("journal") and not p.get("is_pre") and not cas(p)[0]:
            J[flat(p["journal"])] = p["journal"]
    for n, j in list(J.items())[:300]:
        r = net.json("https://www.easyscholar.cc/open/getPublicationRank", {"secretKey": k, "publicationName": j}, days=90, tries=2)
        a = (((r or {}).get("data") or {}).get("officialRank") or {}).get("all") or {}
        m = re.match(r"\s*(.*?)\s*([1-4])\s*区", str(a.get("sciUp") or a.get("sciBase") or ""))
        if m and len(n) >= 4:
            T["name"][n] = [int(m[2]), f"中科院分区（用你的密钥从 easyScholar 查到）：{m[1]} {m[2]} 区" + "，Top 期刊" * ("TOP" in str(a.get("sciUpTop")).upper()), 0]


def of(p):
    """一篇论文的档次：(1–4, 依据)。中科院分区表里有的，就照它；没有的看别的分区表和 CCF 目录（计算机的会议和期刊），取靠前的那个。"""
    if p.get("is_pre"):
        return 4, "预印本，还没有发表在期刊上"
    j, m = p.get("journal") or "", re.match(r"10\.4230/lipics\.([a-z]+)\.", p.get("doi") or "")      # LIPIcs 丛书的 DOI 里写着是哪个会：10.4230/lipics.icalp.2016.1
    n, z = flat(re.sub(r"\b(19|20)\d\d\b", "", j)), min(hits(p), key=lambda h: h[2], default=None)
    c = None if z and z[2] <= 1 else T.get("ccf", {}).get(n) or T.get("ccf", {}).get(flat(j)) or (venue(m[1]) if m else meet(j, p.get("book") or ""))
    if z and c:
        return (c[0], c[1]) if c[0] < z[0] else (z[0], z[1])
    if z or c:
        return (z or c)[0], (z or c)[1]
    if not T.get("zones"):
        return 4, "期刊分区表没下载成功，没法分档"
    return 4, "分区表里没有这本刊物" if j else "没查到是哪本刊物"


def grade(p):
    """给一篇论文分档，顺便记下它在中科院分区表里是几区。"""
    p["tier"], p["tier_why"] = of(p)
    p["zone"] = list(cas(p))


def stale(S):
    """这份结果的档次要重新算：当时分区表没下载成功，或者是旧版本照别的规则分的。"""
    return S.get("graded") is False or S.get("ranked") != RULES


def jif(p):
    if p.get("is_pre"):
        return "无（预印本）"
    for i in p.get("issn", []):
        if i.upper() in T.get("jif", {}):
            v, y, s = T["jif"][i.upper()]
            return f"{v}（{y}，{s}）"
    for b, new in called(p.get("journal") or ""):
        if flat(b) in T.get("jif", {}):
            v, y, s = T["jif"][flat(b)]
            return f"{v}（{y}，{s}" + f"；这本期刊现在叫 {b}" * new + "）"
    return "没查到（不在 JCR 表里）" if T.get("jif") else "没查到（影响因子表没下载成功）"


def basis():
    past = any(h[2] == 1 for h in T.get("issn", {}).values())
    return ("、".join(T.get("src") or []) + "、往年的中科院分区表" * past + "（第三方整理的公开表）") if T.get("src") else "没下载到"
