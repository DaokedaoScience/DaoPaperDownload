# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""数据仓库、代码仓库和专业数据库：拿着 DOI 或编号，把里面的文件一个一个取回来。
  通用仓库：Zenodo、Figshare、Dryad、Mendeley Data、OSF、Dataverse（世界各地上百家大学用的都是它）、PANGAEA、Hugging Face，以及网页上写着文件地址的别的仓库
  代码：GitHub、GitLab、Bitbucket、Codeberg。挑论文发表时的那个版本，不是今天的最新版
  专业数据库：PDB、EMDB、GEO、ENA/SRA、ArrayExpress、BioImage Archive、PRIDE、MetaboLights、Metabolomics Workbench、BMRB、SASBDB、OpenNeuro、DANDI、NeuroVault、PhysioNet、COD
  只能给链接的：要登录、要申请、要过人机验证，或者单个就有几十 GB 的
只收这篇论文自己的：正文里说是自己存的，或者登记的作者、论文对得上；引用别人的数据只记一笔，不下载。"""
import json, os, re
from urllib.parse import quote, unquote, urljoin, urlparse
import clues
from common import MB, flat, plain, size_text, words
from pdfcheck import REPO

ONCE = "没有重复下载"                                   # 同一份东西在别处已经下过了
READS = 2048 * MB                                       # 测序、质谱的原始文件一套动不动几十 GB：一套合计最多下这么多，其余的只记链接
LIGHT = re.compile(r"(?i)\.(csv|tsv|xlsx?|xlsm|ods|docx?|rtf|txt|md|json|xml|ya?ml|py|r|rmd|m|jl|ipynb|sh|do|sas|sps|c|cpp|h|java|js|f90|pl|nb|pdf)$")
HEAVY = re.compile(r"(?i)\.(mp4|mov|avi|wmv|mkv|mpe?g|webm|m4v|wav|mp3)$")
DATA = re.compile(r"(?i)\.(csv|tsv|xlsx?|xlsm|ods|zip|t?gz|tar|7z|rar|bz2|xz|nc4?|h5|hdf5?|mat|rds|rdata|rda|json|txt|tab|dat|tiff?|sav|dta|sas7bdat|fasta|fa|fastq|bam|vcf|nii|cif|pdb|mol2?|sdf|pkl|npy|npz|parquet|ipynb|py|r|m|docx?|pdf|shp|kml|geojson|las|ply|stl|obj|mp4|avi|mov)$")
AVAIL = re.compile(r"(?i)(data|code|materials?|software|resource|accession)[\w, ]{0,30}(availability|numbers?|codes?)\b|\bavailability of (?:the )?(?:supporting |source )?(?:data|code|materials?|software)|deposited data|deposition|数据可用性")
OWN = re.compile(r"(?i)deposit|accession|available (at|in|from|on|under|via|through)|has been (submitted|uploaded)|have been (submitted|uploaded)|generated in this|this study|this paper|data (set|file)\s?\d")
OWN = re.compile(OWN.pattern + r"|be (?:freely |also )?(?:downloaded|obtained|retrieved|accessed) (?:from|at|via|through)")
MADE = re.compile(r"(?i)\b(?:have|has|had|was|were|is|are|been|be|we|also) deposited|\bdeposition\b|\b(?:generated|produced|collected|acquired|obtained|sequenced|created|measured|reported) (?:in|for|by|during|from|as part of) (?:this|the (?:present|current)|our)\b|\bnew(?:ly)? (?:generated|sequenced|produced|acquired|created|collected)\b")      # 明说是自己的
OTHER = re.compile(r"(?i)previous(?:ly)? (?:\w+[ -]){0,2}(?:published|reported|deposited|described|publication|study|studies|work|paper)|earlier (?:study|work|publication)|public domain|sourced from|third.party|benchmark datasets|(?<!\bbe )(?<!be freely )(?<!be also )\b(?:downloaded|obtained|retrieved|collected|acquired) (?:from\b(?! (?:this|the (?:present|current)|our)\b)|using|via)|public(?:ly)? (?:dataset|available (?:\w+[ -]){0,3}data)|published (?:dataset|data)|re-?analy[sz]ed|(?-i:\b(?:[Dd]ata\w*|[Cc]ounts?|reads|atlas|[Rr]esults|measurements|[Ss]equences?|profiles|libraries|structures?|maps?) (?:of|from|by|in) [A-Z][\w'’-]+ (?:et al|and (?:[A-Z]|colleagues|co-?workers)|& [A-Z]))|(?-i:\bby [A-Z][\w'’-]+ (?:et al|and (?:colleagues|co-?workers)))")      # 明说是别人的，或者以前发表过的
SOURCE = re.compile(r"(?i)\n\s*(this (?:paper|study|work)|present (?:paper|study|work))\s*(?=\n)|\n\s*((?:\d{1,3}(?:\s*[,–-]\s*\d{1,3})*|[^\n]{0,60}\bet al\b[^\n]{0,20}|[^\n]{0,40}\(?(?:19|20)\d\d[a-z]?\)?))\s*(?=\n)")      # Cell 系列「关键资源表」里来源那一栏
ENTRY = re.compile(r"(?:^|[\n.])\s*\[?\d{1,3}[\].)]?\s+[A-Z][\w'’-]+,? (?:[A-Z]\.?[ -]?){1,3}[,.;]")      # 参考文献里一条的开头：「42. Chan M, Yuan H, …」
RUNNING = re.compile(r"(?:[A-Z][\w'’ -]{1,40}(?: et al\.)?\s+)?Page \d+\s+[^\n]{3,80}?Author manuscript; available in PMC \d{4} \w+ \d{1,2}\.(?:\s*Author Manuscript)*")      # 作者手稿每一页的页眉，会把一句话切成两半


def weight(name, size=None):
    """排下载顺序：表格、文档、代码先下，压缩包和图片其次，视频最后；同一类里小的先下。"""
    return (0 if LIGHT.search(name) else 2 if HEAVY.search(name) else 1, size or 0)


def tree(o):
    """BioStudies、ArrayExpress 的登记里，一层套一层，把文件都找出来：[(路径, 大小)]。"""
    L = [(o["path"], o["size"])] if isinstance(o, dict) and o.get("path") and "size" in o else []
    for v in o.values() if isinstance(o, dict) else o if isinstance(o, list) else ():
        L += tree(v)
    return L


STOP = re.compile(r"(?<=[a-z\d)\]])\.\s+(?=[A-Z])")


def says(a, b):
    """编号所在的那句话（a 是编号前面的，b 是后面的）：明说是自己的返回 1，明说是别人的返回 -1，没说返回 0。离编号近的说法算数。"""
    if re.match(r"\W{0,4}(?:(?:from|by|of|see)\s)?[A-Z][\w'’-]+ et al", b):
        return -1
    for t, k in ((a, -1), (b, 0)):
        L = sorted((m.start(), v) for rx, v in ((MADE, 1), (OTHER, -1)) for m in rx.finditer(t))
        if L:
            return L[k][1]
    return 0


def mine(text, i, firm=False):
    """正文是不是在说「我们把数据存在这个编号下」，而不是引用别人的数据。明说是自己的，一处就够；明说是别人的，就不是；都没明说，看上下文。firm：只认明说的。"""
    one = lambda s: re.sub(r"\s+", " ", RUNNING.sub(" ", s))
    theirs = like = False
    for m in re.finditer(r"(?<![A-Za-z0-9])" + re.escape(i) + r"(?!\d)", text, re.I):
        raw, on = text[max(0, m.start() - 6000):m.start()], one(text[m.end():m.end() + 400])[:250]
        back = one(raw[-1500:])
        if cited(text, m.start(), m.end()):             # 参考文献里的一条，看不出是谁的
            continue
        w = list(SOURCE.finditer(raw[-160:] + "\n")) if re.search(r"(?i)(?:^|\n)\s*deposited data\s*\n", raw) else []
        v = (1 if w[-1].group(1) else -1) if w else says(STOP.split(back[-600:])[-1], STOP.split(on)[0])
        if v > 0:
            return True
        theirs = theirs or v < 0
        like = like or bool(AVAIL.search(back[-900:]) or OWN.search(back[-350:] + " " + on[:160]))
    return like and not theirs and not firm


HAVE = r"available|releas|deposit|accessible|hosted|provided|published|open.?sourc|shared?\b|found (at|in|on)|located|uploaded|archived|stored|accessed (at|via|through)|following (link|url|website|address)"
CODE = re.compile(r"(?i)\b(codes?|implementations?|scripts?|software|packages?|tool(box|kit)?s?|pipelines?|models?|weights|checkpoints?|data|datasets?|notebooks?|demos?|projects?( page)?|repositor(y|ies)|materials?|supplement\w*|benchmark|library|program|resources?|web ?site|home ?page)\b(?:[^.;]{0,160}\b(?:" + HAVE + r")|\s*(?:is|are)?\s*(?:at|on|in|via|:)?\W{0,6}(?:https?\S*)?$)")
OURS = re.compile(r"(?i)\b(our|ours|we (have )?(release|provide|share|open|make|made|deposit|develop|implement|publish|wrote)\w*|this (paper|work|study|article|manuscript)|the (present|current) (study|work)|custom|in-house|reproduc\w+)\b|本文|本研究|我们")
USED = re.compile(r"(?i)\bet al\b|\b(we|was|were|is|are|been) (then |also |first )?(used|performed|applied|computed|processed|analy[sz]ed|aligned|conducted|carried out|trained|based|adapted|modified|borrowed|taken)\b|\busing\b|\b(based on|adapted from|modified from|borrowed from|provided by|developed by|implementation of)\b")


def spots(text, name):
    """这个名字、网址在文字里的哪些位置。断在换行上的，也认前半截。"""
    L = [m.start() for m in re.finditer(re.escape(name) + r"(?![A-Za-z_]|-\w|\.(?!git\b)[a-z])", text, re.I)]      # 不能是别的仓库名字的前半截：borzoi 和 borzoi-paper
    for k in range(len(name) - 1, 9, -1) if not L else ():
        L = [m.start() for m in re.finditer(re.escape(name[:k]) + r"(?=\s)", text, re.I)]
        if L:
            break
    last = name.rstrip("/").rsplit("/", 1)[-1]
    if not L and len(last) >= 6:                        # 网址藏在链接里，正文只写了仓库的名字
        L = [m.start() for m in re.finditer(r"(?<![\w-])" + re.escape(last) + r"(?![\w-])", text)]
    return L


def claim(text, name):
    """论文是怎么提到这个代码仓库、网盘的：2 = 写着是自己的；1 = 像是自己的，或者只有一个链接、没写字，要再核对；0 = 只是用到别人的。"""
    L = spots(text, name)
    best, theirs = int(not L), False
    for i in L:
        w = re.search(r"\n\s*([^\n]{0,60}\bet al\b[^\n]{0,8}|et al\b[^\n]{0,8}|al\.\s?\d{0,3}|\d{1,3})\s*\n\W*(https?://)?[\w.]*/?$", text[max(0, i - 200):i])
        if w and re.search(r"(?i)\n\s*software and algorithms?\s*\n", text[max(0, i - 9000):i]):      # 「关键资源表」的来源一栏写着「某某等人」
            theirs = True
            continue
        s = re.split(r"(?<=[a-z\d)\]])[.;]\s+(?=[A-Z])", text[max(0, i - 400):i])[-1]      # 只看同一句
        s = re.sub(r"(?i)\W*(https?://)?(www\.)?(github|gitlab|bitbucket|codeberg|huggingface|hf)?(\.(com|org|co))?/?$", "", s)
        s = re.sub(r"(?is)^.{0,80}?\bavailability( statements?| of (the )?(supporting |source )?(data|codes?|materials?|software)( and (data|codes?|materials?|software))*)?\W+", "", s)      # 小标题「Code availability」不算句子里的字
        s = re.sub(r"\s+", " ", re.sub(r"(?<=[a-z]{3})\d{1,3}\b", "", s))      # 粘在词后面的文献序号：All code68 is available
        if re.search(r"(?i)\bthis (paper|study|work|manuscript|article)\W*$", s):      # 「关键资源表」的来源一栏写着「This paper」
            return 2
        near, have = AVAIL.search(text[max(0, i - 900):i]), re.search("(?i)" + HAVE, s)
        if OTHER.search(s) or USED.search(s) and not (have and OURS.search(s)):
            theirs = theirs or bool(re.search(r"(?i)(downloaded|obtained|retrieved|taken|adapted|borrowed) from( the)?( [\w-]+){0,4}\W*$", s))
            continue
        if OURS.search(s) and (have or CODE.search(s)):
            return 2
        best = max(best, 2 if near and CODE.search(s) and have else int(bool(near or have or CODE.search(s))))
    return 0 if theirs else best


def ours(text, name):
    """论文里提到它的那句话，写着「我们的」「本研究」。"""
    return any(OURS.search(text[max(0, i - 260):i + 160]) for i in spots(text, name))


def handle(boss, name):
    """代码仓库的账号是不是用这个作者的名字起的：johli = Johannes Linder，angelamyu = Angela M. Yu，skoplik = S. Koplik。"""
    b, W = re.sub(r"[^a-z]", "", boss.lower()), [flat(x) for x in re.split(r"[\s.-]+", name) if flat(x)]
    if len(b) < 5 or len(W) < 2:
        return False
    head = lambda s, w: next((k for k in range(min(len(s), len(w)), 0, -1) if s[:k] == w[:k]), 0)      # 开头有几个字母一样
    for x, y in ((W[0], W[-1]), (W[-1], W[0])):
        for a in range(head(b, x), 0, -1):
            for mid in {"", "".join(w[0] for w in W[1:-1])}:
                k = b[a:]
                if k.startswith(mid) and len(k) - len(mid) >= 2 and y.startswith(k[len(mid):]) and (a >= 3 or len(k) - len(mid) >= 4 or a == len(x)):
                    return True
    return False


def vouch(net, p, r, deep=False):
    """这个仓库是不是这篇论文自己的：主人就是作者，或者说明文件里写着这篇论文（题目、DOI），或者写着两位以上作者的名字。返回凭什么认的，认不出返回空。
    deep：从附件、别的仓库的说明里翻出来的。同一个课题组别的工具太多，主人是谁不算数，要说明文件里写着才行。"""
    kind, _, name = r.partition(":")
    raw = {"github": "https://raw.githubusercontent.com/{}/HEAD/", "hf": "https://huggingface.co/{}/raw/main/", "bitbucket": "https://bitbucket.org/{}/raw/HEAD/", "codeberg": "https://codeberg.org/{}/raw/HEAD/"}.get(kind, "").format(name)
    fam = {w for a in p["authors"] for w in words(a)[-1:] if len(w) > 3}
    full = {flat(a) for a in p["authors"] if len(words(a)) > 1 and len(flat(a)) > 6}      # 只看姓会认错人（Wang、Zhang 太多），要连名带姓
    boss = name.split("/")[-2 if "/" in name else 0].lower()
    if not deep and (any(w in boss for w in fam) or any(handle(boss, a) for a in p["authors"])):
        return "仓库的主人是这篇论文的作者"
    if not deep and len(boss) > 4 and flat(boss) in flat(" ".join(p.get("units") or [])):      # calico
        return "仓库是作者单位的"
    for f in ("README.md", "README.rst", "README", "readme.md", "README.txt") if raw else ():
        t, why = net.text(raw + f, tries=2, days=7)
        if t:
            T = flat(p["title"])
            return "它的说明里也写着这篇论文" if p["doi"] and p["doi"] in t.lower() or len(T) >= 20 and T[:50] in flat(t) or sum(a in flat(t) for a in full) >= 2 else ""
        if "没有这个页面" not in why:
            break
    return ""


def cited(text, a, b):
    """这个编号（在 a 到 b 的位置）是不是写在参考文献的一条里。"""
    E = list(ENTRY.finditer(text, max(0, a - 700), a))
    return bool(E and not AVAIL.search(text, E[-1].end(), a) or re.match(r"(?i)\W{0,4}\(?((19|20)\d\d\b|accessed\b)", text[b:b + 40]))


def trial(text, i):
    """正文是不是在说「这项研究登记在这个编号下」。参考文献里的、说别人的都不算。"""
    for m in re.finditer(re.escape(i), text):
        back = text[max(0, m.start() - 200):m.start()]
        if re.search(r"(?i)regist(er|ra|ry)|trial (number|identifier)|clinicaltrials\.gov|PROSPERO|注册", back + text[m.start():m.end() + 80]) and not re.search(r"(?i)et al", back[-100:]) and not cited(text, m.start(), m.end()):
            return True
    return False


def related(p, names, blob="", title="", good=()):
    """这个数据集是不是这篇论文的：登记里写着论文的 DOI；或者题目里有论文的题目；或者作者有一半以上对得上；或者它存的就是已经认定是自己的那个代码仓库（good）。"""
    if any(g in f"{title} {blob}".lower() for g in good):
        return True
    fam = {w for a in p["authors"] for w in words(a)[-1:] + words(a)[:1]}
    fam = {w for w in fam if len(w) > 1}
    n, T = sum(bool(set(words(x)) & fam) or any(w in flat(x) for w in fam if len(w) > 4) or " " not in x.strip() and any(handle(x, a) for a in p["authors"]) for x in names), flat(p["title"])      # 有的写的是网名（TaniaHaghighi、johli）
    return bool(p["doi"] and p["doi"] in str(blob).lower() or len(T) >= 20 and T[:50] in flat(title) or n >= max(1, .5 * len(names or [1])))


def clean(s):
    """文件夹名：去掉不能用的字，最多 40 个字。"""
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", s or "").strip(" .")[:40].strip(" .")


def suite(box, a, L, src, page):
    """一套按编号存放的原始数据：轻的先下，合计到了上限就停，其余的合成一条链接。L：[(名字, 大小, 网址, 可以再写一个：对应论文哪张图)]。"""
    n, left, names = 0, [], {}
    for x in L:
        names[x[0].lower()] = names.get(x[0].lower(), 0) + 1
    huge = sum(x[1] or 0 for x in L) > READS and "Image" in src      # 显微镜原图：放不下整套的，零散下几张没有用，只要表格和说明
    for x in sorted(L, key=lambda x: weight(x[0], x[1])):
        f, z, u = x[:3]
        if (z or 0) > box.one or n + (z or 0) > READS or huge and not LIGHT.search(f):
            left.append(z or 0)
            continue
        n += z or 0
        sub = os.path.join(a, clean(unquote(u).split("/")[-2])) if names[f.lower()] > 1 else a      # 不同文件夹里的同名文件
        box.add("原始数据", f, u, src, z, sub, x[3] if len(x) > 3 else "")
    box.note("原始数据", f"{a}（{src} 页面）", sum(left) or None, page, f"另有 {len(left)} 个文件没下载：单个超过 {box.one // MB}MB，或者整套超过 {size_text(READS)}" if left else "数据页", src)


# ---------- 通用数据仓库 ----------
def card(net, d):
    """DataCite 上这个 DOI 的登记：题目、作者、类型、是哪篇论文的。不是数据集的 DOI 返回空。"""
    return (((net.json("https://api.datacite.org/dois/" + quote(d, safe="/"), days=30, tries=2, timeout=40) or {}).get("data") or {}).get("attributes")) or {}


def dataverse(box, net, host, d, k):
    """Dataverse：很多大学的数据仓库都是用它搭的，接口一样。"""
    v = ((net.json(f"https://{host}/api/datasets/:persistentId/", {"persistentId": "doi:" + d.upper()}, days=15, tries=2) or {}).get("data") or {}).get("latestVersion") or {}
    for x in v.get("files", []):
        f = x.get("dataFile") or {}
        if x.get("restricted"):
            box.note("原始数据", f.get("filename") or "文件", f.get("filesize"), f"https://{host}/file.xhtml?fileId={f.get('id')}", "要向数据的作者申请，只记链接", "Dataverse")
        elif f.get("id"):                               # 表格上传以后会被它转成 .tab：要原来的那份
            orig = f.get("originalFileName") or ""
            box.add("原始数据", orig or f["filename"], f"https://{host}/api/access/datafile/{f['id']}" + "?format=original" * bool(orig), "Dataverse", f.get("originalFileSize") if orig else f.get("filesize"), os.path.join(k, x["directoryLabel"]) if x.get("directoryLabel") else k, x.get("description") or "")
    return bool(v.get("files"))


def distribution(t):
    """网页里写给搜索引擎看的数据集说明（JSON-LD）：里面常常有每个文件的下载地址。[(名字, 网址)]"""
    out = []

    def dig(o):
        if isinstance(o, list):
            for x in o:
                dig(x)
        elif isinstance(o, dict):
            if "Dataset" in str(o.get("@type")):
                D = o.get("distribution") or []
                out.extend((plain(str(x.get("name") or "")), x["contentUrl"]) for x in (D if isinstance(D, list) else [D]) if isinstance(x, dict) and str(x.get("contentUrl") or "").startswith("http") and "text/html" not in str(x.get("encodingFormat")))
            for v in o.values():
                dig(v)
    for s in re.findall(r'(?is)<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', t):
        try:
            dig(json.loads(s))
        except (ValueError, RecursionError):
            pass
    return list(dict.fromkeys(out))


def pangaea(box, net, d, k, deep=True):
    """PANGAEA（地球和环境科学）：每个数据集是一张文字表；一组数据集的，挨个取。"""
    j = net.json(f"https://doi.pangaea.de/{d.upper()}", {"format": "metadata_jsonld"}, days=30, tries=2) or {}
    n = 0
    for x in j.get("distribution") or []:
        if isinstance(x, dict) and "html" not in str(x.get("encodingFormat")) and x.get("contentUrl"):
            n += 1
            box.add("原始数据", d.split("/")[-1] + (".zip" if "zip" in str(x.get("encodingFormat")) else ".tab"), x["contentUrl"], "PANGAEA", None, k, plain(str(j.get("name") or "")))
    H = j.get("hasPart") or []
    for x in (H if isinstance(H, list) else [H])[:40] if deep else ():
        m = re.search(r"10\.1594/pangaea\.\d+", str(x.get("@id") if isinstance(x, dict) else x), re.I)
        n += pangaea(box, net, m.group(0).lower(), k, False) if m else 0
    return n


def landing(box, net, d, k):
    """别的数据仓库：打开 DOI 指向的网页，按几种通用的写法找文件。找不到就只给链接。"""
    t, u = net.text("https://doi.org/" + d, tries=2)
    if not t:
        return box.note("原始数据", d, None, "https://doi.org/" + d, ("要过人机验证" if "人机" in u else u) + "，只记链接", "数据仓库")
    h, n = urlparse(u), len(box.rows)
    m = re.search(r"/records?/([\w-]+)/?$", h.path)
    if "persistentId=" in u:
        dataverse(box, net, h.netloc, d, k)
    elif m:                                             # 和 Zenodo 同一套软件搭的（Materials Cloud、CaltechDATA……）
        for x in (net.json(f"https://{h.netloc}/api/records/{m.group(1)}/files", days=15, tries=2) or {}).get("entries") or []:
            if (x.get("links") or {}).get("content"):
                box.add("原始数据", x["key"], x["links"]["content"], h.netloc, x.get("size"), k)
    if len(box.rows) == n:
        for name, x in distribution(t)[:60]:
            box.add("原始数据", name if DATA.search(name) else "", x, h.netloc, None, k)
    if len(box.rows) == n:
        L = dict.fromkeys(urljoin(u, plain(x).replace(" ", "%20")) for x in re.findall(r'(?i)<a\s[^>]*?href=["\']([^"\'#]+)', t))
        for x in [x for x in L if DATA.search(urlparse(x).path) and urlparse(x).netloc.split(".")[-2:] == h.netloc.split(".")[-2:] and not re.search(r"(?i)guide|polic|terms|manual|licen[cs]e|help|template|strategy|brochure|flyer|leaflet|privacy|cookie|\bfaq|annual", x)][:40]:
            box.add("原始数据", "", x, h.netloc, None, k)
    if len(box.rows) == n:
        box.note("原始数据", d, None, u if len(u) < 300 else "https://doi.org/" + d, "网页上没有写文件的下载地址（可能要登录），只记链接", h.netloc)


def osf(box, net, i, k, check):
    """OSF：一个项目下面可以再分子项目，每层都有自己的文件。"""
    g = (net.json(f"https://api.osf.io/v2/guids/{i}/", days=15, tries=2) or {}).get("data") or {}
    kind, a = g.get("type"), g.get("attributes") or {}
    if kind == "files":
        return box.add("原始数据", a.get("name") or i, (g.get("links") or {}).get("download") or f"https://osf.io/download/{i}/", "OSF", a.get("size"), k)
    if kind not in ("nodes", "registrations", None):
        return
    base = f"https://api.osf.io/v2/{kind or 'nodes'}/"
    if check:
        C = (net.json(f"{base}{i}/contributors/", {"page[size]": 100}, days=15, tries=2) or {}).get("data") or []
        if not check([((((c.get("embeds") or {}).get("users") or {}).get("data") or {}).get("attributes") or {}).get("full_name", "") for c in C], a.get("description"), a.get("title") or ""):
            return box.pass_()
    kids = [(x["id"], (x.get("attributes") or {}).get("title") or x["id"]) for x in (net.json(f"{base}{i}/children/", {"page[size]": 50}, days=15, tries=2) or {}).get("data") or []][:15]
    for j, name in [(i, "")] + kids:
        todo = [(f"{base if j == i else 'https://api.osf.io/v2/nodes/'}{j}/files/osfstorage/", os.path.join(k, clean(name)) if name else k)]
        for _ in range(25):
            if not todo:
                break
            u, sub = todo.pop(0)
            r = net.json(u, {"page[size]": 100}, days=15) or {}
            for x in r.get("data", []):
                a = x["attributes"]
                if a["kind"] == "file":
                    box.add("原始数据", a["name"], x["links"]["download"], "OSF", a.get("size"), sub)
                else:
                    todo.append((x["relationships"]["files"]["links"]["related"]["href"], os.path.join(sub, clean(a["name"]))))


def hugging(box, net, r, k, check):
    """Hugging Face：数据集逐个文件下；模型的权重动不动几十 GB，只给链接。"""
    page = "https://huggingface.co/" + r
    if not r.startswith("datasets/"):
        return box.note("原始数据", r + "（模型）", None, page, "模型权重很大，只记链接", "Hugging Face")
    L = net.json(f"https://huggingface.co/api/{r}/tree/main", {"recursive": "true"}, days=15, tries=2)
    if not L:
        return box.note("原始数据", r, None, page, "没查到文件（可能要登录、要申请），只记链接", "Hugging Face")
    suite(box, k, [(x["path"].rsplit("/", 1)[-1], (x.get("lfs") or {}).get("size") or x.get("size"), f"{page}/resolve/main/{quote(x['path'])}") for x in L if x.get("type") == "file" and not x["path"].endswith(".gitattributes")], "Hugging Face", page)


def repo(box, net, r, strict):
    """一个数据仓库、代码仓库的条目 → 逐个文件下载。strict：要先核对这个条目和论文有关；对不上的不收，只记一笔。"""
    p = box.p
    check = (lambda names, blob="", title="": related(p, names, blob, title, box.good)) if strict else None
    ok = lambda names, blob="", title="": not check or check(names, blob, title) or box.pass_()
    k = re.sub(r"[^\w.-]+", "_", r.split("/", 1)[-1] if r.startswith("10.") else r.replace(":", "_"))[:60]
    z = re.match(r"(?:10\.5281/zenodo\.|zenodo:)(\d+)", r)
    f = re.match(r"10\.6084/m9\.figshare\.(c\.)?(\d+)|10\.25452/figshare\.plus\.(\d+)", r)
    kind, _, name = r.partition(":")
    if z:
        j = net.json("https://zenodo.org/api/records/" + z[1], days=15)
        M = (j or {}).get("metadata") or {}
        if j and ok([c.get("name", "") for c in M.get("creators", [])], M, j.get("title") or M.get("title") or ""):
            if not box.once(f"zenodo#{j.get('conceptrecid') or z[1]}"):      # 同一份东西有一个总编号，每个版本又各有一个编号：只取一次
                return box.once(r)
            box.about(plain(j.get("title") or M.get("title")), M.get("version") or "")
            for x in j.get("files", []):
                box.add("原始数据", x["key"], x["links"]["self"], "Zenodo", x.get("size"), k)
            for x in M.get("related_identifiers") or []:
                m = re.search(r"(?:github|gitlab)\.com/([\w-]+/[\w.-]+)", str(x.get("identifier")))
                if m and any(y["state"] == "已下载" and y.get("item") == box.now.get("item") for y in box.rows):
                    box.git[m[1].lower()] = f"Zenodo {z[1]}"
            if not j.get("files"):
                box.note("原始数据", r, None, f"https://zenodo.org/records/{z[1]}", "作者没有公开文件，要申请，只记链接", "Zenodo")
    elif f:
        A = [{"id": f[2] or f[3]}] if not f[1] else (net.json(f"https://api.figshare.com/v2/collections/{f[2]}/articles", {"page_size": 100}, days=15) or [])[:100]
        for a in A:
            j = net.json(f"https://api.figshare.com/v2/articles/{a['id']}", days=15)
            if j and ok([c.get("full_name", "") for c in j.get("authors", [])], [j.get("references"), j.get("resource_doi"), j.get("description")], j.get("title", "")):
                box.about(plain(j.get("title")), f"第 {j['version']} 版" if j.get("version") else "")
                for x in j.get("files", []):
                    box.add("原始数据", x["name"], x["download_url"], "Figshare", x.get("size"), k)
    elif r.startswith("10.5061/dryad"):
        j = net.json("https://datadryad.org/api/v2/datasets/" + quote("doi:" + r, safe=""), days=15)
        v = (((j or {}).get("_links") or {}).get("stash:version") or {}).get("href")
        if v and ok([c.get("lastName", "") for c in j.get("authors", [])], j.get("relatedWorks"), j.get("title", "")):
            box.about(plain(j.get("title")), "")        # 文件清单谁都能查，文件本身现在只让人在浏览器里点（脚本去下要过验证）
            L = ((net.json("https://datadryad.org" + v + "/files", {"per_page": 100}, days=15) or {}).get("_embedded") or {}).get("stash:files", [])
            box.note("原始数据", f"{len(L)} 个文件（{clues.listing([x['path'] for x in L], 6)}）" if L else r, sum(x.get("size") or 0 for x in L), "https://datadryad.org/dataset/doi:" + r, "Dryad 只让人在浏览器里点开下载，只记链接", "Dryad")
    elif r.startswith("10.17632/"):
        i, _, v = r[9:].partition(".")
        u = f"https://data.mendeley.com/public-api/datasets/{i}"
        box.about(plain((net.json(u, days=15) or {}).get("name")), f"第 {v or 1} 版")
        for d in [dict(id="root", name="")] + (net.json(f"{u}/folders/{v or 1}", days=15) or [])[:40]:
            for x in net.json(u + "/files", {"folder_id": d["id"], "version": v or 1}, days=15) or []:
                c = x.get("content_details") or {}
                if c.get("download_url"):
                    box.add("原始数据", x.get("filename", "文件"), c["download_url"], "Mendeley Data", c.get("size") or x.get("size"), os.path.join(k, clean(d["name"])) if d["name"] else k)
    elif r.startswith("10.7910/dvn"):
        if not dataverse(box, net, "dataverse.harvard.edu", r, k):
            box.note("原始数据", r, None, "https://doi.org/" + r, "哈佛 Dataverse 没有回应脚本的查询，只记链接", "Dataverse")
    elif r.startswith("10.1594/pangaea"):
        if not pangaea(box, net, r, k):
            box.note("原始数据", r, None, "https://doi.org/" + r, "没查到文件（可能要登录），只记链接", "PANGAEA")
    elif r.startswith("10.57967/hf/"):                  # Hugging Face 也发 DOI：指的就是那个数据集、模型
        a = card(net, r)
        m = re.search(r"huggingface\.co/((?:datasets/|spaces/)?[\w.-]+/[\w.-]+)", str(a.get("url")))
        if m and ok([c.get("name", "") for c in a.get("creators") or []], a.get("url"), ""):
            if not box.once("hf:" + m[1].lower()):
                return box.once(r)
            hugging(box, net, m[1], re.sub(r"[^\w.-]+", "_", "hf_" + m[1])[:60], None)
    elif r.startswith("10.15468/dl."):                  # GBIF（物种分布）：作者自己筛出来的那一份
        j = net.json("https://api.gbif.org/v1/occurrence/download/" + r, days=30, tries=2) or {}
        if j.get("downloadLink"):
            box.about(f"GBIF 物种分布记录 {j.get('totalRecords') or ''} 条", str(j.get("created") or "")[:10] + " 导出")
            box.add("原始数据", r.rsplit(".", 1)[-1] + ".zip", j["downloadLink"], "GBIF", j.get("size"), k)
    elif r.startswith(("osf:", "10.17605/osf.io/")):
        osf(box, net, r.rsplit("/", 1)[-1].replace("osf:", ""), k, check)
    elif r.startswith("10."):
        a = card(net, r) if strict else {}
        kind = str((a.get("types") or {}).get("resourceTypeGeneral"))
        if not strict or a and not re.search(r"(?i)text|article|preprint|report|thesis|dissertation|book|paper|review|event", kind) and ok([c.get("name", "") for c in a.get("creators") or []], a.get("relatedIdentifiers"), " ".join(str(x.get("title")) for x in a.get("titles") or [])):
            box.about(plain(next((x.get("title") for x in a.get("titles") or [] if x.get("title")), "")))
            landing(box, net, r, k)
    elif kind == "github":
        github(box, net, name)
    elif kind == "gitlab":
        h, _, path = name.partition("/")
        if path.lower() in box.git:
            return box.note("原始数据", name, None, "https://" + name, f"和 {box.git[path.lower()]} 里存的是同一份代码，{ONCE}", "GitLab 代码")
        j = net.json(f"https://{h}/api/v4/projects/{quote(path, safe='')}", days=15, tries=2)
        if j and j.get("id"):
            box.about(j.get("name_with_namespace") or path, "现在的最新版")
            box.add("原始数据", path.replace("/", "_") + ".zip", f"https://{h}/api/v4/projects/{j['id']}/repository/archive.zip", "GitLab 代码")
        else:
            box.note("原始数据", name, None, "https://" + name, "没有公开，或者已经不在了，只记链接", "GitLab")
    elif kind == "bitbucket":
        box.add("原始数据", name.replace("/", "_") + ".zip", f"https://bitbucket.org/{name}/get/HEAD.zip", "Bitbucket 代码")
    elif kind == "codeberg":
        j = net.json("https://codeberg.org/api/v1/repos/" + name, days=15, tries=2) or {}
        box.add("原始数据", name.replace("/", "_") + ".zip", f"https://codeberg.org/{name}/archive/{quote(j.get('default_branch') or 'main', safe='')}.zip", "Codeberg 代码")
    elif kind == "hf":
        hugging(box, net, name, k, check)
    elif kind == "link":
        u = "https://" + name
        s = box.text[max(0, box.text.find(name[:40])):][:400]
        c = re.search(r"(?i)(?:提取码|密码|password|passcode|extraction code|access code)\W{0,4}([A-Za-z0-9]{4,12})\b", s)
        box.note("原始数据", name[:80], None, u, ("网盘或者要登录的网站，只记链接" if not DATA.search(urlparse(u).path) else "没下载") + (f"；提取码 {c.group(1)}" if c else ""), urlparse(u).netloc)
    else:
        box.note("原始数据", r, None, "https://doi.org/" + r, "这个仓库没有公开的下载接口，只记链接", "数据仓库")


def github(box, net, name):
    """GitHub 仓库：论文写明了版本的，下那个版本；没写的，下发表时的版本（发表前后最近的发布版，或者那时候最后一次提交）；都查不到才下现在的最新版。"""
    if name.lower() in box.git:
        return box.note("原始数据", name, None, "https://github.com/" + name, f"和 {box.git[name.lower()]} 里存的是同一份代码，{ONCE}", "GitHub 代码")
    text, when, page = box.text, str(box.p.get("day") or box.p.get("date") or ""), "https://github.com/" + name
    L = [m.start() for m in re.finditer(re.escape(name), text, re.I)]
    near = " ".join(text[max(0, i - 160):i + len(name) + 240] for i in L)
    m = re.search(re.escape(name) + r"(?:\.git)?/(?:commit|tree|blob|releases/tag|archive(?:/refs/tags)?)/([\w./-]*\w)", text, re.I)
    ref, why, tags = "", "", []
    if m and not re.match(r"(?i)(main|master)\b", m.group(1)):
        ref = m.group(1).split("/")[0] if re.search(r"(?i)/(tree|blob)/", m.group(0)) else re.sub(r"\.(zip|tar\.gz)$", "", m.group(1))
        why = "论文里写明的版本"
    m = re.search(r"(?i)\b(?:commit|hash|sha|revision)\W{0,14}([0-9a-f]{7,40})\b", near)
    if not ref and m and re.search(r"\d", m.group(1)):
        ref, why = m.group(1), "论文里写明的版本"
    if not ref:
        t = net.text(page + "/releases.atom", tries=2, days=7)[0]
        tags = [(unquote(g), d[:10]) for d, g in re.findall(r"(?s)<entry>.*?<updated>([^<]+)</updated>.*?/releases/tag/([^\"]+)\"", t)]
        v = [x.lower() for x in re.findall(r"(?i)\b(?:version|release|tag|v)\W{0,3}(\d+(?:\.\d+){1,3}[\w-]*)", near)]
        hit = next((g for g, _ in tags if re.sub(r"^\D+", "", g).lower() in v), "")
        ref, why = (hit, "论文里写明的版本") if hit else ("", "")
    if not ref and re.fullmatch(r"\d{4}-\d\d(-\d\d)?", when):
        y, mo = int(when[:4]), int(when[5:7]) + 2       # 发表后一两个月内发布的，多半也是配合这篇论文的
        end = f"{y + (mo > 12):04d}-{(mo - 1) % 12 + 1:02d}-01"
        old = [g for g, d in tags if d < end]
        if old:
            ref, why = old[0], "按发表时间推测的版本"
        else:
            t = net.text(f"{page}/commits.atom", {"until": end}, tries=2, days=7)[0]
            c = re.search(r"Commit/([0-9a-f]{40})", t)
            if c:
                ref, why = c.group(1), "按发表时间推测的版本"
    shown = ref[:10] if re.fullmatch(r"[0-9a-f]{40}", ref) else ref
    base = name.replace("/", "_") + ("@" + re.sub(r"[^\w.-]+", "_", shown)[:30] if ref else "")
    box.about("", f"{shown}（{why}；现在的最新版在 {page}）" if ref else "现在的最新版")
    row = box.add("原始数据", base + ".zip", f"https://codeload.github.com/{name}/zip/{quote(ref or 'HEAD', safe='/')}", "GitHub 代码")
    if ref and row and "没有这个页面" in row["state"]:      # 论文写的版本已经不在了：下现在的
        box.rows.remove(row)
        box.about("", f"现在的最新版（论文发表时的 {shown} 已经不在了）")
        row = box.add("原始数据", name.replace("/", "_") + ".zip", f"https://codeload.github.com/{name}/zip/HEAD", "GitHub 代码")
        ref = ""
    if row and "没有这个页面" in row["state"]:
        row.update(name=name, url=page, state="仓库没有公开，或者已经删掉了")
    if row and row["state"] == "已下载":                 # Git LFS：压缩包里只有占位的小文件，真正的大文件另外取
        n, B = 0, clues.lfs(box.at(row))
        for f, z in B:
            if z <= box.one and n + z <= READS:
                n += z
                box.add("原始数据", f.rsplit("/", 1)[-1], f"https://media.githubusercontent.com/media/{name}/{quote(ref or 'HEAD', safe='/')}/{quote(f)}", "GitHub 大文件（LFS）", z, base + "_LFS", f)
        big = [f for f, z in B if z > box.one]
        if big:
            box.note("原始数据", f"{name} 的大文件（{clues.listing(big, 5)}）", None, page, f"超过 {box.one // MB}MB，没下载", "GitHub 大文件（LFS）")


# ---------- 专业数据库 ----------
def structures(box, net, p, found, text):
    """PDB 结构、EMDB 图谱、EMPIAR 原始照片：只收「主要引用」就是这篇论文的条目。"""
    d, T = p["doi"], flat(p["title"])
    if not (found.get("PDB") or found.get("EMDB") or not text):
        return
    q = {"query": {"type": "terminal", "service": "text", "parameters": {"attribute": "rcsb_primary_citation.pdbx_database_id_DOI", "operator": "exact_match", "value": d.upper()}}, "return_type": "entry", "request_options": {"paginate": {"start": 0, "rows": 100}}}
    E = []
    for v in dict.fromkeys((d, d.upper())) if d else ():
        q["query"]["parameters"]["value"] = v
        r = net.json("https://search.rcsb.org/rcsbsearch/v2/query", data=q, days=15)
        E += [x["identifier"] for x in (r or {}).get("result_set", []) if x["identifier"] not in E]
    maps = set()
    for x in [i for i in found.get("PDB", []) if i not in E][:30]:
        r = net.json("https://data.rcsb.org/rest/v1/core/entry/" + x, days=30)
        c = (r or {}).get("rcsb_primary_citation") or {}
        if r and ((c.get("pdbx_database_id_DOI") or "").lower() == d or flat(c.get("title"))[:60] == T[:60]):
            E.append(x)
    for x in E:
        r = net.json("https://data.rcsb.org/rest/v1/core/entry/" + x, days=30) or {}
        maps |= {m.split("-")[-1] for m in (r.get("rcsb_entry_container_identifiers") or {}).get("emdb_ids") or []}
        box.of("PDB " + x, "PDB 登记的主要引用就是这篇论文", plain((r.get("struct") or {}).get("title")))
        box.add("原始数据", x + ".cif", f"https://files.rcsb.org/download/{x}.cif", "PDB")
        if "X-RAY" in str(r.get("exptl", "")).upper():  # 晶体结构的衍射数据
            box.add("原始数据", x + "-sf.cif", f"https://files.rcsb.org/download/{x}-sf.cif", "PDB 衍射数据")
    for m in found.get("EMDB", []):
        if m not in maps:
            r = net.json("https://www.ebi.ac.uk/emdb/api/entry/EMD-" + m, days=30)
            c = str((((r or {}).get("crossreferences") or {}).get("citation_list") or {}).get("primary_citation") or "")
            if d and d in c.lower() or T and T[:60] in flat(c):
                maps.add(m)
    for m in sorted(maps):
        box.of("EMD-" + m, "EMDB 登记的主要引用就是这篇论文")
        box.add("原始数据", f"emd_{m}.map.gz", f"https://files.wwpdb.org/pub/emdb/structures/EMD-{m}/map/emd_{m}.map.gz", "EMDB")
    for m in found.get("EMPIAR", []):
        r = net.json(f"https://www.ebi.ac.uk/empiar/api/entry/EMPIAR-{m}", days=30) or {}
        e = next(iter(r.values()), {}) if r else {}
        box.of("EMPIAR-" + m, "正文里写着")
        box.note("原始数据", f"EMPIAR-{m}（电镜原始照片，{e.get('dataset_size') or '大小没查到'}）", None, f"https://www.ebi.ac.uk/empiar/EMPIAR-{m}/", "整套远超上限，只记链接", "EMPIAR")


def biostudies(net, a):
    """BioStudies 收的一套数据（ArrayExpress、BioImage Archive、从 GEO 搬过来的老数据）的全部文件：[(名字, 大小, 网址, 对应论文哪张图)]。"""
    m = re.fullmatch(r"(S-[A-Z]+|E-[A-Z]+-)(\d+)", a)
    j = net.json("https://www.ebi.ac.uk/biostudies/api/v1/studies/" + a, days=15) if m else None
    L = [(f, z, "") for f, z in tree(j or {})]

    def more(o):
        """文件多的，清单单独放在一个文件里；里面常常写着每个文件对应论文的哪张图。"""
        for v in o.values() if isinstance(o, dict) else o if isinstance(o, list) else ():
            more(v)
        if isinstance(o, dict) and str(o.get("name")).replace(" ", "").lower() == "filelist" and str(o.get("value")).endswith(".json"):
            for x in net.json(f"https://www.ebi.ac.uk/biostudies/files/{a}/{quote(o['value'])}", days=15) or []:
                if x.get("path"):
                    fig = [str(y.get("value")) for y in x.get("attributes") or [] if re.search(r"(?i)figure|panel", str(y.get("name")))]
                    L.append((x["path"], x.get("size"), min((s for s in fig if re.search(r"(?i)fig|table|movie|video", s)), key=len, default="")))
    more(j or {})
    http = (net.json(f"https://www.ebi.ac.uk/biostudies/api/v1/studies/{a}/info", days=30) or {}).get("httpLink") if L else ""      # 文件放在哪个目录，它自己会说（新旧两处）
    base = (http or f"https://ftp.ebi.ac.uk/pub/databases/biostudies/{m[1]}/{m[2][-3:].zfill(3)}/{a}") + "/Files/" if L else ""
    return [(f.rsplit("/", 1)[-1], z, base + quote(f), g) for f, z, g in L]


# 只能给链接的：{数据库: (网址开头, 为什么)}
PAGES = {"MassIVE": ("https://massive.ucsd.edu/ProteoSAFe/dataset.jsp?accession=", "质谱原始文件在它自己的 FTP 上"), "iProX": ("https://www.iprox.cn/page/project.html?id=", "要在网页上取"), "jPOST": ("https://repository.jpostdb.org/entry/", "要在网页上取"),
         "GSA": ("https://ngdc.cncb.ac.cn/search/all?q=", "要在网页上取"), "CNGB": ("https://db.cngb.org/search/project/", "要在网页上取"), "CCDC": ("https://www.ccdc.cam.ac.uk/structures/Search?Ccdcid=", "要在网页上填邮箱才能取"), "HEPData": ("https://www.hepdata.net/record/", "要过人机验证"),
         "Synapse": ("https://www.synapse.org/Synapse:", "要登录"), "dbGaP": ("https://www.ncbi.nlm.nih.gov/projects/gap/cgi-bin/study.cgi?study_id=", "涉及个人隐私，要向数据库申请审批"), "EGA": ("https://ega-archive.org/search/", "涉及个人隐私，要向数据库申请审批"),
         "GSA-Human": ("https://ngdc.cncb.ac.cn/gsa-human/browse/", "涉及个人隐私，要向数据库申请审批"), "JGA": ("https://ddbj.nig.ac.jp/search/en?query=", "涉及个人隐私，要向数据库申请审批"), "临床试验登记": ("https://trialsearch.who.int/?TrialID=", "登记页面")}


def archives(box, net, found, text, sure=(), where="正文"):
    """按编号存放的专业数据库。sure：{数据库: 编号}，数据库自己登记了是这篇论文的。where：编号写在哪里。"""
    def own(k, n):
        """写着是自己存的编号，最多 n 个；引用别人的只记一笔。"""
        L, reg = found.get(k, []), set(dict(sure).get(k, []))
        A = [x for x in L if x in reg or k == "CCDC" or (len(L) <= 4 and trial(text, x) if k == "临床试验登记" else mine(text, x.split("-")[0] if k == "GenBank" else x))]
        box.others += [f"{k} {x}" for x in L if x not in A]
        for x in A[:n]:
            if box.once(f"{k} {x}".lower()):
                box.of(f"{k} {x}", "数据库登记了它是这篇论文的数据" if x in reg else f"{where}里写着是这篇论文" + ("的登记号" if k == "临床试验登记" else "存的"))
                yield x
    for g in own("GEO", 6):
        base, n = f"https://ftp.ncbi.nlm.nih.gov/geo/series/{g[:-3]}nnn/{g}/", 0
        for s in ("matrix/", "suppl/"):
            t, _ = net.text(base + s)
            for h in re.findall(r'href="([^"?/][^"/]*)"', t):
                if g in h or h.endswith((".gz", ".tar", ".txt")):
                    n += 1
                    box.add("原始数据", h, base + s + h, "GEO", None, g)
        page = "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=" + g
        L = biostudies(net, "E-GEOD-" + g[3:]) if not n else []      # 连不上 GEO：欧洲的镜像里有 2017 年以前的
        if L:
            suite(box, g, L, "GEO（欧洲镜像 ArrayExpress）", page)
        else:
            box.note("原始数据", g + "（GEO 页面）", None, page, "测序原始读段从这一页进 SRA" if n else "没连上 GEO，只记链接", "GEO")
    for a in own("ENA", 4):
        r = net.request("https://www.ebi.ac.uk/ena/portal/api/filereport", params={"accession": a, "result": "read_run", "fields": "run_accession,fastq_ftp,fastq_bytes", "limit": 2000})
        L = [(u, int(b)) for l in (r.text.splitlines()[1:] if r is not None and r.ok else []) for c in [l.split("\t")] if len(c) >= 3 and c[-1] and c[-2] for u, b in (zip(c[-2].split(";"), c[-1].split(";")) if "ftp" in c[-2] else zip(c[-1].split(";"), c[-2].split(";"))) if b.isdigit()]
        if L and not box.once(L[0][0]):                 # 同一个项目有两个编号（PRJEB74490 和 ERP159178）：只取一次
            continue
        big, n = [x for x in L if x[1] > box.one], sum(b for _, b in L)
        box.note("原始数据", f"{a}（测序原始读段 {len(L)} 个文件，共 {size_text(n)}）" if L else a, n or None, "https://www.ebi.ac.uk/ena/browser/view/" + a, f"整套超过 {size_text(READS)}，只记链接" if n > READS else f"{len(big)} 个超过上限，只记链接" if big else "数据页" if L else "只记链接", "ENA/SRA")
        for u, b in L if n <= READS else ():            # 原始读段要整套才有用：整套放得下才下
            if b <= box.one:
                box.add("原始数据", u.rsplit("/", 1)[-1], "https://" + u, "ENA", b, a)
    for a in own("GenBank", 30):                        # 一条条序列；整套拼接（JAACJA000000000）给的是压缩包
        row = box.add("原始数据", a + ".fasta" + ".gz" * bool(re.fullmatch(r"[A-Z]{4,6}\d\d0+", a)), "https://www.ebi.ac.uk/ena/browser/api/fasta/" + a, "GenBank/ENA 序列", None, "GenBank")
        if row and "没有这个页面" in row["state"]:       # 还没公开，或者那串字母数字不是序列编号
            row.update(name=a, url="https://www.ncbi.nlm.nih.gov/nuccore/" + a, state="没查到这条序列（可能还没公开），只记链接")
    for k, src in (("ArrayExpress", "https://www.ebi.ac.uk/biostudies/arrayexpress/studies/"), ("BioImage Archive", "https://www.ebi.ac.uk/biostudies/studies/")):
        for a in own(k, 4):
            suite(box, a, biostudies(net, a), k, src + a)
    for a in own("PRIDE", 3):
        L = net.json(f"https://www.ebi.ac.uk/pride/ws/archive/v3/projects/{a}/files", {"pageSize": 1000}, days=15) or []
        L = [(x["fileName"], x.get("fileSizeBytes"), "https://" + u[6:]) for x in (L if isinstance(L, list) else []) for u in [next((y["value"] for y in x.get("publicFileLocations", []) if str(y.get("value", "")).startswith("ftp://")), "")] if u]
        suite(box, a, L, "PRIDE", "https://www.ebi.ac.uk/pride/archive/projects/" + a)
    for a in own("MetaboLights", 3):                    # 样品表、检测表、代谢物结果表；原始谱图在同一个网页上
        base = f"https://ftp.ebi.ac.uk/pub/databases/metabolights/studies/public/{a}/"
        t = net.text(base)[0]
        for h in re.findall(r'href="([asim]_[^"/?]+\.(?:txt|tsv))"', t):
            box.add("原始数据", unquote(h), base + h, "MetaboLights", None, a)
        box.note("原始数据", a + "（MetaboLights 页面）", None, "https://www.ebi.ac.uk/metabolights/" + a, "原始谱图从这一页取" if t else "没连上，只记链接", "MetaboLights")
    for a in own("Metabolomics Workbench", 3):
        box.add("原始数据", a + "_mwtab.txt", f"https://www.metabolomicsworkbench.org/rest/study/study_id/{a}/mwtab/txt", "Metabolomics Workbench", None, a)
        box.note("原始数据", a + "（Metabolomics Workbench 页面）", None, "https://www.metabolomicsworkbench.org/data/DRCCMetadata.php?Mode=Study&StudyID=" + a, "原始谱图从这一页取", "Metabolomics Workbench")
    for a in own("BMRB", 5):
        box.add("原始数据", f"bmr{a}_3.str", f"https://bmrb.io/ftp/pub/bmrb/entry_directories/bmr{a}/bmr{a}_3.str", "BMRB（核磁数据）", None, a)
    for a in own("SASBDB", 6):
        j = net.json(f"https://www.sasbdb.org/rest-api/entry/summary/{a}/", days=30, tries=2) or {}
        for u in dict.fromkeys(str(j.get(x) or "") for x in ("intensities_data", "pddf_data")):
            if u.startswith("http"):
                box.add("原始数据", u.rsplit("/", 1)[-1], u, "SASBDB（小角散射）", None, a)
    for a in own("COD", 6):
        box.add("原始数据", a + ".cif", f"https://www.crystallography.net/cod/{a}.cif", "COD（晶体结构）", None, a)
    for a in own("OpenNeuro", 2):
        r = net.request("https://s3.amazonaws.com/openneuro.org/", params={"list-type": 2, "prefix": a + "/", "max-keys": 1000})
        L = [(f.rsplit("/", 1)[-1], int(z), "https://s3.amazonaws.com/openneuro.org/" + quote(f)) for f, z in re.findall(r"<Key>([^<]+)</Key>.*?<Size>(\d+)</Size>", r.text if r is not None and r.ok else "") if "/.datalad" not in f and not f.endswith("/.gitattributes") and "/derivatives/" not in f]
        suite(box, a, [x for x in L if LIGHT.search(x[0]) or not x[0].count(".")], "OpenNeuro（说明和行为数据；影像从网页取）", "https://openneuro.org/datasets/" + a)
    for a in own("DANDI", 2):
        L = (net.json(f"https://api.dandiarchive.org/api/dandisets/{a}/versions/draft/assets/", {"page_size": 200}, days=15, tries=2) or {}).get("results") or []
        suite(box, "DANDI_" + a, [(x["path"].rsplit("/", 1)[-1], x.get("size"), f"https://api.dandiarchive.org/api/assets/{x['asset_id']}/download/") for x in L], "DANDI", "https://dandiarchive.org/dandiset/" + a)
    for a in own("NeuroVault", 2):
        L = (net.json(f"https://neurovault.org/api/collections/{a}/images/", {"format": "json", "limit": 200}, days=15, tries=2) or {}).get("results") or []
        suite(box, "NeuroVault_" + a, [(x["file"].rsplit("/", 1)[-1], x.get("file_size"), x["file"].replace("http://", "https://")) for x in L if x.get("file")], "NeuroVault", "https://neurovault.org/collections/" + a)
    for a in own("PhysioNet", 2):
        t = net.text("https://physionet.org/content/" + a + "/")[0]
        z = re.search(r'href="(/content/[^"]*get-zip[^"]*|[^"]+\.zip)"', t)
        if z:
            box.add("原始数据", a.replace("/", "_") + ".zip", urljoin("https://physionet.org/", z.group(1)), "PhysioNet")
        else:
            box.note("原始数据", a, None, "https://physionet.org/content/" + a + "/", "要登录、要申请，只记链接", "PhysioNet")
    for k, (u, why) in PAGES.items():
        for a in own(k, 8):
            box.note("原始数据", f"{k} {a}", None, ("https://clinicaltrials.gov/study/" if a.startswith("NCT") else u) + a, why + "，只记链接" * (why != "登记页面"), k)
