# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""DaoPaperDownload —— 下载、安装、自检。

  python install.py                 装依赖、自检，把技能登记到本机的 AI 客户端里
  python install.py --no-register   只装依赖、自检，不登记技能
  python install.py --check         只自检
  python install.py --refresh       只更新已经登记过的技能

只有这一个文件也能装：它先把整个工具下载到用户主目录下的 DaoPaperDownload 文件夹，再接着装。
网速慢也能装完：一次最多等 100 秒，没装完会打印【还没装完】，再运行一次同一条命令就接着装，下好的不会重下。

只用 pip 安装 requirements.txt 里的公开包。登记技能只是在 Claude Code、Codex、Antigravity、WorkBuddy 的技能目录里
各写一份 SKILL.md（里面写着本工具的绝对路径），不改其他任何设置。"""
import sys
sys.dont_write_bytecode = True
import collections, functools, gzip, hashlib, http.client, importlib, io, json, os, posixpath, re, shutil, ssl, subprocess, sysconfig, threading, time, urllib.error, urllib.parse, urllib.request, zipfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "daopaperdownload"
REPO, BRANCH = "DaokedaoScience/DaoPaperDownload", "main"
UA = "paper-fetch/1.0"                                  # 通用名字，不带用户和项目信息
HOME = os.environ.get("DAOPAPERDOWNLOAD_HOME") or os.path.join(os.path.expanduser("~"), ".daopaperdownload")
KEEP = os.path.join(HOME, "更新", "半成品")              # 下到了、核对过的文件先存在这里，断了下次接着下
ENV = os.path.join(HOME, "python")                      # 系统的 Python 不让直接装包时，在这里单独建一个环境
JOB, LOG = os.path.join(HOME, "安装", "进度.json"), os.path.join(HOME, "安装", "日志.txt")
# 同一份文件的几个入口：GitHub 自己的，和 jsDelivr（公开的镜像）的几个域名。国内常常连不上 GitHub，哪个通就用哪个。
# 作者以后在国内建了镜像仓库，把它的「原始文件」地址加在 RAW 里就行
RAW = [f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/"] + [f"https://{h}.jsdelivr.net/gh/{REPO}@{BRANCH}/" for h in ("cdn", "fastly", "gcore", "testingcf")]
API = f"https://api.github.com/repos/{REPO}/contents/version.json?ref={BRANCH}"
ZIPS = [f"https://codeload.github.com/{REPO}/zip/refs/heads/{BRANCH}", f"https://api.github.com/repos/{REPO}/zipball/{BRANCH}"]
PYPI = ["https://pypi.org/simple", "https://mirrors.aliyun.com/pypi/simple", "https://mirrors.cloud.tencent.com/pypi/simple", "https://pypi.tuna.tsinghua.edu.cn/simple", "https://mirrors.ustc.edu.cn/pypi/simple"]
DOCS = ("README.md", "LICENSE", "NOTICE")              # 说明文件：有就一起更新，不核对（作者常在网页上直接改）
HIDE = dict(creationflags=0x08000000) if os.name == "nt" else {}       # 后台进程再起别的程序时，不要闪出黑框
CHILD = {}                                              # 起 pip、自检这些程序时用的参数。后台进程里由 behind() 设好
# (客户端, 认得出它装没装的目录, 技能目录)，都在用户主目录下
PLACES = (("Claude Code", ".claude", ".claude/skills"),
          ("Codex、Antigravity（通用目录）", ".agents", ".agents/skills"),
          ("Codex（旧版目录）", ".codex", ".codex/skills"),
          ("Antigravity", ".gemini/config", ".gemini/config/skills"),
          ("Antigravity（旧版目录）", ".gemini/antigravity/skills", ".gemini/antigravity/skills"),
          ("WorkBuddy", ".workbuddy", ".workbuddy/skills"))


def say(s):
    print(s, flush=True)


def behind():
    """现在是后台进程：它再起的程序，话写进日志，也不闪黑框。"""
    CHILD.update(stdout=sys.stdout, stderr=sys.stderr, **HIDE)


def slurp(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def put(path, data):
    """先写旁边的临时文件，再换过去：写到一半断电，也不会留下半个文件。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.new"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


# ---------- 下载。自动更新（tools/update.py）用的也是这一套 ----------
class Mismatch(Exception):
    """网上的文件和 version.json 对不上：多半是作者还没传完，或者镜像还没刷新。"""


def ver(s):
    v = [int(x) for x in re.findall(r"\d+", str(s or "0"))] or [0]
    while len(v) > 1 and v[-1] == 0:
        v.pop()
    return tuple(v)


def newer(a, b):
    return ver(a) > ver(b)


def digest(path, data):
    """文本文件按 LF 换行算，免得 git 在 Windows 上换了行尾就对不上。"""
    if not path.lower().endswith((".png", ".jpg", ".jpeg", ".ico", ".gif")):
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def safe(path):
    return bool(path) and path == posixpath.normpath(path) and not path.startswith(("/", "..", ".")) and ":" not in path and "\\" not in path


@functools.lru_cache(None)
def trust():
    """核对网站证书用的根证书：先用系统的。苹果电脑上从 python.org 装的 Python 常常一张都没有，就用 pip 自带的那一份。"""
    c = ssl.create_default_context()
    if not c.cert_store_stats()["x509_ca"]:
        for m in ("certifi", "pip._vendor.certifi"):
            try:
                c.load_verify_locations(importlib.import_module(m).where())
                break
            except (ImportError, OSError, AttributeError):
                pass
    return c


def fetch(url, sec, limit=60_000_000, slow=30):
    """取一个网址，最多花 sec 秒，不重试。返回 (状态码, 内容)；连不上、没取全，都是 (0, None)。
    过了 slow 秒还没取完，就按现在的速度算一算：sec 秒内取得完就接着取，取不完就不等了；一点动静都没有的，slow 秒就放弃。"""
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip", "Accept": "application/vnd.github.raw+json" if "/contents/" in url else "*/*"})
        with urllib.request.urlopen(req, timeout=max(1, min(sec, slow)), context=trust()) as r:
            b, size = bytearray(), int(r.headers.get("Content-Length") or 0)
            while True:
                x = r.read1(1 << 16)
                if not x:
                    break
                b += x
                past = time.time() - t0
                if len(b) > limit or past > sec or past > slow and size and past * size > sec * len(b):
                    return 0, None
            if len(b) < size:                           # 半路断了
                return 0, None
            return r.status, gzip.decompress(bytes(b)) if r.headers.get("Content-Encoding") == "gzip" else bytes(b)
    except urllib.error.HTTPError as e:
        return e.code, None
    except (OSError, ValueError, EOFError, zlib.error, http.client.HTTPException):
        return 0, None


def crowd(jobs, end, enough=lambda: False, k=5):
    """k 个线程一起做一批事。全做完了、enough() 成立了，或者到点了就返回。用守护线程：还有一个卡在网上，也不陪它等。"""
    todo, lock = iter(jobs), threading.Lock()

    def run():
        while True:
            with lock:
                f = next(todo, None)
            if f is None or enough() or time.time() > end:
                return
            f()
    T = [threading.Thread(target=run, daemon=True) for _ in range(k)]
    for t in T:
        t.start()
    while any(t.is_alive() for t in T) and not enough() and time.time() < end:
        time.sleep(.05)


def newest(limit, settle=.8):
    """几个入口同时问最新的 version.json，最多等 limit 秒；有一个答上来以后，再等别的 settle 秒，取版本号最大的（镜像可能比 GitHub 慢半拍）。
    返回 (内容, 原文, 能用的入口)。一个都连不上，内容是 None；连得上、但仓库里没有这个文件，内容是 {}。"""
    box, first, end = [], [], time.time() + limit

    def ask(u):
        st, b = fetch(u, limit, 2_000_000)
        try:
            d = json.loads(b.decode("utf-8-sig")) if st == 200 and b else None
            d = d if d and newer(d["version"], "0") and d["files"] and all(safe(p) for p in d["files"]) else None
        except (ValueError, KeyError, TypeError, AttributeError):
            d = None
        box.append((st, d, b, u))
        if d:
            first.append(time.time())
    U = [b + "version.json" for b in RAW] + [API]
    crowd([lambda u=u: ask(u) for u in U], end, lambda: bool(first) and time.time() > first[0] + settle, len(U))
    good = [x for x in list(box) if x[1]]
    if not good:
        return ({} if any(x[0] == 404 for x in list(box)) else None), b"", []
    best = max(good, key=lambda x: (ver(x[1]["version"]), "github" in x[3].split("/")[2]))      # 版本号一样时，以 GitHub 自己的为准
    return best[1], best[2], [x[3][:-len("version.json")] for x in good if x[3] != API and x[1]["files"] == best[1]["files"]]


def unpack(b):
    """GitHub 打的压缩包 → {相对路径: 内容}。坏的返回 {}。"""
    try:
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            return {i.filename.split("/", 1)[1]: z.read(i) for i in z.infolist() if "/" in i.filename and not i.is_dir() and i.file_size < 30_000_000}
    except (zipfile.BadZipFile, RuntimeError, OSError, zlib.error, EOFError):
        return {}


def verify(get):
    """get(相对路径) → 内容。照包里自己的 version.json 逐个核对，返回 (version.json, {路径: 内容})。"""
    raw = get("version.json")
    try:
        man = json.loads(raw.decode("utf-8-sig"))
        want = man["files"]
        assert want and all(safe(p) for p in want)
    except (AttributeError, ValueError, KeyError, AssertionError, TypeError):
        raise Mismatch("version.json 缺失或内容不对")
    files = {}
    for p, h in want.items():
        b = get(p)
        if b is None or digest(p, b) != h:
            raise Mismatch(f"{p} 和 version.json 对不上")
        if p.endswith(".py"):
            try:
                compile(b, p, "exec")
            except (SyntaxError, ValueError) as e:
                raise Mismatch(f"{p} 有语法错误：{e}")
        files[p] = b
    files.update({p: b for p in DOCS for b in [get(p)] if b})
    files["version.json"] = raw
    return man, files


def gather(man, up, have, sec, k=0, tell=lambda n, k: None):
    """照 version.json 的清单凑一轮文件（第 k 轮，越往后越有耐心），最多花 sec 秒：本机有、内容一样的直接用，缺的去各个入口下载，逐个核对校验码。
    对上的马上存进 KEEP，断了、到点了，下次接着下。返回 ({路径: 内容}, 哪些文件网上有、但是对不上)。"""
    want, files, odd, slow, lock, end = man["files"], {}, set(), collections.Counter(), threading.Lock(), time.time() + sec

    def take(p, b, keep=True):
        if b is None or digest(p, b) != want[p]:
            return False
        with lock:
            if p not in files:
                if keep:
                    try:
                        put(os.path.join(KEEP, want[p]), b)
                    except OSError:
                        pass
                    tell(len(files) + 1, len(want))
                files[p] = b                            # 最后才算数：凑齐了，等的那一头马上就往下做
        return True

    def one(p):
        for base in sorted(up + [b for b in RAW if b not in up], key=lambda b: slow[b]):      # 刚才连不上的往后排
            if p in files or time.time() > end:
                return
            st, b = fetch(base + urllib.parse.quote(p), max(1, end - time.time()), slow=(8, 15, 30, 30)[min(k, 3)])
            if st == 200 and take(p, b):
                return
            if st in (200, 404):
                odd.add(p)
            else:
                slow[base] += 1

    def whole(u):
        for p, b in unpack(fetch(u, max(1, end - time.time()))[1] or b"").items():
            if p in want:
                take(p, b)
    for p in want:
        take(p, have(p), False) or take(p, slurp(os.path.join(KEEP, want[p])), False)
    miss = [p for p in want if p not in files]
    tell(len(files), len(want))
    crowd(([lambda u=u: whole(u) for u in ZIPS[:1 + (k > 0)]] if k or len(miss) > 8 else []) + [lambda p=p: one(p) for p in miss], end, lambda: len(files) == len(want), 6)
    return files, odd - set(files)


def patient(better, have, end, tell=lambda v, n, k: None):
    """耐心地把新版本下齐：一轮不成，歇一会儿再来一轮，越往后等得越久，直到 end。better(version.json) 说要不要这个版本。
    返回 (version.json, {路径: 内容})；不要这个版本时文件是 {}；到点没成返回 (None, 原因)。"""
    n = 0
    while True:
        k, left = min(n, 3), lambda: max(1, end - time.time())
        info, raw, up = newest(min((8, 20, 40, 60)[k], left()), 3 if n else .8)
        if info:
            if not better(info):
                return info, {}
            files, odd = gather(info, up, have, min((60, 120, 240, 300)[k], left()), n, lambda a, b: tell(str(info["version"]), a, b))
            if len(files) == len(info["files"]):
                more = {}
                crowd([lambda p=p: more.update({p: fetch((up or RAW)[0] + p, 15)[1]}) for p in DOCS], time.time() + min(15, left()), k=3)
                return verify({**files, **more, "version.json": raw}.get)
            why = "作者还没把新版本传完整，或者镜像还没刷新" if odd else "网太慢，还没下载完"
        else:
            why = "连不上 GitHub 和它的镜像" if info is None else "GitHub 上还没有 version.json"
        n += 1
        if time.time() + min(5 * 2 ** n, 300) >= end:
            return None, why
        time.sleep(min(5 * 2 ** n, 300))


# ---------- 依赖 ----------
def indexes():
    """装依赖用哪个软件源：让它们同时去下一个 100 多 KB 的小包，谁先下完先用谁。在国内多半是国内镜像，在国外多半是官方源。"""
    t0, spent = time.time(), {}

    def race(u):
        page = (fetch(u + "/certifi/", 15)[1] or b"").decode("utf-8", "replace")
        link = re.findall(r'href="([^"#]+\.whl)', page)
        if link and fetch(urllib.parse.urljoin(u + "/certifi/", link[-1]), 15)[0] == 200:
            spent[u] = time.time() - t0
    crowd([lambda u=u: race(u) for u in PYPI], t0 + 15, lambda: bool(spent), len(PYPI))
    return sorted(PYPI, key=lambda u: spent.get(u, 99))


def present(req):
    """requirements.txt 里的包是不是都装着、都不低于要求的版本。装着更新的也算：用户别的工具可能要用，不去动它。"""
    from importlib import metadata
    try:
        return all(ver(metadata.version(name)) >= ver(low) for name, low in re.findall(r"(?m)^([\w.-]+)>=([\d.]+)", slurp(req).decode("utf-8")))
    except metadata.PackageNotFoundError:
        return False


def pip_install(req=None):
    """装依赖，一个源不行就换下一个，每个源最多给 25 分钟。返回成没成。"""
    pip, req = [sys.executable, "-m", "pip"], req or os.path.join(HERE, "requirements.txt")
    if present(req):
        return True

    def run(cmd, sec=1500, hush=False):
        try:
            return subprocess.run(cmd, stdin=subprocess.DEVNULL, timeout=sec, **(dict(capture_output=True, **HIDE) if hush else CHILD))
        except (OSError, subprocess.SubprocessError):
            return subprocess.CompletedProcess(cmd, 1, b"", b"")
    if run(pip + ["--version"], 120, True).returncode:
        run([sys.executable, "-m", "ensurepip", "--upgrade"], hush=True)
    base = pip + ["install", "-q", "--disable-pip-version-check", "--no-input", "--timeout", "60", "--retries", "5", "-r", req]
    own = b"index-url" in run(pip + ["config", "list"], 120, True).stdout or os.environ.get("PIP_INDEX_URL")      # 用户自己设过源：先用用户的
    way = ([[]] if own else []) + [["-i", u] for u in indexes()]
    return any(run(base + x).returncode == 0 for x in way) or sys.prefix == getattr(sys, "base_prefix", sys.prefix) and run(base + way[0] + ["--user"]).returncode == 0


def env_python():
    """单独建的那个环境里的 python；没建过返回 ''。"""
    p = os.path.join(ENV, *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")))
    return p if os.path.isfile(p) else ""


def managed():
    """苹果电脑上用 Homebrew 装的、Debian 和 Ubuntu 自带的 Python 都不让直接装包（externally-managed-environment）。"""
    return sys.prefix == getattr(sys, "base_prefix", sys.prefix) and os.path.exists(os.path.join(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED"))


# ---------- 登记技能 ----------
def skill_text(exe=sys.executable):
    """登记用的 SKILL.md：命令里的 python 换成装好依赖的这个 Python 的完整路径，免得电脑上敲 python 跑不起来，或者跑到别的 Python。"""
    exe, root = (exe or "python").replace("\\", "/"), HERE.replace("\\", "/")
    note = ""
    if " " in exe:
        exe, note = f'"{exe}"', "Python 的路径里有空格：在 PowerShell 里运行时，命令最前面要加 `& `。"
    with open(os.path.join(HERE, "SKILL.md"), encoding="utf-8") as f:
        s = f.read()
    return s.replace("python <工具目录>/tools/run.py", f'{exe} "{root}/tools/run.py"').replace("（这份 SKILL.md 所在的文件夹）。", "。" + note).replace("<工具目录>", root)


def spots():
    """这台电脑上装了的客户端：[(客户端, 这个技能放在哪)]。"""
    home = os.path.expanduser("~")
    return [(who, os.path.join(home, *sub.split("/"), NAME)) for who, mark, sub in PLACES if os.path.isdir(os.path.join(home, *mark.split("/")))]


def itself(d):
    """工具就装在这个客户端的技能目录里（例如直接 git clone 进去的）：里面已经有 SKILL.md，不要去改它。"""
    try:
        return os.path.samefile(d, HERE)
    except OSError:
        return False


def register():
    """登记到本机的客户端里。返回要打印的话。"""
    out, src = [], skill_text()
    for who, d in spots():
        try:
            if not itself(d):
                put(os.path.join(d, "SKILL.md"), src.encode("utf-8"))
            out.append(f"  {who}：{d}")
        except OSError as e:
            out.append(f"  {who}：没写进去（{e}）")
    return "\n".join((["已登记技能（以后在这些客户端里说「请用DaoPaperDownload skill下载……」就会用上；客户端开着的话，重开一个对话才看得到）："] + out if out else
                      ["没找到 Claude Code、Codex、Antigravity、WorkBuddy 的目录，跳过技能登记。装好其中一个以后，再运行一次 python install.py。"])
                     + ["没登记上的客户端：把本文件夹加进它的工作区（它会读 AGENTS.md 或 CLAUDE.md），或者直接让它读 " + HERE.replace("\\", "/") + "/SKILL.md。"])


def refresh():
    """把登记过的技能换成现在这一版：只动指向这个文件夹的，命令里用的 Python 照旧（不在了才换）。返回换了几份。"""
    n = 0
    for _, d in spots():
        f = os.path.join(d, "SKILL.md")
        old = (slurp(f) or b"").decode("utf-8", "replace")
        m = re.search(r'下面的命令都以 `("[^"]+"|\S+) "([^"]+)/tools/run\.py"` 开头', old)
        if not m or os.path.normcase(os.path.normpath(m.group(2))) != os.path.normcase(os.path.normpath(HERE)):
            continue
        exe = m.group(1).strip('"')
        try:
            new = skill_text(exe if os.path.exists(exe) else sys.executable)
            if new != old:
                put(f, new.encode("utf-8"))
                n += 1
        except OSError:                                 # 客户端的沙盒不让写：下次再说
            pass
    return n


# ---------- 安装 ----------
def selftest():
    return subprocess.run([sys.executable, os.path.join(HERE, "tools", "selftest.py")], env=dict(os.environ, PYTHONIOENCODING="utf-8"), **CHILD).returncode


def who(args):
    """这次安装是哪个 Python、哪个文件夹、装到哪一步：和上一次的不一样，上一次的结果就不算数。"""
    return dict(job=[os.environ.get("DAOPAPERDOWNLOAD_BASE") or sys.executable, HERE, "--no-register" in args])


def work(args, loud=False):
    """装依赖 → 自检 → 登记技能。平时在后台进程里做，每一步写进度；loud：就在这条命令里做，进度直接打印。"""
    from common import write_json
    st, lock, over = dict(who(args), pid=os.getpid(), t0=time.time()), threading.Lock(), threading.Event()

    def mark(**kw):
        with lock:
            st.update(kw, beat=time.time())
            write_json(JOB, st)
        if loud and kw.get("msg"):
            say(kw["msg"] + "……")

    def beat():
        while not over.wait(5):
            mark()
    threading.Thread(target=beat, daemon=True).start()
    try:
        if managed():
            mark(msg="这个 Python 不让直接装包，正在给本工具单独建一个环境")
            if not env_python() and subprocess.run([sys.executable, "-m", "venv", ENV], stdin=subprocess.DEVNULL, **CHILD).returncode or not env_python():
                return mark(done=1, text="单独的环境没建成。请从 https://www.python.org/downloads/ 装一个 Python，再用它运行本文件（Ubuntu、Debian 上也可以先运行 sudo apt install python3-venv）。")
            over.set()                                  # 剩下的交给那个环境里的 python 去做，进度也由它来写
            return subprocess.run([env_python(), os.path.abspath(__file__), "_here" if loud else "_work", *args], stdin=subprocess.DEVNULL, env=dict(os.environ, DAOPAPERDOWNLOAD_BASE=sys.executable), **CHILD).returncode
        mark(msg="正在安装依赖（requests、pymupdf，约 20MB）")
        if not pip_install():
            return mark(done=1, text=f"依赖没装上。可以换个网络再运行一次，或者手动运行：\n  {sys.executable} -m pip install requests pymupdf")
        mark(msg="正在自检")
        if selftest():
            return mark(done=1, text="自检没通过。")
        mark(done=0, text="依赖装好了，自检通过。" if "--no-register" in args else register() + "\n安装完成。用法：对 AI 说「请用DaoPaperDownload skill下载这个人的论文：XX大学 XX学院 名字为XX」。")
    finally:
        over.set()


def follow(args, sec=100):
    """起一个后台进程去装，最多陪它等 sec 秒，把进度打印出来。返回 0 装好了、1 没装成、2 还没装完。"""
    from common import alive, read_json, spawn, write_json
    t0, last, loud, d = time.time(), "", False, read_json(JOB) or {}
    age = lambda d: time.time() - d.get("beat", 0)
    live = lambda d: "done" not in d and (alive(d["pid"]) and age(d) < 60 if d.get("pid") else age(d) < 20)      # 没有进程号的是刚起、还没报到的
    if not live(d) and ("done" not in d or d.get("told") or d.get("job") != who(args)["job"] or age(d) > 3600):       # 没有正在装的，也没有刚装完、还没说过结果的
        loud = bool(d) and "done" not in d and age(d) < 3600     # 上一次的后台进程半路没了：多半是客户端把它收走了
        write_json(JOB, dict(beat=time.time()))
        if loud or not spawn([os.path.abspath(__file__), "_work", *args], LOG):
            say("（这台电脑上后台进程留不住，就在这条命令里装。请把这条命令的时限放到 10 分钟以上；被打断了就再运行一次。）")
            loud = True
            work(args, True)
    while True:
        d = read_json(JOB) or {}
        if "done" in d:
            break
        if d.get("msg", "") != last:
            last = d["msg"]
            say(last + "……")
        if not live(d) and "done" not in (read_json(JOB) or {}) or time.time() - t0 > sec:
            say(f"【还没装完】{last or '正在启动'}，已经用了 {(time.time() - d.get('t0', t0)) / 60:.1f} 分钟。这不是出错，网慢就要多等一会儿。\n【下一步】再运行一次同一条命令，会接着装，已经下好的不会重下。")
            return 2
        time.sleep(.3)
    write_json(JOB, dict(d, told=1))
    if d["done"] and not loud:
        L = (slurp(LOG) or b"").decode("utf-8", "replace").strip().splitlines()[-12:]
        say("\n".join(["最后几行日志："] + ["  " + x[:300] for x in L]) if L else "")
    say(d.get("text", ""))
    return d["done"]


def fetch_tool(args):
    """只有 install.py 这一个文件：先把整个工具下载到用户主目录下，再交给下载来的那一份接着装。"""
    t0, dst = time.time(), os.path.join(os.path.expanduser("~"), "DaoPaperDownload")
    try:
        now = json.loads((slurp(os.path.join(dst, "version.json")) or b"{}").decode("utf-8-sig")).get("version", "0") if os.path.isfile(os.path.join(dst, "tools", "run.py")) else "0"
    except (ValueError, AttributeError):
        now = "0"
    say(f"正在把 DaoPaperDownload 下载到 {dst}……")
    seen = [0]

    def tell(v, n, k):
        if n == k or time.time() - seen[0] > 10:
            seen[0] = time.time()
            say(f"  {v} 版：{n}/{k} 个文件")
    try:
        man, files = patient(lambda d: newer(d["version"], now), lambda p: slurp(os.path.join(dst, *p.split("/"))), t0 + 85, tell)
    except Mismatch as e:
        man, files = None, str(e)
    if man is None and now == "0":
        say(f"【还没装完】工具还没下载完：{files}。这不是出错，下到的都留着。\n【下一步】再运行一次同一条命令，会接着下。试了好几次都不行，就换个网络，或者请能打开 GitHub 的人把压缩包发过来，解压后运行里面的 install.py。")
        return 2
    for p in sorted(files if man else [], key=lambda p: p == "version.json"):      # version.json 最后写：没写完就不算装好
        put(os.path.join(dst, *p.split("/")), files[p])
    if man:
        shutil.rmtree(KEEP, ignore_errors=True)
    left = 100 - (time.time() - t0)
    if left < 25:
        say("【还没装完】工具已经下载好，还要装依赖。\n【下一步】再运行一次同一条命令。")
        return 2
    return subprocess.run([sys.executable, os.path.join(dst, "install.py"), *args, f"--sec={int(left)}"]).returncode


def main():
    args = sys.argv[1:]
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (AttributeError, ValueError, OSError):
            pass
    if sys.version_info < (3, 9):
        say(f"现在的 Python 是 {sys.version.split()[0]}，需要 3.9 或更新的版本：https://www.python.org/downloads/")
        return 1
    try:
        put(os.path.join(HOME, ".试写"), b"1")
    except OSError:
        say(f"写不进 {HOME}：多半是 AI 工具的沙盒拦住了。安装要联网、要写用户主目录，请允许这条命令不受沙盒限制地运行，再重跑。")
        return 1
    if not os.path.isfile(os.path.join(HERE, "tools", "run.py")):
        code = fetch_tool(args)
        return 0 if code == 2 else code
    sys.path.insert(0, os.path.join(HERE, "tools"))
    if "--refresh" in args:
        refresh()
        return 0
    if "--check" in args:
        return 1 if selftest() else 0
    if "_work" in args or "_here" in args:
        if "_work" in args:
            behind()
        return work(args, "_here" in args)
    say(f"Python {sys.version.split()[0]}（{sys.executable}）")
    sec = [int(x[6:]) for x in args if x.startswith("--sec=")]
    code = follow([x for x in args if not x.startswith("--sec=")], sec[0] if sec else 100)
    return 0 if code == 2 else code                     # 没装完不算出错：免得 AI 以为失败了，去想别的办法


if __name__ == "__main__":
    sys.exit(main())
