# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""学术成果统计：这个人（机构）的全部论文，写在下载清单的最后。只用列目录、核验时已经查到的数据来数，不另外联网。
查不到、数不准的那一行就不写，不拿 0 充数。"""
import re
from common import flat
import naming

MAIN = {"nature": ("0028-0836", "1476-4687"), "science": ("0036-8075", "1095-9203"), "cell": ("0092-8674", "1097-4172")}
NATURE = re.compile(r"(?i)^nature (?!(and|\+|culture|based|conservation|environment|sciences?|precedings|india|africa|middle|index|china|digest)\b)[a-z]")      # 名字以 Nature 开头、但不是 Nature 出版集团办的，要排除
SCIENCE = {flat(x) for x in ("Science Advances", "Science Translational Medicine", "Science Immunology", "Science Signaling", "Science Robotics", "Science's STKE")}
CELL = {flat(x) for x in ("Cancer Cell", "Cell Biomaterials", "Cell Chemical Biology", "Chemistry & Biology", "Cell Genomics", "Cell Host & Microbe", "Cell Metabolism", "Cell Reports", "Cell Reports Medicine", "Cell Reports Methods", "Cell Reports Physical Science", "Cell Reports Sustainability",
                          "Cell Stem Cell", "Cell Systems", "Chem", "Chem Catalysis", "Current Biology", "Developmental Cell", "Device", "Immunity", "iScience", "Joule", "Matter", "Med", "Molecular Cell", "Neuron", "Newton", "Nexus", "One Earth", "Patterns", "Structure", "STAR Protocols")}
RULE = "CNS 子刊指：Nature 系列（刊名以 Nature 开头的，包括 Nature Reviews）、Science 的 5 种子刊、Cell Press 自己办的期刊（包括 Trends 系列）；Scientific Reports、npj 系列、Communications 系列和合作期刊不算"


def cns(p):
    """1 = Nature、Science、Cell 正刊；2 = 子刊；0 = 都不是。"""
    if p.get("is_pre"):
        return 0
    I, N = {str(i).upper() for i in p.get("issn") or []}, {re.sub(r"\s*\(.*\)$", "", x or "").strip() for x in (p.get("journal"), p.get("jname"), naming.journal(p))} - {""}
    if any(I & set(v) for v in MAIN.values()) or not I and {n.lower() for n in N} & set(MAIN):
        return 1
    if any(NATURE.match(n) or flat(n) in SCIENCE or flat(n) in CELL and not (flat(n) in ("chem", "med", "matter", "device", "nexus", "newton", "structure", "patterns", "immunity") and not I) or re.match(r"(?i)trends in [a-z]", n) for n in N):
        return 2
    return 0


def hindex(C):
    """有 h 篇论文各被引至少 h 次，最大的 h。"""
    return sum(c >= i for i, c in enumerate(sorted(C, reverse=True), 1))


def honor(w):
    """本人在 ORCID 上登记的现任职务是教授的，称呼里才写「教授」；查不到就只写名字。"""
    now = [j for j in w.get("jobs") or [] if j.endswith("年至今）") or not re.search(r"\d{4}）$", j)]
    return "教授" if any(re.search(r"(?i)\b(?<!assistant )(?<!associate )(?<!adjunct )(?<!visiting )(?<!research )professor\b|(?<!副)(?<!助理)(?<!客座)教授", j) for j in now) else ""


def rows(S):
    """[(指标, 数量)] 和要写在表下面的说明。照清单、按主题下载的，不是哪一个人的成果，不统计。"""
    if S["who"].get("kind") == "set":
        return [], []
    P = [p for p in S["papers"] if p["status"] == "确认"]
    wait, org = sum(p["status"] == "待核" for p in S["papers"]), S["who"].get("kind") == "org"
    out, tips, n = [], [], lambda f: sum(bool(f(p)) for p in P)
    row = lambda k, v, unit="篇": out.append((k, f"{v}{unit}"))
    if not P:
        return [], []
    row("检索到的论文", len(P))
    has = lambda p, x: x in (p.get("role") or [])
    if not org:
        first, co, corr = (lambda p: has(p, "第一作者")), (lambda p: has(p, "共同第一作者")), (lambda p: has(p, "通讯作者"))
        rest = [p for p in P if not (first(p) or co(p) or corr(p))]
        vague = [p for p in rest if not p.get("web") and (p.get("last") or p["me"] == p["nauth"] - 1 and not p.get("ncorr") and not p.get("role2") and not p.get("many"))]      # 排在最后一位，哪里都没有写谁是通讯作者
        guess = [p for p in rest if p not in vague and not p.get("role2") and not p.get("web")]      # 不是第一位也不是通讯作者（论文库登记的是别人，或者排在中间），只差没有看到作者分工的原文
        row("第一作者论文", n(first))
        if any(p.get("role2") or p.get("web") for p in P):      # 共同第一作者只印在论文正文里：一篇正文都没看过，就数不出来
            row("共同第一作者论文", n(co))
        row("通讯作者论文", n(corr))
        if any(corr(p) and (p.get("corrs") or p.get("ncorr")) for p in P):
            row("独立通讯作者论文", n(lambda p: corr(p) and (p.get("corrs") or p.get("ncorr")) == 1))
        row("普通合作署名论文", len(rest) - len(vague))
        both = n(lambda p: (first(p) or co(p)) and corr(p))
        if both:
            tips.append(f"有 {both} 篇既是第一作者（或共同第一作者）又是通讯作者，两行都算了")
        if rest:
            tips.append("普通合作署名论文，指本人不是第一作者、共同第一作者，也不是通讯作者的论文" + ("，都逐篇看过正文、PMC 或期刊网页" if not guess and len(rest) > len(vague) else ""))
        if guess:
            tips.append(f"普通合作署名论文里有 {len(guess)} 篇没有看到作者分工的原文（没有下载到正文，网上也没有写），是按署名位置和论文库登记的通讯作者算的，个别的可能是共同第一作者或共同通讯作者")
        if vague:
            tips.append(f"有 {len(vague)} 篇排在最后一位，论文和网页上都没有写谁是通讯作者，没有算进上面任何一类作者")
    a, b = n(lambda p: cns(p) == 1), n(lambda p: cns(p) == 2)
    row("CNS正刊论文", a), row("CNS子刊论文", b)
    if b:
        tips.append(RULE)
    if any((p.get("zone") or [0])[0] for p in P):
        row("中科院一区论文", n(lambda p: (p.get("zone") or [0])[0] == 1))
        tips.append("中科院一区按大类分区算，用的是 2025 年版（中科院文献情报中心已经停止更新，这是最后一版）")
    C = [p["cited"] for p in P if p.get("cited") is not None]
    if len(C) == len(P):
        row("总被引次数", sum(C), "次")
        out.append(("H指数", str(hindex(C))))
        tips.append("被引次数和 H 指数按 OpenAlex 的数据算，和 Google Scholar、Web of Science 的数字会不一样")
    N = [p for p in P if (p.get("news") or {}).get("when") and "Crossref" not in (p["news"].get("miss") or [])]
    if N:
        bad = n(lambda p: (p.get("news") or {}).get("out"))
        row("撤稿论文", bad)
        row("发表勘误的论文", n(lambda p: any(i["kind"] in ("更正", "部分撤回") for i in (p.get("news") or {}).get("items") or [])))
        tips.append(f"撤稿和勘误核验于 {max(p['news']['when'] for p in N)}" + (f"，有 {len(P) - len(N)} 篇没有查成" if len(N) < len(P) else "") + "；未查到记录 ≠ 保证未被撤回")
    if S.get("since") or S.get("until"):
        tips.insert(0, f"只统计了 {S.get('since') or '最早'}–{S.get('until') or '现在'} 年发表的论文")
    if wait:
        tips.insert(0, f"另有 {wait} 篇拿不准是不是本人的，没有算进来")
    return out, tips
