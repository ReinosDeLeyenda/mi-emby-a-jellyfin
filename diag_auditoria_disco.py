import os
import re
import subprocess
import unicodedata
from datetime import datetime
import tkinter as tk
from tkinter import messagebox, scrolledtext
import requests
import settings

class AuditoriaDiscoMixin:
    def _es_parte_adicional(self, filename):
        stem = os.path.splitext(filename)[0]
        patron_parte = r'(?:[\(\[\s._-])(?:(?:part|parte|pt|cd|disc|disco|dvd)[\s._-]*([2-9]|\d{2,})|([2-9]|\d{2,})\s*(?:of|de)\s*\d+)(?:[\)\]\s._-]|$)'
        patron_letra = r'(?:\d+x\d+|s\d+e\d+)[a-z](?:[\)\]\s._-]|$)'
        return bool(re.search(patron_parte, stem, re.IGNORECASE) or re.search(patron_letra, stem, re.IGNORECASE))

    def _normalizar_prefijo(self, texto):
        import unicodedata
        s = unicodedata.normalize("NFD", str(texto or "").lower())
        s = "".join(c for c in s if unicodedata.category(c) != "Mn")
        s = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", s)
        s = re.sub(r"[^a-z0-9]+", " ", s)
        return " ".join(s.split())

    def _detectar_mal_nombrados(self, folder_path, candidatos_titulo):
        if not folder_path or not os.path.isdir(folder_path):
            return []
        prefijos_validos = [self._normalizar_prefijo(t) for t in candidatos_titulo if t]
        prefijos_validos = [p for p in prefijos_validos if len(p) >= 2]
        if not prefijos_validos:
            return []

        exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
        carpetas_ignorar = {"extras", "extra", "special features", "featurettes", "trailers", "behind the scenes", "deleted scenes", "interviews", "scenes", "shorts", "samples", "other", "bonus"}
        malos = []
        try:
            for root, dirs, files in os.walk(folder_path):
                dirs[:] = [d for d in dirs if d.lower() not in carpetas_ignorar]
                for f in files:
                    if os.path.splitext(f)[1].lower() in exts and not self._es_parte_adicional(f):
                        stem_norm = self._normalizar_prefijo(os.path.splitext(f)[0])
                        if not any(stem_norm.startswith(p) for p in prefijos_validos):
                            malos.append(os.path.join(root, f))
        except Exception:
            pass
        return sorted(malos)

    def _detectar_corruptos_serie(self, folder_path):
        if not folder_path or not os.path.isdir(folder_path):
            return []
        exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
        carpetas_ignorar = {"extras", "extra", "special features", "featurettes", "trailers", "behind the scenes", "deleted scenes", "interviews", "scenes", "shorts", "samples", "other", "bonus"}
        corruptos = []
        try:
            for root, dirs, files in os.walk(folder_path):
                dirs[:] = [d for d in dirs if d.lower() not in carpetas_ignorar]
                for f in files:
                    if os.path.splitext(f)[1].lower() in exts:
                        full = os.path.join(root, f)
                        try:
                            size_bytes = os.path.getsize(full)
                            if size_bytes < 1048576:  # Menos de 1 MB
                                corruptos.append(f"{full} ({round(size_bytes / 1024, 1)} KB)")
                        except Exception:
                            corruptos.append(f"{full} (Error de lectura)")
        except Exception:
            pass
        return sorted(corruptos)

    def _detectar_archivos_ignorados(self, folder_path, emby_sid, jf_sid):
        if not folder_path or not os.path.isdir(folder_path):
            return [], [], "—"
        exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
        disco = {}
        carpetas_ignorar = {"extras", "extra", "special features", "featurettes", "trailers", "behind the scenes", "deleted scenes", "interviews", "scenes", "shorts", "samples", "other", "bonus"}
        try:
            for root, dirs, files in os.walk(folder_path):
                dirs[:] = [d for d in dirs if d.lower() not in carpetas_ignorar]
                for f in files:
                    if os.path.splitext(f)[1].lower() in exts and not self._es_parte_adicional(f):
                        full = os.path.join(root, f)
                        disco[full.lower()] = full
        except Exception:
            return [], [], "—"

        if not disco:
            return [], [], "—"

        def _get_rutas_srv(base_url, headers, sid):
            if not sid:
                return set()
            try:
                r = requests.get(
                    f"{base_url}/Items",
                    params={"ParentId": sid, "Recursive": "true", "IncludeItemTypes": "Episode", "Fields": "Path"},
                    headers=headers,
                    timeout=8
                )
                if r.status_code == 200:
                    return {it["Path"].lower() for it in r.json().get("Items", []) if it.get("Path")}
            except Exception:
                pass
            return set()

        rutas_e = _get_rutas_srv(settings.EMBY_BASE, settings.EMBY_HEADERS, emby_sid)
        rutas_j = _get_rutas_srv(settings.JELLYFIN_BASE, settings.JF_HEADERS, jf_sid)

        faltan_e = sorted(disco[p] for p in (set(disco.keys()) - rutas_e)) if rutas_e else []
        faltan_j = sorted(disco[p] for p in (set(disco.keys()) - rutas_j)) if rutas_j else []

        etiquetas = []
        if faltan_e:
            ej_e = os.path.basename(faltan_e[0])
            etiquetas.append(f"Emby({len(faltan_e)}): {ej_e}")
        if faltan_j:
            ej_j = os.path.basename(faltan_j[0])
            etiquetas.append(f"JF({len(faltan_j)}): {ej_j}")

        resumen = " | ".join(etiquetas) if etiquetas else "—"
        return faltan_e, faltan_j, resumen

    def _contar_videos_disco(self, folder_path):
        if not folder_path or not os.path.isdir(folder_path):
            return None
        exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
        carpetas_ignorar = {"extras", "extra", "special features", "featurettes", "trailers", "behind the scenes", "deleted scenes", "interviews", "scenes", "shorts", "samples", "other", "bonus"}
        total = 0
        try:
            for _, dirs, files in os.walk(folder_path):
                dirs[:] = [d for d in dirs if d.lower() not in carpetas_ignorar]
                for f in files:
                    if os.path.splitext(f)[1].lower() in exts and not self._es_parte_adicional(f):
                        total += 1
            return total
        except Exception:
            return None

    def _obtener_anio_real_disco(self, path):
        if not path or not os.path.exists(path):
            return None
        try:
            if os.path.isfile(path):
                ts = min(os.path.getmtime(path), os.path.getctime(path))
                return datetime.fromtimestamp(ts).year
            exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
            min_ts = None
            for root, _, files in os.walk(path):
                for f in files:
                    if os.path.splitext(f)[1].lower() in exts:
                        full = os.path.join(root, f)
                        ts = min(os.path.getmtime(full), os.path.getctime(full))
                        if min_ts is None or ts < min_ts:
                            min_ts = ts
            if min_ts is not None:
                return datetime.fromtimestamp(min_ts).year
            ts = min(os.path.getmtime(path), os.path.getctime(path))
            return datetime.fromtimestamp(ts).year
        except Exception:
            return None

    def ver_episodios_ignorados(self):
        sel = self.tree.selection()
        if not sel:
            return
        d = self.discrepancias[int(sel[0])]
        fe = d.get("faltan_e_list", [])
        fj = d.get("faltan_j_list", [])
        mn = d.get("mal_nombrados_list", [])
        cr = d.get("corruptos_list", [])
        if not fe and not fj and not mn and not cr:
            messagebox.showinfo("Sin archivos ignorados", "No se detectaron archivos omitidos ni mal nombrados en esta fila.")
            return

        win = tk.Toplevel(self.parent)
        win.title(f"Archivos ignorados - {d['archivo']}")
        win.geometry("820x460")
        txt = scrolledtext.ScrolledText(win, font=("Consolas", 9))
        txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        if fe:
            txt.insert(tk.END, f"=== IGNORADOS POR EMBY ({len(fe)}) ===\n")
            for p in fe:
                txt.insert(tk.END, f" - {p}\n")
            txt.insert(tk.END, "\n")
        if fj:
            txt.insert(tk.END, f"=== IGNORADOS POR JELLYFIN ({len(fj)}) ===\n")
            for p in fj:
                txt.insert(tk.END, f" - {p}\n")
        if mn:
            txt.insert(tk.END, f"=== NO EMPIEZAN POR EL TÍTULO DE LA SERIE ({len(mn)}) ===\n")
            for p in mn:
                txt.insert(tk.END, f" - {p}\n")
        if cr:
            txt.insert(tk.END, f"=== ARCHIVOS CORRUPTOS O < 1 MB ({len(cr)}) ===\n")
            for p in cr:
                txt.insert(tk.END, f" - {p}\n")
        txt.config(state=tk.DISABLED)

    def mostrar_menu_contextual(self, event):
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return
        if item_id not in self.tree.selection():
            self.tree.selection_set(item_id)
        self.context_menu.tk_popup(event.x_root, event.y_root)

    def _obtener_ruta_seleccionada(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return self.discrepancias[int(sel[0])].get("ruta")

    def abrir_ubicacion_archivo(self):
        ruta = self._obtener_ruta_seleccionada()
        if not ruta:
            return
        ruta_norm = os.path.normpath(ruta)
        directorio = ruta_norm if os.path.isdir(ruta_norm) else os.path.dirname(ruta_norm)
        if os.path.exists(directorio):
            os.startfile(directorio)
        else:
            messagebox.showwarning("Ruta no encontrada", f"No se encontró en disco:\n{directorio}")

    def abrir_ubicacion_directorio(self):
        ruta = self._obtener_ruta_seleccionada()
        if not ruta:
            return
        ruta_norm = os.path.normpath(ruta)
        directorio = ruta_norm if os.path.isdir(ruta_norm) else os.path.dirname(ruta_norm)
        if os.path.exists(directorio):
            import subprocess
            subprocess.Popen(["explorer", "/select,", directorio])
        else:
            messagebox.showwarning("Directorio no encontrado", f"No se encontró el directorio:\n{directorio}")

