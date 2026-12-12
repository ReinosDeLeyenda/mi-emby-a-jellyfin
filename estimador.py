import time

class EstimadorTiempo:
    HITOS_BASE = [15, 30, 60, 120, 180, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200]

    def __init__(self, total_items, log_callback):
        self.total = max(total_items, 1)
        self.log = log_callback
        self.inicio = time.monotonic()
        self.indice_hito = 0
        self.siguiente_hito = self.HITOS_BASE[0]

    @staticmethod
    def formatear_duracion(segundos):
        segundos = int(max(0, round(segundos)))
        if segundos < 60:
            return f"{segundos}s"
        minutos, seg = divmod(segundos, 60)
        if minutos < 60:
            return f"{minutos}m {seg}s" if seg else f"{minutos}m"
        horas, mins = divmod(minutos, 60)
        return f"{horas}h {mins}m" if mins else f"{horas}h"

    def comprobar(self, procesados):
        if procesados <= 0 or procesados >= self.total:
            return
        transcurrido = time.monotonic() - self.inicio
        if transcurrido >= self.siguiente_hito:
            ritmo = transcurrido / procesados
            restante = ritmo * (self.total - procesados)
            pct = (procesados / self.total) * 100
            self.log(
                f"[TIEMPO ESTIMADO] Transcurrido: {self.formatear_duracion(transcurrido)} | "
                f"Progreso: {procesados}/{self.total} ({pct:.1f}%) | "
                f"Restante aprox.: {self.formatear_duracion(restante)}"
            )
            while transcurrido >= self.siguiente_hito:
                self.indice_hito += 1
                if self.indice_hito < len(self.HITOS_BASE):
                    self.siguiente_hito = self.HITOS_BASE[self.indice_hito]
                else:
                    self.siguiente_hito += 21600
