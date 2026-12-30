# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""把一篇论文的附件、数据、代码找齐：期刊附件 → 正文写的数据库编号和仓库 → 反查指向这篇论文的数据集 → 附件里写的线索 → 对账，看还缺哪些。
单个文件低于 100MB 的都下载，一篇合计不设上限；超过的只记名字、大小、链接。表格、文档、代码这些轻的先下，视频和压缩包排后面。
期刊附件按顺序找：PMC 云端 → BioStudies（PMC 里不开放获取的论文，附件也在）→ 出版社网页 → 出版社放附件的服务器（网页打不开时）→ Figshare（好几家出版社把附件存在那里）。
只收能确认属于这篇论文的数据。附件只保存、只看里面的字，不运行。"""
import hashlib, json, os, re, shutil, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, unquote, urljoin, urlparse
import clues, repos
from common import MB, doi_of, flat, move, plain, rm, size_text, words
from fetch import meta, pii, publisher, s3_list
from pdfcheck import REPO, glue, ids
from repos import AVAIL, mine, tree, weight

VER = 3                                                 # 找附件的办法改了就加 1：以前下过的论文，再下载一次时按新办法补齐，已经下好的不重下
ONE = 100                                               # 单个文件的上限（MB）
KINDS = ("补充材料", "原始数据")
IMG = re.compile(r"(?i)\.(jpe?g|gif|png|tiff?|svg)$")
EXT = re.compile(r"(?i)\.(?!(?:php|aspx?|jsp|cgi|do|html?|action|com|org|net)$)((?=[a-z0-9]*[a-z])[a-z0-9]{2,5}|[chmrz])$")      # 文件名的后缀；DOI 末尾的「.2020」不算
SUPP = re.compile(r"(?i)suppl_file|/esm/|MediaObjects/[^\"']*(ESM|MOESM)|/mmc\d+|downloadSupplement|type=supplementary|-supp\d|mdpi\.com/.*/s\d{1,2}$|supplementa(ry|l)[^\"']*\.(pdf|docx?|xlsx?|csv|zip|txt|mp4|mov|avi)|_si_\d+\.|[-_/]suppl?(ement)?s?\.(pdf|docx?|xlsx?|csv|zip|txt)$|/sd/\d+$|source.?data[^\"']*\.(xlsx?|csv|zip)"
                  r"|static\.cambridge\.org/.*sup[a-z]*\d+|/articles/materials/\d+|rsc\.org/suppdata/|/DC\d+/embed/|cdn\.elifesciences\.org/.*-(supp|data|code|video|transrepform)")      # 看网址就知道是附件
LABEL = re.compile(r"(?i)supplement(ary|al)|supporting (information|material|data)|source.?data|additional files?|online appendi|\bappendix\b|\bdata ?sets?\b|replication|补充(材料|资料|数据|信息)|附件|附录|数据.{0,8}(程序|代码)|原始数据")      # 链接上写的字说明是附件
FILE = re.compile(r"(?i)download|attach|file(id|name)?=|getfile|/media/|/asset|/materials?/")      # 网址像是点开就是文件
RULES = re.compile(r"(?i)/[^/]*(guidelines?|for-?authors|author-?(guide|info|instructions|resources|services)|editorial-?policies)[^/]*/")      # 投稿须知那一类网页的目录
HELP = re.compile(r"(?i)guide|instruction|polic(y|ies)|template|submi(t|ssion)|author.?(info|service|resource)|checklist for|how.?to")      # 投稿须知这类说明，不是附件
SRC = re.compile(r"(?i)source.?(data|code)|supplementary (code|software)|raw.?data|\bs\d+ (data|code|dataset)\b|(^|[^a-z])data[ _-]?(file|table)?[ _-]?s?\d|data ?sets?\b|(^|[._-])sd\d|uncropped|unprocessed|replication|原始数据|数据")
SAID = re.compile(r"(?i)\bsupplement(ary|al)\s+(online\s+)?(materials?|information|data|files?|tables?|fig(ure)?s?|text|movies?|videos?|appendi\w+|notes?|discussion|methods?)\b|\bsupporting\s+(online\s+)?(information|materials?)\b|\bSI\s+appendix\b|\bsource\s+data\b|\bonline\s+appendi\w+|\badditional\s+file\s+\d|/content/suppl/|\bthe\s+supplement\s+related\s+to\s+this|\bancillary\s+files?|补充材料|补充资料|网络附录")      # 正文里提到自己有附件
FIGS = re.compile(r"(?i)\bextended\s+data\s+(fig|table)|\b(figs?|figures?|tables?|movies?|videos?|datasets?)\.?\s*S\d+\b")      # 只提到「图 S1」：多半在附件里，也可能就印在正文后面
HASH = re.compile(r"(?i)[0-9a-f\-]{16,}|\d{6,}|download|file|s\d{1,3}")      # 网站随机起的名字，看不出是什么
TYPES = {"application/pdf": ".pdf", "application/zip": ".zip", "application/x-zip-compressed": ".zip", "application/msword": ".doc", "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx", "application/vnd.ms-excel": ".xls",
         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx", "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx", "text/csv": ".csv", "text/plain": ".txt", "video/mp4": ".mp4", "video/quicktime": ".mov", "video/x-msvideo": ".avi", "image/png": ".png", "image/jpeg": ".jpg", "image/tiff": ".tif"}
MMC = ("pdf", "docx", "xlsx", "zip", "mp4", "doc", "xls", "csv", "mov", "txt", "pptx", "avi", "ppt", "xml", "jpg", "tif", "wmv", "mpg", "rar", "mp3")      # Elsevier 附件常见的后缀，多的排前面
EBI = re.compile(r"https://(ftp(?:\.\w+)?\.ebi\.ac\.uk)/")      # 欧洲生物信息研究所的文件服务器
ELSEVIER = ("10.1016/", "10.1006/", "10.1053/", "10.1054/", "10.1067/", "10.1074/", "10.1078/", "10.1194/", "10.3168/")
NATURE = ("10.1038/", "10.1007/", "10.1186/", "10.1140/")
PAGE = {"10.1257/": "https://www.aeaweb.org/articles?id="}      # 美国经济学会：附录和数据的链接在它自己的网站上，DOI 转到的是另一个网站
NOFIG = ELSEVIER + ("10.1371/", "10.1073/", "10.1126/", "10.1103/", "10.1109/", "10.48550/", "10.2139/", "10.7554/")      # 这几家的附件不在 Figshare（PLOS 的在，但混着正文插图，PMC 里已经有全套）
def brief(s):
    """附件在网页上的叫法，收拾干净好放进文件名：去掉「（PDF 2.3 MB）」「Download」和网址。"""
    s = re.sub(r"(?i)\s*[(\[](download )?\W*[a-z]{0,5}[\s,;:.\d]*\s?([kmg]i?b|bytes)?[^)\]]{0,8}[)\]]\s*$", "", plain(s))
    s = re.sub(r"(?i)^(click here to |click to )?(download|view|open|access)( the| file| this)?\b\s*", "", s)
    if re.match(r"(?i)(https?:|www\.|doi\b|here\b|link\b|pdf$|files?$|\W*$)", s):
        return ""
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .,;-–")
    return (s[:60].rsplit(" ", 1)[0] if len(s) > 60 and " " in s[20:60] else s[:60]).strip(" .,;-–")


def called(r, url):
    """附件的文件名：网址最后一段本来就是文件名的用它；不是的（……/s1、……/download?fileId=1）看网站回应里写的名字；都没有就按类型补后缀。"""
    tail = lambda u: unquote(u.split("#")[0].split("?")[0].rstrip("/").rsplit("/", 1)[-1])
    m = re.search(r"[?&](?:file|filename|name)=([^&#]+)", url)
    for s in ([unquote(m.group(1)).rsplit("/", 1)[-1]] if m else []) + [tail(url)]:
        if EXT.search(s):
            return s
    cd, s = r.headers.get("Content-Disposition", ""), ""
    m = re.search(r"(?i)filename\*\s*=\s*([\w-]*)'[^']*'([^;]+)", cd)
    if m:
        try:
            s = unquote(m.group(2).strip(' "'), encoding=m.group(1) or "utf-8")
        except LookupError:
            s = unquote(m.group(2).strip(' "'))
    else:
        m = re.search(r'(?i)filename\s*=\s*"?([^";]+)', cd)
        s = m.group(1).strip() if m else ""
        for c in ("utf-8", "gbk"):                      # 回应头按 latin-1 读进来的，中文名要转回来
            try:
                s = s.encode("latin-1").decode(c)
                break
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
        s = unquote(s)
    s = s.replace("\\", "/").rsplit("/", 1)[-1]
    if EXT.search(s):
        return s
    if EXT.search(tail(r.url)):
        return tail(r.url)
    return (s or tail(url) or "附件") + TYPES.get(r.headers.get("Content-Type", "").split(";")[0].strip().lower(), "")


def sort_of(label, name):
    """放进「原始数据」还是「补充材料」：Source Data、Dataset S1、Supplementary Data 1、复现数据和代码，算原始数据。合订的说明文件（PDF、Word）里提到数据的，还是补充材料。"""
    if re.search(r"(?i)\.(pdf|docx?)$", name or "") and re.search(r"(?i)\b(fig(ure)?s?|tables?|text|document|information|materials?|notes?|methods?|discussion)\b", label or "") and not re.search(r"(?i)source.?data", label):
        return KINDS[0]
    return KINDS[bool(SRC.search(label or "") or SRC.search(name or ""))]


PATIENCE = 20 * 60                                      # 一套数据最多收这么多秒：有的数据库每秒只有几十 KB，不能让一篇论文的原始数据拖住整批
SLOW = f"网站太慢，{PATIENCE // 60} 分钟没收完，说「接着下载」会接着收"


class Box:
    """一篇论文的数据箱：管大小上限、去重、验真假、落盘和记录。total 是 0：合计不设上限。"""

    def __init__(self, net, p, folder, one, total=0, halt=None, text=""):
        self.net, self.p, self.dir, self.one, self.total, self.halt, self.text = net, p, folder, one, total, halt, text
        self.rows, self.sum, self.seen, self.used, self.have, self.more = [], 0, set(), {}, [], []      # used：{存到哪里: 来自哪个网址}；have：[(大小, 后缀, 来源, 存到哪里)]；more：网页上另外给出的数据仓库编号
        self.t0, self.tired = time.time(), set()        # 这个条目是什么时候开始收的；收得太久、先放下的条目
        self.now, self.others, self.links, self.git, self.body, self.did, self.good = {}, [], [], {}, {}, set(), set()      # now：正在收哪一个条目；good：已经认定是这篇论文自己的代码仓库；others：别人的数据，只记一笔；links：PDF、网页里能点的链接；git：Zenodo 里已经存了一份的 GitHub 仓库；body：读过的附件里的文字；did：收过的条目

    def of(self, item="", how="", title=""):
        """下面要收的文件属于哪个条目（GEO GSE123、GitHub a/b）、怎么知道它是这篇论文的。不写 = 期刊附件。"""
        self.now, self.t0 = {k: v for k, v in dict(item=item, how=how, title=title).items() if v}, time.time()

    def about(self, title="", ver=""):
        self.now.update({k: v for k, v in dict(title=(title or "")[:200], ver=ver).items() if v})

    def once(self, key):
        """这个条目是第一次遇到（同一个数据集常常有好几个编号）。"""
        new = key not in self.did
        self.did.add(key)
        return new

    def pass_(self):
        """核对过了，作者和论文都对不上：是别人的数据。"""
        self.others.append(self.now.get("item") or "")
        return False

    def at(self, row):
        return os.path.join(self.dir, row["path"])

    def note(self, kind, name, size, url, state, src, **more):
        r = dict(kind=kind, name=name, size=size, url=url, state=state, src=src, **{k: v for k, v in dict(self.now, **more).items() if v})
        self.rows.append(r)
        return r

    def fit(self, kind, sub, name, label="", url=""):
        """存成什么名字。附件原来的名字（41586_2020_2290_MOESM3_ESM.xlsx）看不出是什么，前面加上网页上的叫法（Source Data Fig. 1）。路径太长时先截短叫法。"""
        d = os.path.join(self.dir, kind, sub) if sub else os.path.join(self.dir, kind)
        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", unquote(name)).strip(" .") or "文件"
        name = re.sub(r"(?i)(\.[a-z]\w{1,4})\1$", r"\1", name)      # 网站上就叫 a.pdf.pdf 的
        a, b = os.path.splitext(name)
        a, b = (a, b) if re.fullmatch(r"\.\w{1,8}", b) else (name, "")
        room = max(20, 245 - len(os.path.abspath(d)))
        if label and HASH.fullmatch(a):
            a, label = label, ""
        fat = lambda s: len(s.encode("utf-8", "replace")) > 235      # 苹果电脑、Linux 的文件名按字节算（最多 255 个），一个汉字占 3 个
        if label and flat(label) not in flat(a) and room - len(a + b) - 3 >= 8:
            x = label[:room - len(a + b) - 3]
            while x and fat(x + " - " + a + b):
                x = x[:-1]
            a = x.rstrip(" .,;-–") + " - " + a if x and (x == label or len(x) >= 8) else a
        if len(a + b) > room or fat(a + b):
            a = a[:room - len(b) - 5]
            while fat(a + b + "~0000"):
                a = a[:-1]
            a += "~" + hashlib.sha1(name.encode("utf-8", "replace")).hexdigest()[:4]      # 截短以后也不会和别的文件撞名
        f, k = os.path.join(d, a + b), 1
        while self.used.get(f.lower(), url) != url:     # 不同的文件碰巧同名
            k += 1
            f = os.path.join(d, f"{a}（{k}）{b}")
        return f

    def old(self, sub, name, f, size):
        """以前的版本已经下过、只是名字或所在的文件夹不一样的：搬过来，不重下。"""
        n = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", unquote(name)).strip(" .")
        for k in KINDS:
            q = os.path.join(self.dir, k, sub, n) if sub else os.path.join(self.dir, k, n)
            if q != f and q.lower() not in self.used and os.path.isfile(q) and (size is None or os.path.getsize(q) == size) and not os.path.exists(f):
                try:
                    move(q, f)
                    if not os.listdir(os.path.dirname(q)):
                        rm(os.path.dirname(q))
                    return
                except OSError:
                    return

    def twin(self, size, ext, src):
        """另一个来源已经给过一模一样大的同类文件：是同一个附件（作者手稿的附件和出版社的，名字不同，内容一样）。同一个来源里大小碰巧相同的不算。返回手上那个文件。"""
        return next((g for z, e, s, g in self.have if size and z == size and e == ext.lower() and s != src), "")

    def add(self, kind, name, url, src, size=None, sub="", label=""):
        """下载一个文件，返回它的记录。name 可以空着：等网站回应了再定。kind 空着：看叫法和名字来定。"""
        k = (sub, name.lower() or url)
        if k in self.seen or len(self.rows) > 1000:
            return None
        self.seen.add(k)
        label, got = brief(label), {}

        def done(f, n, new=True):
            bad = clues.fake(f)
            if bad:                                     # 存下来的是网页、报错、占位文件：不能当成拿到了
                rm(f)
                return say(None, "没下到：" + bad)
            g = next((g for z, _, _, g in self.have if new and n > 200 and z == n and os.path.isfile(g) and clues.digest(g) == clues.digest(f)), "")
            if g:                                       # 同一个文件，网站给了两个地址
                rm(f)
                return again(g, n)
            self.used[f.lower()] = url
            self.have.append((n, os.path.splitext(f)[1].lower(), src, f))
            self.sum += n
            return self.note(got["kind"], os.path.basename(f), n, url, "已下载", src, label=label, path=os.path.relpath(f, self.dir))

        def again(g, n):
            """手上已经有一样的了：期刊附件不用再提；数据仓库里的那一份，写明它就是哪个附件。"""
            if self.now.get("item"):
                return self.note(got.get("kind") or kind or sort_of(label, name), name or os.path.basename(g), n, url, f"和「{os.path.basename(g)}」是同一个文件，{repos.ONCE}", src, label=label)

        def where(r=None):
            n = name or called(r, url)
            got["kind"] = kind or sort_of(label, n)
            got["f"] = f = self.fit(got["kind"], sub, n, label, url)
            self.old(sub, n, f, size)
            return f

        def same(n, r):
            f = where(r)
            got["old"] = os.path.isfile(f) and n == os.path.getsize(f)
            got["twin"] = self.twin(n, os.path.splitext(f)[1], src)
            return got["old"] or bool(got["twin"])

        def say(size, state):
            return self.note(got.get("kind") or kind or sort_of(label, name), os.path.basename(got["f"]) if got.get("f") else shown, size, url, state, src, label=label)
        shown = name or label or url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
        if name:
            f = where()
            if os.path.isfile(f) and (size is None or os.path.getsize(f) == size) and not clues.fake(f):
                return done(f, os.path.getsize(f), False)
            if self.twin(size, os.path.splitext(f)[1], src):
                return again(self.twin(size, os.path.splitext(f)[1], src), size)
        big = f"超过 {self.one // MB}MB，没下载"
        if size and size > self.one:
            return say(size, big)
        if self.total and self.sum + (size or 0) > self.total:
            return say(size, f"这篇的数据合计到了 {size_text(self.total)}，没下载")
        try:
            if shutil.disk_usage(os.path.splitdrive(os.path.abspath(self.dir))[0] + os.sep if os.name == "nt" else "/").free < 5 * 1024 * MB:
                return say(size, "硬盘剩余不到 5GB，没下载")
        except OSError:
            pass
        if self.now.get("item") and time.time() - self.t0 > PATIENCE:
            if self.now["item"] in self.tired:
                return None
            self.tired.add(self.now["item"])
            return self.note(kind or KINDS[1], "这一套里还没下的文件", None, url, SLOW, src)
        if self.halt and self.halt():                   # 用户叫停了：不再开始下新的文件，下次接着下
            return say(size, "没下到：下载暂时停下了")
        cap = min(self.one, self.total - self.sum) if self.total else self.one
        getattr(self.net, "doing", {})[self.p.get("n")] = f"{self.now.get('item') or '期刊附件'}，第 {sum(r.get('item') == self.now.get('item') for r in self.rows) + 1} 个文件"      # 有的数据集几十个文件、网站又慢：进度里说清正在收什么，免得像卡住了
        ok, info = self.net.save(url, where, cap, same=same)
        if ok == "失败" and EBI.match(url):             # 有的代理会掐断它的加密连接：改走同一个服务器的 http 地址，下完核对大小
            ok, info = self.net.save(EBI.sub(r"http://\1:80/", url), where, cap, same=same)
            if ok == "好" and size and os.path.getsize(got["f"]) != size:
                rm(got["f"])
                ok, info = "失败", "没下完整"
        if ok == "好" or ok == "重复" and got.get("old"):
            f = got["f"]
            if not os.path.splitext(f)[1] and ok == "好":
                f = sniff(f)
            return done(f, os.path.getsize(f), ok == "好")
        if ok == "重复" and got.get("twin"):
            return again(got["twin"], os.path.getsize(got["twin"]))
        if ok != "重复" and not (ok == "网页" and not name):      # 网页上那个链接点开还是网页：不是附件，不记
            return say(info if ok == "太大" else size, big if ok == "太大" else "没下到：" + (info if ok == "失败" else "打开是网页"))
        return None

    def read(self):
        """看一遍下到的文件里面是什么，写进记录。每个文件只看一次。"""
        for r in self.rows:
            if r["state"] == "已下载" and r["path"] not in self.body:
                f = self.at(r)
                big = (r["size"] or 0) > (30 if re.search(r"(?i)gz$|\.pdf$", f) else 100) * MB
                has, t = ("", "") if big or len(self.body) > 400 else clues.inside(f)
                self.body[r["path"]] = t[:600_000]
                if has:
                    r["has"] = has[:300]
                N = t.split("\n")[:3000] if re.search(r"(?i)\.(xlsx|xlsm|zip|tar|t?gz)$", f) else []      # 工作表名、压缩包里的文件名排在文字的最前面，一行一个
                s = clues.parts([r.get("label", ""), r["name"]] + [x for x in N if len(x) < 160])
                if s:
                    r["part"] = s
                try:
                    r["sha"] = clues.digest(f)          # 指纹：以后能核对文件有没有被改过、是不是同一份
                except OSError:
                    pass

    def tally(self):
        """论文提到的附件条目，哪些在手上：[(条目, 编号, 在哪个文件里)]。知道在哪个文件里、只是太大没下的，也写上那个文件；哪里都没有的，第三项是空。"""
        self.read()
        R, G = [r for r in self.rows if not r.get("item")], set()
        T = clues.tally(self.text, [(r.get("path") or r["name"], r.get("label", ""), r.get("has", ""), self.body.get(r.get("path"), "")) for r in sorted(R, key=lambda r: r["state"] != "已下载")], G)
        for r in R:
            r.pop("guess", None)
            if (r.get("path") or r["name"]) in G:       # 文件上没写是哪一个，按先后顺序推断的：报告里要注明
                r["guess"] = True
        book = lambda e: next((r["name"] for r in R if r["state"] != "已下载" and re.search(rf"(?i)\.({e})$", r["name"])), "")      # 合订的附件没下下来：图和表多半在那里面
        return [(k, n, f or book("zip|rar|7z") or (book("pdf|docx?") if k in clues.AT else "")) for k, n, f in T]


def sniff(f):
    """网站没说是什么类型的：看文件开头补上后缀。"""
    try:
        with open(f, "rb") as h:
            b = h.read(8)
        e = ".pdf" if b.startswith(b"%PDF") else ".zip" if b.startswith(b"PK\x03\x04") else ""
        if e and not os.path.exists(f + e):
            move(f, f + e)
            return f + e
    except OSError:
        pass
    return f


# ---------- 期刊附件 ----------
def tags(t):
    """PMC 的 XML 里每个附件叫什么：{文件名: 叫法}。Source Data 单独写在文末，不在 supplementary-material 里面，两种写法都看。"""
    out, t = {}, re.sub(r"<break\s*/>|</(?:p|title|label|sec|list-item)>", " \\g<0>", t)      # 换行的地方留一个空格，字不要粘在一起
    for b in re.findall(r"(?s)<supplementary-material\b(?:[^>]*/>|.*?</supplementary-material>)", t) + re.findall(r"(?s)<media\b(?:[^>]*/>|.*?</media>)", t):
        H = [m for m in re.finditer(r'href="([^"]+)"', b) if not re.match(r"https?:|doi:", m.group(1))]
        for i, m in enumerate(H):
            s = b if len(H) == 1 else b[m.start():H[i + 1].start() if i + 1 < len(H) else len(b)]      # 一段里有好几个文件的，各看各的
            L = [plain(x.group(1)) for x in (re.search(rf"(?s)<{k}\b[^>]*>(.*?)</{k}>", s) for k in ("label", "title", "caption")) if x]
            n = L[0] + (" " + L[1] if len(L) > 1 and len(L[0]) < 25 and L[0] not in L[1] else "") if L else ""
            f = unquote(m.group(1)).rsplit("/", 1)[-1]
            out[f] = out.get(f) or n
    return out


def pmc(box, net, p):
    """PMC 收了的论文。返回这一套全不全：出版社交上去的整套才算全；作者自己交的手稿（文件名以 NIHMS、EMS 开头）附件常常不齐，不开放获取的 Nature 系论文缺 Source Data，都还要再看出版社。"""
    L = s3_list(net, p)
    own = lambda F: any(re.match(r"(?i)(nihms|ems|ukmss|hhmims|halms)", f) for f in F)
    if L:
        x = next((u for f, _, u in L if f.endswith(".xml")), None)
        r = net.request(x) if x else None
        if r is not None:
            r.encoding = "utf-8"
        t = r.text if r is not None and r.ok else ""
        T = tags(t)
        box.links += re.findall(r'(?:xlink:)?href="(https?://[^"]+)"', t)      # 全文里的网址，在这里是完整的
        for f, z, u in sorted(L, key=lambda x: weight(x[0], x[1])):
            if not re.fullmatch(r"PMC\d+\.\d+\.\w+", f) and (not IMG.search(f) or f in T):      # 图片大多是正文插图；附件里的图片只认 XML 里登记过的
                box.add("", f, u, "PMC 云端", z, label=T.get(f, ""))
        return not own(f for f, _, _ in L)
    if not p.get("pmcid"):
        return False
    k = "S-E" + p["pmcid"]
    L = [(f, z) for f, z in tree(net.json("https://www.ebi.ac.uk/biostudies/api/v1/studies/" + k, days=15) or {}) if not re.search(r"(?i)\.html?$", f)]
    for f, z in sorted(L, key=lambda x: weight(*x)):
        box.add("", f.rsplit("/", 1)[-1], f"https://ftp.ebi.ac.uk/pub/databases/biostudies/S-EPMC/{k[-3:]}/{k}/Files/{quote(f)}", "BioStudies", z)
    return bool(L) and not own(f for f, _ in L) and not p["doi"].startswith(NATURE)


def mmc(net, p, sure):
    """Elsevier（Cell、Lancet、JBC 也是）的附件单独放在一个网站上，编号 mmc1、mmc2……：挨个问有没有。返回 [(名字, 大小, 网址)]，连不上返回 None。sure：正文提到有附件，多试几种后缀。"""
    x, out, last = pii(net, p), [], []
    for i in range(1, 100) if x else ():
        hit = None
        for e in dict.fromkeys(last + list(MMC[:10 if out else 20 if sure else 6])):
            u = f"https://ars.els-cdn.com/content/image/1-s2.0-{x}-mmc{i}.{e}"
            r = net.request(u, method="HEAD", tries=3)
            if r is None:
                return out or None
            if r.ok:
                n = r.headers.get("Content-Length", "")
                hit, last = (f"mmc{i}.{e}", int(n) if n.isdigit() else None, u), [e]
                break
        if not hit:
            break
        out.append(hit)
    return out


def moesm(net, p, sure):
    """Springer、Nature、BMC 的附件放在一台单独的服务器上，文件名有规律：刊号_年份_文章号_MOESM1_ESM.pdf。文章网页打不开的时候，挨个问有没有。
    返回 [(名字, 大小, 网址)]；这种 DOI 推不出名字的返回空，连不上返回 None。"""
    d, out, last, miss = p["doi"], [], [], 0
    m, s = re.fullmatch(r"10\.\d+/s0*(\d+)-0(\d\d)-0*(\d+)-[\da-z]", d), re.fullmatch(r"10\.1038/srep(\d+)", d)
    stem = f"{m[1]}_20{m[2]}_{m[3]}" if m else f"41598_{p.get('year')}_BFsrep{s[1]}" if s else ""
    for i in range(1, 100) if stem else ():
        hit = None
        for e in dict.fromkeys(last + list(MMC[:12 if out or sure else 4])):
            f = f"{stem}_MOESM{i}_ESM.{e}"
            u = f"https://static-content.springer.com/esm/art%3A{quote(d, safe='')}/MediaObjects/{f}"
            r = net.request(u, method="HEAD", tries=2)
            if r is None:
                return out or None
            if r.ok:
                n = r.headers.get("Content-Length", "")
                hit, last = (f, int(n) if n.isdigit() else None, u), [e]
                break
        miss = 0 if hit else miss + 1
        if hit:
            out.append(hit)
        if miss > bool(out):                            # 编号偶尔跳一个：找到过以后，连着两个没有才算到头
            break
    return out


def listed(base, t):
    """网页上列出来的附件：[(网址, 叫法)]。看网址就知道是附件的；或者链接上写着「补充材料」「Source Data」，而且点开是文件的。"""
    got, t = {}, re.sub(r"(?s)<!--.*?-->", "", t)
    for m in re.finditer(r'(?is)<a\s[^>]*?href=["\']([^"\'#]+)[^"\']*["\'][^>]*>(.*?)</a>', t):
        u, lab = urljoin(base, plain(m.group(1)).replace(" ", "%20")), plain(m.group(2))
        if not u.startswith("http") or "doi.org/" in u or RULES.search(urlparse(u).path) or HELP.search(u.split("?")[0].rsplit("/", 1)[-1] + " " + lab[:80]):
            continue
        if SUPP.search(u) or LABEL.search(lab[:120]) and (EXT.search(urlparse(u).path) or FILE.search(u)):
            got[u] = got.get(u) or lab
    return list(got.items())


def panel(net, base, t):
    """HighWire 的网站（冷泉港等）把附件放在「补充材料」标签页里，点开才从另一个地址取来：取那一小段，返回里面的网页。"""
    m = re.search(r'data-url="([^"]*group_supplementary_material[^"]*)"', t)
    x = net.text(urljoin(base, plain(m.group(1))))[0] if m else ""
    m = re.search(r"(?s)<textarea>(.*?)</textarea>", x)
    try:
        return "".join(str(c.get("data") or "") for c in json.loads(m.group(1)) if isinstance(c, dict)) if m else x
    except ValueError:
        return ""


def deeper(base, t, doi):
    """附件单独列在另一个网页上的（APS 的 /supplemental/、bioRxiv 的 .supplementary-material）：那一页的网址，要和这篇的 DOI 对得上。"""
    k = doi.split("/", 1)[-1].lower()
    for m in re.finditer(r'(?is)<a\s[^>]*?href=["\']([^"\'#]+)["\'][^>]*>', t):
        u = urljoin(base, plain(m.group(1)))
        if re.search(r"(?i)/supplement(al|ary)?/|/suppl/|supplementary-material", u) and k in unquote(u).lower() and not EXT.search(urlparse(u).path) and u.split("?")[0] != base.split("?")[0]:
            return u
    return ""


def journal(box, net, p, sure):
    """出版社那边的附件。查成了返回空，没查成返回原因。"""
    d = p["doi"]
    if d.startswith(("10.48550/", "10.2139/")):         # arXiv、SSRN：没有期刊附件
        return ""
    if d.startswith(ELSEVIER) and pii(net, p):
        L = mmc(net, p, sure)
        for f, z, u in sorted(L or [], key=lambda x: weight(x[0], x[1])):
            box.add("", f, u, "出版社（Elsevier）", z)
        return "连不上" if L is None else ""
    if d.startswith("10.7554/elife."):
        r = net.json("https://api.elifesciences.org/articles/" + re.sub(r"\D", "", d.split("elife.", 1)[-1].split(".")[0]), days=15, headers={"Accept": "*/*"})

        def dig(o):
            if isinstance(o, dict):
                if o.get("uri") and o.get("filename") and not str(o.get("mediaType")).startswith("image/"):
                    box.add("", o["filename"], o["uri"], "出版社（eLife）", label=str(o.get("label") or ""))
                for v in o.values():
                    dig(v)
            elif isinstance(o, list):
                for v in o:
                    dig(v)
        dig(r)
        if r:
            return ""
    html = p.get("html")
    if not html:
        home = publisher(net, p)
        t, final = ("", net.dead(home)) if home and net.dead(home) else net.text(next((v + d for k, v in PAGE.items() if d.startswith(k)), "https://doi.org/" + d))
        html = [final, t] if t else [final or "连不上", ""]
    base, t = html
    L = listed(base, t) if t else []
    if t and not L:
        L = listed(base, panel(net, base, t))
    if t and not L:
        u = deeper(base, t, d)
        t2, base2 = net.text(u) if u else ("", "")
        L = listed(base2, t2) if t2 else []
        if u and not t2:
            return base2
    if not L:                                           # 网页打不开，或者打开了没列附件：Springer Nature 的可以直接去放附件的服务器上问
        S = moesm(net, p, sure)
        for f, z, u in sorted(S or [], key=lambda x: weight(x[0], x[1])):
            box.add("", f, u, "出版社（Springer Nature）", z)
        if S or not t:
            return "" if S else base
    for u, lab in sorted(L[:200], key=lambda x: weight(urlparse(x[0]).path)[0]):
        box.add("", "", u, "出版社网页", label=lab)
    box.more += [m.group(0).lower() for m in REPO.finditer(unquote(" ".join(u for u in re.findall(r'(?i)href=["\']([^"\']+)', t) if "10." in u))) if LABEL.search(t[max(0, t.find(m.group(0)) - 200):t.find(m.group(0)) + 300])][:10]
    return ""


def figshare(box, net, p):
    """ACS、Taylor & Francis、SAGE、BMC、Frontiers 等把附件存在 Figshare，登记了是哪篇论文的。"""
    T = flat(p["title"])[:50]
    for a in (net.json("https://api.figshare.com/v2/articles", {"resource_doi": p["doi"], "page_size": 100}, days=15) or [])[:100]:
        j = net.json(f"https://api.figshare.com/v2/articles/{a['id']}", days=15) or {}
        s = plain(j.get("title"))
        lab = next((s[:m.start()] for m in re.finditer(r"(?i)\s+(of|from|for|to)\s+", s) if flat(s[m.end():]).startswith(T)), s)      # 「Additional file 1 of 论文题目」只留前半截；整个就是论文题目的不用写
        for x in j.get("files", []):
            box.add("", x["name"], x["download_url"], "Figshare", x.get("size"), label="" if T in flat(lab) else lab)


def arxiv(box, net, p):
    """作者传 arXiv 时附带的数据、代码（ancillary files）。"""
    m = re.search(r"arxiv\.org/(?:pdf|abs)/([^?#]+?)(?:\.pdf)?$", p.get("url") or "")
    t = net.text("https://arxiv.org/abs/" + m.group(1), days=30)[0] if m else ""
    for h in dict.fromkeys(re.findall(r'href="(/src/[^"]*/anc/[^"]+)"', t)):
        box.add("原始数据", unquote(h).rsplit("/", 1)[-1], "https://arxiv.org" + h, "arXiv 附带文件")


def venue(box, net, p):
    """会议论文的附件：没有 DOI 页面，附件和正文放在一起，网址有规律。"""
    u, L = p.get("url") or "", []
    if "proceedings.mlr.press/" in u:
        L = [re.sub(r"\.pdf$", "-supp." + e, u) for e in ("pdf", "zip")]
    elif re.search(r"(papers\.nips\.cc|proceedings\.neurips\.cc)/.*-Paper", u):
        L = [re.sub(r"-Paper([\w-]*)\.pdf$", rf"-Supplemental\1.{e}", u) for e in ("pdf", "zip")]
    elif "openaccess.thecvf.com/" in u and "/papers/" in u:
        L = [re.sub(r"_paper\.pdf$", "_supplemental.pdf", u.replace("/papers/", "/supplemental/"))]
    elif "aclanthology.org/" in u:
        t = net.text(re.sub(r"(\.pdf)?$", "/", u, count=1))[0]
        L = [urljoin("https://aclanthology.org/", x) for x in dict.fromkeys(re.findall(r'href="?([^" >]*/attachments/[^" >]+)', t))]
    for x in L:
        r = net.request(x, method="HEAD", tries=2, allow_redirects=True)
        if r is not None and r.ok:
            box.add("", x.rsplit("/", 1)[-1], x, "会议网站", label="Supplementary")


WHY = (("人机验证", "网站要过人机验证"), ("暂时打不开", "网站这会儿打不开"), ("连不上|中断|故障|暂时停用|请求太多", "当时连不上"), ("拒绝", "网站不让脚本打开"))
SPOT = {"10.1103/": "https://doi.org/{}#supplemental", "10.1021/": "https://pubs.acs.org/doi/suppl/{}", "10.1080/": "https://www.tandfonline.com/doi/suppl/{}", "10.1177/": "https://journals.sagepub.com/doi/suppl/{}", "10.1126/": "https://www.science.org/doi/{}#supplementary-materials", "10.1073/": "https://www.pnas.org/doi/{}#supplementary-materials"}


def retry(p):
    """附件没拿到，是因为网站那会儿打不开；或者网站太慢，有一套数据没收完：下次接着下载时再试。"""
    return p.get("supp_why") in ("网站这会儿打不开", "当时连不上") or any(d["state"] == SLOW for d in p.get("data") or [])


FIRM = re.compile(r"(?i)(supplement\w+ (online )?(information|materials?|data|files?|appendix)|supporting (online )?(information|materials?))[^.]{0,80}(available|accompan|can be found|found online|associated|at https?:)|\bSI appendix\b|source data (are|is) provided|the supplement related to|补充材料.{0,20}(网|见|下载)")


def absent(T):
    """对账以后还缺的附件条目，写成一句话：「Supplementary Table 5–7、Movie 1–3」。"""
    return "、".join(f"Supplementary {k} {clues.spans(n)}" for k, n, f in T if not f)


def supplements(box, net, p, text=""):
    """期刊附件。正文里写着有附件、这里却没拿到的，记下原因和网址（supp_url），最后请用户自己点开下。"""
    for k in ("supp_note", "supp_url", "supp_why", "lack"):
        p.pop(k, None)
    said, why = bool(SAID.search(text)), ""
    sure = said or bool(FIGS.search(text))
    full = pmc(box, net, p) and (bool(box.rows) or bool(text) and not sure)      # PMC 有这篇、却没有附件，正文又写着有：再看出版社
    source = lambda: re.search(r"(?i)source data (are|is|files?|underlying|for)", text) and not any(re.search(r"(?i)source.?data", r["name"] + r.get("label", "")) for r in box.rows)
    T = box.tally() if box.rows else []
    if full and any(not f and k in ("Data", "Movie", "Code", "File", "Audio", "Table") for k, _, f in T):
        full = False                                    # 有附件，可是和正文对不上号，少了几个：也再看出版社
    elif T and all(f and f != clues.HERE for _, _, f in T) and not source():
        full = True                                     # 作者手稿的附件，正文里提到的一样不缺：不用再去出版社拿一套一样的
    if p["doi"] and not full:
        why = journal(box, net, p, sure or not text)
        if not box.rows and not p["doi"].startswith(NOFIG):
            figshare(box, net, p)
    if not box.rows:
        venue(box, net, p)
    if re.search(r"(?i)ancillary (files?|materials?|data)", text):
        arxiv(box, net, p)
    if not p["doi"] or p["doi"].startswith(("10.48550/", "10.2139/")):      # 只发在 arXiv、SSRN 上的，附件就印在正文后面，或者根本没有
        return
    T = box.tally()
    p["tally"] = [[k, clues.spans(n), f] for k, n, f in T]
    lack = "" if any(not r["state"].startswith("没下到") for r in box.rows) else "附件"
    if full and lack or lack and T and all(f == clues.HERE for _, _, f in T) and not FIRM.search(text):      # 提到的附图、附表就印在正文后面，没有单独的附件
        return
    if box.rows and why and source():
        lack = "Source Data "                            # 别的附件从 PMC 拿到了，只差 Nature 系的 Source Data
    u = next((v.format(p["doi"]) for k, v in SPOT.items() if p["doi"].startswith(k)), "https://doi.org/" + p["doi"])
    if not lack:
        if absent(T):
            p["lack"] = absent(T)
            if why:                                     # 出版社网页没打开：多半就在那里。打开了还没有的，多半是印在别的文件里、叫法不同，不请用户再跑一趟
                s = next((b for a, b in WHY if re.search(a, why)), "没查成")
                p.update(supp_url=u, supp_why=s, supp_note=f"{p['lack']} 没有下载到（正文里提到有，{s}），可以自己打开这个网页下载：{u}")
        return
    s = next((b for a, b in WHY if re.search(a, why)), "没查成") if why else "脚本没有找到下载地址"
    if (said or sure) if why else (T or FIRM.search(text)):      # 网页打开了、上面没有附件：正文明确说了有，才请用户去看
        p.update(supp_url=u, supp_why=s, supp_note=f"{lack}没有下载到（正文里提到有，{s}），可以自己打开这个网页下载：{u}")
    elif why and not text:
        p["supp_note"] = f"有没有附件没查成（{s}），可以自己打开看：{u}"


# ---------- 数据和代码 ----------
def reverse(net, papers, halt=None):
    """反查 DataCite：哪些数据集登记了「我是这篇论文的数据」，或者题目里写着论文的题目（经济学的复现数据多半这样），而且作者对得上。40 篇合成一次问（它很慢，一篇一篇问会排长队）。
    返回 {DOI: [数据集 DOI]}；没查成的那一批不在结果里。halt()：返回真就不再问后面的批次。"""
    ps, out = [p for p in papers if p["doi"] and '"' not in p["doi"]], {}

    def ask(L):
        if halt and halt():
            return L, None
        T = [re.sub(r'["\\]', " ", p["title"])[:200] for p in L if len(words(p["title"])) > 4]
        q = "(relatedIdentifiers.relatedIdentifier:(" + " OR ".join(f'"{p["doi"]}"' for p in L) + ")" + (" OR titles.title:(" + " OR ".join(f'"{t}"' for t in T) + ")" if T else "") + ") AND types.resourceTypeGeneral:(Dataset OR Collection OR Software) AND NOT prefix:10.2210"      # 10.2210 是 PDB，另外按编号下
        return L, net.json("https://api.datacite.org/dois", {"query": q, "page[size]": 300, "disable-facets": "true"}, days=15, tries=2, timeout=90)
    with ThreadPoolExecutor(2) as ex:
        for L, r in ex.map(ask, [ps[i:i + 40] for i in range(0, len(ps), 40)]):
            if r is None:
                continue
            for p in L:
                fam, got, T = {w for a in p["authors"] for w in (words(a)[-1:] + words(a)[:1])}, [], flat(p["title"]) if len(words(p["title"])) > 4 else ""
                for x in r.get("data", []):
                    a = x["attributes"]
                    rel = [y.get("relationType") for y in a.get("relatedIdentifiers", []) if p["doi"] in str(y.get("relatedIdentifier")).lower()]
                    who = [bool(set(words(c.get("name"))) & fam) for c in a.get("creators", [])]
                    own = any(y in ("IsSupplementTo", "IsDescribedBy", "IsDocumentedBy", "IsPartOf", "IsSourceOf", "IsPublishedIn") for y in rel) and any(who)
                    cited = any(y in ("IsReferencedBy", "IsCitedBy") for y in rel) and who and sum(who) >= .6 * len(who)      # 「被这篇引用」也可能是别人的数据，作者要大半对得上
                    named = T and any(T in flat(y.get("title")) for y in a.get("titles") or []) and who and sum(who) >= .6 * len(who)
                    if own or cited or named:
                        got.append(x["id"].lower())
                out[p["doi"]] = got
    return out


def linked(net, p):
    """数据库自己登记的「这一条是这篇论文的」：Europe PMC 汇总了一份。返回 {数据库: [编号]}。"""
    out = {}
    if p.get("pmid"):
        r = net.json(f"https://www.ebi.ac.uk/europepmc/webservices/rest/MED/{p['pmid']}/datalinks", {"format": "json"}, days=30, tries=2) or {}
        for c in (r.get("dataLinkList") or {}).get("Category") or []:
            for s in c.get("Section") or []:
                for x in (s.get("Linklist") or {}).get("Link") or []:
                    i = ((x.get("Target") or {}).get("Identifier") or {}).get("ID") or ""
                    if x.get("ObtainedBy") == "submission":
                        for k, v in ids([f"PDB {i} "]).items():
                            if isinstance(v, list) and k != "仓库":
                                out.setdefault(k, []).extend(y for y in v if y not in out.get(k, []))
    return out


def scholix(net, p):
    """ScholeXplorer：全世界汇总的「论文—数据集」对应表。只取 DOI，后面还要核对作者。"""
    r = net.json("https://api.scholexplorer.openaire.eu/v3/Links", {"sourcePid": p["doi"], "targetType": "dataset"}, days=30, tries=1, timeout=25) if p["doi"] else None
    L = [str(i.get("ID", "")).lower() for x in (r or {}).get("result") or [] for i in (x.get("target") or {}).get("Identifier") or [] if str(i.get("IDScheme")).lower() == "doi"]
    return [d for d in dict.fromkeys(L) if not d.startswith(("10.2210/", "10.48550/")) and p["doi"] not in d][:10]


def name_of(r):
    """仓库条目写给人看的名字。"""
    k, _, x = r.partition(":")
    return "DOI " + r if r.startswith("10.") else {"github": "GitHub ", "osf": "OSF ", "zenodo": "Zenodo ", "hf": "Hugging Face ", "bitbucket": "Bitbucket ", "codeberg": "Codeberg "}.get(k, "") + x


def link(r):
    """仓库条目的网址。"""
    k, _, x = r.partition(":")
    return "https://doi.org/" + r if r.startswith("10.") else {"github": "https://github.com/", "osf": "https://osf.io/", "zenodo": "https://zenodo.org/records/", "hf": "https://huggingface.co/", "bitbucket": "https://bitbucket.org/", "codeberg": "https://codeberg.org/"}.get(k, "https://") + x


def one_repo(box, net, r, how, strict):
    """收一个仓库条目。同一个数据集的不同版本只取一次。"""
    n = re.sub(r"\D", "", r) if "zenodo" in r else re.sub(r"\.?v\d+$|(?<=^10\.17632/\w{10})\.\d+$|^10\.17605/osf\.io/", "", r.replace("osf:", ""))
    if not box.once(n.lower()):
        return
    box.of(name_of(r), how)
    a = len(box.rows), len(box.others)
    try:
        repos.repo(box, net, r, strict)
        if a == (len(box.rows), len(box.others)) and box.once(r):      # 登记里没有文件，或者当时没查到：留一条链接
            box.note("原始数据", r.partition(":")[2] or r, None, link(r), "没查到里面的文件，只记链接", "数据仓库")
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as e:
        box.note("原始数据", r, None, link(r), f"没查成（{type(e).__name__}）", "")
    box.of()


def gather(box, net, text, found, where, deep=False):
    """一段文字里写着的仓库：先认出哪些是这篇论文自己的，再一个一个收。where：这段文字在哪里（「正文」「附件《……》」）。deep：从附件里翻出来的线索，一律核对作者。"""
    n, data = 0, ("10.", "osf:", "zenodo:")              # 这几种登记了作者，能直接核对；代码仓库和网盘没有，要看论文是怎么写的
    L = sorted(found.get("仓库", []), key=lambda r: (not r.startswith("10."), r.startswith("github:"), r.startswith("link:")))      # 数据仓库在前：那里存的代码是发表时的版本，GitHub 上同一份就不用再下
    K = {r: repos.claim(text, r.partition(":")[2]) for r in L if not r.startswith(data)}
    K = {r: 1 if c == 2 and r.startswith("hf:datasets") and not repos.ours(text, r.partition(":")[2]) else c for r, c in K.items()}      # 公开的数据集谁都能用：写着「可以在这里拿到」的不一定是自己的
    owner = lambda r: r.split(":", 1)[-1].replace("datasets/", "").split("/")[0].lower()
    ours, how = {owner(r) for r, c in K.items() if c == 2 and not deep} | {owner(g) for g in box.good}, {}
    asked = 0
    for r, c in K.items():
        if c == 2 and not deep or c and (r.startswith("link:") or owner(r) in ours and (c == 2 or not deep)):      # 网盘只记链接，不用核对；同一个主人名下的，有一个是，别的也是
            how[r] = f"{where}里写着"
        elif c and asked < (8 if deep else 25):
            asked += 1
            why = repos.vouch(net, box.p, r, deep)
            if why:
                how[r] = f"{where}里写着，{why}"
    box.good |= {r.partition(":")[2].lower() for r in how if not r.startswith("link:")}
    for r in L:
        if n >= (8 if deep else 25):
            break
        if not r.startswith(data) and r not in how and r.partition(":")[2].lower() in box.git:
            how[r] = f"{where}里写着，作者把它存进了数据仓库"
        if r.startswith(data) or r in how:
            n += 1
            sure = not deep and r.startswith(data) and any(mine(text, k, firm=True) for k in (r.partition(":")[2] or r, re.split(r"\D", r)[-1]) if len(k) > 5)      # 正文明说是这篇论文存进去的：登记的作者写的是网名、单位，也认
            one_repo(box, net, r, how.get(r) or f"{where}里写着" + ("是这篇论文存的" if sure else "，作者对得上"), strict=r.startswith(data) and not sure)
        else:
            box.others.append(name_of(r))


def collect(net, p, pages, folder, one=ONE * MB, total=0, back=None, halt=None):
    """给一篇论文收附件、数据和代码，返回记录列表。back：反查 DataCite 的结果（reverse 批量查好的）。halt()：返回真就不再开始下新的文件。"""
    text, was = clues.core(glue(pages or [])), [r for r in p.get("data") or [] if r.get("path")]
    box = Box(net, p, folder, one, total, halt, text)
    box.links = clues.links(p["file"]) if p.get("file") and os.path.exists(p["file"]) else []
    found = ids([text]) if text else {}

    def safe(job, name=""):
        try:
            return job()
        except (KeyError, TypeError, ValueError, AttributeError, OSError) as e:      # 某个数据库改了格式，不影响别的
            box.of()
            box.note("原始数据", name or "有一个数据库没查成", None, "", f"没查成（{type(e).__name__}）", "")
    if p.get("file") and os.path.exists(p["file"]):     # 编辑把文件夹带在 PDF 里的
        for f, n in clues.embedded(p["file"], os.path.join(folder, KINDS[0], "PDF 里夹带的附件"), one):
            box.note(KINDS[0], f, n, "", "已下载", "正文 PDF 里夹带的", path=os.path.join(KINDS[0], "PDF 里夹带的附件", f), label="Supplementary")
    safe(lambda: supplements(box, net, p, text))
    more = ids(["\n".join(dict.fromkeys(box.links))]).get("仓库", []) if box.links else []      # 正文里断了行的网址，链接里是完整的
    M = {y.lower().replace("-", "") for y in more}
    torn = lambda x: any(y.startswith(z.replace("-", "")) for z in (x, re.sub(r"(?<=[a-z_])[.-]?\d{1,4}$", "", x)) for y in M)      # 断了行的（中间多出来一个连字符也算），或者后面粘着文献序号、行号的（borzoi107）：用链接里那个完整的
    found["仓库"] = [x for x in found.get("仓库", []) if not torn(x.lower())]
    low = {x.lower() for x in found["仓库"]}
    found["仓库"] += [x for x in more if x.lower() not in low]
    own = safe(lambda: linked(net, p)) or {}
    for k, v in own.items():
        found[k] = sorted(set(found.get(k, [])) | set(v))
    safe(lambda: repos.structures(box, net, p, found, text))
    safe(lambda: repos.archives(box, net, found, text, own))
    box.of()
    if back is None:
        back = reverse(net, [p])
    B = {d: "数据仓库登记了它是这篇论文的数据" for d in back.get(p["doi"], [])}
    for x in (meta(net, p["doi"]).get("relation") or {}).get("is-supplemented-by") or []:      # 期刊登记论文时写明的数据集
        d = doi_of(x.get("id")) if x.get("id-type") == "doi" else ""
        if d and not d.startswith(p["doi"]) and not d.startswith("10.2210/"):
            B.setdefault(d, "期刊登记论文时写明的数据集")
    W = {d: "期刊网页上给出的数据集，作者对得上" for d in box.more}      # 网页上的链接也可能是参考文献里别人的数据：要核对作者
    B = {(m.group(0).rstrip(".").lower() if m else d): h for d, h in B.items() for m in [REPO.match(d)]}      # 登记的有时是仓库里的单个文件：按整个条目取
    for r in [r for r in found["仓库"] if r in B] + [r for r in B if r not in found["仓库"]]:      # 论文里写的那个版本优先
        one_repo(box, net, r, B[r], strict=False)
    gather(box, net, text, found, "正文")
    for r in [r for r in W if r not in B]:
        one_repo(box, net, r, W[r], strict=True)
    S = clues.statement(text, 6000)
    for d in [d for d in dict.fromkeys(re.findall(r"\b10\.\d{4,9}/[^\s\"<>)\]，。；]+", " ".join(S))) for d in [d.rstrip(".,;:").lower()] if not REPO.match(d) and d != p["doi"]][:6]:
        one_repo(box, net, d, "数据声明里写着，作者对得上", strict=True)      # 声明里的 DOI，是不是数据集由登记机构说了算
    if not any(r.get("item") for r in box.rows) and not B:
        for d in safe(lambda: scholix(net, p)) or []:
            one_repo(box, net, d, "ScholeXplorer（论文和数据的对应表）里登记着，作者对得上", strict=True)
    if not (halt and halt()):                           # 附件、说明文件里写着的线索：再找一层，不往下钻
        box.read()
        known = {str(x).lower() for v in found.values() if isinstance(v, list) for x in v}
        for path, t in list(box.body.items()):
            F = ids([t]) if t and re.search(r"(?i)\.(pdf|docx?|txt|md|zip|xlsx)$|readme", path) else {}
            F = {k: [x for x in v if x.lower() not in known] for k, v in F.items() if isinstance(v, list)}
            known |= {x.lower() for v in F.values() for x in v}
            if any(F.values()):
                w = f"「{os.path.basename(path)}」"
                safe(lambda: repos.archives(box, net, {k: v for k, v in F.items() if k not in ("PDB", "EMDB", "EMPIAR", "临床试验登记")}, t, {}, w))
                box.of()
                gather(box, net, t, F, w, deep=True)
        box.read()
    p["avail"] = clues.statement(text)
    p["theirs"] = [x for x in dict.fromkeys(box.others) if x][:30]
    if not p["theirs"]:
        p.pop("theirs")
    if found.get("可索取"):
        p["ask"] = True
    now, on = {r.get("path") for r in box.rows}, lambda x: os.path.exists(os.path.join(folder, x))
    top = lambda x: os.path.dirname(x) if x.count(os.sep) > 1 and not any(str(y).startswith(os.path.dirname(x) + os.sep) for y in now) else x
    was = [r for r in was if r["path"] not in now and on(r["path"])] if not (halt and halt()) else []
    mate = lambda r: not r.get("item") and re.match(r"出版社|PMC|BioStudies|正文 PDF", r.get("src") or "")
    box.rows += [r for r in was if mate(r)]             # 期刊附件：这次是从别的来源拿的，以前那一套也还是这篇论文的
    p["stale"] = sorted({top(r["path"]) for r in was if not mate(r)} | {x for x in p.get("stale") or [] if x not in now and on(x)})      # 以前收的数据，这一次没有认定是这篇的：不替用户删，在 info.txt 里说一声
    if not p["stale"]:
        p.pop("stale")
    p.pop("html", None)
    getattr(net, "doing", {}).pop(p.get("n"), None)
    return box.rows
