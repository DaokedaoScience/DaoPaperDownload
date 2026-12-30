# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""文件夹和 PDF 怎么起名。

  文件夹：发表时间_期刊名字_论文名字        2026-03-04_Physical Review Letters_AI-driven pilot platforms …
  正文：  发表时间_论文名字.pdf             2026-03-04_AI-driven pilot platforms ….pdf
  撤稿、更正、关注声明、手上只是预印本的，PDF 名字最前面加标记和核验日期：[RETRACTED][核验2026-12-29]2010-12-02_….pdf；撤稿的，文件夹名前面也加 [RETRACTED]

Windows 上整条路径不能超过 259 个字。放不下时，发表时间和期刊名字保持完整，论文名字截短。"""
import re
from common import cut, flat, plain, safe_name

FULL = 248                                              # 整条路径最长多少个字：离 259 留一点余地
SPARE = 75                                              # 文件夹里至少留这么多个字，给附件的名字用
BYTES = 235                                             # 苹果电脑、Linux 上一个名字最多 255 个字节，一个汉字占 3 个：按字节也留一点余地
LEAST = 50                                              # 文件夹和 PDF 的名字放不下两个完整的题目时，文件夹里的题目至少留这么多个字，其余的给 PDF


def day(p):
    """发表时间：2026-03-04；只查得到月份的是 2026-03，只查得到年份的是 2026。
    核验时从 Crossref、PubMed 查准了的用查准的；没查成的看论文库的日期：它把不知道的月和日都填成 1，所以 1 日、1 月 1 日的不当真。"""
    d = p.get("day") or re.sub(r"-01$", "", re.sub(r"-01-01$", "", str(p.get("date") or "")))
    return d or str(p.get("year") or "") or "时间不详"


def settle(cross, *others):
    """几个库给的发表时间，挑最早、最完整的。cross：Crossref 的 [年, 月, 日]，不知道的就没有；others：别的库给的「年-月-日」。
    拿不准的不写：别的库的 1 日，Crossref 没说是 1 日，就只写到月；年份和 Crossref 差一年以上的不用。"""
    C = [int(x) for x in cross or [] if str(x).isdigit()][:3]
    C = C if C and 1600 < C[0] < 2200 else []
    L = ["-".join([f"{C[0]:04d}"] + [f"{x:02d}" for x in C[1:]])] if C else []
    for s in others:
        m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", str(s or ""))
        if not m or C and abs(int(m[1]) - C[0]) > 1:
            continue
        L.append(s if m[3] != "01" else s[:7] if m[2] != "01" else s[:4])
    if not L:
        return ""
    whole = [x for x in L if len(x) == 10]
    return min(whole) if whole else max(L, key=lambda x: (len(x), [-int(y) for y in x.split("-")]))


def journal(p):
    """期刊名字。Crossref 登记的写法最规整（Physical Review D）；没有就用论文库的（Physical review. D. Particles, fields, …），把斜线两边重复的去掉一半。
    会议论文用论文集的原名：Advances in Neural Information Processing Systems 30；丛书只有一个总名字的，写是哪一本：Computer Vision – ECCV 2014。"""
    j, b = plain(p.get("jname") or p.get("journal") or ""), plain(p.get("book") or "")
    if b and "://" not in b and (p.get("kind") == "conference-paper" and not p.get("jname") or flat(j).startswith("lecturenotesin")):
        j = b
    if p.get("is_pre"):                                 # arXiv (Cornell University) → arXiv
        j = re.sub(r"(.{3,}?)\s*\([^()]*\)$", r"\1", j)
        return re.sub(r"(?i)^ssrn electronic journal$", "SSRN", j) or "预印本"
    X = [x.strip() for x in j.split("/")]
    return X[0] if len(X) > 1 and len({flat(x)[:12] for x in X}) == 1 else j


def tags(p):
    """这篇要打上哪些标记。撤稿的不再另外标更正和关注声明。"""
    N = p.get("news") or {}
    K, L = {x["kind"] for x in N.get("items") or []}, []
    if N.get("out"):
        L.append("RETRACTED")
    else:
        L += ["EoC"] * ("关注声明" in K) + ["CORRECTED"] * ("更正" in K or "部分撤回" in K)
    return L + ["Preprint≠VoR"] * (bool(p.get("file")) and p.get("ver") == "预印本" and not p.get("is_pre"))


def stamp(p):
    """PDF 名字最前面的标记和核验日期；没有标记的什么都不加。"""
    L, when = tags(p), (p.get("news") or {}).get("when")
    return "".join(f"[{x}]" for x in L) + (f"[核验{when}]" if L and when else "")


def brief(j, n=60):
    """文件夹名里的期刊名字，最多 n 个字。会议名放不下的，先去掉「Proceedings of the」；末尾的缩写（「(CVPR)」「– MICCAI 2015」）留着。截断的地方不留 of、the 这样的半截话。"""
    j = safe_name(j, 999)
    if len(j) <= n:
        return j
    j = re.sub(r"(?i)^proceedings of (the )?(?=.*\b(conference|symposium|workshop|meeting)\b)", "", j)
    if len(j) <= n:
        return j
    m = re.search(r" (\([A-Z][\w&-]{1,11}\)|[–-] [A-Z][\w&-]{1,11} \d{4})$", j)
    end = m[0] if m else ""
    return re.sub(r"(?i)([\s,–-]+(of|the|and|on|in|for|&)(?=[\s,–-]|$))*[\s,–-]*$", "", cut(j[:len(j) - len(end)], n - len(end))) + end


def folder(p, room):
    """这篇的文件夹名。room：文件夹名和 PDF 名加起来最多多少个字。"""
    head = "[RETRACTED]" * bool((p.get("news") or {}).get("out")) + f"{day(p)}_{brief(journal(p) or '期刊不详')}_"
    t = safe_name(p["title"], 999)
    left = room - len(head) - len(stamp(p)) - len(day(p)) - 5      # 两个题目一共能占多少个字
    k = len(t) if 2 * len(t) <= left else max(LEAST, left - len(t))
    return head + (cut(t, max(12, min(k, room - len(head) - SPARE)), max(36, BYTES - len(head.encode("utf-8")))) or "无题目")


def pdf(p, room):
    """正文 PDF 的名字。room：文件名最多多少个字。"""
    head = f"{stamp(p)}{day(p)}_"
    return head + (cut(safe_name(p["title"], 999), max(12, min(180, room - len(head) - 4)), BYTES - len(head.encode("utf-8"))) or "无题目") + ".pdf"
