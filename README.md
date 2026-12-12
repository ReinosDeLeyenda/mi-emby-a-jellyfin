# Media Server Suite -> Jellyfin

Suite modular con interfaz gráfica (`tkinter`) en Python para migrar cuentas, historiales de visionado, auditar bibliotecas y reparar metadatos desde **Emby** y **Plex** hacia **Jellyfin** mediante sus APIs oficiales.

## Características principales

La aplicación está organizada en **6 pestañas independientes**:

1. **Migrador de Usuarios (`tab_migrador_usuarios.py`)**
   * Importa cuentas desde **Plex** (usuarios gestionados de Plex Home y amigos con acceso compartido) y desde **Emby** hacia Jellyfin.
   * Bloquea por defecto el borrado de archivos (`EnableContentDeletion = False`) y permite elegir exactamente a qué bibliotecas de Jellyfin tendrán acceso las cuentas nuevas.
2. **Historial Completo (`tab_migrador_global.py`)**
   * Sincroniza películas, episodios vistos, tiempos en progreso y favoritos desde Emby hacia Jellyfin por bloques de 500 elementos para usuarios existentes.
   * Incluye estimador de tiempo restante por hitos (`estimador.py`).
3. **Migrador de Series (`tab_migrador_series.py`)**
   * Transfiere episodios vistos y tiempos exactos de reproducción desde **Plex** o **Emby** hacia Jellyfin cruzando identificadores universales (`TVDB`, `TMDB`, `IMDB`).
   * Incluye **Modo Simulacro (Dry-Run)** para comprobar los cambios antes de aplicarlos.
4. **Diagnóstico de Metadatos (`tab_diagnostico.py`)**
   * Auditoría cruzada entre el nombre real en disco, Emby y Jellyfin para detectar falsos positivos en cualquiera de los dos servidores o elementos sin identificar.
   * Incluye el botón **Auto-reparar Vacíos (desde Emby)** para inyectar vía API los IDs válidos en Jellyfin y lanzar el refresco de carátulas y episodios.
5. **Visor de Cuentas (`tab_visor_cuentas.py`)**
   * Vista unificada con filtro por servidor (**Jellyfin**, **Emby** y **Plex**) para auditar roles, estado de cuentas, bibliotecas asignadas y permisos de borrado.
   * Permite revocar masivamente el permiso de borrado de archivos a todos los usuarios no administradores de Jellyfin.
6. **Comparador Bibliotecas (`tab_comparador_libs.py`)**
   * Compara el orden de proveedores de metadatos (*scrapers*) e idioma configurado entre todas las bibliotecas de Emby y Jellyfin con código de colores.
   * Permite clonar la prioridad de proveedores e idioma desde Emby hacia Jellyfin con un clic.

## Estructura del proyecto

- `main.py` - Punto de entrada de la interfaz gráfica
- `config.py` - Credenciales y puertos locales (ignorado por Git)
- `config.py.dist` - Plantilla de configuración
- `settings.py` - Carga centralizada de URLs y cabeceras HTTP
- `estimador.py` - Cálculo de tiempo restante por hitos
- `tab_migrador_usuarios.py` - Pestaña 1: Creación segura de usuarios
- `tab_migrador_global.py` - Pestaña 2: Sincronización global de historial
- `tab_migrador_series.py` - Pestaña 3: Migración granular de series
- `tab_diagnostico.py` - Pestaña 4: Auditoría y auto-reparación de metadatos
- `tab_visor_cuentas.py` - Pestaña 5: Auditoría global de cuentas
- `tab_comparador_libs.py` - Pestaña 6: Comparador de scrapers e idiomas
- `requirements.txt` - Dependencias (`requests`)

## Requisitos e instalación

1. Tener **Python 3.10+** instalado (con `tkinter` incluido).
2. Instalar la única dependencia externa: `pip install -r requirements.txt`
3. Copiar `config.py.dist` a `config.py` y rellenar los datos de tus servidores (`EMBY_URL`, `EMBY_PORT`, `EMBY_API_KEY`, `JELLYFIN_URL`, `JELLYFIN_PORT`, `JELLYFIN_API_KEY`, `PLEX_URL`, `PLEX_PORT`, `PLEX_TOKEN` y `TEMP_PASSWORD`).

## Ejecución

Ejecuta `py main.py` en la terminal dentro de la carpeta del proyecto.