<p align="center">
  <img src="assets/app/mau.png" alt="GNU Mau Logo" width="360">
</p>

# GNU Mau (`v0.3.2`)

**GNU Mau** (*Multipurpose Automation Utility*) es una herramienta de escritorio **100% local y multiplataforma** (Linux y Windows) desarrollada en **Python 3.11, PySide6 y Mongita** para ingenieros backend y DevOps. Centraliza comandos frecuentes, URLs y datos rápidos por proyecto, tareas en lista/Kanban, notas rápidas, un **Baúl Markdown estilo Obsidian**, diagramas interactivos y mapas mentales, recordatorios persistentes, CLI y un servidor **MCP local (`stdio`)** para agentes de IA.

- **Landing Page oficial:** [https://l337quez.github.io/GNU-MAU/](https://l337quez.github.io/GNU-MAU/) *(publicada desde [`docs/index.html`](docs/index.html) vía GitHub Pages)*
- **Releases (Linux y Windows):** [https://github.com/l337quez/GNU-MAU/releases](https://github.com/l337quez/GNU-MAU/releases)
- **Licencia:** GNU GPL v3

---

## Funcionalidades principales

### Proyecto e Información rápida
- **Comandos, enlaces y datos de referencia:** guarda comandos de terminal, URLs, rutas y notas clave por proyecto.
- **Acciones en un clic:** copia valores al portapapeles, lánzalos directamente en tu terminal o navegador, y oculta/revela valores en pantalla cuando lo necesites.
- **Filas fijadas (*Pinned*):** mantén tus accesos principales siempre en la parte superior con orden estable.

### Baúl Markdown (*Vault*, estilo Obsidian)
- **Documentación pura en `.md`:** cada proyecto tiene su propio Baúl de archivos Markdown guardados directamente en disco (`storage/<project_id>/*.md`), separados de las notas rápidas en base de datos.
- **Editor y vista previa en vivo:** alterna entre edición Markdown (barra de formato rápido, bloques de código, enlaces, citas y selector de emojis) y renderizado con estilos adaptados al tema activo.
- **Búsqueda en títulos y contenido:** el filtro busca tanto en el nombre del archivo como dentro del texto de cada `.md`.
- **Gestión rápida:** creación de documentos con validación, renombrado con doble clic, selección múltiple con casillas y borrado en lote inline (tecla `Supr` o barra de selección).

### Notas rápidas (`db.notes`)
- **Tarjetas en Mongita:** pensadas para apuntes breves e ideas rápidas, completamente independientes de los documentos `.md` del Baúl.
- **Organización visual:** 7 colores de acento (incluido rojo), tarjetas fijables (*Pin*) arriba, editor modal rápido, filtro instantáneo y eliminación múltiple.

### Tareas (Vista Lista + Tablero Kanban)
- **Doble vista:** alterna entre vista clásica en lista y tablero Kanban *drag & drop* con columnas personalizables.
- **Prioridades y filtros:** 5 niveles de prioridad (`Lowest`, `Low`, `Medium`, `High`, `Highest`), filtro por columna y búsqueda en tiempo real.

### Diagramas y Mapas Mentales
- **Editor offline basado en nodos (`qtpynodeeditor`):** diseña diagramas de arquitectura, esquemas de base de datos, flujos y mapas mentales.
- **Enrutamiento inteligente y orden:** conectores arrastrables, botones **Auto-ruta** y **Organizar**, modo de trazado **Curva / Ortogonal** y exportación a **PNG**.
- **Guardado por proyecto:** los diagramas se almacenan como JSON en `storage/<project_id>/diagrams/`.

### Recordatorios multiplataforma
- **Únicos o recurrentes:** programa recordatorios puntuales o con repetición diaria, semanal o mensual.
- **Snooze rápido:** pospón avisos en `+15 min`, `+1 hora` o `+1 día`.
- **Notificaciones persistentes:** alertas de sistema integradas con la bandeja/campanita de notificaciones en **KDE Plasma** y **Windows**.

### Productividad, interfaz y respaldo
- **Atajos de teclado:**
  - `Ctrl+K`: buscador global entre proyectos, información, tareas, notas rápidas, documentos del Baúl, diagramas y recordatorios (si el resultado pertenece a una pestaña oculta, la reactiva al navegar).
  - `Ctrl+F`: enfocar el buscador de la pestaña actual.
  - `Ctrl+S`: guardar inmediatamente.
  - `Ctrl+N`: crear un nuevo elemento según la pestaña activa.
- **6 temas incluidos:** `Light Theme`, `Dark Theme`, `Cobalt Dark`, `Tokyo Night`, `Arctic Mist` y `Solarized Light`.
- **Idiomas:** interfaz bilingüe en **Español** e **Inglés** (`i18n.py`).
- **Pestañas configurables:** muestra u oculta pestañas desde *Configuración* (`Proyecto` permanece siempre visible).
- **Exportar e importar en `.zip`:** migra o respalda tus colecciones Mongita y archivos de `storage/` en un único `.zip` con modo **Fusionar sin borrar** o **Reemplazar todo** (con respaldo automático previo en `backup_before_update/`).
- **Actualizaciones:** comprobación y descarga desde GitHub Releases (`/releases/latest`) para Linux y Windows.

---

## CLI e Integración con IA (MCP local por `stdio`)

GNU Mau incluye un servidor MCP local (`mau_mcp.py`, protocolo `stdio`, sin puertos abiertos) y la utilidad CLI `mau-ai` (además del paquete CLI en `agent-harness/cli_anything/gnu_mau/`) para conectar asistentes como Orca, Antigravity, Claude o Gemini a tu base local.

- **Interruptor maestro:** las escrituras externas desde IA se activan o desactivan desde *Configuración* (`enable_ai_integration`).
- **Sin adivinar proyectos:** las operaciones requieren proyecto explícito; si se omite, el servidor responde `needs_project` para que el agente te pregunte antes de escribir.
- **Separación explícita Notas vs. Baúl:** las tarjetas rápidas van a `db.notes` (`mau_list_notes`, `mau_get_note`, `mau_add_note`) y la documentación larga en `.md` va al Baúl (`mau_list_vault`, `mau_get_vault_md`, `mau_add_vault_md`).
- **Herramientas MCP disponibles:** `mau_status`, `mau_list_projects`, `mau_create_project`, `mau_list_todos`, `mau_add_todo`, `mau_list_notes`, `mau_get_note`, `mau_add_note`, `mau_list_vault`, `mau_get_vault_md`, `mau_add_vault_md`, `mau_list_reminders`, `mau_add_reminder`, `mau_complete_reminder` y `mau_create_mindmap`.

Ejemplo de configuración MCP (`stdio`):

```json
{
  "mcpServers": {
    "gnu-mau": {
      "command": "python3",
      "args": ["/ruta/a/GNU-MAU/mau_mcp.py"],
      "env": {
        "GNU_MAU_DATA_DIR": "/ruta/a/datos",
        "GNU_MAU_CONFIG_DIR": "/home/usuario/.myapp"
      }
    }
  }
}
```

---

## Instalación y ejecución (Linux y Windows)

Para instrucciones detalladas paso a paso, consulta la **[Guía de Ejecución y Compilación](GUIA_EJECUCION.md)** y la **[Guía del Contenedor](GUIA_CONTENEDOR.md)**.

### Linux (Fedora / Debian / Ubuntu)
- **Con Podman / Docker (recomendado para desarrollo):**
  ```bash
  ./start.sh
  ```
- **Compilar binario nativo (`onefile` ELF):**
  ```bash
  ./build_linux.sh
  ./dist/gnu-mau
  ```
- **Con Poetry (Python `>=3.11,<3.12`):**
  ```bash
  poetry install
  poetry run python main.py
  ```

### Windows
- **Con Poetry (Python `>=3.11,<3.12`):**
  ```powershell
  poetry install
  poetry run python main.py
  ```
- **Compilar binario (`onedir`):**
  ```powershell
  poetry run pyinstaller setup.spec --clean --noconfirm
  ```

---

## Configuración, almacenamiento y pruebas

- **Configuración:** `~/.myapp/config.json` (o `$GNU_MAU_CONFIG_DIR` si se define).
- **Datos locales:** `mongita_data/` (base Mongita) y `storage/` (archivos `.md` del Baúl y diagramas `.json`) junto a la aplicación, o en `$GNU_MAU_DATA_DIR`.
- **Respaldos de seguridad:** antes de restaurar o importar en modo reemplazo se genera una copia en `backup_before_update/`.
- **Guías adicionales:** [GUIA_EJECUCION.md](GUIA_EJECUCION.md), [GUIA_CONTENEDOR.md](GUIA_CONTENEDOR.md), [GUIA_UX_UI.md](GUIA_UX_UI.md), [CHANGELOG.md](CHANGELOG.md) y [AUTHORS.md](AUTHORS.md).

---

_GNU Mau — diseñado para trabajar rápido, 100% local y sin dependencia obligatoria de la nube._
