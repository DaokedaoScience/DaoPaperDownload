# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""机构（大学、研究所，或者其中的一个学院、中心）的论文：按论文上的署名单位列目录。
课题组不走这里：课题组按负责人认，用 who。"""
import time
from concurrent.futures import ThreadPoolExecutor
from common import flat, plain
from who import OA, Choose, look, num
import works

CAP = 5000                                              # 一次最多列这么多篇，再多就请用户缩小范围
TYPES = "article|review|preprint|letter|book-chapter"
KIND = {"education": "高校", "facility": "研究机构", "healthcare": "医院", "company": "企业", "government": "政府机构", "nonprofit": "非营利机构", "funder": "资助机构", "archive": "档案馆或图书馆", "other": "其他"}


def flt(T):
    f = "authorships.institutions.lineage:" + T["id"]
    if T.get("unit"):
        f += f',raw_affiliation_strings.search:"{T["unit"]}"'
    if T.get("since"):
        f += f",from_publication_date:{T['since']}-01-01"
    if T.get("until"):
        f += f",to_publication_date:{T['until']}-12-31"
    return f + ",is_paratext:false,type:" + TYPES


def match(net, names):
    """这些名字对得上哪些机构：(名字一字不差的, 只是相近的)，都是 OpenAlex 取一条记录用的编号。几个名字（中文、英文）都对得上的优先。"""
    full, near = {}, []
    for n in names:
        r = net.json("https://api.ror.org/v2/organizations", {"query": n}, days=90)
        for it in (r or {}).get("items", [])[:10]:
            k = "ror:" + num(it["id"])
            if any(plain(x["value"]).lower() == n.strip().lower() for x in it.get("names", [])):
                full[k] = full.get(k, 0) + 1
            near.append(k)
    if not near:
        near = [num(x["id"]) for n in names for x in (look(net, "institutions", n, days=90)[0] or [])]
    top = max(full.values(), default=0)
    return [k for k, v in full.items() if v == top], [k for k in dict.fromkeys(near) if k not in full]


def record(net, k, unit="", since=None, until=None):
    """一个机构的基本情况。论文库里没有它就返回 None。"""
    o = net.json(OA + "institutions/" + k, {"select": "id,display_name,display_name_alternatives,country_code,type,works_count,cited_by_count,homepage_url,geo,associated_institutions"}, days=30)
    if not o:
        return None
    zh = [x for x in o.get("display_name_alternatives") or [] if any("\u4e00" <= c <= "\u9fff" for c in x)]
    return dict(kind="org", id=num(o["id"]), ids=[num(o["id"])], name=o["display_name"], unit=(unit or "").strip().strip('"'), since=since, until=until, zh=zh[0] if zh else "", type=KIND.get(o.get("type"), o.get("type") or ""),
                place="，".join(x for x in ((o.get("geo") or {}).get("city"), (o.get("geo") or {}).get("country")) if x), site=o.get("homepage_url") or "", works=o.get("works_count") or 0, cited=o.get("cited_by_count") or 0,
                parent=[x["display_name"] for x in o.get("associated_institutions") or [] if x.get("relationship") == "parent"][:2])


def find(net, names, unit="", since=None, until=None, id=""):
    """认机构。名字一字不差的只有一个（或者已经选定了编号 id），就返回它的档案（含符合条件的论文数、按年的数量）；有好几个、或者只有相近的，抛 Choose。"""
    full, near = ([id], []) if id else match(net, names)
    L = [T for T in (record(net, k, unit, since, until) for k in (full or near)[:5]) if T]
    if not L and net.down:
        raise Choose("连不上查机构用的网站（ROR、OpenAlex）", "later")
    if not L:
        raise Choose(f"没查到机构「{names[0] if names else ''}」。请写上官方英文全名：run.py org \"中文名|English name\"。")
    if len(L) > 1 or not full:
        raise Choose("" if full else f"没有名字和「{'」「'.join(names)}」完全一样的机构，只有相近的。", "many" if full else "check", L, len(full or near) - 5)
    T = L[0]
    r = net.json(OA + "works", {"filter": flt(T), "group_by": "publication_year"}, days=3)
    if r is None:
        raise Choose(net.trouble(), "later")
    T["years"] = {int(g["key"]): g["count"] for g in r.get("group_by", []) if str(g.get("key")).isdigit()}
    T["count"] = sum(T["years"].values())
    if not T["count"] and T["unit"]:
        raise Choose(f"{T['name']} 的论文里，署名单位没有写着「{T['unit']}」的。换一种英文写法再跑一次（例如 School of Economics、Department of Economics、College of Chemistry）。")
    return T


def title(T):
    return f"{T['zh']}（{T['name']}）" if T["zh"] else T["name"]


def facts(T):
    """一个机构的基本信息，一条一行：给 AI 核对，也给用户挑。"""
    L = ["，".join(x for x in (T["type"], T["place"]) if x)] + ["上级机构：" + "；".join(T["parent"])] * bool(T["parent"]) + ["官网：" + T["site"]] * bool(T["site"]) + [f"论文：论文库里 {T['works']} 条记录，被引 {T['cited']} 次"]
    if "count" in T:
        rng = (f"{T['since']} 年" if T.get("since") and T.get("since") == T.get("until") else f"{T['since'] or '最早'}–{T['until'] or '现在'} 年" if T.get("since") or T.get("until") else "不限年份") + (f"，署名单位里带「{T['unit']}」" if T["unit"] else "")
        L.append(f"要下载的范围（{rng}）：" + (f"最多 {T['count']} 篇。里面有些是和别的单位的「{T['unit']}」合作的，列目录时逐篇核对，去掉这些" if T["unit"] else f"共 {T['count']} 篇"))
    return [x for x in L if x]


def gather(net, T, say):
    """列出机构的论文。返回 (who 档案, 论文, 没收的记录, 没查成的库)。"""
    tail, f = works.tail, flt(T)
    W, miss, total = {}, [], 0
    for page in range(1, CAP // 200 + 1):               # 按页码翻：没有密钥的，论文库不让用 cursor 翻页
        r = net.json(OA + "works", {"filter": f, "select": works.SEL_ORG, "per-page": 200, "page": page, "sort": "publication_date:desc"}, days=2, timeout=90)
        if not r:
            miss.append(net.trouble() + "，目录没取全")
            break
        total = (r.get("meta") or {}).get("count") or total
        W.update((w["id"], works.tidy(w)) for w in r["results"])
        say(f"论文库取回 {len(W)} 条记录（共 {total} 条）")
        if page * 200 >= total or not r["results"]:
            break
    if total > CAP and not miss:
        miss.append(f"这个范围共 {total} 篇，超过一次 {CAP} 篇的上限，只列了最新的 {len(W)} 篇")
    unit, idx, att = flat(T.get("unit")), {}, {}

    def ours(A):
        """本机构的作者是名单里的哪几位。限定了学院、中心的，要他写本机构的那一条单位里就有它：论文里写着它的，也可能是合作者所在的别的大学。"""
        out = []
        for i, a in enumerate(A):
            ids = {tail(x.get("id")) for x in a.get("institutions") or [] if any(tail(l) == T["id"] for l in (x.get("lineage") or [x.get("id")]))}
            raw = [y.get("raw_affiliation_string") for y in a.get("affiliations") or [] if ids & {tail(z) for z in y.get("institution_ids") or []}] or a.get("raw_affiliation_strings") or []
            if ids and (not unit or unit in flat(" ".join(x for x in raw if x))):
                out.append(i)
        return out
    big = [w for w in W.values() if len(w["authorships"]) >= 100 and not ours(w["authorships"])]
    if unit:                                            # 论文库的列表每篇只给前 100 位作者：取全了再核对（按编号取，不花额度）
        with ThreadPoolExecutor(4) as ex:
            for w, o in zip(big, ex.map(lambda w: net.json(OA + "works/" + tail(w["id"]), {"select": "id,authorships"}, days=30, timeout=90), big)):
                w["authorships"] = (o or {}).get("authorships") or w["authorships"]
    else:
        for w in big:
            w["authorships"].append(works.beyond(institutions=[dict(id=T["id"], display_name=T["name"])]))
    for k, w in W.items():
        hit = ours(w["authorships"])
        if hit:
            idx[k] = hit
            att[k] = (hit[0], "确认", f"署名单位是 {T['name']}" + (f"（{T['unit']}）" if T.get("unit") else ""))

    def role(w, i):
        A, hit, r = w["authorships"], idx[w["id"]], []
        if 0 in hit:
            r.append("第一作者单位")
        if any(A[j].get("is_corresponding") for j in hit):
            r.append("通讯作者单位")
        elif not any(a.get("is_corresponding") for a in A) and len(A) > 1 and len(A) - 1 in hit and not works.many(A):
            r.append("通讯作者单位（论文库没登记通讯作者，按惯例看最后一位作者）")
        return r, False
    if unit and len(idx) < len(W):
        say(f"有 {len(W) - len(idx)} 篇里的「{T['unit']}」是别的单位的，不算")
    P, other = works.merge(W, att, {}, False, say, role)
    for p in P:
        p.update(org=True, role2=True, norg=len(idx.get("https://openalex.org/" + p["oa"], [])) or 1)
    who = dict(kind="org", name=T["name"], zh=T.get("zh", ""), en=[T["name"]], inst=T["name"], home=[T["id"]], home_name=T["name"], orcid="", ids=[T["id"]], unit=T.get("unit", ""), topics=[], mails=[], pages=[], picked=T.get("picked", False),
               why="按论文上的署名单位认定" + (f"，限定「{T['unit']}」" if T.get("unit") else ""), when=time.strftime("%Y-%m-%d"))
    return who, P, other, miss
