"""Shared appearance and application identity for the desktop app."""
import sys
import tkinter as tk
from tkinter import font, ttk


APP_NAME = "Junckers Hallenradar"
CREDIT = "App by H. Siemer"
BG = "#f5f4f2"
SURFACE = "#ffffff"
INK = "#212121"
MUTED = "#605b57"
ACCENT = "#8f1c18"
BORDER = "#ded9d4"
SELECTED = "#f3e4e2"


def set_macos_name():
    if sys.platform != "darwin":
        return
    # Tk reads the main bundle and process name when it builds the Aqua menu.
    from ctypes import CDLL, CFUNCTYPE, c_bool, c_char_p, c_void_p, cast

    foundation = CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
    runtime = CDLL("/usr/lib/libobjc.A.dylib")
    for function in (runtime.objc_getClass, runtime.sel_registerName):
        function.argtypes = (c_char_p,)
        function.restype = c_void_p
    address = cast(runtime.objc_msgSend, c_void_p).value
    get = CFUNCTYPE(c_void_p, c_void_p, c_void_p)(address)
    make_string = CFUNCTYPE(c_void_p, c_void_p, c_void_p, c_char_p)(address)
    set_name = CFUNCTYPE(None, c_void_p, c_void_p, c_void_p)(address)
    set_field = CFUNCTYPE(None, c_void_p, c_void_p, c_void_p, c_void_p)(address)
    sel = runtime.sel_registerName
    ns_string = runtime.objc_getClass(b"NSString")
    string_selector = sel(b"stringWithUTF8String:")
    name = make_string(ns_string, string_selector, APP_NAME.encode())
    process = get(runtime.objc_getClass(b"NSProcessInfo"), sel(b"processInfo"))
    set_name(process, sel(b"setProcessName:"), name)
    bundle = get(runtime.objc_getClass(b"NSBundle"), sel(b"mainBundle"))
    info = get(bundle, sel(b"infoDictionary"))
    responds = CFUNCTYPE(c_bool, c_void_p, c_void_p, c_void_p)(address)
    setter = sel(b"setObject:forKey:")
    if info and responds(info, sel(b"respondsToSelector:"), setter):
        for field in (b"CFBundleName", b"CFBundleDisplayName"):
            set_field(info, setter, name, make_string(ns_string, string_selector, field))
    # Keep the framework loaded until all Objective-C calls have returned.
    return foundation


def apply_theme(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    system_font = font.nametofont("TkDefaultFont", root=root)
    families = {name.casefold(): name for name in font.families(root)}
    family = next((families[name] for name in ("ubuntu", "helvetica neue", "arial") if name in families),
                  system_font.actual("family"))
    system_font.configure(family=family, size=11)
    root.configure(background=BG)

    style.configure(".", font="TkDefaultFont", background=BG, foreground=INK)
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=INK)
    style.configure("Title.TLabel", font=(family, 28))
    style.configure("Section.TLabel", font=(family, 14, "bold"))
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Card.TFrame", background=SURFACE, bordercolor=BORDER, relief="solid", borderwidth=1)
    style.configure("Card.TLabel", background=SURFACE)
    style.configure("CardTitle.TLabel", background=SURFACE, font=(family, 14, "bold"))
    style.configure("CardMuted.TLabel", background=SURFACE, foreground=MUTED)
    style.configure("Card.TCheckbutton", background=SURFACE)
    style.map("Card.TCheckbutton", background=[("active", SURFACE)])
    style.configure("Header.TFrame", background=SURFACE)
    style.configure("Brand.TLabel", background=SURFACE, foreground=INK, font=(family, 14, "bold"))
    style.configure("Footer.TFrame", background=INK)
    style.configure("Credit.TLabel", background=INK, foreground=SURFACE, font=(family, 10))
    style.configure("Nav.TButton", background=SURFACE, foreground=INK,
                    bordercolor=SURFACE, lightcolor=SURFACE, darkcolor=SURFACE)
    style.map("Nav.TButton", background=[("active", BG)])
    style.configure("NavActive.TButton", background=SELECTED, foreground=ACCENT,
                    bordercolor=SELECTED, lightcolor=SELECTED, darkcolor=SELECTED)
    style.map("NavActive.TButton", background=[("active", "#ecd6d3")])
    style.configure("TButton", padding=(12, 8), background=SURFACE, bordercolor=BORDER,
                    lightcolor=SURFACE, darkcolor=SURFACE, relief="flat")
    style.map("TButton", background=[("disabled", BG), ("pressed", "#e7e1db"), ("active", "#eee9e4")],
              foreground=[("disabled", MUTED)])
    style.configure("Primary.TButton", background=INK, foreground=SURFACE,
                    bordercolor=INK, lightcolor=INK, darkcolor=INK)
    style.map("Primary.TButton", background=[("disabled", "#e5dfd9"), ("active", "#414141")],
              foreground=[("disabled", MUTED)])
    for widget in ("TCombobox", "TSpinbox"):
        style.configure(widget, padding=5, fieldbackground=SURFACE, bordercolor=BORDER, arrowsize=14)
    style.map("TCombobox", fieldbackground=[("readonly", SURFACE)])
    style.configure("TNotebook", borderwidth=0, tabmargins=(0, 0, 0, 5))
    style.configure("TNotebook.Tab", padding=(15, 9), bordercolor=BORDER)
    style.map("TNotebook.Tab", background=[("selected", SURFACE), ("active", "#eee9e4")],
              foreground=[("selected", ACCENT)])
    style.configure("Treeview", rowheight=32, background=SURFACE, fieldbackground=SURFACE,
                    bordercolor=BORDER, foreground=INK)
    style.configure("Treeview.Heading", padding=(8, 8), background="#eeeae6",
                    foreground=INK, font=(family, 10, "bold"))
    style.map("Treeview", background=[("selected", SELECTED)], foreground=[("selected", INK)])
    style.configure("TSeparator", background=BORDER)
