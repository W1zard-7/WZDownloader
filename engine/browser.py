"""Browser detection and export of the bundled extension, userscript and guide."""
import html
import json
import os
import re
import shutil
import subprocess

from .config import BASE_DIR, DATA_DIR, EXT_DIR


def export_extension_files():
    """将内置的浏览器插件文件释放到固定的 %APPDATA%\\WZDownloader\\browser-extension 目录"""
    src = os.path.join(BASE_DIR, "extension")
    if not os.path.isdir(src):
        return EXT_DIR
    os.makedirs(EXT_DIR, exist_ok=True)
    # 清理不再使用的旧字体目录
    old_fonts = os.path.join(EXT_DIR, "fonts")
    if os.path.isdir(old_fonts):
        shutil.rmtree(old_fonts, ignore_errors=True)
    for root, _, files in os.walk(src):
        rel = os.path.relpath(root, src)
        dst_dir = EXT_DIR if rel == "." else os.path.join(EXT_DIR, rel)
        os.makedirs(dst_dir, exist_ok=True)
        for f in files:
            shutil.copy2(os.path.join(root, f), os.path.join(dst_dir, f))
    return EXT_DIR


def find_browser_exe():
    """优先读取 Windows 系统默认浏览器，若非 Chromium 或未找到则回退本机 Edge / Chrome"""
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice",
            ) as k:
                prog_id, _ = winreg.QueryValueEx(k, "ProgId")
            if prog_id:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{prog_id}\shell\open\command") as ck:
                    raw_cmd, _ = winreg.QueryValueEx(ck, "")
                m = re.match(r'\s*"([^"]+)"', raw_cmd) or re.match(r"\s*(\S+)", raw_cmd)
                exe = m.group(1) if m else ""
                if exe and os.path.isfile(exe):
                    low = os.path.basename(exe).lower()
                    if "msedge" in low:
                        return "Edge", exe
                    if "chrome" in low:
                        return "Chrome", exe
                    if "brave" in low:
                        return "Brave", exe
                    if "vivaldi" in low:
                        return "Vivaldi", exe
                    if "360" in low:
                        return "360浏览器", exe
                    if "quark" in low:
                        return "夸克浏览器", exe
                    if "firefox" not in low:
                        return os.path.splitext(os.path.basename(exe))[0], exe
        except Exception:
            pass
    candidates = [
        ("Edge", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        ("Edge", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        ("Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        ("Chrome", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        ("Chrome", os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")),
    ]
    for name, path in candidates:
        if os.path.isfile(path):
            return name, path
    return None, None


def _browser_ext_page_url(bname):
    return "edge://extensions/" if (bname or "").lower() == "edge" else "chrome://extensions/"


M3_PALETTES = {
    "indigo": {
        "dark": {"bg": "#121318", "surf": "#1E1F26", "surfHigh": "#282A32", "primary": "#BDC2FF", "onPrimary": "#242B61", "pCont": "#3B4279", "onPCont": "#DFE0FF", "text": "#E3E1E9", "muted": "#C6C5D0", "outline": "#45464F", "ok": "#83D996"},
        "light": {"bg": "#FAF8FF", "surf": "#EEEDF4", "surfHigh": "#E8E7EF", "primary": "#525A92", "onPrimary": "#FFFFFF", "pCont": "#DFE0FF", "onPCont": "#0D154B", "text": "#1A1B21", "muted": "#45464F", "outline": "#C6C5D0", "ok": "#1E6C36"},
    },
    "blue": {
        "dark": {"bg": "#101418", "surf": "#1D2024", "surfHigh": "#272A2F", "primary": "#9ECAFF", "onPrimary": "#003258", "pCont": "#00497D", "onPCont": "#D1E4FF", "text": "#E1E2E8", "muted": "#C3C7CF", "outline": "#43474E", "ok": "#83D996"},
        "light": {"bg": "#F8F9FF", "surf": "#ECEEF4", "surfHigh": "#E6E8EE", "primary": "#1960A5", "onPrimary": "#FFFFFF", "pCont": "#D1E4FF", "onPCont": "#001D36", "text": "#191C20", "muted": "#43474E", "outline": "#C3C7CF", "ok": "#1E6C36"},
    },
    "emerald": {
        "dark": {"bg": "#0F1512", "surf": "#1B211E", "surfHigh": "#252B28", "primary": "#86D6A5", "onPrimary": "#003820", "pCont": "#005231", "onPCont": "#A2F2BF", "text": "#DFE4DF", "muted": "#BFC9C2", "outline": "#404943", "ok": "#86D6A5"},
        "light": {"bg": "#F5FBF6", "surf": "#E9EFEA", "surfHigh": "#E3EAE4", "primary": "#136B43", "onPrimary": "#FFFFFF", "pCont": "#A2F2BF", "onPCont": "#002111", "text": "#171D1A", "muted": "#404943", "outline": "#BFC9C2", "ok": "#136B43"},
    },
    "amber": {
        "dark": {"bg": "#17130E", "surf": "#231F1A", "surfHigh": "#2E2924", "primary": "#FFB958", "onPrimary": "#452B00", "pCont": "#633F00", "onPCont": "#FFDDB5", "text": "#EBE1D9", "muted": "#D3C4B4", "outline": "#4F4539", "ok": "#83D996"},
        "light": {"bg": "#FFF8F3", "surf": "#F4EDE5", "surfHigh": "#EFE7DF", "primary": "#825500", "onPrimary": "#FFFFFF", "pCont": "#FFDDB5", "onPCont": "#2A1800", "text": "#1F1B16", "muted": "#4F4539", "outline": "#D3C4B4", "ok": "#1E6C36"},
    },
    "rose": {
        "dark": {"bg": "#191114", "surf": "#261D20", "surfHigh": "#31282B", "primary": "#FFB1C5", "onPrimary": "#541D30", "pCont": "#703346", "onPCont": "#FFD9E1", "text": "#EFDFE2", "muted": "#D6C2C6", "outline": "#524347", "ok": "#83D996"},
        "light": {"bg": "#FFF8F8", "surf": "#F6EBED", "surfHigh": "#F0E5E7", "primary": "#8C4A5E", "onPrimary": "#FFFFFF", "pCont": "#FFD9E1", "onPCont": "#3A071B", "text": "#22191C", "muted": "#524347", "outline": "#D6C2C6", "ok": "#1E6C36"},
    },
}


def _render_ext_install_page(bname, ext_path, settings=None):
    ext_url = _browser_ext_page_url(bname)
    safe_bname = html.escape(bname or "浏览器")
    safe_url = html.escape(ext_url)
    safe_path = html.escape(ext_path)
    st = settings or {}
    seed = st.get("seed_color") if st.get("seed_color") in M3_PALETTES else "indigo"
    mode = "light" if st.get("theme_mode") == "light" else "dark"
    pal = M3_PALETTES[seed][mode]
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>WZ下载器 Pro · Material 3 浏览器扩展安装向导</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{background:{pal['bg']};color:{pal['text']};font-family:"Segoe UI Variable Text","Segoe UI","Microsoft YaHei UI",sans-serif;min-height:100vh;display:grid;place-items:center;padding:24px}}
  .card{{width:100%;max-width:660px;background:{pal['surf']};border:1px solid {pal['outline']};border-radius:28px;padding:30px 32px;box-shadow:0 16px 40px rgba(0,0,0,.22)}}
  .head{{display:flex;align-items:center;gap:16px;margin-bottom:20px}}
  .logo{{width:52px;height:52px;border-radius:18px;background:{pal['pCont']};color:{pal['onPCont']};display:grid;place-items:center;font-weight:700;font-size:22px;flex-shrink:0}}
  h1{{font-size:21px;font-weight:700;letter-spacing:-0.2px}}
  .sub{{color:{pal['muted']};font-size:13.5px;margin-top:4px;line-height:1.5}}
  .note{{background:{pal['pCont']};color:{pal['onPCont']};border-radius:18px;padding:12px 16px;font-size:13px;line-height:1.65;margin-bottom:18px}}
  .step{{background:{pal['surfHigh']};border-radius:20px;padding:16px 18px;margin-bottom:14px}}
  .step b{{display:block;font-size:14.5px;margin-bottom:6px}}
  .step p{{color:{pal['muted']};font-size:13px;line-height:1.65}}
  .row{{display:flex;gap:10px;align-items:center;margin-top:12px;flex-wrap:wrap}}
  code{{background:{pal['bg']};border:1px solid {pal['outline']};padding:6px 12px;border-radius:12px;font-family:Consolas,monospace;font-size:13px;color:{pal['primary']};user-select:all}}
  .btn{{height:38px;padding:0 18px;border-radius:999px;border:none;cursor:pointer;font:inherit;font-size:13px;font-weight:600;transition:border-radius .22s cubic-bezier(.2,0,0,1),transform .15s,filter .15s}}
  .btn:active{{border-radius:12px;transform:scale(.97)}}
  .btn-p{{background:{pal['primary']};color:{pal['onPrimary']}}}
  .btn-p:hover{{filter:brightness(1.06)}}
  .btn-g{{background:{pal['surf']};border:1px solid {pal['outline']};color:{pal['text']}}}
  .btn-g:hover{{border-color:{pal['primary']}}}
  .ok{{color:{pal['ok']};font-size:13px;font-weight:600}}
  kbd{{background:{pal['bg']};border:1px solid {pal['outline']};border-radius:7px;padding:2px 7px;font-size:12px}}
</style>
</head>
<body>
<div class="card">
  <div class="head">
    <div class="logo">↓</div>
    <div>
      <h1>WZ下载器 Pro · 3 秒拖入安装（{safe_bname}）</h1>
      <div class="sub">Material 3 Expressive 统一视觉 · 直接拖入文件夹即可完成安装</div>
    </div>
  </div>
  <div class="note">
    💡 <b>为什么没有直接跳进扩展页？</b> 出于浏览器安全限制，Edge / Chrome 禁止外部程序直接打开 <code>{safe_url}</code>，已自动将地址复制到剪贴板。
  </div>
  <div class="step">
    <b>第 1 步：前往 {safe_bname} 扩展管理页</b>
    <p>按下 <kbd>Ctrl+L</kbd> 聚焦地址栏 → 按 <kbd>Ctrl+V</kbd> 粘贴 → 按 <kbd>Enter</kbd> 回车即可打开扩展管理页：</p>
    <div class="row">
      <code id="ext-url">{safe_url}</code>
      <button class="btn btn-p" onclick="cp('{safe_url}','m1')">复制扩展页地址</button>
      <span class="ok" id="m1"></span>
    </div>
  </div>
  <div class="step">
    <b>第 2 步：开启「开发人员模式」并直接拖入文件夹</b>
    <p>打开扩展页的 <b>开发人员模式</b> 开关，把刚弹出的资源管理器中已高亮选中的 <code>browser-extension</code> 文件夹<b>直接拖入网页空白处</b>即可！</p>
    <div class="row">
      <button class="btn btn-g" onclick="openFolder()">重新定位插件文件夹</button>
      <button class="btn btn-g" onclick="cp({json.dumps(ext_path)},'m2')">复制插件路径</button>
      <span class="ok" id="m2"></span>
    </div>
    <p style="margin-top:10px;font-size:11.5px;word-break:break-all;opacity:.75">路径：{safe_path}</p>
  </div>
</div>
<script>
function cp(txt, id){{
  navigator.clipboard.writeText(txt).then(()=>{{
    document.getElementById(id).textContent = '✓ 已复制';
    setTimeout(()=>document.getElementById(id).textContent='', 2000);
  }}).catch(()=>{{}});
}}
function openFolder(){{
  fetch('/api/open_ext_folder', {{method:'POST'}}).catch(()=>{{}});
}}
</script>
</body>
</html>"""


def do_install_extension(mode="auto", port=17890):
    ext_path = export_extension_files()
    try:
        subprocess.run(["clip"], input=ext_path.encode("utf-16le"), check=False,
                       creationflags=0x08000000 if os.name == "nt" else 0)
    except Exception:
        pass
    bname, bexe = find_browser_exe()
    if mode == "folder":
        os.startfile(ext_path)
        return {"ok": True, "path": ext_path, "msg": "已打开插件目录并将路径复制到剪贴板"}
    if mode == "userscript":
        script_url = f"http://127.0.0.1:{port}/wzdownloader.user.js"
        if bexe:
            subprocess.Popen([bexe, script_url])
        else:
            os.startfile(script_url)
        return {"ok": True, "path": ext_path, "msg": "已在浏览器打开油猴脚本安装页！安装后可关闭开发人员模式，彻底告别弹窗！"}
    if mode == "scriptcat":
        store_url = "https://microsoftedge.microsoft.com/addons/detail/scriptcat/liilgpjgabokdklappibcjfablkpcekh"
        if bexe:
            subprocess.Popen([bexe, store_url])
        else:
            os.startfile(store_url)
        return {"ok": True, "path": ext_path, "msg": "已打开微软官方商店（脚本猫 ScriptCat）！"}
    if mode == "launch" and bexe:
        profile_dir = os.path.join(DATA_DIR, "browser-profile")
        os.makedirs(profile_dir, exist_ok=True)
        subprocess.Popen([
            bexe,
            f"--user-data-dir={profile_dir}",
            f"--load-extension={ext_path}",
            "--no-first-run",
            "https://www.bilibili.com",
        ])
        return {"ok": True, "path": ext_path, "msg": f"已启动挂载好独立插件的 {bname} 浏览器！"}
    ext_page_url = _browser_ext_page_url(bname)
    try:
        subprocess.run(["clip"], input=ext_page_url.encode("utf-16le"), check=False,
                       creationflags=0x08000000 if os.name == "nt" else 0)
    except Exception:
        pass
    guide_url = f"http://127.0.0.1:{port}/install-extension"
    if bexe:
        subprocess.Popen([bexe, guide_url])
    else:
        os.startfile(guide_url)
    subprocess.Popen(f'explorer /select,"{os.path.normpath(ext_path)}"')
    return {"ok": True, "path": ext_path, "msg": f"已打开安装向导并复制 {ext_page_url}：按 Ctrl+L → Ctrl+V 回车进扩展页，拖入高亮文件夹即可！"}
