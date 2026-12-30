# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""公用部分：路径、文字处理、联网（限速、重试、缓存、断点、大小熔断、识别人机验证）。"""
import errno, hashlib, html, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unicodedata, zipfile
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse
from store import Store

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 缓存、备份、专用浏览器都放在用户主目录，不往工具文件夹里写东西
HOME = os.environ.get("DAOPAPERDOWNLOAD_HOME") or os.path.join(os.path.expanduser("~"), ".daopaperdownload")
# 下到一半的、等着验真的文件都放在系统的临时文件夹里：结果文件夹里只放成品，用不着回头去删
TMP = os.path.join(tempfile.gettempdir(), "DaoPaperDownload")
MB = 1024 * 1024
try:                                                    # 版本号只写在 version.json 一处
    with open(os.path.join(ROOT, "version.json"), encoding="utf-8-sig") as _f:
        VERSION = json.load(_f)["version"]
except (OSError, ValueError, KeyError):
    VERSION = "0"
UA = "paper-fetch/1.0"                                  # 通用名字，不带用户和项目信息

# 只从正规来源取文件：下面这些分发未经授权论文的网站，搜到了也不用
PIRATE = re.compile(r"(?i)(^|\.)(sci-?hub|libgen|library-?genesis|annas-archive|z-?lib(rary)?|1lib|b-ok|booksc|bookfi|nexus-?stc)\b|(^|\.)sci-hub\.")
HUMAN = False                                           # 人机协同（自动开浏览器逐篇去下、要过验证时响铃）：太容易出错，停用了。代码都留着，要恢复就改成 True


def setup_console():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except Exception:
            pass


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:         # 用 dumps 一口气转好：边转边写的话，别的线程正好往里添东西会出错
        f.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=lambda o: sorted(o) if isinstance(o, (set, frozenset)) else str(o)))
    for k in range(6):                                  # Windows 上杀毒软件可能正占着旧文件，等一下再换
        try:
            return os.replace(tmp, path)
        except PermissionError:
            time.sleep(0.2 * (k + 1))
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def rm(path):
    """删掉自己的一个文件或空文件夹。删不掉就算了：文件正被占着，或者 AI 客户端把删除拦下了（WorkBuddy 会把删除改成进回收站，有时不成）。
    所以流程都不靠「删掉了」来判断；返回这个路径是不是已经不在了。"""
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            os.rmdir(path)
        else:
            os.remove(path)
    except (OSError, SystemExit):
        pass
    return not os.path.lexists(path)


def rmtree(path):
    """删掉自己的一个文件夹，连里面的东西。删不掉就算了，和 rm 一样；返回它是不是已经不在了。"""
    try:
        shutil.rmtree(path, ignore_errors=True)
    except (OSError, SystemExit):
        pass
    return not os.path.lexists(path)


def shift(src, dst):
    """把一个文件或整个文件夹改名搬到 dst。搬不动就留在原地，返回 False。两边不在同一个盘上的（用户把论文存在 D 盘，记录在 C 盘），先完整复制过去，成了才删原来的。"""
    for k in range(4):
        try:
            os.rename(src, dst)
            return True
        except PermissionError:                         # 里面有文件正被占着：等一下
            time.sleep(0.2 * (k + 1))
        except OSError as e:
            if e.errno == errno.EXDEV or getattr(e, "winerror", 0) == 17:
                return _carry(src, dst)
            break
    return False


def _carry(src, dst):
    part = f"{dst}.{os.getpid()}.part"
    try:
        (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, part)
        os.rename(part, dst)
    except (OSError, shutil.Error):
        rmtree(part) if os.path.isdir(part) else rm(part)
        return False
    rmtree(src) if os.path.isdir(src) else rm(src)
    return True


# ---------- 记录：进度、断点续传的数据、明细表。对用户没有用，所以不放在结果文件夹里，都存在用户主目录的「记录」下面，一个结果文件夹对应一份 ----------
KEPT = ("待核", "不是本人", "没下到正文", "不再单列")      # 记录里面放论文的几个文件夹
_MINE = re.compile(r"(状态|任务|进度|本轮|打听)\.json|停止|日志\.txt|结果\.txt|(论文清单|附件对账|清单对账|没下到|没收的记录)(_\d{6})?\.csv|.+\.tmp")
_SEEN, _ONE = set(), threading.RLock()


def rec(base, name=""):
    """这个结果文件夹的某一份记录放在哪里。"""
    return os.path.join(vault(base), name) if name else vault(base)


def vault(base):
    """这个结果文件夹的记录在哪里。平时按文件夹的路径找；文件夹搬了家、改了名、复制了一份，靠 Word 清单里写着的记录编号认回来；
    8.2 和更早的版本把记录放在结果文件夹的「_记录」里，碰到了就搬过来。"""
    top, base = os.path.join(HOME, "记录"), os.path.abspath(base)
    b = os.path.normcase(base)
    h = hashlib.sha1(b.encode("utf-8", "replace")).hexdigest()[:12]
    at = os.path.join(top, h + ".json")                 # 有这个文件，说明编号不是照路径算出来的
    k = (read_json(at) or {}).get("id") or h
    if (top, b, k) in _SEEN:
        return os.path.join(top, k)
    with _ONE:
        d, old = os.path.join(top, k), os.path.join(base, "_记录")
        has = lambda x: any(os.path.isfile(os.path.join(x, f)) for f in ("状态.json", "任务.json"))
        if has(old) and not has(d):
            _adopt(old, d)
        i = "" if has(old) else stamp(base)
        if i and i not in (k, (read_json(os.path.join(d, "位置.json")) or {}).get("from")) and has(os.path.join(top, i)):
            s = os.path.join(top, i)
            was = (read_json(os.path.join(s, "位置.json")) or {}).get("base") or ""
            if was and os.path.normcase(was) != b and stamp(was) == i:      # 原来那份还在：这是复制出来的，记录也复制一份，两边各管各的
                k = h if not os.path.exists(d) else f"{h}_{time.time_ns():x}"
                d, part = os.path.join(top, k), os.path.join(top, f"{k}.{os.getpid()}.part")
                shutil.copytree(s, part)
                os.rename(part, d)
                write_json(os.path.join(d, "位置.json"), {"base": base, "from": i})
            else:                                       # 搬了家、改了名
                k, d = i, s
                write_json(os.path.join(d, "位置.json"), {"base": base})
            write_json(at, {"id": k})
        if has(d):
            if not os.path.isfile(os.path.join(d, "位置.json")):
                write_json(os.path.join(d, "位置.json"), {"base": base})
            _SEEN.add((top, b, k))
        return d


def forget(base):
    """这个位置上的结果用户已经删掉了，现在从头来：不接着用以前的记录。那份记录留着，说不定是整个搬到别处去了。"""
    if os.path.exists(vault(base)):
        h = hashlib.sha1(os.path.normcase(os.path.abspath(base)).encode("utf-8", "replace")).hexdigest()[:12]
        write_json(os.path.join(HOME, "记录", h + ".json"), {"id": f"{h}_{time.time_ns():x}"})


def stamp(base):
    """结果文件夹里的 Word 清单上写着的记录编号。没有清单、读不出来返回空。"""
    try:
        for f in sorted(x for x in os.listdir(base) if x.endswith(".docx") and "下载清单" in x and not x.startswith("~")):
            try:
                with zipfile.ZipFile(os.path.join(base, f)) as z:
                    m = re.search(r"DaoPaperDownload:([0-9a-f]{12}(?:_[0-9a-f]+)?)<", z.read("docProps/core.xml").decode("utf-8", "replace"))
                if m:
                    return m[1]
            except (OSError, KeyError, ValueError, zipfile.BadZipFile):
                continue
    except OSError:
        pass
    return ""


def _adopt(old, d):
    """把「_记录」里这个工具自己的东西搬进 d。用户自己放在里面的不动；搬完空了，就把「_记录」去掉。「状态.json」最后搬：中途断了，下次从头再来。"""
    os.makedirs(d, exist_ok=True)
    L = [f for f in os.listdir(old) if f in KEPT or _MINE.fullmatch(f)]
    for f in sorted(L, key=lambda f: (f == "状态.json", f == "任务.json")):
        a, b = os.path.join(old, f), os.path.join(d, f)
        if os.path.isdir(a) and os.path.isdir(b):       # 上次搬到一半：剩下的一个一个搬
            for x in os.listdir(a):
                os.path.exists(os.path.join(b, x)) or shift(os.path.join(a, x), os.path.join(b, x))
            rm(a)
        elif not os.path.exists(b) and not shift(a, b) and f.endswith(".json"):
            shutil.copyfile(a, b)                       # 搬不动（被别的程序占着）：先复制一份用着
        elif f.endswith(".tmp"):
            rm(b)
    if not os.listdir(old):
        rm(old)


def move(src, dst):
    """把文件搬到 dst，原来有就盖掉。两边不在同一个盘上时改成复制。"""
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    for k in range(4):
        try:
            return os.replace(src, dst)
        except PermissionError:                         # 杀毒软件正占着：等一下
            time.sleep(0.2 * (k + 1))
        except OSError:
            break
    shutil.copyfile(src, dst)
    rm(src)


def write_csv(path, head, rows):
    import csv
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    for q in (path, path[:-4] + time.strftime("_%H%M%S.csv")):     # 用户正用 Excel 开着它：另存一份
        try:
            with open(q, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(head)
                w.writerows(rows)
            return q
        except PermissionError:
            continue


# ---------- 文字 ----------
def plain(s):
    """去掉题目里的 HTML / MathML 标签和多余空白。"""
    s = html.unescape(re.sub(r"</?[a-zA-Z][^<>]*>", "", html.unescape(str(s or ""))))
    return re.sub(r"\s+", " ", s).strip()


def flat(s):
    """只留字母、数字、汉字，用来比较题目。"""
    s = unicodedata.normalize("NFKD", plain(s)).lower()
    return re.sub(r"[^a-z0-9\u0370-\u03ff\u4e00-\u9fff]+", "", s)


def words(s, least=2):
    s = unicodedata.normalize("NFKD", plain(s)).lower()
    return [w for w in re.findall(r"[a-z0-9\u4e00-\u9fff]+", "".join(c for c in s if not unicodedata.combining(c))) if len(w) >= least]


def doi_of(s):
    """从网址或文字里取出规范的 DOI（小写），取不到返回空。"""
    m = re.search(r"10\.\d{4,9}/[^\s\"<>]+", str(s or ""), re.I)
    return re.sub(r"[.,;:)\]}'’”]+$", "", m.group(0)).lower() if m else ""


def size_text(n):
    return f"{n / MB / 1024:.1f}GB" if n >= 1024 * MB else f"{n / MB:.1f}MB" if n >= MB / 10 else f"{max(1, round(n / 1024))}KB"


def cut(s, limit, size=190):
    """截到 limit 个字以内，尽量断在两个词之间。size：最多多少字节（苹果电脑、Linux 的文件名按字节算，一个汉字占 3 个）。"""
    if len(s) > limit:
        a = s[:limit]
        s = a.rsplit(" ", 1)[0] if s[limit] != " " and " " in a[limit // 2:] else a
    while len(s.encode("utf-8")) > size:
        s = s[:-1]
    return s.strip(" .-").rstrip(" ,;-(（[")


def safe_name(title, limit=150):
    """论文题目 → Windows 也能用的文件夹名、文件名。"""
    s = plain(title)
    for a, b in ((r"\s*[:：]\s*", " - "), (r"[/\\|]", "-"), (r"[\"“”]", "'"), (r"[?*<>\x00-\x1f]", "")):
        s = re.sub(a, b, s)
    return cut(re.sub(r"\s+", " ", s).strip(" ."), limit) or "无题目"


# ---------- 后台进程 ----------
KIDS = {}                                               # 这个进程自己起的后台进程：进程号 → Popen


def alive(pid):
    """这个进程还在不在。Windows 上不能用 os.kill(pid, 0)：那会把它杀掉。"""
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if pid in KIDS:                                     # 自己起的进程：直接问（在 macOS、Linux 上，结束了却没人收的子进程用下面的办法看还像活着）
        return KIDS[pid].poll() is None
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000 | 0x100000, False, pid)      # 只查询、只等待，不要别的权限
        if not h:
            return False
        try:
            return k.WaitForSingleObject(ctypes.c_void_p(h), 0) == 0x102     # 等不到它结束 = 还在跑
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def spawn(args, log=None, gui=False):
    """另起一个独立的进程：这条命令结束、AI 工具的这一次调用结束，它都接着跑。返回进程号；起不来返回 0。"""
    exe = sys.executable
    if gui and os.name == "nt":                          # 带窗口的用 pythonw，不会多出一个黑框
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        exe = w if os.path.exists(w) else exe
    os.makedirs(HOME, exist_ok=True)
    out = subprocess.DEVNULL
    try:
        if log:
            os.makedirs(os.path.dirname(log), exist_ok=True)
            out = open(log, "wb" if os.path.exists(log) and os.path.getsize(log) > 2 * MB else "ab")      # 太长了就从头写，不去删它
        kw = dict(stdin=subprocess.DEVNULL, stdout=out, stderr=out, cwd=HOME, close_fds=True, env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1"))
        if os.name == "nt":
            # 用「不显示窗口」，不能用「不带控制台」（0x8）：虚拟环境里的 python.exe 会再起一个 Python，没有控制台的话，Windows 会给它弹出一个黑窗口
            for flags in (0x08000000 | 0x00000200 | 0x01000000, 0x08000000 | 0x00000200):       # 自成一组；能脱离 AI 工具的进程组就脱离
                try:
                    p = subprocess.Popen([exe] + list(args), creationflags=flags, **kw)
                    break
                except OSError:
                    p = None
            if p is None:
                return 0
        else:
            p = subprocess.Popen([exe] + list(args), start_new_session=True, **kw)
        KIDS[p.pid] = p
        return p.pid
    except (OSError, ValueError):
        return 0
    finally:
        if log and out is not subprocess.DEVNULL:
            out.close()


def minutes(sec):
    return f"{max(0, sec) / 60:.1f}".rstrip("0").rstrip(".") or "0"


def titled(name):
    """主文件夹、清单标题的叫法：「某某的论文」。名字本身就是论文、文献、综述的，不再重复一遍。"""
    return name if name.endswith(("论文", "文献", "综述")) else name + "的论文"


def brief(s, n):
    """截短到 n 个字宽，一个汉字算两个：进度小窗一行的宽度有限。"""
    w = 0
    for i, c in enumerate(s):
        w += 2 if ord(c) > 0x2E80 else 1
        if w > n:
            return s[:i].rstrip() + "…"
    return s


def progress_line(d, now=None):
    """给用户看的一句进度。进度小窗每 2 秒读一次，wait 命令返回时也打印这一句。"""
    now = now or time.time()
    m, st, mode = minutes(now - d.get("t0", now)), d.get("state"), d.get("mode")
    if st == "排队":
        return f"排队中：前面还有 {d.get('ahead', 1)} 个任务，轮到后自动开始"
    if st == "完成":
        return "已经结束：" + (d.get("msg") or "")
    if st == "出错":
        return "出错停下了：" + (d.get("msg") or "")
    if mode == "plan":
        return f"正在列出论文目录，用时{m}分钟。{d.get('msg') or ''}"
    if not d.get("total"):
        return f"正在准备，用时{m}分钟。{d.get('msg') or ''}"
    title = d.get("title") or d.get("msg") or ""
    if title.startswith("（") and title.endswith("）"):   # 这会儿不是在下某一篇：括号里是正在做的事
        title = title[1:-1]
    head = "人机协同 第{k}篇，已经拿到{got}篇" if mode == "human" else "正在下载 第{k}篇，已经下载{got}篇"
    return (head + "，总共{total}篇，用时{m}分钟。正在处理：{title}{busy}").format(k=min(d.get("k", 0) or 1, d["total"]), got=d.get("got", 0), total=d["total"], m=m, title=title[:110], busy=f"（正在收 {d['busy']}）" if d.get("busy") else "")


# ---------- 密钥（全部可选，没有也能用） ----------
def key(name):
    v = os.environ.get(name, "").strip()
    if not v:
        try:
            with open(os.path.join(HOME, "密钥.txt"), encoding="utf-8-sig") as f:
                v = dict(x.strip().split("=", 1) for x in f if "=" in x and not x.startswith("#")).get(name, "").strip()
        except (OSError, ValueError):
            pass
    return v


# ---------- 联网 ----------
WALL = re.compile(r"(?i)just a moment|cf-chl|challenge-platform|captcha|verify(ing)? (that )?you are (a )?human|are you a robot|unusual traffic|abnormal network traffic|px-block|enable javascript and cookies to continue|access denied|within\.website/x/|making sure you.{1,8}re not a bot")
PAID = re.compile(r"https://api\.openalex\.org/\w+")    # OpenAlex 里花额度的查询：列表和搜索。按编号取一条、按名字联想都不花额度
#            同时几个, 两次之间隔几秒
LIMITS = {"europepmc.org": (2, 2), "s3.amazonaws.com": (6, 0), "api.openalex.org": (4, .12), "content.openalex.org": (4, .1), "www.ebi.ac.uk": (4, .1), "files.wwpdb.org": (4, .1),
          "files.rcsb.org": (4, .1), "data.rcsb.org": (4, .1), "search.rcsb.org": (2, .2), "api.crossref.org": (1, 1.05), "api.crossref.org#doi": (1, .21), "api.semanticscholar.org": (1, 1.1),
          "export.arxiv.org": (1, 3.1), "arxiv.org": (1, 3.1), "pub.orcid.org": (2, .2), "api.core.ac.uk": (1, 6), "api.openaire.eu": (1, 1), "api.datacite.org": (2, .5),
          "api.search.brave.com": (1, 1.1), "api.github.com": (1, 1), "api.wiley.com": (1, 10), "api.elsevier.com": (1, 1), "archive.org": (1, 1.5), "web.archive.org": (1, 3),
          "ars.els-cdn.com": (3, .15), "static-content.springer.com": (4, .2), "ftp.ebi.ac.uk": (4, .1), "ftp.ebi.ac.uk:80": (4, .1), "ndownloader.figshare.com": (3, .2), "cdn.elifesciences.org": (3, .2), "api.elifesciences.org": (2, .2),
          "doi.org": (4, .2), "zenodo.org": (2, .5), "api.figshare.com": (2, .5), "www.wikidata.org": (2, .3), "api.ror.org": (2, .2),
          "codeload.github.com": (3, .3), "github.com": (2, .5), "media.githubusercontent.com": (3, .3), "gitlab.com": (2, .5), "huggingface.co": (3, .2), "api.osf.io": (2, .4), "osf.io": (2, .4), "files.osf.io": (2, .4), "data.mendeley.com": (2, .4), "prod-dcd-datasets-cache-zipfiles.s3.eu-west-1.amazonaws.com": (3, .1),
          "doi.pangaea.de": (2, .4), "store.pangaea.de": (2, .4), "ftp.sra.ebi.ac.uk": (3, .1), "ftp.pride.ebi.ac.uk": (3, .1), "ftp.ncbi.nlm.nih.gov": (3, .2), "www.easyscholar.cc": (1, .6), "bmrb.io": (2, .3), "www.sasbdb.org": (2, .3),
          "api.gbif.org": (2, .4), "raw.githubusercontent.com": (3, 0), "fastly.jsdelivr.net": (3, 0), "cdn.jsdelivr.net": (3, 0), "ieeexplore.ieee.org": (1, 2)}


POLITE = {"api.crossref.org": (3, .35), "api.crossref.org#doi": (3, .11)}      # 用户自己填了邮箱的：Crossref 有一条专门的快车道
NAP, LONG = 300, 7200                                   # 连着被说「请求太多」的网站：先歇 5 分钟；歇完还这样就加倍，最多 2 小时


def lane(url):
    """一个网站里的一类地址：link.springer.com/content。503 常常只是这一类停了：Springer 停过 PDF 下载，文章网页照样能开。"""
    u = urlparse(url)
    s = u.path.strip("/").split("/")
    return u.netloc.lower() + ("/" + s[0]) * (len(s) > 1)


def after(r):
    """网站说过多少秒再来（Retry-After）。没说是 0。"""
    v = r.headers.get("Retry-After") or ""
    try:
        return max(0., float(v))
    except ValueError:
        pass
    try:
        return max(0., parsedate_to_datetime(v).timestamp() - time.time())
    except (TypeError, ValueError, IndexError, OverflowError):
        return 0.


def prefix(url):
    """https://doi.org/10.1103/xxx → 10.1103。不是 doi.org 的返回空。"""
    m = re.match(r"(?i)https?://(?:dx\.)?doi\.org/(10\.\d+)/", url)
    return m.group(1) if m else ""


class Net:
    """所有联网都从这里走。同一网站排队，不同网站并行；查过的记在本机，不重复问；临时断线自动重试；
    碰到人机验证就停用这个网站，绝不硬闯；网站说请求太多，先放慢，还不行就让它歇一阵，歇完只试一次。"""

    def __init__(self, cache=True, timeout=30):
        import requests
        from requests.adapters import HTTPAdapter
        self.rq, self.timeout, self.cache = requests, timeout, os.path.join(HOME, "缓存") if cache else None
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        for p in ("https://", "http://"):
            self.s.mount(p, HTTPAdapter(pool_connections=64, pool_maxsize=16))
        self.lock, self.sem, self.last = threading.Lock(), {}, {}
        self.total = threading.BoundedSemaphore(10)     # 总连接数：代理软件扛不住太多同时握手
        self.doing = {}                                 # {论文编号: 正在收它的哪一套数据}，进度里显示
        self.wall, self.strike, self.down = {}, {}, {}  # 要人机验证的网站、连续失败次数、连不上的网站
        self.store = Store(os.path.join(HOME, "账本.sqlite3")) if cache else None
        self.slow, self.hot, self.took = {}, {}, {}     # 放慢几倍、连着几次说太多、从这个网站下了几个文件
        self.rest, self.look = self.store.rests() if cache else {}, time.time()      # 正在歇着的网站：{网站: (歇到几点, 连着第几次)}
        self.home, self.hits = {}, {}                   # DOI 前缀 → 哪家出版社的网站；这个前缀碰上过几次验证
        self.lead = {}                                  # doi.org 把哪个 DOI 前缀转到哪家出版社：那家连不上时，同前缀的先跳过，不逐篇干等
        self.alive = set()                              # 这次运行里连通过的网站
        self.quota, self.broke, self.busy = None, "", ""      # OpenAlex 剩余额度；额度用完了、暂时停了搜索时，这里写着什么时候恢复
        d = self.store.note(self.purse())[1] if cache else None
        if d and d["until"] > time.time():              # 上一条命令看到的额度还剩多少（免费额度按网络算，换了网络会不一样，所以只当参考）
            self.quota = d["left"]
        self.stop = None                                # 下载任务给的：stop() 为真 = 用户叫停了。之后不再发新的请求，下到一半的文件先放下，好让任务几秒钟内收尾

    def _gate(self, host):
        """同时几个、隔几秒。没写在表里的多半是出版社：一次一个，从同一家下得越多隔得越久，免得学校的网络被它封掉。"""
        n, gap = POLITE[host] if host in POLITE and key("CROSSREF_EMAIL") else LIMITS.get(host) or (1, min(5, 1 + self.took.get(host, 0) // 50))
        slow = self.slow.get(host.split("#")[0], 1)
        if slow > 1:
            gap = max(gap, min(10, max(gap, .2) * slow))
        with self.lock:
            return self.sem.setdefault(host, threading.BoundedSemaphore(n)), gap

    @staticmethod
    def purse():
        """账本里记 OpenAlex 额度的那一条：有密钥的和没密钥的分开记。"""
        k = key("OPENALEX_API_KEY")
        return "OpenAlex" + (":" + hashlib.sha1(k.encode()).hexdigest()[:8] if k else "")

    def cool(self, host, r):
        """这个网站（或者它的一类地址，见 lane）说请求太多：以后隔久一点再问；隔开重试了几次还这样，就让它歇着，不硬撞。返回是不是歇下了。"""
        now, ask, h = time.time(), after(r), host.split("/")[0]
        with self.lock:
            self.slow[h] = min(16, self.slow.get(h, 1) * 2)
            n, t = self.hot.get(host, (0, 0))
            if now - t > 1.5:                           # 几个线程同时撞上的只算一次
                n += 1
                self.hot[host] = n, now
            again = host in self.rest and now - self.rest[host][0] < 1800      # 刚歇完，一试还是不行
            if not again and ask <= 90 and n < (8 if "semanticscholar" in host else 4):      # Semantic Scholar 没有密钥的人共用一份额度，本来就常说太多
                return False
            k = self.rest[host][1] + 1 if again else 1
            if self.rest.get(host, (0,))[0] > now:      # 别的线程刚刚让它歇下
                return True
            self.rest[host] = (now + min(LONG, max(ask, NAP * 2 ** (k - 1))), k)
            self.hot.pop(host, None)
        if self.store:
            self.store.rest(host, *self.rest[host])
        return True

    def warm(self, host):
        """它好了：慢慢恢复原来的速度。"""
        if host in self.slow or host in self.hot or host in self.rest:
            with self.lock:
                self.hot.pop(host, None)
                s = self.slow.get(host, 1) * .7
                self.slow.pop(host, None) if s <= 1 else self.slow.update({host: s})
                was = self.rest.pop(host, None)
            if was and self.store:
                self.store.rest(host)

    def resting(self, host):
        """正在歇着的，返回一句话；没有返回空。"""
        if self.store and time.time() - self.look > 60:      # 别的命令、后台任务刚发现的，也算
            self.look = time.time()
            for h, v in self.store.rests().items():
                if v[0] > self.rest.get(h, (0,))[0]:
                    self.rest[h] = v
        t = self.rest.get(host, (0,))[0] if host else 0
        return f"暂时停用到 {time.strftime('%H:%M', time.localtime(t))}（它说{'这会儿不能下载' if '/' in host else '请求太多'}）" if t > time.time() else ""

    def notes(self, all=True):
        """现在有哪些网站停着：一句给用户看的话，没有就是空。all：连要人机验证的一起说。"""
        L = [f"{h} {self.resting(h)}" for h in list(self.rest) if self.resting(h)] + [x for x in (self.broke or self.busy,) if x]
        n = sum(w == "要人机验证" for w in list(self.wall.values())) if all else 0
        return "；".join(L + [f"{n} 个网站要过人机验证，脚本不再去访问"] * bool(n))

    @staticmethod
    def over(sec):
        h = max(0, int(sec)) // 60
        return f"OpenAlex（论文库）今天的免费额度用完了，约 {h // 60} 小时 {h % 60} 分后恢复"

    def thrift(self):
        """额度快用完时提醒 AI 省着用。还多就返回空。"""
        left = int(float(self.quota)) if self.quota is not None else 9999
        return f"OpenAlex（论文库）今天的免费额度只剩 {left} 次：不要换着写法反复查，把已经查到的用好。" + ("" if key("OPENALEX_API_KEY") else "想多一些，可以让用户去 openalex.org 免费申请一个密钥（一天约 10000 次）。") if 10 <= left < 250 else ""

    def _pause(self, host, gap):
        with self.lock:                                 # 先占好自己的时间点，再睡，几个线程不会撞在一起
            t = max(time.time(), self.last.get(host, 0) + gap)
            self.last[host] = t
        if t > time.time():
            time.sleep(t - time.time())

    @staticmethod
    def spent(r):
        """OpenAlex 今天的免费额度用完了（不是一时问得太快）。"""
        left = str(r.headers.get("X-RateLimit-Remaining", "")).split(".")[0]
        return r.status_code == 429 and "api.openalex.org" in r.url and left.isdigit() and int(left) < 10

    def trouble(self):
        """OpenAlex 刚才没查成，是为什么。"""
        w = self.resting("api.openalex.org")
        return self.broke or self.busy or (f"OpenAlex（论文库）{w}" if w else "连不上 OpenAlex（论文库）")

    def dead(self, url):
        h, p, k = urlparse(url).netloc.lower(), prefix(url), lane(url)
        return self.wall.get(h) or self.wall.get(k) or self.resting(k) or self.down.get(h) or self.down.get(self.lead.get(p)) or p and self.hits.get(p, 0) > 1 and self.wall.get(self.home.get(p)) or self.resting(h) or p and self.resting(self.home.get(p)) or ""

    def request(self, url, tries=4, timeout=None, method=None, **kw):
        """返回 Response；连不上返回 None。"""
        host = urlparse(url).netloc.lower()
        if self.dead(url):
            return None
        gate = host + "#doi" if "api.crossref.org/works/" in url else self.home.get(prefix(url)) or host      # Crossref：按 DOI 取一条的额度比搜索宽 5 倍；doi.org 转到同一家出版社的，在那一家排队
        r = None
        for a in range(tries):
            wait = 0
            sem, gap = self._gate(gate)
            with sem:
                if self.dead(url) or self.stop and self.stop():       # 排队的时候，前面的人已经发现它不通；或者用户叫停了
                    return None
                self._pause(gate, gap)
                t0 = time.time()
                try:
                    with self.total:
                        r = self.s.request(method or ("POST" if kw.get("json") is not None else "GET"), url, timeout=(10, timeout or self.timeout), **kw)
                    last = urlparse(r.url).netloc.lower()
                    self.strike[host, "net"] = self.strike[last, "net"] = 0
                    self.alive.add(host)
                    if prefix(url) and last != host:
                        self.home[prefix(url)] = last
                    if r.headers.get("cf-mitigated"):   # 有的网站（IOP）把人机验证写成 429：歇多久都没用，不等也不再试
                        return r
                    many = r.status_code == 429 and not self.spent(r)
                    if many or r.status_code == 503 and after(r):
                        if self.cool(last if many else lane(r.url), r):      # 已经让它歇下了：这一次不再重试
                            return r
                    elif r.status_code < 500:
                        for k in {last, lane(r.url)}:
                            self.warm(k)
                    if r.status_code in (429, 500, 502, 503, 504) and a < (1 if r.status_code == 500 or host == "api.openalex.org" and r.status_code == 429 else tries - 1) and not (r.status_code == 503 and "text/html" in r.headers.get("Content-Type", "")) and not self.spent(r):
                        wait = min(60 if host == "api.openalex.org" else 30, max(after(r), 2 * (a + 1)))
                        r.close()
                except (self.rq.RequestException, OSError) as e:
                    r, wait = None, 1 + a               # 白等好几秒的算重一点：3 次就跳过；一碰就断的多半是代理抖动，8 次才跳过
                    bad = urlparse(getattr(getattr(e, "request", None), "url", None) or url).netloc.lower()      # 跳转以后才断的，算在跳过去的那个网站头上，不连累 doi.org
                    if bad != host and prefix(url):
                        self.lead[prefix(url)] = bad
                    n = self.strike[bad, "net"] = self.strike.get((bad, "net"), 0) + (3 if time.time() - t0 > 3 else 1)
                    if n >= 8:                          # 连着都连不上：这一轮先跳过它
                        self.down[bad] = "连不上"
                        return None
            if not wait:
                break
            end = time.time() + wait if a < tries - 1 else 0
            while time.time() < end and not (self.stop and self.stop()):
                time.sleep(min(.5, max(0, end - time.time())))
        return r

    def json(self, url, params=None, data=None, days=7, headers=None, tries=4, timeout=None, gone=None):
        """取 JSON。days 天以内问过的，直接用记在本机的那一份。失败返回 None；网站说没有这一条，返回 gone（要分清「没有」和「没查成」的，给它一个 {}）。"""
        q = dict(params or {})
        raw = url + "?" + json.dumps(q, sort_keys=True, ensure_ascii=False) + (json.dumps(data, sort_keys=True) if data is not None else "")
        k = hashlib.sha1(raw.encode()).hexdigest()[:24]
        c = self.known(k, days)
        if c is not None:
            return gone if c["v"] is None else c["v"]
        if self.broke and PAID.fullmatch(url):          # 今天的额度用完了：花额度的不再问，不花额度的照常
            return None
        if "api.openalex.org" in url and key("OPENALEX_API_KEY"):
            q["api_key"] = key("OPENALEX_API_KEY")
        if "api.crossref.org" in url and key("CROSSREF_EMAIL"):      # 用户自己填了邮箱的才带；没填就不带
            q["mailto"] = key("CROSSREF_EMAIL")
        r = self.request(url, params=q, headers=dict({"Accept": "application/json"}, **(headers or {})), tries=tries, timeout=timeout, **({"json": data} if data is not None else {}))
        if r is None:
            return None
        if "api.openalex.org" in url:
            self.quota = r.headers.get("X-RateLimit-Remaining", self.quota)
            left, sec = str(r.headers.get("X-RateLimit-Remaining", "")).split(".")[0], float(r.headers.get("X-RateLimit-Reset") or 0)
            if self.store and left.isdigit() and sec:   # 记下来：下一条命令一开始就知道还剩多少
                self.store.note(self.purse(), dict(left=int(left), until=time.time() + sec))
            if self.spent(r):
                self.broke = self.over(sec)
            elif r.status_code == 429:
                self.busy = "OpenAlex（论文库）现在太忙，暂时停了搜索，一般几分钟后恢复"
            elif r.status_code in (400, 401, 403):
                self.busy = f"OpenAlex（论文库）没有接受这次查询（代码 {r.status_code}，可能是它改了规定）"
            elif r.ok:
                self.busy = ""
        if r.status_code not in (200, 404):
            return None
        try:
            v = r.json() if r.status_code == 200 else None
        except ValueError:
            return None
        if v is not None or r.status_code == 404:
            self.learn(k, {"v": v})
        return gone if v is None else v

    def known(self, k, days):
        """记在本机的结果 {"v": …}；没有、过期了返回 None。「没有这一条」只记 3 天：新论文可能过几天就有了。"""
        if not self.cache:
            return None
        c = self.store.get(k, days)
        if c is None:                                   # 8.0 和更早的版本，一条存一个文件；账本打不开时也这样存
            f = os.path.join(self.cache, k + ".json")
            try:
                t = os.path.getmtime(f)
            except OSError:
                return None
            v = read_json(f)
            if not isinstance(v, dict) or not ("v" in v or "t" in v) or time.time() - t > days * 86400:
                return None
            self.store.put(k, v, t)
            c = time.time() - t, v
        return None if c[1].get("v", 0) is None and c[0] > 3 * 86400 else c[1]

    def learn(self, k, v):
        if self.cache and not self.store.put(k, v):
            try:
                write_json(os.path.join(self.cache, k + ".json"), v)
            except OSError:
                pass

    def text(self, url, params=None, tries=3, limit=6_000_000, days=0, timeout=None):
        """取网页文字，返回 (文字, 最后的网址)。失败返回 ('', 原因)。days：几天以内取过的直接用（只给不常变的网页写）。"""
        k = "t" + hashlib.sha1((url + json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()[:24] if days else ""
        c = self.known(k, days) if k else None
        if c:
            return c["t"], c["u"]
        if self.dead(url):
            return "", self.dead(url)
        r = self.request(url, params=params, tries=tries, timeout=timeout, stream=True, headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
        if r is None:
            return "", self.dead(url) or "连不上"
        try:
            b = b""
            for c in r.iter_content(65536):
                b += c
                if len(b) > limit:
                    break
        except (self.rq.RequestException, OSError):
            return "", "读取中断"
        finally:
            r.close()
        t = b.decode(r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else "utf-8", "replace")
        why = self.judge(r, t)
        if k and t and not why:
            self.learn(k, {"t": t, "u": r.url})
        return ("", why) if why else (t, r.url)

    def judge(self, r, body=""):
        """网站是不是在要人机验证 / 拒绝脚本。是就停用它，返回原因。"""
        h, st = urlparse(r.url).netloc.lower(), r.status_code
        if st < 400 and not (len(body) < 60000 and re.search(r"(?i)<title>\s*(just a moment|attention required|are you a robot|client challenge)", body)):
            self.strike[h, "no"] = 0
            return ""
        if st == 404 or st == 410:
            return f"没有这个页面（{st}）"
        if st == 418:                                   # 明说了不接待脚本（IEEE 就是这样）：这一轮不再去敲门
            self.wall[h] = "网站拒绝脚本访问"
            return self.wall[h]
        if r.headers.get("cf-mitigated") or st < 400 or (st in (403, 429, 503) and WALL.search(body[:60000])):
            p = prefix(r.history[0].url) if getattr(r, "history", None) else ""
            if p:                                       # 从 doi.org 转过来的：同一个前缀碰上两次，后面的就不再去撞
                self.hits[p] = self.hits.get(p, 0) + 1
            self.wall[h] = "要人机验证" if st != 503 else "网站暂时打不开"      # 503：网站自己出了故障，或者不让这个网络进（Springer Nature 就是这样，用浏览器打开也是 503）
            return self.wall[h]
        k = lane(r.url) if st == 503 else h
        nap = self.resting(h) or self.resting(k)
        if st == 429 or nap:                            # 请求太多：放慢、歇着，由 cool 管。都是暂时的，后面几轮还会再试
            return nap or "网站暂时说请求太多（429）"
        n = self.strike[k, "no"] = self.strike.get((k, "no"), 0) + 1
        if n >= 3 and st in (401, 403, 503):
            self.wall[k] = "网站拒绝脚本访问"
        return f"网站拒绝（{st}）" if st in (401, 402, 403) else f"网站故障（{st}）"

    def size(self, url):
        """文件多大（字节）。问不到返回 None。"""
        r = self.request(url, method="HEAD", tries=3, allow_redirects=True)
        if r is not None and r.ok and r.headers.get("Content-Length", "").isdigit() and not r.headers.get("Content-Encoding"):
            return int(r.headers["Content-Length"])
        r = self.request(url, tries=2, stream=True, headers={"Range": "bytes=0-0"})
        if r is None:
            return None
        m = re.search(r"/(\d+)$", r.headers.get("Content-Range", ""))
        r.close()
        return int(m.group(1)) if m else None

    def save(self, url, path, limit, headers=None, tries=3, pdf=False, same=None):
        """下载到 path。返回 (结果, 说明)：结果是 '好'、'太大'、'重复'、'网页'、'失败'。边下边数，到上限立刻停。
        path 可以是函数：网站回应以后才知道文件叫什么，path(回应) 给出存到哪里。same(大小, 回应) 为真：手上已经有这个文件，不下了。"""
        why = ""
        part = os.path.join(TMP, "下载中", f"{hashlib.sha1((url if callable(path) else os.path.abspath(path)).encode()).hexdigest()[:16]}-{os.getpid()}-{threading.get_ident()}.part")
        os.makedirs(os.path.dirname(part), exist_ok=True)
        for a in range(tries):
            if self.dead(url):
                return "失败", self.dead(url)
            r = self.request(url, tries=3, stream=True, headers=headers, timeout=60)
            if r is None:
                return "失败", self.dead(url) or "连不上"
            t0 = time.time()
            try:
                want = int(r.headers["Content-Length"]) if r.headers.get("Content-Length", "").isdigit() and not r.headers.get("Content-Encoding") else None
                if r.ok and want and want > limit:
                    return "太大", want
                if r.ok and same and same(want, r):
                    return "重复", want
                got, it = 0, r.iter_content(65536)
                first = next(it, b"")
                ct = r.headers.get("Content-Type", "").lower()
                if not r.ok or (pdf and b"%PDF-" not in first[:1024]) or (not pdf and "text/html" in ct and first.lstrip(b"\xef\xbb\xbf \t\r\n")[:1] == b"<"):
                    for c in it:
                        first += c
                        if len(first) > 3_000_000:
                            break
                    body = first.decode("utf-8", "replace")
                    why = self.judge(r, body)
                    return ("失败", why) if why else ("网页", (body, r.url))
                self.strike[urlparse(r.url).netloc.lower(), "no"] = 0
                with open(part, "wb") as f:                     # 先写在临时文件夹里，完整了才搬到位：没下成的不会在结果文件夹里留下空文件夹和半截文件
                    while first:
                        got += len(first)
                        if got > limit:
                            break
                        f.write(first)
                        if self.stop and self.stop():   # 用户叫停了：这个文件先放下，下次接着下
                            why = "按要求停下，没下完"
                            break
                        first = next(it, b"")
                        if time.time() - t0 > 90 and got < (40000 if pdf else 15000) * (time.time() - t0):      # 一直太慢：先放下，下一轮再试，不占着位置
                            why = "太慢，下载中断"
                            break
                if got > limit:
                    rm(part)
                    return "太大", want
                if why in ("太慢，下载中断", "按要求停下，没下完"):
                    rm(part)
                    return "失败", why
                if want and got != want:
                    why = "没下完整"
                    continue
                move(part, path(r) if callable(path) else path)
                h = urlparse(r.url).netloc.lower()
                self.took[h] = self.took.get(h, 0) + 1
                return "好", got
            except (self.rq.RequestException, OSError) as e:
                why = "下载中断" if not isinstance(e, PermissionError) else "写不进文件"
                time.sleep(1 + a)
            finally:
                r.close()
        rm(part)
        return "失败", why or "下载中断"

    def fresh(self):
        """新一轮重试前，把「暂时连不上」清零；要人机验证的不清。"""
        self.down.clear()
        self.strike.clear()
        for h in [h for h, w in self.wall.items() if w != "要人机验证"]:
            self.wall.pop(h)
