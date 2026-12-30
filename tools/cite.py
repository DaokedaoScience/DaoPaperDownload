# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""不从人和机构出发，也能列出论文目录：照一份清单找；从一篇论文往外扩（它引用的、引用它的）；按主题找。

认一条参考文献：先认写着的编号（DOI、PMID、PMC、arXiv）；没有编号的，拿题目成批去 OpenAlex 查，再按卷号、页码、年份查，最后才一条一条问 Crossref（慢）。
查到的都要和清单里写的题目、作者、年份对过，对得上才算；对不上的一律列进「没认出来」，不猜。"""
import collections, difflib, hashlib, html, re, time, unicodedata
from urllib.parse import quote
from common import doi_of, flat, plain
from who import OA
import sheet, works

CR = "https://api.crossref.org/works"
MADE = "X"                                              # OpenAlex 里没有、照出版社的登记拼出来的记录，编号以它开头（OpenAlex 的编号以 W 开头）
CITES = 100                                             # 引用它的论文，默认取多少篇：热门论文被引几万次，不能全下
TOPIC = 30                                              # 按主题找，默认下多少篇


# ---------- 比较文字 ----------
HEAD = .9                                               # 只对上了主标题，副标题没写：先记着，实在没有更好的才算


def norm(s):
    """拿来比较的样子：小写、去掉重音和标签；标点留着。"""
    s = unicodedata.normalize("NFKD", plain(s).replace(sheet.SOFT, "")).lower()
    return "".join(c for c in s if not unicodedata.combining(c))


def low(s):
    """一个一个的词；汉字一个字算一个词。"""
    return re.findall(r"[a-z0-9\u0370-\u03ff]+|[\u4e00-\u9fff]", norm(s))


def han(s):
    return bool(re.search(r"[\u4e00-\u9fff]", s or ""))


def where(T, s):
    """这几个词连着出现在 s（norm 过的）的什么地方：词之间隔着什么标点、有没有空格都不管。"""
    return re.search(r"(?<![a-z0-9])" + r"[^a-z0-9\u4e00-\u9fff]*".join(map(re.escape, T)) + r"(?![a-z0-9])", s) if T else None


GREEK = {k: a[0] for a, b in (("alpha", "α"), ("beta", "β"), ("gamma", "γ"), ("delta", "δ"), ("epsilon", "ε"), ("kappa", "κ"), ("lambda", "λ"), ("mu", "μ"), ("omega", "ω"), ("theta", "θ")) for k in (a, b)}
SMALL = {"a", "an", "the", "of", "in", "on", "to", "for", "and", "or", "by", "at", "as", "is", "with", "from"}


def twin(x, y):
    """两个不一样的词，是不是同一个词的两种写法：单复数、英式和美式拼写、打错一个字母。
    开头几个字母必须一样：开头不同的，意思往往正相反（increase 和 decrease、male 和 female、supervised 和 unsupervised）。"""
    x, y = (re.sub("ph", "f", re.sub("ae|oe", "e", z)) for z in (x, y))
    if x == y or sorted(x) == sorted(y) and len(x) > 4:     # 字母都对，只是有两个写反了
        return True
    r = difflib.SequenceMatcher(None, x, y, autojunk=False).ratio()
    return x[:4] == y[:4] and r >= .65 or x[:1] == y[:1] and max(len(x), len(y)) < 5 and r >= .75


def slip(A, B):
    """两串词差的那几个，是不是只是拼写、空格、冠词的出入。换了、多了、少了一个实词，数字不一样，第一部分和第二部分，维生素 C 和维生素 D，都是另一篇。"""
    for op, a, b, c, d in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
        x, y = "".join(A[a:b]), "".join(B[c:d])
        if GREEK.get(x, x) == GREEK.get(y, y) or x in SMALL | {""} and y in SMALL | {""}:
            continue
        if han(x + y):
            if len({re.sub(r"[的地得与和及其之在对中了]", "", z) for z in (x, y)}) > 1:
                return False
        elif re.search(r"\d", x + y) or re.fullmatch(r"[ivx]*", x) and re.fullmatch(r"[ivx]*", y) or min(len(x), len(y)) < 3 or not twin(x, y):
            return False
    return True


def near(T, W):
    """题目（词）和一段文字（词）里最像的那一截有多像，0–1。0.9 以上才当成同一个题目。"""
    if len(T) < 3 or len(set(T) & set(W)) < .6 * len(set(T)):
        return 0
    k, m, best = len(T), difflib.SequenceMatcher(None, autojunk=False), (0, 0)
    m.set_seq2(" ".join(T))
    for i in range(max(1, len(W) - k + 1)):
        m.set_seq1(" ".join(W[i:i + k]))
        if m.real_quick_ratio() > best[0] and m.quick_ratio() > best[0]:
            best = max(best, (m.ratio(), i))
    if best[0] < .9:
        return best[0]
    return best[0] if any(slip(T, W[max(0, best[1] + a):best[1] + k + b]) for a in (0, 1, -1) for b in (0, 1, 2, -1)) else .89      # 有的词一处分开写、一处连着写，长短会差一两个词


def alike(a, b):
    """两个题目是不是同一个：一样，或者只差一两个字，或者其中一个没写副标题。"""
    A, B = low(a), low(b)
    if not A or not B:
        return 0
    if "".join(A) == "".join(B):
        return 1
    r = difflib.SequenceMatcher(None, " ".join(A), " ".join(B), autojunk=False).ratio()
    if r > .9:
        return r if slip(A, B) else .89
    (s, S), (l, L) = sorted(((a, A), (b, B)), key=lambda x: len(x[1]))
    m = where(S, norm(l))
    return HEAD if len(S) >= 4 and m and not m.start() and re.match(r"\s*[:：.?？—–\-(（]", norm(l)[m.end():]) else min(r, .89)


def surname(n):
    """一位作者可能的姓（词的集合）。「Jumper, John」「John Jumper」「Zhang San」都认：前后两头都算。"""
    T = low(n.split(",")[0]) if "," in n else low(n)
    return {t for t in (T if "," in n else T[:1] + T[-1:]) if len(t) > 1}


def signed(names, s):
    """清单里写的作者（文字 s）和论文登记的作者对不对得上。True 对得上，False 对不上，None 没法比（清单里没写，或者一边是中文名、一边是拼音）。"""
    names = [n for n in names if n][:12]
    W = [t for t in low(s) if not t.isdigit()]
    if not names or not any(len(t) > (1 if len(W) > 1 else 2) for t in W) and not han(s):
        return None
    if han("".join(names)) != han(s):
        return None
    if han(s):
        return any(flat(n) and flat(n) in flat(s) for n in names[:3])
    W = set(W)
    hit = [any(t in W or len(t) > 3 and any(u.startswith(t) or len(t) > 5 and t in u for u in W) for t in surname(n)) for n in names]      # 有的出版社登记时把空格弄丢了：GurevichB.andSaxenaN.
    return hit[0] or sum(hit) >= 2


def years(s):
    return [int(y) for y in sheet.YEAR.findall(s or "")]


def named(w):
    return [plain(a.get("raw_author_name") or (a.get("author") or {}).get("display_name")) for a in w.get("authorships") or []]


def told(w):
    """一条记录说给人看：题目（第一作者，期刊，年份）。"""
    A, l = named(w), w.get("primary_location") or {}
    s = l.get("source") or {}
    j = plain(s.get("type") == "conference" and l.get("raw_source_name") or s.get("display_name"))      # 会议用论文集的原名，论文库统一的写法又长又重复
    return f"{plain(w.get('title'))}（" + "，".join(str(x) for x in (A[0] if A else "", j, w.get("publication_year")) if x) + "）"


def fit(x, w):
    """这条记录是不是清单里写的那一篇。返回 (几分, 题目有多像)。3：题目、作者、年份都对得上；2：题目对得上，别的没写、没法比，或者只有年份差一些；1：题目对得上，作者对不上；0：不是。"""
    title, T, Y = plain(w.get("title")), low(w.get("title")), w.get("publication_year") or 0
    if not T:
        return 0, 0
    few = len(T) < (6 if han(title) else 4)             # 题目很短的，别处碰巧也会有
    j = plain(((w.get("primary_location") or {}).get("source") or {}).get("display_name"))
    if x.get("title"):                                  # Excel、文献软件里来的：题目、作者、年份本来就是分开的
        sim, edge, A, ys = alike(x["title"], title), True, "; ".join(x.get("authors") or []), [x["year"]] if x.get("year") else []
        same_j = bool(x.get("journal")) and near_journal(x["journal"], j)
    else:
        s, ys = x["s"], x["ys"]
        m = where(T, s)
        sim = 1 if m else near(T, x["w"])
        if sim < .9:                                    # 清单里没写副标题
            head = low(re.split(r"\s*[:：?？]\s+|\s+[—–-]\s+", title)[0])
            m = where(head, s) if 4 <= len(head) < len(T) else None
            sim = HEAD if m and not re.search(r"\b(in|proc|proceedings|of|the)\W*$", s[:m.start()]) and re.match(r"\s*($|[^\w\s])", s[m.end():]) else min(sim, .89)      # 「In: 会议名」不是它的题目
        a, b = (s[:m.start()], s[m.end():]) if m else (s.split(" ".join(T[:2]))[0] if " ".join(T[:2]) in s else s, s)
        edge = bool(m) and bool(re.search(r"(^|[.,:;)\]\"“”'‘’。，：；）】》|\d])\s*$", a)) and bool(re.match(r"\s*($|[.,:;?!(\[\"“”'‘’。，：；？！（【《|/—–\-]|\d)", b))
        A = a if len([t for t in low(a) if not t.isdigit()]) > 1 else ""
        if not A and signed(named(w), b):               # 题目写在前面、作者写在后面的
            A = b
        same_j = near_journal(b if m else s, j)
    if sim < .9:
        return 0, sim
    ok = signed(named(w), A) if A else None
    when = not ys or not Y or min(abs(y - Y) for y in ys) <= 1
    if few and not edge:
        return 0, sim
    if ok:
        return (3 if when else 2 if not few else 1), sim
    if ok is None:                                      # 清单里没写作者；写了作者、论文库却没登记作者的，题目太短就不算
        return (2 if edge and when and (sim == 1 or not few) and not (few and (A or not x.get("title") and len("".join(T)) < .7 * len(flat(s)))) else 1), sim
    return (2 if sim == 1 and not few and when and ys and same_j else 1), sim


def near_journal(s, j):
    """清单里那段文字是不是写着这本期刊：全名，或者每个词的开头几个字母（Phys. Rev. Lett.）。"""
    J, W = [t for t in low(j) if t not in ("the", "of", "and", "in", "for", "on", "a", "an", "de", "la", "et")], low(s)
    if not J or not W:
        return False
    if "".join(J) in "".join(W):
        return True
    return sum(any(t.startswith(u) or u.startswith(t) for u in W if len(u) > 2 or u == t) for t in J) >= max(1, .75 * len(J))


# ---------- 一条里写着的编号 ----------
ARX = re.compile(r"(?i)arxiv(?:\.org/(?:abs|pdf|html)/|\W{0,3}(?:e-?print|preprint)?\W{0,3}(?:arxiv\W{0,2})?)([a-z\-]+(?:\.[a-z]{2})?/\d{7}|\d{4}\.\d{4,5})")
PII = re.compile(r"(?i)(?:/pii/|/(?:full)?text/|/article/pii|\bpii\W{0,2})(s[\dx()\-]{15,24})")


def ready(x):
    """把一条整理好：找出写着的编号，备好用来比较的文字。"""
    s = html.unescape(" ".join(str(x.get(k) or "") for k in ("raw", "url")))
    m = re.search(r"(?i)nature\.com/articles/([\w.\-]+?)(?:\.pdf|_reference\.pdf)?(?=[/?#\s]|$)", s)
    x["dois"] = list(dict.fromkeys(([x["doi"]] if x.get("doi") else []) + sheet.dois(s) + (["10.1038/" + m[1].lower()] if m else [])))
    m = ARX.search(s)
    x["arxiv"] = x.get("arxiv") or (m[1].lower() if m else "")
    for d in list(x["dois"]):
        m = re.match(r"10\.48550/arxiv\.(.+?)(v\d+)?$", d)
        if m:
            x["arxiv"] = m[1]
            x["dois"].remove(d)
    m = re.search(r"(?i)\bpmid\W{0,3}(\d{5,8})\b|pubmed(?:\.ncbi\.nlm\.nih\.gov)?/(\d{5,8})\b", s)
    x["pmid"] = x.get("pmid") or (m and (m[1] or m[2]) or "")
    m = re.search(r"(?i)\bPMC\s?(\d{5,9})\b", s)
    x["pmcid"] = "PMC" + m[1] if m else ""
    m = PII.search(s)
    x["pii"] = re.sub(r"[()\-]", "", m[1]).upper() if m else ""
    t = re.sub(r"(?i)https?://\S+|www\.\S+|\bdoi\s*(\.org/|:)?\s*10\.\S+|\b10\.\d{4,9}/\S+|\bPMC?ID\W{0,3}\w+|arxiv\W{0,3}(preprint\W{0,3})?(arxiv\W{0,2})?\d{4}\.\d+(v\d+)?", " ", html.unescape(x.get("raw") or ""))
    x["text"] = re.sub(r"\s+", " ", t).strip(" .,;:|")
    x["s"], x["w"] = norm(x["text"]), low(x["text"])
    x["ys"] = years(x["text"])
    x["bare"] = not x.get("title") and sum(han(t) or len(t) > 1 and not t.isdigit() for t in x["w"]) < (6 if han(x["text"]) else 2)      # 除了编号、网址，什么也没写
    return x


def fits(x, w):
    """同 fit。Crossref 常把副标题另外登记：拼上再比一次，取对得更好的。"""
    return max(fit(x, w), fit(x, dict(w, title=f"{w['title']}: {w['sub']}"))) if w.get("sub") else fit(x, w)


def agree(x, w):
    """按编号查到的记录，和这一条写的别的内容有没有矛盾。清单里的 DOI 抄错、编错的，会指到毫不相干的论文上。"""
    if x["bare"] or fits(x, w)[0]:
        return True
    A = "; ".join(x.get("authors") or []) or x["s"]
    ys, Y = [x["year"]] if x.get("year") else x["ys"], w.get("publication_year") or 0
    when = not ys or not Y or min(abs(y - Y) for y in ys) <= 1
    if han(x.get("title") or x["text"]) != han(plain(w.get("title"))):      # 清单写的是中文，论文库登记的是英文题目（或者反过来）：没法比题目
        return when
    T, P = low(w.get("title")), low(x.get("title") or x["text"])
    if when and near(T, P) >= .85 and {t for t in T if re.search(r"\d", t) or re.fullmatch(r"[ivx]+", t)} <= set(P):      # 题目差了一两个词，编号和年份都对：就是这一篇，只是清单里抄得不准
        x["note"] = f"清单里写的题目和论文库登记的差几个字，按编号认的是：{told(w)}"
        return True
    who = signed(named(w), A)
    return bool(when and who) and near(low(w.get("title")), low(x.get("title") or x["text"])) < .9 and (not x.get("title") or alike(x["title"], plain(w.get("title"))) > .5) and not wordy(x, w)


def wordy(x, w):
    """这一条里明明写着一个题目，可是和记录的题目没有什么相同的词。"""
    P = [p for p in pieces(x) if len(p.split()) >= 5]
    T = {t for t in low(w.get("title")) if len(t) > 3}
    return bool(P and T) and not any(len(T & set(low(p))) >= .3 * len(T) for p in P)


# ---------- 从一条文献里挑出多半是题目的那一截 ----------
STOP = re.compile(r"(?i)^\W*(in\b\W|proc(eedings)?\b|journal of|advances in|annual review|lecture notes|university|press\b|available|accessed|retrieved|http|ph\.?\s?d|master|conference|international (conference|journal)|ieee|acm\b|springer|elsevier|wiley|vol\b|eds?\b)")


CUT = re.compile(sheet.MARK + r"|(?<=[.?!。？！；;．])\s+|(?<=[。？！．])|(?<=[a-z\u4e00-\u9fff)])[.:]\s*(?=[A-Z\u4e00-\u9fff])|\.:\s+|(?<=[\s.\-][A-Z]):\s+|[\"“”«»|]|[(（]?(?<![\d\-–])(?:19|20)\d\d[a-z]?(?![\d\-–])[)）]?[.,:;]?")


def pieces(x):
    """最像题目的几截，最像的在前。"""
    if x.get("title"):
        return [x["title"]]
    s, L, at, prev, gap = x["text"], [], 0, "", "^"
    front = re.match(r"\W*[A-Z]\.", s)                 # 名字的缩写写在姓前面的（A. Meyer）
    q = re.findall(r"[“\"«„]([^”\"»“]{12,400})[”\"»“]", s)
    for i, m in enumerate(list(CUT.finditer(s)) + [None]):
        g, at = s[at:m.start() if m else len(s)], m.end() if m else 0
        if front and not gap.strip() and re.search(r"(^|[\s.\-,])[A-Z]\.?$", prev):      # 「A. Meyer, The evolutionary …」：前面是名字的缩写，这一截开头的是姓
            g = re.sub(r"^\s*[^\s,]+(,\s*(and\s+|&\s*)?|\s+)", "", g)
        prev, gap = g.strip() or prev, m[0] if m else ""
        after = s[m.start():m.start() + 6] if m else ""
        g = re.sub(r"(?i)\bdoi\b\W*", "", g).strip(" .,;:，。、()（）'‘’")
        if han(g):
            n = max((len(y) for y in re.findall(r"[\u4e00-\u9fff]+(?:[A-Za-z0-9\-—、与和及的]*[\u4e00-\u9fff]+)*", g)), default=0)
            L.append((n / 2 - 9 * bool(re.fullmatch(r"[\u4e00-\u9fff·]{2,4}([,，、;；\s]+[\u4e00-\u9fff·]{2,4})*[,，、;；\s]*(等)?", g)) - 6 * bool(re.search(r"(学报|出版社|杂志|大学|期刊|科学|通报|研究)$", g) and n < 9), i, g))
        else:
            w = re.findall(r"[^\s,;:()\[\]/]+", g)
            good = sum(bool(re.search(r"[a-z\u00df-\u024f]{3}", t)) for t in w)
            init = len(re.findall(r"(?<![A-Za-z])[A-Z]{1,3}(?![A-Za-z])\.?(?=[,\s&-]|$)", g))
            caps = sum(t[:1].isupper() for t in w) >= .9 * max(1, len(w)) and ("," in g or " and " in g or "&" in g)
            L.append((good - 2 * init - (5 if caps else 0) - (6 if STOP.match(g) else 0) - (4 if re.search(r"\d", after) or re.search(r"\s\d+$", g) else 0), i, g))      # 后面紧跟着数字的多半是期刊名
    L = [g for n, _, g in sorted(L, key=lambda y: (-y[0], y[1])) if n >= 2]
    return list(dict.fromkeys([y for y in q if len(low(y)) >= 3] + L))[:3]


def phrase(g):
    """一截题目里拿去查的短语：不带数字、符号、断行痕迹的最长一串词，最多十来个。"""
    if han(g):
        r = max(re.findall(r"[\u4e00-\u9fff]+", g), key=len)
        return r[:24] if len(r) >= 5 else ""
    r, whole = [], len(low(g))
    for h, glue in ((g, r"[,;:()\[\]{}]|\S*\w[-‐–—/]\w\S*"), (g, ""), (g.replace(sheet.SOFT, ""), "")):      # 逗号后面可能已经是期刊名；带连字符的词，各家写法不一样；断行处的连字符，不知道原来有没有：先避开这些，剩下的太短了再接上
        runs, now = [], []
        for t in re.split(r"[\s\-‐–—/]+", re.sub(r"[,;:()\[\]{}\"“”‘*+]", " ", re.sub(glue, " 0 ", h) if glue else h)) + ["0"]:
            t = t.strip(".,;:?!’'")
            if re.fullmatch(r"[A-Za-z]+", t):
                now.append(t)
            elif t or now:
                runs.append(now)
                now = []
        r = r if len(r) >= (5 if glue else 4) else max(runs, key=len, default=[])
        if len(r) >= 5:
            break
    return " ".join(r[:8]) if len(r) >= min(4, max(2, whole - 1)) and any(len(t) > 3 for t in r) else ""


def by_page(x, w):
    """按卷号、页码认出来的。清单里写了题目、可是和登记的不一样的，说一声。"""
    x["hit"], x["by"] = w if isinstance(w, list) else [w], "卷号和页码"
    if any(len(low(g)) >= (8 if han(g) else 5) for g in pieces(x)) and not fit(x, x["hit"][0])[0]:
        x["note"] = f"清单里写的题目和论文库登记的不一样，按卷号和页码认的是：{told(x['hit'][0])}"


def spot(x):
    """(卷, 首页, 年)：题目查不到、或者本来就没写题目的（物理期刊常这样），用它来认。"""
    if x.get("volume") and x.get("page") and x.get("year"):
        return str(x["volume"]), str(x["page"]), int(x["year"])
    s, Y, P = x.get("text") or "", r"((?:19|20)\d\d)[a-z]?", r"([A-Za-z]{0,3}\d{1,7})"
    s = re.sub(r"\s*[–—−-]\s*", "-", s)
    for rx, o in ((r"(?<![\d.])(\d{1,4})\s*,\s*\d+\s*\([A-Za-z.\s]*" + Y + r"\)\s*,\s*" + P, (1, 3, 2)), (Y + r"\s*[;,，；]\s*(\d{1,4})\s*(?:[(（][^)）]{1,20}[)）])?\s*[:,：，]\s*" + P, (2, 3, 1)), (r"(?<![\d.])(\d{1,4})\s*(?:[(（][^)）]{1,20}[)）])?\s*[,:]\s*(?:pp?\.?\s*)?" + P + r"(?:-\w+)?\s*[,.]?\s*[(（]?" + Y + r"(?!\d)", (1, 2, 3)),
                  (r"(?i)vol(?:ume|\.)?\s*(\d{1,4}).{0,40}?\bpp?\.?\s*" + P + r".{0,40}?" + Y, (1, 2, 3)), (Y + r"(?!\d).{12,}?(?<![\d.])(\d{1,4})\s*(?:[(（][^)）]{1,20}[)）])?\s*[,:]\s*(?:pp?\.?\s*)?" + P, (2, 3, 1))):
        m = re.search(rx, s)
        if m and not (sheet.YEAR.fullmatch(m[o[1]]) and not re.match(r"-\d", s[m.end(o[1]):])):      # 「68, 2022」：后面那个是年份，不是页码
            return m[o[0]], m[o[1]], int(m[o[2]])
    return None


# ---------- 去论文库查 ----------
def ask(net, flt, pages=1, sort=None, size=200, days=7):
    """按条件列记录：(记录, 一共多少条, 查成了没有)。"""
    out, n = [], 0
    for p in range(1, pages + 1):
        r = net.json(OA + "works", dict({"filter": flt, "select": works.SEL_ORG, "per-page": size, "page": p}, **({"sort": sort} if sort else {})), days=days, timeout=60)
        if not r:
            return out, n, r is not None
        out += map(works.tidy, r["results"])
        n = r["meta"]["count"]
        if p * size >= n or not r["results"]:
            break
    return out, n, True


def made(m, **k):
    """OpenAlex 里没有的：照 Crossref 的登记拼一条同样格式的记录。"""
    K = {"journal-article": "article", "posted-content": "preprint", "proceedings-article": "conference-paper", "book-chapter": "book-chapter", "dissertation": "dissertation", "dataset": "dataset", "component": "dataset", "book": "book", "monograph": "book", "edited-book": "book", "reference-book": "book", "peer-review": "peer-review"}
    first = lambda v: v[0] if isinstance(v, list) and v else v if isinstance(v, str) else ""
    day = next((d for f in ("published", "published-online", "published-print", "issued", "posted", "created") for d in [(((m.get(f) or {}).get("date-parts") or [[None]])[0])] if d and d[0]), [])
    name = lambda a: a.get("name") or " ".join(y for y in (a.get("given"), a.get("family")) if y)
    page = re.split(r"\s*[-–]\s*", str(m.get("page") or m.get("article-number") or ""))
    d = str(m.get("DOI") or "").lower()
    return works.tidy(dict({"id": "https://openalex.org/" + MADE + hashlib.sha1((d or str(first(m.get("title")))).encode()).hexdigest()[:12], "doi": "https://doi.org/" + d if d else None, "title": first(m.get("title")), "sub": plain(first(m.get("subtitle"))), "publication_year": day[0] if day else None,
                            "publication_date": "-".join([str(day[0])] + [f"{(day + [1, 1])[i]:02d}" for i in (1, 2)]) if day else "", "type": K.get(m.get("type"), "article"),
                            "authorships": [dict(author=dict(id="made:" + flat(name(a)), display_name=name(a)), raw_author_name=name(a), institutions=[], is_corresponding=False) for a in m.get("author") or [] if name(a)][:200],
                            "primary_location": {"raw_source_name": (m.get("container-title") or [""])[-1], "source": dict(id=None, display_name=first(m.get("container-title")) or (m.get("institution") or [{}])[0].get("name", ""), issn=m.get("ISSN") or [], type="journal")}, "locations": [], "open_access": {}, "ids": {},
                            "referenced_works_count": m.get("references-count") or m.get("reference-count") or 0, "has_content": {}, "is_paratext": False, "biblio": dict(volume=m.get("volume"), first_page=page[0] or None, last_page=page[-1] or None), "cited_by_count": m.get("is-referenced-by-count") or 0, "is_retracted": False}, **k))


def arxiv(net, I):
    """按 arXiv 编号取：{编号: 记录}。新的预印本 OpenAlex 还没收的，照 arXiv 自己的登记拼一条。"""
    out = {}
    for i in range(0, len(I), 50):
        t = net.text("https://export.arxiv.org/api/query", {"id_list": ",".join(I[i:i + 50]), "max_results": 50}, tries=3, days=7, timeout=40)[0]
        for e in re.findall(r"(?s)<entry>(.*?)</entry>", t):
            k, g = re.search(r"arxiv\.org/abs/([^<]+?)(?:v\d+)?</id>", e), lambda f: plain((re.search(rf"(?s)<{f}\b[^>]*>(.*?)</{f}>", e) or [0, ""])[1])
            if not k or g("title") in ("", "Error"):
                continue
            a = k[1].lower()
            w = made({"DOI": "10.48550/arxiv." + a, "title": [g("title")], "type": "posted-content", "author": [{"name": plain(n)} for n in re.findall(r"(?s)<name>(.*?)</name>", e)], "issued": {"date-parts": [[int(x) for x in g("published")[:10].split("-")] if re.match(r"\d{4}-\d\d-\d\d", g("published")) else []]}, "container-title": ["arXiv"]},
                     locations=[dict(landing_page_url="https://arxiv.org/abs/" + a, pdf_url="https://arxiv.org/pdf/" + a, is_oa=True, version="submittedVersion", license="")], open_access={"is_oa": True})
            w["twin"] = doi_of(g("arxiv:doi"))          # 后来正式发表在哪里
            out[a] = w
    return out


BOOKS = (r"[\[［【]\s*[MCAG]\s*(/\s*OL\s*)?[\]］】]|出版社|(?i:\bISBN\b|\b(\d(st|nd|rd|th) edn?|(\d(st|nd|rd|th)|second|third|fourth|fifth|revised) ed(ition|n)?|ed\. \d)\b|\b(university|univ\.?|academic|MIT|CRC|clarendon|plenum|pergamon|free|chemical) press\b|\bhandbook of\b|\bprentice[- ]hall\b|\bPublish(ers|ing)\b)"
         r"|\b(?i:springer|wiley|elsevier|routledge|pearson|mcgraw|sage|birkh|cambridge|oxford)[\w\-&. ]{0,24}\s*[,:]\s*[A-Z][a-z]+|[A-Z][a-z]+\s*:\s*(?i:springer|wiley|elsevier|academic|routledge|pearson|mcgraw|sage|cambridge|oxford)|\((?i:springer|wiley|elsevier|routledge|pearson|mcgraw|sage|cambridge|oxford|john wiley)[^()]*\d{4}\)", "像是一本书，不是论文")
KINDS = ((r"[\[［【]\s*D\s*(/\s*OL\s*)?[\]］】]|(?i:\b(ph\.?\s?d\.?|doctoral|master'?s?|m\.?sc\.?)\W{0,3}(thesis|dissertation)|\bdissertation\b|学位论文|(博士|硕士)论文)", "像是学位论文，论文库里没有收"), (r"[\[［【]\s*P\s*[\]］】]|(?i:\bpatent\b|专利)", "像是专利，不是论文"), (r"[\[［【]\s*(S|R|N)\s*[\]］】]|(?i:\btechnical report\b|\bwhite paper\b|标准|报告$)", "像是标准、报告或报纸文章，不是论文"), BOOKS,
         (r"[\[［【]\s*(EB|DB|CP|OL)[^\]］】]*[\]］】]|(?i:https?://(?!(?:dx\.)?doi\.org)|www\.|\bavailable (at|from|online)|\b(accessed|retrieved)\b|访问日期|检索日期)", "像是网页，不是论文"),
         (r"[A-Z][\w .'’&-]{2,40}: ?[^:;]{2,80}; ?(19|20)\d\d\b[\s.]*$", "像是书或者机构的报告，不是论文"))      # 城市: 出版的单位; 年份


NONE = "论文库里没有查到这一篇：可能是没有收录，也可能是写错了，请自己核对一下"


def guess(x):
    """没认出来的一条多半是什么。只照字面说，不下「编造」这样的结论。"""
    s = " ".join(str(x.get(k) or "") for k in ("raw", "title", "url"))
    if x.get("kind") == "book":
        return BOOKS[1]
    return next((t for rx, t in KINDS if re.search(rx, s)), NONE)


def look(net, X, W, how):
    """拿查回来的一批记录 W 和还没认出来的条目 X 比，对得上的就记下来。返回还没认出来的。"""
    T = collections.defaultdict(list)                   # 用题目里最少见的词先筛一遍，不逐条硬比
    for w in W:
        for t in set(low(w.get("title"))):
            T[t].append(w)
    left = []
    for x in X:
        words_ = set(low(x["title"]) if x.get("title") else x["w"])
        C = collections.Counter(w["id"] for t in words_ if len(T.get(t, ())) < 400 for w in T.get(t, ()))
        by = {w["id"]: w for t in words_ for w in T.get(t, ())}
        G = []
        for i, n in C.most_common(60):
            w = by[i]
            k = len(set(low(w.get("title"))))
            if n >= .6 * k or n >= 4:
                lv, sim = fit(x, w)
                G.append((lv, sim, w))
        take(x, G, how)
        if not x.get("hit"):
            left.append(x)
    return left


def take(x, G, how, last=False):
    """从比过的候选里挑：分数高的、题目长的、年份近的、被引多的优先；同一篇的几个版本（预印本）一起收。差一点的记下来，好告诉用户最像的是哪篇。"""
    ys = [x["year"]] if x.get("year") else x["ys"]
    off = lambda w: min((abs(y - (w.get("publication_year") or 0)) for y in ys), default=0)
    G = sorted(G, key=lambda g: (-g[0], -round(g[1], 2), -len(low(g[2].get("title"))), min(off(g[2]), 3), bool(works.drop(g[2])), -(g[2].get("cited_by_count") or 0)))
    ok = [g for g in G if g[0] >= 2 and (last or g[1] > HEAD)]
    if not ok and not last:
        x["spare"] += [g for g in G if g[0] >= 2]
    if ok:
        w = ok[0][2]
        A = named(w)
        same = [g[2] for g in ok if flat(g[2].get("title")) == flat(w.get("title")) and (not A or signed(named(g[2]), A[0] + " ,") is not False)]
        x["hit"], x["by"] = same[:6], how
        rest = [g[2] for g in ok if g[2] not in same and flat(g[2].get("title")) == flat(w.get("title"))]
        if rest and ok[0][0] == 2 and not ys:           # 只写了题目，可是不同的人写过同名的论文
            x["note"] = f"同名的论文不止一篇，取了被引用最多的这篇：{told(w)}"
        elif not ys and not x.get("authors") and len(low(x.get("title") or x["text"])) < len(low(w.get("title"))) + 3 and len(low(w.get("title"))) < (12 if han(w.get("title")) else 6):
            x["note"] = f"只写了一个很短的题目，没有作者、年份可以核对，找到的是：{told(w)}"
        return True
    for lv, sim, w in G:
        if (lv or sim >= .8) and len(low(w.get("title"))) >= 5 and (lv, sim) > x.get("best", (0, 0)):
            x["best"], x["mate"], x["near"] = (lv, sim), w, told(w) + ("，但是作者对不上" if lv == 1 else "，但是题目不完全一样")
    return False


def resolve(net, X, say, halt=lambda: False, slow=None):
    """认出每一条是哪一篇。认出来的：hit = 论文库的记录（同一篇的几个版本），by = 怎么认出来的；没认出来的：why = 为什么，near = 最像的是哪一篇。
    slow：最后一步（一条一条问 Crossref）最多问多少条，不写就全问。返回没查成的库。"""
    miss = []
    for x in X:
        ready(x)
        x.update({k: None for k in ("hit", "by", "why", "near", "mate", "note")}, best=(0, 0), spare=[])
    left = lambda: [x for x in X if not x["hit"]]

    # ---- 1. 写着编号的
    M = list(dict.fromkeys(x["pmcid"] for x in X if x["pmcid"] and not x["dois"] and not x["pmid"]))      # PMC 编号：先去 Europe PMC 换成 DOI、PMID
    for i in range(0, len(M), 40):
        E = {e.get("pmcid"): e for e in works.epmc(net, " OR ".join("PMCID:" + k for k in M[i:i + 40]), 1)}
        for x in X:
            e = E.get(x["pmcid"]) if x["pmcid"] in M[i:i + 40] and not x["dois"] else None
            if e:
                x["dois"], x["pmid"] = [e["doi"].lower()] if e.get("doi") else [], x["pmid"] or str(e.get("pmid") or "")
    D = list(dict.fromkeys(d for x in X for d in x["dois"]))
    W, bad = {}, {}

    def batch(field, L, key):
        L = list(dict.fromkeys(L))
        for i in range(0, len(L), 50):
            r, _, ok = ask(net, field + ":" + "|".join(L[i:i + 50]))
            for w in r:
                W[field, key(w)] = w
            if not ok:
                bad[field] = 1
    odd = [d for d in D if len(D) <= 5 or re.search(r"[|,\s<>]", d)]      # 只有几个的、带逗号和尖括号的老 DOI：一条一条取，不花额度
    batch("doi", [d for d in D if d not in odd] + ["10.48550/arxiv." + x["arxiv"] for x in X if x["arxiv"]], lambda w: doi_of(w.get("doi")) if doi_of(w.get("doi")) in D else str(w.get("doi") or "").lower().replace("https://doi.org/", ""))
    for d in odd:
        w = net.json(OA + "works/doi:" + quote(d, safe=""), {"select": works.SEL_ORG}, days=7, gone={})
        if w:
            W["doi", d] = works.tidy(w)
        elif w is None:
            bad["doi"] = 1
    batch("pmid", [x["pmid"] for x in X if x["pmid"] and not any(("doi", d) in W for d in x["dois"])], lambda w: works.tail((w.get("ids") or {}).get("pmid")))
    if W or D:
        say(f"按编号查到 {len(W)} 条记录")

    def number(x, w, how):
        """按编号查到了：和这一条写的别的内容对一下，对得上才算。"""
        if agree(x, w):
            x["hit"], x["by"] = [w], how
        else:
            x["wrong"] = f"写的 {how} 对应的是另一篇：{told(w)}"
    for x in X:
        x["wrong"] = ""
        for f, V, how in (("doi", x["dois"], "DOI"), ("pmid", [x["pmid"]], "PMID"), ("doi", ["10.48550/arxiv." + x["arxiv"]], "arXiv 编号")):
            for v in V:
                if not x["hit"] and v and (f, v) in W:
                    number(x, W[f, v], how)
    for x in left():                                    # Crossref 有、OpenAlex 还没收的（刚发表的常常这样）；OpenAlex 连不上时也靠它
        for d in x["dois"]:
            if halt():
                return miss
            if ("doi", d) not in W and not x["hit"]:
                r = net.json(CR + "/" + quote(d, safe="/"), days=7, gone={})
                if r is None:
                    x["fail"] = bad["Crossref"] = 1
                elif r.get("message"):
                    number(x, made(r["message"]), "DOI")
    A = [x for x in left() if x["arxiv"]]
    if A:
        R = arxiv(net, list(dict.fromkeys(x["arxiv"] for x in A)))
        tw = {doi_of(w.get("doi")): w for w in ask(net, "doi:" + "|".join(list(dict.fromkeys(w["twin"] for w in R.values() if w["twin"]))[:50]))[0]} if any(w["twin"] for w in R.values()) else {}
        for x in A:
            w = R.get(x["arxiv"])
            if w:
                number(x, w, "arXiv 编号")
                if x["hit"] and w["twin"] in tw:
                    x["hit"].append(tw[w["twin"]])
    for x in left():                                    # 只给了网址的
        if halt():
            return miss
        if x["pii"]:
            m = ((net.json(CR, {"filter": "alternative-id:" + x["pii"], "rows": 1}, days=30) or {}).get("message") or {}).get("items")
            if m:
                number(x, made(m[0]), "网址")
        elif x["bare"] and not x["dois"]:
            u = re.search(r"https?://\S+", " ".join(str(x.get(k) or "") for k in ("raw", "url")))
            t = net.text(u[0].rstrip(".,;)")) if u else ("", "")
            g = lambda *N: next((html.unescape(m[1] or m[2]).strip() for n in N for m in [re.search(rf"(?is)<meta\b[^>]*?(?:name|property)=[\"']{n}[\"'][^>]*?content=(?:\"([^\"]*)\"|'([^']*)')|<meta\b[^>]*?content=\"([^\"]*)\"[^>]*?(?:name|property)=[\"']{n}[\"']", t[0])] if m and (m[1] or m[2])), "")
            d = doi_of(g("citation_doi", r"dc\.identifier", r"prism\.doi", "doi"))
            if d:
                r = ask(net, "doi:" + d)[0] if not re.search(r"[|,\s<>]", d) else []
                m = None if r else (net.json(CR + "/" + quote(d, safe="/"), days=7) or {}).get("message")
                if r or m:
                    x["hit"], x["by"] = [r[0] if r else made(m)], "网址"
            elif g("citation_title"):
                x["title"], x["bare"] = g("citation_title"), False

    # ---- 2. 拿题目成批查：几十个题目合成一次，只算一次搜索的额度
    def titles(k):
        """每条拿第 k 像题目的那一截去查。"""
        P, n0 = [], len(left())
        for x in left():
            q = [q for q in dict.fromkeys(phrase(g) for g in pieces(x)) if q] if not x["bare"] else []
            if len(q) > k:
                P.append((len(q[k]) // 3 if han(q[k]) else len(q[k].split()), q[k], x))
        P.sort(key=lambda y: -y[0])                     # 短的放在一起、每次少问几个：短的短语命中多，会把别人挤掉
        while P and not halt():
            m = 40 if P[min(39, len(P) - 1)][0] >= 5 else 15
            B, P = P[:m], P[m:]
            f, L = "title.search:" + "|".join(f'"{q}"' for q in dict.fromkeys(y[1] for y in B)), [y[2] for y in B]
            r, n, ok = ask(net, f)
            if not ok:
                bad["title"] = 1
                return
            top = lambda: ask(net, f, sort="cited_by_count:desc")[0]      # 命中太多，一页装不下：再看一遍被引用最多的
            bare = n > 200 and any(len(low(y["s"])) <= len(low(q)) + 3 and not (y.get("year") or y.get("authors")) for _, q, y in B)
            if bare:                                    # 只写了题目的（「Deep learning」），同名的可能有好几篇：两种次序都看过再定，不能碰上哪篇算哪篇
                r += top()
            L = look(net, L, r, "题目")
            if n > 200 and len(L) > 3 and not bare:
                look(net, L, top(), "题目")
        if n0 > len(left()):
            say(f"按题目认出 {n0 - len(left())} 条")
    titles(0)

    # ---- 3. 按卷号、首页、年份查：没写题目的（物理期刊常这样）、题目写得不一样的
    V = [(x, s) for x in left() for s in [spot(x)] if s]
    n0 = len(left())
    for i in range(0, len(V), 8):
        if halt() or bad.get("title"):
            break
        B = V[i:i + 8]
        J = [list(dict.fromkeys(str(s[k]) for _, s in B)) for k in range(3)]
        r, _, ok = ask(net, f"biblio.volume:{'|'.join(J[0])},biblio.first_page:{'|'.join(J[1])},publication_year:{'|'.join(J[2])}", pages=2)
        for x, (v, p, y) in B:
            H = [w for w in r if str(w["biblio"].get("volume")) == v and str(w["biblio"].get("first_page") or "").lower() == p.lower() and w["publication_year"] == y and signed(named(w), "; ".join(x.get("authors") or []) or x["s"])]
            if len({flat(w.get("title")) for w in H}) == 1:
                by_page(x, H)
    if n0 > len(left()):
        say(f"按卷号、页码认出 {n0 - len(left())} 条")
    if len(left()) > 4 and not bad.get("title"):        # 只剩几条的，直接去问 Crossref
        titles(1)

    # ---- 4. 还没认出来的，一条一条问 Crossref
    L = [x for x in left() if not x["bare"] and not (x.get("kind") == "book" or re.search(BOOKS[0], x.get("raw") or ""))]
    for i, x in enumerate(L[:slow]):
        if halt():
            break
        if net.dead(CR):                                # 它歇着、连不上：剩下的都算没查成，不能说查不到
            x["fail"] = bad["Crossref"] = 1
            continue
        if not i % 5:
            say(f"还有 {len(L) - i} 条要逐条查（一条约 5 秒）")
        q = " ".join(str(y) for y in ((x["title"], (x.get("authors") or [""])[0], x.get("journal"), x.get("year") or "") if x.get("title") else (x["text"],)) if y)[:600]
        r = net.json(CR, {"query.bibliographic": q, "rows": 5, "select": "DOI,title,subtitle,author,issued,container-title,type,volume,page,article-number,ISSN,is-referenced-by-count,references-count,published,publisher"}, days=30, timeout=60)
        if r is None:
            x["fail"] = bad["Crossref"] = 1
            continue
        W2 = [made(m) for m in (r.get("message") or {}).get("items") or [] if m.get("title")]
        if not take(x, [(*fits(x, w), w) for w in W2], "题目"):
            H = [w for w in W2 if spot(x) == (str(w["biblio"]["volume"]), str(w["biblio"]["first_page"]), w["publication_year"]) and signed(named(w), "; ".join(x.get("authors") or []) or x["s"])]
            if len(H) == 1:
                by_page(x, H)
    late = {id(x) for x in L[slow:]} if slow else set()      # 太多了，没有逐条去查的
    for x in left():                                    # 只对上主标题的：没有更好的了，就算它
        if x["spare"]:
            take(x, x["spare"], "题目", True)
    C = [x for x in X if x["hit"] and str(works.tail(x["hit"][0]["id"])).startswith(MADE)]      # 从 Crossref 认出来的：再去 OpenAlex 取完整的记录，里面有能免费下载的地址
    B = list(dict.fromkeys(d for x in C for d in [doi_of(x["hit"][0].get("doi"))] if d and ("doi", d) not in W and not re.search(r"[|,\s<>]", d)))
    R = {}
    for i in range(0, len(B), 50):
        R.update((doi_of(w.get("doi")), w) for w in ask(net, "doi:" + "|".join(B[i:i + 50]))[0])
    for x in C:
        w = R.get(doi_of(x["hit"][0].get("doi")))
        if w:
            x["hit"][0] = w

    # ---- 没认出来的，说清楚为什么
    for x in left():
        x["why"] = "这次没有查成（论文库连不上），过一会儿再运行一次" if x.get("fail") or bad.get("doi") and x["dois"] and not x["wrong"] else (x["wrong"] + "；按题目也没有查到" * (not x["bare"])) if x["wrong"] else f"这个 {'DOI' if x['dois'] else 'PMID' if x['pmid'] else '编号'} 在论文库里查不到，请核对一下" if x["bare"] and (x["dois"] or x["pmid"] or x["pmcid"] or x["arxiv"]) else "从这个网址看不出是哪一篇论文：请给出 DOI 或者题目" if x["bare"] and re.search(r"https?://", str(x.get("raw") or "") + str(x.get("url") or "")) else f"成批查没有查到。要逐条查的太多（一次最多 {slow} 条），这一条没有逐条去查" if id(x) in late else guess(x)
        if bad.get("title") and x["why"] == NONE:
            x["why"] = "这次没有查全：OpenAlex（论文库）这会儿用不了，只在 Crossref 里找过。等它恢复以后，把同一份清单再下载一次"
    for x in X:
        if not x["hit"]:
            x["note"] = None
        if x["hit"] and x["wrong"]:
            x["note"] = f"{x['wrong']}。已经按题目找到正确的这一篇：{told(x['hit'][0])}"
    return ["OpenAlex"] * bool(bad.keys() - {"Crossref"}) + ["Crossref"] * ("Crossref" in bad)


# ---------- 论文目录：清单、往外扩、按主题 ----------
def skip(w):
    """点了名要的，除了整本的书、数据集这些，都当论文下载：社论、更正、学位论文、会议摘要也算。"""
    if not plain(w.get("title")):
        return "没有题目"
    if w.get("is_paratext"):
        return "封面、目录之类，不是论文"
    return {"dataset": "是数据集，不是论文", "book": "是整本的书，不是论文", "software": "是软件，不是论文", "peer-review": "是审稿意见，不是论文", "grant": "是基金项目，不是论文", "supplementary-materials": "是附件，不是论文"}.get(w.get("type"), "")


def one(H):
    """认出来的同一篇的几个版本里，留哪几个：正式发表的只留最像的那一个（会议版、期刊版刊物不同，不要变成两篇），预印本都留着，好多几个下载的地方。"""
    top = next((w for w in H if not works.is_pre(w)), H[0]) if works.is_pre(H[0]) and not works.met(H[0]) else H[0]
    return [top] + [w for w in H if w is not top and works.is_pre(w)]


def put(G, say=lambda s: None):
    """[(记录们, 来历, 依据, 提醒)] → (论文, 没当论文收的记录)。同一篇出现几次的并成一篇，来历都记下。"""
    W, att, tag = {}, {}, collections.defaultdict(list)
    for R, src, why, note in G:
        for w in R:
            W[w["id"]] = w
            att.setdefault(w["id"], (0, "确认", why))
            if (src, why, note) not in tag[w["id"]]:
                tag[w["id"]].append((src, why, note))
    apart = lambda w: "|" + "".join(sorted(surname(named(w)[0]))) if named(w) and len(low(w.get("title"))) < 5 else ""
    P, other = works.merge(W, att, {}, False, say, lambda w, i: ([], False), skip, apart)
    for p in P:
        I = [p["oa"]] + [k for k in p["pdf_all"] if k != p["oa"]]
        L = list(dict.fromkeys(t for k in I for t in tag["https://openalex.org/" + k]))
        w = W["https://openalex.org/" + p["oa"]]
        p.update(set=True, role2=True, tags=list(dict.fromkeys(t[0] for t in L if t[0])), **{"from": union([t[0] for t in L])}, why="；".join(dict.fromkeys(t[1] for t in L)), hint="；".join(dict.fromkeys(t[2] for t in L if t[2])),
                 corr=[plain(a.get("raw_author_name") or a["author"].get("display_name")) for a in w["authorships"] if a.get("is_corresponding")][:3])
        if p["oa"].startswith(MADE):                    # 论文库里没有这个编号：别拿它去问
            p["oa"] = ""
        p["oa_all"], p["pdf_all"] = [k for k in p["oa_all"] if not k.startswith(MADE)], {k: v for k, v in p["pdf_all"].items() if not k.startswith(MADE)}
    for o in other:
        o["tag"] = [t[0] for t in tag["https://openalex.org/" + o["oa"]]]
    return P, other


def union(L):
    """几个来历合成一句：清单第 3 条、清单第 17 条 → 清单第 3、17 条。"""
    out = []
    for s in dict.fromkeys(x for x in L if x):
        m, k = re.fullmatch(r"(.*第 )([\d、]+)( 条)", s), None
        if m:
            k = next((i for i, y in enumerate(out) for n in [re.fullmatch(r"(.*第 )([\d、]+)( 条)", y)] if n and n[1] == m[1]), None)
        if k is None:
            out.append(s)
        else:
            out[k] = out[k][:-2] + "、" + m[2] + " 条"
    return "；".join(out)


def mark(x, many):
    """这一条在清单里的位置。直接写在命令上的没有号码，就写它自己。"""
    return (f"「{x['src']}」" * many + f"清单第 {x['no']} 条" if x.get("src") else "你给的：" + short(x)) if x.get("no") else ""


def short(x, n=90):
    """一条文献缩短了给人看。"""
    s = plain(str(x.get("raw") or "").replace(sheet.SOFT, "")) or "，".join(str(y) for y in (x.get("title"), (x.get("authors") or [""])[0], x.get("journal"), x.get("year"), x.get("doi") or x.get("url")) if y)
    return s if len(s) <= n else s[:n] + "……"


def who_of(T, **k):
    """一批论文也写成一份「档案」，后面的下载、汇报照着用。"""
    return dict(dict(kind="set", how=T["how"], name=T["name"], zh="", en=[T["name"]], inst="", home=[], home_name="", orcid="", ids=T.get("ids") or [], unit="", topics=[], mails=[], pages=[], picked=True, why="", keys=T.get("keys") or [], loose=bool(T.get("loose")), when=time.strftime("%Y-%m-%d")), **k)


def keys(X):
    """一份清单的指纹：每一条一个短码。两份清单是不是同一份（改过几条的也算），看它们有多少一样。"""
    return sorted({hashlib.sha1((x.get("doi") or (sheet.dois(x.get("raw") or "") or [""])[0] or flat(x.get("title") or x.get("raw") or x.get("url"))[:80]).encode()).hexdigest()[:8] for x in X})


def gather(net, T, say, halt=lambda: False):
    """列出一批论文。返回 (档案, 论文, 没收的记录, 没查成的库)。"""
    return {"list": by_list, "around": by_around, "topic": by_topic}[T["how"]](net, T, say, halt)


def by_list(net, T, say, halt):
    """照清单找。"""
    X = [dict(x) for x in T["entries"]]
    say(f"正在认清单里的 {len(X)} 条文献")
    miss = resolve(net, X, say, halt, slow=400)
    many = len({x.get("src") for x in X}) > 1
    G = [(one(x["hit"]), mark(x, many), "按" + " " * x["by"][:1].isascii() + x["by"] + " " * x["by"][-1:].isascii() + "认出", x.get("note") or "") for x in X if x["hit"]]
    P, other = put(G, say)
    kind = {}
    for o in other:
        for t in o["tag"]:
            kind.setdefault(t, o)
    lost = []
    for x in X:
        m = mark(x, many)
        o = kind.get(m) if x["hit"] else None
        if o or not x["hit"]:
            lost.append(dict(no=x.get("no"), src=x.get("src") or "", mark=m, text=short(x, 400), why=f"认出来了，{o['kind']}：{o['title']}" if o else x["why"], near="" if o else x.get("near") or "", doi=o["doi"] if o else "", later=bool(not o and (x.get("fail") or re.search("没有查成|没有查全", x["why"] or "")))))
    say(f"清单里 {len(X)} 条，认出 {len(X) - len(lost)} 条，共 {len(P)} 篇论文")
    who = who_of(T, count=len(X), read=len(X) - len(lost), lost=lost, rows=[[mark(x, many), short(x, 300)] for x in X], notes=T.get("notes") or [], files=T.get("files") or [], why="；".join(T.get("files") or []) or "用户直接给的")
    return who, P, [o for o in other if not o["tag"]], miss


# ---------- 从一篇论文往外扩 ----------
def cover(path):
    """一篇论文的 PDF：(前两页的文字, 上面印着的 DOI, 多半是题目的那几行)。"""
    import pymupdf
    from pdfcheck import LOCK
    with LOCK:
        try:
            with pymupdf.open(path) as d:
                T = [sheet.clean(d[i].get_text()) for i in range(min(2, len(d)))]
                S = [(round(s["size"]), sheet.clean(s["text"])) for b in d[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"] if s["text"].strip()] if len(d) else []
                meta = plain((d.metadata or {}).get("title"))
        except Exception as e:
            raise sheet.Bad(f"这个 PDF 打不开（{type(e).__name__}）。") from None
    R = "\n".join(T).split("\n")                        # 短论文的参考文献就在第二页：那里印着的题目、DOI 是别人的
    k = next((i for i, s in enumerate(R) if i > 5 and sheet.HEAD.match(s) and len(s) < 60), len(R))
    L = [" ".join(t for z, t in S if z == k) for k in sorted({z for z, _ in S}, reverse=True)[:6]]      # 字最大的那几行：前面可能是期刊的名字，够长的才是题目
    bare = lambda s: re.sub(r"\s+", " ", re.sub(r"(?i)^\W*(supplement(ary|al)|supporting)\s+(information|materials?|data|appendix)(\s+(for|to)\b)?\W*", "", s)).strip()      # 给的可能是它的补充材料
    ok = lambda s: 4 <= len(low(s)) <= 90 and len(flat(s)) >= 12
    L = [s for s in map(bare, L) if ok(s)][:2] + [meta] * ok(meta)
    if not L:                                           # 全篇的字一样大，挑不出题目：拿开头几行去认
        H = [s.strip() for s in R[:min(k, 12)] if len(flat(s)) > 3]
        L = list(dict.fromkeys(s for s in (bare(" ".join(H[:n])) for n in range(1, 5)) if ok(s)))
    return "\n".join(R[:k]), sheet.dois("\n".join(R[:k])), L


ABOUT = re.compile(r"(comments?on|repl(y|ies)to|responseto|correction(to|for)?|corrigendum(to|for)?|erratum(to|for|in)?|retraction(note|of|to)*|addendum(to|for)?|评|更正|勘误|答复?)$")


def origin(net, args, say):
    """起点是哪一篇：DOI、题目、网址、整条文献，或者它的 PDF。返回 (记录们, 提醒, 从它的 PDF 里读出的参考文献)。认不出抛 Bad。"""
    X, notes = [], []
    path = next((a.strip().strip('"') for a in args if a.strip().strip('"').lower().endswith(".pdf") and not re.match(r"(?i)https?:", a.strip().strip('"'))), "")
    if path:
        import os
        if not os.path.isfile(path):
            raise sheet.Bad(f"找不到文件：{path}")
        text, D, titles = cover(path)
        F = flat(text)
        if len(F) < 200:
            raise sheet.Bad("这个 PDF 是扫描件，读不出是哪一篇。请给出它的 DOI 或者题目。")
        def printed(w):                                 # 查到的那一篇，题目得真的印在这份 PDF 上
            t = flat(w.get("title"))[:60]
            return len(low(w.get("title"))) >= 3 and t in F
        near = ""
        for Q in ([dict(raw=d) for d in D[:3]], [dict(raw=t) for t in titles]):      # 先看印着的 DOI（不花额度），再拿字最大的那几行去查（合起来只查一次）
            resolve(net, Q, lambda s: None)
            X = [x for x in Q if x["hit"] and printed(x["hit"][0])][:1]
            # 题目和作者一样大、连成了一行：最像的那一篇，题目原样印在上面，就是它（「评某某」「某某的更正」不是）
            X = X or [dict(x, hit=[x["mate"]]) for x in Q if x["mate"] and printed(x["mate"]) and not ABOUT.search(F[:F.index(flat(x["mate"]["title"])[:60])][-20:])][:1]
            if X:
                break
            near = near or next((x["near"] for x in Q if x["near"]), "")
        if not X:
            raise sheet.Bad("认不出这个 PDF 是哪一篇论文" + (f"。最像的是：{near}。" if near else "：可能太新，论文库还没有收。") + "请给出它的 DOI 或者题目。")
        try:
            notes = sheet.pdf(path)[0]
        except sheet.Bad:
            pass
    else:
        X = sheet.read(args)[0]
        if len(X) != 1:
            raise sheet.Bad(f"一次从一篇论文往外扩，这里有 {len(X)} 篇。请一篇一篇来（每篇运行一次）；题目要写在引号里。")
        resolve(net, X, say)
    x = X[0]
    if not x["hit"]:
        raise sheet.Bad(f"没有认出这篇论文：{x['why']}" + (f"。最像的是：{x['near']}" if x.get("near") else ""))
    return one(x["hit"]), x.get("note") or "", notes


def listed(net, w):
    """出版社登记的参考文献（Crossref；没有就用 Europe PMC 的）：[条目]。"""
    d, out = doi_of(w.get("doi")), []
    m = (net.json(CR + "/" + quote(d, safe="/"), days=7) or {}).get("message") if d else None
    for i, r in enumerate((m or {}).get("reference") or [], 1):
        y = sheet.YEAR.search(str(r.get("year") or ""))
        out.append(dict(no=i, title=plain(r.get("article-title")), doi=(sheet.dois(r.get("DOI") or "") or [""])[0], authors=[plain(r["author"])] if r.get("author") else [], year=int(y[0]) if y else 0, journal=plain(r.get("journal-title")), volume=str(r.get("volume") or ""), page=str(r.get("first-page") or ""), raw=plain(r.get("unstructured")), kind="book" if r.get("volume-title") and not r.get("article-title") else ""))
        if not out[-1]["raw"] and not out[-1]["title"]:
            out[-1]["raw"] = ". ".join(plain(str(r[k])) for k in ("author", "volume-title", "series-title", "journal-title", "volume", "first-page", "year") if r.get(k))
    k = works.tail((w.get("ids") or {}).get("pmid"))
    if not out and k:
        for i, r in enumerate((((net.json(works.EPMC + f"MED/{k}/references", {"format": "json", "pageSize": 1000}, days=7) or {}).get("referenceList") or {}).get("reference")) or [], 1):
            out.append(dict(no=i, title=plain(r.get("title")), doi=str(r.get("doi") or "").lower(), pmid=str(r.get("id") or "") if r.get("source") == "MED" else "", authors=[plain(a) for a in str(r.get("authorString") or "").split(",") if a.strip()], year=int(r.get("pubYear") or 0), journal=plain(r.get("journalAbbreviation")), volume=str(r.get("volume") or ""), page=str(r.get("pageInfo") or "").split("-")[0], raw=plain(r.get("unstructuredInformation"))))
    return out


def by_around(net, T, say, halt):
    """它引用的、引用它的。"""
    S, I, miss = [works.tidy(w) for w in T["seed"]], [k for k in T["ids"] if not k.startswith(MADE)], []
    name, G, who = "这篇", [(S, "起点", "就是用户给的这一篇", "")], {}
    if T.get("refs"):
        say("正在取它引用的论文")
        R, n, ok = ask(net, "cited_by:" + "|".join(I), pages=5) if I else ([], 0, True)
        X = listed(net, S[0])
        X = X if len(X) >= len(T.get("entries") or []) else [dict(x) for x in T["entries"]]      # 出版社没登记、或者登记得不全的，用从它的 PDF 里读出来的
        alone = bool(not ok and net.broke and X)        # 论文库今天的额度用完了：出版社登记的参考文献照样能逐条去认，不用等到明天
        if not ok:
            miss.append("OpenAlex" if alone else net.trouble() + "，目录没取全")
        have = {doi_of(w.get("doi")) for w in R} - {""}
        Q = [ready(x) for x in X if not (x.get("doi") and x["doi"] in have)]
        for x in Q:
            x.update(best=(0, 0), spare=[], hit=None)
        Q = [x for x in Q if not set(x["dois"]) & have]
        Q = look(net, Q, R, "题目")                      # 论文库已经给了的，不再去查
        if Q and (ok or alone):
            say(f"还有 {len(Q)} 条参考文献，论文库没有对上，逐条去认" if ok else f"论文库今天的额度用完了，照出版社登记的参考文献逐条去认，共 {len(Q)} 条")
            miss += resolve(net, Q, say, halt, slow=400 if alone else 40)
        said = lambda s: "" if "差几个字" in s else s.replace("清单里", "参考文献里")      # 这是出版社登记的，不是用户写的：按编号认出、题目只差几个字的，不用请用户核对
        G += [([w], "它引用的", f"{name}的参考文献", "") for w in R] + [(one(x["hit"]), "它引用的", f"{name}的参考文献", said(x.get("note") or "")) for x in Q if x["hit"]]
        who.update(refs=max(len(X), len(R)), unread=[short(x, 200) for x in Q if not x["hit"]])
    if T.get("cites"):
        say("正在取引用它的论文")
        top, new = T.get("top") or CITES, T.get("new")
        R, n, ok = ask(net, "cites:" + "|".join(I), pages=(top + 199) // 200, sort="publication_date:desc" if new else "cited_by_count:desc") if I else ([], 0, True)
        ids = set(I)
        R = [w for w in R if works.tail(w["id"]) not in ids and not works.drop(w)][:top]
        if ok:
            G += [([w], "引用它的", f"引用了{name}", "") for w in R]
            who.update(cites=n, took=len(R), new=bool(new))
        elif net.broke and len(G) > 1:                  # 参考文献已经认出来了：先下这些，引用它的等额度恢复了再补
            who.update(later=net.broke)
        else:
            miss.append(net.trouble() + "，目录没取全")
    P, other = put(G, say)
    for p in P:
        if "起点" in p["tags"]:                         # 论文库里它有重复的记录：不算进「引用它的」
            p["tags"], p["from"] = ["起点"], "起点"
    say("，".join(f"{k} {sum(k in p['tags'] for p in P)} 篇" for k, on in (("它引用的", T.get("refs")), ("引用它的", T.get("cites"))) if on))
    w = S[0]
    return who_of(T, seed=told(w), sdoi=doi_of(w.get("doi")), why=f"从这篇论文往外扩：{told(w)}", **who), P, other + [dict(kind="参考文献里没有认出来的（书、网页，或者论文库没有收）", title=t, doi="", year="", oa="") for t in who.get("unread", [])], miss


# ---------- 按主题 ----------
def words_of(q):
    """检索式里不能有逗号、冒号（论文库拿它们分隔条件）。"""
    return re.sub(r"\s+", " ", re.sub(r"[,;:|，；：、]+", " ", q.replace("“", '"').replace("”", '"'))).strip()


def topic(net, q, since=0, until=0, review=False, n=TOPIC, tier=4, any_=False, sort="relevant"):
    """按主题找：候选论文，相关的在前。返回 (论文, 一共命中多少, 没选的)。论文里的 W 是论文库的记录，at 是相关程度排第几。花 10–40 个额度。"""
    q, out, other, total, seen = words_of(q), [], [], 0, set()
    rng = (f",from_publication_date:{since}-01-01" if since else "") + (f",to_publication_date:{until}-12-31" if until else "")
    F = [f"title_and_abstract.search:{q},type:review{rng}", f"title.search:(review OR survey OR progress OR advances OR perspective OR overview),title_and_abstract.search:{q}{rng}"] if review else [f"title_and_abstract.search:{q}{rng}"]
    for f in F:                                         # 综述：先要论文库标了「综述」的；不够再要题目里写着 review、progress 的
        for page in (1, 2):
            if sum(any_ or p["free"] for p in out) >= 1.5 * n:
                break
            r = net.json(OA + "works", {"filter": f, "select": works.SEL_ORG, "per-page": 200, "page": page}, days=7, timeout=60)
            if r is None:
                if not out:
                    raise sheet.Bad(net.trouble())
                break
            total = max(total, r["meta"]["count"])
            L = [works.tidy(w) for w in r["results"]]
            at, by = {works.tail(w["id"]): i for i, w in enumerate(L)}, {works.tail(w["id"]): w for w in L}
            P, o = put([([w], "", "按主题找到", "") for w in L if not works.drop(w) and not w.get("is_retracted")])
            P.sort(key=lambda p: min(at.get(i, 999) for i in p["pdf_all"]))
            if tier < 4:
                import rank
                if not rank.T.get("zones"):
                    rank.load(net)
                rank.easy(net, P)
                for p in P:
                    rank.grade(p)
                P = [p for p in P if p.get("tier", 4) <= tier]
            for p in P:
                if flat(p["title"]) not in seen:
                    seen.add(flat(p["title"]))
                    p["W"] = [by[i] for i in p["pdf_all"] if i in by]
                    out.append(p)
            other += [dict(kind="已经撤稿，没有选", title=plain(w["title"]), doi=doi_of(w.get("doi")), year=w.get("publication_year"), oa=works.tail(w["id"])) for w in L if w.get("is_retracted")]
            if page * 200 >= r["meta"]["count"]:
                break
    for i, p in enumerate(out, 1):
        p["at"] = i
    if sort == "cited":
        out.sort(key=lambda p: -(p["cited"] or 0))
    elif sort == "new":
        out.sort(key=lambda p: p["date"] or "", reverse=True)
    if not any_:                                        # 公开能看全文的排在前面，好让用户真的拿到这么多篇；其余次序不变
        out.sort(key=lambda p: not p["free"])
    return out, total, other


def by_topic(net, T, say, halt):
    """候选早就挑好了：去掉 AI 看过说不切题的，按次序取前面这么多篇。不用联网。"""
    gone, L = set(T.get("dropped") or []), T["order"]
    C = [x for k, x in enumerate(L, 1) if k not in gone]
    C, rest = C[:T["n"]], [x for x in C[T["n"]:] if x["free"] and not T.get("any")]
    P, other = put([(x["W"], f"相关程度第 {x['at']}", "按主题找到", "") for x in C], say)
    top = max([x["at"] for x in C], default=0)
    left = [x for x in T.get("closed") or [] if x["at"] < top and x["title"] not in {y["title"] for y in C}]
    other += [dict(kind="排得更靠前，但是没有公开全文，没有选", title=x["title"], doi=x["doi"], year=x["year"], oa="") for x in left]
    other += [dict(kind="AI 看过题目，不切题", title=x["title"], doi=x["doi"], year=x["year"], oa=x["oa"]) for k, x in enumerate(L, 1) if k in gone]
    spare = put([(x["W"], f"相关程度第 {x['at']}", "按主题找到", "") for x in rest])[0]
    spare.sort(key=lambda p: next(i for i, x in enumerate(rest) if p["oa"] in {works.tail(w["id"]) for w in x["W"]}))
    say(f"按主题选好 {len(P)} 篇")
    return who_of(T, spare=spare, q=T["q"], total=T["total"], passed=len(left), want=T["n"], since=T.get("since") or 0, until=T.get("until") or 0, review=bool(T.get("review")), sort=T.get("sort") or "", why=f"检索式：{T['q']}"), P, other + (T.get("other") or []), []
