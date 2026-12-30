# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""进度小窗：每 2 秒读一次后台任务的进度，显示给用户看。
只读本机的进度文件，不联网；关掉小窗不影响下载。没有图形界面可用时，改成开一个终端窗口显示。"""
import os, subprocess, sys, time
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import HOME, alive, progress_line, read_json, titled, write_json

TASKS = os.path.join(HOME, "任务")
LOCK, QUEUE, ME = os.path.join(TASKS, "运行中.json"), os.path.join(TASKS, "队列.json"), os.path.join(TASKS, "窗口.json")
GAP = 2000                                              # 毫秒


def current(last=None):
    """现在该显示哪个任务：(进度, 后面还排着几个)。没有任务在跑时，接着显示刚才那个的结果。"""
    L = read_json(QUEUE)
    L = [t["base"] for t in L if isinstance(t, dict) and t.get("base")] if isinstance(L, list) else []
    d = read_json(LOCK) or {}
    base = d.get("base") if alive(d.get("pid")) else None
    base = base or (L[0] if L else None) or last
    return (read_json(os.path.join(base, "_记录", "进度.json")) if base else None), max(0, len(L) - 1)


def paused(d):
    """有网站停着的时候，说一句：免得用户以为卡住了，或者以为脚本在硬闯。"""
    L = [x for x in (d.get("rest") or "").split("；") if x]
    rest = "；".join(L[:2]) if len(L) < 3 else f"{L[0]}；另外还有 {len(L) - 1} 个网站也歇着"      # 小窗里只放得下两行
    return "　".join(x for x in (f"{rest}，别的途径照常下载。" if rest else "", f"有 {d['wall']} 个网站要过人机验证，没有硬闯，最后会列出链接。" if d.get("wall") else "") if x)


def reveal(path):
    try:
        if sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def gui():
    import tkinter as tk
    from tkinter import ttk
    if sys.platform == "darwin" and tk.TkVersion < 8.6:   # 苹果自带的旧版 Tk 在新系统上会画成一片黑
        raise ImportError("Tk 太旧")
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    root.withdraw()
    root.title("DaoPaperDownload 下载进度")
    font = {"win32": "Microsoft YaHei UI", "darwin": "PingFang SC"}.get(sys.platform, "")
    size = 13 if sys.platform == "darwin" else 10
    s = root.winfo_fpixels("1i") / 96                   # 高分屏上跟着放大
    W = int(600 * s)
    box = tk.Frame(root, padx=int(16 * s), pady=int(12 * s))
    box.pack(fill="both", expand=True)
    head = tk.Label(box, text="", font=(font, size + 1, "bold"), anchor="w", justify="left", wraplength=W - int(36 * s))
    head.pack(fill="x")
    line = tk.Label(box, text="正在读取进度……", font=(font, size), anchor="nw", justify="left", wraplength=W - int(36 * s), height=4)
    line.pack(fill="x", pady=(int(6 * s), int(2 * s)))
    hold = tk.Label(box, text="", font=(font, size - 1), fg="#B45309", anchor="nw", justify="left", wraplength=W - int(36 * s), height=2)      # 哪些网站正在歇着
    hold.pack(fill="x", pady=(0, int(6 * s)))
    bar = ttk.Progressbar(box, mode="determinate", maximum=100)
    bar.pack(fill="x")
    foot = tk.Frame(box)
    foot.pack(fill="x", pady=(int(8 * s), 0))
    tip = tk.Label(foot, text="每 2 秒刷新一次。关掉这个小窗不影响下载。", font=(font, size - 1), fg="#666666", anchor="w")
    tip.pack(side="left")
    st = dict(base=None, idle=0.0)
    tk.Button(foot, text="打开文件夹", font=(font, size - 1), command=lambda: st["base"] and reveal(st["base"])).pack(side="right")
    top = tk.BooleanVar(value=True)
    tk.Checkbutton(foot, text="总在最前", font=(font, size - 1), variable=top, command=lambda: root.attributes("-topmost", top.get())).pack(side="right", padx=int(8 * s))

    def tick():
        d, more = current(st["base"])
        try:
            write_json(ME, dict(pid=os.getpid(), beat=time.time()))
        except OSError:
            pass
        if d:
            st["base"] = d.get("base") or st["base"]
            head.config(text=titled(d["label"]) if d.get("label") else "DaoPaperDownload")
            line.config(text=progress_line(d))
            on = d.get("state") in ("排队", "运行")
            if d.get("state") == "运行" and d.get("mode") == "go" and time.time() - d.get("beat", 0) > 60:
                line.config(text=progress_line(d) + "\n（后台进程有一分钟没有动静了：对 AI 说「看一下下载进度」，它会自动接着下）")
            hold.config(text=paused(d) if on else "")
            bar.config(value=100 if d.get("state") == "完成" else 100 * max(0, d.get("k", 1) - 1) / d["total"] if d.get("total") else 0)
            tip.config(text=(f"后面还有 {more} 个任务在排队。" if more else "") + ("每 2 秒刷新一次。关掉这个小窗不影响下载。" if on else "可以回到 AI 的对话里看汇报了。"))
            st["idle"] = 0 if on or more else st["idle"] + GAP / 1000
        else:
            st["idle"] += GAP / 1000
        if st["idle"] > 1800:                            # 结束半小时还没人关：自己关
            return root.destroy()
        root.after(GAP, tick)
    root.update_idletasks()
    w, h = W, box.winfo_reqheight()
    root.geometry(f"{w}x{h}+{root.winfo_screenwidth() - w - int(24 * s)}+{root.winfo_screenheight() - h - int(96 * s)}")      # 屏幕右下角
    root.resizable(False, False)
    root.attributes("-topmost", True)
    root.deiconify()
    tick()
    root.mainloop()


def console():
    """没有图形界面：开一个终端窗口，里面每 2 秒显示一行。"""
    cmd = [sys.executable.replace("pythonw.exe", "python.exe"), os.path.join(HERE, "run.py"), "watch"]
    if sys.platform == "win32":
        subprocess.Popen(["cmd", "/c", "start", "DaoPaperDownload 下载进度", "cmd", "/c"] + cmd, creationflags=0x08000000)
    elif sys.platform == "darwin":
        f = os.path.join(TASKS, "下载进度.command")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexec " + " ".join("'" + c.replace("'", "'\\''") + "'" for c in cmd) + "\n")
        os.chmod(f, 0o755)
        subprocess.Popen(["open", f])
    else:
        for t in (["x-terminal-emulator", "-e"], ["gnome-terminal", "--"], ["konsole", "-e"], ["xterm", "-e"]):
            try:
                subprocess.Popen(t + cmd)
                break
            except OSError:
                continue


def main():
    d = read_json(ME) or {}
    if d.get("pid") != os.getpid() and alive(d.get("pid")) and time.time() - d.get("beat", 0) < 30:
        return                                          # 已经开着一个
    os.makedirs(TASKS, exist_ok=True)
    try:
        gui()
    except Exception:                                   # 没装 tkinter、没有桌面……
        try:
            console()
        except OSError:
            pass


if __name__ == "__main__":
    main()
