# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""自动更新：每次使用先花几秒看一眼有没有新版本；有就在后台慢慢下载，下好以后换上。

- 查版本：几个入口同时问，一条命令最多为它花 10 秒。10 分钟内查过就不再查。连不上不耽误用，转到后台接着试。
- 下载：在后台进行，给足时间，最长半小时。几个入口轮着来，一轮不成歇一会儿再来一轮；只下变了的文件，下到一个存一个，这次没下完下次接着下。
- 逐个文件核对 sha256，再在这台电脑上试跑，都通过才算备好。试跑不过的版本记下来，不再反复试。
- 备好的新版本，这次来得及就当场换上，并用新版重跑同一条命令；来不及就下次运行时换。有论文在后台下载时不换。换之前备份，出错就退回。
- 用 git clone 装的也一样换；里面有自己改过的文件，就不动它。
- 只下载，不上传：不发送姓名、论文或任何个人信息。备份和记录放在用户主目录，不写进工具文件夹。
下载、核对用的代码在 install.py 里，第一次安装用的也是那一套。"""
import os, re, shutil, subprocess, sys, time
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import install as I
from common import HOME, ROOT, TMP, VERSION, alive, read_json, rm, rmtree, spawn, write_json
from install import Mismatch, digest, newer, safe, slurp, ver, verify

EVERY = 600                                             # 两次查版本至少隔这么多秒
ALL, WAIT = 10, 90                                      # 一条命令最多为更新花多少秒：平时，和用户说「更新」时
LONG = 1800                                             # 后台进程最多忙多久
CACHE = os.path.join(HOME, "更新")
STAMP, DOING, READY = os.path.join(CACHE, "更新.json"), os.path.join(CACHE, "进度.json"), os.path.join(CACHE, "待装")
LOCK, SWAP = os.path.join(CACHE, "更新.lock"), os.path.join(CACHE, "换上.lock")
FLAG = "DAOPAPERDOWNLOAD_UPDATED"


def working():
    """有没有论文在后台下载：在下就不换文件。"""
    d = read_json(os.path.join(HOME, "任务", "运行中.json")) or {}
    return alive(d.get("pid")) and time.time() - d.get("beat", 0) < 120


def stamp(**kw):
    st = read_json(STAMP, {}) or {}
    if kw:
        st.update(kw)
        try:
            write_json(STAMP, st)
        except OSError:
            pass
    return st


def locked(path=LOCK, wait=0):
    """同一时间只让一个进程做这件事。用操作系统的文件锁：进程一结束锁就放开，用不着删锁文件。拿到了返回文件号，没拿到返回 None。"""
    try:
        os.makedirs(CACHE, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT)
    except OSError:
        return None
    end = time.time() + wait
    while True:
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, 0)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except OSError:
            if time.time() >= end:
                os.close(fd)
                return None
            time.sleep(.2)


def wipe(d):
    """删掉一份备着的文件夹。有的 AI 客户端会拦下删除：删不掉就把它作废（没有 .ok 的不会被用）。"""
    rmtree(d)
    if os.path.isdir(d):
        try:
            os.replace(os.path.join(d, ".ok"), os.path.join(d, ".作废"))
        except OSError:
            pass


def staged():
    """已经下好、核对过、试跑过的新版本：{版本号: 文件夹}。文件夹名是「版本号」或「版本号@时间」，同一个版本有几份时用最新的。"""
    out = {}
    try:
        for d in sorted(os.listdir(READY)):
            v = d.split("@")[0]
            if os.path.exists(os.path.join(READY, d, ".ok")) and newer(v, VERSION):
                out[v] = os.path.join(READY, d)
    except OSError:
        pass
    return out


def ready():
    """备好的新版本号；没有返回 ''。"""
    L = staged()
    return max(L, key=ver) if L else ""


# ---------- 用 git clone 装的 ----------
def is_git():
    return os.path.exists(os.path.join(ROOT, ".git"))


def git(*a, sec=60):
    """在工具文件夹里跑一条 git 命令。返回它的输出；没成功（包括没装 git）返回 None。"""
    try:
        r = subprocess.run(["git", "-C", ROOT, "-c", "http.lowSpeedLimit=100", "-c", "http.lowSpeedTime=60", *a], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=sec, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), **I.HIDE)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def edited():
    """git 仓库里有没有用户自己改过的文件。上一次是直接换文件更新的，git 会说「改过」，但和 version.json 对得上，不算。"""
    if git("status", "--porcelain", "--untracked-files=no") == "":
        return False
    want = (read_json(os.path.join(ROOT, "version.json"), {}) or {}).get("files") or {"": ""}
    return any(digest(p, slurp(os.path.join(ROOT, *p.split("/"))) or b"") != h for p, h in want.items())


# ---------- 后台：把新版本备好 ----------
def fetch_new():
    """后台进程：耐心地把新版本下齐，核对、试跑，备好放着。不动工具文件夹。"""
    fd = locked()
    if fd is None:                                      # 已经有一个在忙
        return
    tmp, st = "", dict(pid=os.getpid(), t0=time.time())

    def tell(state, **kw):
        st.update(kw, state=state, beat=time.time())
        try:
            write_json(DOING, st)
        except OSError:
            pass
    try:
        tell("在查")
        if is_git() and edited():
            return tell("没成", why="工具文件夹是 git 仓库，里面有改过的文件，没有去动它，请自己 git pull")
        skip = set(stamp().get("bad") or []) | set(staged())
        man, files = I.patient(lambda d: newer(d["version"], VERSION) and str(d["version"]) not in skip, lambda p: slurp(os.path.join(ROOT, *p.split("/"))), time.time() + LONG,
                               lambda v, n, k: tell("在下", new=v, done=n, total=k))
        if man is None:
            return tell("没成", why=files)
        stamp(checked=time.time())
        if not files:
            return tell("最新")
        v = str(man["version"])
        tell("在试", new=v)
        tmp = os.path.join(TMP, "更新", f"{v}-{os.getpid()}")       # 先在系统临时文件夹里摆好、试跑，没问题才搬过去
        rmtree(tmp)
        for p, b in files.items():
            I.put(os.path.join(tmp, *p.split("/")), b)
        lf = lambda b: (b or b"").replace(b"\r\n", b"\n")
        if lf(slurp(os.path.join(ROOT, "requirements.txt"))) != lf(files.get("requirements.txt")) and not I.pip_install(os.path.join(tmp, "requirements.txt")):
            return tell("没成", why="新版本要用的依赖还没装上")      # 依赖变了：先装好，新版本才跑得起来。没装上多半是网不好，下次再试
        r = subprocess.run([sys.executable, os.path.join(tmp, "tools", "run.py"), "version"], stdin=subprocess.DEVNULL, capture_output=True, timeout=180,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **{FLAG: "check"}), **I.HIDE)
        if r.returncode != 0:                           # 新版本在这台电脑上跑不起来：记下来，不再试这个版本
            stamp(bad=sorted(set((stamp().get("bad") or []) + [v])))
            return tell("没成", why="新版本在这台电脑上试跑没通过")
        sha = ""
        if is_git() and git("fetch", "--quiet", "origin", I.BRANCH, sec=300) is not None and lf((git("show", "FETCH_HEAD:version.json") or "").encode()) == lf(files["version.json"]):
            sha = (git("rev-parse", "FETCH_HEAD") or "").strip()       # git 也连得上：换的时候用 git 快进，仓库里干干净净
        dst = os.path.join(READY, v)
        wipe(dst)
        if os.path.exists(dst):                         # 上一次留下的删不掉：换个名字放
            dst = os.path.join(READY, f"{v}@{int(time.time())}")
        shutil.copytree(tmp, dst, ignore=shutil.ignore_patterns("__pycache__"))
        I.put(os.path.join(dst, ".ok"), sha.encode() or b"ok")
        tell("备好")
        for old in os.listdir(READY):                   # 更早备下的没用了
            if os.path.join(READY, old) != dst:
                wipe(os.path.join(READY, old))
        rmtree(I.KEEP)
    except Mismatch as e:
        tell("没成", why=f"GitHub 上的新版本不完整（{e}）")
    except (OSError, subprocess.SubprocessError) as e:
        tell("没成", why=f"没存下来（{type(e).__name__}）")
    finally:
        if tmp:
            rmtree(tmp)
        os.close(fd)


# ---------- 换上 ----------
def swap(files):
    """备份 → 替换；任何一步出错就全部退回。成功返回 ''，否则返回原因。"""
    bak = os.path.join(CACHE, "旧版本", f"{VERSION}_{time.strftime('%Y%m%d-%H%M%S')}")
    old = (read_json(os.path.join(ROOT, "version.json"), {}) or {}).get("files", {})
    full = lambda p: os.path.join(ROOT, *p.split("/"))
    order, saved, added = [p for p in files if p != "version.json"] + ["version.json"], [], []      # version.json 最后换：半路断电，下次会重来
    gone = [p for p in old if safe(p) and p not in files and os.path.isfile(full(p))]
    try:
        for p in order + gone:
            if os.path.isfile(full(p)):
                os.makedirs(os.path.dirname(os.path.join(bak, *p.split("/"))), exist_ok=True)
                shutil.copy2(full(p), os.path.join(bak, *p.split("/")))
                saved.append(p)
            else:
                added.append(p)
        for p in order:
            os.makedirs(os.path.dirname(full(p)), exist_ok=True)
            with open(full(p) + ".new", "wb") as f:
                f.write(files[p])
            os.replace(full(p) + ".new", full(p))
        for p in gone:                                  # 新版本里没有了的旧文件：删不掉就留着，不碍事
            rm(full(p))
        return ""
    except OSError as e:
        for p in saved:
            try:
                shutil.copy2(os.path.join(bak, *p.split("/")), full(p))
            except OSError:
                pass
        for p in added + [q + ".new" for q in order]:
            if os.path.isfile(full(p)):
                rm(full(p))
        return f"工具文件夹写不进去（{type(e).__name__}）"


def apply(v):
    """把备好的新版本换上。成功返回 ''，否则返回原因。两条命令同时要换时，一条换，另一条等它换完。"""
    fd = locked(SWAP, 20)
    here = lambda: str((read_json(os.path.join(ROOT, "version.json"), {}) or {}).get("version"))
    try:
        if here() == v:
            return ""
        src, files = staged().get(v) or os.path.join(READY, v), {}
        try:
            for r, ds, fs in os.walk(src):
                ds[:] = [d for d in ds if d != "__pycache__"]
                for f in fs:
                    if f not in (".ok", ".作废"):
                        with open(os.path.join(r, f), "rb") as fh:
                            files[os.path.relpath(os.path.join(r, f), src).replace(os.sep, "/")] = fh.read()
            verify(files.get)                           # 换之前再核对一遍，防止备好的文件被动过
        except (OSError, Mismatch):
            wipe(src)
            return "备好的新版本不完整，下次重新下载"
        sha = (slurp(os.path.join(src, ".ok")) or b"").decode("ascii", "replace")
        if re.fullmatch(r"[0-9a-f]{40,64}", sha) and git("status", "--porcelain", "--untracked-files=no") == "":
            git("merge", "--ff-only", "--quiet", sha)
        why = "" if here() == v else swap(files)
        if not why:
            wipe(src)
        return why
    finally:
        if fd is not None:
            os.close(fd)


def ensure(argv, force=False, busy=None):
    """每条命令之前调用。有备好的新版本就换上，并用新版重跑（不返回）；其余情况都很快返回，照常用现在的版本。force：用户说「更新」，多等一会儿，把结果说清楚。"""
    if os.environ.get(FLAG):
        return
    t0, st, hold = time.time(), stamp(), bool((busy or working)())
    if I.refresh():                                     # 工具换过了（自动更新，或者用户自己换了文件夹里的文件），各个客户端里登记的那份说明也跟着换
        print(f"登记在各个 AI 客户端里的技能说明已经换成 {VERSION} 版。AI 助手：先重新读 {ROOT}{os.sep}SKILL.md，再继续。", flush=True)

    def rerun(v):
        why = apply(v)
        if why:
            stamp(hold=time.time() + 3600)
            return print(f"新版本 {v} 已经下载好，但没换上：{why}。这次先用现在的版本 {VERSION}。", flush=True)
        sys.stdout.flush()
        sys.exit(subprocess.run([sys.executable, os.path.join(ROOT, "tools", "run.py"), *argv], env=dict(os.environ, **{FLAG: f"{VERSION}→{v}"})).returncode)
    v = ready()
    if v and not hold and (force or t0 > st.get("hold", 0)):
        return rerun(v)
    d = read_json(DOING) or {}
    pid = d.get("pid") if alive(d.get("pid")) and t0 - d.get("beat", 0) < LONG else 0       # 后台已经有一个在忙
    if not force and (pid or t0 - st.get("checked", 0) < EVERY):
        return
    nv = d.get("new", "") if pid else ""
    if not pid:
        info = I.newest(max(2, ALL - 2 - (time.time() - t0)))[0]
        stamp(checked=time.time())
        nv = str((info or {}).get("version") or "")
        if info is not None and not newer(nv, VERSION):
            return print("已经是最新版本。" if info else "GitHub 上还没有发布版本。", flush=True) if force else None
        if force:
            stamp(bad=[], hold=0)
        elif nv in (st.get("bad") or []):
            return
        if not v or newer(nv, v):
            pid = spawn([os.path.abspath(__file__), "_fetch"], os.path.join(CACHE, "日志.txt"))
    said, end = t0, t0 + (WAIT if force else ALL - 1.5)
    while pid and time.time() < end and alive(pid) and not ready() and (nv or force):      # 等一等，来得及就当场换。连版本都没问到的，平时不等
        time.sleep(.2)
        d = read_json(DOING) or {}
        if force and time.time() - said > 15:
            said = time.time()
            print(f"  已经等了 {said - t0:.0f} 秒" + (f"，下好 {d.get('done', 0)}/{d['total']} 个文件" if d.get("total") else "，还在连 GitHub"), flush=True)
    v, d, on = ready(), read_json(DOING) or {}, alive(pid)
    nv = d.get("new") or nv
    if v and not hold:
        return rerun(v)
    if v:
        s = f"新版本 {v} 已经备好。有论文正在后台下载，等它下完会自动换上。"
    elif on and nv:
        s = f"发现新版本 {nv}（现在是 {VERSION}），正在后台下载" + (f"，下好 {d.get('done', 0)}/{d['total']} 个文件" if d.get("total") else "") + "。下好以后，下次使用时自动换上。"
    elif on:
        s = f"没连上 GitHub，不知道有没有新版本。后台会接着试，最长半小时，不耽误使用。"
    elif d.get("state") == "最新" or not nv and not force:
        s = "已经是最新版本。" if force else ""
    else:
        s = (f"发现新版本 {nv}，" if nv else "") + f"这次没更新成：{d.get('why') or '后台进程没留住'}。下次使用时再试。"
    if s:
        print(s + ("\n【下一步】想等它下完，就再运行一次 run.py update；不等也行，照常使用。" if force and on else f"这次先用现在的版本（{VERSION}）。" if "最新" not in s else ""), flush=True)


def notice():
    """这一次刚更新过的话，返回要告诉 AI 和用户的话。"""
    f = os.environ.get(FLAG, "")
    if "→" not in f:
        return ""
    I.refresh()                                         # 各个客户端里登记的 SKILL.md 也换成新的
    ch = (read_json(os.path.join(ROOT, "version.json"), {}) or {}).get("changes") or []
    return f"DaoPaperDownload 已自动更新：{f}。" + (f"更新内容：{'；'.join(map(str, ch[:8]))}。" if ch else "") + \
        f"AI 助手：规则和用法可能变了，先重新读 {ROOT}{os.sep}SKILL.md，再继续。"


if __name__ == "__main__":
    if sys.argv[1:] == ["_fetch"]:
        I.behind()
        fetch_new()
