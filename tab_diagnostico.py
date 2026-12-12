import os
import re
import csv
import difflib
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import requests
import settings
from estimador import EstimadorTiempo

def similitud(a, b):
    a_clean = re.sub(r"[\(\[\{].*?[\)\]\}]|[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ ]", " ", a.lower())
    b_clean = re.sub(r"[\(\[\{].*?[\)\]\}]|[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ ]", " ", b.lower())
    a_clean = " ".join(a_clean.split())
    b_clean = " ".join(b_clean.split())
    if not a_clean or not b_clean:
        return 0.0
    return difflib.SequenceMatcher(None, a_clean, b_clean).ratio()

class TabDiagnostico:
    def __init__(self, parent):
        self.parent = parent
        self.discrepancias = []
        self._construir_ui()

    def _construir_ui(self):
        top_frame = ttk.Frame(self.parent, padding=10)
        top_frame.pack(fill=tk.X)

        ttk.Label(
            top_frame,
            text="Auditoría Cruzada de Metadatos (Emby vs Jellyfin vs Archivo)",
            font=("Segoe UI", 10, "bold")
        ).pack(side=tk.LEFT)

        self.btn_exportar = ttk.Button(
            top_frame, text="Exportar CSV", command=self.exportar_csv, state=tk.DISABLED
        )
        self.btn_exportar.pack(side=tk.RIGHT, padx=(5, 0))

        self.btn_reparar = ttk.Button(
            top_frame, text="⚡ Auto-reparar Vacíos (desde Emby)", command=self.iniciar_autoreparacion, state=tk.DISABLED
        )
        self.btn_reparar.pack(side=tk.RIGHT, padx=(5, 0))

        self.btn_analizar = ttk.Button(
            top_frame, text="▶ Analizar Bibliotecas", command=self.iniciar_analisis
        )
        self.btn_analizar.pack(side=tk.RIGHT)

        filter_frame = ttk.Frame(self.parent, padding=(10, 0, 10, 6))
        filter_frame.pack(fill=tk.X)

        ttk.Label(filter_frame, text="Filtrar diagnóstico:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        self.filtro_var = tk.StringVar(value="Todos")
        cb_filtro = ttk.Combobox(
            filter_frame,
            textvariable=self.filtro_var,
            values=[
                "Todos",
                "Falso positivo en EMBY",
                "Falso positivo en JELLYFIN",
                "Jellyfin sin IDs (sin escanear)",
                "Ambos dudosos / Revisar"
            ],
            state="readonly",
            width=30
        )
        cb_filtro.pack(side=tk.LEFT, padx=8)
        cb_filtro.bind("<<ComboboxSelected>>", lambda e: self._aplicar_filtro())

        self.progress = ttk.Progressbar(self.parent, mode="indeterminate")
        self.progress.pack(fill=tk.X, padx=10)

        table_frame = ttk.Frame(self.parent, padding=10)
        table_frame.pack(fill=tk.BOTH, expand=True)

        columnas = ("tipo", "archivo", "emby", "jellyfin", "razon", "sugerencia")
        self.tree = ttk.Treeview(table_frame, columns=columnas, show="headings", selectmode="browse")

        for col, txt, w in [
            ("tipo", "Tipo", 60),
            ("archivo", "Nombre Real (Disco)", 190),
            ("emby", "Título en Emby", 185),
            ("jellyfin", "Título en Jellyfin", 185),
            ("razon", "Diagnóstico", 200),
            ("sugerencia", "Acción Recomendada", 230),
        ]:
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor=tk.CENTER if col == "tipo" else tk.W)

        scroll_y = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self.mostrar_detalle)

        detail_frame = ttk.LabelFrame(self.parent, text="Detalle del elemento seleccionado", padding=10)
        detail_frame.pack(fill=tk.X, padx=10, pady=(0, 10))

        self.txt_detalle = tk.Text(detail_frame, height=4, wrap=tk.WORD, state=tk.DISABLED, bg="#f4f4f4")
        self.txt_detalle.pack(fill=tk.X)

        self.status_var = tk.StringVar(value="Listo. Pulsa 'Analizar Bibliotecas' para comenzar.")
        ttk.Label(
            self.parent, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(10, 3)
        ).pack(fill=tk.X)

    def iniciar_analisis(self):
        self.btn_analizar.config(state=tk.DISABLED)
        self.btn_exportar.config(state=tk.DISABLED)
        self.btn_reparar.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.progress.config(mode="indeterminate")
        self.progress.start(10)
        self.status_var.set("Consultando APIs de Emby y Jellyfin...")
        threading.Thread(target=self._ejecutar_comparacion, daemon=True).start()
    def _get_items(self, base_url, headers):
        params = {
            "Recursive": "true",
            "IncludeItemTypes": "Movie,Series",
            "Fields": "Path,ProviderIds"
        }
        res = requests.get(f"{base_url}/Items", params=params, headers=headers, timeout=40)
        res.raise_for_status()
        return res.json().get("Items", [])

    def _ejecutar_comparacion(self):
        try:
            emby_items = self._get_items(settings.EMBY_BASE, settings.EMBY_HEADERS)
            jf_items = self._get_items(settings.JELLYFIN_BASE, settings.JF_HEADERS)

            jf_by_path = {item.get("Path"): item for item in jf_items if item.get("Path")}
            resultados = []

            for e_item in emby_items:
                path = e_item.get("Path")
                if not path or path not in jf_by_path:
                    continue

                j_item = jf_by_path[path]
                e_ids = e_item.get("ProviderIds", {})
                j_ids = j_item.get("ProviderIds", {})

                sin_identificar = not j_ids
                id_distinto = (
                    (e_ids.get("Tmdb") and j_ids.get("Tmdb") and e_ids.get("Tmdb") != j_ids.get("Tmdb")) or
                    (e_ids.get("Imdb") and j_ids.get("Imdb") and e_ids.get("Imdb") != j_ids.get("Imdb"))
                )

                if sin_identificar or id_distinto:
                    nombre_real = os.path.splitext(os.path.basename(path))[0]
                    e_name = e_item.get("Name", "")
                    j_name = j_item.get("Name", "")

                    sim_emby = similitud(nombre_real, e_name)
                    sim_jf = similitud(nombre_real, j_name)
                    reparable = False

                    if sim_emby < 0.45 and sim_jf >= 0.65:
                        categoria = "Falso positivo en EMBY"
                        razon = "⚠ Falso positivo en EMBY (Jellyfin acertó)."
                        sugerencia = f"Corregir en EMBY (Jellyfin está bien: '{j_name}')"
                    elif sin_identificar:
                        categoria = "Jellyfin sin IDs (sin escanear)"
                        razon = "Jellyfin sin IDs externos asignados."
                        if sim_emby >= 0.60 and e_ids:
                            reparable = True
                            sugerencia = f"Listo para auto-reparar desde Emby ({e_ids})"
                        else:
                            sugerencia = "Revisar scrapers o identificar manualmente"
                    elif sim_jf < 0.45 and sim_emby >= 0.65:
                        categoria = "Falso positivo en JELLYFIN"
                        razon = "Falso positivo en JELLYFIN (Emby acertó)."
                        if "Tmdb" in e_ids:
                            sugerencia = f"Renombrar a: {e_name} [tmdbid-{e_ids['Tmdb']}]"
                        else:
                            sugerencia = f"Identificar en Jellyfin como '{e_name}'"
                    else:
                        categoria = "Ambos dudosos / Revisar"
                        razon = "IDs distintos y títulos ambiguos."
                        sugerencia = "Identificar manualmente en ambos servidores"

                    resultados.append({
                        "categoria": categoria,
                        "tipo": e_item.get("Type"),
                        "archivo": nombre_real,
                        "emby": f"{e_name} ({e_item.get('ProductionYear', '')})".replace(" ()", ""),
                        "jellyfin": f"{j_name} ({j_item.get('ProductionYear', '')})".replace(" ()", ""),
                        "ruta": path,
                        "emby_ids": str(e_ids),
                        "jf_ids": str(j_ids),
                        "razon": razon,
                        "sugerencia": sugerencia,
                        "jf_id": j_item.get("Id"),
                        "raw_emby_ids": e_ids,
                        "reparable": reparable
                    })

            self.parent.after(0, self._finalizar_analisis, resultados, None)
        except Exception as e:
            self.parent.after(0, self._finalizar_analisis, [], str(e))

    def _finalizar_analisis(self, resultados, error):
        self.progress.stop()
        self.btn_analizar.config(state=tk.NORMAL)

        if error:
            self.status_var.set("Error durante el análisis.")
            messagebox.showerror("Error", f"No se pudo conectar:\n{error}")
            return

        self.discrepancias = resultados
        self._aplicar_filtro()
        if resultados:
            self.btn_exportar.config(state=tk.NORMAL)

        reparables = sum(1 for d in resultados if d["reparable"])
        if reparables > 0:
            self.btn_reparar.config(state=tk.NORMAL)
            self.status_var.set(
                f"Análisis completado: {len(resultados)} discrepancias ({reparables} auto-reparables desde Emby)."
            )
    def iniciar_autoreparacion(self):
        candidatos = [d for d in self.discrepancias if d["reparable"]]
        if not candidatos:
            messagebox.showinfo("Nada que reparar", "No hay elementos vacíos con coincidencia segura desde Emby.")
            return

        if not messagebox.askyesno(
            "Confirmar auto-reparación",
            f"Se van a inyectar los IDs de Emby en {len(candidatos)} elementos vacíos de Jellyfin "
            f"(solo aquellos cuyo título en Emby coincide con el nombre real en disco) y se lanzará "
            f"la descarga de sus carátulas y metadatos.\n\n¿Continuar?"
        ):
            return

        self.btn_reparar.config(state=tk.DISABLED)
        self.btn_analizar.config(state=tk.DISABLED)
        self.progress.config(mode="determinate", maximum=len(candidatos), value=0)
        threading.Thread(target=self._ejecutar_autoreparacion, args=(candidatos,), daemon=True).start()

    def _ejecutar_autoreparacion(self, candidatos):
        try:
            r_users = requests.get(f"{settings.JELLYFIN_BASE}/Users", headers=settings.JF_HEADERS, timeout=15)
            r_users.raise_for_status()
            admin_id = next((u["Id"] for u in r_users.json() if u.get("Policy", {}).get("IsAdministrator")), None)
            if not admin_id:
                raise RuntimeError("No se encontró un usuario administrador en Jellyfin.")

            total = len(candidatos)
            estimador = EstimadorTiempo(total, lambda msg: self.parent.after(0, lambda: self.status_var.set(msg)))
            reparados = 0
            errores = 0

            for idx, item in enumerate(candidatos, start=1):
                jf_item_id = item["jf_id"]
                try:
                    r_get = requests.get(
                        f"{settings.JELLYFIN_BASE}/Users/{admin_id}/Items/{jf_item_id}",
                        headers=settings.JF_HEADERS,
                        timeout=15
                    )
                    r_get.raise_for_status()
                    payload = r_get.json()

                    pids = payload.get("ProviderIds", {})
                    pids.update(item["raw_emby_ids"])
                    payload["ProviderIds"] = pids

                    r_post = requests.post(
                        f"{settings.JELLYFIN_BASE}/Items/{jf_item_id}",
                        json=payload,
                        headers=settings.JF_HEADERS,
                        timeout=15
                    )
                    r_post.raise_for_status()

                    requests.post(
                        f"{settings.JELLYFIN_BASE}/Items/{jf_item_id}/Refresh",
                        params={
                            "Recursive": "true",
                            "ImageRefreshMode": "Default",
                            "MetadataRefreshMode": "Default",
                            "ReplaceAllMetadata": "false",
                            "ReplaceAllImages": "false"
                        },
                        headers=settings.JF_HEADERS,
                        timeout=15
                    )
                    reparados += 1
                except Exception:
                    errores += 1

                estimador.comprobar(idx)
                self.parent.after(0, lambda v=idx, t=total, r=reparados: (
                    self.progress.config(value=v),
                    self.status_var.set(f"Auto-reparando: {v}/{t} procesados ({r} reparados)...")
                ))

            self.parent.after(0, lambda: messagebox.showinfo(
                "Auto-reparación completada",
                f"Proceso finalizado:\n\n"
                f"✔ Elementos reparados y puestos a refrescar: {reparados}\n"
                f"✖ Errores: {errores}\n\n"
                f"Jellyfin descargará las carátulas y episodios en segundo plano."
            ))
            self.parent.after(0, self.iniciar_analisis)
        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Error", f"Fallo en auto-reparación:\n{e}"))
            self.parent.after(0, lambda: self.btn_analizar.config(state=tk.NORMAL))

    def _aplicar_filtro(self):
        self.tree.delete(*self.tree.get_children())
        filtro = self.filtro_var.get()
        for idx, d in enumerate(self.discrepancias):
            if filtro == "Todos" or d["categoria"] == filtro:
                self.tree.insert("", tk.END, iid=str(idx), values=(
                    d["tipo"], d["archivo"], d["emby"], d["jellyfin"], d["razon"], d["sugerencia"]
                ))
        visibles = len(self.tree.get_children())
        self.status_var.set(f"Mostrando {visibles} de {len(self.discrepancias)} discrepancias (Filtro: {filtro}).")

    def mostrar_detalle(self, event):
        seleccion = self.tree.selection()
        if not seleccion:
            return
        item = self.discrepancias[int(seleccion[0])]
        texto = (
            f"Ruta en disco:  {item['ruta']}\n"
            f"IDs en Emby:    {item['emby_ids']}   |   IDs en Jellyfin: {item['jf_ids']}\n"
            f"Acción:         {item['sugerencia']}"
        )
        self.txt_detalle.config(state=tk.NORMAL)
        self.txt_detalle.delete("1.0", tk.END)
        self.txt_detalle.insert(tk.END, texto)
        self.txt_detalle.config(state=tk.DISABLED)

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
                fieldnames=["categoria", "tipo", "archivo", "emby", "jellyfin", "razon", "sugerencia", "ruta", "emby_ids", "jf_ids"]
            )
            writer.writeheader()
            writer.writerows(self.discrepancias)
        messagebox.showinfo("Exportado", "Lista guardada correctamente.")