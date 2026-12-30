# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""本机的小账本（SQLite，一个文件）：查过的论文、作者、机构、期刊信息记下来，不重复去问；今天的免费额度还剩多少；哪些网站正在歇着；最近查了几次人。
放在用户主目录的 .daopaperdownload 里，前台命令和后台任务共用同一本账。打不开、写坏了，就当没有它：照常干活，只是记不住。"""
import json, os, threading, time, zlib

KEEP = 60                                               # 超过这么多天的清掉
BIG = 400 * 1024 * 1024                                 # 账本大过这么多，先清旧的一半
TABLES = """CREATE TABLE IF NOT EXISTS seen(k TEXT PRIMARY KEY, t REAL, v BLOB);
CREATE TABLE IF NOT EXISTS rest(host TEXT PRIMARY KEY, until REAL, n INTEGER);
CREATE TABLE IF NOT EXISTS note(k TEXT PRIMARY KEY, t REAL, v TEXT);
CREATE TABLE IF NOT EXISTS runs(t REAL, what TEXT);"""


class Store:
    def __init__(self, path):
        self.path, self.lock, self.db = path, threading.RLock(), None
        self._open()

    def _open(self, again=True):
        try:
            import sqlite3
        except ImportError:                             # 有的 Python 没带这个模块
            return
        self.err, db = sqlite3.Error, None
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            db = sqlite3.connect(self.path, timeout=10, check_same_thread=False, isolation_level=None)
            for s in ("PRAGMA journal_mode=WAL", "PRAGMA synchronous=NORMAL"):      # 一个写、几个读，互不耽误
                db.execute(s).fetchall()
            db.executescript(TABLES)
            self.db = db
        except (sqlite3.OperationalError, OSError):     # 没有写的权限、硬盘满了、被别的程序锁着
            self.db = None
        except sqlite3.DatabaseError:                   # 文件坏了：挪到一边，重新开一本
            db.close()
            try:
                os.replace(self.path, self.path + ".坏了")
            except OSError:
                again = False
            if again:
                self._open(False)

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    def run(self, sql, *args):
        """执行一句，返回结果的每一行；做不成返回空表，不报错。"""
        if self.db is None:
            return []
        with self.lock:
            try:
                return self.db.execute(sql, args).fetchall()
            except self.err:
                return []

    # ---------- 查过的 ----------
    def get(self, k, days):
        """days 天以内查过的：返回 (多久以前查的（秒）, 结果)；没有返回 None。"""
        for t, v in self.run("SELECT t, v FROM seen WHERE k=?", k):
            if 0 <= time.time() - t < days * 86400:
                try:
                    return time.time() - t, json.loads(zlib.decompress(v))
                except (ValueError, zlib.error, TypeError):
                    pass
        return None

    def put(self, k, v, t=None):
        if self.db is None:
            return False
        self.run("INSERT OR REPLACE INTO seen VALUES(?,?,?)", k, t or time.time(), zlib.compress(json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace"), 6))
        return True

    # ---------- 歇着的网站 ----------
    def rests(self):
        """{网站: (歇到几点, 连着第几次)}。歇完半小时以上的不算了。"""
        return {h: (u, n) for h, u, n in self.run("SELECT host, until, n FROM rest WHERE until>?", time.time() - 1800)}

    def rest(self, host, until=None, n=0):
        """until 不写：它好了，从名单上去掉。"""
        self.run("INSERT OR REPLACE INTO rest VALUES(?,?,?)", host, until, n) if until else self.run("DELETE FROM rest WHERE host=?", host)

    # ---------- 零碎 ----------
    def note(self, k, v=None):
        """记一条，或者看一条（不写 v）：返回 (什么时候记的, 内容)。"""
        if v is not None:
            self.run("INSERT OR REPLACE INTO note VALUES(?,?,?)", k, time.time(), json.dumps(v, ensure_ascii=False))
        for t, s in self.run("SELECT t, v FROM note WHERE k=?", k):
            return t, json.loads(s)
        return 0, None

    def tick(self, what, sec=3600):
        """记一次，返回最近 sec 秒里一共几次。"""
        self.run("INSERT INTO runs VALUES(?,?)", time.time(), what)
        return (self.run("SELECT COUNT(*) FROM runs WHERE what=? AND t>?", what, time.time() - sec) or [(1,)])[0][0]

    def tidy(self):
        """每天清一次旧的。"""
        if self.db is None or time.time() - self.note("清理")[0] < 86400:
            return
        self.note("清理", 1)
        self.run("DELETE FROM runs WHERE t<?", time.time() - 86400)
        self.run("DELETE FROM seen WHERE t<?", time.time() - KEEP * 86400)
        try:
            if os.path.getsize(self.path) > BIG:
                self.run("DELETE FROM seen WHERE t<(SELECT AVG(t) FROM seen)")
        except OSError:
            pass
