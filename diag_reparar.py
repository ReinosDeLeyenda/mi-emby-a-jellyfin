import threading
import tkinter as tk
from tkinter import messagebox
import requests
import settings
from estimador import EstimadorTiempo

class RepararMixin:
    def iniciar_autoreparacion(self):
        candidatos = [d for d in self.discrepancias if d["reparable"]]
        if not candidatos:
            return

        if not messagebox.askyesno(
            "Confirmar auto-reparación",
            f"Se van a inyectar los IDs de Emby en {len(candidatos)} elementos vacíos de Jellyfin y refrescar sus metadatos.\n\n¿Continuar?"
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
                f"✔ Reparados: {reparados} | ✖ Errores: {errores}"
            ))
            self.parent.after(0, self.iniciar_analisis)
        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Error", f"Fallo en auto-reparación:\n{e}"))
            self.parent.after(0, lambda: self.btn_analizar.config(state=tk.NORMAL))

