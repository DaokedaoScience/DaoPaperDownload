# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""人机协同的提醒：网站要人机验证时，响大约 10 秒的铃，屏幕右上角弹出一个总在最前的提醒窗（不占键盘焦点：弹出来时万一抢到了，马上还给原来的窗口）。

  remind.py                                         试一下：看看提醒窗、听听铃声
  remind.py <验证|登录> <网站> <论文题目> <最多等几秒> <主程序的进程号> <浏览器的进程号>     人机协同时由 human.py 调用

点提醒窗上任何一个按钮，铃声立刻停、窗口关掉；验证通过后主程序会把它关掉；主程序不在了、到时间了，它自己退出。
没人理的话，每过一分钟再响 10 秒。环境变量 DAOPAPERDOWNLOAD_QUIET=1 时只弹窗、不出声。"""
import os, subprocess, sys, threading, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import alive

RING, AGAIN = 10, 60                                    # 一次响多少秒；没人理的话隔多少秒再响一次
TEXT = {"验证": ("需要你过一下人机验证", "请到自动打开的那个浏览器窗口里，把网页上的验证点一下。", "验证通过后，这个提醒会自己消失，后面的下载自动继续。", "打开浏览器去验证"),
        "登录": ("需要你登录学校图书馆", "请到自动打开的那个浏览器窗口里，登录学校图书馆的账号。", "登录好以后，这个提醒会自己消失，后面的下载自动继续。", "打开浏览器去登录")}


class Bell:
    """铃声。start 之后一直响，到 stop 为止；进程一退出声音也就没了。"""
    WAV = ""                                            # 想换铃声：放一个 .wav 的路径（只在 Windows 上用）

    def __init__(self):
        self.on, self.kid, self.mode = False, None, ""

    def start(self):
        if self.on or os.environ.get("DAOPAPERDOWNLOAD_QUIET"):
            return
        self.on = True
        if os.name == "nt":
            try:
                import winsound
                f = self.WAV or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Media", "Alarm01.wav")
                if os.path.exists(f):                   # 系统自带的闹铃声，循环播放
                    winsound.PlaySound(f, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP | winsound.SND_NODEFAULT)
                else:
                    winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_LOOP)
                self.mode = "wav"
                return
            except (ImportError, RuntimeError, OSError):
                pass
        self.mode = "loop"
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        """没有现成的循环播放可用时：一声一声地响。"""
        while self.on:
            try:
                if os.name == "nt":
                    import winsound
                    for hz in (880, 660):
                        if self.on:
                            winsound.Beep(hz, 350)
                    continue
                cmd = next((c for c in (["afplay", "/System/Library/Sounds/Glass.aiff"], ["paplay", "/usr/share/sounds/freedesktop/stereo/complete.oga"], ["canberra-gtk-play", "-i", "bell"]) if _which(c[0])), None)
                if cmd:
                    self.kid = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    self.kid.wait(8)
                else:
                    with open("/dev/tty", "w") as f:
                        f.write("\a")
                    time.sleep(1)
            except (OSError, RuntimeError, subprocess.SubprocessError):
                time.sleep(1)

    def stop(self):
        was, self.on = self.on, False
        if not was:
            return
        if self.mode == "wav":
            try:
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            except (ImportError, RuntimeError, OSError):
                pass
        k = self.kid
        if k and k.poll() is None:
            try:
                k.kill()
            except OSError:
                pass


def _which(name):
    import shutil
    return shutil.which(name)


def front(pid):
    """把那个浏览器窗口带到最前面。做不到就算了。"""
    try:
        if os.name == "nt" and pid:
            import ctypes
            from ctypes import wintypes
            u, found = ctypes.windll.user32, []
            u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            for f in (u.IsWindowVisible, u.GetWindowTextLengthW, u.IsIconic, u.SetForegroundWindow):
                f.argtypes = [wintypes.HWND]
            u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def each(h, _):
                p = wintypes.DWORD()
                u.GetWindowThreadProcessId(h, ctypes.byref(p))
                if p.value == pid and u.IsWindowVisible(h) and u.GetWindowTextLengthW(h):
                    found.append(h)
                return True
            u.EnumWindows(each, 0)
            for h in found[:1]:                         # 最上面的那一个
                if u.IsIconic(h):
                    u.ShowWindow(h, 9)
                u.SetForegroundWindow(h)
        elif sys.platform == "darwin" and pid:
            subprocess.Popen(["osascript", "-e", f'tell application "System Events" to set frontmost of (first process whose unix id is {int(pid)}) to true'],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def foreground():
    """（Windows）现在最前面的窗口，和它是哪个进程的。查不到返回 (None, 0)。"""
    try:
        import ctypes
        from ctypes import wintypes
        u, pid = ctypes.windll.user32, wintypes.DWORD()
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        h = u.GetForegroundWindow()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        return h, pid.value
    except Exception:
        return None, 0


def attending(pid, within=20):
    """用户是不是正在这个浏览器里操作着：最前面的窗口是它的，而且刚刚还动过键盘鼠标。这种时候不用响铃去叫人。
    只在 Windows 上查得了；别的系统一律当作不在（照常提醒）。"""
    if os.name != "nt" or not pid or foreground()[1] != pid:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class Last(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
        x, k = Last(ctypes.sizeof(Last), 0), ctypes.windll.kernel32
        k.GetTickCount.restype = wintypes.DWORD
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(x)):
            return False
        return ((k.GetTickCount() - x.dwTime) & 0xFFFFFFFF) < within * 1000
    except Exception:
        return False


def give_back(h):
    """把键盘焦点还给原来那个窗口。"""
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        u.IsWindow.argtypes = u.SetForegroundWindow.argtypes = [wintypes.HWND]
        if h and u.IsWindow(h):
            u.SetForegroundWindow(h)
    except Exception:
        pass


def clock(sec):
    sec = max(0, int(sec))
    return f"{sec // 60} 分 {sec % 60:02d} 秒" if sec >= 60 else f"{sec} 秒"


def gui(kind, host, title, sec, parent, chrome, hook=None):
    """提醒窗。hook(root, 两个按钮, bell)：自检和测试时用来模拟点击。"""
    import tkinter as tk
    if sys.platform == "darwin" and tk.TkVersion < 8.6:
        raise ImportError("Tk 太旧")
    if os.name == "nt":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    head, what, then, go = TEXT.get(kind, TEXT["验证"])
    before = foreground()[0] if os.name == "nt" else None      # 用户现在正用着的窗口
    root, bell, end = tk.Tk(), Bell(), time.time() + sec
    root.withdraw()
    root.title("DaoPaperDownload 提醒")
    card = os.name == "nt"                              # Windows 上做成没有标题栏的卡片，像系统通知那样；按住顶上那一条可以拖走
    if card:
        root.overrideredirect(True)
    font = {"win32": "Microsoft YaHei UI", "darwin": "PingFang SC"}.get(sys.platform, "")
    size = 14 if sys.platform == "darwin" else 11
    s = root.winfo_fpixels("1i") / 96
    W = int(520 * s)
    edge = tk.Frame(root, bg="#E8590C", padx=int(2 * s) if card else 0, pady=int(2 * s) if card else 0)
    edge.pack(fill="both", expand=True)
    bar = tk.Frame(edge, bg="#E8590C", height=int(8 * s))
    bar.pack(fill="x")
    if card:
        name = tk.Label(bar, text="DaoPaperDownload 提醒", font=(font, size - 2), bg="#E8590C", fg="#FFFFFF", padx=int(10 * s), pady=int(4 * s))
        name.pack(side="left")
        x = tk.Label(bar, text="✕", font=(font, size), bg="#E8590C", fg="#FFFFFF", padx=int(12 * s), cursor="hand2")
        x.pack(side="right")
        x.bind("<Button-1>", lambda e: close())
        pos = {}

        def grab(e):
            pos["d"] = (e.x_root - root.winfo_x(), e.y_root - root.winfo_y())

        def drag(e):
            if "d" in pos:
                root.geometry(f"+{e.x_root - pos['d'][0]}+{e.y_root - pos['d'][1]}")
        for w in (bar, name):
            w.bind("<Button-1>", grab)
            w.bind("<B1-Motion>", drag)
    box = tk.Frame(edge, padx=int(22 * s), pady=int(16 * s), bg="#FFFFFF")
    box.pack(fill="both", expand=True)
    lab = lambda text, **kw: tk.Label(box, text=text, anchor="w", justify="left", wraplength=W - int(48 * s), bg="#FFFFFF", **kw)
    lab(head, font=(font, size + 7, "bold"), fg="#C92A2A").pack(fill="x")
    lab(f"网站：{host}" + (f"\n论文：{title[:90]}" if title else ""), font=(font, size - 1), fg="#555555").pack(fill="x", pady=(int(8 * s), int(10 * s)))
    lab(what, font=(font, size + 1)).pack(fill="x")
    lab(then, font=(font, size), fg="#333333").pack(fill="x", pady=(int(4 * s), int(14 * s)))
    row = tk.Frame(box, bg="#FFFFFF")
    row.pack(fill="x")
    left = lab("", font=(font, size - 1), fg="#777777")
    left.pack(fill="x", pady=(int(12 * s), 0))

    jobs = {}

    def close(show=False):
        bell.stop()                                     # 先停铃，再做别的
        for j in jobs.values():
            try:
                root.after_cancel(j)
            except Exception:
                pass
        if show:
            front(chrome)
        root.destroy()
    b1 = tk.Button(row, text=go, font=(font, size, "bold"), bg="#1971C2", fg="#FFFFFF", activebackground="#1864AB", activeforeground="#FFFFFF", relief="flat", padx=int(16 * s), pady=int(6 * s), command=lambda: close(True))
    b1.pack(side="left")
    b2 = tk.Button(row, text="知道了（停止响铃）", font=(font, size), relief="groove", padx=int(12 * s), pady=int(6 * s), command=close)
    b2.pack(side="left", padx=int(12 * s))
    root.protocol("WM_DELETE_WINDOW", close)

    def ring():
        if attending(chrome):                           # 用户已经在那个浏览器里操作着：不响，过几秒再看
            jobs["响"] = root.after(5000, ring)
            return
        bell.start()
        jobs["停"] = root.after(RING * 1000, bell.stop)
        jobs["响"] = root.after(AGAIN * 1000, ring)     # 没人理：过一分钟再响一次

    def tick():
        if time.time() >= end or (parent and not alive(parent)):
            return close()
        left.config(text=f"还会等你 {clock(end - time.time())}。到时间没人处理，就先跳过这一篇。")
        jobs["钟"] = root.after(500, tick)
    root.update_idletasks()
    h = root.winfo_reqheight()
    root.geometry(f"{W}x{h}+{root.winfo_screenwidth() - W - int(28 * s)}+{int(48 * s)}")      # 屏幕右上角：不挡住浏览器中间的验证
    root.resizable(False, False)
    root.attributes("-topmost", True)
    root.deiconify()
    root.lift()

    def calm(n=0):                                      # 弹出来的头半秒：要是把键盘焦点抢过来了，马上还回去（用户可能正在别的窗口里打字）
        h, pid = foreground()
        if pid == os.getpid() and h != before:
            give_back(before)
        if n < 12:
            jobs["焦点"] = root.after(40, lambda: calm(n + 1))
    if before:
        calm()
    ring()
    tick()
    if hook:
        hook(root, (b1, b2), bell)
    try:
        root.mainloop()
    finally:
        bell.stop()


def plain(kind, host, title, sec):
    """没有 tkinter 时：用系统自带的对话框。对话框一关，铃声就停。"""
    head, what, then, _ = TEXT.get(kind, TEXT["验证"])
    text, bell = f"{what}\n\n网站：{host}\n论文：{title[:90]}\n\n{then}", Bell()
    bell.start()
    threading.Timer(RING, bell.stop).start()
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.user32.MessageBoxTimeoutW(None, text, "DaoPaperDownload：" + head, 0x30 | 0x40000 | 0x10000, 0, int(sec * 1000))
        elif sys.platform == "darwin":
            q = lambda x: x.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.run(["osascript", "-e", f'display dialog "{q(text)}" with title "{q("DaoPaperDownload：" + head)}" buttons {{"知道了"}} default button 1 giving up after {int(sec)}'],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=sec + 5)
        elif _which("zenity"):
            subprocess.run(["zenity", "--warning", "--title", "DaoPaperDownload：" + head, "--text", text, "--timeout", str(int(sec))], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=sec + 5)
        else:
            if _which("notify-send"):
                subprocess.run(["notify-send", "-u", "critical", "DaoPaperDownload：" + head, text], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            time.sleep(RING)
    except (OSError, subprocess.SubprocessError, AttributeError):
        time.sleep(RING)
    finally:
        bell.stop()


def main(argv):
    if len(argv) >= 4:
        kind, host, title, sec = argv[0], argv[1], argv[2], float(argv[3])
        parent, chrome = (int(x) if x.isdigit() else 0 for x in (argv[4:6] + ["0", "0"])[:2])
    else:                                               # 不带参数：试一下
        kind, host, title, sec, parent, chrome = "验证", "www.example.com", "（这是试一下：点任何一个按钮，铃声都会马上停）", 30, 0, 0
    try:
        gui(kind, host, title, sec, parent, chrome)
    except Exception:                                   # 没装 tkinter、没有桌面……
        plain(kind, host, title, sec)


if __name__ == "__main__":
    main(sys.argv[1:])
