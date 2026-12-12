# Emby to Jellyfin Migrator

Herramienta en Python para migrar cuentas de usuario y su historial de reproducción (vistos, progreso actual y favoritos) desde **Emby** hacia **Jellyfin**.

## Características

- Crea automáticamente en Jellyfin los usuarios que existan en Emby (con una contraseña temporal configurable).
- Empareja películas y episodios entre ambos servidores mediante identificadores externos (**TMDB**, **IMDb**, **TVDB**), evitando problemas por IDs internos distintos.
- Migra el estado de visto, el punto exacto de reproducción (`PlaybackPositionTicks`) y los favoritos.
- Es seguro ante reejecuciones: si un usuario ya existe en Jellyfin, actualiza su historial sin duplicarlo.

## Limitaciones conocidas

- **Contraseñas:** Por seguridad, las APIs no exponen las contraseñas originales. Los usuarios nuevos reciben `TEMP_PASSWORD` y deberán cambiarla tras iniciar sesión o recibirla del administrador.
- **Bibliotecas escaneadas:** Jellyfin debe haber completado el escaneo de sus bibliotecas antes de ejecutar la migración para poder emparejar el contenido.

## Requisitos e instalación

1. Clona o descarga este repositorio y entra en la carpeta del proyecto:
   ```bash
   git clone <URL_DE_TU_REPO>
   cd <CARPETA_DEL_REPO>
   ```
2. Instala las dependencias:
   ```bash
   pip install -r requirements.txt
   ```
3. Copia la plantilla de configuración y rellena tus datos:
   ```powershell
   Copy-Item config.py.dist config.py
   ```
   *(En Linux/macOS: `cp config.py.dist config.py`)*

## Configuración (`config.py`)

Edita `config.py` (este archivo está excluido en `.gitignore` para no subir tus claves):

- `EMBY_URL` y `EMBY_PORT`: Dirección y puerto de Emby (por ejemplo, `http://localhost` y `8096`).
- `EMBY_API_KEY`: Clave de API generada en Emby (*Panel de control -> Avanzado -> Claves de API*).
- `JELLYFIN_URL` y `JELLYFIN_PORT`: Dirección y puerto de Jellyfin (por ejemplo, `http://localhost` y `8097`). Si usas un proxy inverso sin puerto explícito, usa `None` o `""` en el puerto.
- `JELLYFIN_API_KEY`: Clave de API generada en Jellyfin (*Panel de control -> Avanzado -> Claves de API*).
- `TEMP_PASSWORD`: Contraseña temporal asignada a las cuentas nuevas en Jellyfin (puede dejarse vacía `""` si no quieres asignar una).

## Uso

Ejecuta el script principal:

```bash
python emby_to_jellyfin.py
```
