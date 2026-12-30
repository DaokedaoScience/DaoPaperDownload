# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""认人：姓名 + 待过的机构（现在的、以前的、读书的都行）→ 这个人的 ORCID、OpenAlex 作者编号、履历。
只有一位候选人就认定他，不用问用户；有好几位就抛 Choose，带上每一位的档案，请用户选。找人用的查询几乎都不花 OpenAlex 的额度。"""
import re, time, unicodedata
from concurrent.futures import ThreadPoolExecutor
from common import plain

OA = "https://api.openalex.org/"
ZH = re.compile(r"[\u4e00-\u9fff]")


class Choose(Exception):
    """一时认不定。文字是给 AI 看的说明。kind：many = 有好几位候选人，请用户选；check = 查到的人和用户说的有出入，AI 先核实；none = 没查到；later = 论文库一时连不上、额度用完了，过后再查。
    people：每位候选人（或机构）的档案；more：没列出来的大约还有几位。"""

    def __init__(self, text, kind="none", people=(), more=0):
        super().__init__(text)
        self.kind, self.people, self.more = kind, list(people), max(0, more)


def letters(s):
    s = unicodedata.normalize("NFKD", str(s or "")).lower()
    return "".join(c for c in s if not unicodedata.combining(c))


def short(ini, g):
    """ini 像不像 g 的缩写：首字母相同，其余字母按顺序出现（xm ↔ xiaoming）。"""
    if not ini or not g or ini[0] != g[0] or len(ini) > 4:
        return False
    it = iter(g[1:])
    return all(c in it for c in ini[1:])


class Name:
    """一个人的署名写法。判断论文上的某个署名是不是同一个名字：2 = 全名对上，1 = 只有缩写对上，0 = 不是。"""

    def __init__(self, zh="", en=()):
        self.zh = zh if ZH.search(zh or "") else ""
        self.forms, self.fam = [], {}                   # fam：姓由几段组成（Wolfe-Simon → wolfe、simon）
        for e in en:
            e = plain(e)
            if "," in e:
                fam, giv = [x.strip() for x in e.split(",", 1)]
            else:
                t = e.split()
                fam, giv = (t[-1], " ".join(t[:-1])) if len(t) > 1 else (e, "")
            syl = [x for x in re.split(r"[^a-z]+", letters(giv)) if x]
            if len(syl) == 1 and re.search(r"[a-z][A-Z]", giv):     # XiaoMing 这种连写
                syl = [letters(x) for x in re.findall(r"[A-Z][a-z]*", giv)]
            f = re.sub(r"[^a-z]", "", letters(fam))
            self.fam[f] = [x for x in re.split(r"[^a-z]+", letters(fam)) if x]
            if f and (f, tuple(syl)) not in self.forms:
                self.forms.append((f, tuple(syl)))
        self.en = [plain(e) for e in en]

    def match(self, raw):
        raw = plain(raw)
        if self.zh and re.sub(r"\s", "", raw) == self.zh:
            return 2
        tk = [x for x in re.split(r"[^a-z]+", letters(raw)) if x]
        best = 0
        for fam, syl in self.forms:
            g = "".join(syl)
            for rest in [r for k in range(1, max(2, len(self.fam[fam]) + 1)) for r, f in ((tk[:-k], tk[-k:]), (tk[k:], tk[:k])) if "".join(f) == fam]:      # 复姓（Wolfe-Simon）在署名里是分开的几段
                full = "".join(x for x in rest if len(x) > 1)
                if g and (full == g or "".join(rest) == g):
                    return 2
                ini = "".join(x[0] for x in rest)
                if g and rest and all(len(x) <= 2 for x in rest) and (short("".join(rest), g) if len(syl) == 1 else "".join(rest) in (g[0], "".join(x[0] for x in syl)) or ini == g[0]):
                    best = 1
            if len(tk) == 1 and g and tk[0] in (g + fam, fam + g):
                return 2
        return best

    def initials(self):
        """通讯作者那一行里可能出现的写法，拼成正则。"""
        out = []
        for fam, syl in self.forms:
            if not syl:
                continue
            F, G = r"[\s\-‐–]?".join(x.capitalize() for x in self.fam[fam]), [x.capitalize() for x in syl]
            many = r"[\s.\-‐–]*".join(x[0] for x in G)
            z = "(?![A-Za-z])"                          # 姓名后面常常紧跟单位的数字上标，不能用 \b
            out += [rf"\b{many}\.?[\s\-]?{F[0]}{z}\.?", rf"\b{G[0][0]}\.?\s?{F}{z}", rf"\b{F},?\s{G[0][0]}{z}", rf"\b{F},?\s*{'[ -]?'.join(G)}{z}",
                    rf"(?i:\b{'[ -]?'.join(G)}(?:\s+[A-Z]\.?)?\s+{F}{z})"]
            if len(G) == 1 and len(G[0]) > 4:           # 连写的双字名：X.-M.Z. 也认
                out.append(rf"\b{G[0][0]}\.?[\s\-‐–]?[{G[0][2:].upper()}]\.?[\s\-]?{F[0]}{z}\.?")
        if self.zh:
            out.append(self.zh)
        return "|".join(out) or r"(?!x)x"

    def owns(self, mail):
        """这个邮箱像不像本人的。"""
        loc = re.sub(r"[^a-z]", "", mail.split("@")[0].lower())
        for fam, syl in self.forms:
            g = "".join(syl)
            ini = "".join(x[0] for x in syl)
            rest = loc.replace(fam, "", 1) if fam in loc else None
            if g and (rest is not None and (rest == g or rest == ini or short(rest, g)) or loc == g or (len(g) >= 5 and loc.startswith(g))):
                return True
        return False


def num(u):
    return (u or "").rsplit("/", 1)[-1]


def look(net, kind, q, flt="", days=7):
    """论文库的联想查询：按名字找作者（authors）、机构（institutions）。不花额度；一次最多给 10 条，名字完全一样的排在最前面。
    返回 (结果, 总数)；连不上返回 (None, 0)。"""
    r = net.json(OA + "autocomplete/" + kind, dict({"q": q}, **({"filter": flt} if flt else {})), days=days)
    return (None, 0) if r is None else (r.get("results") or [], (r.get("meta") or {}).get("count") or 0)


def fetch(net, ids):
    """按编号（或者 orcid:…）取作者记录，不花额度。"""
    with ThreadPoolExecutor(4) as ex:
        return [_brief(x) for x in ex.map(lambda i: net.json(OA + "authors/" + i, days=7), dict.fromkeys(ids)) if x]


def institution(net, names):
    """机构名（中英文都行）→ [(OpenAlex 编号, 英文名)]，第一个是主机构。"""
    out = []
    for n in names:
        if not n:
            continue
        got = None
        r = net.json("https://api.ror.org/v2/organizations", {"query": n}, days=90)
        for it in (r or {}).get("items", [])[:5]:
            al = [x["value"] for x in it.get("names", [])]
            if any(plain(x).lower() == n.strip().lower() for x in al) or not got:
                hit = any(plain(x).lower() == n.strip().lower() for x in al)
                if got and not hit:
                    continue
                o = net.json(OA + "institutions/ror:" + num(it["id"]), {"select": "id,display_name"}, days=90)
                if o:
                    got = (num(o["id"]), o["display_name"])
                    if hit:
                        break
        if not got:
            L = look(net, "institutions", n, days=90)[0]
            if L:
                got = (num(L[0]["id"]), L[0]["display_name"])
        if got and got not in out:
            out.append(got)
    return out


def wikidata(net, name):
    """维基数据：按姓名找人，返回 [{en, orcid, page}]。中文名在这里最容易对上英文署名。"""
    r = net.json("https://www.wikidata.org/w/api.php", {"action": "query", "list": "search", "format": "json", "srlimit": 5, "srsearch": f"{name} haswbstatement:P31=Q5"}, days=30)
    ids = [x["title"] for x in ((r or {}).get("query") or {}).get("search", [])]
    if not ids:
        return []
    r = net.json("https://www.wikidata.org/w/api.php", {"action": "wbgetentities", "format": "json", "ids": "|".join(ids), "props": "labels|aliases|claims", "languages": "en|zh|zh-cn|zh-hans"}, days=30)
    out = []
    for e in ((r or {}).get("entities") or {}).values():
        lab = {v["value"] for v in (e.get("labels") or {}).values()} | {x["value"] for v in (e.get("aliases") or {}).values() for x in v}
        val = lambda p: [((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") for c in (e.get("claims") or {}).get(p, [])]
        o = [x for x in val("P496") if x]
        if o and any(plain(x).lower() == name.lower() for x in lab):
            en = [x for x in lab if not ZH.search(x)]
            first = ((e.get("labels") or {}).get("en") or {}).get("value")
            out.append({"en": ([first] if first else []) + [x for x in en if x != first], "orcid": o[0], "page": [x for x in val("P856") if x][:2]})
    return out


def same_name(net, en):
    """全库里叫这个名字的作者有多少个。不到 10 个时数得准，更多时是个大概的数。"""
    L, n = look(net, "authors", en, days=30)
    k = sum(Name("", [en]).match(x["display_name"]) == 2 for x in L or [])
    return 9999 if L is None else k if k < 10 else n


# 一个拼音音节。连写的名字（xiaoming）靠它拆成两个字，好补上带连字符的写法
PY = re.compile(r"(?![iuv])(?:zh|ch|sh|[bpmfdtnlgkhjqxrzcsyw])?(?:iang|iong|uang|ang|eng|ing|ong|iao|ian|uai|uan|van|ai|ei|ao|ou|an|en|in|un|vn|ia|ie|iu|ua|ui|uo|ue|ve|er|a|o|e|i|u|v)")


def spell(en):
    """一个英文署名在论文库里可能的几种写法：原样；两个字合写、带连字符；姓放在前面。不是中文名字的拼音就只用原样。"""
    me, out = Name("", [en]), [plain(en)]
    if not me.forms:
        return out
    fam, syl = me.forms[0]
    giv = "".join(syl)
    if len(syl) == 1 and not PY.fullmatch(giv):
        two = [(giv[:i], giv[i:]) for i in range(1, len(giv)) if PY.fullmatch(giv[:i]) and PY.fullmatch(giv[i:])]
        syl = two[0] if len(two) == 1 else syl
    if syl and PY.fullmatch(fam) and all(PY.fullmatch(x) for x in syl):
        F, G = fam.capitalize(), giv.capitalize()
        out += [f"{G} {F}", f"{F} {G}"] + ["-".join(x.capitalize() for x in syl) + " " + F] * (len(syl) > 1)
    return list({x.lower(): x for x in reversed(out)}.values())[::-1]


def _brief(a):
    Y, T = [x for x in a.get("affiliations", []) if x.get("years")], (a.get("topics") or [])[:8]
    aff = sorted(((x["institution"]["display_name"], min(x["years"]), max(x["years"]), len(set(x["years"]))) for x in Y), key=lambda x: -x[2])
    return dict(id=num(a["id"]), name=a["display_name"], orcid=num(a.get("orcid")), works=a["works_count"], cited=a["cited_by_count"], h=(a.get("summary_stats") or {}).get("h_index") or 0,
                aff=aff, last=[x["display_name"] for x in a.get("last_known_institutions") or []][:2], inst={num(x["institution"]["id"]): [min(x["years"]), max(x["years"])] for x in Y},
                stay={num(x["institution"]["id"]): len(set(x["years"])) for x in Y}, topics=[t["display_name"] for t in T[:4]], tid=[num(t["id"]) for t in T],
                theme=[(f'{t["display_name"]} {t["subfield"]["display_name"]} {t["field"]["display_name"]}'.lower(), t.get("count") or 1) for t in T])


def span(y0, y1):
    return f"{y0}–{y1}" if y0 != y1 else str(y0)


def career(rows):
    """几条记录里的单位并到一起：[(单位, 最早年份, 最晚年份, 有论文的年数)]，年数多的在前。"""
    car = {}
    for c in rows:
        for n, y0, y1, k in c["aff"]:
            o = car.get(n, (n, y0, y1, 0))
            car[n] = (n, min(o[1], y0), max(o[2], y1), max(o[3], k))
    return sorted(car.values(), key=lambda x: (-x[3], -x[2]))


# ---------- 找候选人 ----------
VAGUE = set("the and for with science sciences engineering technology studies study research theory applied general school college department faculty institute systems system analysis methods international advanced".split())
# OpenAlex 的学科编号和名字里的词。同名的人太多时，先按学科缩小范围
FIELDS = {11: "agricultural agriculture biological biology", 12: "arts humanities history philosophy literature", 13: "biochemistry genetics molecular", 14: "business management accounting", 15: "chemical", 16: "chemistry",
          17: "computer", 18: "decision", 19: "earth planetary geology", 20: "economics econometrics finance", 21: "energy", 22: "engineering", 23: "environmental", 24: "immunology microbiology", 25: "materials", 26: "mathematics statistics",
          27: "medicine medical", 28: "neuroscience", 29: "nursing", 30: "pharmacology toxicology pharmaceutics pharmacy", 31: "physics astronomy", 32: "psychology", 33: "social sociology law education", 34: "veterinary", 35: "dentistry", 36: "health"}


# 学院名的英文和论文库的学科名对不上的，换成对得上的词
ALIAS = {"life": "biology biochemistry genetics molecular neuroscience immunology", "information": "information computer", "automation": "automation control robotics", "administration": "administration management", "foreign": "language linguistics literature",
         "marxism": "political philosophy history", "marxist": "political philosophy history", "journalism": "journalism communication media", "civil": "civil structural", "public": "public health management administration policy"}


def direction(s):
    """用户说的学院、专业、方向（英文）→ (用来和研究主题比对的词根, OpenAlex 的学科编号)。"""
    raw = [w for w in re.split(r"[^a-z]+", s.lower()) if len(w) > 2]
    L = list(dict.fromkeys(x for w in [w for w in raw if w not in VAGUE] or raw for x in ALIAS.get(w, w).split()))
    return [rf"\b{w[:6]}" if len(w) > 4 else rf"\b{w}s?\b" for w in L], [str(k) for k, v in FIELDS.items() if set(L) & set(v.split())]


def find(net, me, names, at=(), fields=(), pay=True):
    """论文库里叫这个名字的作者。at：只要在这些机构发表过论文的；fields：只要这些学科的，同名的太多时才用。返回 (记录, 没看到的大约还有几位)。
    先用不花额度的联想查询。它一次最多给 10 位：10 位全是同名的，说明后面还有，才按条件查（一次 10 个额度，最多 100 位）。"""
    inst, fld = ["affiliations.institution.id:" + "|".join(sorted(at))] if at else [], ["topics.field.id:" + "|".join(fields)] if fields else []
    same = lambda L: [num(x["id"]) for x in L or [] if me.match(x["display_name"]) == 2]
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(lambda q: look(net, "authors", q, ",".join(inst)), names))
    if all(L is None for L, _ in got):
        raise Choose(net.trouble(), "later")
    rows, ids, more, need = {}, [], 0, {}
    for q, (L, n) in zip(names, got):
        hit, lim = same(L), inst
        if len(hit) == 10 and fld:
            F, m = look(net, "authors", q, ",".join(inst + fld))
            if same(F):
                hit, n, lim = same(F), m, inst + fld
        if len(hit) == 10 and n > 10:
            need.setdefault(",".join(lim), []).append((f'"{q}"', n))
        ids += hit
    for lim, Q in need.items():                         # 几种写法合成一次查，只花一次的额度
        r = net.json(OA + "authors", {"filter": "display_name.search:" + " OR ".join(q for q, _ in Q) + ("," + lim if lim else ""), "per-page": 100, "sort": "works_count:desc"}, days=7) if pay else None
        rows.update((num(x["id"]), _brief(x)) for x in (r or {}).get("results", []) if me.match(x["display_name"]) == 2)
        more = max(more, r["meta"]["count"] - 100 if r else max(n for _, n in Q) - 10)
    for x in fetch(net, [i for i in ids if i not in rows]):
        rows[x["id"]] = x
    return list(rows.values()), more


WIDE = {"I19820366", "I4210165038", "I1327237609"}      # 中国科学院、中国科学院大学、教育部：下面有上百个单位，都待过也说明不了是同一个人


def one(x, g, rare=False):
    """记录 x 和这一组记录 g 是不是同一个人：0 = 不是，越大越像。论文库常把一个人拆成几条：都登记了 ORCID 的看 ORCID，不然看单位和研究主题。rare：全库里叫这个名字的只有一两位。
    用清华、北大、浙大的 4 个最常见的名字核对过，1.7 万对 ORCID 不同的同名者：两个 ORCID 的规则一对也没有并错；没登记 ORCID 的规则（两个以上主题相同）千分之七。"""
    o, T, I = {y["orcid"] for y in g if y["orcid"]}, {t for y in g for t in y["tid"]}, {i for y in g for i in y["inst"]}
    k, near = len(T & set(x["tid"])), len(I & set(x["inst"]))
    if x["orcid"] and o:                                # 一个人登记了两个 ORCID 的：最主要的主题互相对得上，单位有三个以上、而且一半以上相同。待过几十上百个单位的，多半已经混进了别人，要两边都有一半相同
        a, b = sorted((len(I), len(x["inst"])))
        main = any(y["tid"][:1] and y["tid"][0] in x["tid"][:3] and x["tid"][0] in y["tid"][:3] for y in g if x["tid"])
        ok = x["orcid"] in o or main and k >= 2 and len((I & set(x["inst"])) - WIDE) >= 3 and near >= .5 * (b if b >= 40 else a)
    elif x["inst"] and I and not near:                  # 单位一个都对不上
        ok = False
    else:
        ok = k >= 2 or k == 1 and (rare or bool(near) and (x["works"] <= 3 or x["tid"][0] in T))
    return ok and (x["orcid"] in o) * 10000 + k * 100 + near + 1


def lately(g, here):
    """这个人最近几年还在所给的机构发表论文。"""
    return max((x["inst"][i][1] for x in g for i in here if i in x["inst"]), default=0) >= time.localtime().tm_year - 4


def fit(g, want):
    """这个人的研究主题里，和所说的方向（direction 给的词根）对得上的占多少（0–1）。"""
    T = [t for x in g for t in x["theme"]]
    return sum(n for t, n in T if any(re.search(w, t) for w in want)) / (sum(n for _, n in T) or 1)


def people(rows, here=(), yr=0, want=()):
    """把同名的记录归成一个个人，留下真正的候选人，最像的排在前面。返回 (候选人, 没当成候选人的说明, 是不是没有一位方向对得上)。每位是一组记录。"""
    G, note = [], []
    for x in sorted(rows, key=lambda x: (-x["works"], x["id"])):
        g = max(G, key=lambda g: one(x, g), default=None)       # 和几个人都对得上的，归到最像的那一位
        g.append(x) if g and one(x, g) else G.append([x])
    n = lambda g, k="works": sum(x[k] for x in g)
    stay = lambda g: max((x["stay"].get(i, 0) for x in g for i in here), default=0)      # 在所给机构有论文的年数
    been = lambda g: sum(any(i in x["inst"] for x in g) for i in here)      # 所给的机构里待过几个
    near = lambda g: any(i in x["inst"] and x["inst"][i][0] <= yr + 1 and x["inst"][i][1] >= yr - 7 for x in g for i in here)      # 毕业那几年在这所学校发表过论文

    def keep(L, why):
        nonlocal G
        if L and len(L) < len(G):
            note.append(f"{len(G) - len(L)} 位{why}")
            G = L
    best = max((fit(g, want) for g in G), default=0) if want else 0
    if best:
        keep([g for g in G if fit(g, want) >= .4 * best], "研究方向对不上")
    if here:
        keep([g for g in G if been(g) == max(map(been, G))], "没有在每个所给的机构都待过")
        if yr:
            keep([g for g in G if near(g)], f"{yr} 年前后没有在那里发表过论文")
    R = [g for g in G if not here or yr or lately(g, here) or stay(g) >= 2]
    top = max(map(n, R), default=0)                     # 长期在那里的人里，论文最多的有几篇
    keep([g for g in G if (n(g) >= min(8, top / 4) if g in R else n(g) >= 8 and top < min(8, n(g) / 4) or not R)], "只有零星几篇论文，或者只在那里挂过一年名")
    G.sort(key=lambda g: (-been(g), yr or not lately(g, here), -stay(g), -n(g, "cited")))
    return G, note, bool(want) and not best


def kin(net, me, names, g):
    """论文库把这个人拆出去的其他记录：用中文名登记的、姓在前的、没登记单位的。"""
    have, ids = {x["id"] for x in g}, {}
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(lambda q: look(net, "authors", q), names))
    for q, (L, n) in zip(names, got):
        hit = [num(x["id"]) for x in L or [] if me.match(x["display_name"]) == 2]
        if ZH.search(q) or n <= 100:                    # 英文名太常见的不找：没登记单位的分不清是谁
            ids.update((i, len(hit) <= 3) for i in hit if i not in have)
    return [x for x in fetch(net, ids) if one(x, g, ids.get(x["id"], False))]


# ---------- 一个人的档案 ----------
def dig(d, *keys):
    for k in keys:
        d = (d or {}).get(k)
    return d or ""


def orcid_record(net, o):
    return net.json(f"https://pub.orcid.org/v3.0/{o}/record", days=3) if o else None


def registered(rec):
    """本人在 ORCID 里登记的：中文名、任职、学历。"""
    P, A = dig(rec, "person"), dig(rec, "activities-summary")
    s = [dig(P, "name", "family-name", "value") + dig(P, "name", "given-names", "value"), dig(P, "name", "credit-name", "value")] + [x.get("content") or "" for x in dig(P, "other-names", "other-name") or []]

    def rows(kind, key):
        out = []
        for g in dig(A, kind, "affiliation-group") or []:
            for x in g.get("summaries") or []:
                v = x.get(key) or {}
                a, b = dig(v, "start-date", "year", "value"), dig(v, "end-date", "year", "value")
                when = f"{a}–{b}" if a and b else f"{a} 年至今" if a and kind == "employments" else a or b
                out.append((b or ("9999" if kind == "employments" else a), a, "，".join(y for y in (dig(v, "role-title"), dig(v, "department-name"), dig(v, "organization", "name")) if y) + (f"（{when}）" if when else "")))
        return [t for *_, t in sorted(out, reverse=True)][:4]
    return dict(zh=[z for x in s for z in re.findall(r"[\u4e00-\u9fff]{2,}", re.sub(r"\s", "", x))], jobs=rows("employments", "employment-summary"), edu=rows("educations", "education-summary"))


def not_him(names, zh):
    """ORCID 里登记的中文名和要找的人不是同一个名字。有繁体字、生僻字的没法直接比，不算。"""
    def plain_zh(s):
        try:
            return bool(s.encode("gb2312"))
        except UnicodeEncodeError:
            return False
    return bool(zh and names) and not any(zh in x for x in names) and all(map(plain_zh, names + [zh]))


def short_title(s, n=110):
    s = plain(s)
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(" ,:;-–—") + "…"


def tops(net, ids, tid=()):
    """代表论文：在他最主要的几个研究主题（tid）里被引最多的 2 篇。不限主题的话，常见名字排在最前面的往往是混进来的别人的论文。查这个花 1 个额度；额度用完了就用联想查询，只有题目。"""
    f = "author.id:" + "|".join(ids) + (",topics.id:" + "|".join(tid) if tid else "")
    r = net.json(OA + "works", {"filter": f + ",type:article|review", "sort": "cited_by_count:desc", "per-page": 3, "select": "title,publication_year,primary_location"}, days=30)
    if r is None:
        return [(short_title(x["display_name"]), "", "") for x in (look(net, "works", "", f, days=1)[0] or [])[:2]]
    return [(short_title(x["title"]), ((x.get("primary_location") or {}).get("source") or {}).get("display_name") or "", x.get("publication_year")) for x in r.get("results", []) if x.get("title")][:2]


def facts(w):
    """一个人的基本信息，一条一行：给 AI 核对，也给用户挑人。只列查到的，不加评价。"""
    now, st = list(dict.fromkeys(w["last"])), w["stat"]
    more = [f"{x[0]}（{span(x[1], x[2])}）" for x in w["career"] if x[0] not in now][:3]
    own = (w.get("jobs") or [])[:2] + (w.get("edu") or [])[:2]
    best = "、".join(f"《{t}》" + (f"（{'，'.join(str(x) for x in (j, y) if x)}）" if j or y else "") for t, j, y in w.get("best") or [])
    return [x for x in ("现在的单位（按最近的论文）：" + "；".join(now) if now else "",
                        "其他单位（括号里是在那里发表论文的年份）：" + "；".join(more) if more else "" if now else "单位：没登记",
                        "本人登记的任职和学历：" + "；".join(own) if own else "",
                        "研究方向：" + ("；".join(w["topics"][:3]) or "没登记"),
                        f"论文：论文库里 {st['works']} 条记录，被引 {st['cited']} 次" + (f"；代表论文 {best}" if best else ""),
                        "ORCID：" + w["orcid"] if w["orcid"] else "") if x]


def title(w):
    """姓名怎么写。论文库或 ORCID 里登记过这个中文名的才写中文名：别的人可能只是拼音相同。"""
    return f"{w['zh']}（{w['en'][0]}）" if w.get("zh") and w.get("named") else w["en"][0] + ("（没有登记中文名，只是拼音相同）" if w.get("zh") else "")


def profile(net, name, zh, en, places, inst, cand, why, pages=(), note=(), named=False):
    """把一位候选人整理成档案：他的几条记录合在一起，加上 ORCID 里本人登记的内容、代表论文。"""
    pages, en = list(pages), list(en)
    en = list(dict.fromkeys(en + [c["name"] for c in cand if not ZH.search(c["name"])])) or [zh]
    listed, puts, me = set(), [], Name(zh, en)
    own = list(dict.fromkeys(c["orcid"] for c in sorted(cand, key=lambda c: -c["works"]) if c["orcid"]))
    orcid, rec = (own or [""])[0], orcid_record(net, (own or [""])[0])
    if rec:
        for g in dig(rec, "activities-summary", "works", "group") or []:
            for e in dig(g, "external-ids", "external-id") or []:
                if e.get("external-id-type") == "doi":
                    listed.add(re.sub(r"^https?://(dx\.)?doi\.org/", "", str(e.get("external-id-value") or "").strip().lower()))
        P = rec.get("person") or {}
        pages += [dig(u, "url", "value") for u in dig(P, "researcher-urls", "researcher-url") or []][:4]
        for e in [f"{dig(P, 'name', 'given-names', 'value')} {dig(P, 'name', 'family-name', 'value')}".strip()] + [x.get("content") for x in dig(P, "other-names", "other-name") or []]:
            if e and not ZH.search(e) and " " in e and e not in en and me.match(e) != 1:
                en.append(e)
        puts = [m.get("email") for m in dig(P, "emails", "email") or [] if m.get("email")]
    me = Name(zh, en)
    en = list(dict.fromkeys(me.en))
    cand = cand + kin(net, me, list(dict.fromkeys([s for e in en[:3] for s in spell(e)] + [zh] * bool(zh))), cand)
    count = {e: same_name(net, e) for e in en[:4]}      # 哪些写法是全库极少见的：只有这些写法才能放宽条件
    yrs = {}
    for c in cand:
        for i, (y0, y1) in c["inst"].items():
            o = yrs.get(i, [y0, y1])
            yrs[i] = [min(o[0], y0), max(o[1], y1)]
    here = {i for i, _ in inst}
    if not here:                                        # 没给机构：拿论文最多的那个单位当「本单位」
        b = max(cand, key=lambda c: c["works"])
        here = {max(b["stay"], key=b["stay"].get)} if b["stay"] else set()
    car, mine = career(cand), registered(rec)
    last = [x for c in sorted(cand, key=lambda c: -c["works"]) for x in c["last"]][:2] or [x[0] for x in car[:1]] or [""]
    return dict(kind="person", name=name, zh=zh, en=en, inst=places[0] if places else last[0], home=sorted(here), home_name=inst[0][1] if inst else last[0], last=[x for x in last if x], asked=[n for _, n in inst],
                orcid=orcid, orcids=own, named=bool(zh) and (named or any(c["name"] == zh for c in cand) or any(zh in x for x in mine["zh"])), ids=[c["id"] for c in cand], why=why, stat=dict(works=sum(c["works"] for c in cand), cited=sum(c["cited"] for c in cand), h=max(c["h"] for c in cand)),
                rare=[e for e, c in count.items() if c <= 5], same_name=count, span=yrs, career=sorted(car, key=lambda x: x[0] not in [n for _, n in inst])[:40], topics=list(dict.fromkeys(t for c in cand for t in c["topics"]))[:4], jobs=mine["jobs"], edu=mine["edu"], best=tops(net, [c["id"] for c in cand], list(dict.fromkeys(t for c in cand for t in c["tid"][:4]))[:3]), note=list(note),
                orcid_dois=sorted(listed), pages=[p for p in dict.fromkeys(pages) if p and p.startswith("http")][:5], mails=puts, when=time.strftime("%Y-%m-%d"))


SHOW = 8                                                # 候选人一次最多列几位


def resolve(net, a):
    """a：命令行参数（name、en、places、year、field、orcid、author、page）。只有一位候选人就返回他的档案；有好几位、没查到、和用户说的对不上，都抛 Choose。"""
    en = [x.strip() for x in re.split(r"[;；]", a.en or "") if x.strip()]
    zh = a.name if ZH.search(a.name) else ""
    if not zh and a.name not in en:
        en.insert(0, a.name)
    places = [x for x in (getattr(a, "places", None) or []) if x]
    inst = institution(net, places)
    if places and not inst and net.down:
        raise Choose("连不上查机构用的网站（ROR、OpenAlex）", "later")
    if places and not inst:
        raise Choose(f"没查到机构「{places[0]}」。请在 --at 里补上官方英文全名（--at \"中文名|English name\"）再跑一次。")
    orcid, ids, pages = num(a.orcid), [x.strip().upper() for x in (a.author or "").split(",") if x.strip()], list(a.page or [])
    here, yr, (want, fields) = {i for i, _ in inst}, getattr(a, "year", None) or 0, direction(a.field or "")
    if a.field and not want:
        raise Choose("--field 要写学科或研究方向的英文名（例如 economics、organic chemistry），请改好再跑一次。")

    def make(g, why, **k):
        return profile(net, a.name, zh, en, places, inst, g, why, pages, **k)

    def several(G, why):
        with ThreadPoolExecutor(3) as ex:
            return list(ex.map(lambda g: make(g, why), G[:SHOW]))
    if ids or orcid:                                    # 已经知道是谁
        g = fetch(net, ids or ["orcid:" + orcid])
        if not g:
            raise Choose(f"论文库里没有「{a.author or a.orcid}」这条作者记录（也可能是一时连不上，可以再跑一次）。")
        return make(g, "指定的 OpenAlex 作者编号" if ids else "指定的 ORCID")
    known = []
    for w in wikidata(net, zh or en[0]) if here else []:      # 维基数据里的人，要确认真在这个机构待过
        g = fetch(net, ["orcid:" + w["orcid"]])
        if g and here & set(g[0]["inst"]) and (not want or fit(g, want)):
            known.append((w, g))
    for w, _ in known:
        en += [x for x in w["en"] if x not in en]
    if zh and len(known) == 1:                          # 连汉字都一样，不会是只有拼音相同的别人
        pages += known[0][0]["page"]
        return make(known[0][1], "维基数据里的中文名和 ORCID，所给的机构也对得上", named=True)
    if not en:
        raise Choose(f"「{zh}」没有查到英文署名。请用 --en 写出论文上用的英文名（名在前姓在后，例如 \"Wei Zhang\"；有几种写法用分号隔开）再跑一次。")
    me, names, spot = Name(zh, en), list(dict.fromkeys([s for e in en[:3] for s in spell(e)] + [zh] * bool(zh))), "、".join(n for _, n in inst)
    rows, more = find(net, me, names, here, fields)
    rows += [x for _, g in known for x in g if x["id"] not in {y["id"] for y in rows}]
    if not rows and here:                               # 所给的机构里没有：看看别处有没有同名的。叫这个拼音的太多时，只看中文名也一样的
        L, more = find(net, me, names, (), fields, pay=False)
        G = [g for g in people(L, want=want)[0] if not more or any(x["name"] == zh for x in g)]
        raise Choose(f"在 {spot} 发表过论文的作者里，没找到署名 {'、'.join(en)} 的人。" + ("本科或硕士期间常常没有发表论文，所以按读书的学校可能查不到。" if yr else "")
                     + (f"别的单位有 {len(G)} 位{'中文名也叫「' + zh + '」' if more else '同名'}的作者。" if G else "论文库里别的单位叫这个名字的有几十位以上，没有列出来：要知道他发表论文时的单位才能找。" if more else "论文库里别处也没有同名的作者：可能是英文署名的写法不对（用 --en 换一种写法）。"),
                     "check" if G else "none", several(G, f"用户给的机构是 {spot}，论文库里没有他在那里发表论文的记录"), max(0, len(G) - SHOW))
    if not rows:
        raise Choose(f"论文库里没找到署名 {'、'.join(en)} 的作者。可能是英文署名的写法不对（用 --en 换一种写法），也可能这个人没有发表过论文。")
    other, names_zh = [], {}                            # ORCID 里登记的中文名是另一个名字的，不是他：去掉以后，剩下的人重新挑
    while True:
        G, note, odd = people([x for x in rows if x not in [y for g in other for y in g]], here, yr, want)
        ask = [x["orcid"] for g in G[:SHOW + 4] for x in g if x["orcid"] and x["orcid"] not in names_zh] if zh else []
        with ThreadPoolExecutor(2) as ex:
            names_zh.update(zip(ask, ex.map(lambda o: registered(orcid_record(net, o))["zh"], ask)))
        bad = [g for g in G if not_him([n for x in g for n in names_zh.get(x["orcid"], [])], zh)]
        if not bad:
            break
        other += bad
    if other:
        note.append(f"{len(other)} 位在 ORCID 里登记的是别的中文名（{'、'.join(list(dict.fromkeys(n for g in other for x in g for n in names_zh.get(x['orcid'], [])))[:5])}）")
    unseen = f"{net.trouble()}，同名的只看了论文最多的 10 位，还有大约 {more} 位没看" if more and (net.broke or net.busy or net.down) else ""
    if not G:
        raise Choose(f"{spot + ' 的' if spot else '论文库里的'}同名作者里，没有中文名是「{zh}」的（ORCID 里登记的都是别的名字）。")
    if odd:
        raise Choose(f"查到了同名的作者，但是没有一位的研究方向和「{a.field}」对得上。", "check", several(G, "姓名对得上，研究方向对不上"), max(more, len(G) - SHOW))
    if len(G) > 1:
        G.sort(key=lambda g: (bool(yr) or not lately(g, here), not any(x["name"] == zh or zh and any(zh in n for n in names_zh.get(x["orcid"], [])) for x in g)))      # 现在还在那里的排前面，然后是登记过这个中文名的
        raise Choose("", "many", several(G, "用户从几位候选人里选定的"), max(more, len(G) - SHOW))
    if unseen:
        raise Choose(unseen + "，所以还不能说只有这一位。", "check", several(G, "同名的人没有看全，AI 核实过的"), more)
    return make(G[0], (f"{yr} 年前后在所给机构发表过论文的同名作者只有这一位" if yr and here else "所给机构里只有这一位候选人" if here else "论文库里只有这一位候选人") + (f"，研究方向和「{a.field}」对得上" if want else ""), note=note)
