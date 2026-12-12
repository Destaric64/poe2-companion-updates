"""PoE2 Companion 0.9.2 performance client, for the 0.9.0 portable baseline."""
import tkinter as tk
import json, re, threading, sys
import launcher
import companion as base
CLIENT_VERSION = '0.9.2'
base.CLIENT_VERSION = CLIENT_VERSION
CACHE = launcher.HOME / 'live_ui.json'
URL = launcher.PREFIX + 'client/live-ui.json'
DEFAULT = {'schema_version':1,'revision':0,'sections':[]}

def validate_ui(d):
    if not isinstance(d,dict) or set(d)!={'schema_version','revision','sections'} or type(d['schema_version']) is not int or d['schema_version']!=1 or type(d['revision']) is not int or not 0<=d['revision']<=1000000000:
        raise ValueError('Invalid live UI manifest')
    items=d['sections']
    if not isinstance(items,list) or len(items)>8: raise ValueError('Invalid section count')
    ids=set()
    for s in items:
        if not isinstance(s,dict) or set(s)!={'id','title','placement','accent','lines','source'}: raise ValueError('Invalid section fields')
        if not isinstance(s['id'],str) or not re.fullmatch(r'[a-z0-9_-]{1,32}',s['id']) or s['id'] in ids: raise ValueError('Invalid section ID')
        ids.add(s['id'])
        if not isinstance(s['title'],str) or not 1<=len(s['title'])<=60 or s['placement'] not in ('main','window') or not isinstance(s['accent'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',s['accent']): raise ValueError('Invalid section appearance')
        if not isinstance(s['lines'],list) or len(s['lines'])>20 or any(not isinstance(x,str) or len(x)>500 for x in s['lines']): raise ValueError('Invalid section text')
        if s['source'] not in ('none','skills','stats','passives','gear','route'): raise ValueError('Invalid guide source')
    return d

class LiveCompanion(base.Companion):
    def __init__(self):
        self.ui=DEFAULT; self.ui_busy=False; self.ui_note=''; self.live_windows={}; self.live_frames=[]
        try: self.ui=validate_ui(launcher.read_json(CACHE,DEFAULT))
        except (ValueError,TypeError): pass
        super().__init__()

    def status_text(self):
        return super().status_text()+' | UI r'+str(self.ui['revision'])+(' '+self.ui_note if self.ui_note else '')

    def check_online(self):
        super().check_online(); self.check_ui()

    def check_ui(self):
        if self.ui_busy or self.stop.is_set(): return
        self.ui_busy=True
        def work():
            try: result=(True,validate_ui(json.loads(launcher.get(URL,128*1024))))
            except Exception as e: result=(False,str(e))
            self.ui_result.put(result)
        import queue
        self.ui_result=queue.Queue()
        threading.Thread(target=work,daemon=True).start()
        self.root.after(200,self.poll_ui)

    def poll_ui(self):
        import queue
        if self.stop.is_set(): return
        try: ok,result=self.ui_result.get_nowait()
        except queue.Empty:
            self.root.after(200,self.poll_ui); return
        self.ui_busy=False
        try:
            if not ok: raise ValueError(result)
            if result['revision']<self.ui['revision'] or (result['revision']==self.ui['revision'] and result!=self.ui): raise ValueError('Stale or conflicting UI revision')
            if result!=self.ui:
                self.apply_ui(result)
            self.ui_note='live'
        except Exception as e:
            self.ui_note='retained'; self.log_update_error('Live UI: '+str(e))
        self.show_update_status()

    def draw(self):
        super().draw(); self.live_frames=[]; self.render_ui(self.ui)

    def section_frame(self,parent,s):
        f=tk.Frame(parent,bg='#1b2637',padx=9,pady=7)
        tk.Label(f,text=s['title'],bg='#1b2637',fg=s['accent'],font=('Segoe UI',12,'bold'),anchor='w').pack(fill='x')
        i=self.index if self.preview is None else self.preview
        lines=s['lines']+(self.steps[i].get(s['source'],[]) if s['source']!='none' else [])
        for line in lines:
            w=tk.Label(f,text=line,bg='#1b2637',fg='#edf2ff',justify='left',anchor='w',wraplength=450)
            w.pack(fill='x',pady=2)
            f.bind('<Configure>',lambda e,w=w:w.configure(wraplength=max(120,e.width-20)),add='+')
        return f

    def body(self):
        for child in self.root.winfo_children():
            if isinstance(child,tk.Toplevel): continue
            for canvas in child.winfo_children():
                if isinstance(canvas,tk.Canvas):
                    for frame in canvas.winfo_children():
                        if isinstance(frame,tk.Frame): return frame
        raise RuntimeError('Guide panel not found')

    def render_ui(self,d):
        fresh=[]; updates=[]; sections={s['id']:s for s in d['sections'] if s['placement']=='window'}
        try:
            body=self.body(); foot=self.client_button.master.master
            main=[s for s in d['sections'] if s['placement']=='main']
            if main:
                f=tk.Frame(body,bg='#101522'); fresh.append(f)
                for s in main: self.section_frame(f,s).pack(fill='x',pady=3)
            else: f=None
            if sections:
                bar=tk.Frame(foot,bg='#101522'); fresh.append(bar)
                for s in sections.values():
                    tk.Button(bar,text=s['title'],command=lambda id=s['id']:self.open_live(id),bg='#26334b',fg='white',relief='flat',wraplength=160).pack(side='left',fill='x',expand=True,padx=2)
            else: bar=None
            for id,(win,old) in list(self.live_windows.items()):
                if win.winfo_exists() and id in sections:
                    panel=self.section_frame(win,sections[id]); fresh.append(panel); updates.append((id,win,old,panel))
            if f is not None: f.grid(row=2,column=0,columnspan=2,sticky='nsew',padx=3,pady=3)
            if bar is not None: bar.pack(fill='x',before=self.status,pady=2)
            for id,win,old,panel in updates: panel.pack(fill='both',expand=True,padx=8,pady=8)
        except Exception:
            for w in fresh: w.destroy()
            raise
        for w in self.live_frames:
            if w.winfo_exists(): w.destroy()
        self.live_frames=[w for w in (f,bar) if w is not None]
        for id,win,old,panel in updates:
            old.destroy(); win.title(sections[id]['title']); self.live_windows[id]=(win,panel)
        for id,(win,old) in list(self.live_windows.items()):
            if not win.winfo_exists() or id not in sections:
                if win.winfo_exists(): win.destroy()
                self.live_windows.pop(id,None)

    def apply_ui(self,d):
        old=self.ui
        self.render_ui(d)
        try: launcher.write_json(CACHE,d)
        except Exception:
            self.render_ui(old); raise
        self.ui=d

    def open_live(self,id):
        s=next((s for s in self.ui['sections'] if s['id']==id and s['placement']=='window'),None)
        if s is None: return
        existing=self.live_windows.get(id)
        if existing and existing[0].winfo_exists(): existing[0].deiconify(); existing[0].lift(); return
        w=tk.Toplevel(self.root); w.title(s['title']); w.configure(bg='#101522'); w.geometry('520x400'); w.minsize(320,220)
        panel=self.section_frame(w,s); panel.pack(fill='both',expand=True,padx=8,pady=8)
        self.live_windows[id]=(w,panel)

    def toggle(self):
        if self.root.state()!='withdrawn':
            for win,_ in self.live_windows.values():
                if win.winfo_exists(): win.withdraw()
        super().toggle()


class PerformanceCompanion(LiveCompanion):
    """Manual updates after startup, native blocking hotkeys, low-idle UI."""
    def __init__(self):
        self._dirty = False
        self._hotkey_tid = None
        self._startup_checked = False
        super().__init__()

    def hidden(self):
        return self.root.state() in ('withdrawn', 'iconic')

    def start_update_check(self):
        # The baseline schedules this once at startup. Do not rearm it.
        if not self._startup_checked:
            self._startup_checked = True
            if not self.hidden():
                self.check_online()

    def check_client(self):
        if not self.hidden():
            super().check_client()

    def check_ui(self):
        if not self.hidden():
            super().check_ui()

    def refresh_weapon_catalog(self):
        # No separate weapon request merely because the app was started.
        w = getattr(self, 'weapon_window', None)
        if w is not None and w.winfo_exists() and w.state() == 'normal':
            super().refresh_weapon_catalog()

    def poll_ui(self):
        if self.stop.is_set():
            return
        if self.hidden():
            self.root.after(1000, self.poll_ui)
        else:
            super().poll_ui()

    def poll_updates(self):
        if self.stop.is_set():
            return
        if self.hidden() or self.update_events.empty():
            self.root.after(1000, self.poll_updates)
            return
        # Baseline drains the queue and schedules this override again.
        super().poll_updates()

    def draw(self):
        if self.hidden():
            self._dirty = True
            return
        super().draw()
        self._dirty = False

    def show_update_status(self):
        if not self.hidden():
            super().show_update_status()

    def toggle(self):
        if self.hidden():
            self.root.deiconify()
            self.root.lift()
            if self._dirty:
                self.draw()
            self.show_update_status()
            return
        if self.tree_window is not None and self.tree_window.winfo_exists():
            self.tree_window.destroy()
        if self.weapon_window is not None and self.weapon_window.winfo_exists():
            self.weapon_window.withdraw()
        for win, _ in self.live_windows.values():
            if win.winfo_exists():
                win.withdraw()
        if 3 in self.failed and sys.platform == 'win32':
            self.root.iconify()
        else:
            self.root.withdraw()

    def hotkey_worker(self):
        # Wait inside the Windows message queue instead of waking every 20 ms.
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        msg = wintypes.MSG()
        keys = {1:0x78, 2:0x79, 3:0x7A, 4:0x77, 5:0x76}
        registered, failed = [], []
        u.GetMessageW.restype = ctypes.c_int
        u.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        u.PostThreadMessageW.restype = wintypes.BOOL
        try:
            # Ensure the message queue exists before publishing the thread ID.
            u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
            self._hotkey_tid = k.GetCurrentThreadId()
            for i, v in keys.items():
                if u.RegisterHotKey(None, i, 0x4000, v):
                    registered.append(i)
                else:
                    failed.append(i)
            self.events.put(('registration', registered[:], failed[:]))
            while not self.stop.is_set():
                result = u.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result <= 0:
                    break
                if msg.message == 0x0312:
                    self.events.put(('key', int(msg.wParam)))
        finally:
            for i in registered:
                u.UnregisterHotKey(None, i)
            self._hotkey_tid = None

    def poll(self):
        import queue
        if self.stop.is_set():
            return
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == 'registration':
                    self.hotkeys, self.failed = event[1], event[2]
                    for i, key in {1:'F9',2:'F10',3:'F11',4:'F8',5:'F7'}.items():
                        if i in self.failed:
                            self.root.bind('<'+key+'>', lambda e,n=i:self.dispatch(n))
                        else:
                            self.root.unbind('<'+key+'>')
                    self.show_update_status()
                else:
                    self.dispatch(event[1])
                if self.stop.is_set():
                    return
        except queue.Empty:
            pass
        self.root.after(250 if self.hidden() else 100, self.poll)

    def hotkey_status(self):
        return super().hotkey_status().replace('close other companion copies; retrying', 'close conflicting apps and restart companion') + ' | Performance mode: manual updates after startup'

    def close(self):
        import ctypes
        self.stop.set()
        tid = self._hotkey_tid
        if sys.platform == 'win32' and tid:
            ctypes.windll.user32.PostThreadMessageW(tid, 0x0012, 0, 0)
        super().close()

if __name__=='__main__':
    app=PerformanceCompanion(); app.root.mainloop(); sys.exit(app.exit_code)
