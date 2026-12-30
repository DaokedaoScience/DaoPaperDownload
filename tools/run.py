# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""DaoPaperDownload 总入口：认人，列目录，然后在后台下载。只有两种情况要停下来问用户：候选人不止一位；论文总数到了 200 篇。

  run.py who  "姓名" --at "机构" [--at "另一个待过的机构"] [--en "英文署名"] [--field "英文的研究方向"] [--year 毕业年份]     认人（不下载），给出人选编号
  run.py org  "机构" [--unit "学院或中心的英文名"] [--label "文件夹用的名字"] [--since 年] [--until 年]  认机构（不下载），给出人选编号
  run.py list <清单文件，或者 DOI、题目、网址…> --out <保存位置> [--label "名字"]        照清单下载：参考文献、Excel、Word、PDF、文献软件导出的文件都行，一篇也行。直接在后台认出来、接着下载
  run.py around <DOI、题目或 PDF> --out <保存位置> [--refs] [--cites] [--top 100] [--new]        从一篇论文往外扩：--refs 它引用的，--cites 引用它的（默认取被引最多的 100 篇，--new 取最新的），都不写就是两样都要
  run.py topic "英文检索式" [--label "中文主题"] [--since 年] [--until 年] [--review] [--n 30]        按主题找（不下载）：列出候选，给出编号；去掉不切题的，再运行 plan <编号> --drop 序号…
  run.py plan <人选编号…> --out <保存位置> [--label "XX课题组"] [--since 年] [--until 年] [--plan 2]       后台列出论文目录。不到 200 篇的，接着自动下载全部；到了 200 篇的，给出四种方案各有多少篇，请用户选。用户一开始就说了范围的，用 --plan 写上，就不再问
  run.py go   <结果文件夹…> [--plan 2]                      后台下载。方案 1、2、3、4 = 期刊排名前 5%、前 20%、前 50%、所有论文。不写 --plan：照上一次的范围接着下载
  run.py wait [<结果文件夹…>] [--sec 60]                     等后台任务：返回一句进度，或者结束后的汇报
  run.py stop [<结果文件夹…>]                                停掉后台任务（已经下好的都留着）
  run.py judge   <结果文件夹> 是 3 8 否 5                    AI 判断待核的论文
  run.py missing <结果文件夹>                                列出公开网络上还没找到全文的，给 AI 全网搜索
  run.py add     <结果文件夹> <编号> <网址…>                 把搜到的网址交给脚本下载并验真；网址前面写「全文」：脚本打不开、但看得出有全文，记进请用户手动下载的名单；搜过没有就写「无」
  run.py add     <结果文件夹> <PDF 或文件夹…>                用户手动下好的：认出是哪一篇，复制到该放的文件夹
  run.py status  <结果文件夹> [--final]                      再看一遍汇报，顺便把文件夹和 Word 清单重新整理一遍，先前没分成档次的重新分档。--final：不再搜了，直接给出要发给用户的话
  run.py human   …                                          人机协同，已停用（代码留着，开关是 common.py 里的 HUMAN）
  run.py watch                                              在终端里每 2 秒显示一次进度（给人看的）
  run.py version | update | doctor

每次运行先花几秒看一眼 GitHub 上有没有新版本：有就在后台下载，下好以后自动换上；连不上就转到后台接着试，不耽误使用。"""
import sys
sys.dont_write_bytecode = True                          # 不在工具文件夹里留 __pycache__
import argparse, functools, hashlib, json, os, re, shutil, signal, subprocess, threading, time, traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import HOME, HUMAN, KEPT, MB, PIRATE, TMP, VERSION, Net, alive, brief, flat, forget, key, progress_line, read_json, rec, rm, rmtree, safe_name, setup_console, shift, spawn, titled, write_json
from common import move as mv
import naming

CARRY = ("day", "jname", "news", "prev", "file", "ver", "src", "url", "tried", "dir", "data", "npage", "searched", "open", "pii", "role2", "web", "supp_note", "supp_url", "supp_why", "ask", "avail", "theirs", "stale", "tally", "lack", "txt", "last", "judged", "got_data", "arn", "ep", "pub", "saw", "said", "hand")
JUNK = {".DS_Store", "Thumbs.db", "desktop.ini"}         # 系统自己往文件夹里放的隐藏文件
LAYER = {"Top5%（1区）", "Top5%~20%（2区）", "Top20%~50%（3区）", "others", "Top5%", "Top5%~20%", "Top20%~50%", "_记录", "待核", "不是本人", "没下到正文", "不再单列", "主要作者", "辅助作者", "_待核", "_不是本人"}      # 这个工具在主文件夹里建过的各层文件夹（不带「几区」的是 8.0 和更早的，最后四个是 2.2 和更早的）
RUN = os.path.join(HERE, "run.py")
TASKS, PICK = os.path.join(HOME, "任务"), os.path.join(HOME, "人选")
QUEUE, LOCK, DEAD, RECENT = os.path.join(TASKS, "队列.json"), os.path.join(TASKS, "运行中.json"), os.path.join(TASKS, "夭折.json"), os.path.join(TASKS, "最近.json")
TOLD = os.path.join(TASKS, "转告.json")                  # 哪些任务的「共有多少篇、直接下载全部」已经告诉过 AI
OUT = [None]                                            # 后台任务里，要说的话写进日志
MODES = ("plan", "go", "human")
def say(s):
    OUT[0](str(s)) if OUT[0] else print(s, flush=True)


def ident(p):
    return p["doi"] or flat(p["title"])[:90]


def follow(papers, other, old, keep=False):
    """新列的目录和以前的对上号：{新的标识: 以前那篇}。预印本后来正式发表了、换了 DOI 或题目的，还是那一篇。
    另外返回以前单独列过、现在不该再放在档次文件夹里的：并进别的论文了、只是题录的，移到「不再单列」；看出来是同名的人的，移到「不是本人」（AI 核对过说是本人的除外）。
    keep：照清单、按主题下载的，同一个文件夹可以一次次往里添，以前下过的都留着。"""
    was, now, kind = {ident(q): q for q in old}, {ident(p) for p in papers}, {x.get("oa"): x["kind"] for x in other}
    left = {k: q for k, q in was.items() if k not in now}
    for p in papers:
        if ident(p) not in was:
            k = next((k for k, q in left.items() if q.get("oa") in (p.get("pdf_all") or {}) or flat(q["title"]) == flat(p["title"])), None)
            if k:
                was[ident(p)] = left.pop(k)
    into, gone = {i for p in papers for i in p.get("pdf_all") or {}}, []
    for q in left.values():
        k = q.get("oa")
        alien = str(kind.get(k, "")).startswith("多半是同名")
        if alien and q.get("judged") == "确认":
            papers.append(q)
            other[:] = [x for x in other if x.get("oa") != k]
        elif (k in into or k in kind) and os.path.isdir(q.get("dir") or ""):
            gone.append(dict(title=q["title"], dir=q["dir"], file=q.get("file"), to="不是本人" if alien else "不再单列"))
        elif keep and k not in kind:
            papers.append(q)
    return was, gone


def state_file(base):
    return rec(base, "状态.json")


def state(base):
    """读状态。结果文件夹搬过家、改过名，或者复制了一份：里面记的路径都换成现在的位置，绝不去动原来那边的文件。"""
    S = read_json(state_file(base))
    for p in (S.get("papers") or []) + (S.get("gone") or []) if isinstance(S, dict) else []:
        d = p.get("dir")
        if not d:
            continue
        q, up = os.path.dirname(d), [os.path.basename(d)]
        while os.path.basename(q) in LAYER:             # 从题目文件夹往上数，跳过这个工具自己建的那几层，就是当时的主文件夹（或者存记录的地方）
            q, up = os.path.dirname(q), [os.path.basename(q)] + up
        new = rec(base, os.path.join(*up[up[0] == "_记录":])) if up[0] in ("_记录",) + KEPT else os.path.join(base, *up)
        here = os.path.normcase(d).startswith(os.path.normcase(os.path.abspath(base)) + os.sep) and os.path.isdir(d) and not os.path.isdir(new)      # 旧的「_记录」里有文件正开着、没搬走的：还在原处
        if os.path.normcase(d) != os.path.normcase(new) and not here:
            p["dir"] = new
            if p.get("file") and os.path.normcase(os.path.dirname(p["file"])) == os.path.normcase(d):
                p["file"] = os.path.join(p["dir"], os.path.basename(p["file"]))
    return S


def load(base, quiet=False):
    base = os.path.abspath(base)
    S = state(base)
    if S and not os.path.isdir(base) and any(p.get("file") for p in S.get("papers") or []):
        S = None                                        # 整个结果文件夹已经被删掉或者搬走了
    if not S or "papers" not in S:
        d = read_json(rec(base, "进度.json")) or {}
        sys.exit(f"目录还没列完，先运行：run.py wait \"{base}\"" if d.get("state") in ("排队", "运行") else f"这个文件夹里没有下载记录：{base}")
    if S.get("layout") != 2:
        sys.exit(f"这是旧版本（1.x）下载的文件夹，结构和现在不一样：{base}\n请重新走一遍 who → plan → go（保存位置不变也行，新文件夹叫「XX的论文」），go 时加 --have \"{base}\"，已经下好的 PDF 会直接认出来，不重复下载。")
    return base, S


# ---------- 人选编号：认定的人或机构先存起来，后面的命令凭编号用 ----------
def ticket(d):
    k = json.dumps({x: y for x, y in d.items() if x not in ("notes", "other", "closed", "total")}, sort_keys=True, ensure_ascii=False) if d["kind"] == "set" else "|".join(sorted(d.get("ids") or []) + [str(d.get(x) or "") for x in ("unit", "since", "until")])
    k = {"org": "G", "set": "S"}.get(d["kind"], "P") + hashlib.sha1(k.encode()).hexdigest()[:6].upper()
    os.makedirs(PICK, exist_ok=True)
    for f in os.listdir(PICK):                          # 一个月前的旧编号清掉
        q = os.path.join(PICK, f)
        if time.time() - os.path.getmtime(q) > 30 * 86400:
            rm(q)
    write_json(os.path.join(PICK, k + ".json"), d)
    return k


def same_who(a, b):
    if a.get("kind", "person") != b.get("kind", "person"):
        return False
    if a.get("kind") == "org":
        return a.get("ids") == b.get("ids") and (a.get("unit") or "") == (b.get("unit") or "")
    if a.get("kind") == "set":                          # 同一份清单（改过几条的也算）、同一篇起点论文、同一个检索式
        A, B = (set(x.get("keys") or []) for x in (a, b))
        return a.get("how") == b.get("how") and bool(a.get("loose") and b.get("loose") or A and B and len(A & B) >= .5 * min(len(A), len(B)))
    return bool(a.get("orcid") and a.get("orcid") == b.get("orcid") or set(a.get("ids") or []) & set(b.get("ids") or []))


def base_of(out, label, w, hint):
    """主文件夹：「XX的论文」。同一个保存位置里已经有同名的另一个人，就带上单位。"""
    many = w.get("kind") == "set"                       # 几份清单可能同名（都叫「参考文献」）：不是同一份的，文件夹后面加（2）（3）
    for n in [titled(label) + (f"（{i}）" if i > 1 else "") for i in range(1, 50)] if many else [f"{label}的论文"] + ([f"{label}（{hint}）的论文"] if hint else []):
        b = os.path.abspath(os.path.join(out, safe_name(n, 80)))
        if not busy(b) and (not os.path.isdir(b) or not os.listdir(b)):      # 用户把上次的结果删掉了：从头来
            forget(b)
        o = read_json(state_file(b)) or read_json(rec(b, "任务.json"))
        if same_who(o.get("who") or {}, w) if o else not many or not os.path.exists(b) or os.path.isdir(b) and not os.listdir(b):      # 用户自己的同名文件夹：不往里面放
            return b
    sys.exit(f"保存位置 {os.path.abspath(out)} 里已经有同名的另一个人（或机构）的结果。请用 --out 换一个保存位置。")


# ---------- 后台任务：全机只有一个后台进程，任务排队一个一个做 ----------
# 这一段不靠「删文件」来记状态：队列是一个文件，做完的任务从里面划掉；后台进程在不在，看「运行中.json」里的进程号和心跳。
# 有的 AI 客户端（WorkBuddy）会把删除拦下来改成进回收站，有时还不成，靠删文件记状态会卡死。
class Hold:
    """改队列时用的锁：读了再写这一下，不让别的进程插进来。用操作系统的文件锁，进程没了锁自己就放开。"""

    def __enter__(self):
        os.makedirs(TASKS, exist_ok=True)
        self.fd = None
        try:
            fd = os.open(os.path.join(TASKS, "锁"), os.O_RDWR | os.O_CREAT)
        except OSError:
            return self
        for _ in range(50):                             # 最多等 5 秒；实在锁不上就照做（两个进程同时改队列的机会很小）
            try:
                if os.name == "nt":
                    import msvcrt
                    os.lseek(fd, 0, 0)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.fd = fd
                return self
            except OSError:
                time.sleep(.1)
        os.close(fd)
        return self

    def __exit__(self, *a):
        if self.fd is not None:
            try:
                if os.name == "nt":
                    import msvcrt
                    os.lseek(self.fd, 0, 0)
                    msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            os.close(self.fd)                           # 关掉就放开了


def queue():
    """排着队的任务（正在做的那个排第一），每个是一个字典，name 是它的名字。"""
    L = read_json(QUEUE)
    return [t for t in L if isinstance(t, dict) and t.get("name") and t.get("base") and t.get("mode") in MODES and (HUMAN or t["mode"] != "human")] if isinstance(L, list) else []      # 人机协同停用以后，以前排着队的也不再做


def requeue(fn):
    """改队列：fn(现在的列表) 返回新的列表。"""
    with Hold():
        L = fn(queue())
        write_json(QUEUE, L)
    return L


def worker_alive():
    d = read_json(LOCK) or {}
    if not d.get("pid") or not alive(d["pid"]):
        return False
    if time.time() - d.get("beat", 0) < 40:
        return True
    time.sleep(5)                                       # 电脑刚从睡眠里醒来时，心跳会旧一下
    return time.time() - (read_json(LOCK) or {}).get("beat", 0) < 40


def running():
    """后台正在做的任务：(任务名, 文件夹)。"""
    d = read_json(LOCK) or {}
    return (d.get("task"), d.get("base")) if d.get("task") and worker_alive() else (None, None)


def busy(base):
    """这个文件夹有没有后台任务在跑或在排队。"""
    return any(t["base"] == base for t in queue())


def window():
    """进度小窗：每 2 秒刷新一次，给用户看。开不出来也不影响下载。返回开了没有。"""
    if os.environ.get("DAOPAPERDOWNLOAD_NO_WINDOW"):
        return False
    d = read_json(os.path.join(TASKS, "窗口.json")) or {}
    if alive(d.get("pid")) and time.time() - d.get("beat", 0) < 30:
        return True
    return bool(spawn([os.path.join(HERE, "show.py")], gui=True))


def kick():
    """队列里有任务而后台进程不在：启动一个。返回 False 表示这台电脑上后台进程留不住，要在 wait 里接着做。"""
    if not queue() or worker_alive():
        return True
    d = read_json(DEAD) or {}
    if (read_json(LOCK) or {}).get("pid"):              # 上一个后台进程没收尾就没了（被关掉、被 AI 工具的沙盒收走、电脑重启）
        d = dict(n=d.get("n", 0) + 1, when=time.time())
        write_json(DEAD, d)
        write_json(LOCK, {})
    if d.get("n", 0) >= 2 and time.time() - d.get("when", 0) < 86400:
        return False
    if not spawn([RUN, "_work"], os.path.join(TASKS, "后台日志.txt")):
        return False
    for _ in range(24):                                 # 等它接手
        if (read_json(LOCK) or {}).get("pid"):
            break
        time.sleep(.25)
    return True


def enqueue(t, w=None):
    """把任务放进队列。同一个文件夹、同一种任务已经在排队的，换成新的。返回排在前面的任务数。"""
    base, (now, _) = t["base"], running()
    same = lambda o: o["base"] == base and o["mode"] == t["mode"]
    if any(same(o) and o["name"] == now for o in queue()):
        sys.exit(f"这个文件夹的同一个任务已经在后台跑了。看进度：run.py wait \"{base}\"；想换参数重来，先 run.py stop \"{base}\"。")
    os.makedirs(base, exist_ok=True)
    os.makedirs(rec(base), exist_ok=True)
    ahead = sum(not same(o) for o in queue())
    if w:
        write_json(rec(base, "任务.json"), dict(who=dict(kind=w.get("kind", "person"), orcid=w.get("orcid", ""), ids=w.get("ids") or [], unit=w.get("unit", ""), how=w.get("how", ""), keys=w.get("keys") or [], loose=bool(w.get("loose")))))
    try:
        open(rec(base, "结果.txt"), "w").close()        # 上一次的汇报清空（不删文件）
    except OSError:
        pass
    write_json(rec(base, "进度.json"), dict(state="排队", mode=t["mode"], label=t.get("label", ""), base=base, t0=time.time(), ahead=ahead, total=0, k=0, got=0, title="", msg="", note=t.get("note", ""), nid=t.get("nid"), beat=time.time()))
    requeue(lambda L: [o for o in L if not same(o)] + [dict(t, name=f"{time.time_ns()}_{t['mode']}")])
    write_json(RECENT, ([b for b in read_json(RECENT) or [] if b != base] + [base])[-30:])
    return ahead


class Progress:
    """后台任务的进度：每 2 秒写一次「进度.json」，进度小窗和 wait 命令读它。"""

    def __init__(self, base, t, name):
        old = read_json(rec(base, "进度.json")) or {}
        self.base, self.name, self.f, self.logf = base, name, rec(base, "进度.json"), rec(base, "日志.txt")
        self.d = dict(state="运行", mode=t["mode"], label=t.get("label", ""), base=base, t0=old.get("t0") if old.get("state") == "运行" else time.time(), total=0, k=0, got=0, title="", msg="", note=t.get("note", ""), nid=t.get("nid"), pid=os.getpid(), beat=time.time())
        self.lock, self.off, self.net = threading.Lock(), threading.Event(), None
        self.write()
        self.th = threading.Thread(target=self._beat, daemon=True)
        self.th.start()

    def set(self, **kw):
        with self.lock:
            self.d.update(kw)

    def log(self, s):
        with self.lock:
            line = [x for x in s.strip().splitlines() if x.strip()]
            if line:
                self.d["msg"] = line[-1].strip()[:120]
            try:
                with open(self.logf, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%m-%d %H:%M:%S ") + s + "\n")
            except OSError:
                pass

    def write(self):
        rest = self.net.notes(False) if self.net and not self.off.is_set() else ""      # 哪些网站正在歇着：写进进度，小窗和 wait 都会说
        if rest and rest != self.d.get("rest"):
            self.log(f"（{rest}。别的途径照常下载，已经下好的都存着。）")
        with self.lock:
            self.d.update(beat=time.time(), rest=rest, busy=getattr(self.net, "doing", {}).get(self.d.get("now"), ""), wall=sum(w == "要人机验证" for w in list(self.net.wall.values())) if self.net else 0)
            d = dict(self.d)
        try:
            write_json(self.f, d)
            write_json(LOCK, dict(pid=os.getpid(), beat=d["beat"], base=self.base, task=self.name))
        except OSError:
            pass

    def _beat(self):
        while not self.off.wait(2):
            self.write()

    def end(self, state, msg):
        self.off.set()
        self.th.join(10)
        self.set(state=state, msg=msg, title="")
        self.write()


def tidy():
    """系统临时文件夹里一天前留下的半成品（进程被中途关掉时会剩下）：清掉。"""
    for d, days in [(os.path.join(TMP, x), 1) for x in ("下载中", "暂存", "人机协同", "更新")] + [(os.path.join(HOME, "缓存"), 30)]:      # 最后一个：8.0 和更早的版本，查过的结果一条存一个文件，现在都记在账本里
        try:
            for x in os.listdir(d)[:3000]:
                f = os.path.join(d, x)
                if time.time() - os.path.getmtime(f) > days * 86400:
                    rmtree(f) if os.path.isdir(f) else rm(f)
        except OSError:
            pass


def work(deadline=None):
    """后台进程的主循环。deadline：在 wait 命令里代做时，到点就停（下次接着做）。"""
    os.makedirs(TASKS, exist_ok=True)
    me = os.getpid()
    if not deadline:
        tidy()
    while True:
        with Hold():                                    # 已经有一个后台进程：它做完手上的会接着做队列里的
            if (read_json(LOCK) or {}).get("pid") != me and worker_alive():
                return
            write_json(LOCK, dict(pid=me, beat=time.time()))
        try:
            while queue():
                t = queue()[0]
                if os.path.isdir(t["base"]) and not task(t, t["name"], deadline):
                    return                              # 到点了，没做完：任务留在队列里
                requeue(lambda L: [o for o in L if o["name"] != t["name"]])
                for o in queue():                       # 排在后面的往前挪一位
                    d = read_json(rec(o["base"], "进度.json"))
                    if d and d.get("state") == "排队":
                        write_json(rec(o["base"], "进度.json"), dict(d, ahead=max(0, d.get("ahead", 1) - 1), beat=time.time()))
            if not deadline and (read_json(DEAD) or {}).get("n"):
                write_json(DEAD, {})
        finally:
            try:
                if (read_json(LOCK) or {}).get("pid") == me:
                    write_json(LOCK, {})
            except OSError:
                pass
        if not queue():                                 # 放开之后再看一眼：刚好有新任务进来就接着做
            return


def again(base, mode):
    """中断以后怎么接着做。"""
    return "重新运行刚才列目录的那条命令" if mode == "plan" else f"运行 run.py go \"{base}\" "


def task(t, name, deadline):
    """做一个任务。返回 False 表示到点了、还没做完。"""
    base = t["base"]
    P = Progress(base, t, name)
    OUT[0] = P.log
    try:
        text = {"plan": do_plan, "go": do_go, "human": do_human}[t["mode"]](t, P, deadline)
        if text is None:
            P.end("运行", "这一段时间用完了，下次接着做")
            return False
        if t.get("next"):                               # 目录列好了，不用问用户：接着下载
            if (read_json(rec(base, "停止")) or {}).get("task") != name:
                P.end("运行", text)
                enqueue(t["next"])
                return True
            text = f"【已按要求停下】论文目录已经列好，还没有开始下载。用户说接着下载时，运行 run.py go \"{base}\""
        with open(rec(base, "结果.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        P.end("完成", text.strip().splitlines()[0][:120])
    except SystemExit as e:
        text = f"【没做成】{e.code}"
        with open(rec(base, "结果.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        P.end("出错", str(e.code).splitlines()[0][:120])
    except Exception as e:                              # 不让一个任务的意外拖垮后面排队的
        P.log(traceback.format_exc())
        text = f"【出错了】{type(e).__name__}：{str(e)[:300]}\n详细记录在 {rec(base, '日志.txt')}\n{again(base, t['mode'])}会接着做；总是出错的话，请把日志交给作者。"
        with open(rec(base, "结果.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        P.end("出错", f"{type(e).__name__}：{str(e)[:80]}")
    finally:
        OUT[0] = None
    return True


class Later:
    """一批论文的批量打听结果（Semantic Scholar、CORE）。在后台线程里问，下载不用等它开场；谁用到谁等，最多等到 end，等不到先当没有。
    问成了的记在「打听.json」：中断后接着下、换方案重下，都不用再问一遍。"""
    lock = threading.Lock()

    def __init__(self, base, name, fn, net, papers, end, kf=lambda p: p["doi"]):
        """papers：论文列表，或者一个返回列表的函数（要等别的打听结果才知道问哪些时用）。kf：记「问过了」用的键。"""
        self.f, self.name, self.end, self.ok = rec(base, "打听.json"), name, end, threading.Event()
        old = (read_json(self.f) or {}).get(name) or {}
        if time.time() - old.get("t", 0) > 3 * 86400:
            old = {}
        self.d, asked = dict(old.get("got") or {}), set(old.get("asked") or [])
        if time.time() - old.get("fail", 0) < 600:      # 十分钟内刚问过、没问成：这次不问了
            self.ok.set()
        else:
            threading.Thread(target=self._ask, args=(fn, net, papers, kf, asked, old.get("t") or time.time()), daemon=True).start()

    def _ask(self, fn, net, papers, kf, asked, t):
        done = set()
        try:
            todo = [p for p in (papers() if callable(papers) else papers) if kf(p) and kf(p) not in asked]
            if not todo:                                # 都问过了
                return self.ok.set()
            self.d.update(fn(net, todo, done) or {})
        except Exception:                               # 打听不成，不该拖累下载
            pass
        with Later.lock:
            d = read_json(self.f) or {}
            d[self.name] = dict(t=t, got=self.d, asked=sorted(asked | done), fail=0 if done or (getattr(net, "stop", None) and net.stop()) else time.time())      # 用户叫停造成的没问成不算数，接着下时照样问
            try:
                write_json(self.f, d)
            except OSError:
                pass
        self.ok.set()

    def _d(self):
        self.ok.wait(max(0, self.end - time.time()))
        return self.d

    def get(self, k, default=None):
        return self._d().get(k, default)

    def __contains__(self, k):
        return k in self._d()


class Job:
    """一次任务：多线程处理每篇论文，每完成一步就存档。"""

    def __init__(self, base, S, net, prog=None, deadline=None):
        from who import Name
        import fetch, rank, report
        self.base, self.S, self.net, self.F, self.R, self.K = base, S, net, fetch, report, rank
        self.org = S["who"].get("kind") in ("org", "set")      # 不是按人下载的：没有「本人是第几作者」这回事
        self.me, self.lock = None if self.org else Name(S["who"]["zh"], S["who"]["en"]), threading.RLock()
        self.stage = os.path.join(TMP, "暂存", hashlib.sha1(os.path.normcase(os.path.abspath(base)).encode()).hexdigest()[:12])      # 等着验真的 PDF 先放在系统临时文件夹里
        self.ctx = {"s2": {}, "core": {}, "arxiv": {}, "links": S.get("links", []), "halt": self.halt, "cut": set(), "part": None}
        self.names = {os.path.basename(p["dir"]).lower(): p["n"] for p in S["papers"] if p.get("dir")}
        self.prog, self.deadline, self.act, self.cnt, self.all = prog, deadline, [], 0, []
        self.ck, self.ck_t, self.st, self.st_t, self.check = None, 0, False, 0, None      # check：后台核验撤稿和更正的那一位（notice.Check）
        if hasattr(net, "stop"):
            net.stop = self.stopped                     # 用户一叫停，联网那一层就不再发新的请求
        self.room = naming.FULL - (max(len(base) + 1 + max(len(x) for x in rank.NAME.values()), len(rec(base)) + 1 + max(map(len, KEPT))) + 1) - 1      # 论文文件夹名和里面的 PDF 名，加起来能有多长

    def back(self):
        """数据集反查的结果：开头在后台批量查，这里等它查完。那个库很慢：等的时候用户叫停了（或者到点了），就不等了。"""
        f = self.ctx.get("back")
        while f and not f.done() and not self.halt():
            time.sleep(.25)
        return f.result() if f and f.done() else None

    def verify(self, p):
        """起名之前先核验好：有没有撤稿、更正，准确的发表时间。成批下载时后台已经在查，等它自己那一批；单独添加一篇的，现查。"""
        if self.check:
            self.check.wait(p)
        elif self.net is not None and (p.get("news") or {}).get("when") != time.strftime("%Y-%m-%d"):
            import notice
            try:
                notice.look(self.net, [p], self.S.get("other") or [])
            except Exception:                           # 核验不成，不该耽误论文放进文件夹
                pass

    def notices(self, p):
        """撤回通知、勘误、评论和回复：下载到这篇的文件夹里。"""
        if p.get("file") and self.net is not None and (p.get("news") or {}).get("items"):
            import notice
            os.makedirs(self.stage, exist_ok=True)
            notice.fetch_all(self.net, p, self.folder(p), self.stage, self.halt)

    def save(self):
        with self.lock:
            write_json(state_file(self.base), self.S)

    def stopped(self):
        """用户有没有叫停这个任务。停止的记号里写着任务名：以前留下的旧记号不算数，所以用不着去删它。"""
        if time.time() - self.st_t > .5:
            d = read_json(rec(self.base, "停止"))
            self.st_t, self.st = time.time(), isinstance(d, dict) and bool(d.get("task")) and d.get("task") == getattr(self.prog, "name", None)
        return self.st

    def halt(self):
        return self.stopped() or bool(self.deadline and time.time() > self.deadline)

    def trip(self):
        """这一趟（同一条 go 命令）已经处理过哪些论文。中途到点、后台进程意外没了，接着做时从断的地方继续，不把没下到的从头再试一遍。"""
        name = getattr(self.prog, "name", "")
        d = read_json(rec(self.base, "本轮.json")) or {}
        self.ck = d if name and d.get("task") == name else {"task": name, "done": {}, "until": {}, "part": {}}
        self.ctx["part"] = self.ck.setdefault("part", {})
        return self.ck

    def retry(self, L):
        """新一轮只重试上一轮出故障的网址：别的都有结论了，不再去敲门。"""
        for p in L:
            self.ctx["part"].setdefault(str(p["n"]), [u for u, w in (p.get("saw") or {}).items() if not self.F.TEMP.search(w)])

    def mark(self, force=False):
        if self.ck and (force or time.time() - self.ck_t > 1):
            self.ck_t = time.time()
            try:
                write_json(rec(self.base, "本轮.json"), self.ck)
            except OSError:
                pass

    def tick(self, note=""):
        if self.prog:
            n, got = len(self.all), sum(bool(p.get("file")) for p in self.all)
            if got - self.cnt > len(self.act):          # 再下载一次、第 2 轮：手上已有的也在找更好的版本，「第几篇」不会动，说清还剩多少，免得像卡住了
                note += f"（已经下好的也在找正式版，这一轮还剩 {n - self.cnt} 篇）"
            elif got == n and self.act and (self.S.get("opt") or {}).get("data"):
                note += "（正文都下好了，正在收它的附件和数据）"
            self.prog.set(total=n, k=min(max(self.cnt, got) + 1, n), got=got, title=(brief(self.act[-1]["title"], 70) if self.act else "") + note, now=self.act[-1]["n"] if self.act else None)      # 几篇同时在下：「第几篇」不能比「已经下载」的还小

    # ---------- 作者类型 ----------
    def keep(self, p):
        return self.S["opt"]["role"] == "all" or self.R.is_main(p)

    def select(self):
        """按这次选的范围挑出要处理的论文，其余的记下没选的原因。"""
        o, L = self.S["opt"], []
        for p in self.S["papers"]:
            for k in ("use", "need", "unsure", "skip"):
                p.pop(k, None)
            if p["status"] == "排除":
                continue
            if p.get("tier", 4) > o["tier"]:
                p["skip"] = f"期刊档次是 {self.K.NAME[p.get('tier', 4)]}，不在这次选的范围里"
            elif o["role"] == "main" and not (self.R.is_main(p) or self.R.unknown(p)):
                p["skip"] = ("不是第一作者单位，也不是通讯作者单位" if self.org else f"不是主要作者（{self.R.place(p)}）")
            else:
                p["use"] = True
                L.append(p)
        L.sort(key=lambda p: (p.get("tier", 4), -(p["year"] or 0)))        # 档次高的先下
        self.all = L
        return L

    def settle_role(self, p, pages):
        import pdfcheck
        r, out = pdfcheck.role(pages, self.me, p["me"], p["nauth"]), []
        if r["first"]:
            out.append("共同第一作者" if r["cofirst"] else "第一作者")
        elif r["cofirst"]:
            out.append("共同第一作者")
        if r["corr"] or "通讯作者" in p["role"]:
            out.append("通讯作者")
        if not out and p["me"] == p["nauth"] - 1 and r["corr"] is None and not p["ncorr"] and not p.get("many"):
            p["last"] = True                            # 正文和论文库都没写谁是通讯作者
        p["role"], p["role2"] = out, True

    # ---------- 放进文件夹 ----------
    def top(self, p):
        """这篇该放在哪个文件夹下面。主文件夹里只有四个档次，放的都是下载到了的论文；拿不准是不是本人的、没下到正文只有补充文件的，和进度存在一起（见 common.rec）。"""
        a = "待核" if p["status"] == "待核" else "不是本人" if p["status"] == "排除" else "" if p.get("file") else "没下到正文"
        return rec(self.base, a) if a else os.path.join(self.base, self.K.NAME[p.get("tier", 4)])

    def folder(self, p):
        """这篇的文件夹（不在这里建，存东西的时候才建）。该放的地方后来变了，题目、发表时间改了，就把整个文件夹搬过去、改好名字。"""
        top, d, n = self.top(p), p.get("dir"), naming.folder(p, self.room)
        with self.lock:
            x = n if self.names.get(n.lower(), p["n"]) == p["n"] else f"{n}（{p['n']}）"      # 名字一样的另一篇：后面带上编号
            for k in [k for k, v in self.names.items() if v == p["n"]]:
                self.names.pop(k)
            self.names[x.lower()] = p["n"]
        dst = os.path.join(top, x)
        if d and os.path.isdir(d):
            if os.path.normcase(d) == os.path.normcase(dst):
                dst = d
            elif os.path.exists(dst) or not self.move(p, dst):
                return d                                # 搬不动（里面有文件正开着）就留在原来的文件夹里，下次再搬
        p["dir"] = dst
        return dst

    def entitle(self, p):
        """正文 PDF 照现在的信息改名：发表时间查准了、查到撤稿了、预印本换成正式版了。正被打开着、改不了名的，下次再改。"""
        f = p.get("file")
        if not f or os.path.dirname(f) == self.stage or not os.path.exists(f):
            return
        g = os.path.join(os.path.dirname(f), naming.pdf(p, naming.FULL - len(os.path.dirname(f)) - 1))
        if os.path.basename(f) != os.path.basename(g) and (os.path.normcase(f) == os.path.normcase(g) or not os.path.exists(g)) and shift(f, g):
            p["file"] = g

    def move(self, p, dst):
        """把一篇的文件夹整个搬到 dst。"""
        d = p["dir"]
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if not shift(d, dst):
            return False
        if p.get("file") and os.path.normcase(os.path.dirname(p["file"])) == os.path.normcase(d):
            p["file"] = os.path.join(dst, os.path.basename(p["file"]))
        p["dir"] = dst
        return True

    def arrange(self):
        """每篇都放进该在的文件夹，名字也照现在的规则。以前的版本下载的，在这里搬成现在的样子：只有四个档次，文件夹叫「发表时间_期刊_题目」，正文不再叫 Paper.pdf。"""
        n = 0
        self.rename()
        for p in self.S["papers"]:
            d, f = p.get("dir"), p.get("file")
            if d and os.path.isdir(d):
                self.folder(p)
                self.entitle(p)
                if (p["dir"], p.get("file")) != (d, f):
                    self.note(p)                        # info.txt 也照现在的写法重写
                n += os.path.normcase(os.path.dirname(p["dir"])) != os.path.normcase(self.top(p))
        for q in self.S.get("gone") or []:              # 以前单独列过、现在不单独算一篇的（并进正式发表的那一篇了，或者只是题录）：不留在档次文件夹里
            dst = os.path.join(rec(self.base, q["to"]), os.path.basename(q["dir"]))
            if os.path.isdir(q["dir"]) and os.path.normcase(q["dir"]) != os.path.normcase(dst):
                n += os.path.exists(dst) or not self.move(q, dst)
        self.S["stuck"] = n                             # 正被别的程序占着、没搬动的

    def rename(self):
        """旧版本的档次文件夹（Top5%）整个改成现在的名字（Top5%（1区））：用户自己放在里面的东西也跟着走。改不动的（里面有文件正开着），随后一篇一篇搬。"""
        for k, a in self.K.FORMER.items():
            old, new = os.path.join(self.base, a), os.path.join(self.base, self.K.NAME[k])
            if not os.path.isdir(old) or os.path.exists(new):
                continue
            try:
                os.rename(old, new)
            except OSError:
                continue
            for p in self.S["papers"] + (self.S.get("gone") or []):
                for x in ("dir", "file", "prev"):
                    if os.path.normcase(p.get(x) or "").startswith(os.path.normcase(old + os.sep)):
                        p[x] = new + p[x][len(old):]
            self.save()                                 # 马上记下来：这时候被打断，也找得到文件

    def put(self, p):
        """暂存的 PDF → 放进这篇的文件夹。原来有一个差一些的版本（prev），就盖掉：先把旧的改成新名字再盖，用不着去删它。"""
        if p.get("file") and os.path.dirname(p["file"]) == self.stage and os.path.exists(p["file"]):
            d, old = self.folder(p), p.pop("prev", None)
            f, old = os.path.join(d, naming.pdf(p, naming.FULL - len(d) - 1)), old and os.path.join(d, os.path.basename(old))
            if old and os.path.exists(old) and os.path.normcase(old) != os.path.normcase(f) and not (not os.path.exists(f) and shift(old, f)):
                rm(old)
            mv(p["file"], f)
            p["file"] = f

    def note(self, p):
        """有东西存下来的才留文件夹、写 info.txt；什么都没下到的只列在下载清单里。"""
        d = self.folder(p)
        self.entitle(p)
        if self.R.saved(p):
            return self.R.info(p, d, self.S["opt"].get("data", True))
        if os.path.isdir(d):
            f = os.path.join(d, "info.txt")
            if os.path.exists(f) and os.listdir(d) == ["info.txt"]:
                rm(f)
            if not os.listdir(d):
                rm(d)

    def refuse(self, p):
        """作者类型不符合要求：不收。正文没下到、分不清是不是共同第一或通讯作者的，标成「没查清」，后面还会再找。"""
        p.pop("prev", None)
        unsure = not p.get("role2")
        p.update(use=False, need=False, unsure=unsure, skip="正文没下到，分不清是不是共同第一作者或通讯作者" if unsure else "看过正文：不是主要作者")
        if p.get("file") and os.path.dirname(p["file"]) == self.stage:
            rm(p["file"])
        p["file"] = p["ver"] = None

    def lost(self, p):
        """有数据文件是因为网络断了才没下到的，或者出版社的网页当时没连上。"""
        return p.get("supp_why") == "当时连不上" or any(self.F.TEMP.search(d["state"]) for d in p.get("data") or [])

    def one(self, p, only=None):
        """一篇论文的完整流程。"""
        import data
        o = self.S["opt"]
        if p.get("file") and not os.path.exists(p["file"]):
            p["file"] = p["ver"] = None                 # 用户删掉了：重新下
        text, halt, old = None, self.halt if only is None else None, p.get("file")
        if only is not None or self.F.RANK.get(p.get("ver"), 0) < 4 and not (p["is_pre"] and p.get("file")):
            if only is None and self.ctx["part"] is not None:
                with self.lock:
                    self.ctx["part"].setdefault(str(p["n"]), [])
            text = self.F.get(self.net, p, self.ctx, self.stage, only)
        fresh = bool(p.get("file")) and os.path.dirname(p["file"]) == self.stage      # 这次真的下到了新文件
        if fresh and old and old != p["file"]:
            p["prev"] = old
        cut = p["n"] in self.ctx["cut"]                 # 中途停下的：只试了一部分途径。手上有的先存好，这篇不算做完，下次接着试
        self.ctx["cut"].discard(p["n"])
        if text and self.me and not p.get("role2"):
            self.settle_role(p, text)
        if not self.keep(p):
            self.refuse(p)
            if p["unsure"] and not cut:
                p["open"], p["hand"] = self.F.publisher(self.net, p, browser=True) if p["doi"] else "", self.F.by_hand(p)
            self.save()
            return "cut" if cut else None
        p.update(use=True, unsure=False)
        p.pop("skip", None)
        if p["status"] == "待核" and text:              # 用正文再找证据：本人的邮箱
            t = re.sub(r"\s", "", "\n".join(text[:2] + text[-1:])).lower()
            hit = [m for m in self.S["who"]["mails"] if m in t]
            if hit:
                p.update(status="确认", why=f"正文里有本人的邮箱（{hit[0]}）；" + p["why"][3:])
        self.verify(p)
        self.put(p)
        if o["data"] and (fresh if only is not None else p.get("got_data") != data.VER):      # 只试几个网址、又没拿到新文件的：补充文件已经找过了，不再找一遍
            cut = cut or bool(halt and halt())
            if not cut:
                if text is None and p.get("file"):
                    import pdfcheck
                    text = pdfcheck.read(p["file"])[0]
                back = self.back()
                cut = bool(halt and halt())             # 等反查结果的时候被叫停：这一篇的补充文件留到下次收
            if not cut:
                p["data"] = data.collect(self.net, p, text, self.folder(p), o["max_mb"] * MB, o["paper_mb"] * MB, back, halt)
                cut = bool(halt and halt())
                p["got_data"] = data.VER if text and not cut and not self.lost(p) and not data.retry(p) else None      # 收到一半被叫停的、附件网页暂时打不开的不算收完，下次接着收
        txt = os.path.join(self.folder(p), "正文文字版（没有PDF）.txt")
        if not p.get("file"):                           # 没有 PDF，但 PMC 有作者手稿的文字版：先存一份能读的
            for n, z, u in [] if cut else self.F.s3_list(self.net, p):
                if n.endswith(".txt") and self.net.save(u, txt, 20 * MB)[0] == "好":
                    p["txt"] = True
        elif p.pop("txt", None):
            rm(txt)
        for k in ("s3", "html"):
            p.pop(k, None)
        p["need"] = not self.R.formal(p)
        if p["need"] and p["doi"] and not cut:
            p["open"] = self.F.publisher(self.net, p, browser=True)
        p["hand"] = self.F.by_hand(p) if p["need"] else None
        self.notices(p)
        self.note(p)
        self.save()
        return "cut" if cut else None

    def many(self, L, workers=16, note="", key=None):
        """key：这是这一趟的第几轮；给了就记下处理过的论文，接着做时跳过。"""
        self.cnt = len(self.all) - len(L)
        done = self.ck["done"].setdefault(key, []) if key and self.ck else None
        seen = set(done or [])

        def run(p):
            if self.halt():
                return
            if p["n"] in seen:
                with self.lock:
                    self.cnt += 1
                return
            with self.lock:
                self.act.append(p)
                self.tick(note)
            cut = False
            try:
                cut = self.one(p) == "cut"
            finally:
                with self.lock:
                    self.act.remove(p)
                    if not cut:                         # 中途停下的不算做完：下次接着试它没试过的途径
                        self.cnt += 1
                        if done is not None:
                            done.append(p["n"])
                            self.ck["part"].pop(str(p["n"]), None)
                    self.tick(note)
                    self.mark()
        with ThreadPoolExecutor(workers) as ex:
            fs = {ex.submit(run, p): p for p in L}
            for f in as_completed(fs):
                e = f.exception()
                if e:
                    p = fs[f]
                    p.setdefault("tried", []).append(["脚本", "", f"出错：{type(e).__name__} {str(e)[:80]}"])
                    p["need"] = not self.R.formal(p)
        self.mark(True)
        self.save()

    def sweep(self):
        """空的文件夹不留：一篇论文都没有的档次、以前版本的「主要作者」「辅助作者」「_待核」。删不掉就留着，不碍事。"""
        def clear(d, deep):
            if not os.path.isdir(d):
                return
            for b in os.listdir(d) if deep else []:
                clear(os.path.join(d, b), deep - 1)
            rest = os.listdir(d)
            if JUNK.issuperset(rest):
                for x in rest:
                    rm(os.path.join(d, x))
                rm(d)
        for a in dict.fromkeys([*self.K.NAME.values(), *self.K.FORMER.values()]):
            clear(os.path.join(self.base, a), 1)
        for a in ("主要作者", "辅助作者", "_待核"):
            clear(os.path.join(self.base, a), 2)
        for a in ("待核", "不是本人", "没下到正文", "不再单列"):
            clear(rec(self.base, a), 1)
        clear(os.path.join(self.base, "_记录"), 1)
        rmtree(self.stage)

    def regrade(self, again=False):
        """照现在的分区表重新分档，随后由 arrange 搬到该放的文件夹。先前分区表没下载成功、论文都放在 others 里的，旧版本按别的规则分的，都要重算；again：用户说「重新分档」，可能刚放了自己的分区表。返回分区有变化的论文。"""
        old, L = self.K.stale(self.S), []
        if old and not self.K.T.get("zones") and self.net is not None:
            self.net.fresh()
            self.K.load(self.net)
        if (old or again) and self.K.T.get("zones"):
            for p in self.S["papers"]:
                was = p.get("tier_why"), p.get("zone")
                if "easyScholar" not in str(was[0]):    # 用户的密钥查来的：表里没有，重算会丢
                    self.K.grade(p)
                    L += [p] * (was != (p["tier_why"], p["zone"]) and os.path.isdir(p.get("dir") or ""))
            self.S.update(graded=True, ranked=self.K.RULES)
        return L

    def roles(self):
        """没有正文可看、分不清作者类型的：到 PMC 和期刊网页上逐篇查清楚，学术成果统计才数得准。"""
        import authors
        if self.me and self.net is not None and not self.halt():
            if self.prog:
                self.prog.set(title="（正在逐篇查清作者类型：是不是通讯作者、共同第一作者）")
            L = [p for p in self.S["papers"] if not p.get("web")]
            if authors.settle(self.net, self.S["papers"], self.me, self.halt):
                for p in L:
                    if p.get("web") and os.path.isdir(p.get("dir") or ""):
                        self.note(p)
                self.save()

    def finish(self, final=False, again=False):
        import notice
        L = self.regrade(again)
        self.arrange()
        for p in L + notice.share(self.S["papers"], self.folder):      # 分区变了的，info.txt 照着改；回复质疑的文章，常常就是这个人自己的另一篇论文
            self.note(p)
        self.R.tables(self.S, self.base)
        self.save()
        self.sweep()
        text = self.R.summary(self.S, self.base, final)
        try:                                            # 判断待核、交网址以后，再运行 wait 看到的也是最新的汇报
            os.makedirs(rec(self.base), exist_ok=True)
            with open(rec(self.base, "结果.txt"), "w", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            pass
        return text

    def match(self, path, first=None):
        """一个 PDF 是哪一篇：先对期望的那篇，再对其余的。对上就归档，返回那篇。"""
        import pdfcheck
        pages, m = pdfcheck.read(path)
        if not pages:
            return None
        sq, F = pdfcheck.squeeze("\n".join(pages[:3])), flat("\n".join(pages[:2]))
        L = [p for p in self.S["papers"] if p is not first and p["status"] != "排除" and (p.get("use") or p.get("unsure")) and (p["doi"] and p["doi"] in sq or any(len(flat(t)) > 20 and flat(t)[:60] in F for t in [p["title"]] + p.get("alt", [])))]
        for p in ([first] if first else []) + L:
            ok, ver = pdfcheck.check(pages, p, m)
            if ok and self.F.RANK[ver] > (self.F.RANK.get(p.get("ver"), 0) if p.get("file") else 0):
                return p, ver, pages
        return None

    def take(self, path, first=None, src="人机协同", move=True):
        r = self.match(path, first)
        if not r:
            return None
        p, ver, pages = r
        os.makedirs(self.stage, exist_ok=True)
        f, old = os.path.join(self.stage, f"{p['n']}.pdf"), p.get("file")
        (mv if move else shutil.copyfile)(path, f)
        p.update(file=f, ver=ver, src=src, url="", npage=len(pages), named=p.pop("moved", False), **{"prev": old} if old and old != f else {})
        p.setdefault("tried", []).append([src, "", "拿到" + ver])
        if self.me:
            p["role2"] = False
            self.settle_role(p, pages)
        if self.keep(p):
            p.pop("skip", None)
            self.one_after(p, pages)                    # 手上原来那个版本差一些：放进文件夹时盖掉
        else:
            self.refuse(p)
            if old and os.path.dirname(old) == p.get("dir"):
                rm(old)
                self.note(p)
        return p

    def one_after(self, p, pages):
        import data
        o = self.S["opt"]
        p["use"], p["unsure"] = True, False
        self.verify(p)
        self.put(p)
        if o["data"] and p.get("got_data") != data.VER:
            p["data"] = data.collect(self.net, p, pages, self.folder(p), o["max_mb"] * MB, o["paper_mb"] * MB, self.back())
            p["got_data"] = data.VER if not data.retry(p) else None
        if p.pop("txt", None):
            rm(os.path.join(self.folder(p), "正文文字版（没有PDF）.txt"))
        p["need"] = not self.R.formal(p)
        p["hand"] = self.F.by_hand(p) if p["need"] else None
        self.notices(p)
        self.note(p)


# ---------- 后台做的三件事 ----------
def do_plan(t, P, deadline=None):
    """列出论文目录，分好期刊档次，算出各方案的篇数。"""
    import rank, report, works
    base, net = t["base"], Net()
    if P:
        P.net = net                                     # 有网站正在歇着的，写进进度里
    net.store.tidy()
    T = read_json(os.path.join(PICK, t["pick"] + ".json"))
    if not T:
        raise SystemExit(f"人选编号 {t['pick']} 找不到了（一个月没用会清掉）。请重新运行 who 或 org。")
    old = state(base) or {}
    if old.get("layout") != 2:
        old = {}
    E, cut = {}, []
    if T["kind"] == "set":
        import cite

        def halt():
            """用户叫停了，或者这一段时间用完了（在 wait 命令里代做时）：认到一半先放下，查过的都记着，下次很快就接上。"""
            if P and (read_json(rec(base, "停止")) or {}).get("task") == P.name:
                cut.append("停")
            elif deadline and time.time() > deadline:
                cut.append("到点")
            return bool(cut)
        w, papers, other, miss = cite.gather(net, dict(T, dropped=t.get("drop") or []), say, halt)
        links = []
        if "停" in cut:
            raise SystemExit("已按要求停下，这批论文还没有认完。用户说接着做时，重新运行刚才那条命令：查过的都记着，很快就能接上。")
        if cut:
            return None
    elif T["kind"] == "org":
        import org
        T = dict(T, since=t.get("since") or T.get("since"), until=t.get("until") or T.get("until"))
        say(f"按署名单位列出 {T['name']} 的论文")
        w, papers, other, miss = org.gather(net, T, say)
        links = []
    else:
        w = T
        say(f"认定：{w['en'][0]}，ORCID {w['orcid'] or '没登记'}，{w['home_name']}。正在各个论文库里列目录")
        me, W, E, page, links, miss = works.gather(net, w, say)
        works.enrich(net, [works.doi_of(x.get("doi")) for x in W.values()], E)
        att = works.attribute(net, w, me, W, E, page, say, miss)
        papers, other = works.merge(W, att, E, False, say)
        if t.get("since") or t.get("until"):
            papers = [p for p in papers if (t.get("since") or 0) <= (p["year"] or 0) <= (t.get("until") or 9999)]
        w["mails"] = sorted(set(w["mails"]) | set(works.mails(E, papers, me)))
    if any(m.startswith("OpenAlex（作者编号）") or "目录没取全" in m for m in miss):      # 主要的论文库没查成：论文不全，不能拿它当「所有论文」往下做。以前列好的目录也不动
        raise SystemExit(f"{net.trouble()}，论文目录没有列全，所以没有往下做。" + ("恢复以后" if net.broke else "过几分钟") + "重新运行刚才那条命令，会接着做。" + ("额度是同一个网络的人共用的；常常不够用的话，可以自己去 openalex.org 申请一个免费密钥（见 README）。" if net.broke else ""))
    if net.broke:
        miss = [m for m in miss if m != "OpenAlex"] + [net.broke + "，恢复以后让 AI 重新列一次目录可以补齐"]
    fresh = {id(p) for p in papers}
    was, gone = follow(papers, other, old.get("papers", []), T["kind"] == "set")
    if T["kind"] == "set":
        for p in papers:
            p["now"] = id(p) in fresh                   # 这一次要的，还是这个文件夹里以前就下过的
            if not p["now"] and not w["loose"]:
                p.update({"from": "以前下载的，这一次没有列出来", "tags": [], "hint": ""})
        if w["loose"]:                                  # 零散下载的：以前没认出来的也留着
            w["lost"] += [dict(x, old=True) for x in (old.get("who") or {}).get("lost") or [] if x["text"] not in {y["text"] for y in w["lost"]}]
        w["spare"] = [p for p in w.get("spare") or [] if ident(p) not in was]
    top = max([p["n"] for p in old.get("papers", [])], default=0)
    for p in papers:                                    # 以前下过的接着用
        q = was.get(ident(p))
        if q:
            p.update({k: q[k] for k in CARRY if k in q})
            p["n"], p["was"] = q["n"], bool(q.get("was") or q["status"] == "确认")
            if p.get("ver") == "版本待核" and re.search(r"//(\w+\.)?arxiv\.org/", p.get("url") or ""):
                p["ver"] = "预印本"                     # 2.4 和以前不认识 2007 年以前的 arXiv 编号
            if old.get("ver") != VERSION and not p.get("file"):
                p.pop("searched", None)                 # 换了新版本：以前没找到的，重新在网上找一遍
            if q.get("role2") or q.get("web"):
                p["role"] = q["role"]
            if q.get("judged"):
                p.update(status=q["judged"], why=q["why"])
            elif q["status"] == "确认" and p["status"] == "待核" and old.get("ver") == VERSION:      # 同一个版本里证据变少了，多半是哪个库这次没查成。换了新版本的，按新的规则重新核对
                p.update(status="确认", why=q["why"])
    for i, p in enumerate([p for p in papers if ident(p) not in was], top + 1):      # 编号一旦给过就不变
        p["n"] = i
    say("正在给期刊分档")
    rank.load(net)
    rank.easy(net, papers)
    for p in papers:
        rank.grade(p)
    now = time.strftime("%Y-%m-%d %H:%M")
    o = t.get("opt") or dict(role="all", tier=None)
    S = dict(layout=2, who=w, label=t["label"], opt=old.get("opt"), want=o, half=old.get("half"), papers=papers, gone=(old.get("gone") or []) + gone, other=other, miss=list(dict.fromkeys(miss)), links=links, graded=bool(rank.T.get("zones")), ranked=rank.RULES, ver=VERSION, when=now, born=old.get("born") or old.get("when") or now, since=t.get("since"), until=t.get("until"), **({"doc": old["doc"]} if old.get("doc") else {}))
    write_json(state_file(base), S)
    n, role = len(report.whole(S, o["role"])), o["role"]
    if not n:
        return report.direct(S, base)
    if not o["tier"] and n >= report.MANY:
        return report.plan_table(S, base)
    few = n < report.MANY and not o["tier"] or T["kind"] != "set" and n < report.MANY and o["tier"] == 4
    o = dict(o, tier=o["tier"] or 4, auto=True)         # 不到 200 篇，或者用户一开始就说了范围：不用问，接着下载
    said = "只下载" + report.scope(o) + "的论文" if o["tier"] < 4 else "直接下载" + "全部论文" * (T["kind"] != "set")
    t["next"] = dict(mode="go", base=base, label=t["label"], plan=str(o["tier"]), opt=o, have=t.get("have", ""), nid=time.time_ns(), part=T["kind"] == "set" and any(not p["now"] for p in papers), note=f"{report.counted(S, role)}，{'不到 ' + str(report.MANY) + ' 篇，' if few else ''}{said}。{report.older(S)}")
    return t["next"]["note"]


def rested(net, L, wait):
    """有网站说请求太多、正歇着：10 分钟以内能歇完的，等它歇完再去；更久的不干等。返回 (等多少秒, 等的是哪些网站)。"""
    H = sorted(h for h in {x[1] for p in L for x in p.get("tried", [])} if net.resting(h) and net.rest[h][0] - time.time() < 600)
    return round(max([wait] + [net.rest[h][0] - time.time() + 3 for h in H])), H


def do_go(t, P, deadline=None):
    """下载选中的论文和补充文件。"""
    import rank, works
    base, net = t["base"], Net()
    if P:
        P.net = net                                     # 有网站正在歇着的，写进进度里
    net.store.tidy()
    S = state(base)
    o, old = t["opt"], S.get("opt") or {}
    for p in S["papers"]:
        if p.get("got_data") and not os.path.isdir(p.get("dir") or ""):
            p.pop("got_data")                           # 用户把这篇的文件夹删了：附件也重新下
    rank.load(net)
    S.update(graded=bool(rank.T.get("zones")), ranked=rank.RULES)
    if not S["graded"] and o["tier"] < 4:
        raise SystemExit("期刊分区表没有下载成功（连不上 GitHub 和它的镜像），现在分不了档，没法只下载这一部分期刊的论文。过几分钟再运行一次同样的命令；急着要的话，可以先下载所有论文（--plan 4），分区表下载到以后会自动重新分档。")
    works.fill(net, S["papers"])
    rank.easy(net, S["papers"])
    for p in S["papers"]:
        rank.grade(p)
        if any(old.get(k) != o[k] for k in ("data", "max_mb", "paper_mb")):
            p.pop("got_data", None)                     # 上限变了：补充文件重新收一遍
    S["opt"], S["asked"], S["half"] = o, 0, True        # half：还没下完。中途停下、出错，记号就留着，汇报时照实说
    S.pop("human", None)
    J = Job(base, S, net, P, deadline)
    ck = J.trip()
    L = J.select()
    S["part"] = bool(t.get("part"))                     # 往以前的文件夹里添了几篇：只下这一次要的，不把以前没下到的再试一遍（用户说「接着下载」时才全部再试）
    if S["part"]:
        L = J.all = [p for p in L if p.get("now", True)]
    say((f"{'这一次' if S['part'] else '全部论文'} {len(L)} 篇，" if o.get("auto") and o["tier"] == 4 else f"按方案 {t['plan']} 选中 {len(L)} 篇，") + (f"接着下载（这一趟已经处理过 {len(ck['done'].get('0', []))} 篇）" if ck["done"] else "开始下载"))
    pull(J, t, L, deadline)
    for _ in range(3):                                  # 按主题、说好要几篇的：没下到的从候选里补
        new = refill(J)
        if not new:
            break
        pull(J, {}, new, deadline, f"{new[0]['n']}:")
    J.roles()
    stopped = J.stopped()
    if J.halt() and not stopped:
        J.save()
        return None
    write_json(rec(base, "本轮.json"), {})              # 这一趟做完了
    S["half"] = stopped
    return (f"【已按要求停下，没有下完】已经下好的都留着；运行 run.py go \"{base}\" 会接着下。\n" if stopped else "") + J.finish()


def refill(J):
    """按主题下载、说好要几篇的：有没下到的，就从剩下的候选里按次序接着补，好让用户真的拿到这么多篇。返回补进来的论文。"""
    import rank, works
    S, W = J.S, J.S["who"]
    if W.get("how") != "topic" or J.halt():
        return []
    k, L = W["want"] - sum(bool(p.get("file")) for p in S["papers"] if p.get("now", True)), W.get("spare") or []
    if k < 1 or not L:
        return []
    new, W["spare"] = L[:k], L[k:]
    top = max(p["n"] for p in S["papers"])
    for i, p in enumerate(new, top + 1):
        p.update(n=i, now=True)
    works.fill(J.net, new)
    rank.easy(J.net, new)
    for p in new:
        rank.grade(p)
    S["papers"] += new
    W["filled"] = W.get("filled", 0) + len(new)
    say(f"有 {k} 篇没有下到，从候选里再补 {len(new)} 篇")
    L = J.select()
    if S["part"]:
        J.all = [p for p in L if p.get("now", True)]
    return [p for p in L if p["n"] > top]


def pull(J, t, L, deadline=None, tag=""):
    """把这一批下载一遍：成批打听，多线程下载正文和附件，碰到故障的隔一阵再试，最后等撤稿核验做完。tag：补的那几批，轮次分开记。"""
    import data, notice, works
    S, net, P, base, ck = J.S, J.net, J.prog, J.base, J.ck
    o = S["opt"]
    J.tick()
    P.set(title="（正在向各个论文库打听哪里能下载）")
    ns = {p["n"] for p in L}
    J.check = notice.Check(net, L + [p for p in S["papers"] if p["status"] != "排除" and p["n"] not in ns and S["who"].get("kind") != "set"], S["other"], J.halt)      # 没选中的也核验：最后要统计这个人的全部论文
    J.arrange()
    J.save()
    if t.get("have") and not t.get("had"):              # 用户手上已有的 PDF：认出来直接用，不重复下载
        fs = [os.path.join(r, f) for r, ds, ff in os.walk(t["have"]) if os.path.normcase(base) not in os.path.normcase(os.path.abspath(r)) for f in ff if f.lower().endswith(".pdf")][:5000]
        n = 0
        for i, f in enumerate(sorted(fs, key=lambda x: not re.match(r"(?i)paper\.pdf$|(\[[^\]]*\])*\d{4}(-\d\d){0,2}_", os.path.basename(x)))):      # 这个工具存的正文先认，别的（附件之类）往后放
            P.set(msg=f"正在认已有的文件 {i + 1}/{len(fs)}")
            n += bool(J.take(f, src="你已有的文件", move=False))
            if J.halt():
                break
        say(f"从已有的文件里认出 {n} 篇")
        J.save()
    L = [p for p in L if p.get("use")]
    if J.org:
        say("正在补查 PubMed Central 编号")
        works.late(net, [p for p in L if J.F.RANK.get(p.get("ver"), 0) < 4])
    L1 = [p for p in L if J.F.RANK.get(p.get("ver"), 0) < 4]       # 成批问两个大索引，后面就不用一篇一篇排队；边问边下，不让下载干等
    end = min(time.time() + 45, deadline or 9e18)
    J.ctx.update(s2=Later(base, "s2", J.F.s2_batch, net, L1, end), core=Later(base, "core", J.F.core_batch, net, L1, end))
    J.ctx["arxiv"] = Later(base, "arxiv", J.F.arxiv_batch, net, lambda: [p for p in L1 if not p["pre"] and not p["is_pre"] and p["doi"] not in J.ctx["s2"]],
                           min(time.time() + 150, deadline or 9e18), lambda p: flat(p["title"])[:80])      # Semantic Scholar 不认识的才去 arXiv 按题目找；它回得慢，多等一会儿
    if not o["data"]:
        J.many(L, key=tag + "0")
    else:
        ex = ThreadPoolExecutor(1)
        try:
            todo = [p for p in L if p.get("got_data") != data.VER]
            J.ctx["back"] = ex.submit(data.reverse, net, todo, J.halt)
            J.many(L, key=tag + "0")
            if not J.halt() and len(J.ctx["back"].result()) < len({p["doi"] for p in todo if p["doi"]}) and "DataCite（数据集反查）" not in S["miss"]:
                S["miss"].append("DataCite（数据集反查）")
        finally:
            ex.shutdown(wait=not J.halt())              # 被叫停了就不等那个慢库回话：它问完手上这一次自己会收场
    for k, wait in enumerate((45, 90)):                # 暂时连不上的，隔一阵再试
        L2 = [p for p in L if (not p.get("skip") or p.get("unsure")) and (J.F.again(p, net, k == 1) or k == 0 and J.lost(p))]
        if not L2 or J.halt():
            break
        wait, nap = rested(net, L2, wait)
        why = f"（{'、'.join(nap[:3])} 说请求太多，等它歇一歇）" if nap else ""
        a, b = sum(not p.get("file") for p in L2), sum(bool(p.get("file")) for p in L2)
        who = "、".join([f"{a} 篇还没下到的"] * bool(a) + [f"{b} 篇下到了、还想找更好版本的"] * bool(b))
        say(f"{who}，碰到网络或网站故障，{wait} 秒后再试第 {k + 2} 轮{why}")
        P.set(title=f"（{who}，碰到网络或网站故障，等 {wait} 秒再试第 {k + 2} 轮{why}）")
        end = ck["until"].setdefault(tag + str(k), time.time() + wait)       # 记下等到几点：中途被打断再接着做时，不从头再等
        J.mark(True)
        while time.time() < end and not J.halt():
            time.sleep(1)
        if J.halt():
            break
        net.fresh()
        J.retry(L2)
        n = lambda: sum(J.F.RANK.get(p.get("ver"), 0) for p in L2) - sum(J.lost(p) for p in L2)
        before = n()
        J.many(L2, note=f"（第 {k + 2} 轮重试）", key=tag + str(k + 1))
        if n() <= before:                               # 这一轮毫无收获：网站不是一时抖动，不再白等
            break
    if not J.halt():
        P.set(title="（正在核验有没有撤稿和更正）")
        J.check.join()


def do_human(t, P, deadline=None):
    """人机协同：浏览器逐篇去下载，要过人机验证时提醒用户。"""
    import human, rank
    base, net = t["base"], Net()
    S = state(base)
    rank.load(net)
    J = Job(base, S, net, P, deadline)
    J.all = [p for p in S["papers"] if p.get("use")]
    ck = J.trip()
    r = human.run(net, S, J.take, J.save, say, J.halt, prog=P, done=ck["done"].setdefault("人", []), mark=J.mark,
                  patience=t.get("patience", 5) * 60, daily=t.get("daily", 30), library=t.get("library") or "")
    stopped = J.stopped()
    if r.get("cut") and not stopped:                    # 这一段时间用完了：浏览器留着，下次接着做
        J.mark(True)
        J.save()
        return None
    if stopped:
        human.shut()
        r["note"] = r["note"] or "按要求中途停下了"
    write_json(rec(base, "本轮.json"), {})
    S["human"] = dict(r, when=time.strftime("%m-%d %H:%M"))
    return ("【已按要求停下，人机协同没有做完】再说一次「人机协同下载」会接着做。\n" if stopped else "") + J.finish()


# ---------- 命令 ----------
def choices(e, org=False):
    """认不定的时候：给每一位候选人存一个人选编号，把要问用户的整段话写好。返回 (那段话, 每一位接下来的命令)。org：机构；写成「再跑一次 org 的命令」，选定以后还要看论文是不是太多。"""
    import org as G, who, report
    M, n = G if org else who, "候选机构" if org else "候选人"
    L, cmd = [f"我查到有多个{n}：" if e.kind == "many" else f"没有查到和你说的完全一样的，只查到了下面 {len(e.people)} 个{n}："], []
    for i, w in enumerate(e.people, 1):
        w["picked"] = e.kind == "many"                  # 用户亲自选的，最后的汇报里就不用再提醒「如果不是这个人」
        L += ["", f"{n}{i}：{M.title(w)}"] + ["- " + x for x in M.facts(w)]
        cmd.append(f"{n}{i}：{org} --id {w['id']}" if org else f'{n}{i}：run.py plan {ticket(w)} --out "<保存位置>"')
    L += ["", f"（同名的还有{f' {e.more} 个机构' if org else f'大约 {e.more} 位，论文更少' + '，或者在那里的时间更短' * bool(e.people[0].get('asked'))}，没有列出来。）"] * bool(e.more and (e.kind == "many" or not org))
    L += ["", f"你要下载的论文的{'机构' if org else '人'}是哪个？ 回复“{n}X”", "", "（" + report.MORE[bool(org)].replace("如果不是这个" + ("机构" if org else "人"), "如果都不是").rstrip("。") + "。）"]
    return "\n".join(L), "\n".join(cmd)


def unsure(e, org=False):
    """who、org 认不定时说什么（org：机构用的命令，不是机构就不给）。有好几位候选人：请用户选。有出入、没查到：AI 先自己核实。"""
    import report
    text, cmd = choices(e, org) if e.people else ("", "")
    ask = f"发给用户以后停下等回答。英文的单位、地名、职称、学历和研究方向翻成中文，人名、编号、数字和论文题目照抄；每一位都要列，不要替用户选，不要加别的问题。\n{report.LINE}\n{text}\n{report.LINE}\n"
    then = f"用户选了以后不用再确认，马上运行对应的命令{'' if org else '（保存位置和别的参数照 SKILL.md 第二步写）'}：\n{cmd}\n都不是的话，按用户新给的信息重跑 {'org' if org else 'who'}。"
    if e.kind == "later":
        say(f"【现在查不了】{e}。\n【下一步】" + ("这不是人名或机构写错了，不要换写法反复重试：把上面这句话告诉用户，到时候再运行同一条命令。" if "额度" in str(e) else "过一两分钟再运行同一条命令；如果是 AI 工具的沙盒不让联网，先允许这条命令联网。连着两次都不行，就把上面这句话告诉用户。"))
        sys.exit(3)
    if e.kind == "many":
        say(f"【有 {len(e.people)} 个候选{'机构' if org else '人'}，要请用户选】{e}把下面两条线之间的话{ask}{then}")
        return
    say(f"【还不能确定】{e}")
    if e.people:
        say(f"\n【下一步】AI 先自己核实：网页搜索 1–2 次（{'机构名' if org else '姓名'} + 用户给的线索），看用户说的是不是下面其中一{'个' if org else '位'}。\n1. 核实了就是其中一{'个' if org else '位'}：不用问用户，用一句话告诉用户查到的是{'哪个机构' if org else '谁'}，然后直接运行对应的命令。\n"
            + ("2. 查到了官方的英文全名：用它重跑 org。\n" if org else "2. 查到他发表论文时用的是别的单位、别的英文名：用 --at、--en 重跑 who。\n") + f"3. 核实不了：把两条线之间的话{ask}{then}")
    elif org:
        say("\n【下一步】AI 先自己查出这个机构的官方英文全名再重跑；还是查不到，就请用户补充信息。")
    else:
        say("\n【下一步】AI 先自己想办法：网页搜索 1–2 次（姓名 + 用户给的线索），查出这个人发表论文时的单位和英文署名，再用 --at、--en 重跑；还是查不到，就请用户补充信息（现在或以前的单位、研究方向、导师、毕业年份、代表论文、ORCID）。")
    sys.exit(3)


def sparing(f):
    """查人、查机构的命令：防止 AI 陷进循环，把免费额度打穿、让网站把用户的网络封掉。一小时里查得太多就先停；同一条命令反复跑、额度快用完了，都在最后提醒一句。"""
    @functools.wraps(f)
    def go(a):
        net = Net()
        same, n = net.store.tick("查 " + json.dumps(vars(a), sort_keys=True, ensure_ascii=False, default=str), 1800), net.store.tick("查人", 3600)
        if n > 60:
            say(f"【先停一停】一小时里已经查了 {n} 次人（机构、主题）。再查下去会用光论文库的免费额度，还可能让用户的网络被网站封掉。\n"
                "【下一步】不要再运行 who、org、around、topic。把已经查到的告诉用户；确实有很多要查的，过一小时再接着。")
            sys.exit(3)
        try:
            return f(a, net)
        finally:
            for x in (f"这条命令半小时里已经运行了 {same} 次，结果不会变：不要再重复运行，照上面的【下一步】做。" if same > 3 else "", net.thrift()):
                if x:
                    say("【提醒】" + x)
    return go


@sparing
def who_(a, net):
    import who
    a.places = [x.strip(" \\") for s in a.at for x in s.split("|") if x.strip(" \\")]
    try:
        w = who.resolve(net, a)
    except who.Choose as e:
        return unsure(e)
    k = ticket(w)
    say("\n".join([f"【查到一位】人选编号 {k}", "姓名：" + who.title(w)] + who.facts(w) + ["认定依据：" + w["why"]] + ["没有当成候选人的同名者：" + "；".join(w.get("note") or [])] * bool(w.get("note"))))
    say("\n【下一步】只有这一位候选人：不要问用户是不是他，不要停下来等回答。\n"
        f"用一句话告诉用户查到的是谁（姓名、单位、研究方向，英文翻成中文），在同一条回复里接着运行：run.py plan {k} --out \"<保存位置>\"（要下的是他的课题组，就加 --label \"XX课题组\"）\n"
        "只有一种情况先不要往下做：上面的单位、研究方向和用户说的明显矛盾（例如用户说经济学院，查到的人做医学影像）。这时加上 --field \"研究方向的英文名\" 等线索重跑 who。")


@sparing
def org_(a, net):
    import org, who
    names = [x.strip(" \\") for x in a.name.split("|") if x.strip(" \\")]
    try:
        T = org.find(net, names, a.unit or "", a.since, a.until, a.id or "")
    except who.Choose as e:
        return unsure(e, f'run.py org "{a.name}"' + "".join(f' --{k} "{v}"' for k, v in (("unit", a.unit), ("label", a.label), ("since", a.since), ("until", a.until)) if v))
    T["label"] = a.label or names[0] + (f" {T['unit']}" if T["unit"] else "")
    k = ticket(T)
    say("\n".join([f"【查到这个机构】人选编号 {k}", "机构：" + org.title(T)] + org.facts(T)))
    if T["count"] > org.CAP:
        return say(f"\n【下一步】论文太多，一次最多列 {org.CAP} 篇：把上面的篇数告诉用户，请用户说一下要哪几年的，或者哪个学院、中心的，然后停下等回答。用户说了以后，加上 --since、--until 或 --unit 重跑本命令。")
    say("\n【下一步】只有这一个机构对得上：不要问用户是不是它，不要停下来等回答。\n"
        f"用一句话告诉用户查到的是哪个机构、大约多少篇（英文翻成中文），在同一条回复里接着运行：run.py plan {k} --out \"<保存位置>\"")


def ready():
    """后台进程留不住的电脑，要由 wait 命令接着做。"""
    if not kick():
        say("（这台电脑上后台进程留不住，改由 wait 命令接着做：多运行几次 wait 就行。）")


def options(a, was=None):
    """这次下哪些、补充文件的上限。没写的，照 was（列目录时就说好的，或者上一次的）；was 也没有，就用默认值。没说范围的 tier 是 None。"""
    was = was or {}
    if not was.get("lim") and was.get("max_mb") == 50 and was.get("paper_mb") == 100:      # 2.5 以前的默认上限，不是用户自己定的：换成现在的
        was = {k: v for k, v in was.items() if k not in ("max_mb", "paper_mb")}
    tier, main = parse_plan(a.plan) if a.plan else (None, False)
    return dict(role="main" if main or a.main or was.get("role") == "main" else "all", tier=tier or was.get("tier"), data=not a.no_data and was.get("data", True), lim=2,
                max_mb=a.max_mb or was.get("max_mb") or 100, paper_mb=was.get("paper_mb") or 0 if a.paper_mb is None else a.paper_mb)


def had(a):
    if a.have and not os.path.isdir(a.have):
        sys.exit(f"--have 给的文件夹不存在：{a.have}")
    return os.path.abspath(a.have) if a.have else ""


def begin(T, a, label, base, opt, **more):
    """清单、往外扩、按主题：认清楚了，直接在后台列目录，接着下载。"""
    if a.main:
        say("（--main 只对按人、按机构下载有用，这次没有用上。）")
    enqueue(dict(mode="plan", base=base, pick=ticket(T), label=label, since=None, until=None, opt=dict(opt, role="all"), have=had(a), **more), T)
    ready()
    window()
    say(f"已经在后台开始认论文、列目录，列完会自动接着下载：\n  {base}")
    say(f"【下一步】运行：run.py wait \"{base}\"（命令超时请设到 2 分钟以上；一次没等完就再运行一次）")


def called(f):
    """清单的叫法：给的是一篇论文、一份文稿（PDF、Word），下载的是它的参考文献；专门列清单的文件，就用文件名。"""
    n, e = os.path.splitext(f)
    return n + "的参考文献" if e.lower() in (".pdf", ".docx") and not re.search(r"(?i)文献|清单|列表|书目|目录|参考|bibliograph|(?<![a-z])(references?|refs?|list|reading)(?![a-z])", n) else n


def list_(a):
    """照清单下载。读清单只在本机上做，读完马上排进后台。"""
    import cite, sheet
    try:
        X, notes = sheet.read(a.items)
    except sheet.Bad as e:
        say(f"【读不了】{e}\n【下一步】照上面说的换一份文件；还是不行，就把文献一条一行存成一个文本文件（.txt），再用它运行本命令。")
        sys.exit(3)
    if not X:
        say("【没有读出文献】" + "；".join(notes) + "\n【下一步】把里面的文献（题目，或者整条参考文献、DOI）一条一行存成一个文本文件（.txt），再用它运行本命令。")
        sys.exit(3)
    files = list(dict.fromkeys(x["src"] for x in X if x.get("src")))
    label = a.label or (called(files[0]) + (f"等 {len(files)} 份清单" if len(files) > 1 else "") if files else "零散下载")
    T = dict(kind="set", how="list", name=label, entries=X, keys=cite.keys(X), files=files, notes=notes, loose=not files and not a.label)
    say(f"【读出 {len(X)} 条文献】" + "；".join(notes))
    for x in X[:2] + X[-1:] * (len(X) > 2):
        say(f"  第 {x['no']} 条：{cite.short(x, 110)}")
    if files:
        say("（条数和用户的清单明显对不上时，先 stop，再检查清单文件；对得上就不用管。）")
    opt = options(a)
    begin(T, a, label, base_of(a.out, label, T, ""), dict(opt, tier=opt["tier"] or 4))


@sparing
def around_(a, net):
    """从一篇论文往外扩：先认准是哪一篇，再排进后台。"""
    import cite, sheet, works
    try:
        W, note, X = cite.origin(net, a.items, lambda s: None)
    except sheet.Bad as e:
        say(f"【没有认出起点论文】{e}")
        f = next((x for x in a.items if x.lower().endswith(".pdf") and os.path.isfile(x)), "")
        if f:
            say(f"【下一步】先自己看一眼 PDF 第一页的题目和作者（不要问用户）：和上面「最像的」那一篇对得上，就用那一篇的题目再运行一次本命令；没有列出最像的，就用 PDF 上印的题目再运行一次。还是认不出、而用户要的是它的参考文献：改运行 run.py list \"{f}\"，直接从 PDF 末尾读出参考文献来下载。")
        sys.exit(3)
    w, refs, cites = W[0], a.refs or not a.cites, a.cites or not a.refs
    t = re.sub(r"\s+\S*…$", "…", brief(works.plain(w["title"]), 48))      # 截短时不把一个词切成两半
    label = a.label or (f"{t}的参考文献和引用它的论文" if refs and cites else f"{t}的参考文献" if refs else f"引用{t}的论文")
    I = [works.tail(x["id"]) for x in W]
    T = dict(kind="set", how="around", name=label, seed=W, ids=I, keys=I, refs=refs, cites=cites, top=a.top or cite.CITES, new=a.new, entries=X if refs else [])
    n, m = max(w.get("referenced_works_count") or len(w.get("referenced_works") or []), len(X)), sum(x.get("cited_by_count") or 0 for x in W)
    say(f"【起点论文】{cite.told(w)}" + (f"　DOI {works.doi_of(w.get('doi'))}" if w.get("doi") else "") + (f"\n（{note}）" if note else ""))
    say("要下载的：它自己" + (f"；它引用的论文，约 {n} 篇" if refs else "") + (f"；引用它的论文，一共约 {m} 篇" + (f"，取{'最新' if a.new else '被引用最多'}的 {T['top']} 篇" if m > T["top"] else "") if cites else ""))
    begin(T, a, label, base_of(a.out, label, T, ""), options(a))


@sparing
def topic_(a, net):
    """按主题找：列出候选，由 AI 去掉不切题的，再下载。"""
    import cite, sheet
    a.query = " ".join(a.query).strip(" '")             # Windows 的命令提示符不认单引号，会把检索式拆成几截：接回去
    n = max(1, min(a.n, 300))
    tier = parse_plan(a.plan)[0] if a.plan else 4
    try:
        P, total, other = cite.topic(net, a.query, a.since or 0, a.until or 0, a.review, n, tier, a.any, a.sort)
    except sheet.Bad as e:
        say(f"【现在查不了】{e}。\n【下一步】把这句话告诉用户，到时候再运行同一条命令，不要换写法反复重试。")
        sys.exit(3)
    if not P:
        say(f"【没有找到】检索式「{cite.words_of(a.query)}」没有查到论文。\n【下一步】换一种更宽的英文说法再查一次（少写一两个词；几个意思相近的词用 OR 连起来，放进括号）。连着三次都没有，就如实告诉用户。")
        sys.exit(3)
    L = P[:max(round(1.5 * n), n + 8)]
    top = max(p["at"] for p in L)
    label = a.label or cite.words_of(a.query).replace('"', "")[:60]
    T = dict(kind="set", how="topic", name=label, label=label, keys=[flat(cite.words_of(a.query)) + ("|综述" if a.review else "")], q=cite.words_of(a.query), n=n, total=total, since=a.since, until=a.until, review=a.review, tier=tier, sort=a.sort,
             any=a.any, order=[dict(W=p["W"], **{k: p[k] for k in ("at", "free", "title", "doi", "year", "oa")}) for p in L], closed=[{k: p[k] for k in ("at", "title", "doi", "year")} for p in P if not p["free"] and p["at"] < top], other=other)
    k = ticket(T)
    shut = sum(not p["free"] for p in L)
    say(f"【按主题找到】编号 {k}。一共查到约 {total} 篇，" + ("按相关程度" if a.sort == "relevant" else "在最相关的里面按被引次数" if a.sort == "cited" else "在最相关的里面按发表时间") + f"排，下面是前 {len(L)} 篇候选，要下载 {n} 篇" + ("" if a.any else "（能公开看全文的排在前面" + (f"，后面 {shut} 篇没有公开" if shut else "") + "）") + "。序号|年份|被引|期刊|题目")
    for i, p in enumerate(L, 1):
        say(f"{i}|{p['year']}|{p['cited']}|{brief(p['journal'], 30)}|{brief(p['title'], 120)}" + ("" if p["free"] else "|没有公开"))
    say(f"\n【下一步】AI 自己看题目，把不切题的去掉，不用问用户，直接运行：run.py plan {k} --out \"<保存位置>\" --drop <不切题的序号…>（只沾一点边、没有谈到用户要的那个问题的，也算不切题；都切题就不写 --drop；用户不要附件的加 --no-data）。脚本从剩下的里面按次序取前 {n} 篇" + ("" if a.any else "，有没下到的，自己接着往后补") + "。\n"
        f"去掉以后不够 {n} 篇：把检索式换一种更宽的说法重查一次（最多查三次）；还是不够，就下载这些，如实告诉用户。")


def plan_(a):
    if a.label and len(a.picks) > 1:
        sys.exit("--label 一次只能给一个人选编号用。")
    out, opt, have = [], options(a), had(a)
    for k in a.picks:
        T = read_json(os.path.join(PICK, k.upper() + ".json"))
        if not T:
            sys.exit(f"没有人选编号 {k}。请先运行 who（查人）、org（查机构）或 topic（按主题找）。")
        label = a.label or T.get("label") or T["name"]
        if T["kind"] == "set":                          # 按主题找到的：要几篇，用户早就说好了
            left = len(T.get("order") or []) - len({i for i in a.drop if 0 < i <= len(T.get("order") or [])})
            if T["how"] == "topic" and left < 1:
                sys.exit("候选论文全都去掉了，没有可以下载的。换一种检索式，重新运行 topic。")
            say(f"按主题「{label}」下载 {min(left, T['n'])} 篇" + (f"（去掉了 {len(set(a.drop))} 篇不切题的）" if a.drop else "") if T["how"] == "topic" else f"重新列一遍：{label}")
            base = base_of(a.out, label, T, "")
            enqueue(dict(mode="plan", base=base, pick=k.upper(), label=label, since=None, until=None, opt=dict(opt, role="all", tier=opt["tier"] or 4), have=have, drop=a.drop), T)
            out.append(base)
            continue
        base = base_of(a.out, label, T, T.get("unit") if T["kind"] == "org" else T.get("home_name") or T.get("inst"))
        enqueue(dict(mode="plan", base=base, pick=k.upper(), label=label, since=a.since, until=a.until, opt=opt, have=have), T)
        out.append(base)
    import report
    ready()
    window()
    say("已经在后台开始" + (f"列论文目录（{len(out)} 个，一般每个 1–3 分钟）" if any(x[:1].upper() != "S" for x in a.picks) else "") + (f"。不到 {report.MANY} 篇的，列完会自动接着下载全部" if not opt["tier"] else "。列完会自动接着下载") * any(x[:1].upper() != "S" for x in a.picks) + "：" + "".join(f"\n  {b}" for b in out))
    say("【下一步】运行：run.py wait" + "".join(f' "{b}"' for b in out) + "（命令超时请设到 2 分钟以上；一次没等完就再运行一次）")


def parse_plan(s):
    """方案 →（期刊档次 1–4，是不是只要主要作者的论文）。现在的写法是 1、2、3、4；2.0 的写法（A–D，或者 1B 这样两位）照样认。"""
    import rank
    t = re.sub(r"[\s方案，,、+\-：:。.]", "", s or "").upper()
    if re.fullmatch(r"[1-4]", t):
        return int(t), False
    if re.fullmatch(r"[A-D]", t):
        return rank.LETTER[t], False
    m = re.fullmatch(r"([12])([A-D])", t) or re.fullmatch(r"([A-D])([12])", t)
    if m:
        a, b = sorted(m.groups())
        return rank.LETTER[b], a == "1"
    sys.exit("--plan 写 1、2、3 或 4：方案1 = 该领域排名前 5% 的旗舰期刊；方案2 = 排名前 20% 的第 1 梯队期刊；方案3 = 排名前 50% 的主流期刊；方案4 = 所有论文。例如 --plan 2。")


def go_(a):
    import report
    jobs, have = [], had(a)
    for d in a.dirs:
        base, S = load(d)
        opt = options(a, S.get("want") if a.plan else S.get("opt") or S.get("want"))
        if a.plan:
            opt["auto"] = False
        elif S.get("opt"):                              # 接着下载：还是上一次的范围
            opt["auto"] = S["opt"].get("auto", False)
        elif opt["tier"] or len(report.whole(S, opt["role"])) < report.MANY:
            opt.update(tier=opt["tier"] or 4, auto=True)
        else:
            sys.exit(f"{S.get('label') or S['who']['name']}的论文到了 {report.MANY} 篇，要先请用户选方案。\n" + report.plan_table(S, base))
        jobs.append(dict(mode="go", base=base, label=S.get("label") or S["who"]["name"], plan=f"{opt['tier']}" + "（只要主要作者的论文）" * (opt["role"] == "main"), opt=opt, have=have))
    for t in jobs:
        enqueue(t)
    ready()
    shown, out = window(), [t["base"] for t in jobs]
    say("已经在后台开始下载：" + "".join(f"\n  {t['base']}（{report.scope(t['opt'])}{'；只要主要作者的论文' if t['opt']['role'] == 'main' else ''}）" for t in jobs))
    say(("进度小窗已经打开，每 2 秒刷新一次；关掉小窗不影响下载。" if shown else "") + "告诉用户：下载在后台进行，可以随时问进度，也可以说「停止下载」。")
    say("【下一步】运行：run.py wait" + "".join(f' "{b}"' for b in out) + "（命令超时请设到 2 分钟以上；每次返回一句进度，把这句话告诉用户，然后接着 wait，直到给出最后的汇报）")


def actives(fresh=False):
    """有后台任务在排队或在跑的文件夹。fresh：加上已经结束、但结果还没汇报过的。"""
    L = [t["base"] for t in queue()]
    if fresh:
        L += [b for b in read_json(RECENT) or [] if (read_json(rec(b, "进度.json")) or {"shown": 1}).get("shown") is not True]
    return list(dict.fromkeys(L))


def told(base):
    """这个文件夹最近一次的汇报。"""
    try:
        with open(rec(base, "结果.txt"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def news(base, d):
    """目录列完、不用问用户就接着下载了的：「共有多少篇，直接下载全部」这句话，一次任务只说一遍。"""
    L = read_json(TOLD) or {}
    if not d.get("note") or L.get(base) == d.get("nid"):
        return ""
    L[base] = d.get("nid")
    write_json(TOLD, dict(list(L.items())[-50:]))
    return d["note"]


def wait_(a):
    bases = [os.path.abspath(d) for d in a.dirs] or actives(True)
    if not bases:
        return say("现在没有后台任务，结果也都汇报过了。再看一遍某个文件夹的结果：run.py status <结果文件夹>")
    end = time.time() + max(1, a.sec)
    while True:
        st = {b: read_json(rec(b, "进度.json")) or {} for b in bases}
        todo = [b for b, d in st.items() if d.get("state") in ("排队", "运行")]
        for b in todo:                                  # 记录说在跑，可队列里已经没有它：后台进程中途没了
            if not busy(b):
                d = read_json(rec(b, "进度.json")) or {}        # 先看队列、再读一遍进度：任务刚好在这一刻正常结束的，不会被错标
                if d.get("state") in ("排队", "运行"):
                    write_json(rec(b, "进度.json"), dict(d, state="出错", msg=f"后台进程中途结束了，{again(b, d.get('mode'))}会接着做"))
        ask = [b for b, d in st.items() if d.get("state") == "完成" and d.get("mode") == "plan" and not d.get("shown")]      # 列好了、要请用户选方案的
        if not todo or time.time() >= end or ask and not any(st[b].get("mode") == "plan" for b in todo):
            break
        if not kick():                                  # 后台进程留不住：就在这条命令里做，到点为止
            work(deadline=end)
            continue
        time.sleep(1)
    now = {b: read_json(rec(b, "进度.json")) or {} for b in bases}
    busy_ = [b for b, d in now.items() if d.get("state") in ("排队", "运行")]
    listing = any(now[b].get("mode") == "plan" for b in busy_)
    for b in bases:
        d = now[b]
        if d.get("state") == "完成" and d.get("mode") == "plan" and not d.get("shown") and listing:
            say(f"【{d.get('label')}】目录列好了，要请用户选方案。等其余的目录也列完，一起问。")
        elif d.get("state") in ("完成", "出错"):
            text = told(b) or (d.get("msg", "") if d["state"] == "完成" else "")
            if d.get("shown") and len(bases) > 1:
                say(f"【{d.get('label')}】已经结束，前面汇报过了")
            else:
                say(text if d["state"] == "完成" or text else f"【{d.get('label')}】出错停下了：{d.get('msg')}")
                write_json(rec(b, "进度.json"), dict(d, shown=True))
        elif d:
            say(f"【{d.get('label')}】{news(b, d)}{progress_line(d)}" + (f"（{d['rest']}，别的途径照常）" if d.get("rest") else ""))
        else:
            say(f"这个文件夹没有后台任务：{b}")
    if busy_ and any(now[b].get("state") == "完成" and now[b].get("mode") == "plan" for b in ask) and not listing:
        say("【下一步】先把上面要用户选方案的话发给用户（几个人的放在同一条消息里），停下等回答；其余的在后台接着下载，不受影响。用户选了以后，运行上面的 go 命令，再接着 wait。")
    elif busy_:
        say("【下一步】还没结束：把上面这句进度告诉用户，不要停下来，接着再运行一次同样的 wait 命令。")


def stop_(a):
    bases = [os.path.abspath(d) for d in a.dirs] or actives()
    now, cur = running()
    hit = [t for t in queue() if t["base"] in bases]
    if not hit:
        return say("没有在跑的后台任务。")
    if cur in bases and any(t["name"] == now for t in hit):
        write_json(rec(cur, "停止"), dict(task=now))    # 正在跑的：让它自己收尾。记号里写着任务名，只对这一个任务管用
    requeue(lambda L: [t for t in L if t["base"] not in bases or t["name"] == now])
    for t in hit:
        if t["name"] != now:                            # 还在排队的：直接取消
            d = read_json(rec(t["base"], "进度.json")) or {}
            write_json(rec(t["base"], "进度.json"), dict(d, state="完成", msg="已取消（还没开始）"))
    if cur in bases:
        for _ in range(24):
            if (read_json(rec(cur, "进度.json")) or {}).get("state") != "运行":
                break
            time.sleep(.5)
        else:                                           # 12 秒还没停下：直接结束我们自己的后台进程，再替它把清单和汇报补上
            d = read_json(LOCK) or {}
            if d.get("base") == cur and alive(d.get("pid")):
                try:
                    os.kill(d["pid"], signal.SIGTERM)
                except OSError:
                    pass
            requeue(lambda L: [t for t in L if t["name"] != now])
            write_json(LOCK, {})
            if str(now).endswith("_human"):             # 人机协同用的那个浏览器窗口也关掉
                import human
                human.shut()
            write_json(rec(cur, "进度.json"), dict(read_json(rec(cur, "进度.json")) or {}, state="完成", msg=settle(cur, now), title=""))
            kick()
    say(f"已停下 {len(hit)} 个任务。已经下好的都留着。" + "".join(f"\n用户说接着下载时，{again(b, m)}" for b, m in dict((t["base"], t["mode"]) for t in hit).items()))
    text = told(cur) if cur in bases and str(now).endswith("_go") else ""
    if text:                                            # 停下时下到哪里了，直接给出来，不用再查一次
        say("\n" + text)
        write_json(rec(cur, "进度.json"), dict(read_json(rec(cur, "进度.json")) or {}, shown=True))


def settle(base, name):
    """后台进程是被强行结束的，没来得及收尾：用它存下来的状态补写清单和汇报，wait、status 才有东西可说。"""
    mode = str(name).rsplit("_", 1)[-1]
    text = {"plan": "【已按要求停下】论文目录还没列完；重新运行刚才那条命令会接着做。", "human": "【已按要求停下，人机协同没有做完】再说一次「人机协同下载」会接着做。\n"}.get(mode, f"【已按要求停下，没有下完】已经下好的都留着；运行 run.py go \"{base}\" 会接着下。\n")
    try:
        if mode != "plan":
            import rank
            S = state(base)
            if S and S.get("opt"):
                rank.load()
                text += Job(base, S, None).finish()
    except Exception:                                   # 补写不成也不要紧：停是已经停下了
        pass
    try:
        with open(rec(base, "结果.txt"), "w", encoding="utf-8") as f:
            f.write(text)
    except OSError:
        pass
    return text.splitlines()[0][:120]


def watch_(a):
    """给人看的：每 2 秒一行。"""
    tty, last = sys.stdout.isatty(), ""
    while True:
        bases = [os.path.abspath(d) for d in a.dirs] or [running()[1]] if a.dirs or running()[1] else actives()[:1]
        d = read_json(rec(bases[0], "进度.json")) if bases and bases[0] else None
        if not d:
            print("现在没有后台任务。")
            return
        line = f"【{d.get('label')}】{progress_line(d)}"
        if tty:
            print("\r" + line[:110].ljust(110), end="", flush=True)
        elif line != last:
            print(line, flush=True)
        last = line
        if d.get("state") in ("完成", "出错") and not queue():
            print()
            return
        time.sleep(2)


def idle(base):
    if busy(base):
        sys.exit(f"这个文件夹还有后台任务在跑，等它结束再做这一步：run.py wait \"{base}\"")


def judge(a):
    import rank
    base, S = load(a.dir)
    idle(base)
    net = Net()
    rank.load(net)
    J, mode, n = Job(base, S, net), "", 0
    by = {str(p["n"]): p for p in S["papers"]}
    seen = [p for p in S["papers"] if p.get("use") and p["status"] == "待核" and not p.get("left")][:40]      # 汇报里列给 AI 看过的那些
    for x in re.split(r"[\s,，、]+", " ".join(a.items)):
        if x in ("是", "否"):
            mode = x
        elif x in by and mode and by[x]["status"] == "待核":
            p, n = by[x], n + 1
            p["judged"] = p["status"] = "确认" if mode == "是" else "排除"
            p["why"] = ("AI 核对后确认；" if mode == "是" else "AI 核对后排除；") + p["why"]
            if mode == "否":
                p.update(use=False, need=False)         # 排除的只搬走，不删
    left = [p for p in seen if p["status"] == "待核"]
    for p in left:                                      # 看过了、拿不准的：不再催着判断
        p["left"] = True
    say(f"已记下 {n} 篇的判断" + (f"；{len(left)} 篇拿不准，不算进去，会列在下载清单里" if left else ""))
    J.roles()
    say("\n" + J.finish())


def missing(a):
    import report
    base, S = load(a.dir)
    L = [p for p in S["papers"] if p["status"] == "确认" and (p.get("need") or p.get("unsure")) and not report.formal(p) and (a.all or report.shut(p) and not p.get("searched"))]
    L.sort(key=lambda p: (bool(p.get("file")), p.get("tier", 4), bool(p.get("unsure")), not p["doi"], -(p["year"] or 0)))
    if not L:
        return say(f"没有要搜的了。看要发给用户的话：run.py status \"{base}\"")
    say(f"公开网络上还没找到全文的 {len(L)} 篇" + (f"，先列 {a.top} 篇，搜完再运行一次本命令" if len(L) > a.top else "") + "。编号|年份|期刊|DOI|题目|第一作者")
    for p in L[:a.top]:
        say(f"{p['n']}|{p['year']}|{p['journal'][:40]}|{p['doi'] or '无'}|{p['title'][:200]}|{p['authors'][0] if p['authors'] else ''}" + (f"|手上已有{p['ver']}" if p.get("file") else "") + ("|作者类型没查清" if p.get("unsure") else ""))
    say(f"\n每篇搜 1–2 次，找普通人不用学校权限就能看到【全文】的地方；只有摘要、要付费、要向作者索取的都不算。搜完一次写好：run.py add \"{base}\" <编号> <网址…> <编号> 全文 <网址> <编号> 无"
        "\n（网址直接交给脚本去下载、核对；网址前面写「全文」，表示搜索结果里看得出那里有全文；搜过没有就写「无」）")


def loose(J, S, paths):
    """用户自己手动下好的 PDF：认出是哪一篇，复制到该放的文件夹。原来的文件不动。"""
    fs, since = [], 0
    try:
        since = time.mktime(time.strptime(S.get("born") or S.get("when", ""), "%Y-%m-%d %H:%M")) - 86400
    except ValueError:
        pass
    for x in paths:
        if os.path.isdir(x):                            # 「下载」文件夹里往往有一大堆别的文件：只看第一次列目录以后才出现的
            q = [os.path.join(x, f) for f in os.listdir(x) if f.lower().endswith(".pdf")]
            fs += sorted((f for f in q if os.path.getmtime(f) > since), key=os.path.getmtime, reverse=True)[:300]
        else:
            fs.append(x)
    got = []
    for f in dict.fromkeys(fs):
        p = J.take(f, src="用户手动下载", move=False)
        if p:
            got.append(p["n"])
            say(f"{p['n']}：认出来了（{p.get('ver') or '作者类型不符合要求，没收'}）{p['title'][:80]}")
    say(f"看了 {len(fs)} 个 PDF，认出 {len(got)} 篇" + ("" if got else "。只认这次还缺的论文；PDF 要是全文，只有摘要的不收"))


def add(a):
    import rank
    base, S = load(a.dir)
    idle(base)
    if not S.get("opt"):
        sys.exit("还没开始下载。先运行 go。")
    net = Net()
    rank.load(net)
    J = Job(base, S, net)
    J.all = [p for p in S["papers"] if p.get("use")]
    by, nums, urls, todo, free, sure = {str(p["n"]): p for p in S["papers"]}, [], [], [], [], False
    for x in a.items + [None]:                          # 可以一次写好几篇：12 网址 网址 15 全文 网址 18 无
        if x is None or x in by:
            if nums and urls or x is None:
                todo += [(n, urls) for n in nums]
                nums, urls = [], []
            if x:
                nums.append(x)
            continue
        m = re.match(r"全文\s*[:：=]?\s*", x)
        if m:
            sure, x = True, x[m.end():]
        if x.startswith("http"):
            urls.append((x, sure))
            sure = False
        elif x and os.path.exists(x):
            urls.append((x, True)) if nums and os.path.isfile(x) else free.append(x)
        elif x in ("无", "没有"):
            urls.append(("", False))
    F, R, ask, jobs = J.F, J.R, [], {}
    for n, us in todo:                                  # 先挑掉明显不算的，同一篇写了两次的并在一起
        p, web, note, files = by[n], *jobs.get(n, ([], [], []))
        for u, v in us:
            h = urlparse(u).netloc.lower() if u.startswith("http") else ""
            if h and PIRATE.search(h):
                note.append(f"{h} 是没有授权的网站，没有用")
            elif h and F.ABSTRACT.search(h):
                note.append(f"{h} 只有摘要，或者要登录、付费，不算")
            elif h:
                web.append((u, v))
            elif u:
                files.append(u)
        S["asked"] = S.get("asked", 0) + (not p.get("searched"))
        p["searched"], jobs[n] = "AI", (web, note, files)
    import notice
    J.check = notice.Check(net, [by[n] for n in jobs], S.get("other") or [])
    with ThreadPoolExecutor(8) as ex:                   # 几篇同时下
        fs = {ex.submit(J.one, by[n], [u for u, _ in web]): n for n, (web, _, _) in jobs.items() if web}
        for f in as_completed(fs):
            if f.exception():
                jobs[fs[f]][1].append(f"出错：{type(f.exception()).__name__} {str(f.exception())[:80]}")
    for n, (web, note, files) in jobs.items():
        p = by[n]
        for f in files:
            J.take(f, p, src="用户提供的文件", move=False)
        saw = J.ctx.get("saw", {}).get(p["n"], {})
        for u, v in web if not R.formal(p) else []:
            h, why = urlparse(u).netloc.lower(), saw.get(u, "没试成")
            if "拿到" in why:
                continue
            if F.PAY.search(h) or h in ("doi.org", "dx.doi.org", urlparse(F.publisher(net, p)).netloc):
                note.append(f"{h} 是出版社的页面，没有登记为公开，要订阅才能看全文，不算")
            elif F.OFF.search(why) and not (v and F.LOGIN.search(h)):
                note.append(f"{h} {why}")
            elif v or F.FILE.search(u):                 # 脚本打不开，可是看得出有全文：请用户自己去下
                p["said"] = list(dict.fromkeys((p.get("said") or []) + [u]))
                note.append(f"{h} 脚本打不开（{why}），已经记进请用户手动下载的名单")
            else:
                ask.append(u)
                note.append(f"{h} 脚本打不开（{why}），看不到里面有没有全文，不算")
        if p.get("need") or p.get("unsure"):
            p["hand"] = F.by_hand(p)
            if p.get("need"):
                J.note(p)                               # 手动下载的网址也写进 info.txt
        say(f"{n}：" + (p.get("ver") and f"已有{p['ver']}全文" or ("可以请用户手动下载" if R.hand(p) else "还是没有")) + (f"（{'；'.join(dict.fromkeys(note))}）" if note else ""))
    if ask:
        say(f"（有 {len(ask)} 个网址脚本打不开，没有算进去。只有搜索结果里看得出那里有全文的，才用「编号 全文 网址」重新登记；只有摘要的、看不出来的，不要登记。）")
    if free:
        J.check = None
        loose(J, S, free)
    say("\n" + J.finish())


def human_(a):
    if not HUMAN:
        return say("人机协同已经停用，没有执行。要过人机验证的论文，改成把题目和链接列给用户，由用户自己在浏览器里下载。"
                   f"\n【下一步】运行 run.py status \"{os.path.abspath(a.dir)}\"，把里面要发给用户的话原样发出去。")
    base, S = load(a.dir)
    if not S.get("opt"):
        sys.exit("还没开始下载。先运行 go。")
    import human
    if not human.browser():
        sys.exit("没找到 Chrome 或 Edge，没法做人机协同。请装一个再运行。")
    n = sum(bool((p.get("need") or p.get("unsure")) and p["doi"]) for p in S["papers"])
    if not n:
        return say("没有需要人机协同的论文。")
    enqueue(dict(mode="human", base=base, label=S.get("label") or S["who"]["name"], library=a.library or "", patience=a.patience, daily=a.daily))
    alive_ = kick()
    window()
    say(f"人机协同已经在后台开始，共 {n} 篇：会自动打开一个浏览器窗口，逐篇去下载。")
    say("告诉用户：不用盯着看。需要过人机验证时，电脑会响大约 10 秒的铃声，屏幕上弹出提醒；到那个浏览器窗口里点一下验证，其余的自动完成。没有权限的论文会自动跳过。")
    say(f"【下一步】运行：run.py wait \"{base}\"（每次返回一句进度，转告用户，然后接着 wait，直到给出最后的汇报）")
    if not alive_:
        say("（这台电脑上后台进程留不住，改由 wait 命令接着做：多运行几次 wait 就行。）")


def status(a):
    import rank, report
    base, S = load(a.dir)
    rank.load()
    if busy(base):
        d = read_json(rec(base, "进度.json")) or {}
        return say(f"【{d.get('label')}】{progress_line(d)}\n【下一步】还没结束：把上面这句进度告诉用户，然后运行 run.py wait \"{base}\"")
    net = Net() if rank.stale(S) and not rank.T.get("zones") else None      # 先前没分成档次的、旧版本分的：再去下载一次分区表
    if S.get("opt"):
        return say(Job(base, S, net).finish(a.final, again=True))
    n = len(report.whole(S, (S.get("want") or {}).get("role", "all")))
    say(report.plan_table(S, base) if n >= report.MANY and not (S.get("want") or {}).get("tier") else report.direct(S, base))


def doctor(a):
    net = Net(cache=False, timeout=12)
    T = {"OpenAlex（主目录，必须能连）": "https://api.openalex.org/works/doi:10.1038/nature13306?select=id", "Europe PMC": "https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=cancer&format=json&pageSize=1", "Crossref": "https://api.crossref.org/works/10.1038/nature13306",
         "ORCID": "https://pub.orcid.org/v3.0/0000-0002-1825-0097/person", "PMC 云端": "https://s3.amazonaws.com/pmc-oa-opendata/?list-type=2&prefix=PMC1790863.&max-keys=1", "PDB": "https://data.rcsb.org/rest/v1/core/entry/4PYP", "Semantic Scholar": "https://api.semanticscholar.org/graph/v1/paper/DOI:10.1038/nature13306",
         "GitHub（期刊分区表）": "https://raw.githubusercontent.com/hitfyd/ShowJCR/master/README.md", "arXiv": "https://export.arxiv.org/api/query?max_results=1&search_query=all:electron", "NCBI GEO": "https://ftp.ncbi.nlm.nih.gov/geo/"}
    with ThreadPoolExecutor(5) as ex:
        for k, r in zip(T, ex.map(lambda u: net.request(u, tries=3, headers={"Accept": "application/json"}), T.values())):
            say(f"  {'✓' if r is not None and r.status_code < 400 else '✗'} {k}" + ("" if r is not None and r.ok else f"（{'连不上' if r is None else r.status_code}）"))
    import human, rank, update
    for b in update.I.RAW:
        n, t = update.I.fetch(b + "version.json", 12)[0], b.split("/")[2]
        say(f"  {'✓' if n else '✗'} 自动更新的入口 {t}" + ("" if n == 200 else "（连不上）" if not n else f"（{n}）"))
    T = rank.load(Net())
    say(f"  {'✓' if T.get('zones') else '✗'} 期刊分区表：{rank.basis()}")
    if HUMAN:
        say(f"  浏览器（人机协同用）：{human.browser() or '没找到 Chrome 或 Edge'}")
    try:
        import tkinter  # noqa: F401
        say("  进度小窗：能用")
    except ImportError:
        say("  进度小窗：这个 Python 没带 tkinter，改用终端窗口显示进度")
    say(f"  后台任务：{'有一个在跑' if worker_alive() else '没有'}，排队 {len(queue())} 个")
    say("  密钥（都可以不填）：" + "，".join(f"{k} {'有' if key(k) else '无'}" for k in ("OPENALEX_API_KEY", "BRAVE_API_KEY", "S2_API_KEY", "CORE_API_KEY", "ELSEVIER_API_KEY", "WILEY_TDM_TOKEN", "UNPAYWALL_EMAIL")))


def main():
    setup_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    x = sub.add_parser("who")
    x.add_argument("name")
    x.add_argument("--at", action="append", default=[], help="现在或以前待过、读过书的机构，中英文都行，可以写成 \"中文名|English name\"；可以写几次")
    x.add_argument("--en", help="论文上的英文署名，姓在后；几种写法用分号隔开")
    x.add_argument("--year", type=int, help="在 --at 的学校毕业的年份")
    x.add_argument("--orcid")
    x.add_argument("--author", help="OpenAlex 作者编号，同一个人的几条用逗号隔开")
    x.add_argument("--field", help="学科或研究方向的英文名，用来区分同名的人。用户说了学院、专业、方向的，一定要写")
    x.add_argument("--page", action="append", help="本人主页或论文清单的网址，可以写几次")
    x = sub.add_parser("org")
    x.add_argument("name", help="机构名，中英文都行，可以写成 \"中文名|English name\"")
    x.add_argument("--id", help="从几个候选机构里选定的那一个的编号（I 开头）")
    x.add_argument("--unit", help="只要其中一个学院、系、中心：写它在论文署名里的英文名")
    x.add_argument("--label", help="主文件夹用的名字")
    x.add_argument("--since", type=int)
    x.add_argument("--until", type=int)
    def scope(x, text):
        x.add_argument("--plan", help=text.replace("%", "%%"))
        x.add_argument("--main", action="store_true", help="只要主要作者的论文（第一作者、共同一作、通讯作者、共同通讯作者）；用户明确这样要求时才加")
        x.add_argument("--have", help="手上已有 PDF 的文件夹，认出来就不重下")
        x.add_argument("--max-mb", type=int, help="补充文件单个的上限（MB），默认 100")
        x.add_argument("--paper-mb", type=int, help="一篇论文的补充文件合计上限（MB），默认 0，就是不设上限")
        x.add_argument("--no-data", action="store_true", help="不下补充文件")
    x = sub.add_parser("plan")
    x.add_argument("picks", nargs="+")
    x.add_argument("--out", default=os.getcwd())
    x.add_argument("--label", help="主文件夹用的名字，例如「XX课题组」；默认是用户给的姓名或机构名")
    x.add_argument("--drop", type=int, nargs="+", default=[], help="按主题找到的候选里，不切题的那几篇的序号")
    x.add_argument("--since", type=int)
    x.add_argument("--until", type=int)
    scope(x, "用户一开始就说了要哪个范围时才写：1、2、3、4 = 期刊排名前 5%、前 20%、前 50%、所有论文。写了就不再问用户")
    x = sub.add_parser("list")
    x.add_argument("items", nargs="+", help="清单文件（Word、Excel、PDF、文本、文献软件导出的文件），或者直接写 DOI、题目、网址、整条参考文献；可以混着写")
    x.add_argument("--out", default=os.getcwd())
    x.add_argument("--label", help="主文件夹用的名字；默认用清单的文件名，直接写在命令上的都放进「零散下载的论文」")
    scope(x, "用户只要排名靠前的期刊时才写：1、2、3 = 前 5%、前 20%、前 50%。不写就全部下载")
    x = sub.add_parser("around")
    x.add_argument("items", nargs="+", help="起点论文：DOI、题目（写在引号里）、网址，或者它的 PDF。一次一篇")
    x.add_argument("--refs", action="store_true", help="它引用的论文（参考文献）")
    x.add_argument("--cites", action="store_true", help="引用它的论文")
    x.add_argument("--top", type=int, help="引用它的，最多取几篇，默认 100")
    x.add_argument("--new", action="store_true", help="引用它的，取最新的；默认取被引用最多的")
    x.add_argument("--out", default=os.getcwd())
    x.add_argument("--label", help="主文件夹用的名字")
    scope(x, "用户一开始就说了要哪个范围时才写：1、2、3、4 = 期刊排名前 5%、前 20%、前 50%、所有论文")
    x = sub.add_parser("topic")
    x.add_argument("query", nargs="+", help="英文检索式：短语放在引号里，几个同义词用 OR 连起来放进括号，例如 '\"perovskite solar cells\" (stability OR degradation)'")
    x.add_argument("--n", type=int, default=30, help="要下载几篇，默认 30")
    x.add_argument("--since", type=int)
    x.add_argument("--until", type=int)
    x.add_argument("--review", action="store_true", help="只要综述")
    x.add_argument("--any", action="store_true", help="没有公开全文的也算在里面（默认先挑能公开看全文的，好让用户真的拿到这么多篇）")
    x.add_argument("--sort", choices=("relevant", "cited", "new"), default="relevant", help="按相关程度（默认）、被引次数、发表时间排")
    x.add_argument("--plan", help="只要排名靠前的期刊时才写：1、2、3 = 前 5%%、前 20%%、前 50%%")
    x.add_argument("--label", help="这个主题的中文名字，用作主文件夹的名字")
    x = sub.add_parser("go")
    x.add_argument("dirs", nargs="+")
    scope(x, "1、2、3、4：期刊排名前 5%、前 20%、前 50%、所有论文。不写：照上一次的范围接着下载")
    x = sub.add_parser("wait")
    x.add_argument("dirs", nargs="*")
    x.add_argument("--sec", type=int, default=60, help="最多等多少秒")
    for n in ("stop", "watch"):
        sub.add_parser(n).add_argument("dirs", nargs="*")
    for n in ("judge", "add"):
        x = sub.add_parser(n)
        x.add_argument("dir")
        x.add_argument("items", nargs="+")
    x = sub.add_parser("missing")
    x.add_argument("dir")
    x.add_argument("--top", type=int, default=20)
    x.add_argument("--all", action="store_true")
    x = sub.add_parser("human")
    x.add_argument("dir")
    x.add_argument("--library", help="学校图书馆的代理前缀，例如 https://login.ezproxy.xxx.edu/login?url=（写一次就会记住）")
    x.add_argument("--patience", type=int, default=5, help="每次要过人机验证，最多等用户几分钟")
    x.add_argument("--daily", type=int, default=30, help="每个网站一天最多打开几篇")
    x = sub.add_parser("status")
    x.add_argument("dir")
    x.add_argument("--final", action="store_true", help="不再做网页搜索了，直接给出要发给用户的话")
    for n in ("version", "update", "doctor", "_work"):
        sub.add_parser(n)
    a = ap.parse_args()
    import update
    try:
        os.makedirs(HOME, exist_ok=True)
        with open(os.path.join(HOME, ".试写"), "w") as f:      # 留着不删：下次还是写这一个
            f.write("1")
    except OSError:
        sys.exit(f"写不进 {HOME}：多半是 AI 工具的沙盒拦住了。这个工具要联网、要写用户主目录下的 .daopaperdownload 和论文的保存位置，请允许这条命令不受沙盒限制地运行，再重跑。")
    try:
        import pymupdf, requests  # noqa: F401, E401
    except ImportError as e:
        if a.cmd != "version":
            I = update.I
            if os.environ.get("DAOPAPERDOWNLOAD_AGAIN"):
                sys.exit(f"依赖装上了，但是载入不了：{e}。请把这句话发给用户，换一个 Python（3.9 或更新）再试。")
            if not (I.managed() and I.env_python()):
                say("第一次使用，先装依赖（requests、pymupdf）。")
                code = I.follow(["--no-register"], 90)
                if code:                                # 没装完（2），或者没装成
                    sys.exit(0 if code == 2 else code)
            exe = I.managed() and I.env_python() or sys.executable      # 装好了：重新运行这条命令
            sys.exit(subprocess.run([exe, RUN, *sys.argv[1:]], env=dict(os.environ, **({} if exe != sys.executable else {"DAOPAPERDOWNLOAD_AGAIN": "1"}))).returncode)
    if a.cmd in ("who", "org", "list", "around", "topic", "plan", "go", "judge", "missing", "add", "human", "doctor", "update"):
        update.ensure(sys.argv[1:], force=a.cmd == "update", busy=worker_alive)
        note = update.notice()
        if note:
            say(note)
    if a.cmd == "version":
        import cite, clues, data, fetch, human, naming, notice, org, pdfcheck, rank, remind, report, repos, sheet, show, stats, store, who, word, works  # noqa: F401  （更新后靠这一步确认所有模块都能载入）
        say(f"DaoPaperDownload {VERSION}")
    elif a.cmd == "update":
        say(f"当前版本 {VERSION}")
    elif a.cmd == "_work":
        work()
    else:
        {"who": who_, "org": org_, "list": list_, "around": around_, "topic": topic_, "plan": plan_, "go": go_, "wait": wait_, "stop": stop_, "watch": watch_, "judge": judge, "missing": missing, "add": add, "human": human_, "status": status, "doctor": doctor}[a.cmd](a)


def leave():
    """用户叫停以后，可能还有一个线程在等那个很慢的库回话。结果都已经写好了：不陪它等，直接退出。"""
    if any(t.is_alive() and not t.daemon for t in threading.enumerate() if t is not threading.main_thread()):
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("已中断。后台任务不受影响；看进度：run.py wait")
        sys.exit(130)
    leave()
