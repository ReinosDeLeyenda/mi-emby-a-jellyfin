import threading
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import requests
import settings

class TabComparadorLibs:
    def __init__(self, parent):
        self.parent = parent
        self.comparaciones = []
        self._construir_ui()

    def _construir_ui(self):
        header = ttk.Frame(self.parent, padding=(12, 10))
        header.pack(fill=tk.X)

        ttk.Label(
            header,
            text="Comparador de Bibliotecas y Proveedores (Emby vs Jellyfin)",
            font=("Segoe UI", 12, "bold")
        ).pack(side=tk.LEFT)

        self.btn_clonar = ttk.Button(
            header, text="⚡ Igualar Proveedores (Emby -> JF)", command=self.iniciar_sincronizacion, state=tk.DISABLED
        )
        self.btn_clonar.pack(side=tk.RIGHT, padx=(5, 0))

        self.btn_cargar = ttk.Button(
            header, text="↻ Analizar Bibliotecas", command=self.iniciar_analisis
        )
        self.btn_cargar.pack(side=tk.RIGHT)

        filter_frame = ttk.Frame(self.parent, padding=(12, 0, 12, 8))
        filter_frame.pack(fill=tk.X)

        ttk.Label(filter_frame, text="Filtrar:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        self.filtro_var = tk.StringVar(value="Todas")
        cb_filtro = ttk.Combobox(
            filter_frame,
            textvariable=self.filtro_var,
            values=["Todas", "Iguales (Verde)", "Con diferencias", "Faltan en JF"],
            state="readonly",
            width=20
        )
        cb_filtro.pack(side=tk.LEFT, padx=8)
        cb_filtro.bind("<<ComboboxSelected>>", lambda e: self._aplicar_filtro())

        tk.Label(filter_frame, text="  ✔ Igual / Equivalente  ", bg="#d4edda", fg="#155724", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=6)
        tk.Label(filter_frame, text="  ⚠ Diferente  ", bg="#fff3cd", fg="#856404", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=4)
        tk.Label(filter_frame, text="  ✖ Falta en JF  ", bg="#f8d7da", fg="#721c24", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=4)

        table_frame = ttk.Frame(self.parent, padding=(10, 0, 10, 8))
        table_frame.pack(fill=tk.BOTH, expand=True)

        cols = ("biblioteca", "tipo", "emby_prov", "jf_prov", "estado")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="extended")

        self.tree.tag_configure("igual", background="#d4edda", foreground="#155724")
        self.tree.tag_configure("distinta", background="#fff3cd", foreground="#856404")
        self.tree.tag_configure("falta", background="#f8d7da", foreground="#721c24")

        for col, txt, w, anc in [
            ("biblioteca", "Biblioteca", 170, tk.W),
            ("tipo", "Tipo", 85, tk.CENTER),
            ("emby_prov", "Proveedores en Emby (Orden)", 255, tk.W),
            ("jf_prov", "Proveedores en Jellyfin (Orden)", 255, tk.W),
            ("estado", "Diagnóstico", 215, tk.W),
        ]:
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor=anc)

        scroll_y = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self.mostrar_detalle)

        detail_frame = ttk.LabelFrame(self.parent, text="Detalle completo de proveedores e idioma", padding=8)
        detail_frame.pack(fill=tk.X, padx=10, pady=(0, 10))

        self.txt_detalle = scrolledtext.ScrolledText(detail_frame, height=6, state=tk.DISABLED, font=("Consolas", 9), bg="#f4f4f4")
        self.txt_detalle.pack(fill=tk.X)

        self.status_var = tk.StringVar(value="Pulsa 'Analizar Bibliotecas' para comparar los scrapers.")
        ttk.Label(self.parent, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(10, 4)).pack(fill=tk.X)

    def iniciar_analisis(self):
        self.btn_cargar.config(state=tk.DISABLED)
        self.btn_clonar.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.status_var.set("Leyendo configuración de bibliotecas en Emby y Jellyfin...")
        threading.Thread(target=self._ejecutar_analisis, daemon=True).start()
    def _extraer_mapa_fetchers(self, lib_options):
        mapa = {}
        resumen = []
        detalle = []
        for t in lib_options.get("TypeOptions", []):
            tipo_item = t.get("Type", "")
            fetchers = t.get("MetadataFetchers", [])
            if fetchers:
                mapa[tipo_item] = fetchers
                resumen.append(f"{tipo_item}: {', '.join(fetchers)}")
                detalle.append(f"  - {tipo_item}: {' > '.join(fetchers)}")
        return mapa, " | ".join(resumen) or "Sin proveedores", "\n".join(detalle) or "  (Ninguno)"

    def _son_equivalentes(self, e_mapa, j_mapa):
        if not e_mapa and not j_mapa:
            return True
        for tipo, e_list in e_mapa.items():
            if not e_list:
                continue
            j_list = [f for f in j_mapa.get(tipo, []) if f != "Missing Episode Fetcher"]
            if not j_list or j_list[0] != e_list[0]:
                return False
            for f in e_list:
                if f not in j_list:
                    return False
        return True

    def _ejecutar_analisis(self):
        try:
            r_e = requests.get(f"{settings.EMBY_BASE}/Library/VirtualFolders", headers=settings.EMBY_HEADERS, timeout=15)
            r_e.raise_for_status()
            emby_libs = r_e.json()

            r_j = requests.get(f"{settings.JELLYFIN_BASE}/Library/VirtualFolders", headers=settings.JF_HEADERS, timeout=15)
            r_j.raise_for_status()
            jf_libs = r_j.json()

            jf_by_name = {lib["Name"].lower(): lib for lib in jf_libs}
            jf_by_path = {loc.lower(): lib for lib in jf_libs for loc in lib.get("Locations", [])}

            resultados = []
            for e_lib in emby_libs:
                if e_lib.get("CollectionType", "").lower() in ("playlists", "boxsets"):
                    continue
                nombre = e_lib.get("Name", "Sin nombre")
                e_locs = [l.lower() for l in e_lib.get("Locations", [])]
                j_lib = jf_by_name.get(nombre.lower()) or next((jf_by_path[l] for l in e_locs if l in jf_by_path), None)

                e_opts = e_lib.get("LibraryOptions", {})
                e_mapa, e_res, e_det = self._extraer_mapa_fetchers(e_opts)
                e_lang = e_opts.get("PreferredMetadataLanguage") or "auto"

                if not j_lib:
                    resultados.append({
                        "tag": "falta",
                        "nombre": nombre,
                        "tipo": e_lib.get("CollectionType", "mixto"),
                        "emby_res": e_res,
                        "jf_res": "— No existe en Jellyfin —",
                        "estado": "✖ Falta biblioteca en JF",
                        "detalle": f"EMBY ({nombre} | Idioma: {e_lang}):\n{e_det}\n\nJELLYFIN:\n  No encontrada.",
                        "e_lib": e_lib,
                        "j_lib": None
                    })
                    continue

                j_opts = j_lib.get("LibraryOptions", {})
                j_mapa, j_res, j_det = self._extraer_mapa_fetchers(j_opts)
                j_lang = j_opts.get("PreferredMetadataLanguage") or "auto"

                equivalentes = self._son_equivalentes(e_mapa, j_mapa)

                if equivalentes and e_lang == j_lang:
                    tag = "igual"
                    estado = "✔ Igual (Misma prioridad)"
                elif equivalentes and e_lang != j_lang:
                    tag = "distinta"
                    estado = f"⚠ Idioma distinto ({e_lang} vs {j_lang})"
                elif "TheTVDB" in e_res and "TheTVDB" not in j_res:
                    tag = "distinta"
                    estado = "⚠ Falta TheTVDB en JF"
                else:
                    tag = "distinta"
                    estado = "⚠ Prioridad/Scrapers distintos"

                resultados.append({
                    "tag": tag,
                    "nombre": nombre if nombre == j_lib["Name"] else f"{nombre} / {j_lib['Name']}",
                    "tipo": j_lib.get("CollectionType", "mixto"),
                    "emby_res": e_res,
                    "jf_res": j_res,
                    "estado": estado,
                    "detalle": (
                        f"EMBY ({e_lib['Name']} | Idioma: {e_lang}):\n{e_det}\n\n"
                        f"JELLYFIN ({j_lib['Name']} | Idioma: {j_lang}):\n{j_det}"
                    ),
                    "e_lib": e_lib,
                    "j_lib": j_lib
                })

            self.comparaciones = resultados
            self.parent.after(0, self._finalizar_analisis)
        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Error", f"No se pudieron leer las bibliotecas:\n{e}"))
        finally:
            self.parent.after(0, lambda: self.btn_cargar.config(state=tk.NORMAL))

    def _finalizar_analisis(self):
        self._aplicar_filtro()
        if any(c["j_lib"] for c in self.comparaciones):
            self.btn_clonar.config(state=tk.NORMAL)

    def _aplicar_filtro(self):
        self.tree.delete(*self.tree.get_children())
        filtro = self.filtro_var.get()
        iguales = sum(1 for c in self.comparaciones if c["tag"] == "igual")
        distintas = sum(1 for c in self.comparaciones if c["tag"] == "distinta")
        faltan = sum(1 for c in self.comparaciones if c["tag"] == "falta")

        for idx, c in enumerate(self.comparaciones):
            if filtro == "Iguales (Verde)" and c["tag"] != "igual":
                continue
            if filtro == "Con diferencias" and c["tag"] != "distinta":
                continue
            if filtro == "Faltan en JF" and c["tag"] != "falta":
                continue
            self.tree.insert("", tk.END, iid=str(idx), values=(
                c["nombre"], c["tipo"], c["emby_res"], c["jf_res"], c["estado"]
            ), tags=(c["tag"],))

        self.status_var.set(f"Total: {len(self.comparaciones)} | ✔ Iguales: {iguales} | ⚠ Diferentes: {distintas} | ✖ Faltan: {faltan}")

    def mostrar_detalle(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        item = self.comparaciones[int(sel[0])]
        self.txt_detalle.config(state=tk.NORMAL)
        self.txt_detalle.delete("1.0", tk.END)
        self.txt_detalle.insert(tk.END, item["detalle"])
        self.txt_detalle.config(state=tk.DISABLED)

    def iniciar_sincronizacion(self):
        sel = self.tree.selection()
        objetivos = [self.comparaciones[int(i)] for i in sel] if sel else [c for c in self.comparaciones if c["tag"] == "distinta"]
        objetivos = [o for o in objetivos if o["j_lib"] is not None]

        if not objetivos:
            messagebox.showinfo("Todo igualado", "No hay bibliotecas diferentes pendientes de igualar.")
            return

        alcance = "las bibliotecas seleccionadas" if sel else f"las {len(objetivos)} bibliotecas diferentes"
        if not messagebox.askyesno(
            "Confirmar clonado de proveedores",
            f"Se copiará el orden de proveedores de metadatos e idioma desde Emby hacia Jellyfin en {alcance}.\n\n¿Continuar?"
        ):
            return

        self.btn_clonar.config(state=tk.DISABLED)
        threading.Thread(target=self._ejecutar_clonado, args=(objetivos,), daemon=True).start()

    def _ejecutar_clonado(self, objetivos):
        aplicadas = 0
        for obj in objetivos:
            try:
                e_opts = obj["e_lib"].get("LibraryOptions", {})
                j_lib = obj["j_lib"]
                j_opts = j_lib.get("LibraryOptions", {})

                j_opts["PreferredMetadataLanguage"] = e_opts.get("PreferredMetadataLanguage", j_opts.get("PreferredMetadataLanguage"))
                j_opts["MetadataCountryCode"] = e_opts.get("MetadataCountryCode", j_opts.get("MetadataCountryCode"))

                e_types = {t["Type"]: t for t in e_opts.get("TypeOptions", [])}
                for jt in j_opts.get("TypeOptions", []):
                    et = e_types.get(jt["Type"])
                    if et:
                        jt["MetadataFetchers"] = et.get("MetadataFetchers", jt.get("MetadataFetchers", []))
                        jt["MetadataFetcherOrder"] = et.get("MetadataFetcherOrder", jt.get("MetadataFetcherOrder", []))

                payload = {"Id": j_lib["ItemId"], "LibraryOptions": j_opts}
                r = requests.post(
                    f"{settings.JELLYFIN_BASE}/Library/VirtualFolders/LibraryOptions",
                    json=payload,
                    headers=settings.JF_HEADERS,
                    timeout=15
                )
                r.raise_for_status()
                aplicadas += 1
            except Exception:
                pass

        self.parent.after(0, lambda: messagebox.showinfo("Completado", f"Proveedores e idioma sincronizados en {aplicadas}/{len(objetivos)} bibliotecas."))
        self.parent.after(0, self.iniciar_analisis)