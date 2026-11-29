# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""fastgh.py — fastgh 的 Python/Tkinter 实现。

镜像方案通过 JSON 导入；内置方案只有 jsDelivr 与 GitHub Raw 直连。
"""
import ctypes
import json
import os
import re
import threading
import time
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote

try:
    import requests
except ImportError:
    raise SystemExit("需要 requests：pip install requests")

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, filedialog
import tkinter.font as tkfont

# ---------- 高 DPI（必须在 Tk() 之前） ----------
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


# ==================== 内置方案 ====================
BUILTIN_SCHEME = {
    "id": "builtin-all",
    "name": "内置 · jsDelivr 与直连",
    "builtin": True,
    "mirrors": [
        {
            "id": "m-jsdelivr",
            "name": "jsDelivr",
            "base": "https://cdn.jsdelivr.net",
            "formatFile": "https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}",
            "formatApi": "",
            "formatArchive": "",
            "formatAsset": "",
            "enabled": True,
            "priority": 0,
            "lastTestMs": -1,
            "lastTestOk": False,
            "lastTestNote": "",
        },
        {
            "id": "m-direct",
            "name": "GitHub Raw（直连）",
            "base": "https://raw.githubusercontent.com",
            "formatFile": "https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}",
            "formatApi": "https://api.github.com/{api}",
            "formatArchive": "https://github.com/{owner}/{repo}/archive/{ref}.zip",
            "formatAsset": "{url}",
            "enabled": True,
            "priority": 1,
            "lastTestMs": -1,
            "lastTestOk": False,
            "lastTestNote": "",
        },
    ],
}

README_NAMES = ["README.md", "readme.md", "Readme.md", "README.rst",
                "README.txt", "README"]
BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".pdf", ".zip", ".gz",
    ".tar", ".7z", ".rar", ".exe", ".dll", ".so", ".dylib", ".woff", ".woff2",
    ".ttf", ".otf", ".mp3", ".mp4", ".webm", ".wasm",
}
TEST_OWNER, TEST_REPO, TEST_BRANCH = "octocat", "Hello-World", "master"
STORE_DIR = Path.home() / ".fastgh"
STORE_FILE = STORE_DIR / "schemes.json"
UA = "Mozilla/5.0 (compatible; fastgh-py/2.0)"


def format_size(n):
    n = max(0, int(n or 0))
    for unit in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def gen_id(prefix="m-"):
    return prefix + uuid.uuid4().hex[:8]


def encode_path(path):
    return "/".join(quote(part, safe="") for part in (path or "").split("/"))


def expand_format(fmt, mirror, owner="", repo="", branch="", path="",
                  api="", ref="", url=""):
    if not fmt:
        return ""
    b = branch or "HEAD"
    r = ref or b
    encoded = encode_path(path)
    raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{b}/{encoded}"
    api_url = f"https://api.github.com/{api}"
    archive_url = f"https://github.com/{owner}/{repo}/archive/{r}.zip"
    return (fmt
            .replace("{base}", (mirror.get("base") or "").rstrip("/"))
            .replace("{owner}", owner or "")
            .replace("{repo}", repo or "")
            .replace("{branch}", b)
            .replace("{path}", encoded)
            .replace("{api}", api or "")
            .replace("{ref}", r)
            .replace("{rawUrl}", raw_url)
            .replace("{apiUrl}", api_url)
            .replace("{archiveUrl}", archive_url)
            .replace("{url}", url or ""))


def normalize_mirror(m):
    return {
        "id": m.get("id") or gen_id("m-"),
        "name": m.get("name") or "未命名镜像",
        "base": m.get("base") or "",
        "formatFile": m.get("formatFile") or "",
        "formatApi": m.get("formatApi") or "",
        "formatArchive": m.get("formatArchive") or "",
        "formatAsset": m.get("formatAsset") or "",
        "enabled": bool(m.get("enabled", True)),
        "priority": int(m.get("priority", 0) or 0),
        "lastTestMs": int(m.get("lastTestMs", -1) or -1),
        "lastTestOk": bool(m.get("lastTestOk", False)),
        "lastTestNote": m.get("lastTestNote") or "",
    }


def make_builtin():
    return json.loads(json.dumps(BUILTIN_SCHEME))


# ==================== 方案存储 ====================
class SchemeStore:
    def __init__(self, path=STORE_FILE):
        self.path = Path(path)
        self.schemes = []
        self.active_id = BUILTIN_SCHEME["id"]
        self.load()

    def load(self):
        raw = {}
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                raw = {}
        schemes = []
        if isinstance(raw, dict):
            for s in raw.get("schemes", []) or []:
                if not isinstance(s, dict) or s.get("builtin"):
                    continue
                mirrors = [normalize_mirror(m) for m in (s.get("mirrors") or [])
                           if isinstance(m, dict)]
                if not mirrors:
                    continue
                schemes.append({
                    "id": s.get("id") or gen_id("s-"),
                    "name": s.get("name") or "导入方案",
                    "builtin": False,
                    "mirrors": mirrors,
                })
        builtin = make_builtin()
        seen = {builtin["id"]}
        for s in schemes:
            while s["id"] in seen:
                s["id"] = gen_id("s-")
            seen.add(s["id"])
        self.schemes = [builtin] + schemes
        active = raw.get("activeSchemeId") if isinstance(raw, dict) else None
        if not any(s["id"] == active for s in self.schemes):
            active = builtin["id"]
        self.active_id = active
        self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "activeSchemeId": self.active_id,
            "schemes": [s for s in self.schemes if not s.get("builtin")],
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(self.path)

    def active(self):
        for s in self.schemes:
            if s["id"] == self.active_id:
                return s
        return self.schemes[0]

    def set_active(self, sid):
        if any(s["id"] == sid for s in self.schemes):
            self.active_id = sid
            self.save()

    def remove_scheme(self, sid):
        s = next((x for x in self.schemes if x["id"] == sid), None)
        if not s or s.get("builtin"):
            return False
        self.schemes.remove(s)
        if self.active_id == sid:
            self.active_id = self.schemes[0]["id"]
        self.save()
        return True

    def import_text(self, text):
        try:
            obj = json.loads(text)
        except Exception as e:
            raise ValueError(f"JSON 解析失败：{e}")
        if isinstance(obj, dict) and isinstance(obj.get("schemes"), list):
            arr = obj["schemes"]
        elif isinstance(obj, dict) and isinstance(obj.get("mirrors"), list):
            arr = [obj]
        else:
            raise ValueError("文件中没有有效的镜像方案")
        last = None
        for s in arr:
            if not isinstance(s, dict):
                continue
            mirrors = [normalize_mirror(m) for m in (s.get("mirrors") or [])
                       if isinstance(m, dict)]
            if not mirrors:
                continue
            scheme = {
                "id": gen_id("s-"),
                "name": s.get("name") or "导入方案",
                "builtin": False,
                "mirrors": mirrors,
            }
            self.schemes.append(scheme)
            last = scheme["id"]
        if not last:
            raise ValueError("方案中没有镜像项")
        self.active_id = last
        self.save()
        return last

    def export_active(self, path):
        s = self.active()
        data = {
            "version": 2,
            "id": s["id"],
            "name": s["name"],
            "builtin": bool(s.get("builtin")),
            "mirrors": s["mirrors"],
        }
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2),
                              encoding="utf-8")


# ==================== 网络客户端 ====================
class GitHubClient:
    def __init__(self, store):
        self.store = store

    def enabled_mirrors(self):
        ms = [m for m in self.store.active()["mirrors"]
              if m.get("enabled", True)]
        ms.sort(key=lambda m: m.get("priority", 0))
        return ms

    def build_candidates(self, kind, **ctx):
        key = {"file": "formatFile", "api": "formatApi",
               "archive": "formatArchive", "asset": "formatAsset"}[kind]
        out = []
        for m in self.enabled_mirrors():
            fmt = m.get(key) or ""
            if not fmt:
                continue
            u = expand_format(fmt, m, **ctx)
            if u:
                out.append((m, u))
        return out

    def request(self, kind, timeout=10, stream=False, **ctx):
        last = "无可用镜像"
        for m, u in self.build_candidates(kind, **ctx):
            try:
                r = requests.get(u, timeout=timeout, stream=stream,
                                 headers={"User-Agent": UA})
                if r.status_code == 200:
                    return r, m, u
                last = f"HTTP {r.status_code}"
                r.close()
            except Exception as e:
                last = type(e).__name__
        print(f"[fastgh] {kind} 失败: {last}")
        return None, None, None

    def get_json(self, **ctx):
        r, m, u = self.request("api", **ctx)
        if not r:
            return None, None
        try:
            return r.json(), m
        except Exception:
            return None, m
        finally:
            r.close()

    def get_text(self, **ctx):
        r, m, u = self.request("file", **ctx)
        if not r:
            return None, None
        try:
            return r.text, m
        finally:
            r.close()

    def test_mirror(self, mirror):
        if mirror.get("formatFile"):
            url = expand_format(mirror["formatFile"], mirror,
                                owner=TEST_OWNER, repo=TEST_REPO,
                                branch=TEST_BRANCH, path="README")
        elif mirror.get("formatArchive"):
            url = expand_format(mirror["formatArchive"], mirror,
                                owner=TEST_OWNER, repo=TEST_REPO,
                                ref=TEST_BRANCH)
        elif mirror.get("formatApi"):
            url = expand_format(mirror["formatApi"], mirror,
                                owner=TEST_OWNER, repo=TEST_REPO,
                                api=f"repos/{TEST_OWNER}/{TEST_REPO}")
        else:
            return False, -1, "无可用格式"
        t0 = time.time()
        try:
            r = requests.get(url, timeout=8, stream=True,
                             headers={"User-Agent": UA})
            ok = r.status_code == 200
            if ok:
                try:
                    next(r.iter_content(64), b"")
                except Exception:
                    pass
            code = r.status_code
            r.close()
            ms = int((time.time() - t0) * 1000)
            return ok, (ms if ok else -1), ("OK" if ok else f"HTTP {code}")
        except Exception as e:
            return False, -1, type(e).__name__


# ==================== 下载弹窗 ====================
class DownloadDialog(tk.Toplevel):
    def __init__(self, parent, filename, save_path):
        super().__init__(parent)
        self.title("下载")
        self.transient(parent)
        self.resizable(False, False)
        self.cancelled = False
        self._start_time = time.time()

        frame = ttk.Frame(self, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text="文件:", font=("TkDefaultFont", 9, "bold")) \
            .grid(row=0, column=0, sticky="nw", pady=(0, 2))
        ttk.Label(frame, text=filename, wraplength=460, justify="left") \
            .grid(row=0, column=1, columnspan=2, sticky="w", pady=(0, 2))
        ttk.Label(frame, text="保存到:", foreground="gray") \
            .grid(row=1, column=0, sticky="nw", pady=(0, 2))
        ttk.Label(frame, text=save_path, wraplength=460, justify="left",
                  foreground="gray") \
            .grid(row=1, column=1, columnspan=2, sticky="w", pady=(0, 2))

        ttk.Label(frame, text="镜像源:").grid(row=2, column=0, sticky="w",
                                             pady=(6, 2))
        self.mirror_var = tk.StringVar(value="—")
        ttk.Label(frame, textvariable=self.mirror_var, foreground="#0a7",
                  font=("TkDefaultFont", 9, "bold")) \
            .grid(row=2, column=1, columnspan=2, sticky="w", pady=(6, 2))

        ttk.Label(frame, text="链接:").grid(row=3, column=0, sticky="w")
        self.link_var = tk.StringVar(value="")
        ttk.Entry(frame, textvariable=self.link_var, width=64,
                  state="readonly") \
            .grid(row=3, column=1, columnspan=2, sticky="ew", pady=(0, 2))

        self.progress = ttk.Progressbar(frame, mode="determinate", length=480)
        self.progress.grid(row=4, column=0, columnspan=3, sticky="ew",
                           pady=(10, 4))

        stat = ttk.Frame(frame)
        stat.grid(row=5, column=0, columnspan=3, sticky="ew")
        self.pct_var = tk.StringVar(value="0%")
        self.size_var = tk.StringVar(value="")
        self.speed_var = tk.StringVar(value="")
        ttk.Label(stat, textvariable=self.pct_var, width=6,
                  font=("TkDefaultFont", 9, "bold")).pack(side=tk.LEFT)
        ttk.Label(stat, textvariable=self.size_var, foreground="gray") \
            .pack(side=tk.LEFT, padx=(8, 0))
        ttk.Label(stat, textvariable=self.speed_var, foreground="gray") \
            .pack(side=tk.RIGHT)

        self.status_var = tk.StringVar(value="准备中...")
        ttk.Label(frame, textvariable=self.status_var, foreground="gray",
                  wraplength=480, justify="left") \
            .grid(row=6, column=0, columnspan=3, sticky="w", pady=(4, 0))

        btns = ttk.Frame(frame)
        btns.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.btn_close = ttk.Button(btns, text="关闭",
                                    command=self._on_close,
                                    state=tk.DISABLED)
        self.btn_close.pack(side=tk.RIGHT)
        self.btn_cancel = ttk.Button(btns, text="取消",
                                     command=self._on_cancel)
        self.btn_cancel.pack(side=tk.RIGHT, padx=(0, 6))
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.update_idletasks()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{px + (pw - w) // 2}+{py + (ph - h) // 2}")

    def set_current(self, mirror, url):
        self._start_time = time.time()
        self.mirror_var.set(mirror)
        self.link_var.set(url)
        self.progress["value"] = 0
        self.pct_var.set("0%")
        self.size_var.set("")
        self.speed_var.set("")
        self.status_var.set(f"正在从 {mirror} 下载...")

    def update_progress(self, downloaded, total):
        if total > 0:
            pct = min(int(downloaded * 100 / total), 100)
            self.progress["value"] = pct
            self.pct_var.set(f"{pct}%")
            self.size_var.set(f"{format_size(downloaded)} / {format_size(total)}")
        else:
            self.pct_var.set("…")
            self.size_var.set(format_size(downloaded))
        elapsed = time.time() - self._start_time
        if elapsed > 0.3:
            self.speed_var.set(f"{format_size(downloaded / elapsed)}/s")

    def finish(self, success, msg):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        if success:
            self.progress["value"] = 100
            self.pct_var.set("100%")
            self.speed_var.set("")
            self.status_var.set(f"✓ 下载完成 — {msg}")
            self.after(1500, self._on_close)
        else:
            self.pct_var.set("—")
            self.speed_var.set("")
            self.status_var.set(f"✗ {msg}")
        self.btn_cancel.config(state=tk.DISABLED)
        self.btn_close.config(state=tk.NORMAL)

    def _on_cancel(self):
        self.cancelled = True
        self.btn_cancel.config(state=tk.DISABLED)
        self.btn_close.config(state=tk.NORMAL)
        self.status_var.set("已取消")

    def _on_close(self):
        self.cancelled = True
        try:
            self.destroy()
        except Exception:
            pass


# ==================== 主应用 ====================
class App:
    def __init__(self, root):
        self.root = root
        self.root.title("fastgh — GitHub 多镜像客户端")
        self.store = SchemeStore()
        self.client = GitHubClient(self.store)

        self.owner = ""
        self.repo = ""
        self.branch = "main"
        self.load_token = 0
        self.module_status = {"meta": None, "tree": None,
                              "readme": None, "releases": None}
        self.releases = []
        self._tag_list = []

        self._setup_scaling()
        self._build_ui()
        self._refresh_schemes()
        self._refresh_mirrors()

    # ---------- DPI ----------
    def _setup_scaling(self):
        try:
            dpi = self.root.winfo_fpixels("1i")
        except Exception:
            dpi = 96
        self.dpi_scale = max(1.0, dpi / 96.0)
        self.root.tk.call("tk", "scaling", dpi / 72.0)
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except Exception:
            pass
        default_font = tkfont.nametofont("TkDefaultFont")
        line_h = default_font.metrics("linespace")
        style.configure("Treeview", rowheight=int(line_h * 1.5))
        style.configure("Treeview.Heading", rowheight=int(line_h * 1.9))
        style.configure("TNotebook.Tab", padding=[self._px(8), self._px(4)])

    def _px(self, n):
        return int(n * self.dpi_scale)

    # ---------- UI ----------
    def _build_ui(self):
        top = ttk.Frame(self.root, padding=self._px(4))
        top.pack(fill=tk.X)

        ttk.Label(top, text="仓库:").pack(side=tk.LEFT)
        self.repo_entry = ttk.Entry(top, width=30)
        self.repo_entry.pack(side=tk.LEFT, padx=self._px(3))
        self.repo_entry.bind("<Return>", lambda e: self.load_repository())
        ttk.Button(top, text="加载", command=self.load_repository) \
            .pack(side=tk.LEFT)
        ttk.Button(top, text="测试", command=self._load_test_repo) \
            .pack(side=tk.LEFT, padx=self._px(4))

        ttk.Label(top, text="分支:").pack(side=tk.LEFT,
                                          padx=(self._px(10), self._px(2)))
        self.branch_entry = ttk.Entry(top, width=12)
        self.branch_entry.insert(0, "main")
        self.branch_entry.pack(side=tk.LEFT)
        ttk.Button(top, text="刷新", command=self.reload_file_tree) \
            .pack(side=tk.LEFT, padx=self._px(2))

        # 镜像面板
        mirror_frame = ttk.LabelFrame(self.root, text="镜像方案",
                                      padding=self._px(3))
        mirror_frame.pack(fill=tk.X, padx=self._px(4), pady=(0, self._px(3)))

        scheme_row = ttk.Frame(mirror_frame)
        scheme_row.pack(fill=tk.X, pady=(0, self._px(2)))
        ttk.Label(scheme_row, text="方案:").pack(side=tk.LEFT)
        self.scheme_combo = ttk.Combobox(scheme_row, width=34,
                                         state="readonly")
        self.scheme_combo.pack(side=tk.LEFT, padx=self._px(2))
        self.scheme_combo.bind("<<ComboboxSelected>>", self._on_scheme_change)
        ttk.Button(scheme_row, text="导入 JSON",
                   command=self._import_json).pack(side=tk.LEFT,
                                                   padx=self._px(2))
        ttk.Button(scheme_row, text="导出当前",
                   command=self._export_json).pack(side=tk.LEFT,
                                                   padx=self._px(2))
        ttk.Button(scheme_row, text="删除当前",
                   command=self._delete_scheme).pack(side=tk.LEFT,
                                                     padx=self._px(2))
        ttk.Button(scheme_row, text="重载",
                   command=self._reload_store).pack(side=tk.LEFT,
                                                    padx=self._px(2))

        ops = ttk.Frame(mirror_frame)
        ops.pack(fill=tk.X, pady=(0, self._px(2)))
        ttk.Button(ops, text="全选",
                   command=lambda: self._set_all(True)).pack(side=tk.LEFT)
        ttk.Button(ops, text="全不选",
                   command=lambda: self._set_all(False)).pack(side=tk.LEFT,
                                                              padx=self._px(2))
        ttk.Button(ops, text="测速所选",
                   command=self._test_selected).pack(side=tk.LEFT,
                                                     padx=self._px(2))
        ttk.Button(ops, text="测速全部",
                   command=self._test_all).pack(side=tk.LEFT,
                                                padx=self._px(2))
        ttk.Button(ops, text="上移",
                   command=lambda: self._move_mirror(-1)).pack(side=tk.LEFT,
                                                               padx=self._px(2))
        ttk.Button(ops, text="下移",
                   command=lambda: self._move_mirror(1)).pack(side=tk.LEFT,
                                                              padx=self._px(2))
        self.auto_sort_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(ops, text="测速后自动排序",
                        variable=self.auto_sort_var).pack(side=tk.LEFT,
                                                          padx=self._px(6))
        self.mirror_hint = tk.StringVar(value="未检测")
        ttk.Label(ops, textvariable=self.mirror_hint, foreground="gray") \
            .pack(side=tk.RIGHT)

        table_wrap = ttk.Frame(mirror_frame)
        table_wrap.pack(fill=tk.X)
        cols = ("enabled", "name", "base", "test", "note")
        self.mirror_tree = ttk.Treeview(table_wrap, columns=cols,
                                        show="headings", height=7,
                                        selectmode="browse")
        for c, t, w in (("enabled", "启用", 44), ("name", "名称", 150),
                        ("base", "基础地址", 260), ("test", "测速", 90),
                        ("note", "说明", 130)):
            self.mirror_tree.heading(c, text=t)
            self.mirror_tree.column(c, width=self._px(w),
                                    minwidth=self._px(w),
                                    stretch=(c in ("base", "note")))
        self.mirror_tree.pack(fill=tk.X, side=tk.LEFT)
        mscroll = ttk.Scrollbar(table_wrap, orient=tk.VERTICAL,
                                command=self.mirror_tree.yview)
        mscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.mirror_tree.configure(yscrollcommand=mscroll.set)
        self.mirror_tree.bind("<Button-1>", self._on_mirror_click)

        # 主分栏
        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=self._px(4),
                   pady=self._px(2))

        left = ttk.Frame(paned)
        paned.add(left, weight=1)

        info_frame = ttk.LabelFrame(left, text="仓库信息", padding=self._px(3))
        info_frame.pack(fill=tk.X, pady=(0, self._px(3)))
        self.info_text = tk.Text(info_frame, height=6, wrap=tk.WORD,
                                 font=("Consolas", 9))
        self.info_text.pack(fill=tk.X)
        self.info_text.config(state=tk.DISABLED)

        self.module_status_var = tk.StringVar(
            value="模块: meta:… | tree:… | readme:… | releases:…")
        ttk.Label(info_frame, textvariable=self.module_status_var,
                  font=("Consolas", 8), foreground="gray") \
            .pack(anchor=tk.W, pady=(self._px(1), 0))

        tree_frame = ttk.LabelFrame(left, text="文件树", padding=self._px(3))
        tree_frame.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(tree_frame, columns=("type",),
                                 show="tree headings")
        self.tree.heading("#0", text="路径")
        self.tree.heading("type", text="类型")
        self.tree.column("#0", width=self._px(210), minwidth=self._px(100))
        self.tree.column("type", width=self._px(52), minwidth=self._px(40),
                         stretch=False)
        self.tree.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)
        tscroll = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL,
                                command=self.tree.yview)
        tscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=tscroll.set)
        self.tree.bind("<<TreeviewSelect>>", self.on_file_select)

        right = ttk.Frame(paned)
        paned.add(right, weight=3)
        self.notebook = ttk.Notebook(right)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self.file_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.file_tab, text="文件内容")
        self.file_text = scrolledtext.ScrolledText(
            self.file_tab, wrap=tk.NONE, font=("Consolas", 10))
        self.file_text.pack(fill=tk.BOTH, expand=True)

        self.readme_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.readme_tab, text="README")
        self.readme_text = scrolledtext.ScrolledText(
            self.readme_tab, wrap=tk.WORD, font=("Segoe UI", 10))
        self.readme_text.pack(fill=tk.BOTH, expand=True)

        self._build_releases_tab()
        self._build_archive_tab()

        bottom = ttk.Frame(self.root, padding=self._px(4))
        bottom.pack(fill=tk.X)
        ttk.Button(bottom, text="在浏览器打开文件",
                   command=self.open_file_in_browser).pack(side=tk.LEFT)
        self.status_var = tk.StringVar(
            value="就绪 | 内置方案仅 jsDelivr 与直连；其他代理请导入 JSON")
        ttk.Label(bottom, textvariable=self.status_var, foreground="gray") \
            .pack(side=tk.RIGHT)

    def _build_releases_tab(self):
        self.releases_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.releases_tab, text="Releases")

        rel_list = ttk.Frame(self.releases_tab)
        rel_list.pack(fill=tk.BOTH, expand=True, padx=self._px(2),
                      pady=(self._px(2), self._px(1)))
        self.releases_tree = ttk.Treeview(
            rel_list, columns=("tag", "name", "date", "assets"),
            show="headings", height=6)
        for c, t, w in (("tag", "标签", 110), ("name", "名称", 260),
                        ("date", "日期", 90), ("assets", "资产", 48)):
            self.releases_tree.heading(c, text=t)
            self.releases_tree.column(c, width=self._px(w),
                                      minwidth=self._px(w),
                                      stretch=(c == "name"))
        self.releases_tree.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)
        rscroll = ttk.Scrollbar(rel_list, orient=tk.VERTICAL,
                                command=self.releases_tree.yview)
        rscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.releases_tree.configure(yscrollcommand=rscroll.set)
        self.releases_tree.bind("<<TreeviewSelect>>", self._on_release_select)

        asset_frame = ttk.LabelFrame(self.releases_tab, text="Release 资产",
                                     padding=self._px(2))
        asset_frame.pack(fill=tk.BOTH, expand=True, padx=self._px(2),
                         pady=(self._px(1), self._px(2)))
        self.assets_tree = ttk.Treeview(asset_frame,
                                        columns=("name", "size"),
                                        show="headings", height=5)
        self.assets_tree.heading("name", text="文件名")
        self.assets_tree.heading("size", text="大小")
        self.assets_tree.column("name", width=self._px(360),
                                minwidth=self._px(160))
        self.assets_tree.column("size", width=self._px(90),
                                minwidth=self._px(70), stretch=False)
        self.assets_tree.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)
        ascroll = ttk.Scrollbar(asset_frame, orient=tk.VERTICAL,
                                command=self.assets_tree.yview)
        ascroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.assets_tree.configure(yscrollcommand=ascroll.set)

        btns = ttk.Frame(asset_frame)
        btns.pack(fill=tk.X, pady=(self._px(2), 0))
        ttk.Button(btns, text="下载选中资产",
                   command=self._download_selected_asset) \
            .pack(side=tk.LEFT, padx=self._px(2))
        ttk.Button(btns, text="复制链接",
                   command=self._copy_asset_link) \
            .pack(side=tk.LEFT, padx=self._px(2))

    def _build_archive_tab(self):
        self.archive_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.archive_tab, text="归档下载")

        latest = ttk.LabelFrame(self.archive_tab, text="分支最新代码 ZIP",
                                padding=self._px(5))
        latest.pack(fill=tk.X, padx=self._px(3),
                    pady=(self._px(3), self._px(2)))
        row1 = ttk.Frame(latest)
        row1.pack(fill=tk.X, pady=(0, self._px(3)))
        ttk.Label(row1, text="分支:").pack(side=tk.LEFT)
        self.archive_branch_entry = ttk.Entry(row1, width=16)
        self.archive_branch_entry.insert(0, "main")
        self.archive_branch_entry.pack(side=tk.LEFT, padx=self._px(3))
        ttk.Button(row1, text="下载最新代码 ZIP",
                   command=self._download_latest_zip) \
            .pack(side=tk.LEFT, padx=self._px(6))
        ttk.Label(row1, text="URL 由 formatArchive 的 {ref} 决定",
                  foreground="gray",
                  font=("TkDefaultFont", 8)).pack(side=tk.LEFT,
                                                  padx=self._px(6))

        tag_frame = ttk.LabelFrame(self.archive_tab, text="指定 Tag 归档 ZIP",
                                   padding=self._px(5))
        tag_frame.pack(fill=tk.BOTH, expand=True, padx=self._px(3),
                       pady=(self._px(2), self._px(3)))
        row2 = ttk.Frame(tag_frame)
        row2.pack(fill=tk.X, pady=(0, self._px(3)))
        ttk.Label(row2, text="选择 Tag:").pack(side=tk.LEFT)
        self.tag_combo = ttk.Combobox(row2, width=26, state="readonly")
        self.tag_combo.pack(side=tk.LEFT, padx=self._px(3))
        ttk.Button(row2, text="刷新",
                   command=self._refresh_tags).pack(side=tk.LEFT,
                                                    padx=self._px(2))
        ttk.Button(row2, text="下载选中 Tag ZIP",
                   command=self._download_tag_zip) \
            .pack(side=tk.LEFT, padx=self._px(2))

        self.tag_text = scrolledtext.ScrolledText(
            tag_frame, height=5, wrap=tk.NONE, font=("Consolas", 9))
        self.tag_text.pack(fill=tk.BOTH, expand=True,
                           pady=(self._px(3), 0))
        self.tag_text.config(state=tk.DISABLED)

    # ---------- 通用 ----------
    def set_status(self, msg):
        self.root.after(0, lambda: self.status_var.set(msg))

    def _mark_module(self, name, success):
        self.module_status[name] = success
        self.root.after(0, self._update_module_status_label)

    def _update_module_status_label(self):
        parts = []
        for k in ("meta", "tree", "readme", "releases"):
            v = self.module_status.get(k)
            parts.append(f"{k}:" + ("✓" if v is True else "✗" if v is False else "…"))
        self.module_status_var.set("模块: " + " | ".join(parts))

    # ---------- 方案/镜像 ----------
    def _refresh_schemes(self):
        names = [s["name"] + ("（内置）" if s.get("builtin") else "")
                 for s in self.store.schemes]
        self.scheme_combo["values"] = names
        idx = next((i for i, s in enumerate(self.store.schemes)
                    if s["id"] == self.store.active_id), 0)
        self.scheme_combo.current(idx)

    def _on_scheme_change(self, event=None):
        idx = self.scheme_combo.current()
        if 0 <= idx < len(self.store.schemes):
            self.store.set_active(self.store.schemes[idx]["id"])
            self._refresh_mirrors()

    def _refresh_mirrors(self):
        self.mirror_tree.delete(*self.mirror_tree.get_children())
        scheme = self.store.active()
        mirrors = sorted(scheme["mirrors"],
                         key=lambda m: m.get("priority", 0))
        for m in mirrors:
            enabled = "☑" if m.get("enabled", True) else "☐"
            if m.get("lastTestOk"):
                test = f"✓ {m.get('lastTestMs', -1)} ms"
            else:
                test = "✗" if m.get("lastTestNote") else "-"
            self.mirror_tree.insert(
                "", tk.END,
                values=(enabled, m["name"], m["base"], test,
                        m.get("lastTestNote", "")),
                tags=(m["id"],))

    def _on_mirror_click(self, event):
        if self.mirror_tree.identify("region", event.x, event.y) != "cell":
            return
        if self.mirror_tree.identify_column(event.x) != "#1":
            return
        row = self.mirror_tree.identify_row(event.y)
        if not row:
            return
        tags = self.mirror_tree.item(row, "tags")
        if tags:
            self._toggle_mirror(tags[0])

    def _toggle_mirror(self, mid):
        for m in self.store.active()["mirrors"]:
            if m["id"] == mid:
                m["enabled"] = not m.get("enabled", True)
                break
        self.store.save()
        self._refresh_mirrors()

    def _set_all(self, value):
        for m in self.store.active()["mirrors"]:
            m["enabled"] = value
        self.store.save()
        self._refresh_mirrors()

    def _move_mirror(self, delta):
        sel = self.mirror_tree.selection()
        if not sel:
            return
        mid = self.mirror_tree.item(sel[0], "tags")[0]
        scheme = self.store.active()
        mirrors = sorted(scheme["mirrors"],
                         key=lambda m: m.get("priority", 0))
        idx = next((i for i, m in enumerate(mirrors)
                    if m["id"] == mid), -1)
        if idx < 0:
            return
        target = idx + delta
        if target < 0 or target >= len(mirrors):
            return
        mirrors[idx], mirrors[target] = mirrors[target], mirrors[idx]
        for i, m in enumerate(mirrors):
            m["priority"] = i
        self.store.save()
        self._refresh_mirrors()
        for row in self.mirror_tree.get_children():
            if self.mirror_tree.item(row, "tags")[0] == mid:
                self.mirror_tree.selection_set(row)
                break

    def _test_selected(self):
        sel = self.mirror_tree.selection()
        if not sel:
            return
        tags = self.mirror_tree.item(sel[0], "tags")
        if tags:
            self._start_tests([tags[0]])

    def _test_all(self):
        ids = [m["id"] for m in self.store.active()["mirrors"]
               if m.get("enabled", True)]
        self._start_tests(ids)

    def _start_tests(self, ids):
        scheme = self.store.active()
        mirrors = [m for m in scheme["mirrors"] if m["id"] in ids]
        if not mirrors:
            return
        self.set_status(f"测速 {len(mirrors)} 个镜像...")
        self.mirror_hint.set("检测中…")

        def worker():
            ok_count = 0
            with ThreadPoolExecutor(max_workers=min(6, len(mirrors))) as ex:
                futures = {ex.submit(self.client.test_mirror, m): m
                           for m in mirrors}
                for fut in as_completed(futures):
                    m = futures[fut]
                    try:
                        ok, ms, note = fut.result()
                    except Exception as e:
                        ok, ms, note = False, -1, type(e).__name__
                    m["lastTestMs"] = ms
                    m["lastTestOk"] = ok
                    m["lastTestNote"] = note
                    if ok:
                        ok_count += 1
                    self.root.after(0, self._refresh_mirrors)
            self.store.save()
            if self.auto_sort_var.get():
                self.root.after(0, self._sort_mirrors)
            self.root.after(0, lambda: self.mirror_hint.set(
                f"完成: {ok_count}/{len(mirrors)} 可用"))
            self.set_status(f"测速完成: {ok_count}/{len(mirrors)} 可用")

        threading.Thread(target=worker, daemon=True).start()

    def _sort_mirrors(self):
        scheme = self.store.active()
        scheme["mirrors"].sort(
            key=lambda m: (not m.get("lastTestOk"),
                           m.get("lastTestMs", 10 ** 9)))
        for i, m in enumerate(scheme["mirrors"]):
            m["priority"] = i
        self.store.save()
        self._refresh_mirrors()

    def _import_json(self):
        path = filedialog.askopenfilename(
            filetypes=[("JSON", "*.json"), ("All", "*.*")])
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8")
            self.store.import_text(text)
        except Exception as e:
            messagebox.showerror("导入失败", str(e))
            return
        self._refresh_schemes()
        self._refresh_mirrors()
        self.set_status("已导入镜像方案")

    def _export_json(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json", initialfile="scheme.json",
            filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            self.store.export_active(path)
            self.set_status("已导出当前方案")
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    def _delete_scheme(self):
        s = self.store.active()
        if s.get("builtin"):
            messagebox.showinfo("内置方案", "内置方案不可删除。")
            return
        if messagebox.askyesno("删除方案", f"确定删除方案「{s['name']}」？"):
            self.store.remove_scheme(s["id"])
            self._refresh_schemes()
            self._refresh_mirrors()

    def _reload_store(self):
        self.store.load()
        self._refresh_schemes()
        self._refresh_mirrors()
        self.set_status("已从磁盘重载方案")

    # ---------- 仓库加载 ----------
    def load_repository(self):
        raw_input = self.repo_entry.get().strip()
        if "/" not in raw_input:
            messagebox.showwarning("格式错误",
                                   "请输入 owner/repo，例如：octocat/Hello-World")
            return
        owner, repo = raw_input.split("/", 1)
        repo = repo.split("@", 1)[0].replace(".git", "")

        same_repo = (owner == self.owner and repo == self.repo
                     and self.owner != "")
        if same_repo:
            failed = [k for k, v in self.module_status.items() if v is False]
            if failed:
                self._retry_failed_modules(owner, repo, failed)
                return

        self.owner, self.repo = owner, repo
        self.branch = self.branch_entry.get().strip() or "main"
        self.module_status = {"meta": None, "tree": None,
                              "readme": None, "releases": None}
        self.load_token += 1
        token = self.load_token

        self.tree.delete(*self.tree.get_children())
        self.releases_tree.delete(*self.releases_tree.get_children())
        self.assets_tree.delete(*self.assets_tree.get_children())
        self.readme_text.delete("1.0", tk.END)
        self.file_text.delete("1.0", tk.END)
        self._set_info_text(f"正在加载 {owner}/{repo} ...")
        self.set_status(f"并行加载 {owner}/{repo} ...")
        self._update_module_status_label()

        self.archive_branch_entry.delete(0, tk.END)
        self.archive_branch_entry.insert(0, self.branch)

        threading.Thread(target=self._task_meta,
                         args=(owner, repo, token, False),
                         daemon=True).start()
        threading.Thread(target=self._task_tree,
                         args=(owner, repo, self.branch, token),
                         daemon=True).start()
        threading.Thread(target=self._task_readme,
                         args=(owner, repo, self.branch, token),
                         daemon=True).start()
        threading.Thread(target=self._task_releases,
                         args=(owner, repo, token),
                         daemon=True).start()

    def _retry_failed_modules(self, owner, repo, failed):
        self.load_token += 1
        token = self.load_token
        parts = []
        if "readme" in failed:
            self.module_status["readme"] = None
            threading.Thread(target=self._task_readme,
                             args=(owner, repo, self.branch, token),
                             daemon=True).start()
            parts.append("readme")
        if "releases" in failed:
            self.module_status["releases"] = None
            threading.Thread(target=self._task_releases,
                             args=(owner, repo, token),
                             daemon=True).start()
            parts.append("releases")
        if "meta" in failed:
            self.module_status["meta"] = None
            retry_tree = "tree" in failed
            if retry_tree:
                self.module_status["tree"] = None
            threading.Thread(target=self._task_meta,
                             args=(owner, repo, token, retry_tree),
                             daemon=True).start()
            parts.append("meta" + ("+tree" if retry_tree else ""))
        elif "tree" in failed:
            self.module_status["tree"] = None
            threading.Thread(target=self._task_tree,
                             args=(owner, repo, self.branch, token),
                             daemon=True).start()
            parts.append("tree")
        self.set_status(f"重试失败模块: {', '.join(parts)} ...")
        self.root.after(0, self._update_module_status_label)

    def _task_meta(self, owner, repo, token, retry_tree=False):
        if token != self.load_token:
            return
        api = f"repos/{owner}/{repo}"
        data, mirror = self.client.get_json(
            owner=owner, repo=repo, branch=self.branch, api=api)
        if token != self.load_token:
            return
        old_branch = self.branch
        if data:
            branch = data.get("default_branch") or old_branch or "main"
            self.root.after(0, lambda d=data: self._update_info_from_api(d))
            self._mark_module("meta", True)
        else:
            branch = old_branch or "main"
            self.root.after(0, self._update_info_fallback)
            self._mark_module("meta", False)
        if token != self.load_token:
            return
        self.branch = branch
        self.root.after(0, lambda b=branch: self._set_branch_entry(b))
        if branch != old_branch:
            self.root.after(0, lambda b=branch:
                            self._load_file_tree_with_branch(
                                b, increment_token=False))
            self.root.after(0, lambda b=branch: self._reload_readme(b))
        elif retry_tree:
            self.root.after(0, lambda b=branch:
                            self._load_file_tree_with_branch(
                                b, increment_token=False))

    def _set_branch_entry(self, b):
        self.branch_entry.delete(0, tk.END)
        self.branch_entry.insert(0, b)
        self.archive_branch_entry.delete(0, tk.END)
        self.archive_branch_entry.insert(0, b)

    def _reload_readme(self, branch):
        self.module_status["readme"] = None
        token = self.load_token
        threading.Thread(target=self._task_readme,
                         args=(self.owner, self.repo, branch, token),
                         daemon=True).start()

    def _update_info_from_api(self, data):
        info = f"仓库: {data.get('full_name', 'N/A')}\n"
        info += f"描述: {data.get('description') or '无'}\n"
        info += (f"⭐ {data.get('stargazers_count', '?')}  "
                 f"🍴 {data.get('forks_count', '?')}  "
                 f"👀 {data.get('watchers_count', '?')}\n")
        info += f"语言: {data.get('language', 'N/A')}\n"
        info += f"默认分支: {data.get('default_branch', 'main')}\n"
        info += f"更新: {str(data.get('updated_at', ''))[:10]}"
        self._set_info_text(info)

    def _update_info_fallback(self):
        info = f"仓库: {self.owner}/{self.repo}\n"
        info += f"分支: {self.branch}\n\n"
        info += ("[元数据获取失败]\n"
                 "公共 gh 代理普遍不转发 api.github.com。\n"
                 "可导入支持 API 的代理，或手动修改分支后刷新文件树。\n"
                 "再次点击「加载」将只重试失败模块。")
        self._set_info_text(info)

    def _set_info_text(self, text):
        self.info_text.config(state=tk.NORMAL)
        self.info_text.delete("1.0", tk.END)
        self.info_text.insert("1.0", text)
        self.info_text.config(state=tk.DISABLED)

    def _task_tree(self, owner, repo, branch, token):
        if token != self.load_token:
            return
        self.set_status(f"加载文件树 ({branch}) ...")
        api = f"repos/{owner}/{repo}/git/trees/{branch}?recursive=1"
        data, mirror = self.client.get_json(
            owner=owner, repo=repo, branch=branch, api=api)
        if token != self.load_token:
            return
        if data and "tree" in data:
            files = [it["path"] + ("/" if it["type"] == "tree" else "")
                     for it in data["tree"]]
            self._populate_tree(files, mirror["name"] if mirror else "API")
            self._mark_module("tree", True)
        else:
            self._mark_module("tree", False)
            self.set_status("文件树加载失败（所选镜像均不可用）")

    def reload_file_tree(self):
        branch = self.branch_entry.get().strip() or self.branch
        self.branch = branch
        if self.owner and self.repo:
            self.module_status["tree"] = None
            self._load_file_tree_with_branch(branch, increment_token=True)

    def _load_file_tree_with_branch(self, branch, increment_token=False):
        if increment_token:
            self.load_token += 1
        token = self.load_token
        threading.Thread(target=self._task_tree,
                         args=(self.owner, self.repo, branch, token),
                         daemon=True).start()

    def _populate_tree(self, files, source):
        def populate():
            self.tree.delete(*self.tree.get_children())
            for path in sorted(files,
                               key=lambda p: (not p.endswith("/"), p)):
                ftype = "目录" if path.endswith("/") else "文件"
                depth = path.rstrip("/").count("/")
                display = "  " * depth + os.path.basename(path.rstrip("/"))
                self.tree.insert("", tk.END, text=display,
                                 values=(ftype,),
                                 tags=(path.rstrip("/"),))
            self.set_status(f"文件树已加载 ({len(files)} 项) | 源: {source}")
        self.root.after(0, populate)

    def _task_readme(self, owner, repo, branch, token):
        if token != self.load_token:
            return
        for name in README_NAMES:
            text, mirror = self.client.get_text(
                owner=owner, repo=repo, branch=branch, path=name)
            if token != self.load_token:
                return
            if text is not None and not text.startswith("[无法获取"):
                self.root.after(0, lambda t=text, n=name:
                                self._set_readme(t, n))
                self._mark_module("readme", True)
                return
        self._mark_module("readme", False)
        self.root.after(0, lambda: self._set_readme("[未找到 README]", ""))

    def _set_readme(self, content, name):
        self.readme_text.delete("1.0", tk.END)
        self.readme_text.insert("1.0", content)
        if name:
            self.set_status(f"README: {name}")

    def _task_releases(self, owner, repo, token):
        if token != self.load_token:
            return
        self.set_status("加载 Releases ...")
        api = f"repos/{owner}/{repo}/releases?per_page=30"
        data, mirror = self.client.get_json(
            owner=owner, repo=repo, branch=self.branch, api=api)
        if token != self.load_token:
            return
        if not data:
            self._mark_module("releases", False)
            self.set_status("Releases 加载失败（API 不可达）")
            return
        self.releases = data
        self._mark_module("releases", True)

        def populate():
            self.releases_tree.delete(*self.releases_tree.get_children())
            self.assets_tree.delete(*self.assets_tree.get_children())
            for rel in data:
                tag = rel.get("tag_name", "")
                name = rel.get("name") or tag
                date = (rel.get("published_at") or "")[:10]
                count = len(rel.get("assets", []))
                self.releases_tree.insert(
                    "", tk.END, values=(tag, name, date, count),
                    tags=(json.dumps(rel, ensure_ascii=False),))
            self.set_status(f"Releases 已加载 ({len(data)} 个)")
        self.root.after(0, populate)

    def _on_release_select(self, event):
        sel = self.releases_tree.selection()
        if not sel:
            return
        tags = self.releases_tree.item(sel[0], "tags")
        if not tags:
            return
        try:
            rel = json.loads(tags[0])
        except Exception:
            return
        assets = rel.get("assets", [])
        self.assets_tree.delete(*self.assets_tree.get_children())
        for a in assets:
            self.assets_tree.insert(
                "", tk.END,
                values=(a.get("name", ""), format_size(a.get("size", 0))),
                tags=(json.dumps(a, ensure_ascii=False),))

    # ---------- 文件内容 ----------
    def on_file_select(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        item = sel[0]
        tags = self.tree.item(item, "tags")
        if not tags:
            return
        path = tags[0]
        if self.tree.item(item, "values")[0] == "目录":
            return
        self.set_status(f"加载 {path} ...")

        def task():
            text, mirror = self.client.get_text(
                owner=self.owner, repo=self.repo,
                branch=self.branch, path=path)
            if text is None:
                content = (f"[无法获取]\n\n{path}\n\n"
                           "请调整镜像勾选后重试。")
                source = "none"
            else:
                content = text
                source = mirror["name"] if mirror else "?"
            ext = os.path.splitext(path)[1].lower()
            if ext in BINARY_EXTS:
                content = f"[资源文件: {path}]\n\n{self._best_file_url(path)}"

            def update():
                self.file_text.delete("1.0", tk.END)
                self.file_text.insert("1.0", content)
                self.notebook.select(self.file_tab)
                self.set_status(f"已加载 {path} | 源: {source}")
            self.root.after(0, update)
        threading.Thread(target=task, daemon=True).start()

    def _best_file_url(self, path):
        cands = self.client.build_candidates(
            "file", owner=self.owner, repo=self.repo,
            branch=self.branch, path=path)
        if cands:
            return cands[0][1]
        return (f"https://raw.githubusercontent.com/"
                f"{self.owner}/{self.repo}/{self.branch}/{encode_path(path)}")

    # ---------- 下载 ----------
    def _start_download(self, filename, candidates, save_path):
        if not candidates:
            messagebox.showwarning("无镜像", "当前方案没有可用的下载镜像")
            return
        dlg = DownloadDialog(self.root, filename, save_path)

        def worker():
            last_error = ""
            for mirror_name, url in candidates:
                if dlg.cancelled:
                    try:
                        os.remove(save_path)
                    except Exception:
                        pass
                    return
                self.root.after(0, lambda m=mirror_name, u=url:
                                dlg.set_current(m, u))
                r = None
                try:
                    r = requests.get(url, stream=True, timeout=90,
                                     headers={"User-Agent": "Mozilla/5.0"})
                    if r.status_code != 200:
                        last_error = f"HTTP {r.status_code}"
                        r.close()
                        continue
                    total = int(r.headers.get("content-length", 0) or 0)
                    downloaded = 0
                    last_update = 0.0
                    with open(save_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=16384):
                            if dlg.cancelled:
                                try:
                                    os.remove(save_path)
                                except Exception:
                                    pass
                                return
                            if chunk:
                                f.write(chunk)
                                downloaded += len(chunk)
                                now = time.time()
                                if now - last_update > 0.2:
                                    last_update = now
                                    self.root.after(
                                        0, lambda d=downloaded, t=total:
                                        dlg.update_progress(d, t))
                    r.close()
                    self.root.after(0, lambda m=mirror_name:
                                    dlg.finish(True, m))
                    self.root.after(0, lambda m=mirror_name:
                                    self.set_status(
                                        f"已下载 {filename} | 源: {m}"))
                    return
                except Exception as e:
                    last_error = type(e).__name__
                    if r is not None:
                        try:
                            r.close()
                        except Exception:
                            pass
                    continue
            self.root.after(0, lambda:
                            dlg.finish(False, f"所有镜像失败 ({last_error})"))
            self.set_status("下载失败")
        threading.Thread(target=worker, daemon=True).start()

    def _download_latest_zip(self):
        if not self.owner or not self.repo:
            messagebox.showinfo("提示", "请先加载仓库")
            return
        branch = self.archive_branch_entry.get().strip() or self.branch
        cands = [(m["name"], u) for m, u in self.client.build_candidates(
            "archive", owner=self.owner, repo=self.repo,
            branch=branch, ref=branch)]
        if not cands:
            messagebox.showwarning("无镜像", "当前方案没有归档下载镜像")
            return
        save_path = filedialog.asksaveasfilename(
            defaultextension=".zip",
            initialfile=f"{self.repo}-{branch}.zip",
            filetypes=[("ZIP", "*.zip"), ("All", "*.*")])
        if save_path:
            self._start_download(f"{self.repo}-{branch}.zip",
                                 cands, save_path)

    def _download_tag_zip(self):
        if not self.owner or not self.repo:
            messagebox.showinfo("提示", "请先加载仓库")
            return
        tag = self.tag_combo.get().strip()
        if not tag:
            messagebox.showinfo("提示", "请先刷新并选择一个 Tag")
            return
        cands = [(m["name"], u) for m, u in self.client.build_candidates(
            "archive", owner=self.owner, repo=self.repo,
            branch=self.branch, ref=tag)]
        if not cands:
            messagebox.showwarning("无镜像", "当前方案没有归档下载镜像")
            return
        save_path = filedialog.asksaveasfilename(
            defaultextension=".zip",
            initialfile=f"{self.repo}-{tag}.zip",
            filetypes=[("ZIP", "*.zip"), ("All", "*.*")])
        if save_path:
            self._start_download(f"{self.repo}-{tag}.zip",
                                 cands, save_path)

    def _download_selected_asset(self):
        sel = self.assets_tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先在资产列表中选择一个文件")
            return
        tags = self.assets_tree.item(sel[0], "tags")
        if not tags:
            return
        try:
            asset = json.loads(tags[0])
        except Exception:
            return
        name = asset.get("name", "download")
        url = asset.get("browser_download_url", "")
        if not url:
            messagebox.showerror("错误", "该资产没有下载链接")
            return
        cands = [(m["name"], u) for m, u in self.client.build_candidates(
            "asset", owner=self.owner, repo=self.repo,
            branch=self.branch, url=url)]
        if not cands:
            messagebox.showwarning("无镜像", "当前方案没有资产下载镜像")
            return
        save_path = filedialog.asksaveasfilename(
            defaultextension="", initialfile=name,
            filetypes=[("All", "*.*")])
        if save_path:
            self._start_download(name, cands, save_path)

    def _copy_asset_link(self):
        sel = self.assets_tree.selection()
        if not sel:
            return
        tags = self.assets_tree.item(sel[0], "tags")
        if not tags:
            return
        try:
            asset = json.loads(tags[0])
        except Exception:
            return
        url = asset.get("browser_download_url", "")
        if url:
            self.root.clipboard_clear()
            self.root.clipboard_append(url)
            self.set_status("下载链接已复制")

    # ---------- Tag 列表 ----------
    def _refresh_tags(self):
        if not self.owner or not self.repo:
            return
        self.set_status("加载 Tag 列表 ...")

        def task():
            tags = [rel.get("tag_name", "") for rel in self.releases
                    if rel.get("tag_name")]
            if not tags:
                api = (f"repos/{self.owner}/{self.repo}"
                       f"/tags?per_page=100")
                data, mirror = self.client.get_json(
                    owner=self.owner, repo=self.repo,
                    branch=self.branch, api=api)
                if data:
                    tags = [t.get("name", "") for t in data
                            if t.get("name")]

            def update():
                self._tag_list = tags
                self.tag_combo["values"] = tags
                self.tag_text.config(state=tk.NORMAL)
                self.tag_text.delete("1.0", tk.END)
                if tags:
                    self.tag_combo.current(0)
                    self.tag_text.insert("1.0", "\n".join(tags))
                else:
                    self.tag_text.insert(
                        "1.0", "[未能获取 Tag 列表，API 不可达]")
                self.tag_text.config(state=tk.DISABLED)
                self.set_status(f"Tag 列表: {len(tags)} 个"
                                if tags else "Tag 列表加载失败")
            self.root.after(0, update)
        threading.Thread(target=task, daemon=True).start()

    # ---------- 浏览器 ----------
    def open_file_in_browser(self):
        sel = self.tree.selection()
        if not sel:
            return
        tags = self.tree.item(sel[0], "tags")
        if not tags or self.tree.item(sel[0], "values")[0] == "目录":
            return
        webbrowser.open(self._best_file_url(tags[0]))

    def _load_test_repo(self):
        self.repo_entry.delete(0, tk.END)
        self.repo_entry.insert(0, f"{TEST_OWNER}/{TEST_REPO}")
        self.load_repository()


if __name__ == "__main__":
    root = tk.Tk()
    app = App(root)
    root.geometry(f"{int(1080 * app.dpi_scale)}x"
                  f"{int(760 * app.dpi_scale)}")
    root.mainloop()