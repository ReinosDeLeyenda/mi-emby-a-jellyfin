import threading
import tkinter as tk
from tkinter import ttk, messagebox
import xml.etree.ElementTree as ET
import requests
import settings

class TabVisorCuentas:
    def __init__(self, parent):
        self.parent = parent
        self.jf_users_raw = []
        self.todas_filas = []
        self._construir_ui()

    def _construir_ui(self):
        header = ttk.Frame(self.parent, padding=(12, 10))
        header.pack(fill=tk.X)

        ttk.Label(
            header,
            text="Visor Global de Cuentas (Jellyfin / Emby / Plex)",
            font=("Segoe UI", 12, "bold")
        ).pack(side=tk.LEFT)

        self.btn_bloquear = ttk.Button(
            header, text="🔒 Bloquear Borrado en Jellyfin", command=self.bloquear_borrado_masivo, state=tk.DISABLED
        )
        self.btn_bloquear.pack(side=tk.RIGHT, padx=(5, 0))

        self.btn_refrescar = ttk.Button(
            header, text="↻ Cargar los 3 Servidores", command=self.iniciar_carga
        )
        self.btn_refrescar.pack(side=tk.RIGHT)

        filter_frame = ttk.Frame(self.parent, padding=(12, 0, 12, 8))
        filter_frame.pack(fill=tk.X)

        ttk.Label(filter_frame, text="Filtrar por servidor:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        self.filtro_var = tk.StringVar(value="Todos")
        cb_filtro = ttk.Combobox(
            filter_frame,
            textvariable=self.filtro_var,
            values=["Todos", "Jellyfin", "Emby", "Plex"],
            state="readonly",
            width=15
        )
        cb_filtro.pack(side=tk.LEFT, padx=8)
        cb_filtro.bind("<<ComboboxSelected>>", lambda e: self._aplicar_filtro())

        table_frame = ttk.Frame(self.parent, padding=(10, 0, 10, 10))
        table_frame.pack(fill=tk.BOTH, expand=True)

        cols = ("servidor", "nombre", "rol", "borrado", "bibliotecas", "detalle", "estado")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")

        for col, txt, w, anc in [
            ("servidor", "Servidor", 95, tk.CENTER),
            ("nombre", "Usuario", 175, tk.W),
            ("rol", "Rol / Tipo", 130, tk.CENTER),
            ("borrado", "Permiso Borrar", 125, tk.CENTER),
            ("bibliotecas", "Bibliotecas", 135, tk.CENTER),
            ("detalle", "Email / ID", 200, tk.W),
            ("estado", "Estado", 105, tk.CENTER),
        ]:
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor=anc)

        scroll_y = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        settings.habilitar_orden_treeview(self.tree)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)

        self.status_var = tk.StringVar(value="Pulsa 'Cargar los 3 Servidores' para auditar todas las cuentas.")
        ttk.Label(
            self.parent, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(10, 4)
        ).pack(fill=tk.X)

    def iniciar_carga(self):
        self.btn_refrescar.config(state=tk.DISABLED)
        self.btn_bloquear.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.status_var.set("Consultando cuentas en Jellyfin, Emby y Plex...")
        threading.Thread(target=self._cargar_cuentas, daemon=True).start()
    def _cargar_cuentas(self):
        filas = []
        errores = []

        if settings.JELLYFIN_BASE and settings.JELLYFIN_KEY:
            try:
                r_jf = requests.get(f"{settings.JELLYFIN_BASE}/Users", headers=settings.JF_HEADERS, timeout=15)
                r_jf.raise_for_status()
                self.jf_users_raw = r_jf.json()
                for u in self.jf_users_raw:
                    pol = u.get("Policy", {})
                    es_admin = pol.get("IsAdministrator", False)
                    puede_borrar = pol.get("EnableContentDeletion", False) or len(pol.get("EnableContentDeletionFromFolders", [])) > 0
                    todas_libs = pol.get("EnableAllFolders", False)
                    num_libs = len(pol.get("EnabledFolders", []))
                    deshab = pol.get("IsDisabled", False)
                    filas.append((
                        "Jellyfin",
                        u["Name"],
                        "Administrador" if es_admin else "Usuario",
                        "⚠ PERMITIDO" if puede_borrar else "✔ Bloqueado",
                        "Todas" if todas_libs else f"{num_libs} asignadas",
                        f"ID: {u['Id'][:12]}...",
                        "Deshabilitada" if deshab else "Activa"
                    ))
            except Exception as e:
                errores.append(f"Jellyfin: {e}")

        if settings.EMBY_BASE and settings.EMBY_KEY:
            try:
                r_e = requests.get(f"{settings.EMBY_BASE}/Users", headers=settings.EMBY_HEADERS, timeout=15)
                r_e.raise_for_status()
                for u in r_e.json():
                    pol = u.get("Policy", {})
                    es_admin = pol.get("IsAdministrator", False)
                    puede_borrar = pol.get("EnableContentDeletion", False) or len(pol.get("EnableContentDeletionFromFolders", [])) > 0
                    todas_libs = pol.get("EnableAllFolders", False)
                    num_libs = len(pol.get("EnabledFolders", []))
                    deshab = pol.get("IsDisabled", False)
                    filas.append((
                        "Emby",
                        u["Name"],
                        "Administrador" if es_admin else "Usuario",
                        "⚠ PERMITIDO" if puede_borrar else "✔ Bloqueado",
                        "Todas" if todas_libs else f"{num_libs} asignadas",
                        f"ID: {u['Id'][:12]}...",
                        "Deshabilitada" if deshab else "Activa"
                    ))
            except Exception as e:
                errores.append(f"Emby: {e}")

        if settings.PLEX_TOKEN:
            try:
                headers = {"X-Plex-Token": settings.PLEX_TOKEN, "Accept": "application/json"}
                vistos_plex = set()

                r_h = requests.get("https://plex.tv", headers=headers, timeout=15)
                if r_h.status_code == 200:
                    for u in r_h.json().get("users", []):
                        nom = u.get("title") or u.get("username") or f"User_{u.get('id')}"
                        vistos_plex.add(nom.lower())
                        es_admin = u.get("admin", False)
                        filas.append((
                            "Plex",
                            nom,
                            "Admin Plex" if es_admin else "Plex Home",
                            "Solo Admin" if es_admin else "✔ Sin acceso",
                            "Según servidor",
                            u.get("email") or "Perfil gestionado",
                            "Activa"
                        ))

                r_f = requests.get("https://plex.tv", headers={"X-Plex-Token": settings.PLEX_TOKEN}, timeout=15)
                if r_f.status_code == 200:
                    for el in ET.fromstring(r_f.text).findall("User"):
                        nom = el.attrib.get("title") or el.attrib.get("username")
                        if nom and nom.lower() not in vistos_plex:
                            vistos_plex.add(nom.lower())
                            num_srv = len(el.findall("Server"))
                            filas.append((
                                "Plex",
                                nom,
                                "Amigo / Compartido",
                                "✔ Sin acceso",
                                f"{num_srv} serv. comp.",
                                el.attrib.get("email", "N/A"),
                                "Activa"
                            ))
            except Exception as e:
                errores.append(f"Plex: {e}")

        self.todas_filas = filas
        self.parent.after(0, self._finalizar_carga, errores)

    def _finalizar_carga(self, errores):
        self._aplicar_filtro()
        if self.jf_users_raw:
            self.btn_bloquear.config(state=tk.NORMAL)
        self.btn_refrescar.config(state=tk.NORMAL)

        if errores:
            messagebox.showwarning("Avisos de conexión", "Algunos servidores no respondieron:\n" + "\n".join(errores))

    def _aplicar_filtro(self):
        self.tree.delete(*self.tree.get_children())
        filtro = self.filtro_var.get()
        visibles = [f for f in self.todas_filas if filtro == "Todos" or f[0] == filtro]
        for idx, fila in enumerate(visibles):
            self.tree.insert("", tk.END, iid=str(idx), values=fila)
        self.status_var.set(f"Mostrando {len(visibles)} de {len(self.todas_filas)} cuentas totales (Filtro: {filtro}).")

    def bloquear_borrado_masivo(self):
        if not messagebox.askyesno(
            "Confirmar seguridad en Jellyfin",
            "¿Desactivar el permiso de borrar archivos para TODOS los usuarios no administradores de Jellyfin?"
        ):
            return
        self.btn_bloquear.config(state=tk.DISABLED)
        threading.Thread(target=self._ejecutar_bloqueo, daemon=True).start()

    def _ejecutar_bloqueo(self):
        actualizados = 0
        for u in self.jf_users_raw:
            pol = u.get("Policy", {})
            if pol.get("IsAdministrator", False):
                continue
            if pol.get("EnableContentDeletion", False) or pol.get("EnableContentDeletionFromFolders"):
                pol["EnableContentDeletion"] = False
                pol["EnableContentDeletionFromFolders"] = []
                try:
                    r = requests.post(
                        f"{settings.JELLYFIN_BASE}/Users/{u['Id']}/Policy",
                        json=pol,
                        headers=settings.JF_HEADERS,
                        timeout=15
                    )
                    r.raise_for_status()
                    actualizados += 1
                except Exception:
                    pass
        self.parent.after(0, lambda: messagebox.showinfo("Seguridad aplicada", f"Se bloqueó el borrado en {actualizados} cuentas de Jellyfin."))
        self.parent.after(0, self.iniciar_carga)