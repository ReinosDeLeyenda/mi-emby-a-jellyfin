import ctypes
from ctypes import wintypes
import os
import re
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import requests
import settings

def _enviar_a_papelera(ruta):
    """Envía un archivo o carpeta a la Papelera de reciclaje de Windows"""
    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", wintypes.UINT),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", wintypes.LPVOID),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]
    op = SHFILEOPSTRUCTW()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = os.path.normpath(ruta) + "\0\0"
    op.fFlags = 0x40 | 0x10 | 0x04  # FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0

def _tamano_legible(ruta):
    try:
        if os.path.isfile(ruta):
            b = os.path.getsize(ruta)
        elif os.path.isdir(ruta):
            b = sum(
                os.path.getsize(os.path.join(r, f))
                for r, _, fs in os.walk(ruta)
                for f in fs
            )
        else:
            return "No existe"
        for unidad in ("B", "KB", "MB", "GB", "TB"):
            if b < 1024:
                return f"{b:.1f} {unidad}"
            b /= 1024
    except Exception:
        return "?"
    return "?"

class DuplicadosMixin:
    def iniciar_busqueda_duplicados(self):
        self.progress.config(mode="indeterminate")
        self.progress.start(10)
        self.status_var.set("Buscando películas, series y episodios duplicados en bibliotecas...")
        threading.Thread(target=self._ejecutar_busqueda_duplicados, daemon=True).start()

    def _ejecutar_busqueda_duplicados(self):
        try:
            base = settings.JELLYFIN_BASE if getattr(settings, "JELLYFIN_BASE", None) else settings.EMBY_BASE
            headers = settings.JF_HEADERS if getattr(settings, "JELLYFIN_BASE", None) else settings.EMBY_HEADERS
            srv_nombre = "Jellyfin" if getattr(settings, "JELLYFIN_BASE", None) else "Emby"

            # 1. Consultar Películas y Series por ProviderIds
            res = requests.get(
                f"{base}/Items",
                params={"Recursive": "true", "IncludeItemTypes": "Movie,Series", "Fields": "Path,ProviderIds,ProductionYear"},
                headers=headers,
                timeout=45
            )
            res.raise_for_status()
            items = res.json().get("Items", [])

            por_id = {}
            for it in items:
                path = it.get("Path")
                if not path:
                    continue
                pids = it.get("ProviderIds", {})
                clave = None
                if pids.get("Tmdb"):
                    clave = f"{it.get('Type')}:tmdb:{pids['Tmdb']}"
                elif pids.get("Imdb") or pids.get("IMDB"):
                    clave = f"{it.get('Type')}:imdb:{pids.get('Imdb') or pids.get('IMDB')}"
                elif pids.get("Tvdb"):
                    clave = f"{it.get('Type')}:tvdb:{pids['Tvdb']}"

                if clave:
                    por_id.setdefault(clave, []).append({
                        "grupo": f"{it.get('Name')} ({it.get('ProductionYear') or '?'}) [{it.get('Type')}]",
                        "ruta": path,
                        "servidor": srv_nombre,
                    })

            grupos_duplicados = []
            for clave, lista in por_id.items():
                rutas_unicas = {x["ruta"].lower(): x for x in lista}
                if len(rutas_unicas) > 1:
                    grupos_duplicados.append((lista[0]["grupo"], list(rutas_unicas.values())))

            # 2. Buscar episodios repetidos dentro de cada serie (mismo SxxExx en disco)
            exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts"}
            for it in items:
                if it.get("Type") != "Series" or not it.get("Path") or not os.path.isdir(it["Path"]):
                    continue
                eps_mapa = {}
                for r, _, fs in os.walk(it["Path"]):
                    if any(ex in r.lower() for ex in ("extras", "trailers", "samples")):
                        continue
                    for f in fs:
                        if os.path.splitext(f)[1].lower() not in exts:
                            continue
                        if re.search(r"(?:-part|cd|disc|dvd)\s*\d+", f, re.IGNORECASE):
                            continue
                        m = re.search(r"(?:s(\d+)[._ -]*e(\d+)|(\d+)x(\d+))", f, re.IGNORECASE)
                        if m:
                            t_num = int(m.group(1) or m.group(3))
                            e_num = int(m.group(2) or m.group(4))
                            cod = f"S{t_num:02d}E{e_num:02d}"
                            eps_mapa.setdefault(cod, []).append(os.path.join(r, f))
                for cod, rutas in sorted(eps_mapa.items()):
                    if len(rutas) > 1:
                        titulo_grp = f"Episodio repetido: {it.get('Name')} - {cod}"
                        grupos_duplicados.append((titulo_grp, [{"ruta": p, "servidor": "Disco"} for p in rutas]))

            self.parent.after(0, lambda: self._mostrar_ventana_duplicados(grupos_duplicados))
        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Error buscando duplicados", str(e)))
        finally:
            self.parent.after(0, lambda: (
                self.progress.stop(),
                self.status_var.set("Búsqueda de duplicados finalizada.")
            ))

    def _mostrar_ventana_duplicados(self, grupos):
        if not grupos:
            messagebox.showinfo("Sin duplicados", "¡Enhorabuena! No se encontraron películas, series ni episodios duplicados.")
            return

        win = tk.Toplevel(self.parent)
        win.title(f"👯 Duplicados detectados ({len(grupos)} grupos)")
        win.geometry("960x540")

        top = ttk.Frame(win, padding=10)
        top.pack(fill=tk.X)
        ttk.Label(
            top,
            text=f"Se han encontrado {len(grupos)} elementos duplicados (por ID oficial o número de episodio):",
            font=("Segoe UI", 10, "bold")
        ).pack(side=tk.LEFT)

        tree_frame = ttk.Frame(win, padding=(10, 0, 10, 10))
        tree_frame.pack(fill=tk.BOTH, expand=True)

        cols = ("grupo", "tamano", "ruta")
        tv = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")
        tv.heading("grupo", text="Obra / Episodio Duplicado")
        tv.heading("tamano", text="Tamaño")
        tv.heading("ruta", text="Ruta en Disco")
        tv.column("grupo", width=270, stretch=False)
        tv.column("tamano", width=85, stretch=False, anchor=tk.CENTER)
        tv.column("ruta", width=560, stretch=True)

        sb = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for idx_g, (titulo, copias) in enumerate(grupos):
            tag = "par" if idx_g % 2 == 0 else "impar"
            for c in copias:
                ruta = c["ruta"]
                tv.insert("", tk.END, values=(titulo, _tamano_legible(ruta), ruta), tags=(tag,))

        tv.tag_configure("par", background="#f7f9fc")
        tv.tag_configure("impar", background="#ffffff")

        btn_bar = ttk.Frame(win, padding=10)
        btn_bar.pack(side=tk.BOTTOM, fill=tk.X)

        def abrir_carpeta():
            sel = tv.selection()
            if not sel:
                return
            ruta = tv.item(sel[0], "values")[2]
            carpeta = ruta if os.path.isdir(ruta) else os.path.dirname(ruta)
            if os.path.exists(carpeta):
                os.startfile(carpeta)

        def borrar_seleccionado():
            sel = tv.selection()
            if not sel:
                return
            ruta = tv.item(sel[0], "values")[2]
            if not messagebox.askyesno("Enviar a Papelera", f"¿Enviar esta copia a la Papelera de reciclaje?\n\n{ruta}", parent=win):
                return
            if _enviar_a_papelera(ruta):
                tv.delete(sel[0])
                messagebox.showinfo("Eliminado", "Movido a la Papelera de reciclaje.", parent=win)
            else:
                messagebox.showerror("Error", "No se pudo mover a la Papelera.", parent=win)

        ttk.Button(btn_bar, text="📂 Abrir carpeta", command=abrir_carpeta).pack(side=tk.LEFT)
        ttk.Button(btn_bar, text="🗑️ Enviar copia seleccionada a Papelera", command=borrar_seleccionado).pack(side=tk.LEFT, padx=8)
        ttk.Button(btn_bar, text="Cerrar", command=win.destroy).pack(side=tk.RIGHT)