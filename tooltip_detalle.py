import tkinter as tk

class TooltipDetalleMixin:
    def _formatear_ficha_completa(self, item):
        es_anim, info_anim = self._es_ruta_animacion(item.get("ruta", ""))
        origen_txt = f"ANIMACIÓN ({info_anim})" if es_anim else (f"Disco '{info_anim}'" if info_anim else "Estándar")
        netflix_txt = item.get("netflix_info", "No analizado")
        return (
            f"Archivo/Carpeta : {item.get('archivo', '—')}  [{item.get('tipo', '?')} | {origen_txt}]\n"
            f"Ruta completa   : {item.get('ruta', '—')}\n"
            f"Años (D/E/JF/Px): Disco {item.get('anio_disco','—')} | Emby {item.get('anio_emby','—')} | JF {item.get('anio_jf','—')} | Plex {item.get('anio_plex','—')}\n"
            f"Episodios       : Disco {item.get('ep_disco','—')} | Emby {item.get('ep_emby','—')} | JF {item.get('ep_jf','—')} | Plex {item.get('ep_plex','—')}\n"
            f"Metraje y Tít.  : {item.get('info_metraje', '—')}\n"
            f"IDs y Netflix   : Emby {item.get('emby_ids','{}')} | JF {item.get('jf_ids','{}')} | Netflix: {netflix_txt}\n"
            f"Diagnóstico     : {item.get('razon', '—')}  -->  {item.get('sugerencia', '—')}"
        )

    def _on_tree_motion(self, event):
        row_id = self.tree.identify_row(event.y)
        if row_id != getattr(self, "_tooltip_last_row", None):
            self._ocultar_tooltip()
            self._tooltip_last_row = row_id
            if row_id:
                self._tooltip_after_id = self.parent.after(
                    550, lambda r=row_id, x=event.x_root, y=event.y_root: self._mostrar_tooltip(r, x, y)
                )

    def _mostrar_tooltip(self, row_id, x, y):
        if row_id not in self.tree.get_children():
            return
        item = self.discrepancias[int(row_id)]
        texto = self._formatear_ficha_completa(item)
        self._ocultar_tooltip()
        tw = tk.Toplevel(self.parent)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x + 18}+{y + 14}")
        lbl = tk.Label(
            tw, text=texto, justify=tk.LEFT, background="#ffffe1", foreground="#111111",
            relief=tk.SOLID, borderwidth=1, font=("Consolas", 8), padx=8, pady=6
        )
        lbl.pack()
        self._tooltip_win = tw

    def _ocultar_tooltip(self, event=None):
        if getattr(self, "_tooltip_after_id", None):
            self.parent.after_cancel(self._tooltip_after_id)
            self._tooltip_after_id = None
        if getattr(self, "_tooltip_win", None):
            self._tooltip_win.destroy()
            self._tooltip_win = None

    def mostrar_detalle(self, event):
        seleccion = self.tree.selection()
        if not seleccion:
            return
        item = self.discrepancias[int(seleccion)]
        texto = self._formatear_ficha_completa(item)
        self.txt_detalle.config(state=tk.NORMAL)
        self.txt_detalle.delete("1.0", tk.END)
        self.txt_detalle.insert(tk.END, texto)
        self.txt_detalle.config(state=tk.DISABLED)
