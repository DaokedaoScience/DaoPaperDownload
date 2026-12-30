# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""info.txt、下载清单（Word）、四种方案的篇数、给 AI 和用户看的短汇报。"""
import collections, os, pathlib, re, time
from urllib.parse import quote, urlparse
import naming, rank, stats
from clues import HERE
from common import HUMAN, VERSION, rec, rm, safe_name, shift, size_text, titled, write_csv
from fetch import RANK, TEMP
from notice import FILE, ORDER
from repos import ONCE                                   # 附件的状态里有这几个字：同一份东西在别处已经下过了

LINE = "————————————————"
MOST, SEARCH = 100, 40                                   # 发给用户的名单每份最多列几篇；一次任务最多请 AI 逐篇搜几篇
MANY = 200                                              # 论文总数到了这么多篇才请用户选方案，不到就直接下载全部
# 请用户选方案时原样发出去的四句
ASK = ("方案1：下载该领域排名前 5% 的旗舰期刊，总共{}篇。", "方案2：下载排名前 20% 的第 1 梯队期刊，总共{}篇。", "方案3：下载排名前 50% 的主流期刊，总共{}篇。", "方案4：下载所有论文，总共{}篇。")
WHAT = {1: "该领域排名前 5% 的期刊", 2: "排名前 5%–20% 的期刊", 3: "排名前 20%–50% 的期刊", 4: "排名 50% 以后的、分区表里没有的刊物，预印本"}
TAIL = "下载清单(必看)"                                   # Word 清单的名字：「某某的论文下载清单(必看).docx」
EMAIL = "daokedaoscience@gmail.com"
SHORT = {"扫描件，没法核对文字": "扫描件", "版本待核": "没认出版本"}      # 给用户看的时候，换成短一点的说法
TIER = {1: "方案1：该领域排名前 5% 的旗舰期刊", 2: "方案2：排名前 20% 的第 1 梯队期刊", 3: "方案3：排名前 50% 的主流期刊", 4: "方案4：所有论文"}
# 用户明确说只要这一类时才用（go --main）；平时不问，下载全部。文件夹只按期刊档次分，不按作者类型分
MAIN = {False: "主要作者（第一作者、共同一作、通讯作者、共同通讯作者）", True: "这个机构是第一作者单位或通讯作者单位"}


# 认定的不是用户要的那个人（机构）时，请用户补充什么
MORE = {False: "如果不是这个人，请再给一些信息，例如现在或以前的单位、研究方向、导师、代表论文、ORCID。", True: "如果不是这个机构，请再给一些信息，例如所在城市、英文名、上级单位、官网。"}


def is_org(S):
    return S["who"].get("kind") == "org"


def is_set(S):
    """照清单、从一篇论文往外扩、按主题下载的：没有「本人」，也就没有作者类型、归属和学术成果统计。"""
    return S["who"].get("kind") == "set"


def lost(S, old=False):
    """清单里没认出来的那几条。old：连同以前几次没认出来的。"""
    return [x for x in S["who"].get("lost") or [] if old or not x.get("old")]


def doc_name(S, base=""):
    """Word 清单的文件名。base 很长时名字短一点：整个路径太长，Word 打不开。"""
    return safe_name(titled(S.get("label") or (S.get("who") or {}).get("name") or ""), max(20, min(80, 225 - len(os.path.abspath(base)))) if base else 80) + TAIL + ".docx"


def doc(S):
    return S.get("doc") or doc_name(S)


def gist(S):
    """这一批论文是怎么来的：清单里几条、认出几条；从哪一篇往外扩；按什么主题找的。一句话，末尾不带句号。"""
    W, P = S["who"], [p for p in S["papers"] if p.get("now", True)]
    n, k = len(P), lambda t: sum(t in (p.get("tags") or []) for p in P)
    if W["how"] == "list":
        a, b = W["count"], W["read"]
        s = f"{'清单里一共' if W.get('files') else '一共给了'} {a} 条，" + ("都认出来了" if a == b else f"认出 {b} 条") + (f"（去掉重复的，是 {n} 篇论文）" if n < b else "") + (f"，没认出来 {a - b} 条" if a != b else "")
    elif W["how"] == "around":
        L = [f"它引用的 {k('它引用的')} 篇" + (f"（参考文献一共 {W['refs']} 条，有 {len(W['unread'])} 条没认出来，多半是书、网页、软件）" if W.get("unread") else "")] if "refs" in W else []
        L += [f"引用它的 {k('引用它的')} 篇" + (f"（它一共被引用约 {W['cites']} 次，只取了{'最新' if W.get('new') else '被引用最多'}的）" if W["cites"] > W["took"] else "")] if "cites" in W else []
        L += [f"引用它的还没有找（{W['later']}，到时候把刚才的要求再说一遍，就会接着找）"] if W.get("later") else []
        s = f"从这篇论文往外扩：{W['seed']}。" + "，".join(L) + f"，连它自己一共 {n} 篇"
    else:
        s = f"按主题选出 {n} 篇（" + (f"要 {W['want']} 篇，有没下到的，又从候选里补了 {W['filled']} 篇；" if W.get("filled") else "") + f"论文库里一共查到约 {W['total']} 篇，挑的是" + {"cited": "最相关的里面被引用最多的", "new": "最相关的里面最新的"}.get(W.get("sort"), "最相关的") + (f"；另有 {W['passed']} 篇排得更靠前，可是没有公开全文，没有选" if W.get("passed") else "") + "）"
    return s


def older(S):
    """往以前的文件夹里又添了几篇的：说一声那里原来就有的，免得用户数出来对不上。"""
    n = sum(not p.get("now", True) for p in S["papers"])
    return f"这个文件夹里以前还下载过 {n} 篇，都留着。" if is_set(S) and n else ""


def scope(o):
    """这次下的是哪些论文。没有请用户选过方案的，不提「方案几」：用户没见过那几个方案。"""
    return TIER[o["tier"]].split("：", 1)[1] if o.get("auto") else TIER[o["tier"]]


def every(S):
    """这次是不是直接下载全部论文：没有「选中」这回事。"""
    o = S["opt"]
    return bool(o.get("auto")) and o["tier"] == 4 and o.get("role") != "main"


def whole(S, role="all"):
    """这个人（机构）的全部论文：拿不准是不是本人的也算，判断不是本人的不算。role="main"：只要主要作者的。"""
    P = [p for p in S["papers"] if p["status"] != "排除"]
    return [p for p in P if is_main(p) or unknown(p)] if role == "main" else P


def counted(S, role="all"):
    """「某某共发表 30 篇论文（2001 年–2026 年）」这一句。"""
    if is_set(S):
        return gist(S)
    P = whole(S, role)
    ys, un = sorted(p["year"] for p in P if p["year"]), sum(p["status"] == "待核" for p in P)
    span = (f"（{ys[0]} 年–{ys[-1]} 年）" if ys[0] != ys[-1] else f"（{ys[0]} 年）") if ys else ""
    name = S.get("label") or S["who"]["name"]
    if role == "main":
        return f"{name}的论文里，{MAIN[is_org(S)]}的共 {len(P)} 篇{span}"
    return f"{name}共发表 {len(P)} 篇论文{span}" + (f"，其中 {un} 篇还拿不准是不是本人的" if un else "")


def whom(S):
    """认定的是谁。没有问过用户的，最后要写明白，好让用户发现不对时告诉我们；用户自己从几位候选人里选的就不用了。"""
    W = S["who"]
    if W.get("picked"):
        return ""
    if is_org(S):
        return f"这次认定的机构是：{W['name']}" + (f"（{W['zh']}）" if W.get("zh") else "") + "。" + MORE[True]
    at = next((x for x in (W.get("inst"), W.get("home_name")) if x and re.search(r"[\u4e00-\u9fff]", x)), W.get("home_name"))
    return "这次认定的人是：" + (f"{W['zh']}（{W['en'][0]}）" if W.get("zh") else W["en"][0]) + (f"，{at}" if at else "") + "。" + MORE[False]


def guess_last(p):
    """最后一位作者，论文库没登记通讯作者，正文也没下到：按惯例暂算通讯作者，写明是推定。"""
    return bool(p.get("maybe")) and not p.get("role2") and not p.get("web") and p["nauth"] > 1 and p["me"] == p["nauth"] - 1 and not p.get("ncorr")


def unknown(p):
    """署名第 2–4 位或末位，正文没下到，分不清是不是共同一作或通讯作者。"""
    return bool(p.get("maybe")) and not p.get("role2") and not p.get("web") and not guess_last(p)


def is_main(p):
    return any("第一" in x or "通讯" in x for x in p.get("role") or []) or bool(p.get("last")) or guess_last(p)


def sign(p):
    """本人在这篇论文上的署名是怎么写的。只有缩写的（例如 He, L.），多半要看单位才知道是不是他。"""
    A, i = p.get("authors") or [], p.get("me")
    return A[i] if i is not None and 0 <= i < len(A) else ""


def place(p, end=""):
    """署名排在第几位。上百人署名的，论文库只给了前 100 位，总数写不准。"""
    if p.get("many"):
        return "排在第 100 位以后" if p["me"] >= 100 else f"第 {p['me'] + 1} 位，共 100 位以上{end}"
    return f"第 {p['me'] + 1} 位，共 {p['nauth']} 位{end}"


def role_text(p):
    if p.get("set"):
        A, C = p.get("authors") or [], p.get("corr") or []
        return (f"第一作者 {A[0]}" if A else "论文库里没有登记作者") + (f"；通讯作者 {'、'.join(C)}" if C else "") + (f"（共 {'100 位以上' if p.get('many') else str(p['nauth']) + ' 位'}作者）" if A else "")
    r = list(p.get("role") or [])
    if p.get("org"):
        return ("、".join(r) if r else "参与单位（不是第一作者单位，也不是通讯作者单位）") + ("（共 100 位以上作者）" if p.get("many") else f"（本机构作者 {p.get('norg', 1)} 位，共 {p['nauth']} 位作者）")
    if "通讯作者" in r and p.get("ncorr", 0) > 1:
        r[r.index("通讯作者")] = "共同通讯作者"
    where = f"（{place(p, '作者')}）"
    if r:
        return "、".join(r) + where
    if p.get("last"):
        return "最后作者（正文和论文库都没写谁是通讯作者，按惯例算通讯作者）" + where
    if guess_last(p):
        return "最后作者（论文库没登记通讯作者，正文没下到，按惯例暂算通讯作者）" + where
    if unknown(p):
        return "没查清（正文没下到，分不清是不是共同第一作者或通讯作者）" + where
    return "其它作者" + where


def tier_text(p):
    return f"{rank.NAME[p.get('tier', 4)]}（{p.get('tier_why') or '没分档'}）"


def saved(p):
    """这篇有没有存下任何东西。什么都没有的不建文件夹，只列在下载清单里。"""
    return bool(p.get("file") or p.get("txt") or any(d["state"] == "已下载" for d in p.get("data") or []))


CAUTION = "未查到记录 ≠ 保证未被撤回"


def zone(p):
    """清单里那一小项：中科院几区。中科院没有收录、照别的表分到前三档的（计算机的会议照 CCF 目录），写明照的是哪一张。"""
    z = p.get("zone") or [0, ""]
    other = f"（{p['tier_why']}）" if p.get("tier", 4) < 4 and p.get("tier_why") else ""
    return f"中科院 {z[0]} 区" + " Top" * ("Top 期刊" in z[1]) if z[0] else "" if p.get("is_pre") else "中科院分区没有收录" + other if "没有这本" in z[1] else ""


def news_text(p, here=False):
    """核验结果的一句话：查到哪几种通知，各几份，下到几份。没查过的返回空。here：就写在 info.txt 里，不用说「链接在 info.txt」。"""
    N = p.get("news") or {}
    if not N:
        return ""
    I = N.get("items") or []
    n = collections.Counter(i["kind"] for i in I)
    L = [f"{FILE[k]} {n[k]} 份" for k in ORDER if n[k]]
    a = sum(bool(i.get("file")) for i in I)
    s = "、".join(L) + ("" if here else f"（已下载 {a} 份" + "，其余的链接在 info.txt 里" * (a < len(I)) + "）" if a else "（没有下载到，链接在 info.txt 里）") if L else "已被撤稿，没有查到单独的撤回通知" if N.get("out") else "没有查到撤稿、更正的记录"
    return s + ("；OpenAlex 标了撤稿，别的库里没有查到，请自己核对" if N.get("odd") else "") + ("；" + "、".join(N["miss"]) + " 这次没查成" if N.get("miss") else "")


def check_lines(p):
    """info.txt 里的核验部分。"""
    N, T = p.get("news") or {}, naming.tags(p)
    if not N:
        return ["撤稿和更正：这次没有查成，不知道有没有撤稿、更正。" + CAUTION]
    L = [f"撤稿和更正：{''.join(f'[{x}]' for x in T)}{' ' if T else ''}{news_text(p, True)}", f"核验日期：{N['when']}（查了 Crossref、PubMed）。{CAUTION}"]
    for i in N.get("items") or []:
        u = "https://doi.org/" + quote(i["doi"], safe="/:;()._-") if i["doi"] else f"https://pubmed.ncbi.nlm.nih.gov/{i['pmid']}/" if i.get("pmid") else ""
        L.append(f"- {FILE[i['kind']]}（{i['date'] or '时间不详'}）：{i['title'] or i.get('ref') or '没有登记题目'}　{u}　" + (f"已下载：{i['file']}" if i.get("file") else i.get("state") or "没有下载"))
    if "Preprint≠VoR" in T:
        L.append("手上的是预印本，和期刊正式发表的版本（VoR）不一定一样")
    if p["doi"]:
        L.append(f"PubPeer 上有没有人讨论，要自己点开看（这个网站不允许程序自动查询）：https://pubpeer.com/search?q={quote(p['doi'], safe='')}")
    return L


PART = {"Table": "表", "Fig.": "图", "Movie": "视频", "Data": "数据", "File": "文件", "Note": "文字说明", "Code": "代码", "Audio": "音频", "Scheme": "示意图", "Appendix": "附录"}


def cut(s, n):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[:n] + "……"


def matched(p):
    """哪个文件对应论文的哪一部分。一条一条写：文件名、对应论文里的什么、里面有什么、从哪里来、怎么知道是这篇的。仓库里的一整套文件合成一条。"""
    D, T = p.get("data") or [], {}
    for k, n, f in p.get("tally") or []:
        if f:
            T.setdefault(f, []).append(f"Supplementary {k} {n}（附{PART.get(k, '件')}）")
    L, G = [], collections.OrderedDict()
    for d in D:
        if d["state"] == "已下载" or ONCE in d["state"]:
            G.setdefault(d.get("item") or "", []).append(d)
    path = lambda d: (d.get("path") or os.path.join(d["kind"], d["name"])).replace("\\", "/")

    def one(d, pad="  "):
        """这个文件对应什么、里面有什么。"""
        a = "；".join(([x + "，文件上没写是哪一个，是按先后顺序推断的" * bool(d.get("guess")) for x in T.get(d.get("path"), [])] or ([d["label"]] if d.get("label") else [])) + ([d["part"]] if d.get("part") and not d["name"].endswith(".pdf") else []))
        return ([f"{pad}对应论文里的：{cut(a, 300)}"] if a else []) + ([f"{pad}里面有：{cut(d['has'], 260)}"] if d.get("has") else [])
    turn = lambda d: (d["kind"] != "补充材料", [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", d["name"].lower())])      # 图 2 排在图 10 前面
    for d in sorted(G.pop("", []), key=turn):
        L += [f"- {path(d)}（{size_text(d.get('size') or 0)}）", *one(d), f"  来源：{d.get('src') or '期刊附件'}　{d['url']}"]
    for item, R in G.items():
        r = R[0]
        L.append(f"- {item}" + (f"：{cut(r['title'], 160)}" if r.get("title") else "") + (f"　版本：{r['ver']}" if r.get("ver") else ""))
        L.append(f"  网页：{page_of(r)}")
        L += [f"  怎么知道是这篇论文的：{r['how']}"] if r.get("how") else []
        N = [d for d in R if d["state"] == "已下载"]
        L += [f"  下载了 {len(N)} 个文件，共 {size_text(sum(d.get('size') or 0 for d in N))}："] if N else []
        for d in N[:300]:
            L += [f"  · {path(d)}（{size_text(d.get('size') or 0)}）　{d['url']}", *one(d, "    ")]
        L += [f"  · ……还有 {len(N) - 300} 个，没有一一列出"] if len(N) > 300 else []
        L += [f"  · {d['name']}：{d['state']}" for d in R if ONCE in d["state"]][:20]
    return L


def missing(p):
    """论文里提到的附件，拿到了没有。"""
    L = []
    for k, n, f in p.get("tally") or []:
        got = next((d for d in p.get("data") or [] if f and f in (d.get("path"), d["name"])), None)
        L.append(f"- Supplementary {k} {n}：" + ("没有找到" + "（手上的是作者手稿，附图附表可能印在正式版 PDF 里）" * (k in ("Fig.", "Table") and p.get("ver") == "作者手稿") if not f else "没有单独的文件，就印在" + f if f == HERE else f.replace("\\", "/") if got and got["state"] == "已下载" else f"多半在「{f}」里，这个文件没有下载（{got['state'] if got else '太大'}）"))
    return L


def info(p, folder, want_data=True):
    """写 info.txt。前六行是规定的，后面是档次、核验、依据，然后是附件、数据、代码和论文的对应关系。"""
    D = p.get("data") or []
    done = [d for d in D if d["state"] == "已下载"]
    L = [f"题目：{p['title']}", f"DOI：{p['doi'] or '无'}", f"期刊名字：{naming.journal(p) or '没查到'}", f"期刊影响因子：{rank.jif(p)}", f"发表时间：{naming.day(p).replace('时间不详', '没查到')}", f"作者类型：{role_text(p)}", "",
         f"中科院分区：{(p.get('zone') or rank.cas(p))[1]}", f"期刊档次：{tier_text(p)}", *check_lines(p), "",
         f"正文版本：{p.get('ver') or '没下到'}" + ("（正式版还没拿到）" if p.get("ver") in ("预印本", "作者手稿") and not p["is_pre"] else ""), f"正文来源：{p.get('src') or '无'}" + (f"　{p['url']}" if p.get("url") else ""),
         *([(f"预印本上的题目：{p['named']}" if isinstance(p["named"], str) else "预印本上的题目和这里写的不一样") + "（发表时改了题目，是同一篇）"] if p.get("named") and p.get("ver") == "预印本" else []),
         *([f"可以自己在浏览器里下载{hand(p)['ver'].replace('版本不明', '全文（版本不明）')}：{hand(p)['url']}" + ("（要先免费注册登录）" if hand(p).get("login") else "")] if hand(p) else []),
         f"从哪里来：{p.get('from') or '清单'}（{p['why']}）" if p.get("set") else f"归属：{p['why']}" if p.get("org") else f"是不是本人：{p['status']}。依据：{p['why']}", *(["请留意：" + p["hint"]] if p.get("hint") else [])]
    if p.get("txt"):
        L.append("没拿到 PDF，但 PMC 有这篇的文字版，已存成「正文文字版（没有PDF）.txt」")
    for k in ("补充材料", "原始数据"):
        n = [d for d in done if d["kind"] == k]
        L.append(f"{k}：" + (f"{len(n)} 个文件，共 {size_text(sum(d['size'] or 0 for d in n))}，在「{k}」文件夹" if n else "没有下载到" if want_data or "data" in p else "这次选了只要正文，没有去下载"))
    if p.get("supp_note"):
        L.append(p["supp_note"])
    if p.get("ask"):
        L.append("论文里写了：部分数据要向作者索取")
    rest = [d for d in D if d["state"] not in ("已下载", "数据页") and ONCE not in d["state"]]
    for head, G in (("附件、数据、代码和论文的对应关系：", matched(p)), ("论文里提到的附件，拿到了没有：", missing(p)),
                    ("没有下载的（太大、没下到，或者只能自己在浏览器里点）：", [f"- {d['item'] + '：' if d.get('item') and d['name'] not in d['item'] else ''}{d['name']}（{size_text(d['size']) + '，' if d.get('size') else ''}{d['state']}）{d['url']}" for d in rest[:300]] + [f"- ……还有 {len(rest) - 300} 个，没有一一列出"] * (len(rest) > 300)),
                    ("论文自己写的数据和代码声明（原文）：", ["- " + s for s in p.get("avail") or []]), ("论文里用到的、别人的数据和代码（没有下载）：", [f"- {x}" for x in p.get("theirs") or []]),
                    ("以前收过、这一次没有认定是这篇论文的（文件还留着，用不上可以自己删掉）：", ["- " + x.replace(os.sep, "/") for x in p.get("stale") or []])):
        if G:
            L += ["", head, *G]
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "info.txt"), "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write("\n".join(L) + "\n")


def formal(p):
    return bool(p.get("file")) and (p["is_pre"] or p.get("ver") in ("正式版", "扫描件，没法核对文字", "版本待核"))


def hand(p):
    """公开的全文、可是脚本下不动，要请用户自己在浏览器里下的：返回 {ver, url, by}。手上已经有同样好的版本就不用了。"""
    h = p.get("hand")
    if not h or formal(p):
        return None
    if p.get("file") and h["ver"] != "正式版":          # 手上是预印本的，作者手稿、PMC 上的全文更好；论文库说不清是哪个版本的，多半就是同一份预印本
        if p.get("ver") != "预印本" or re.search(r"//[\w.-]*xiv\.\w+/", h["url"]) or h["ver"] != "作者手稿" and not (h["ver"] == "全文" and h.get("by") in ("PMC", "网页搜索")):
            return None
    return h


def shut(p):
    """公开网络上没找到全文的。手上有预印本、作者手稿全文的不算。"""
    return not p.get("file") and not hand(p)


def picked(S):
    """选中的论文（确认是本人的），按档次、年份排好。只要主要作者时，作者类型没查清的也在里面。"""
    return sorted((p for p in S["papers"] if p.get("use") and p["status"] == "确认" or p.get("unsure")), key=lambda p: (p.get("tier", 4), -(p["year"] or 0)))


def mine(S):
    """这一次要汇报的论文。往以前的文件夹里添了几篇的，只说这几篇；别的时候就是选中的全部。"""
    return [p for p in picked(S) if p.get("now", True)] if S.get("part") else picked(S)


def cite(p):
    """题目 (期刊, 年份)"""
    w = ", ".join(str(x) for x in (naming.journal(p), p.get("year")) if x)
    return p["title"] + (f" ({w})" if w else "")


def groups(L):
    """按期刊档次分组，只有四种（rank.NAME）。一篇都没有的那一组不出现。"""
    return [(n, G) for k, n in rank.NAME.items() for G in [[p for p in L if p.get("tier", 4) == k]] if G]


def remark(p, h):
    """手动下载的链接要注明什么。"""
    return "，".join(["这是" + h["ver"]] * (h["ver"] in ("预印本", "作者手稿") and not p["is_pre"]) + ["要先免费注册登录"] * bool(h.get("login")))


def lines(S, L):
    """一份名单，按期刊档次一组一组列。能手动下载的带上链接；还没逐篇做网页搜索的带 *。"""
    out = []
    for name, G in groups(L[:MOST]):
        out += [""] * bool(out) + [name + " " * name.isascii() + "期刊："]
        for p in G:
            h = hand(p)
            out.append(f"- {cite(p)}" + (f"（{remark(p, h)}）" if h and remark(p, h) else "") + ("" if h or p.get("searched") else " *"))
            out += ["  " + h["url"]] if h else []
    return out + ([f"（还有 {len(L) - MOST} 篇，都在「{doc(S)}」里）"] if len(L) > MOST else [])


def reply(S):
    """没有下载到的论文：先说一共几篇，再按期刊档次列出来。公开的、可以自己点开下载的带上链接。"""
    L = [p for p in mine(S) if not p.get("file")]
    a, b = [p for p in L if hand(p)], [p for p in L if not hand(p)]
    if not L:
        return ""
    out = [f"有{len(L)}篇论文没有下载到" + ("：" if a else "，都无法通过公开网络下载：")]
    if a:
        out += ["", f"这{len(a)}篇论文，需要过人机验证，所以你可以手动下载："] + lines(S, a)
    if a and b:
        out += ["", f"另外，还有{len(b)}篇论文，无法通过公开网络下载，这几篇论文的名字是："]
    out += lines(S, b)
    k = sum(any(TEMP.search(t[2]) for t in p.get("tried") or []) for p in L)
    if k:
        out += ["", f"{'其中' if k < len(L) else '这'} {k} 篇是网站当时连不上，或者这会儿不让下载。过几个小时对 AI 说「接着下载」，会再试一次。"]
    if any(not p.get("searched") for p in b):
        out += ["", "（带 * 的还没有逐篇做网页搜索。想接着找，请回复“接着搜”。）"]
    return "\n".join(out)


def doubts(S):
    """清单里没认出来的、写得和论文库登记的对不上的：一条一条列出来，好让用户核对自己的清单。"""
    if not is_set(S):
        return ""
    L, H, out = lost(S), [p for p in mine(S) if p.get("hint")], []
    if L:
        out = [f"{'清单里' if S['who'].get('files') else '你给的里面'}有 {len(L)} 条没有认出来是哪篇论文，没有下载，请核对一下："]
        out += [f"- {x['mark']}" + (f"：{cut(x['text'], 130)}" if x.get("src") else "") + f"\n  {x['why']}" + (f"。最像的是：{cut(x['near'], 150)}" if x.get("near") else "") for x in L[:MOST // 2]]
        out += [f"（还有 {len(L) - MOST // 2} 条，都在「{doc(S)}」里）"] * (len(L) > MOST // 2)
    if H:
        out += [""] * bool(out) + [f"还有 {len(H)} 篇下载前认得不是十拿九稳，请核对一下："] + [f"- {p['from']}：{cut(p['hint'], 260)}" for p in H[:20]] + [f"（还有 {len(H) - 20} 篇，都在「{doc(S)}」里）"] * (len(H) > 20)
    return "\n".join(out)


def used(S):
    """这一次在处理的论文，连同拿不准是不是本人的。"""
    return [p for p in S["papers"] if p.get("use") and (p.get("now", True) or not S.get("part"))]


def files_text(S):
    """补充文件下了多少。一个都没有就不提。"""
    o, D = S["opt"], [d for p in used(S) for d in p.get("data") or []]
    if not o.get("data"):
        return "补充文件：按要求没下。"
    done, big = [d for d in D if d["state"] == "已下载"], [d for d in D if "超过" in d["state"] or "合计到了" in d["state"]]
    if not done and not big:
        return ""
    n = {k: sum(d["kind"] == k for d in done) for k in ("补充材料", "原始数据")}
    slow = sum(any(d["state"].startswith("网站太慢") for d in p.get("data") or []) for p in used(S))
    return (f"补充文件：补充材料 {n['补充材料']} 个，原始数据 {n['原始数据']} 个" + (f"，共 {size_text(sum(d['size'] or 0 for d in done))}" if done else "")
            + (f"；太大没下的 {len(big)} 个（单个文件超过 {o['max_mb']}MB" + (f"，或者一篇合计超过 {o['paper_mb']}MB" if o.get("paper_mb") else "") + "），链接写在各篇的 info.txt 里" if big else "") + "。" + f"有 {slow} 篇的原始数据放在很慢的网站上，还没收完：对 AI 说「接着下载」，会接着收。" * bool(slow))


def short(S):
    """正文里提到有附件、脚本却没能拿到的：说清楚有几篇、为什么，链接在清单里每篇论文的下面。"""
    L = [p for p in used(S) if p.get("file") and p.get("supp_url")]
    if not L or not S["opt"].get("data"):
        return ""
    why = collections.Counter(p.get("supp_why") for p in L)
    later = any(k in why for k in ("网站这会儿打不开", "当时连不上"))
    return (f"有 {len(L)} 篇论文的附件（补充材料、Source Data 这些）没能自动下载（" + "，".join(f"{k} {n} 篇" for k, n in why.most_common()) + f"），可以自己点开下载，链接在「{doc(S)}」里每篇论文的下面。"
            + "其中网站打不开的，过几个小时、或者换个网络（用代理的可以换个节点），对 AI 说「接着下载」，会再试一次。" * later)


def outside(p):
    """作者公开了数据、可是整条都没能下下来的（太大、要登录、只让人在浏览器里点）：[(名字, 网址)]，最多 4 条。"""
    D = [d for d in p.get("data") or [] if d.get("item")]
    ok = {d["item"] for d in D if d["state"] == "已下载"}
    L = {}
    for d in D:
        if d["item"] not in ok and ONCE not in d["state"]:
            L.setdefault(cut(re.sub(r"^DOI ", "", d["item"]), 40), page_of(d))
    return list(L.items())[:4]


def page_of(d):
    """一个条目给人看的网页：DOI、仓库首页，好过某一个文件的下载地址。"""
    i = d["item"]
    return "https://doi.org/" + i[4:] if i.startswith("DOI ") else "https://github.com/" + i[7:] if i.startswith("GitHub ") else "https://huggingface.co/" + i[13:] if i.startswith("Hugging Face ") else d["url"]


def annexes(p):
    """这篇的附件下到了几个、是从哪几个仓库来的：清单里写在论文题目下面。"""
    D = [d for d in p.get("data") or [] if d["state"] == "已下载"]
    n = collections.Counter(d["kind"] for d in D)
    src = list(dict.fromkeys(re.split(r"[ （(]", d["src"])[0] for d in D if d.get("item") and d.get("src")))
    return " · ".join(f"{k} {n[k]} 个" for k in ("补充材料", "原始数据") if n[k]) + (f"（含 {'、'.join(src[:4])}{' 等' * (len(src) > 4)}）" if src else "")


def versions(L):
    v = collections.Counter(p["ver"] for p in L)
    return "，".join(f"{SHORT.get(k, k)} {n} 篇" for k, n in sorted(v.items(), key=lambda x: -RANK.get(x[0], 0)))


def moved(S, base):
    """在旧的结果文件夹上重做时，从档次文件夹里移走的：告诉用户去了哪里。"""
    G = [q["to"] for q in S.get("gone") or [] if q.get("file")]
    a, b = sum(bool(p.get("was") and p["status"] != "确认" and p.get("file")) for p in S["papers"]) + G.count("不是本人"), G.count("不再单列")
    L = [f"{a} 篇重新核对后不是本人的或者拿不准的"] * bool(a) + [f"{b} 篇其实是别的论文的预印本、已经并到一起的"] * bool(b)
    return "和上一次的结果相比，有 " + "、".join(L) + "，它们没有删，移到了 " + rec(base) + "。" if L else ""


def checked(L, rest=(), yet="没有下载"):
    """核验的结果，说给用户听的一句话。L：下载到的；rest：没下载到的，里面有撤稿、更正的也要说，不然用户以为一篇都没有。"""
    def told(G):
        n = collections.Counter(t for p in G for t in naming.tags(p))
        return "，".join(f"{n[k]} 篇{s}" + (f"（{'；'.join(cut(p['title'], 70) for p in G if k in naming.tags(p))}）" if n[k] < 4 else "") for k, s in (("RETRACTED", "已经被撤稿"), ("EoC", "期刊发过关注声明"), ("CORRECTED", "发表过更正")) if n[k])
    P, Q = [p for p in L if p.get("news")], [p for p in rest if p.get("news")]
    S, more = told(P), told(Q)
    more = f"{yet}到的论文里，{more}" if more else ""
    if not P:
        return ("这些论文有没有撤稿、更正，还没有查过（是旧版本下载的，或者当时连不上 Crossref 和 PubMed）：对 AI 说「接着下载」，就会去查。" if L else "") + (f"{max(p['news']['when'] for p in Q)} 核验：{more}。{CAUTION}。" if more else "")
    I = [i for p in P for i in p["news"].get("items") or []]
    a = sum(bool(i.get("file")) for i in I)
    if not S and not more and not I:                    # 一篇都没有问题：不写
        return f"有 {len(L) - len(P)} 篇没有查成有没有撤稿、更正。" if len(P) < len(L) else ""
    return (f"{max(p['news']['when'] for p in P)} 核验：" + ("；".join([S + "，PDF 名字前面都加了标记"] * bool(S) + [more] * bool(more)) or "没有撤稿、更正") + (f"。查到撤回通知、勘误、评论和回复 {len(I)} 份，" + (f"下载了 {a} 份，放在各篇的文件夹里" if a else "都没能自动下载") + "，没下到的链接写在各篇的 info.txt 里" * (a < len(I)) if I else "")
            + (f"；有 {len(L) - len(P)} 篇没有查成" if len(P) < len(L) else "") + f"。{CAUTION}。")


def message(S, base):
    """最后要原样发给用户的整段话：存在哪里、下载到几篇、几篇没有下载到（按期刊档次列出来）。"""
    L, un = mine(S), [p for p in S["papers"] if p.get("use") and p["status"] == "待核"]
    got, name = [p for p in L if p.get("file")], titled(S.get("label") or S["who"]["name"])
    n, word, stopped = len(L) - len(got), doc(S), S.get("half")
    out = [name + ("停在中途，还没有下完。已经下好的保存在：" if stopped else "下载完了，保存在："), base, "", *([gist(S) + "。" + older(S)] if is_set(S) else []),
           f"{'这一次' if S.get('part') else '共' if every(S) else '选中'} {len(L)} 篇，已下载 {len(got)} 篇" + (f"（{versions(got)}）" if got else "") + (f"，{'还没下' if stopped else '没有下载'}到 {n} 篇。" if n else "，全部下载到了。" if L else "。")]
    if got:
        out += ["", "已下载的论文按期刊档次放在这几个文件夹里："] + [x for k, G in groups(got) for x in [f"- {k}：{len(G)} 篇"] + [f"  - {cite(p)}" for p in G] * (is_set(S) and len(got) <= 10)]      # 不按人下载的，篇数不多就写出是哪几篇
    elif L and not stopped:
        out += ["", f"一篇都没有下载到，所以没有建 {'、'.join(rank.NAME.values())} 这些文件夹。"]
    more = sum(bool(hand(p)) for p in got)
    rest = [checked(got, [p for p in L if not p.get("file")], "还没下" if stopped else "没有下载"), files_text(S) if got else "", short(S),
            f"已下载的论文里有 {more} 篇是预印本或作者手稿，更好的版本可以自己点开下载，链接在「{word}」里。" if more else "",
            f"另有 {len(un)} 篇拿不准是不是本人的，没有算进去，列在「{word}」里。" if un else "", moved(S, base),
            "" if S.get("graded", True) else "期刊分区表这次没有下载成功（连不上 GitHub），所以论文都先放在 others 文件夹里。过一会儿对 AI 说「重新分档」，会再试一次，把论文移到该放的文件夹。",
            "这次没查成的论文库（可能有漏）：" + "、".join(S["miss"]) + "。" if S.get("miss") else ""]
    if any(rest):
        out += [""] + [x for x in rest if x]
    text = "" if stopped else reply(S)
    odd = doubts(S)
    return "\n".join(out + ["", odd] * bool(odd) + ["", text] * bool(text) + ["", f"全部论文的清单是这个文件夹里的「{word}」，用 Word 打开就能看" + ("，最前面是学术成果分析报告。" if stats.rows(S)[0] else "。")] * bool(S.get("doc", word)) + ["", whom(S)] * bool(whom(S)))


def publisher_cached(p):
    return p.get("open") or ("https://doi.org/" + p["doi"] if p["doi"] else "")


def tables(S, base):
    """写清单。主文件夹里只放一份给人看的 Word；几张明细表和进度存在一起（见 common.rec），查问题时才用。"""
    P, to = [p for p in S["papers"] if p.get("use")], lambda f: rec(base, f)
    n = lambda p, k: sum(d["kind"] == k and d["state"] == "已下载" for d in p.get("data") or [])
    rel = lambda p: os.path.relpath(p["dir"], base) if p.get("dir") and saved(p) else "（没下到任何文件，没建文件夹）"
    one = is_set(S)
    write_csv(to("论文清单.csv"), ["编号", "从哪里来" if one else "是不是本人", "期刊档次", "中科院分区", "标记", "核验日期", "撤稿和更正（" + CAUTION + "）", "题目", "DOI", "期刊", "影响因子", "发表时间", "被引次数", "作者" if one else "作者类型", "正文版本", "正文来源", "怎么认出来的" if one else "归属依据", "补充材料", "原始数据", "没下载的数据", "文件夹"],
              [[p["n"], p.get("from", "") if one else p["status"], tier_text(p), (p.get("zone") or rank.cas(p))[1], "".join(f"[{x}]" for x in naming.tags(p)), (p.get("news") or {}).get("when", "没查成"), news_text(p) or "没查成", p["title"], p["doi"], naming.journal(p), rank.jif(p), naming.day(p), p.get("cited", ""), role_text(p), p.get("ver") or "没下到", p.get("src", ""), p["why"] + ("；" + p["hint"] if p.get("hint") else ""), n(p, "补充材料"), n(p, "原始数据"),
                sum(d["state"] != "已下载" for d in p.get("data") or []), rel(p)] for p in P])
    if one and S["who"]["how"] == "list":               # 清单里的每一条：认成了哪一篇，下到了没有
        M, X = {t: p for p in S["papers"] if p.get("now", True) for t in p.get("tags") or []}, {x["mark"]: x for x in lost(S)}
        write_csv(to("清单对账.csv"), ["清单里第几条", "清单里写的", "认出来是哪一篇", "DOI", "期刊", "年份", "怎么认出来的", "结果", "论文编号"],
                  [[m, s] + ([M[m]["title"], M[m]["doi"], naming.journal(M[m]), M[m]["year"], M[m]["why"] + ("；" + M[m]["hint"] if M[m].get("hint") else ""), "已下载" if M[m].get("file") else M[m]["skip"] if M[m].get("skip") else "可以自己在浏览器里下载：" + hand(M[m])["url"] if hand(M[m]) else "没有下载到", M[m]["n"]] if m in M
                             else ["", X[m]["doi"], "", "", "", "没有认出来：" + X[m]["why"] + (f"。最像的是：{X[m]['near']}" if X[m].get("near") else ""), ""] if m in X else [""] * 7) for m, s in S["who"].get("rows") or []])
    A = [[p["n"], p["title"], p["doi"], d["kind"], d.get("item") or "期刊附件", d["name"], d.get("label", ""), "；".join(f"Supplementary {k} {n}" + "（按先后顺序推断）" * bool(d.get("guess")) for k, n, f in p.get("tally") or [] if f and f in (d.get("path"), d["name"])), d.get("has", ""), d["state"], d.get("size") or "", d.get("sha", ""), d.get("path", ""), d["url"], d.get("how", ""), d.get("ver", "")] for p in P for d in p.get("data") or []]
    A += [[p["n"], p["title"], p["doi"], "补充材料", "论文里提到的附件", "", "", f"Supplementary {k} {n}", "", "没有找到", "", "", "", p.get("supp_url") or publisher_cached(p), "", ""] for p in P for k, n, f in p.get("tally") or [] if not f]
    if A:
        write_csv(to("附件对账.csv"), ["编号", "题目", "DOI", "种类", "属于哪个条目", "文件", "网页上的叫法", "对应论文里的", "里面有什么", "状态", "大小（字节）", "SHA-256", "在论文文件夹里的位置", "网址", "怎么知道是这篇论文的", "版本"], sorted(A, key=lambda x: x[0]))
    write_csv(to("没下到.csv"), ["编号", "期刊档次", "题目", "DOI", "期刊", "作者类型", "手上的版本", "公开网络上有没有全文", "手动下载的网址", "网页搜索", "出版社的页面", "试过的途径和结果"],
              [[p["n"], rank.NAME[p.get("tier", 4)], p["title"], p["doi"], p["journal"], role_text(p), p.get("ver") or "无", "有，要自己在浏览器里下载" if hand(p) else "没找到" if shut(p) else f"已经下到{p['ver']}全文，正式版没有公开", (hand(p) or {}).get("url", ""), p.get("searched") or "没做", publisher_cached(p), "；".join(f"{a}（{b}）：{c}" for a, b, c in p.get("tried", []))]
               for p in P + [p for p in S["papers"] if p.get("unsure")] if not formal(p)])
    write_csv(to("没收的记录.csv"), ["原因", "题目", "DOI", "年份", "期刊", "期刊档次"],
              [[p["skip"], p["title"], p["doi"], p["year"], p["journal"], rank.NAME[p.get("tier", 4)]] for p in S["papers"] if p.get("skip")] + [["判断不是本人", p["title"], p["doi"], p["year"], p["journal"], ""] for p in S["papers"] if p["status"] == "排除"]
              + [[o["kind"], o["title"], o["doi"], o["year"], "", ""] for o in S["other"]] + [["候选论文，篇数已经够了，没有用上", p["title"], p["doi"], p["year"], p["journal"], rank.NAME[p.get("tier", 4)]] for p in S["who"].get("spare") or []])
    for f in os.listdir(base):                          # 2.2 和更早的版本把这几张表放在主文件夹里
        if re.fullmatch(r"_(论文清单|没下到|没收的记录)(_\d{6})?\.csv", f):
            rm(os.path.join(base, f))
    new, old = os.path.join(base, doc_name(S, base)), S.get("doc") or ""
    for f in {old, old.replace("（新）", "")} - {"", os.path.basename(new), os.path.basename(new)[:-5] + "（新）.docx"}:      # 清单改了名字（8.2 和更早叫「下载清单.docx」）：旧的那份直接改名，不留两份
        f = os.path.join(base, f)
        if os.path.isfile(f) and (os.path.exists(new) or not shift(f, new)):
            rm(f)
    S["doc"] = os.path.basename(listing(S, base).save(new))


def listing(S, base=""):
    """Word 清单的内容：先是学术成果分析，再是已下载的、没有下载到的（都按四个期刊档次分组），最后是写给用户的话。base：结果文件夹。"""
    import word as X
    L, un, W = picked(S), [p for p in S["papers"] if p.get("use") and p["status"] == "待核"], S["who"]
    got, lack = [p for p in L if p.get("file")], [p for p in L if not p.get("file")]
    a, b = [p for p in lack if hand(p)], [p for p in lack if not hand(p)]
    name, many = S.get("label") or W["name"], is_set(S)
    head_ = titled(name) + "下载清单"
    d = X.Doc(head_, f"道可道Science · DaoPaperDownload {VERSION}版本 · {head_}", os.path.basename(rec(base)) if base else "")
    t, para, small = d.t, d.p, lambda s, **k: d.t(s, 9, color=X.GREY, **k)

    def what(p, w, note="", files=False, kept=False):
        """论文那一格：题目，下面的小字是期刊、发表时间、影响因子、中科院几区、DOI，再下面是核验结果。kept：文件没有放在结果文件夹里的，给个链接。w 是栏宽：放不下的整项换到下一行，不让 Word 从词中间断开。"""
        m = re.match(r"[\d.]+", rank.jif(p))
        L, rows, full = [(x, small(x)) for x in (naming.journal(p), naming.day(p) if naming.day(p) != "时间不详" else "", f"影响因子 {m.group()}" if m else "", zone(p)) if x], [], 0
        if p["doi"]:
            L.append(("DOI " + p["doi"], small("DOI ") + t(p["doi"], 9, color=X.BLUE, url="https://doi.org/" + quote(p["doi"], safe="/:;()._-"))))
        L += [(p["from"], small(p["from"]))] if p.get("from") else []
        for s, xml in L:
            if rows and full + X.width(" · " + s, 9) <= (w - 220) / 20:
                rows[-1] += small(" · ") + xml
                full += X.width(" · " + s, 9)
            else:
                rows.append(xml)
                full = X.width(s, 9)
        T, N = naming.tags(p), p.get("news") or {}
        bad = bool(N.get("items") or N.get("odd"))
        return (para(*[t(f"[{x}] ", 0, True, X.RED if x == "RETRACTED" else X.AMBER) for x in T], t(p["title"])) + "".join(para(x, before=30) for x in rows) + (para(t("请核对：" + p["hint"], 9, color=X.AMBER), before=30) if p.get("hint") else "") + (enclosed(p) if files else "")
                + ((para(t(f"{N['when']} 核验：{news_text(p)}", 9, color=X.RED if N.get("out") else X.AMBER), before=30) if bad or N.get("out") else "") if N else para(t("撤稿和更正没有查成", 9, color=X.AMBER), before=30)) + (para(t(note, 9, color=X.AMBER), before=30) if note else "")
                + (para(small("已经下到的文件在这里："), t("点开文件夹", 9, color=X.BLUE, url=pathlib.Path(p["dir"]).as_uri()), before=30) if kept and p.get("dir") and saved(p) else ""))

    def enclosed(p):
        """附件那一行：下到了几个；有附件没拿到的，给出链接。"""
        s, u = annexes(p), p.get("supp_url")
        return ((para(t(s, 9, color=X.GREEN), before=30) if s else "")
                + (para(t(p["supp_note"].split("没有下载到")[0] + f"没有下载到（{p['supp_why']}），", 9, color=X.AMBER), t("点这里自己下载", 9, color=X.BLUE, url=u), before=30) if u
                   else para(t(f"正文里还提到 {p['lack']}，没有找到", 9, color=X.AMBER), before=30) if p.get("lack") else "")
                + (para(t("数据、代码在别的网站，要自己点开下载：", 9, color=X.AMBER), *[x for i, (a, b) in enumerate(outside(p)) for x in (t("、", 9, color=X.GREY) if i else "", t(a, 9, color=X.BLUE, url=b))], before=30) if outside(p) else ""))

    def section(L, color, fill, heads, widths, row):
        """一张表：表头，然后每个档次一条横栏，横栏下面是这一档的论文。"""
        rows, i = [([(para(t(h, 9.5, True, "FFFFFF"), align="" if h == "论文" else "center", keep=True), color) for h in heads], "head")], 0
        for k, G in groups(L):
            rows.append(([(para(t(k + " " * k.isascii() + "期刊", 10.5, True, color), small(f"　{len(G)} 篇"), keep=True), fill)], ""))
            for p in G:
                i += 1
                rows.append(([(para(small(str(i)), align="center"), "")] + [(x, "") for x in row(p)], ""))
        d.table(rows, widths)

    at = next((x for x in (W.get("inst"), W.get("home_name")) if x and re.search(r"[\u4e00-\u9fff]", x)), W.get("home_name"))
    who = "、".join(W.get("files") or []) or W.get("seed") or (f"检索式 {W['q']}" if W.get("q") else "") if many else W["name"] if W.get("kind") == "org" else (f"{W['zh']}（{W['en'][0]}）" if W.get("zh") else W["en"][0]) + (f"，{at}" if at else "")
    if d.png:
        d.add(para(d.face(3.2, 1), align="center", after=100))
    d.add(para(t(head_), style="Title", align="center"), para(small((f"{who}　|　" if who else "") + f"用DaoPaperDownload {VERSION}版下载　|　{time.strftime('%Y-%m-%d %H:%M')} 生成"), align="center", after=200))
    if S.get("half"):
        d.add(para(t("这次停在中途，还没有下完。对 AI 说「接着下载」，会从停下的地方继续。", 10.5, True, X.AMBER), after=160))
    C = [(n, k, c, f) for n, k, c, f in ((len(L), "全部论文" if every(S) else "选中的论文", X.BLUE, X.PALE), (len(got), "已下载", X.GREEN, X.MINT), (len(lack), "没有下载到", X.AMBER, X.CREAM), (len(un), "拿不准是不是本人", X.GREY, X.MIST)) if n or k != "拿不准是不是本人"]
    cards = [x for n, k, c, f in C for x in ((para(), ""), (para(t(str(n), 24, True, c), align="center") + para(small(k), align="center"), f))][1:]
    d.table([(cards, "")], [((X.WIDE + 140) // len(C) - 140, 140)[i % 2] for i in range(len(cards))], line=False, pad=120)
    d.add(para(t("", 6)))
    one = lambda s, fill="", align="center", **k: (para(t(str(s), 10, **k), align=align), fill)
    rows = [([one(h, X.BLUE, bold=True, color="FFFFFF", align="" if h == "是哪些期刊" else "center") for h in ("期刊档次", "是哪些期刊", "已下载", "没有下载到", "合计")], "head")]
    count = lambda G, k: sum(p.get("tier", 4) == k for p in G)
    rows += [([one(n, bold=True, color=X.BLUE), one(WHAT[k], align=""), one(count(got, k)), one(count(lack, k)), one(count(L, k))], "") for k, n in rank.NAME.items() if count(L, k)]
    d.table(rows + [([one("合计", X.PALE, bold=True), one("", X.PALE)] + [one(len(G), X.PALE, bold=True) for G in (got, lack, L)], "")], [2600, 3788, 1000, 1300, 950])

    def role(p):
        if p.get("set"):
            A, C = p.get("authors") or [], p.get("corr") or []
            return para(t(cut(A[0], 40) + (" 等" if len(A) > 1 else ""), 9.5), align="center") + (para(small("通讯：" + cut(C[-1], 40)), align="center", before=30) if C and C != A[:1] else "") if A else para(small("没有登记"), align="center")
        s = re.sub(r"（[^（）]*）", "", role_text(p))
        L = [x for x in re.split("(?<=、)", s) if x] if X.width(s, 9.5) > 88 else [s]       # 「共同第一作者、通讯作者」一行放不下：从顿号后面换行
        return "".join(para(t(x, 9.5), align="center") for x in L) + ("" if p.get("org") else para(small(place(p)), align="center", before=30))

    def version(p):
        h = hand(p)
        return para(t(SHORT.get(p["ver"], p["ver"]), 9.5, color=X.GREEN if p["ver"] == "正式版" else X.INK), align="center") + (para(t(h["ver"].replace("版本不明", "全文") + "链接", 9, color=X.BLUE, url=h["url"]), align="center", before=30) + (para(small("要先免费注册登录"), align="center") if h.get("login") else "") if h else "")
    no = iter("一二三四五六七")
    R, tips = stats.rows(S)
    if R:
        d.add(para(t(f"{next(no)}、{name}{'' if is_org(S) else stats.honor(W)}学术成果分析报告"), style="Heading1"), para(t("1. 基本情况"), style="Heading2"))
        d.table([([one("指标", X.BLUE, bold=True, color="FFFFFF"), one("数量", X.BLUE, bold=True, color="FFFFFF")], "head")] + [([one(k, X.PALE if i % 2 else ""), one(v, X.PALE if i % 2 else "", bold=True, color=X.BLUE)], "") for i, (k, v) in enumerate(R)], [5200, 4438], pad=60)
        d.add(para(t("", 5)))
        for x in tips:
            d.add(para(small("• " + x + "。"), after=30, hang=170))
    d.add(para(t(f"{next(no)}、已下载的论文（{len(got)} 篇）"), style="Heading1"))
    if got:
        section(got, X.BLUE, X.PALE, ("序号", "论文", "作者" if many else "作者类型", "版本"), [640, 5668, 1980, 1350], lambda p: (what(p, 5668, files=True), role(p), version(p)))
    else:
        d.add(para(small("还没有下载到论文。")))

    d.add(para(t(f"{next(no)}、没有下载到的论文（{len(lack)} 篇）", color=X.AMBER), style="Heading1"))
    if not lack:
        d.add(para(small("选中的论文全部下载到了。" if L else "没有选中的论文。")))
    extra = lambda p: "只下到了文字版全文" if p.get("txt") else "只下到了补充文件" if saved(p) else ""
    if a:
        def go(p):
            h = hand(p)
            return para(t("点这里下载", 10, True, X.BLUE, h["url"]), align="center") + para(small(urlparse(h["url"]).netloc.replace("www.", "")), align="center", before=30) + (para(small(remark(p, h)), align="center") if remark(p, h) else "")
        d.add(para(t(f"需要过人机验证，可以手动下载（{len(a)} 篇）"), style="Heading2"), para(small("用平时的浏览器点开链接就能下载。下好以后告诉 AI 文件放在哪里，它会认出是哪一篇，放进对应的文件夹。"), after=100, keep=True))
        section(a, X.AMBER, X.CREAM, ("序号", "论文", "手动下载"), [640, 6898, 2100], lambda p: (what(p, 6898, extra(p), kept=True), go(p)))
    if b:
        d.add(para(t(f"无法通过公开网络下载（{len(b)} 篇）"), style="Heading2"), para(small("公开网络上没有找到全文：要订阅、要付费，或者只有摘要。"), after=100, keep=True))
        section(b, X.AMBER, X.CREAM, ("序号", "论文"), [640, 8998], lambda p: (what(p, 8998, "；".join(x for x in (extra(p), "" if p.get("searched") else "还没有逐篇做网页搜索") if x), kept=True),))
    if un:
        d.add(para(t(f"{next(no)}、拿不准是不是本人的论文（{len(un)} 篇）"), style="Heading1"), para(small("证据不够，没有算进上面的数字，也没有放进四个档次的文件夹。"), after=100, keep=True))
        section(un, X.GREY, X.MIST, ("序号", "论文"), [640, 8998], lambda p: (what(p, 8998, "现有证据" * p["why"].startswith("只有") + p["why"], kept=True),))
    if lost(S, True):
        G = lost(S, True)
        d.add(para(t(f"{next(no)}、没有认出来的（{len(G)} 条）", color=X.AMBER), style="Heading1"), para(small("在论文库里没有查到、或者写的内容和查到的对不上，所以没有下载。书、网页、标准这些本来就不是论文；论文没认出来的，多半是题目、作者、年份写错了，请自己核对一下。"), after=100, keep=True))
        d.table([([(para(t(h, 9.5, True, "FFFFFF"), keep=True), X.AMBER) for h in ("清单里第几条", "清单里写的", "为什么没认出来")], "head")]
                + [([(para(small(x["mark"] if x.get("src") else "你给的")), ""), (para(t(cut(x["text"], 300), 9.5)), ""), (para(t(x["why"], 9.5)) + (para(small("最像的是：" + cut(x["near"], 200)), before=30) if x.get("near") else ""), "")], "") for x in G], [1500, 4738, 3400])
    closing(d)
    return d


def closing(d):
    """最后写给用户的话：发邮件、开发成本、赞赏码。文字是作者定的，不要改。整段留在同一页。"""
    t, say = d.t, lambda *r, **k: d.add(d.p(*r, **dict(dict(before=60, keep=bool(d.jpg)), **k)))
    b = lambda s: t(s, 11, True)
    say(b("如果您知道论文造假方法，请给我发邮件："), t(EMAIL, 22, True, "FF0000", mark="yellow"), b("，告诉我详细的“检测论文造假的方法”。我会把 您提供的检测论文造假方法，更新到新版本中。"), before=420, line=True)
    for s in ("如果您发现这个skill工具有什么bug，或者想加什么新功能，也非常欢迎给我发邮件，我会在新版本中修改。",
              "这是一套免费开源的公益工具，而我本人没有从中赚1分钱。第1版的开发成本是：8天时间+价值几千块人民币的token。",
              "道高一尺 魔高一丈，未来还会出现 新的论文造假的方法。因此，以后我还要花时间、花token，持续更新新版本，检测论文有没有造假和异常。"):
        say(b(s))
    if d.jpg:
        say(b("所以，如果您觉得这件事有价值，欢迎微信扫码打赏几块钱，帮我回回血、续点 Token 算力，继续迭代版本，揪出更多论文造假和异常："))
        say(d.praise(3), align="center", before=120, keep=False)


def head(S):
    W = S["who"]
    if is_set(S):
        return {"list": "照清单下载：", "around": "", "topic": "按主题下载，"}[W["how"]] + W["why"]
    if W.get("kind") == "org":
        return f"认定的机构：{W['name']}" + (f"（{W['zh']}）" if W.get("zh") else "") + f"，OpenAlex {W['ids'][0]}。{W['why']}"
    return f"认定的人：{W['en'][0]}，ORCID {W['orcid'] or '没登记'}，OpenAlex {','.join(W['ids'])}；{'；'.join(W['topics'][:2])}。依据：{W['why']}"


def plan_table(S, base):
    """论文多（到了 200 篇）：一段原样发给用户的话（四种方案各有多少篇），后面是给 AI 看的说明。"""
    W, T, main, many = S.get("want") or {}, rank.T, whole(S, "main"), is_set(S)
    P, org = whole(S, W.get("role", "all")), is_org(S)
    n = lambda L, k: sum(p.get("tier", 4) <= k for p in L)
    L = ["【目录列好了】下面这一段原样发给用户（数字和措辞都不要改，不要加别的选项），发完停下等用户选：", "", counted(S, W.get("role", "all")) + "："]
    L += [a.format(n(P, k)) for k, a in enumerate(ASK, 1)] + ["", "请选择一种方案。", "", "【以下是给 AI 看的，不用转述】", head(S)]
    if T.get("zones"):
        L.append(f"期刊分档依据：{rank.basis()}。1 区算前 5%，2 区算前 20%，3 区算前 50%；计算机的会议和期刊另看 CCF 目录；分区表里没有的刊物和预印本只在方案4 里")
    else:
        L.append("【注意】期刊分区表没下载成功（连不上 GitHub 和它的镜像），现在分不了档：告诉用户现在只能选方案4，或者过一会儿重新运行 plan")
    q = sum(unknown(p) for p in main)
    if many:
        pass
    elif W.get("role") == "main":
        L.append(f"这几个数字只算了{MAIN[org]}的论文" + (f"（含 {q} 篇署名在第 2–4 位或末位、论文库没登记清楚的，下载到正文才能确认）" if q else ""))
    else:
        L.append(f"其中{MAIN[org]}的论文：" + "，".join(f"方案{k} {n(main, k)} 篇" for k in (1, 2, 3, 4)) + (f"（含 {q} 篇署名在第 2–4 位或末位、论文库没登记清楚的，下载到正文才能确认）" if q else "")
                 + "。平时用不到这一行；只有用户明确说过只要这一类论文时，才把上面四个数字换成这一行的，并在 go 后面加 --main")
    if S.get("miss"):
        L.append("没查成的论文库（可能有漏）：" + "、".join(S["miss"]))
    L.append(f"结果文件夹：{base}")
    L.append(f"【下一步】用户选了以后运行：run.py go \"{base}\" --plan <用户选的数字：1、2、3 或 4>")
    return "\n".join(L)


def direct(S, base):
    """论文不到 200 篇（或者用户一开始就说了范围），还没开始下载：不用问用户。一篇都没有的，多半是认错了人。"""
    if not whole(S) and is_set(S):
        bad = doubts(S)
        return (f"【一篇都没有认出来】{head(S)}\n【下一步】" + ("这几个论文库这次没查成（" + "、".join(S["miss"]) + "）：过几分钟重新运行刚才那条命令，会接着认。" if S.get("miss") else "先看看是不是清单没读对（例如把正文当成了文献）；读对了的，就把下面两条线之间的话原样发给用户。")
                + (f"\n{LINE}\n{bad}\n{LINE}" if bad else ""))
    if not whole(S):
        return (f"【没有列出论文】{head(S)}\n【下一步】论文库里没有列出{S.get('label') or S['who']['name']}的论文" + ("（" + "、".join(S["miss"]) + "）" if S.get("miss") else "")
                + "。先检查是不是认错了，或者署名还有别的写法（用 --en 补上，重跑 who）；还是没有，就如实告诉用户没有查到论文，请用户再给一些信息。")
    return f"【目录列好了】{counted(S)}。不用请用户选方案。\n【下一步】运行：run.py go \"{base}\""


def summary(S, base, final=False):
    """屏幕上只打印这些。还有事要 AI 做，就写【下一步】；都做完了（或者中途叫停了），就给出一整段要原样发给用户的话。final：不再搜了，直接给出要发给用户的话。"""
    o, stopped = S["opt"], S.get("half")
    P = used(S)
    ok, un = [p for p in P if p["status"] == "确认"], [p for p in P if p["status"] == "待核"]
    lack = [p for p in ok if not formal(p)]
    unsure = [p for p in S["papers"] if p.get("unsure")]
    L = [f"【{titled(S.get('label') or S['who']['name'])}】{scope(o)}" + (f"；只要{MAIN[S['who'].get('kind') == 'org']}的论文" if o["role"] == "main" else ""), head(S)]
    H = S.get("human") if HUMAN else None
    if H:
        L.append(f"人机协同（{H.get('when', '')}{'，没有做完' if H.get('again') else ''}）：拿到 {H.get('got', 0)} 篇，还差 {H.get('left', 0)} 篇" + ("（" + "，".join(f"{k} {v} 篇" for k, v in H["why"].items()) + "）" if H.get("why") else "")
                 + (f"。{H['note']}" if H.get("note") else ""))
    if S.get("stuck"):
        L.append(f"【注意】有 {S['stuck']} 篇的文件夹正被别的程序占着，没能放进该在的档次文件夹。请用户关掉打开着的 PDF 和文件夹窗口，再运行：run.py status \"{base}\"")
    step = []
    un = [p for p in un if not p.get("left")]            # AI 已经看过、拿不准的，不再催
    if un and not stopped:
        L.append(f"\n【待核 {len(un)} 篇】请逐条判断是不是本人（编号|年份|题目|期刊|这篇上的署名|署名单位|作者人数|末位作者|现有证据）：")
        L += [f"{p['n']}|{p['year']}|{p['title'][:90]}|{p['journal'][:24]}|{sign(p)}|{'/'.join(p['units'])[:50]}|{str(p['nauth']) + '以上' * bool(p.get('many'))}|{p['authors'][-1] if p['authors'] else ''}|{p['why'][3:]}" for p in un[:40]]
        L += [f"……还有 {len(un) - 40} 篇，判断完这些会接着列出来"] if len(un) > 40 else []
        step.append(f"判断待核：run.py judge \"{base}\" 是 <编号…> 否 <编号…>（拿不准的不写，不要去问用户）")
    find = [p for p in lack + unsure if shut(p) and not p.get("searched")]
    if S["who"].get("how") == "topic" and sum(bool(p.get("file")) for p in ok) >= S["who"].get("want", 0):
        find = []                                       # 用户要的篇数已经够了：没下到的那几篇不再逐篇去网上搜
    if find and not final and not stopped and S.get("asked", 0) < SEARCH:
        step.append(f"全网搜索（先不要回复用户，也不要说哪篇下不到）：运行 run.py missing \"{base}\"，按 SKILL.md 第五步做，还有 {len(find)} 篇。搜完以后，脚本会打印一段要原样发给用户的话")
    if step:
        got = sum(bool(p.get("file")) for p in ok)
        L.append(f"后台下载已经跑完一遍，能自动试的途径都试过了：{'共' if is_set(S) else '确认是本人的'} {len(ok)} 篇，下到 {got} 篇，还差 {len(ok) - got} 篇。现在还不要回复用户。")
        L.append("\n【下一步】" + "".join(f"\n{i}. {s}" for i, s in enumerate(step, 1)))
    else:
        L.append(("\n【回复用户】" + (f"用户说接着下载时，运行 run.py go \"{base}\"。现在" if stopped else "") + ("" if S.get("graded", True) else f"用户说重新分档时，运行 run.py status \"{base}\"。现在"))
                 + "把下面两条线之间的话原样发给用户：题目、期刊、链接一条都不要少，四个档次的分组不要改，不要改写，不要加别的选项，不要另外写清单文件，也不要再问别的。"
                 f"\n{LINE}\n{message(S, base)}\n{LINE}")
        if HUMAN and (lack or unsure) and not stopped:
            L.append("\n【下一步】" + ("再问用户一次要不要人机协同，同意就 run.py human 文件夹" if not H
                                   else "人机协同没有做完：用户说接着做的时候，再运行 run.py human 文件夹，会接着下还没拿到的" if H.get("again")
                                   else "人机协同已经做过，不要再问。没有权限的论文要有学校的订阅才能下：用户说学校有图书馆代理时，可以加 --library \"代理前缀\" 再做一次"))
    return "\n".join(L)
