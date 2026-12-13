import os
import re
import csv
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, scrolledtext

def limpiar_nombre_windows(nombre):
    return re.sub(r'[<>:"/\\|?*]', "", nombre).strip()

class RenombrarMixin:
    def _calcular_nuevo_nombre(self, path, titulo_ref, anio_ref, ids_ref):
        if not path or not titulo_ref or not ids_ref:
            return None
        base_name = os.path.basename(path)
        is_dir = os.path.isdir(path)
        stem, ext = (base_name, "") if is_dir else os.path.splitext(base_name)

        # Si está en una carpeta de Euskera, conservar el título original limpio del archivo/carpeta
        if "euskera" in path.lower():
            stem_sin_extras = re.sub(r"[\(\[\{].*?[\)\]\}]", "", stem).strip()
            if stem_sin_extras:
                titulo_ref = stem_sin_extras

        if re.search(r"\[(tmdb|tvdb|imdb)id-[^\]]+\]", stem, re.IGNORECASE):
            return None

        tag_id = ""
        if "Tmdb" in ids_ref:
            tag_id = f"[tmdbid-{ids_ref['Tmdb']}]"
        elif "Tvdb" in ids_ref:
            tag_id = f"[tvdbid-{ids_ref['Tvdb']}]"
        elif "Imdb" in ids_ref:
            tag_id = f"[imdbid-{ids_ref['Imdb']}]"
        else:
            return None

        extras = " ".join(re.findall(r"\[[^\]]+\]", stem))
        titulo_limpio = limpiar_nombre_windows(titulo_ref)
        anio_txt = f" ({anio_ref})" if anio_ref else ""

        partes = [f"{titulo_limpio}{anio_txt}", tag_id]
        if extras:
            partes.append(extras)
        nuevo_nombre = " ".join(partes) + ext

        if nuevo_nombre == base_name:
            return None
        return nuevo_nombre

    def iniciar_renombrado(self):
        sel = self.tree.selection()
        if sel:
            candidatos = [self.discrepancias[int(i)] for i in sel if self.discrepancias[int(i)]["nuevo_nombre"]]
        else:
            candidatos = [d for d in self.discrepancias if d["nuevo_nombre"]]

        if not candidatos:
            messagebox.showinfo("Sin candidatos", "No hay elementos con propuesta segura de renombrado en la seleccion.")
            return

        win = tk.Toplevel(self.parent)
        win.title(f"Vista Previa de Renombrado ({len(candidatos)} elementos)")
        win.geometry("860x420")
        win.transient(self.parent)
        win.grab_set()

        btn_bar = ttk.Frame(win, padding=10)
        btn_bar.pack(side=tk.BOTTOM, fill=tk.X)

        def confirmar():
            win.destroy()
            self._ejecutar_renombrado(candidatos)

        ttk.Button(btn_bar, text="Cancelar", command=win.destroy).pack(side=tk.RIGHT, padx=(5, 0))
        ttk.Button(btn_bar, text=f"Confirmar y Renombrar ({len(candidatos)})", command=confirmar).pack(side=tk.RIGHT)

        ttk.Label(
            win,
            text="Se renombraran en disco usando el titulo oficial, anio e ID:",
            font=("Segoe UI", 10, "bold"),
            padding=10
        ).pack(side=tk.TOP, anchor=tk.W)

        txt = scrolledtext.ScrolledText(win, font=("Consolas", 9), height=14)
        txt.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=(0, 5))

        for item in candidatos:
            actual = os.path.basename(item["ruta"])
            nuevo_n = item["nuevo_nombre"]
            txt.insert(tk.END, f"ACTUAL: {actual}{chr(10)}NUEVO : {nuevo_n}{chr(10)}" + "-" * 75 + chr(10))
        txt.config(state=tk.DISABLED)

    def _ejecutar_renombrado(self, candidatos):
        renombrados = 0
        errores = []
        for c in candidatos:
            ruta_origen = c["ruta"]
            carpeta = os.path.dirname(ruta_origen)
            ruta_destino = os.path.join(carpeta, c["nuevo_nombre"])
            try:
                if not os.path.exists(ruta_origen):
                    errores.append(f"No existe: {ruta_origen}")
                    continue
                if os.path.exists(ruta_destino):
                    errores.append(f"Ya existe destino: {ruta_destino}")
                    continue
                os.rename(ruta_origen, ruta_destino)
                renombrados += 1
            except Exception as e:
                errores.append(f"{os.path.basename(ruta_origen)}: {e}")

        msg = f"Renombrados correctamente en disco: {renombrados}/{len(candidatos)}."
        if errores:
            msg += f"\n\nErrores ({len(errores)}):\n" + "\n".join(errores[:10])
        msg += "\n\nRecuerda ejecutar 'Escanear archivos de biblioteca' en Emby y Jellyfin."
        messagebox.showinfo("Renombrado finalizado", msg)
        self.iniciar_analisis()

    def exportar_csv(self):
        archivo = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("Archivo CSV", "*.csv")],
            initialfile="auditoria_metadatos.csv"
        )
        if not archivo:
            return
        with open(archivo, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["categoria", "tipo", "archivo", "emby", "jellyfin", "razon", "sugerencia", "info_metraje", "ruta", "emby_ids", "jf_ids"]
            )
            writer.writeheader()
            writer.writerows(self.discrepancias)
        messagebox.showinfo("Exportado", "Lista guardada correctamente.")

