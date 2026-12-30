# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""发布新版本（给项目作者用，用户用不到）。

  python tools/release.py 8.1 "新增某某来源" "修正某某问题"      先自检，再写好 version.json；然后把整个文件夹里的东西传到 GitHub
  python tools/release.py --check                               传完以后运行：看 GitHub 上的文件齐不齐、用户能不能更新到；镜像还是旧的，就请它刷新

用户下次使用时会自动换成这一版。三件事要记住：版本号必须比 GitHub 上的大；version.json 必须和其他文件一起传；传完一定要 --check。
改了任何一个文件都要重新发布一次，哪怕只改了一个字：version.json 里记着每个文件的校验码，对不上的用户不会收（只有 README、LICENSE、NOTICE 可以随时改）。
tools/run.py 的位置和它的 version 命令不要改：老版本升级时，要靠它在用户的电脑上试跑。"""
import collections, json, os, shutil, subprocess, sys, tempfile, time
from urllib.parse import quote
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import update as U
from common import ROOT, VERSION, setup_console
I = U.I

TOP = ("SKILL.md", "AGENTS.md", "CLAUDE.md", "install.py", "requirements.txt")
PURGE = f"https://purge.jsdelivr.net/gh/{I.REPO}@{I.BRANCH}/"


def collect():
    out = {}
    for p in TOP:
        out[p] = os.path.join(ROOT, p)
    for d in ("tools",):
        for r, ds, fs in os.walk(os.path.join(ROOT, d)):
            ds[:] = [x for x in ds if not x.startswith((".", "__"))]
            for f in fs:
                if not f.startswith((".", "~")) and not f.endswith((".pyc", ".new")):
                    q = os.path.join(r, f)
                    out[os.path.relpath(q, ROOT).replace(os.sep, "/")] = q
    res = {}
    for p, q in sorted(out.items()):
        with open(q, "rb") as f:
            res[p] = U.digest(p, f.read())
    return res


def check():
    whole = next((f for f in (I.unpack(I.fetch(u, 90)[1] or b"") for u in I.ZIPS) if f), None)      # 整个仓库现在的样子，没有缓存
    if whole is None:
        print("连不上 GitHub（或者仓库还是空的），换个网络再试。")
        return False
    if "version.json" not in whole:
        deep = [p for p in whole if p.endswith("/version.json")]
        print(f"✗ GitHub 上没有 version.json。{'它在 ' + deep[0] + '：多传了一层文件夹。' if deep else ''}要把文件夹里面的东西传到仓库最外层，不是传整个文件夹：https://github.com/{I.REPO}")
        return False
    try:
        man = I.verify(whole.get)[0]
    except U.Mismatch as e:
        print(f"✗ GitHub 上的文件不齐，或者不是同一版：{e}。请把文件夹里的东西重新传一遍，用户在这之前不会收到这一版。")
        return False
    v, want = str(man["version"]), man["files"]
    print(f"GitHub 上是 {v}，{len(want)} 个文件全部对上；本机是 {VERSION}。")
    if v != VERSION or want != collect():
        print("✗ 两边不一样：" + ("新版本还没传上去。" if v != VERSION else "本机改过文件，但没有重新发布。"))
        return False
    more = [p for p in whole if p not in want and p not in I.DOCS and p != "version.json" and not p.startswith(".")]
    if more:
        print(f"仓库里还有 {len(more)} 个用不到的文件，可以删掉：{'、'.join(more[:8])}")
    seen, old = collections.Counter(), collections.defaultdict(set)

    def look(base, p):
        st, b = I.fetch(base + quote(p), 25)
        seen[base] += bool(st)
        if st and (b is None or b != whole[p] if p == "version.json" else b is None or U.digest(p, b) != want[p]):
            old[base].add(p)
    files = ["version.json", *want]
    I.crowd([lambda b=b, p=p: look(b, p) for p in files for b in I.RAW], time.time() + 150, k=16)
    print("用户从这些地方下载，哪个通用哪个：")
    for b in I.RAW:
        print(f"  {b.split('/')[2]:28}" + ("从你的网络连不上" if not seen[b] else f"{len(old[b])} 个文件还是旧的" if old[b] else f"已经是 {v}"))
    stale = sorted(set().union(*(old[b] for b in I.RAW[1:])))
    if stale:                                           # jsDelivr 的镜像最多缓存 12 小时，可以请它提前刷新
        done = []
        I.crowd([lambda p=p: I.fetch(PURGE + quote(p), 25)[0] == 200 and done.append(p) for p in stale], time.time() + 90, lambda: len(done) == len(stale), 8)
        print(f"镜像里旧的有 {len(stale)} 个文件，已经请 jsDelivr 刷新了 {len(done)} 个。过几分钟再运行一次本命令看看；刷新不了的，最多 12 小时后会自己变新。")
    if old[I.RAW[0]]:
        print("raw.githubusercontent.com 有 5 分钟的缓存，等一会儿再看。")
    print(f"✓ 发布好了，用户下次使用时会自动更新到 {v}。")
    return True


def main():
    setup_console()
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if "--check" in sys.argv:
        sys.exit(0 if check() else 1)
    if not a or not U.re.fullmatch(r"\d+(\.\d+){1,2}", a[0]):
        print(__doc__)
        sys.exit(1)
    new = a[0]
    info = I.newest(15)[0]
    if info and not U.newer(new, info["version"]):
        print(f"GitHub 上已经是 {info['version']}，新版本号要比它大，否则用户收不到更新")
        sys.exit(1)
    if subprocess.run([sys.executable, os.path.join(ROOT, "tools", "selftest.py")], env=dict(os.environ, PYTHONIOENCODING="utf-8")).returncode:
        print("自检没通过，先修好再发布（自动更新会让所有人都换成这一版）")
        sys.exit(1)
    man = {"version": new, "date": time.strftime("%Y-%m-%d"), "changes": a[1:], "files": collect()}
    d = tempfile.mkdtemp()                              # 只把要发布的文件拷出来试跑：和用户更新时一样，漏了哪个文件这里就会发现
    try:
        for p in man["files"]:
            os.makedirs(os.path.dirname(os.path.join(d, p)), exist_ok=True)
            shutil.copyfile(os.path.join(ROOT, p), os.path.join(d, p))
        r = subprocess.run([sys.executable, os.path.join(d, "tools", "run.py"), "version"], env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1"), capture_output=True, text=True, encoding="utf-8", errors="replace")
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if r.returncode:
        print(f"只用要发布的 {len(man['files'])} 个文件跑不起来，多半是有文件没放在 tools 文件夹里：\n{(r.stdout + r.stderr)[-600:]}")
        sys.exit(1)
    with open(os.path.join(ROOT, "version.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    print(f"\n{new} 已准备好。接下来：\n1. 把这个文件夹里面的东西全部传到 https://github.com/{I.REPO}（传到最外层，不要多套一层文件夹）\n2. 传完运行：python tools/release.py --check")


if __name__ == "__main__":
    main()
