"""Appearance-only components for Jarvis. No command or audio dependencies."""
from __future__ import annotations

import json
import logging
import math
import tkinter as tk
from tkinter import ttk, font as tkfont

FONT = "Segoe UI"
PALETTES = {
    "dark": dict(bg="#111113", surface="#202024", field="#29292E", border="#38383F",
                 text="#F5F5F7", muted="#B5B5BF", accent="#9370DB", link="#BCA1FA",
                 primary="#9370DB", primary_hover="#AD91EA", on_primary="#16121E",
                 hover="#303039", disabled="#33333A", disabled_text="#888890",
                 wave_idle="#55555F", success="#90EE90", success_bg="#26372B",
                 select="#352B50", select_text="#FFFFFF", focus="#C6ABFF"),
    "light": dict(bg="#F0F0F3", surface="#FFFFFF", field="#F8F8FA", border="#DADAE2",
                  text="#19191D", muted="#60606B", accent="#00008B", link="#00008B",
                  primary="#00008B", primary_hover="#2525A6", on_primary="#FFFFFF",
                  hover="#EDEDF4", disabled="#E4E4EA", disabled_text="#777782",
                  wave_idle="#C4C4D0", success="#24643A", success_bg="#DDF6DD",
                  select="#E5D9FA", select_text="#21183D", focus="#9370DB"),
}


def rounded(canvas, x1, y1, x2, y2, radius, **options):
    r = max(0, min(radius, (x2-x1)/2, (y2-y1)/2))
    points = []
    for cx,cy,start in ((x2-r,y1+r,-90),(x2-r,y2-r,0),(x1+r,y2-r,90),(x1+r,y1+r,180)):
        for i in range(13):
            angle = math.radians(start+90*i/12)
            points.extend((cx+r*math.cos(angle),cy+r*math.sin(angle)))
    return canvas.create_polygon(*points, **options)


class Theme:
    def __init__(self, root, path):
        self.root, self.path = root, path
        self.name = "dark"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("theme") in PALETTES:
                self.name = data["theme"]
        except (OSError, ValueError):
            pass
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self.style_widgets()
        self.bind(root, bg="bg")

    @property
    def colors(self):
        return PALETTES[self.name]

    def parent_role(self, parent):
        return getattr(parent, "_jarvis_bg_role", "bg")

    def bind(self, widget, **roles):
        widget._jarvis_color_roles = roles
        if "bg" in roles:
            widget._jarvis_bg_role = roles["bg"]
        self.paint(widget)
        return widget

    def paint(self, widget):
        roles = getattr(widget, "_jarvis_color_roles", {})
        if roles:
            widget.configure(**{option:self.colors[role] for option,role in roles.items()})
        repaint = getattr(widget, "_jarvis_retheme", None)
        if repaint:
            repaint()

    def frame(self, parent, role=None, **kw):
        return self.bind(tk.Frame(parent, bd=0, highlightthickness=0, **kw), bg=role or self.parent_role(parent))

    def label(self, parent, text="", size=11, role="text", bold=False, **kw):
        return self.bind(tk.Label(parent, text=text, font=(FONT,size,"bold" if bold else "normal"),
                                  bd=0, highlightthickness=0, **kw),
                         bg=self.parent_role(parent), fg=role)

    def style_widgets(self):
        c, s = self.colors, self.style
        s.configure(".", background=c["surface"], foreground=c["text"], font=(FONT,10),
                    bordercolor=c["border"], lightcolor=c["border"], darkcolor=c["border"],
                    troughcolor=c["field"], focuscolor=c["focus"])
        s.configure("TCheckbutton", padding=(0,5), background=c["surface"], foreground=c["text"],
                    indicatorcolor=c["field"], indicatorbackground=c["field"], indicatormargin=(0,0,9,0))
        s.configure("TRadiobutton", padding=(3,5), background=c["surface"], foreground=c["text"],
                    indicatorcolor=c["field"], indicatorbackground=c["field"])
        for name in ("TCheckbutton", "TRadiobutton"):
            s.map(name, background=[("active", c["surface"])], foreground=[("disabled",c["disabled_text"]),("active",c["text"])],
                  indicatorcolor=[("selected",c["primary"]),("!selected",c["field"])])
        s.configure("TCombobox", padding=7, fieldbackground=c["field"], background=c["field"],
                    foreground=c["text"], arrowcolor=c["muted"], insertcolor=c["text"],
                    selectbackground=c["select"], selectforeground=c["select_text"])
        s.map("TCombobox", fieldbackground=[("readonly",c["field"]),("disabled",c["disabled"])],
              foreground=[("disabled",c["disabled_text"])], background=[("active",c["hover"]),("disabled",c["disabled"])])
        self.root.option_add("*TCombobox*Listbox.background", c["field"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", c["select"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", c["select_text"])
        s.configure("Treeview", background=c["surface"], fieldbackground=c["surface"],
                    foreground=c["text"], rowheight=32, borderwidth=0, relief="flat")
        s.configure("Treeview.Heading", background=c["field"], foreground=c["muted"],
                    font=(FONT,10,"bold"), padding=(8,9), relief="flat")
        s.map("Treeview", background=[("selected",c["select"])], foreground=[("selected",c["select_text"])])
        s.map("Treeview.Heading", background=[("active",c["hover"])])
        s.configure("Vertical.TScrollbar", background=c["border"], troughcolor=c["field"], arrowcolor=c["muted"], bordercolor=c["surface"], lightcolor=c["border"], darkcolor=c["border"])
        s.map("Vertical.TScrollbar", background=[("disabled",c["field"]),("active",c["hover"])])

    def set(self, name):
        if name not in PALETTES:
            return
        self.name = name
        self.style_widgets()
        def visit(w):
            self.paint(w)
            for child in w.winfo_children():
                visit(child)
        visit(self.root)
        try:
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps({"theme": name}, indent=2), encoding="utf-8")
            temp.replace(self.path)
        except OSError:
            logging.exception("Could not save appearance settings")


class RoundedButton(tk.Canvas):
    def __init__(self, parent, theme, text, command, primary=False, width=None, height=40, quiet=False):
        self.theme, self._text, self._command = theme, text, command
        self._state, self._hover, self._focused = "normal", False, False
        self.primary, self.quiet, self.height = primary, quiet, height
        self.font = (FONT,10,"bold" if primary else "normal")
        self.bg_role = theme.parent_role(parent)
        needed = tkfont.Font(root=parent, font=self.font).measure(text)+34
        super().__init__(parent, width=width or needed, height=height, bd=0, highlightthickness=0,
                         bg=theme.colors[self.bg_role], takefocus=1, cursor="hand2")
        self.bind("<Configure>", lambda _: self.redraw())
        self.bind("<ButtonRelease-1>", self._click)
        self.bind("<Return>", self.activate)
        self.bind("<space>", self.activate)
        self.bind("<Enter>", lambda _: self.hover(True))
        self.bind("<Leave>", lambda _: self.hover(False))
        self.bind("<FocusIn>", lambda _: self.set_focus(True))
        self.bind("<FocusOut>", lambda _: self.set_focus(False))
        self.redraw()

    def _click(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.activate()

    def activate(self, _=None):
        if self._state != "disabled":
            self._command()
        return "break"

    invoke = activate

    def hover(self, value):
        self._hover = value
        self.redraw()

    def set_focus(self, value):
        self._focused = value
        self.redraw()

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, str):
            return super().configure(cnf, **kw)
        if cnf:
            kw.update(cnf)
        if not kw:
            return super().configure()
        self._text = kw.pop("text", self._text)
        self._state = kw.pop("state", self._state)
        if kw:
            super().configure(**kw)
        super().configure(cursor="arrow" if self._state == "disabled" else "hand2",
                          takefocus=0 if self._state == "disabled" else 1)
        self.redraw()

    config = configure

    def cget(self, name):
        if name == "text":
            return self._text
        if name == "state":
            return self._state
        return super().cget(name)

    def _jarvis_retheme(self):
        super().configure(bg=self.theme.colors[self.bg_role])
        self.redraw()

    def redraw(self):
        self.delete("all")
        c = self.theme.colors
        w = self.winfo_width() if self.winfo_width()>1 else int(float(super().cget("width")))
        h = self.winfo_height() if self.winfo_height()>1 else self.height
        if self._state == "disabled":
            fill, fg, edge = c["disabled"], c["disabled_text"], c["disabled"]
        elif self.primary:
            fill, fg = c["primary_hover" if self._hover else "primary"], c["on_primary"]
            edge = fill
        else:
            fill = c["hover"] if self._hover else c[self.bg_role if self.quiet else "surface"]
            fg = c["link" if self.quiet else "text"]
            edge = fill if self.quiet else c["border"]
        rounded(self,2,2,w-2,h-2,min(19,h/2),fill=fill,outline=c["focus"] if self._focused and self._state != "disabled" else edge,width=1)
        self.create_text(w/2,h/2,text=self._text,fill=fg,font=self.font)


class RoundedCard(tk.Canvas):
    def __init__(self, parent, theme, padding=16, radius=20):
        self.theme, self.padding, self.radius = theme, padding, radius
        self.bg_role = theme.parent_role(parent)
        super().__init__(parent, width=1, height=1, bd=0, highlightthickness=0, bg=theme.colors[self.bg_role])
        self.body = theme.frame(self, "surface")
        self.item = self.create_window(padding,padding,anchor="nw",window=self.body)
        self.bind("<Configure>", self._layout)
        self.body.bind("<Configure>", self._layout)
        self.after_idle(self._layout)

    def _layout(self, _=None):
        w = max(1,self.winfo_width())
        if w>2*self.padding:
            inner_width = w-2*self.padding
            if float(self.itemcget(self.item,"width")) != inner_width:
                self.itemconfigure(self.item,width=inner_width)
        h = self.body.winfo_reqheight()+2*self.padding
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)
        self._draw()

    def _draw(self):
        self.delete("card_bg")
        c=self.theme.colors
        w=max(2,self.winfo_width()); h=max(2,self.winfo_height())
        rounded(self,1,1,w-1,h-1,self.radius,fill=c["surface"],outline=c["border"],width=1,tags="card_bg")
        self.tag_lower("card_bg")

    def _jarvis_retheme(self):
        self.configure(bg=self.theme.colors[self.bg_role])
        self._draw()


class ScrollCard(tk.Canvas):
    """A rounded panel whose contents can scroll without displacing controls."""
    def __init__(self, parent, theme, padding=16):
        self.theme, self.padding = theme, padding
        self.bg_role = theme.parent_role(parent)
        super().__init__(parent, width=1, height=150, bd=0, highlightthickness=0,
                         bg=theme.colors[self.bg_role])
        self.panel = theme.frame(self, "surface")
        self.viewport = theme.bind(tk.Canvas(self.panel, width=1, height=1, bd=0,
                                             highlightthickness=0, yscrollincrement=18), bg="surface")
        self.bar = ttk.Scrollbar(self.panel, orient="vertical", command=self.viewport.yview)
        self.viewport.configure(yscrollcommand=self.bar.set)
        self.bar.pack(side="right", fill="y", padx=(8,0))
        self.viewport.pack(side="left", fill="both", expand=True)
        self.body = theme.frame(self.viewport, "surface")
        self.inner = self.viewport.create_window(0,0,anchor="nw",window=self.body)
        self.item = self.create_window(padding,padding,anchor="nw",window=self.panel)
        self.bind("<Configure>", self._layout)
        self.viewport.bind("<Configure>", self._viewport_layout)
        self.body.bind("<Configure>", self._region)
        self.after_idle(self._bind_wheel)

    def _layout(self, _=None):
        w,h=self.winfo_width(),self.winfo_height()
        if w>2*self.padding and h>2*self.padding:
            self.itemconfigure(self.item,width=w-2*self.padding,height=h-2*self.padding)
        self._draw()

    def _viewport_layout(self, _=None):
        w=max(1,self.viewport.winfo_width())
        if float(self.viewport.itemcget(self.inner,"width")) != w:
            self.viewport.itemconfigure(self.inner,width=w)
        self._region()

    def _region(self, _=None):
        bounds=self.viewport.bbox(self.inner)
        if bounds:
            self.viewport.configure(scrollregion=bounds)
            fits = bounds[3]-bounds[1] <= self.viewport.winfo_height()
            if fits:
                self.viewport.yview_moveto(0)
                if self.bar.winfo_manager():
                    self.bar.pack_forget()
            elif not self.bar.winfo_manager():
                self.bar.pack(side="right", fill="y", padx=(8,0), before=self.viewport)

    def scroll_to(self, widget=None):
        if not self.winfo_exists():
            return
        self._region()
        bounds=self.viewport.bbox(self.inner)
        if bounds and bounds[3]>bounds[1]:
            self.viewport.yview_moveto(widget.winfo_y()/(bounds[3]-bounds[1]) if widget else 0)

    def _bind_wheel(self):
        def visit(w):
            w.bind("<MouseWheel>",self._wheel,add="+")
            w.bind("<Button-4>",self._wheel,add="+")
            w.bind("<Button-5>",self._wheel,add="+")
            for child in w.winfo_children():
                visit(child)
        visit(self.viewport)

    def _wheel(self,event):
        if self.viewport.yview() == (0.0,1.0):
            return
        if getattr(event,"num",None)==4:
            units=-1
        elif getattr(event,"num",None)==5:
            units=1
        else:
            delta=getattr(event,"delta",0)
            units=-1 if delta>0 else 1 if delta<0 else 0
        self.viewport.yview_scroll(units,"units")
        return "break"

    def _draw(self):
        self.delete("card_bg")
        c=self.theme.colors
        rounded(self,1,1,max(2,self.winfo_width())-1,max(2,self.winfo_height())-1,21,
                fill=c["surface"],outline=c["border"],width=1,tags="card_bg")
        self.tag_lower("card_bg")

    def _jarvis_retheme(self):
        self.configure(bg=self.theme.colors[self.bg_role])
        self._draw()


class RoundedField(tk.Canvas):
    def __init__(self, parent, theme, textvariable=None):
        self.theme, self.bg_role = theme, theme.parent_role(parent)
        self.focused = False
        super().__init__(parent, width=1, height=44, bd=0, highlightthickness=0, bg=theme.colors[self.bg_role])
        self.entry = theme.bind(tk.Entry(self, textvariable=textvariable, font=(FONT,11), relief="flat",
                              bd=0, highlightthickness=0), bg="field",fg="text",insertbackground="text",
                              selectbackground="select",selectforeground="select_text",disabledbackground="disabled",
                              disabledforeground="disabled_text")
        self.item=self.create_window(14,22,window=self.entry,anchor="w")
        self.bind("<Configure>",self._draw)
        self.entry.bind("<FocusIn>", lambda _: self._focus(True))
        self.entry.bind("<FocusOut>", lambda _: self._focus(False))
        self.bind("<Button-1>",lambda _: self.entry.focus_set())

    def _focus(self, value):
        self.focused=value
        self._draw()

    def _draw(self, _=None):
        w,h=self.winfo_width(),self.winfo_height()
        if w<30 or h<10:
            return
        self.itemconfigure(self.item,width=w-28)
        self.coords(self.item,14,h/2)
        self.delete("field_bg")
        c=self.theme.colors
        rounded(self,1,1,w-1,h-1,15,fill=c["field"],outline=c["focus"] if self.focused else c["border"],width=1,tags="field_bg")
        self.tag_lower("field_bg")

    def _jarvis_retheme(self):
        self.configure(bg=self.theme.colors[self.bg_role])
        self._draw()
