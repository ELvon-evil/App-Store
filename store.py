#!/usr/bin/env python3

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Gtk, Adw, GLib, Gio, Gdk
import json
import subprocess
import threading
import urllib.request
import sys
import os
import hashlib
import shutil

APP_VERSION = "1.0.0"
APP_ID = "com.example.linuxstore"
APP_NAME = "متجر التطبيقات"
STORE_URL = "https://raw.githubusercontent.com/ELvon-evil/App-Store/main/app.json"
CACHE_FILE = os.path.expanduser("~/.cache/linux-store.json")
SELF_PATH = os.path.abspath(__file__)


def version_tuple(v):
    try:
        return tuple(int(x) for x in str(v).split(".") if x.isdigit())
    except Exception:
        return (0,)


def fetch_json(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": f"LinuxStore/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8"))
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return data
    except Exception as e:
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        raise e


def download_text(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": f"LinuxStore/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def sha256_of(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_install(app_data):
    info = app_data.get("install", {})
    kind = info.get("type", "")
    try:
        if kind == "apt":
            pkg = info.get("package")
            if not pkg:
                return False, "اسم الحزمة مفقود"
            cmd = ["pkexec", "apt", "install", "-y", pkg]
        elif kind == "flatpak":
            fid = info.get("id")
            remote = info.get("remote", "flathub")
            if not fid:
                return False, "معرّف Flatpak مفقود"
            cmd = ["flatpak", "install", "-y", remote, fid]
        elif kind == "snap":
            pkg = info.get("package")
            if not pkg:
                return False, "اسم حزمة Snap مفقود"
            cmd = ["pkexec", "snap", "install", pkg]
        else:
            return False, f"نوع التثبيت غير مدعوم: {kind}"

        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode == 0:
            return True, "تم التثبيت بنجاح ✓"
        return False, (proc.stderr or proc.stdout or "فشل غير معروف").strip()[:200]
    except FileNotFoundError:
        return False, f"الأداة غير مثبتة: {kind}"
    except Exception as e:
        return False, str(e)


def is_installed(app_data):
    info = app_data.get("install", {})
    kind = info.get("type", "")
    try:
        if kind == "apt":
            return subprocess.run(["dpkg", "-s", info.get("package", "")],
                                  capture_output=True).returncode == 0
        if kind == "flatpak":
            return subprocess.run(["flatpak", "info", info.get("id", "")],
                                  capture_output=True).returncode == 0
        if kind == "snap":
            return subprocess.run(["snap", "list", info.get("package", "")],
                                  capture_output=True).returncode == 0
    except Exception:
        pass
    return False


def fetch_icon(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": f"LinuxStore/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = r.read()
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
    except Exception:
        return None


def default_logo_texture():
    svg = b'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect x="6" y="18" width="52" height="40" rx="8" fill="#3584e4"/>
<path d="M20 18a12 12 0 0 1 24 0" fill="none" stroke="#ffffff" stroke-width="5" stroke-linecap="round"/>
<circle cx="24" cy="40" r="4" fill="#ffffff"/>
<circle cx="40" cy="40" r="4" fill="#ffffff"/>
</svg>'''
    return Gdk.Texture.new_from_bytes(GLib.Bytes.new(svg))


def fetch_store_logo(url):
    if not url:
        return default_logo_texture()
    tex = fetch_icon(url)
    return tex if tex else default_logo_texture()


def apply_theme():
    provider = Gtk.CssProvider()
    css = b"""
    * {
        font-family: "Cairo", "Noto Sans Arabic", "Tajawal", "Segoe UI", sans-serif;
    }
    window, .background {
        background-color: #1a1a1a;
        color: #f0f0f0;
    }
    .app-card {
        background-color: #262626;
        border-radius: 14px;
        border: 1px solid #333333;
    }
    .app-card:hover {
        background-color: #2e2e2e;
        border-color: #444444;
    }
    .app-image {
        border-radius: 14px 14px 0 0;
    }
    .app-footer {
        font-size: 11px;
        opacity: 0.5;
        padding: 12px 0 8px 0;
    }
    .splash-title {
        font-size: 20px;
        font-weight: 600;
        color: #f0f0f0;
    }
    .splash-sub {
        font-size: 12px;
        opacity: 0.5;
        color: #f0f0f0;
    }
    .install-badge {
        font-size: 11px;
        color: #2ec27e;
    }
    """
    provider.load_from_data(css)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(),
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


def check_update(data):
    upd = data.get("store_update")
    if not upd:
        return False, None
    latest = upd.get("latest_version", "0.0.0")
    if version_tuple(latest) > version_tuple(APP_VERSION):
        return True, upd
    return False, None


def self_update(info):
    try:
        new_code = download_text(info["download_url"])
        expected = info.get("sha256")
        if expected:
            actual = sha256_of(new_code)
            if actual.lower() != expected.lower():
                return False, (
                    "فشل التحقق من السلامة (SHA256)\n"
                    f"المتوقع: {expected[:16]}...\n"
                    f"الفعلي: {actual[:16]}..."
                )
        if "def " not in new_code and "import " not in new_code:
            return False, "الملف المحمّل ليس كود Python صالحاً"
        backup = SELF_PATH + ".bak"
        try:
            shutil.copy2(SELF_PATH, backup)
        except Exception:
            pass
        with open(SELF_PATH, "w", encoding="utf-8") as f:
            f.write(new_code)
        try:
            os.chmod(SELF_PATH, 0o755)
        except Exception:
            pass
        return True, f"تم التحديث إلى {info['latest_version']} ✓\nأعد تشغيل التطبيق."
    except Exception as e:
        return False, f"فشل التحديث: {e}"


def show_update_dialog(parent, info, on_accept):
    body = (
        f"الإصدار الجديد: {info.get('latest_version', '?')}\n"
        f"الإصدار الحالي: {APP_VERSION}\n\n"
        f"{info.get('changelog', '')}"
    )
    dialog = Adw.MessageDialog(
        transient_for=parent,
        heading="تحديث المتجر متاح",
        body=body,
    )
    dialog.add_response("later", "لاحقاً")
    dialog.add_response("update", "تحديث الآن")
    dialog.set_response_appearance("update", Adw.ResponseAppearance.SUGGESTED)
    if info.get("mandatory"):
        dialog.set_response_appearance("later", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.set_close_response("later")

    def on_response(dlg, response):
        if response == "update":
            on_accept(info)

    dialog.connect("response", on_response)
    dialog.present()


class DetailWindow(Adw.Window):
    def __init__(self, parent, app_data, on_installed):
        super().__init__()
        self.app_data = app_data
        self.on_installed = on_installed
        self.set_title(app_data["name"])
        self.set_default_size(680, 620)
        self.set_transient_for(parent)
        self.set_modal(True)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        toolbar.add_top_bar(header)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(620)
        clamp.set_margin_top(24)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(12)
        clamp.set_margin_end(12)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        icon = Gtk.Picture()
        icon.set_size_request(96, 96)
        icon.set_can_shrink(True)
        tex = fetch_icon(app_data.get("icon", ""))
        if tex:
            icon.set_paintable(tex)
        head.append(icon)

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title_box.set_valign(Gtk.Align.CENTER)
        title = Gtk.Label(label=app_data["name"], xalign=0)
        title.add_css_class("title-1")
        title_box.append(title)

        meta = Gtk.Label(
            label=f"v{app_data.get('version','?')}  •  {app_data.get('size','?')}  •  ⭐ {app_data.get('rating','?')}",
            xalign=0
        )
        meta.add_css_class("dim-label")
        title_box.append(meta)
        head.append(title_box)
        box.append(head)

        desc = Gtk.Label(label=app_data.get("description", ""), xalign=0, wrap=True)
        box.append(desc)

        shots = app_data.get("screenshots", [])
        if shots:
            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
            scroll.set_min_content_height(180)
            sbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            for s in shots[:5]:
                pic = Gtk.Picture()
                pic.set_size_request(280, 160)
                pic.set_content_fit(Gtk.ContentFit.COVER)
                t = fetch_icon(s)
                if t:
                    pic.set_paintable(t)
                sbox.append(pic)
            scroll.set_child(sbox)
            box.append(scroll)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        self.install_btn = Gtk.Button(label="⬇ تثبيت")
        self.install_btn.add_css_class("suggested-action")
        self.install_btn.add_css_class("pill")
        self.install_btn.connect("clicked", self._on_install)
        btn_box.append(self.install_btn)

        if is_installed(app_data):
            self.install_btn.set_label("✓ مثبت")
            self.install_btn.set_sensitive(False)

        repo_btn = Gtk.Button(label="📦 المستودع")
        repo_btn.add_css_class("pill")
        repo_btn.connect("clicked", lambda *_: subprocess.Popen(
            ["xdg-open", app_data.get("repo", "")]
        ))
        btn_box.append(repo_btn)

        box.append(btn_box)

        self.status = Gtk.Label(label="", xalign=0, wrap=True)
        self.status.add_css_class("dim-label")
        box.append(self.status)

        clamp.set_child(box)
        toolbar.set_content(clamp)
        self.set_content(toolbar)

    def _on_install(self, *_):
        self.install_btn.set_sensitive(False)
        self.install_btn.set_label("جاري التثبيت...")
        self.status.set_label("يرجى الانتظار، قد يطلب النظام كلمة المرور...")

        def worker():
            ok, msg = run_install(self.app_data)
            GLib.idle_add(self._done, ok, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _done(self, ok, msg):
        if ok:
            self.install_btn.set_label("✓ تم التثبيت")
            self.status.set_label(msg)
            if self.on_installed:
                self.on_installed()
        else:
            self.install_btn.set_label("⬇ إعادة المحاولة")
            self.install_btn.set_sensitive(True)
            self.status.set_label(f"❌ {msg}")
        return False


class StoreWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app)
        self.set_title(APP_NAME)
        self.set_default_size(1100, 720)
        self.store_data = None
        self.active_cat = "all"
        self.search_term = ""

        self.main_stack = Gtk.Stack()
        self.main_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        self._build_splash()
        self._build_content()

        self.set_content(self.main_stack)
        self.load_store()

    def _build_splash(self):
        splash = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        splash.set_valign(Gtk.Align.CENTER)
        splash.set_halign(Gtk.Align.CENTER)
        splash.set_vexpand(True)
        splash.set_hexpand(True)

        logo = Gtk.Picture()
        logo.set_size_request(96, 96)
        logo.set_can_shrink(True)
        logo.set_paintable(default_logo_texture())
        logo.set_halign(Gtk.Align.CENTER)
        splash.append(logo)

        title = Gtk.Label(label=APP_NAME)
        title.add_css_class("splash-title")
        splash.append(title)

        spinner = Gtk.Spinner()
        spinner.set_size_request(28, 28)
        spinner.start()
        spinner.set_halign(Gtk.Align.CENTER)
        splash.append(spinner)

        sub = Gtk.Label(label="جاري تحميل البيانات...")
        sub.add_css_class("splash-sub")
        splash.append(sub)

        self.main_stack.add_named(splash, "splash")

    def _build_content(self):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()

        self.logo_widget = Gtk.Picture()
        self.logo_widget.set_size_request(28, 28)
        self.logo_widget.set_can_shrink(True)
        self.logo_widget.set_paintable(default_logo_texture())
        self.logo_widget.set_valign(Gtk.Align.CENTER)
        header.pack_start(self.logo_widget)

        refresh_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        refresh_btn.set_tooltip_text("تحديث البيانات")
        refresh_btn.connect("clicked", lambda *_: self.load_store())
        header.pack_start(refresh_btn)

        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("ابحث عن تطبيق...")
        self.search.set_size_request(300, -1)
        self.search.connect("search-changed", self._on_search)
        header.set_title_widget(self.search)

        toolbar.add_top_bar(header)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)

        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        main_box.set_margin_top(12)
        main_box.set_margin_bottom(24)
        main_box.set_margin_start(20)
        main_box.set_margin_end(20)

        self.cats_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.cats_box.set_margin_bottom(16)
        self.cats_box.set_halign(Gtk.Align.START)
        main_box.append(self.cats_box)

        self.section_title = Gtk.Label(label="", xalign=0)
        self.section_title.add_css_class("title-2")
        self.section_title.set_margin_bottom(12)
        main_box.append(self.section_title)

        self.grid = Gtk.FlowBox()
        self.grid.set_valign(Gtk.Align.START)
        self.grid.set_max_children_per_line(4)
        self.grid.set_min_children_per_line(2)
        self.grid.set_selection_mode(Gtk.SelectionMode.NONE)
        self.grid.set_homogeneous(True)
        self.grid.set_row_spacing(14)
        self.grid.set_column_spacing(14)
        main_box.append(self.grid)

        footer = Gtk.Label(label="Powered By ELVON")
        footer.add_css_class("app-footer")
        footer.set_halign(Gtk.Align.CENTER)
        footer.set_margin_top(16)
        main_box.append(footer)

        scroll.set_child(main_box)
        toolbar.set_content(scroll)

        self.main_stack.add_named(toolbar, "content")

    def _on_search(self, entry):
        self.search_term = entry.get_text().strip().lower()
        self.render_apps()

    def load_store(self):
        if self.store_data is None:
            self.main_stack.set_visible_child_name("splash")

        def worker():
            try:
                data = fetch_json(STORE_URL)
                GLib.idle_add(self._loaded, data, None)
            except Exception as e:
                GLib.idle_add(self._loaded, None, str(e))

        threading.Thread(target=worker, daemon=True).start()

    def _loaded(self, data, err):
        if err:
            self.section_title.set_label(f"❌ فشل التحميل: {err}")
            self.main_stack.set_visible_child_name("content")
            return False

        self.store_data = data

        def load_logo():
            tex = fetch_store_logo(data.get("logo", ""))
            GLib.idle_add(self.logo_widget.set_paintable, tex)

        threading.Thread(target=load_logo, daemon=True).start()

        self.render_categories()
        self.render_apps()
        self.main_stack.set_visible_child_name("content")

        upd_needed, upd_info = check_update(data)
        if upd_needed:
            def do_update(info):
                def worker():
                    ok, msg = self_update(info)
                    GLib.idle_add(self._update_done, ok, msg)
                threading.Thread(target=worker, daemon=True).start()

            show_update_dialog(self, upd_info, do_update)
        return False

    def _update_done(self, ok, msg):
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="نتيجة التحديث" if ok else "فشل التحديث",
            body=msg,
        )
        dialog.add_response("ok", "حسناً")
        dialog.present()
        return False

    def render_categories(self):
        while (c := self.cats_box.get_first_child()):
            self.cats_box.remove(c)

        cats = [{"id": "all", "name": "الكل"}] + self.store_data.get("categories", [])
        for cat in cats:
            btn = Gtk.Button(label=cat["name"])
            btn.add_css_class("pill")
            if cat["id"] == self.active_cat:
                btn.add_css_class("suggested-action")
            btn.connect("clicked", self._on_cat, cat["id"])
            self.cats_box.append(btn)

    def _on_cat(self, _btn, cat_id):
        self.active_cat = cat_id
        self.render_categories()
        self.render_apps()

    def render_apps(self):
        if not self.store_data:
            return

        while (c := self.grid.get_first_child()):
            self.grid.remove(c)

        apps = list(self.store_data.get("apps", []))

        if self.active_cat != "all":
            apps = [a for a in apps if a.get("category") == self.active_cat]

        if self.search_term:
            t = self.search_term
            apps = [
                a for a in apps
                if t in a.get("name", "").lower()
                or t in a.get("description", "").lower()
            ]

        self.section_title.set_label(f"التطبيقات ({len(apps)})")

        for app_data in apps:
            self.grid.append(self._make_card(app_data))

    def _make_card(self, app_data):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.set_can_target(True)
        card.add_css_class("app-card")
        card.set_size_request(250, 260)
        card.set_overflow(Gtk.Overflow.HIDDEN)

        image = Gtk.Picture()
        image.set_size_request(250, 140)
        image.set_content_fit(Gtk.ContentFit.COVER)
        image.add_css_class("app-image")
        image.set_can_shrink(True)
        tex = fetch_icon(app_data.get("icon", ""))
        if tex:
            image.set_paintable(tex)
        card.append(image)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        body.set_margin_top(12)
        body.set_margin_bottom(12)
        body.set_margin_start(14)
        body.set_margin_end(14)

        name = Gtk.Label(label=app_data["name"], xalign=0)
        name.add_css_class("heading")
        name.set_ellipsize(3)
        name.set_max_width_chars(20)
        body.append(name)

        meta = Gtk.Label(
            label=f"v{app_data.get('version','')}  •  ⭐ {app_data.get('rating','')}",
            xalign=0
        )
        meta.add_css_class("caption")
        meta.add_css_class("dim-label")
        meta.set_ellipsize(3)
        body.append(meta)

        desc = Gtk.Label(label=app_data.get("description", ""), xalign=0, wrap=True)
        desc.set_lines(2)
        desc.set_ellipsize(3)
        desc.add_css_class("body")
        desc.add_css_class("dim-label")
        body.append(desc)

        if is_installed(app_data):
            badge = Gtk.Label(label="✓ مثبت")
            badge.add_css_class("install-badge")
            badge.set_halign(Gtk.Align.START)
            body.append(badge)

        card.append(body)

        click = Gtk.GestureClick()
        click.connect("released", lambda *_: self._open_detail(app_data))
        card.add_controller(click)

        return card

    def _open_detail(self, app_data):
        DetailWindow(self, app_data, on_installed=lambda: self.render_apps()).present()


class StoreApplication(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)

    def do_activate(self):
        style = Adw.StyleManager.get_default()
        style.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        apply_theme()
        win = self.props.active_window or StoreWindow(self)
        win.present()


if __name__ == "__main__":
    app = StoreApplication()
    app.run(sys.argv)
