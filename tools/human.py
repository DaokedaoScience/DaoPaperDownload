# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""人机协同：开一个专用的浏览器窗口（独立的资料文件夹，不碰用户平时用的浏览器），逐篇打开出版社的网页去下载。

脚本自己盯着网页，用户不用守着：
  · 网站要人机验证 → 响大约 10 秒的铃，屏幕上弹出提醒，等用户到浏览器里点一下；验证一过，提醒自己消失，接着自动下载
  · 没有权限、网页上没有 PDF → 十几秒就跳到下一篇，不打扰用户
  · PDF 下到了 → 验真、归档，接着下一篇
验证由用户本人来过：脚本不点验证、不伪装、不碰账号密码，也不绕过付费墙。"""
import base64, json, os, re, shutil, socket, struct, subprocess, sys, time
from urllib.parse import quote, urlparse
from common import HOME, PIRATE, TMP, read_json, rm, rmtree, write_json
from fetch import pdf_links, publisher
from remind import attending

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(HOME, "浏览器")                  # 专用浏览器的资料：登录状态、过了的验证都记在这里，下次不用重来
WAIT = 8                                                # 验证页出现后先等这么多秒：很多验证几秒钟就自己过了，过不了再响铃
BOX = os.path.join(TMP, "人机协同")                     # 浏览器先把文件下到这里，验真以后才搬进结果文件夹
NUL = subprocess.DEVNULL

# 网页在要人机验证：网页上没几个字，标题或正文里有这些话
WALL = re.compile(r"(?i)just a moment|请稍候|請稍候|checking (if the site connection is secure|your browser)|verif(y|ying) (that )?you('re| are) (a )?human|are you a (robot|human)|i('m| am) not a robot|robot check|human verification|"
                  r"(complete|solve) (the|this) (security check|(re)?captcha|challenge)|security check|press (and|&) hold|confirm (that )?you('re| are) (a )?human|pardon our interruption|unusual (traffic|activity)|(?<!re)captcha|"
                  r"人机验证|安全验证|滑动验证|拖动.{0,4}滑块|请完成.{0,6}验证|验证码|真人验证|访问验证")
# 网站直接拒绝：人也过不去，换下一家
DENY = re.compile(r"(?i)access denied|you have been blocked|you (don't|do not) have permission to access|error 10(06|07|08|09|10|12|15|20)\b|403 forbidden|request (was )?blocked|访问被拒绝|禁止访问|拒绝访问")
FRAME = re.compile(r"(?i)challenges\.cloudflare\.com|captcha-delivery\.com|hcaptcha\.com|/recaptcha/|perimeterx|px-cdn|px-cloud|arkoselabs|funcaptcha|geetest|incapsula")
PAY = re.compile(r"(?i)(get|purchase|buy|rent|institutional|subscri\w+|log ?in|sign ?in).{0,24}(access|article|pdf|to (view|read|continue))|access through your (institution|organi[sz]ation)|check access|购买|订阅|登录后")
# 看一眼网页：标题、网址、正文开头、是不是验证页、有没有登录框、出版社登记的 PDF 地址。只读，不改网页
LOOK = r"""(() => { const d = document, t = ((d.body && d.body.innerText) || '').replace(/\s+/g, ' ').trim();
const m = d.querySelector('meta[name="citation_pdf_url"]');
const seen = e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
return JSON.stringify({title: d.title || '', url: location.href, type: d.contentType || '', ready: d.readyState, len: t.length, text: t.slice(0, 1500),
cf: typeof window._cf_chl_opt !== 'undefined', px: !!d.querySelector('#px-captcha'),
frames: Array.from(d.querySelectorAll('iframe')).map(f => f.src || '').filter(Boolean).slice(0, 30),
pw: Array.from(d.querySelectorAll('input[type=password]')).some(seen), pdf: m ? (m.content || '') : ''}); })()"""
# 浏览器把 PDF 直接显示在网页里时：把它原样取下来
GRAB = ("(async () => { const r = await fetch(location.href, {credentials: 'include'}); const b = new Uint8Array(await r.arrayBuffer()); if (b.length > 150000000) return '';"
        " let s = ''; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768)); return btoa(s); })()")
PAGE = ("<title>DaoPaperDownload 人机协同</title><body style='font:20px/1.9 sans-serif;margin:56px;color:#333'><h2>DaoPaperDownload 人机协同专用窗口</h2>"
        "<p>这个窗口会自动逐篇打开论文去下载，不用守着。</p><p>网站要人机验证时，电脑会响铃并弹出提醒：到这个窗口里点一下验证就行，其余的自动完成。</p>"
        "<p>全部做完以后，这个窗口会自己关掉。</p></body>")


class Gone(Exception):
    """浏览器不在了：被关掉，或者连接断了。"""


class Slow(Exception):
    """浏览器半天没回话。"""


class Refused(Exception):
    """浏览器说这件事做不了（多半是那个标签页已经关了）。"""


def browser():
    env = os.environ.get
    L = {"win32": [os.path.join(b, p) for p in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe") for b in (env("PROGRAMFILES", ""), env("PROGRAMFILES(X86)", ""), env("LOCALAPPDATA", "")) if b],
         "darwin": ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]}.get(sys.platform, [])
    return next((x for x in L if os.path.exists(x)), None) or next((shutil.which(x) for x in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge") if shutil.which(x)), None)


def judge(s):
    """网页是什么情况：'验证'（等人来点）、'拒绝'（人也过不去）、''（都不是）。s 是 Chrome.look 取回来的。"""
    n, t = s.get("len", 0), s.get("title", "") + "\n" + s.get("text", "")
    if s.get("cf") or s.get("px"):
        return "验证"
    if n < 3000 and WALL.search(t):                     # 正文很长的是正常的论文网页：题目里碰巧有这些词不算
        return "验证"
    if n < 800 and any(FRAME.search(f) for f in s.get("frames") or []):
        return "验证"
    if n < 3000 and DENY.search(t):
        return "拒绝"
    return ""


def arrived(url, host):
    """经过学校图书馆代理以后，是不是已经到了出版社的网页（代理后的域名里带着出版社的名字）。"""
    h, core = urlparse(url).netloc.lower(), host[4:] if host.startswith("www.") else host
    return core in h or core.replace(".", "-") in h


class Wire:
    """和浏览器说话的通道（WebSocket，只连本机）。这是浏览器自带的调试接口。"""

    def __init__(self, port, path):
        self.buf, self.parts = bytearray(), []
        try:
            self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
            k = base64.b64encode(os.urandom(16)).decode()
            self.s.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {k}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        except OSError as e:
            raise Gone(str(e))
        end = time.time() + 6
        while b"\r\n\r\n" not in self.buf:
            if time.time() > end:
                raise Gone("浏览器没有回应")
            self._fill(1)
        head, _, rest = bytes(self.buf).partition(b"\r\n\r\n")
        if b" 101" not in head.split(b"\r\n", 1)[0]:
            raise Gone("浏览器拒绝连接")
        self.buf = bytearray(rest)

    def _fill(self, timeout):
        self.s.settimeout(max(timeout, .01))
        try:
            c = self.s.recv(1 << 18)
        except socket.timeout:
            return False
        except OSError as e:
            raise Gone(str(e))
        if not c:
            raise Gone("浏览器关掉了")
        self.buf += c
        return True

    def _send(self, op, b):
        n, mask = len(b), os.urandom(4)
        head = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else bytes([0xFE]) + struct.pack(">H", n) if n < 65536 else bytes([0xFF]) + struct.pack(">Q", n))
        body = (int.from_bytes(b, "big") ^ int.from_bytes((mask * (n // 4 + 1))[:n], "big")).to_bytes(n, "big") if n else b""
        try:
            self.s.settimeout(20)
            self.s.sendall(head + mask + body)
        except OSError as e:
            raise Gone(str(e))

    def send(self, text):
        self._send(1, text.encode("utf-8"))

    def _frame(self):
        """缓冲区里有一整帧就取出来：(是不是最后一段, 类型, 内容)；还不全返回 None。"""
        b = self.buf
        if len(b) < 2:
            return None
        n, i = b[1] & 0x7F, 2
        if n == 126:
            if len(b) < 4:
                return None
            n, i = struct.unpack(">H", bytes(b[2:4]))[0], 4
        elif n == 127:
            if len(b) < 10:
                return None
            n, i = struct.unpack(">Q", bytes(b[2:10]))[0], 10
        mask = None
        if b[1] & 0x80:
            if len(b) < i + 4:
                return None
            mask, i = bytes(b[i:i + 4]), i + 4
        if len(b) < i + n:
            return None
        data, fin, op = bytes(b[i:i + n]), bool(b[0] & 0x80), b[0] & 0x0F
        if mask and n:
            data = (int.from_bytes(data, "big") ^ int.from_bytes((mask * (n // 4 + 1))[:n], "big")).to_bytes(n, "big")
        del b[:i + n]
        return fin, op, data

    def recv(self, timeout):
        """一条完整的消息；到时间还没有，返回 None。"""
        end = time.time() + timeout
        while True:
            f = self._frame()
            if f is None:
                left = end - time.time()
                if left <= 0:
                    return None
                self._fill(left)
                continue
            fin, op, data = f
            if op == 8:
                raise Gone("浏览器关掉了")
            if op == 9:
                self._send(10, data)
            if op in (0, 1, 2):
                self.parts.append(data)
                if fin:
                    msg, self.parts = b"".join(self.parts), []
                    return msg.decode("utf-8", "replace")

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


class Tab:
    def __init__(self, i, sid):
        self.id, self.sid, self.loading, self.t, self.gone, self.dialog, self.err, self.nav = i, sid, False, time.time(), False, False, "", 0


class Chrome:
    """专用浏览器：开标签页、打开网址、看网页、接住下载的文件。上一次留下的还开着就接着用。"""

    def __init__(self, exe):
        self.exe, self.n, self.dl, self.by, self.proc, self.pid, self.named = exe, 0, {}, {}, None, 0, True
        self.w = self._attach() or self._launch()
        rmtree(BOX)
        os.makedirs(BOX, exist_ok=True)
        try:
            self.call("Browser.setDownloadBehavior", dict(behavior="allowAndName", downloadPath=BOX, eventsEnabled=True))
        except Refused:                                 # 老一些的浏览器：文件用原来的名字
            self.named = False
            self.call("Browser.setDownloadBehavior", dict(behavior="allow", downloadPath=BOX, eventsEnabled=True))
        try:
            self.pid = next((x["id"] for x in self.call("SystemInfo.getProcessInfo").get("processInfo", []) if x.get("type") == "browser"), 0)
        except (Refused, Slow):
            self.pid = self.proc.pid if self.proc else 0

    @staticmethod
    def _port():
        try:
            with open(os.path.join(PROFILE, "DevToolsActivePort"), encoding="utf-8") as f:
                a = f.read().split("\n")
            return int(a[0]), a[1].strip()
        except (OSError, ValueError, IndexError):
            return None

    def _attach(self):
        p = self._port()
        try:
            return Wire(*p) if p else None
        except Gone:
            return None

    def _launch(self):
        f = os.path.join(PROFILE, "Default", "Preferences")
        d = read_json(f, {}) or {}                      # PDF 直接存盘，不在网页里打开；不问存到哪儿；上次没正常关的，不弹「要不要恢复」
        d.setdefault("plugins", {})["always_open_pdf_externally"] = True
        d.setdefault("download", {}).update(prompt_for_download=False, default_directory=BOX)
        d.setdefault("profile", {}).update(exit_type="Normal", exited_cleanly=True)
        d["profile"].setdefault("default_content_setting_values", {})["automatic_downloads"] = 1
        try:
            write_json(f, d)
        except OSError:
            pass
        try:
            self.proc = subprocess.Popen([self.exe, f"--user-data-dir={PROFILE}", "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check", "--hide-crash-restore-bubble", "--new-window",
                                          "data:text/html;charset=utf-8," + quote(PAGE)], stdin=NUL, stdout=NUL, stderr=NUL)
        except OSError as e:
            raise Gone(f"浏览器打不开（{e}）")
        t0 = time.time()
        while time.time() - t0 < 40:
            time.sleep(.3)
            w = self._attach()
            if w:
                return w
            if self.proc.poll() is not None and time.time() - t0 > 8:
                break                                   # 浏览器把窗口交给了已经开着的那一个，自己退出了
        raise Gone("专用浏览器没连上。多半是上一次留下的那个浏览器窗口还开着：请把它关掉，再说一次「人机协同下载」")

    def call(self, method, params=None, sid=None, timeout=15):
        self.n += 1
        i, m = self.n, dict(id=self.n, method=method, params=params or {})
        if sid:
            m["sessionId"] = sid
        self.w.send(json.dumps(m))
        end = time.time() + timeout
        while True:
            left = end - time.time()
            if left <= 0:
                raise Slow(method)
            t = self.w.recv(left)
            if t is None:
                continue
            d = json.loads(t)
            if d.get("id") == i:
                if "error" in d:
                    raise Refused(str((d["error"] or {}).get("message", "")))
                return d.get("result") or {}
            self._event(d)

    def pump(self, sec):
        """读一会儿浏览器发来的消息（下载开始了、下完了、网页开始载入了……）。"""
        end = time.time() + sec
        while True:
            left = end - time.time()
            if left <= 0:
                return
            t = self.w.recv(left)
            if t is not None:
                self._event(json.loads(t))

    def _event(self, d):
        m, p = d.get("method"), d.get("params") or {}
        if m is None:                                   # 早先没等的那条「打开网址」，现在回话了
            for T in self.by.values():
                if T.nav and T.nav == d.get("id"):
                    e = (d.get("error") or {}).get("message") or (d.get("result") or {}).get("errorText") or ""
                    T.nav, T.err = 0, "" if "ERR_ABORTED" in e else e      # 变成下载的网址会报 ERR_ABORTED，那是正常的
        elif m == "Browser.downloadWillBegin":
            self.dl[p.get("guid")] = dict(name=p.get("suggestedFilename") or "", state="inProgress", got=0, moved=time.time())
        elif m == "Browser.downloadProgress":
            x = self.dl.setdefault(p.get("guid"), dict(name="", state="inProgress", got=0, moved=time.time()))
            if p.get("receivedBytes", 0) != x["got"] or p.get("state") != x["state"]:
                x["moved"] = time.time()
            x.update(state=p.get("state") or "inProgress", got=p.get("receivedBytes", 0))
        elif m == "Target.detachedFromTarget":
            T = self.by.get(p.get("sessionId"))
            if T:
                T.gone = True
        else:
            T = self.by.get(d.get("sessionId"))
            if not T:
                return
            if m == "Page.frameStartedLoading" and p.get("frameId") == T.id:
                T.loading, T.t = True, time.time()
            elif m == "Page.frameStoppedLoading" and p.get("frameId") == T.id:
                T.loading, T.t = False, time.time()
            elif m == "Page.frameNavigated" and not (p.get("frame") or {}).get("parentId"):
                T.t = time.time()
            elif m == "Page.javascriptDialogOpening":
                T.dialog = True
            elif m == "Inspector.targetCrashed":
                T.gone = True

    def tab(self):
        i = self.call("Target.createTarget", dict(url="about:blank"))["targetId"]
        T = Tab(i, self.call("Target.attachToTarget", dict(targetId=i, flatten=True))["sessionId"])
        self.by[T.sid] = T
        self.call("Page.enable", sid=T.sid)
        return T

    def go(self, T, url):
        """打开网址。不等它回话：会变成下载的网址，回话来得晚。"""
        self.n += 1
        T.loading, T.t, T.err, T.nav = True, time.time(), "", self.n
        self.w.send(json.dumps(dict(id=self.n, method="Page.navigate", params=dict(url=url), sessionId=T.sid)))

    def look(self, T):
        try:
            if T.dialog:                                # 网页弹了个对话框：点掉，不然后面什么都问不了
                T.dialog = False
                self.call("Page.handleJavaScriptDialog", dict(accept=True), T.sid, 5)
            return json.loads(self.call("Runtime.evaluate", dict(expression=LOOK, returnByValue=True), T.sid, 6)["result"]["value"])
        except (Slow, Refused, KeyError, ValueError, TypeError):
            return None                                 # 网页正在换，或者还没反应

    def html(self, T):
        try:
            return str(self.call("Runtime.evaluate", dict(expression="document.documentElement.outerHTML.slice(0, 2000000)", returnByValue=True), T.sid, 8)["result"]["value"])
        except (Slow, Refused, KeyError):
            return ""

    def grab(self, T):
        """网页里直接显示着 PDF：原样取下来，存成文件。"""
        try:
            b = base64.b64decode(self.call("Runtime.evaluate", dict(expression=GRAB, returnByValue=True, awaitPromise=True), T.sid, 180)["result"]["value"] or "")
        except (Slow, Refused, KeyError, ValueError, TypeError):
            return None
        if b"%PDF-" not in b[:1024]:
            return None
        f = os.path.join(BOX, f"网页里的-{time.time_ns()}.pdf")
        with open(f, "wb") as fh:
            fh.write(b)
        return f

    def files(self):
        """下完的文件。"""
        out, now = [], time.time()
        for g, x in list(self.dl.items()):
            f = os.path.join(BOX, g if self.named else x["name"] or g)
            if x["state"] == "completed":
                if os.path.exists(f):
                    out.append(f)
                elif now - x.setdefault("end", now) < 5:
                    continue                            # 浏览器说下完了，文件还没落盘：等一下
                self.dl.pop(g)
            elif x["state"] == "canceled":
                self.dl.pop(g)
                rm(f)
        return out

    def busy(self):
        """还有几个文件正在下。90 秒一个字节都没动的，取消掉。"""
        n = 0
        for g, x in list(self.dl.items()):
            if x["state"] == "inProgress":
                if time.time() - x["moved"] > 90:
                    self.dl.pop(g)
                    self.quiet("Browser.cancelDownload", dict(guid=g))
                else:
                    n += 1
        return n

    def quiet(self, method, params=None, sid=None):
        try:
            return self.call(method, params, sid, 5)
        except (Slow, Refused):
            return None

    def close(self, T):
        self.by.pop(T.sid, None)
        self.quiet("Target.closeTarget", dict(targetId=T.id))

    def quit(self):
        try:
            self.quiet("Browser.close")
        except Gone:
            pass
        self.w.close()


def shut():
    """把专用浏览器关掉（用户叫停的时候）。只关我们自己这一个。"""
    try:
        B = Chrome.__new__(Chrome)
        B.n, B.dl, B.by = 0, {}, {}
        B.w = B._attach()
        if B.w:
            B.quit()
    except Gone:
        pass


class Remind:
    """提醒窗和铃声：另起一个小程序来做（remind.py）。验证一过、或者不等了，就把它关掉；它一关，铃声就停。"""

    def __init__(self):
        self.p = None

    def on(self, kind, host, title, sec, pid):
        self.off()
        exe = sys.executable
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        try:
            self.p = subprocess.Popen([w if os.name == "nt" and os.path.exists(w) else exe, os.path.join(HERE, "remind.py"), kind, host, title[:120], str(int(sec)), str(os.getpid()), str(pid or 0)],
                                      stdin=NUL, stdout=NUL, stderr=NUL, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8"), creationflags=0x08000000 if os.name == "nt" else 0)
        except OSError:
            self.p = None

    def off(self):
        p, self.p = self.p, None
        if p and p.poll() is None:
            try:
                p.terminate()
                p.wait(3)
            except (OSError, subprocess.SubprocessError):
                pass


def one(B, bell, p, url, host, take, say, halt, prog, patience, via=False):
    """用浏览器下一篇。拿到了返回 ''，没拿到返回原因；'停' 表示被叫停。via：这篇是经过学校图书馆代理打开的。"""
    T = B.tab()
    tried, wall, told, rang, calm, bad, t0, kind0, clear = {url}, 0, False, False, time.time(), 0, time.time(), "", 0
    name = p["title"][:60]
    try:
        B.go(T, url)
        while True:
            if halt():
                return "停"
            B.pump(.5)
            now = time.time()
            for f in B.files():
                with open(f, "rb") as fh:
                    pdf = b"%PDF-" in fh.read(1024)
                g = f if f.lower().endswith(".pdf") else f + ".pdf"
                if pdf and g != f:
                    os.replace(f, g)
                if prog:
                    prog.set(title=name + "（下到了，正在核对）")
                hit = take(g, p) if pdf else None
                rm(g if pdf else f)
                if hit and hit["n"] == p["n"]:
                    return ""
                if hit:
                    say(f"  ✓ 顺带拿到 {hit['n']} {hit['title'][:50]}")
                else:
                    bad += 1
                calm = time.time()
            if B.busy():
                calm = now
                continue
            if bad >= 2:
                return "下到的文件不是这一篇"
            if T.gone:
                return "标签页被关掉了"
            if T.err:
                return f"网页打不开（{T.err[:40]}）"
            if now - t0 > patience + 420:
                return "这一篇用的时间太长，先跳过"
            s = B.look(T)
            if s is None:
                if now - max(T.t, calm) > 40:
                    return "网页没有反应"
                continue
            kind = judge(s)
            if not kind and via and s["url"].startswith("http") and not arrived(s["url"], host) and (s["pw"] or now - T.t > 6):
                kind = "登录"                           # 还停在学校图书馆的登录页上
            if kind in ("验证", "登录"):
                wall, kind0, clear = wall or now, kind, 0
                if now - wall >= (WAIT if kind == "验证" else 2):      # 有的验证几秒钟就自己过了，不用惊动用户
                    if not told:
                        told = True
                        say(f"  … {p['n']} 等你{'过人机验证' if kind == '验证' else '登录学校图书馆'}：{host}")
                        if prog:
                            prog.set(title=name + ("（等你到浏览器里过人机验证）" if kind == "验证" else "（等你到浏览器里登录学校图书馆）"))
                    if not rang and not attending(B.pid):      # 用户正在这个浏览器里操作着，就不响铃去叫他；他一离开还没过，再响
                        rang = True
                        bell.on(kind, host, p["title"], patience - (now - wall), B.pid)      # 只提醒，不把浏览器抢到前面：用户可能正在别的窗口里打字
                if now - wall > patience:
                    return "等了 %d 分钟，没有人来%s" % (round(patience / 60) or 1, "过验证" if kind == "验证" else "登录")
                continue
            if wall:                                    # 刚才在等人，现在好像过去了
                clear = clear or now
                if now - clear < 5 and not B.dl:        # 验证页会自己刷新，刷新的那一下不像验证页：连着 5 秒都不是，才算过了（不然提醒窗会一闪一闪）
                    if now - wall > patience:
                        return "等了 %d 分钟，没有人来%s" % (round(patience / 60) or 1, "过验证" if kind0 == "验证" else "登录")
                    continue
                wall, calm, clear = 0, now, 0
                if told:
                    told = rang = False
                    bell.off()
                    say("  验证过了，接着自动下载" if kind0 == "验证" else "  登录好了，接着自动下载")
                    if prog:
                        prog.set(title=name)
            if kind == "拒绝":
                return "网站拒绝访问"
            if "pdf" in s["type"]:                      # 浏览器没把 PDF 存盘，而是显示在网页里
                f = B.grab(T)
                hit = take(f, p) if f else None
                if f:
                    rm(f)
                return "" if hit and hit["n"] == p["n"] else "下到的文件不是这一篇" if f else "网页里的 PDF 取不下来"
            if T.loading and s.get("ready") == "loading" and now - T.t < 45:
                continue                                # 网页的主体还没出来
            quiet = now - max(T.t, calm)
            if quiet < 3:
                continue
            if len(tried) < 4:                          # 停在论文的介绍页上：找找上面的 PDF 地址
                c = [x for x in ([s["pdf"]] if s["pdf"] else []) + pdf_links(B.html(T), s["url"]) if x.startswith("http") and x not in tried and not PIRATE.search(urlparse(x).netloc)]
                if c:
                    tried.add(c[0])
                    B.go(T, c[0])
                    continue
            if quiet < 6:
                continue
            return "下到的文件不是这一篇" if bad else "没有权限（网页上写着要订阅、购买或登录）" if PAY.search(s["text"]) else "网页上没有可以下载的 PDF"
    finally:
        bell.off()
        B.close(T)


def short(why):
    """没拿到的原因归成几类，汇报时好数。"""
    for k, v in (("最多打开", "今天的篇数用完了"), ("拒绝访问", "网站拒绝访问"), ("没有权限", "没有权限"), ("没有可以下载", "网页上没有 PDF"), ("没有人来", "没人来过验证"), ("不是这一篇", "下到的不是这一篇")):
        if k in why:
            return v
    return "其它原因"


def run(net, S, take, save, say, halt, prog=None, done=None, mark=None, patience=300, daily=30, library="", gap=4):
    """把还没拿到正式版的论文，用专用浏览器逐篇去下。
    take(文件, 期望的论文)：验真归档，返回是哪一篇（不是就返回 None）。halt()：该停了没有。done：这一趟已经处理过的论文，接着做时跳过。
    返回这一次的结果：got 拿到几篇，left 还差几篇，why 没拿到的原因和篇数，note 要告诉用户的话，cut 是不是被叫停或到点了，again 是不是没做完、以后值得接着做。"""
    done = [] if done is None else done
    R = dict(got=0, left=0, why={}, note="", cut=False, again=False)
    lack = lambda: [p for p in S["papers"] if p.get("need") or p.get("unsure")]

    def got():
        seen = {int(str(x).lstrip("e")) for x in done}
        return sum(1 for p in S["papers"] if p["n"] in seen and not (p.get("need") or p.get("unsure")))

    def end(note="", again=False):
        R.update(got=got(), left=sum(bool(p["doi"]) for p in lack()), note=note or R["note"], again=again or R["cut"])
        say(f"人机协同{'中途停下' if R['cut'] else '结束'}：拿到 {R['got']} 篇，还差 {R['left']} 篇" + (f"。{R['note']}" if R["note"] else ""))
        return R
    exe = browser()
    if not exe:
        return end("没找到 Chrome 或 Edge，没法做人机协同")
    conf = os.path.join(HOME, "图书馆.json")
    if library:
        write_json(conf, {"prefix": library})
    library = library or (read_json(conf, {}) or {}).get("prefix", "")
    G, n0 = {}, 0
    for p in [p for p in S["papers"] if p.get("need") or p.get("unsure") or p["n"] in done]:
        u = p.get("open") or publisher(net, p, browser=True)
        if u and not PIRATE.search(urlparse(u).netloc):
            n0 += 1
            if p["n"] not in done:
                G.setdefault(urlparse(u).netloc, []).append((p, u))
    if not G:
        return end("" if done else "没有需要人机协同的论文")
    for L in G.values():                                # 本来就免费的排前面：过一次验证，后面大多自动
        L.sort(key=lambda x: not x[0].get("free"))
    if not done:
        say(f"共 {n0} 篇，{len(G)} 个网站。会自动打开一个浏览器窗口逐篇去下；网站要人机验证时响铃并弹出提醒，验证过了自动接着下，没有权限的自动跳过。")
    used = read_json(os.path.join(HOME, "人工用量.json"), {}) or {}
    day = time.strftime("%Y-%m-%d")
    used = used if used.get("day") == day else {"day": day}
    try:
        B = Chrome(exe)
    except Gone as e:
        return end(str(e), True)
    bell, idle = Remind(), 0
    if prog:
        prog.set(mode="human", total=n0, k=min(len(done) + 1, n0), got=0)

    def miss(p, host, why):
        p.setdefault("tried", []).append(["人机协同", host, why])
        R["why"][short(why)] = R["why"].get(short(why), 0) + 1

    def groups():
        yield from sorted(G.items(), key=lambda x: -len(x[1]))
        rest = [(p, f"https://europepmc.org/articles/{p['pmcid']}?pdf=render") for p in lack() if p.get("pmcid") and not p.get("file") and f"e{p['n']}" not in done]
        if rest:                                        # 出版社那边没拿到、但 PMC 里有免费的作者手稿
            yield "europepmc.org", rest
    try:
        for host, L in groups():
            say(f"【{host}】{len(L)} 篇")
            streak, won = 0, False
            for i, (p, u) in enumerate(L):
                tag = f"e{p['n']}" if host == "europepmc.org" else p["n"]
                if halt():
                    R["cut"] = True
                    return end()
                if not (p.get("need") or p.get("unsure")):      # 前面顺带拿到了
                    done.append(tag)
                    continue
                if used.get(host, 0) >= daily:
                    for q, _ in L[i:]:
                        miss(q, host, f"没试：这个网站一天最多打开 {daily} 篇，明天再做会接着下")
                    say(f"  今天在 {host} 已经打开 {daily} 篇，剩下的 {len(L) - i} 篇明天再做（防止学校的账号因为下载太多被停用）")
                    break
                if streak >= 3 and not won:             # 这家一篇都没拿到、连着三篇没有权限：剩下的不用试了
                    for q, _ in L[i:]:
                        miss(q, host, "没试：这个网站前面几篇都没有权限")
                        done.append(f"e{q['n']}" if host == "europepmc.org" else q["n"])
                    say(f"  {host} 连着 3 篇都没有权限，剩下的 {len(L) - i} 篇不试了")
                    break
                used[host] = used.get(host, 0) + 1
                write_json(os.path.join(HOME, "人工用量.json"), used)
                if prog:
                    prog.set(k=min(len(done) + 1, n0), got=got(), title=p["title"][:70])
                via = bool(library) and not p.get("free") and host != "europepmc.org"
                go = (library + quote(u, safe="") if library.endswith(("url=", "qurl=")) else library + u) if via else u
                try:
                    why = one(B, bell, p, go, host, take, say, halt, prog, patience, via)
                except (Slow, Refused):
                    why = "浏览器没有回应"
                if why == "停":
                    R["cut"] = True
                    return end()
                done.append(tag)
                if not why:
                    streak, won, idle = 0, True, 0
                    say(f"  ✓ {p['n']} {p['title'][:60]}（{p.get('ver') or '看过正文，不是主要作者，按要求没收'}）")
                else:
                    miss(p, host, why)
                    say(f"  ✗ {p['n']} {p['title'][:50]}：{why}")
                    streak = streak + 1 if short(why) in ("没有权限", "网页上没有 PDF") else 0
                    idle = idle + 1 if "没有人来" in why else 0
                save()
                if mark:
                    mark(True)
                if idle >= 2:
                    return end("连着两次响铃都没有人来过验证，先停下了。电脑前有人的时候，再说一次「人机协同下载」会接着做", True)
                if why == "网站拒绝访问":
                    for q, _ in L[i + 1:]:
                        miss(q, host, "没试：这个网站拒绝访问")
                    say(f"  {host} 拒绝访问，剩下的 {len(L) - i - 1} 篇不试了")
                    break
                t = time.time()
                while time.time() - t < (gap if i < len(L) - 1 else 1) and not halt():       # 两篇之间留个间隔，别让网站觉得是在批量抓取
                    B.pump(.5)
    except Gone:
        return end("浏览器窗口被关掉了，人机协同提前结束。再说一次「人机协同下载」会接着做", True)
    finally:
        bell.off()
        save()
        if not R["cut"]:
            try:
                B.quit()
            except Gone:
                pass
            rmtree(BOX)
    return end()
