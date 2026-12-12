import os
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext

try:
    import cv2
    import numpy as np
    import easyocr
    HAS_VISION = True
except ImportError:
    HAS_VISION = False

class DetectorNetflixMixin:
    def _obtener_ocr_reader(self):
        if not getattr(self, "_ocr_reader", None):
            self._ocr_reader = easyocr.Reader(["en"], gpu=False)
        return self._ocr_reader

    def _tiene_rojo_netflix(self, frame):
        h, w, _ = frame.shape
        centro = frame[int(h * 0.3):int(h * 0.7), int(w * 0.3):int(w * 0.7)]
        hsv = cv2.cvtColor(centro, cv2.COLOR_BGR2HSV)
        mask1 = cv2.inRange(hsv, np.array((0, 150, 100)), np.array((10, 255, 255)))
        mask2 = cv2.inRange(hsv, np.array((170, 150, 100)), np.array((180, 255, 255)))
        mask = mask1 | mask2
        return ((np.count_nonzero(mask) / mask.size) * 100) > 1.5

    def _obtener_primer_video(self, ruta):
        exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
        if not ruta or not os.path.exists(ruta):
            return None
        if os.path.isfile(ruta):
            return ruta if os.path.splitext(ruta)[1].lower() in exts else None
        for raiz, _, ficheros in os.walk(ruta):
            for f in sorted(ficheros):
                if os.path.splitext(f)[1].lower() in exts:
                    return os.path.join(raiz, f)
        return None

    def _analizar_video_netflix(self, ruta_video, carpeta_capturas=None):
        cap = cv2.VideoCapture(ruta_video)
        if not cap.isOpened():
            return "ERROR: No se pudo abrir el vídeo"

        reader = self._obtener_ocr_reader()
        segundos = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5)
        es_ocr = False
        es_rojo = False
        textos = list()
        frame_guardado = None

        for seg in segundos:
            cap.set(cv2.CAP_PROP_POS_MSEC, seg * 1000)
            ret, frame = cap.read()
            if not ret or frame is None:
                continue

            if self._tiene_rojo_netflix(frame):
                es_rojo = True
                if frame_guardado is None:
                    frame_guardado = frame.copy()

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            for t in reader.readtext(gray, detail=0):
                txt = t.strip()
                if len(txt) > 2:
                    textos.append(f"[{seg}s]: {txt}")
                    if "netflix" in txt.lower():
                        es_ocr = True
                        frame_guardado = frame.copy()

            if es_ocr:
                break

        cap.release()

        if frame_guardado is not None and carpeta_capturas:
            os.makedirs(carpeta_capturas, exist_ok=True)
            img_name = os.path.splitext(os.path.basename(ruta_video))[0] + ".jpg"
            cv2.imwrite(os.path.join(carpeta_capturas, img_name), frame_guardado)

        if es_ocr:
            return "✔ CONFIRMADO NETFLIX (Logo texto detectado)"
        if es_rojo:
            return "⚠ PROBABLE NETFLIX (Animación roja 'N' detectada)"
        resumen = " | ".join(textos[:2]) if textos else "Sin logo/texto"
        return f"✖ NO parece Netflix ({resumen})"

    def iniciar_escaneo_netflix_carpeta(self):
        """Escanea automáticamente todos los elementos visibles actualmente en la tabla filtrada"""
        if not HAS_VISION:
            messagebox.showerror("Faltan librerías", "Instala las dependencias visuales:\npip install opencv-python numpy easyocr")
            return

        visibles_ids = self.tree.get_children()
        if not visibles_ids:
            messagebox.showinfo("Tabla vacía", "No hay elementos visibles en el filtro actual para analizar.")
            return

        items_a_revisar = [self.discrepancias[int(iid)] for iid in visibles_ids]
        filtro_actual = self.filtro_var.get()

        if not messagebox.askyesno(
            "Confirmar escaneo visual",
            f"Se analizarán los primeros 3.5s de los {len(items_a_revisar)} elementos visibles en el filtro:\n'{filtro_actual}'\n\n(Se comprobará la película o el primer episodio de cada serie). ¿Continuar?"
        ):
            return

        self._lanzar_hilo_netflix(items_a_revisar, filtro_actual)

    def comprobar_netflix_seleccion(self):
        """Escanea solo las filas seleccionadas con el ratón"""
        if not HAS_VISION:
            messagebox.showerror("Faltan librerías", "Instala las dependencias visuales:\npip install opencv-python numpy easyocr")
            return
        sel = self.tree.selection()
        if not sel:
            return
        items_a_revisar = [self.discrepancias[int(iid)] for iid in sel]
        self._lanzar_hilo_netflix(items_a_revisar, "Selección manual")

    def _lanzar_hilo_netflix(self, items_a_revisar, etiqueta_filtro):
        self.btn_analizar.config(state=tk.DISABLED)
        self.progress.config(mode="indeterminate")
        self.progress.start(10)
        self.status_var.set("Cargando motor OCR y preparando análisis visual...")
        threading.Thread(target=self._ejecutar_escaneo_netflix, args=(items_a_revisar, etiqueta_filtro), daemon=True).start()

    def _ejecutar_escaneo_netflix(self, items_a_revisar, etiqueta_filtro):
        try:
            total = len(items_a_revisar)
            self.parent.after(0, lambda: (
                self.progress.stop(),
                self.progress.config(mode="determinate", maximum=total, value=0)
            ))

            carpeta_capturas = os.path.join(os.path.dirname(os.path.abspath(__file__)), "capturas_netflix")
            lineas_netflix = list()
            lineas_resto = list()

            for idx, item in enumerate(items_a_revisar, start=1):
                titulo_disco = item.get("archivo", "Desconocido")
                ruta_item = item.get("ruta", "")
                self.parent.after(0, lambda v=idx, t=total, n=titulo_disco: (
                    self.progress.config(value=v),
                    self.status_var.set(f"Escaneando inicio [{v}/{t}]: {n}")
                ))

                primer_video = self._obtener_primer_video(ruta_item)
                if not primer_video:
                    lineas_resto.append(f"[{idx}/{total}] {titulo_disco}  -->  [Sin archivo de vídeo accesible]\n")
                    continue

                resultado = self._analizar_video_netflix(primer_video, carpeta_capturas)
                linea = f"[{idx}/{total}] {titulo_disco} ({os.path.basename(primer_video)})\n   --> {resultado}\n"
                if "CONFIRMADO NETFLIX" in resultado or "PROBABLE NETFLIX" in resultado:
                    lineas_netflix.append(linea)
                else:
                    lineas_resto.append(linea)

            def mostrar_ventana_resultados():
                win = tk.Toplevel(self.parent)
                win.title(f"Diagnóstico Netflix ({etiqueta_filtro}) - {len(lineas_netflix)} detectados de {total}")
                win.geometry("880x520")
                txt = scrolledtext.ScrolledText(win, font=("Consolas", 9))
                txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

                txt.insert(tk.END, f"=== DETECTADOS COMO NETFLIX ({len(lineas_netflix)}) ===\n\n")
                if lineas_netflix:
                    txt.insert(tk.END, "".join(lineas_netflix))
                else:
                    txt.insert(tk.END, "Ninguno de los elementos filtrados mostró logo o animación de Netflix.\n")

                txt.insert(tk.END, f"\n=== RESTO DE ELEMENTOS ANALIZADOS ({len(lineas_resto)}) ===\n\n")
                txt.insert(tk.END, "".join(lineas_resto))

                if os.path.exists(carpeta_capturas):
                    txt.insert(tk.END, f"\nCapturas guardadas en: {carpeta_capturas}\n")
                txt.config(state=tk.DISABLED)

            self.parent.after(0, mostrar_ventana_resultados)
            self.parent.after(0, lambda: self.status_var.set(f"Escaneo Netflix finalizado: {len(lineas_netflix)} detectados de {total}."))
        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Error en escaneo visual", str(e)))
            self.parent.after(0, lambda: self.status_var.set("Error en escaneo visual."))
        finally:
            self.parent.after(0, lambda: (
                self.progress.stop(),
                self.btn_analizar.config(state=tk.NORMAL)
            ))
