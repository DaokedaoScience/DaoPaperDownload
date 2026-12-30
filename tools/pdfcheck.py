# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""验真：下回来的 PDF 是不是这一篇、是不是正式版；从正文里认作者类型、邮箱、数据库编号。"""
import difflib, re, threading, unicodedata
from common import flat, words
from who import Name

LOCK = threading.Lock()                                 # PyMuPDF 不能几个线程同时用
SUPP = re.compile(r"(?i)supplementa(ry|l) (materials?|information|data|figures?|appendix|text)|supporting information|this pdf file includes|\bSI appendix\b|electronic supplementary")
PRE = re.compile(r"(?i)LTSpreprints|langtaosha|10\.65215/|10\.1101/\d{4}\.|10\.1101/\d{6}\b|10\.64898/|biorxiv|medrxiv|research ?square|10\.21203/|arxiv:\s?(\d|[a-z\-]+(\.[a-z]{2})?/\d)|chemrxiv|not certified by peer review|this preprint|preprint (doi|server|version)")
MAN = re.compile(r"(?i)author manuscript|HHS Public Access|accepted (article|manuscript)|accepted for publication and undergone|this article has been accepted|uncorrected proof|unedited version|article in press")
STOP = re.compile(r"(?i)published online|received[ :]|\babstract\b|copyright|©|\n\s*\n")


def read(path):
    """返回 (每页文字, 元数据)。打不开返回 (None, 原因)。"""
    import pymupdf
    with LOCK:
        try:
            pymupdf.TOOLS.mupdf_display_errors(False)
            with pymupdf.open(path) as d:
                if d.needs_pass:
                    return None, "加密了，打不开"
                return [p.get_text() for p in d], d.metadata or {}
        except Exception as e:
            return None, f"打不开（{type(e).__name__}）"


WP = re.compile(r"(?i)\b(working|discussion) papers?\s*(series|no\b|number|#|\d)")


REFS = re.compile(r"(?im)^\W*(?:\d+\.?\s*)?(?:(?:notes and )?references?\b|literature cited|works cited|bibliography|参\s*考\s*文\s*献)")
BOOK = re.compile(r"(?i)\b(book of abstracts|abstracts? (book|volume|supplement)|(conference|congress|meeting|symposium) abstracts?|poster (session|presentations?|abstracts?)|program(me)? (and|&) abstracts)\b|摘要集|论文摘要|会议摘要")
TASTE = re.compile(r"(?i)this is a preview|end of (this|the) preview|preview of (the )?(full )?(text|article|chapter)|(continue reading|read|access|purchase|buy) the (full|rest of the|complete) (text|article|paper|chapter|version)|试读|仅(展示|显示).{0,4}部分|剩余.{0,8}页")


def partial(pages, p):
    """只有摘要、摘要集里的一段、试读的头几页：都不算全文。返回原因，是全文就返回空。"""
    n, need, full = len(pages), p.get("pages", 0), "\n".join(pages)
    if need == 1:                                       # 起止页一样：多半是文章编号（102367 这种），不是页码，等于不知道有几页
        need = 0
    if BOOK.search(re.sub(r"\s+", " ", pages[0])[:400]) and not BOOK.search(p["title"]) and (n <= 2 or n >= 30):
        return "这是会议摘要（集），不是全文"
    if need >= 5 and n <= 2:
        return f"只有 {n} 页（全文约 {need} 页），像摘要或试读页，不是全文"
    if REFS.search(full) or len(re.findall(r"(?m)^\W{0,2}\d{1,2}[.)\]]\s+[A-Z][\w'’\-]+,? (?:[A-Z][.,]|et al)", full)) >= 5 or set("12345") <= set(re.findall(r"(?m)^\[(\d{1,2})\]\s+[A-Z]", full)) or 0 < need <= 3 or p.get("kind") in ("editorial", "letter"):
        return ""                                       # 有参考文献，或者本来就只有一两页（短讯、社论、来信）
    if n <= 2:
        return f"只有 {n} 页，也没有参考文献，像摘要，不是全文"
    if need >= 8 and n < .5 * need or TASTE.search(pages[-1]) and n < (need or 8):
        return f"只有 {n} 页" + (f"（全文约 {need} 页）" if need else "") + "，也没有参考文献，像试读的部分，不是全文"
    return ""


def squeeze(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).lower()


def check(pages, p, meta=None):
    """返回 (是不是这一篇, 版本或不通过的原因)。版本：正式版 / 作者手稿 / 预印本 / 版本待核。"""
    n, full = len(pages), "\n".join(pages)
    p.pop("moved", None)
    if n == 0:
        return False, "空文件"
    head, two = "\n".join(pages[:3]), "\n".join(pages[:2])
    if len(full.strip()) < 400 * min(n, 3):             # 扫描件没有文字层
        t = flat((meta or {}).get("title") or "")
        if p.get("pages", 0) >= 5 and n < .5 * p["pages"]:
            return False, f"只有 {n} 页（全文约 {p['pages']} 页），不是全文"
        return (True, "扫描件，没法核对文字") if n >= 2 or (t and t[:40] == flat(p["title"])[:40]) else (False, "几乎没有文字")
    top = re.sub(r"\s+", " ", pages[0])[:900]
    if SUPP.search(top[:500]) and not SUPP.search(p["title"]):
        return False, "这是补充材料，不是正文"
    if re.search(r"(?i)^\W*(correction|erratum|corrigendum|retraction note)\b", top[:80]) and not re.match(r"(?i)(correction|erratum)", p["title"]):
        return False, "这是更正通知，不是正文"
    body = re.split(r"(?i)\n\s*(references( and notes)?|literature cited|bibliography)\s*\n", two)[0]
    sq, dois = squeeze(head), [d for d in [p["doi"]] if d]
    doi = any(squeeze(d) in sq for d in dois)
    fam = []
    for a in p.get("authors", [])[:6] + p.get("authors", [])[-2:]:
        t = [x for x in words(a) if len(x) > 1]
        if t:                                           # 短的姓（Li、Wu）单独找会碰巧落在别的词里，要连着名字或首字母一起找
            fam.append({x for x in (t[0], t[-1]) if len(x) > 2} | {x for x in ("".join(t), t[0][0] + t[-1], t[-1] + t[0][0], t[-1] + "".join(t[:-1])) if len(x) > 2})
    F2 = flat(two)

    def near(T):                                        # 作者名单紧跟在题目后面，才是文章的标题；参考文献里引用它时，作者写在前面
        i = F2.find(T)
        return i >= 0 and fam and sum(any(x in F2[i + len(T):i + len(T) + 700] for x in t) for t in fam[:6]) >= .6 * len(fam[:6])
    hit, r0 = 0, 0                                      # 2 = 题目原样出现；1 = 词序几乎一样（换行、上下标打断了原文）；0 = 没有
    for title in [p["title"]] + p.get("alt", []):       # alt：预印本用过的旧题目
        T, w = flat(title), words(title)
        if T and any(x in flat(body) for x in (T[:60], T[-50:])):
            hit = 2
        elif T and T[:60] in F2 and (near(T[:60]) or doi and (n >= 3 or p.get("pages", 0) <= 3)):
            hit = 2                                     # Science 常把上一篇的结尾和参考文献排在同一页，题目在「参考文献」后面
        elif len(w) >= 4 and not hit:
            b = words(re.sub(r"[-‐­]\s*\n\s*", "", body))[:1500]
            r = max((difflib.SequenceMatcher(None, w, b[i:i + len(w) + 2], autojunk=False).ratio() for i in range(len(b)) if b[i] in w[:3]), default=0)
            r0 = max(r0, r)
            hit = 1 if r >= .93 or (doi and r >= .75) else 0
        if hit == 2:
            if flat(title) != flat(p["title"]):
                p["moved"] = title                      # 按旧题目对上的：发表时改过题目
            break
    A = flat("\n".join(pages[:2]) + pages[-1])
    who = sum(any(x in A for x in t) for t in fam) / len(fam) if fam else 0
    if not hit and r0 >= .6 and who >= .8 and not doi and PRE.search("\n".join(pages[:2])) and not partial(pages, p):
        p["moved"] = True                               # 预印本发表时改过题目
        return True, "预印本"
    if not ((hit and (who >= .5 or doi)) or (doi and who >= .6)):
        return False, "题目、作者或 DOI 对不上，不是这一篇"
    part = partial(pages, p)
    if part:
        return False, part
    edge = "\n".join(l for q in pages[:2] for l in q.split("\n")[:14] + q.split("\n")[-14:])
    if not doi and not p.get("is_pre"):                 # 页眉页脚印着另一个 DOI：题目很像的另一篇（同一作者的综述、图书章节）
        own = {d for d in re.findall(r"10\.\d{4,9}/[^\s\"<>)]+", edge.lower()) if not PRE.search(d) and not re.match(r"10\.(1101|48550|21203|65215|64898|26434)/", d)}
        if own and not any(d.rstrip(".,;") in p.get("pre", []) for d in own) and not PRE.search(edge) and hit < 2:
            return False, "印着另一个 DOI：" + sorted(own)[0][:50]
    alls = squeeze(full)
    if p.get("is_pre"):
        return True, "预印本"
    pre, man = PRE.search(edge), MAN.search(pages[0])
    if p["doi"].startswith("10.48550/"):                # 会议不编 DOI、登记的是 arXiv 的：印着它的，就是 arXiv 上那一版
        pre, doi, dois = pre or doi, False, []
    if pre and not doi:
        return True, "预印本"
    if man and not (doi and "article in press" not in man.group(0).lower() and "manuscript" not in man.group(0).lower() and "public access" not in man.group(0).lower()):
        return True, "作者手稿"
    if doi or any(squeeze(d) in alls for d in dois):
        return True, "正式版"
    j = flat(p.get("journal"))
    if j and len(j) >= 4 and j in flat(edge):           # 老文章没印 DOI，但页眉页脚有刊名
        return True, "正式版"
    b = flat(p.get("book")) if p.get("kind") == "conference-paper" else ""
    if len(b) >= 20 and b in flat(pages[0]):            # 会议论文把论文集的名字印在第一页的左下角：Proceedings of the 40th International Conference on Machine Learning, Honolulu…
        return True, "正式版"
    if any(squeeze(d) in sq for d in p.get("pre") or []) or WP.search(edge):       # 印着预印本的 DOI，或者写着「Working Paper No. 257」：是发表前的工作论文
        return True, "预印本"
    return True, "版本待核"


SYM = r"[*†‡§¶#✉&⁎∗]"


def role(pages, me: Name, idx, n):
    """从正文看作者类型。返回 dict：first / cofirst / corr（True、False、None=没写）。"""
    t = re.sub(r"@\s*\n\s*", "@", "\n".join(pages))     # 邮箱常在 @ 后面换行
    first = re.sub(r"[∗⁎＊]", "*", pages[0] + ("\n" + pages[1] if len(pages) > 1 else ""))
    ini = re.compile(me.initials())
    corr, seen = None, False
    for m in re.finditer(r"(?i)(correspondence(?! to the)|corresponding authors?|to whom (all )?correspondence|(material|materials) (and )?requests?.{0,30}addressed|lead contacts?|e-?mails?( address(es)?)?\s*[:.]|通[讯信]作者)", t):
        s = STOP.split(t[m.start():m.start() + 420].replace("\r", ""))[0][:320]
        mails = re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", s)
        if ini.search(re.sub(r"\s+", " ", s)) or any(me.owns(x) for x in mails):
            corr = True
            break
        if mails or re.search(r"\b[A-Z]\.\s?-?[A-Z]", s):
            seen = True                                 # 明写了通讯作者，但不是这个人
    sym = {}                                            # 每个符号在脚注里是什么意思
    for m in re.finditer(rf"({SYM})\s*(?:indicates? |denotes? |=\s*)?((?:these|those|both|the first|co-?first|joint|equal|contributed|to whom|correspond|correspondence|co-?correspond|e-?mail|author for|lead contact|present address)[^\n]{{0,90}}(?:\n[^\n]{{0,60}})?)", first + "\n" + pages[-1], re.I):
        s = m.group(2).lower()
        sym.setdefault(m.group(1), "同" if re.search(r"equal|co-?first|joint first", s) else "通" if re.search(r"correspond|e-?mail|whom|lead contact", s) else "")
    after = re.search(rf"(?:{me.initials()})((?:[\s,\d]|{SYM}|\b[a-z]\b){{0,24}})", first)
    marks = set(re.findall(SYM, after.group(after.lastindex))) if after else set()
    if any(sym.get(x) == "通" for x in marks) or "✉" in marks:
        corr = True
    co = any(sym.get(x) == "同" for x in marks) and idx <= 7
    num = {m.group(1) for m in re.finditer(r"(?<![\d.])(\d{1,2})\s?(?:these|those) (?:first )?(?:\w+ )?authors? (?:have )?contributed equally", first + "\n" + pages[-1], re.I)}
    if num and after and num & set(re.findall(r"\d+", after.group(after.lastindex))) and idx <= 7:
        co = True
    if not co and idx > 0:                              # 「A.B. and C.D. contributed equally」或「contributed equally: 甲, 乙」
        for m in re.finditer(r"(?i)contribut\w* equally|equal contribut\w*|co-?first authors?|共同第一作者|同等贡献", t):
            s, z = re.sub(r"\s+", " ", t[max(0, m.start() - 160):m.start()]), re.sub(r"\s+", " ", t[m.end():m.end() + 200])
            s = "" if re.search(r"(?i)(these|those|both|the first \w+)( \w+)? authors?[^.]*$", s) else re.split(r"(?<=[a-z)])\.\s?(?=[A-Z\d][A-Za-z])|;", s)[-1]
            z = z.split(". ")[0] if re.match(r"(to this work)?\s*[:：]", z) else ""
            if ini.search(s + " | " + z) and idx <= 7:
                co = True
    many = bool(re.search(r"(?i)contributed equally|equal contribution|co-?first", t))
    return dict(first=idx == 0, cofirst=co or (idx == 0 and many and (co or any(v == "同" for v in sym.values()))), corr=corr if corr else (False if seen else None))


IDS = {  # 正文里的数据库编号 → 正则
    "PDB": r"(?i:\bPDB|Protein Data Bank|\bRCSB|wwPDB)[^.;]{0,160}", "EMDB": r"\bEMD-?\s?(\d{4,5})\b", "EMPIAR": r"\bEMPIAR-?\s?(\d{5})\b", "GEO": r"\b(GSE\d{3,7})\b",
    "ENA": r"\b(PRJ(?:NA|EB|DB)\d{4,8}|[SED]R[PR]\d{5,9})\b", "GenBank": r"(?i:\bGen\s?Bank|insdc[:./]|\bDDBJ|nucleotide (?:sequence )?(?:database|archive))[^;]{0,300}", "ArrayExpress": r"\b(E-[A-Z]{4}-\d{2,6})\b", "BioImage Archive": r"\b(S-(?:BIAD|BSST)\d{1,5})\b", "PRIDE": r"\b(PXD\d{6})\b", "MetaboLights": r"\b(MTBLS\d{1,6})\b", "Metabolomics Workbench": r"(?i:Metabolomics\s?Workbench)[^;]{0,300}?\b(ST\d{6})\b",
    "BMRB": r"(?i:\bBMRB|Biological Magnetic Resonance)[^.;]{0,120}?\b(\d{4,6})\b", "SASBDB": r"\b(SASD[A-Z0-9]{3,4})\b", "COD": r"(?:(?i:Crystallography Open Database)|\bCOD(?: ID| no| entr))[^.;]{0,60}?\b([1-9]\d{6})\b", "CCDC": r"\bCCDC(?:|(?![A-Za-z\d])[^.;]{0,40}?(?<![A-Za-z\d]))([1-9]\d{5,6})\b",
    "OpenNeuro": r"(?i)openneuro[^;]{0,120}?\b(ds\d{6})\b", "DANDI": r"(?i)\bdandi(?:set|:|\s?archive|\b)[^;]{0,60}?\b(\d{6})\b", "NeuroVault": r"(?i)neurovault(?:\.org/collections/|[^.;]{0,40}?collections?\s)(\d{1,6})\b", "PhysioNet": r"(?i)physionet\.org/content/([\w-]+/\d[\d.]*\d)",
    "MassIVE": r"\b(MSV\d{9})\b", "iProX": r"\b(IPX\d{7,12})\b", "jPOST": r"\b(JPST\d{6})\b", "GSA": r"\b((?:CRA|OMIX|PRJCA)\d{6})\b", "GSA-Human": r"\b(HRA\d{6})\b", "CNGB": r"\b(CNP\d{7})\b", "Synapse": r"\b(syn\d{6,9})\b", "HEPData": r"(?i)hepdata[^;]{0,80}?\b(ins\d{5,8})\b",
    "dbGaP": r"\b(phs\d{6})(?:\.v\d+(?:\.p\d+)?)?\b", "EGA": r"\b(EGA[SDC]\d{11})\b", "JGA": r"\b(JGA[SD]\d{6,12})\b", "临床试验登记": r"\b(NCT\d{8}|ChiCTR[-A-Za-z]{0,8}\d{8,12}|ISRCTN\d{8}|CRD\d{8,14}|UMIN\d{9}|ACTRN\d{14}|jRCT\w{8,12})\b"}
LOWER = ("OpenNeuro", "PhysioNet", "Synapse", "HEPData", "dbGaP", "临床试验登记")      # 编号要照原样写的，别的一律大写
REPO = re.compile(r"10\.(?:5281/zenodo\.\d+|6084/m9\.figshare\.(?:c\.)?\d+(?:\.v\d+)?|25452/figshare\.plus\.(?:c\.)?\d+(?:\.v\d+)?|5061/dryad\.\w+|17632/\w+(?:\.\d+)?|7910/DVN/\w+|(?:57760|11922)/sciencedb\.[\w.]*\d|17605/OSF\.IO/\w+|15468/dl\.\w+|3886/(?:E|ICPSR)\w+|1594/PANGAEA\.\d+|17182/hepdata\.\d+(?:\.v\d+)?(?:/t\d+)?|24435/materialscloud:[\w-]+|4121/[\w./-]*[\da-f](?:\.v\d+)?|5524/\d+|21227/[\w-]+|13026/[\w-]+|18112/openneuro\.ds\d{6}(?:\.v\d+(?:\.\d+)*)?|7303/syn\d+|5255/UKDA-SN-[\w-]+"
                  r"|18419/DARUS-\d+|5683/SP\d?/\w+|18710/[A-Z0-9]{6}\b|34894/\w+|(?:57745|15454)/\w+|48804/\w+|11588/data/\w+|26165/JUELICH-DATA/\w+|25625/\w+|22002/D1\.\d+|24433/CO\.\d+(?:\.v\d+)?|12751/g-node\.\w+|17617/3\.\w+|13012/B2IDB-[\w-]+|15131/shef\.data\.\d+(?:\.v\d+)?|25387/g3\.\d+(?:\.v\d+)?|11583/DTU\.\d+(?:\.v\d+)?|5522/04/\d+(?:\.v\d+)?)", re.I)
HOST = {  # 代码仓库、网盘的网址 → 正则。取出来的部分前面加上名字，写成「github:作者/仓库」
    "osf": r"(?i)\bosf\.io/(?!preprints|registries|meetings|search|view)([a-z0-9]{5})\b", "zenodo": r"(?i)zenodo\.org/records?/(\d+)", "github": r"(?i)(?<![\w.])(?:www\.)?github\.com/(?!orgs/|topics/|features/|about/|search|sponsors/|settings/|marketplace/|apps/|user-attachments/|login)([\w-]+/[\w.-]+)",
    "gitlab": r"(?i)\b(gitlab\.[a-z][\w.-]+/[\w.-]+/[\w.-]+(?:/(?!-/|tree/|blob/|raw/|issues|commit)[\w.-]+)*)", "bitbucket": r"(?i)\bbitbucket\.org/([\w-]+/[\w.-]+)", "codeberg": r"(?i)\bcodeberg\.org/([\w-]+/[\w.-]+)",
    "hf": r"(?i)\b(?:huggingface|hf)\.co/(?!papers/|docs/|blog/|learn/|join|spaces/)((?:datasets/)?[\w-]+/[\w.-]+)",
    "link": r"(?i)\b((?:pan\.baidu\.com/s|pan\.quark\.cn/s|www\.ali(?:yundrive|pan)\.com/s|drive\.google\.com|www\.dropbox\.com|1drv\.ms|mega\.nz|[\w-]+\.box\.com|gitee\.com|gist\.github\.com|codeocean\.com/capsule|(?:www\.)?kaggle\.com/(?:datasets|competitions|code)|(?:www\.)?scidb\.cn|ieee-dataport\.org|[\w-]+\.sharepoint\.com)/[\w./?=&%+~:#-]*[\w/])"}


def unnumber(t):
    """预印本常常每行都印着行号，把句子和网址切碎：单独成行的、粘在行尾的（multi-ism.980）都去掉。不是一个接一个往上数的数字不动。"""
    L = t.split("\n")
    N = [int(m.group(1)) for x in L for m in [re.fullmatch(r"\s*([0-9]{1,4})\s*", x)] if m]
    if sum(b == a + 1 for a, b in zip(N, N[1:])) < max(60, .5 * len(N)):
        return t
    out, last = [], None
    for x in L:
        m = re.search(r"([0-9]{1,4})\s*$", x)
        n = int(m.group(1)) if m else -1
        if m and not x[:m.start()].strip() and (last is None or 0 < n - last < 4):
            last = n
        elif m and last is not None and n == last + 1:
            last = n
            out.append(x[:m.start()].rstrip())
        else:
            out.append(x)
    return "\n".join(out)


def glue(pages):
    """整篇文字接成一段，断行的网址、编号接回去。有的出版社（BMC）在网址的每个字母中间夹一个看不见的字符，先去掉。"""
    pages = [re.sub(r"[\u200b-\u200d\u2060\ufeff]", "", re.sub(r"\u00ad[ \t]*\n?[ \t]*", "", x)) for x in pages]
    t = re.sub(r"(\S*[a-z])-[ \t]*\n\s*(?=[a-z])", lambda m: m.group(1) + "-" * ("/" in m.group(1)), unnumber("\n".join(pages)))      # 网址里的连字符是网址自己的，别的是断词
    t = re.sub(r"(?<=[/\-_=])[ \t]*\n\s*(?=[\w(])", "", t)
    return re.sub(r"((?:https?:|www\.|doi|10\.\d{4})\S*\.)[ \t]*\n\s*(?=[a-z\d]\S*[/\d])", r"\1", t)      # 断在点号后面的网址：下一行也得像网址，不是新的一句话


def ids(pages):
    """正文里提到的数据库编号和数据仓库、代码仓库的链接。"""
    t = glue(pages)
    out = {}
    for k, rx in IDS.items():
        if k == "PDB":
            v = {x.upper() for s in re.findall(rx, t) for x in re.findall(r"\b([1-9][A-Za-z0-9]{3})\b", s) if re.search(r"[A-Za-z]", x) and re.search(r"\d.*", x[1:] or "") or re.fullmatch(r"[1-9][A-Z]{3}", x)}
        elif k == "GenBank":
            v = set()
            span = r"\b([A-Z]{2})(\d{6})(?:\.\d)?\s*(?:[-–—]|to)\s*(?:\1)?(\d{6})\b"      # OR123456–OR123460：一段连着的，合成一个文件取
            for s in re.findall(rx, t):
                v |= {f"{a}{i}-{a}{j}" for a, i, j in re.findall(span, s) if 0 < int(j) - int(i) < 3000}
                v |= {x for x in re.findall(r"\b([A-Z]{2}\d{6}|[A-Z]{4}\d{8,10}|[A-Z]{6}\d{9,11})(?:\.\d)?\b", re.sub(span, " ", s)) if not x.startswith("PRJ")}
        else:
            v = {x if k in LOWER else x.upper() for x in re.findall(rx, t)}
        if v:
            out[k] = sorted(v)[:60]
    r = {x.rstrip(".").lower(): 0 for x in REPO.findall(t)}
    r.update({"10.6084/m9.figshare." + x: 0 for x in re.findall(r"(?i)figshare\.com/articles/(?:[\w%.-]+/)*?(\d{5,9})\b", t)})
    r.update({"10.17632/" + x.lower() + ("." + v if v else ""): 0 for x, v in re.findall(r"(?i)data\.mendeley\.com/datasets/(\w{10})(?:/(\d+))?", t)})
    r.update({"10.3886/e" + x: 0 for x in re.findall(r"(?i)openicpsr\.org/openicpsr/project/(\d+)", t)})
    for k, rx in HOST.items():
        for x in re.findall(rx, t):
            x = re.sub(r"(?i)\.git$|/https?$", "", x.rstrip("."))
            if k in ("github", "gitlab", "bitbucket", "codeberg"):      # 句号后面粘着文献序号、行号：calico/baskerville.652
                x = re.sub(r"(?<=[A-Za-z_])\.\d{1,3}$", "", x)
            if x.lower() not in {y.split(":", 1)[-1].lower() for y in r if y.startswith(k + ":")}:      # 大小写不同的是同一个
                r[f"{k}:{x.lower() if k == 'osf' else x}"] = 0
    names = {x.lower() for x in r}
    for x in [x for x in r if not x.startswith("10.")]:      # 句号后面的字、参考文献的序号粘在了仓库名字上：有干净的那一个，就不要粘了的
        if any(x[:i].lower() in names and not re.match(r"(?i)\.(jl|js|py|io|r|cpp|net|sh|nf|ai|m)$", x[i:]) for i in [m.start() for m in re.finditer(r"\.", x)]):
            r.pop(x)
    if r:
        out["仓库"] = sorted(r)[:80]
    if re.search(r"(?i)(available|provided|obtained)[^.]{0,80}(up)?on (reasonable )?request", t):
        out["可索取"] = True
    return out
