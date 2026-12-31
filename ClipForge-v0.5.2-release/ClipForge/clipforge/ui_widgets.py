"""Small dependency-optional dark-studio widgets for Tkinter."""
from __future__ import annotations
from collections import OrderedDict
import tkinter as tk
BG="#090D14"; PANEL="#111824"; SURFACE="#0D131D"; BORDER="#1E293B"; TEXT="#F1F5F9"; MUTED="#94A3B8"; ACCENT="#5B8DEF"
try:
    from PIL import Image, ImageDraw, ImageTk
except ImportError:  # pragma: no cover
    Image=ImageDraw=ImageTk=None

def _rgb(v):
    v=v.lstrip('#'); return tuple(int(v[i:i+2],16) for i in (0,2,4))
def _hex(v): return '#%02x%02x%02x'%tuple(max(0,min(255,round(x))) for x in v)

class RoundedButton(tk.Canvas):
    """Anti-aliased rounded button with a native Tk fallback."""
    def __init__(self, master, text, command=None, *, bg="#192638", hover="#263b55", fg=TEXT, radius=9, height=34, padx=13, font=("Segoe UI",9,"bold"), accent=False, **kw):
        self.label=text; self.command=command; self.idle=ACCENT if accent else bg; self.hover_color="#78A2FF" if accent else hover; self.fg=fg; self.radius=radius; self.font=font; self._current=self.idle; self._photo=None; self._jobs=[]
        super().__init__(master,width=max(62,len(text)*7+padx*2),height=height,bg=master.cget('bg'),highlightthickness=0,bd=0,cursor='hand2',**kw)
        self.bind('<Enter>',lambda e:self._animate(self.hover_color)); self.bind('<Leave>',lambda e:self._animate(self.idle)); self.bind('<ButtonPress-1>',lambda e:self._animate('#4474D6' if accent else '#334155')); self.bind('<ButtonRelease-1>',self._release); self.bind('<Configure>',lambda e:self._draw())
        self._draw()
    def _release(self,e):
        self._animate(self.hover_color)
        if 0<=e.x<=self.winfo_width() and 0<=e.y<=self.winfo_height() and self.command:self.command()
    def _animate(self,target):
        start,end=_rgb(self._current),_rgb(target)
        for job in self._jobs:
            try:self.after_cancel(job)
            except tk.TclError:pass
        self._jobs=[]
        for i in range(1,7):
            t=i/6; color=_hex(tuple(a+(b-a)*t for a,b in zip(start,end)))
            self._jobs.append(self.after(i*20,lambda c=color:self._set_color(c)))
    def _set_color(self,c):self._current=c; self._draw()
    def _draw(self):
        if not self.winfo_exists():return
        self.delete('all'); w=max(1,self.winfo_width()); h=max(1,self.winfo_height())
        if Image is not None and w>1:
            s=4; im=Image.new('RGBA',(w*s,h*s),(0,0,0,0)); d=ImageDraw.Draw(im); d.rounded_rectangle((s,s,w*s-s,h*s-s),radius=self.radius*s,fill=self._current,outline=BORDER,width=s); im=im.resize((w,h),Image.Resampling.LANCZOS); self._photo=ImageTk.PhotoImage(im); self.create_image(0,0,image=self._photo,anchor='nw')
        else:self.create_rectangle(1,1,w-1,h-1,fill=self._current,outline=BORDER)
        self.create_text(w/2,h/2,text=self.label,fill=self.fg,font=self.font)
    def configure_text(self,text):self.label=text; self._draw()

class RoundedCard(tk.Frame):
    """Dark card container with subtle hairline border."""
    def __init__(self,master,*,color=PANEL,padding=12,**kw):
        super().__init__(master,bg=color,bd=0,highlightthickness=1,highlightbackground=BORDER,padx=padding,pady=padding,**kw)

_ROUNDED_CACHE = OrderedDict()
_ROUNDED_CACHE_LIMIT = 96

def rounded_image(canvas, x1, y1, x2, y2, *, fill, outline=BORDER, radius=8, width=1):
    """Create a crisp supersampled rounded rectangle on a Tk Canvas."""
    w, h = max(2, int(x2-x1)), max(2, int(y2-y1))
    if Image is None:
        return canvas.create_rectangle(x1,y1,x2,y2,fill=fill,outline=outline,width=width)
    key=(id(canvas.tk),w,h,fill,outline,int(radius),int(width))
    photo=_ROUNDED_CACHE.get(key)
    if photo is not None:
        _ROUNDED_CACHE.move_to_end(key)
    else:
        scale=4
        im=Image.new("RGBA",(w*scale,h*scale),(0,0,0,0)); d=ImageDraw.Draw(im)
        d.rounded_rectangle((scale,scale,w*scale-scale,h*scale-scale),radius=radius*scale,
                            fill=fill,outline=outline,width=max(1,width)*scale)
        im=im.resize((w,h),Image.Resampling.LANCZOS)
        photo=ImageTk.PhotoImage(im)
        _ROUNDED_CACHE[key]=photo
        while len(_ROUNDED_CACHE)>_ROUNDED_CACHE_LIMIT: _ROUNDED_CACHE.popitem(last=False)
    item=canvas.create_image(x1,y1,image=photo,anchor="nw")
    if not hasattr(canvas,"_rounded_refs"): canvas._rounded_refs=[]
    canvas._rounded_refs.append(photo)
    return item


class SlimScrollbar(tk.Canvas):
    """Minimal rounded canvas scrollbar with no platform arrows or borders."""
    def __init__(self, master, command, *, orient="horizontal", thickness=8, **kw):
        self.command = command
        self.orient = orient
        self.thickness = thickness
        self.first, self.last = 0.0, 1.0
        self._drag_offset = None
        super().__init__(master, height=thickness if orient == "horizontal" else 80,
                         width=thickness if orient == "vertical" else 100,
                         bg=SURFACE, highlightthickness=0, bd=0, cursor="hand2", **kw)
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<Enter>", lambda _e: self._draw(hover=True))
        self.bind("<Leave>", lambda _e: self._draw())

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self._draw()

    def _geometry(self):
        length = self.winfo_width() if self.orient == "horizontal" else self.winfo_height()
        thumb = max(24, (self.last-self.first)*length)
        start = self.first*length
        return length, start, min(length, thumb)

    def _draw(self, hover=False):
        self.delete("all")
        length, start, thumb = self._geometry()
        color = "#475569" if hover else "#334155"
        if self.orient == "horizontal":
            self.create_line(0, self.thickness/2, length, self.thickness/2, fill=SURFACE, width=self.thickness)
            self.create_line(start+thumb/2, self.thickness/2, start+thumb/2, self.thickness/2,
                             fill=color, width=self.thickness, capstyle="round")
            self.create_rectangle(start, 1, max(start+thumb, start+8), self.thickness-1, fill=color, outline="")
            self.create_oval(start, 1, start+self.thickness-2, self.thickness-1, fill=color, outline="")
            self.create_oval(max(start, start+thumb-self.thickness+2), 1, start+thumb, self.thickness-1, fill=color, outline="")
        else:
            self.create_rectangle(1, start, self.thickness-1, start+thumb, fill=color, outline="")
            self.create_oval(1, start, self.thickness-1, start+self.thickness-2, fill=color, outline="")
            self.create_oval(1, max(start, start+thumb-self.thickness+2), self.thickness-1, start+thumb, fill=color, outline="")

    def _press(self, event):
        length, start, thumb = self._geometry()
        pos = event.x if self.orient == "horizontal" else event.y
        self._drag_offset = pos-start if start <= pos <= start+thumb else thumb/2
        self._drag(event)

    def _drag(self, event):
        if self._drag_offset is None: return
        length = self.winfo_width() if self.orient == "horizontal" else self.winfo_height()
        pos = event.x if self.orient == "horizontal" else event.y
        _, _, thumb = self._geometry()
        fraction = max(0.0, min(1.0, (pos-self._drag_offset)/max(1, length-thumb)))
        self.command("moveto", fraction)
