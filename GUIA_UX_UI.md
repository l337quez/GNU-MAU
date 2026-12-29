# Guía de Estilo Visual y UX/UI — GNU Mau

Referencia viva de los criterios visuales, tokens de color, iconografía y patrones de interacción usados en **GNU Mau** (PySide6). Cualquier nueva pestaña, diálogo o refactor visual debe seguir estas convenciones para mantener coherencia entre todos los temas e idiomas (`en` / `es`).

---

## 1. Principios Visuales y de UX

1. **Separación semántica por forma:** en el sidebar, los **proyectos** usan contenedores cuadrados con esquinas redondeadas y las **acciones del sistema** usan círculos compactos.
2. **Temas adaptativos por luminancia:** evitar colores oscuros o claros fijos en widgets personalizados; derivar fondos, bordes y textos desde `is_widget_dark()` o la paleta efectiva de la ventana.
3. **Confirmación inline para acciones destructivas:** nunca bloquear con `QMessageBox` al borrar filas, tareas, notas o diagramas; usar barra de selección múltiple + franja horizontal de confirmación inline.
4. **Feedback no intrusivo:** los mensajes de estado (`statusBar().showMessage(...)`) se muestran automáticamente en el `Snackbar` flotante inferior redondeado (`main.py`).
5. **Cero textos duros en interfaz:** todo texto visible, placeholder y tooltip debe pasar por `tr(...)` (`i18n.py`) y actualizarse en `retranslate_ui()`.

---

## 2. Temas y Reglas QSS (`themes/` y `utils.py`)

### Temas disponibles
- **`light_theme`**: tema claro nativo de Qt (`get_theme_stylesheet()` devuelve `""`).
- **Temas QSS en `themes/`**: `dark_theme.qss`, `cobalt_dark.qss`, `tokyo_night.qss`, `arctic_mist.qss`, `solarized_light.qss`.
- **`utils.is_dark_theme(theme_name)` / `utils.is_widget_dark(widget)`**: calculan la luminancia (`0.299*R + 0.587*G + 0.114*B < 128`) para adaptar iconos y pintura custom (`QPainter`).

### Cuidados obligatorios frente al QSS global
Los `.qss` en `themes/` definen reglas globales que pueden romper widgets compactos si no se anulan explícitamente:
- **`QWidget { background-color: ... }`**: hace opacos a los contenedores embebidos en celdas de tabla. Todo contenedor de celda debe usar `setStyleSheet("background: transparent;")` y `setAttribute(Qt.WA_TranslucentBackground, True)` (ver `create_table_actions_container()`).
- **`QPushButton { padding: 2px; min-width: 24px; }` y `QPushButton:pressed { padding-left: 5px; padding-top: 5px; }`**: desplazan o recortan iconos en botones pequeños si no se fijan `padding: 0px;`, `min-width/max-width`, `min-height/max-height` y `:pressed { padding: 0px; }`.
- **`QTableWidget::item { background-color: ... }`**: sobrescribe `QTableWidgetItem.setBackground(...)`. Para resaltar filas especiales (p. ej. registros fijados), usar un `QStyledItemDelegate` después de `super().paint(...)` (ver `_PinnedInfoRowDelegate` en `project_info_tab.py`).

---

## 3. Tokens de Color y Tipografía

| Rol | Oscuro | Claro | Uso principal |
| :--- | :--- | :--- | :--- |
| **Acento primario** | `#3b82f6` | `#3b82f6` | Botón de vista activo, estado `checked` en `VisibleCheckBox`, barra/estado fijado (`pin`), foco/hover |
| **Acento primario (borde activo)** | `#2563eb` | `#2563eb` | Borde del botón activo en selector segmentado |
| **Texto primario / icono activo** | `#ffffff` | `#2c3e50` | `_icon_fg()` en sidebar y botón expandir proyecto |
| **Icono / utilidad sutil** | `#94a3b8` | `#64748b` | Botones de utilidad del sidebar (`>`, Configuración, About) y acciones de tabla en reposo |
| **Guardar / Acción positiva** | `#4CAF50` (texto `#ffffff`) | `#4CAF50` (texto `#ffffff`) | Botón principal de guardar |
| **Eliminar / Peligro** | `#e74c3c` | `#e74c3c` | Botón `btn_yes_delete` (relleno `#e74c3c`, texto blanco) y `delete_selected_btn` (outline `#e74c3c`, hover `rgba(231, 76, 60, 0.14)`) |
| **Hover neutro en iconos** | `rgba(255, 255, 255, 0.10)` / `rgba(128, 128, 128, 0.24)` | `rgba(15, 23, 42, 0.08)` / `rgba(128, 128, 128, 0.24)` | Hover de botones transparentes de tabla y sidebar |
| **Pressed neutro en iconos** | `rgba(255, 255, 255, 0.16)` | `rgba(15, 23, 42, 0.14)` | Estado presionado de botones de tabla |

### Colores de dominio
- **Prioridades en TODOs (`kanban_view.py` → `PRIORITY_META`):**
  - `lowest`: `#64748b` (`angles-down`)
  - `low`: `#3b82f6` (`angle-down`)
  - `medium`: `#f59e0b` (`equals`)
  - `high`: `#f97316` (`angle-up`)
  - `highest`: `#ef4444` (`angles-up`)
- **Acentos de Notas rápidas (`notes_cards_view.py` → `CARD_ACCENT_COLORS`):**
  - `""` (sin color), `#3b82f6`, `#10b981`, `#f59e0b`, `#ef4444`, `#ec4899`, `#8b5cf6`.
- **Tarjetas adaptativas (`notes_cards_view.py` → `_get_card_palette`):**
  - Oscuro: fondo mezclado `+7%` hacia blanco sobre el color de ventana (`title_fg: #f3f4f6`, `body_fg: #cbd5e1`, `meta_fg: #94a3b8`).
  - Claro: fondo mezclado `+88%` hacia blanco (`title_fg: #0f172a`, `body_fg: #475569`, `meta_fg: #64748b`).

---

## 4. Iconografía (`utils.get_fa_icon`)

- Todos los iconos de interfaz provienen de `fontawesome-free-6.5.2-desktop/svgs/solid/{name}.svg` (incluyendo personalizados como `sparkles.svg`).
- Pasar `color="#9cdcfe"` a `get_fa_icon()` se normaliza automáticamente a `#3b82f6` para garantizar contraste tanto en temas oscuros como claros.
- **Mapa estándar de acciones en tabla (`utils.ACTION_ICON_MAP`):**
  - `pin`: `thumbtack`
  - `reveal`: `eye` (y `eye-slash` cuando `active=True`)
  - `copy`: `copy`
  - `save`: `floppy-disk`
  - `terminal`: `terminal`
  - `browser`: `globe`

---

## 5. Barra Lateral (Sidebar Dock — `main.py`)

Sigue una jerarquía visual de tipo Discord con soporte para modo **colapsado** (`52 px`), **expandido** (`>= 220 px`) y **dock horizontal** (`Top`/`Bottom`):

| Elemento | Forma | Tamaño contenedor | Tamaño icono | Fondo en reposo | Hover | Alineación (rail colapsado) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`>` / `<` (Colapsar)** | Círculo (`radius: 16px`) | `32x32 px` | `16x16 px` | `transparent`, sin borde | `rgba(128, 128, 128, 0.24)` | Centrado horizontal (`>`), derecha junto a título (`<`) |
| **`+` (Crear proyecto)** | Círculo (`radius: 18px`) en colapsado/horizontal; botón ancho (`h: 35px`) en expandido | `36x36 px` (compacto) | `16x16 px` | `rgba(128, 128, 128, 0.14)` | `rgba(128, 128, 128, 0.24)` | Centrado horizontal |
| **Proyectos (Avatares)** | Cuadrado redondeado (`radius: 6px`) | `48x48 px` (`SQUARE_SIZE`) | `40x40 px` (`ICON_SIZE`) | Transparente / seleccionado `rgba(128, 128, 128, 0.35)` | `rgba(128, 128, 128, 0.2)` | Columna única centrada |
| **Espacio + Divisor** | Línea `1px` (`HLine` / `VLine`) | `28x1` (colapsado), ancho total (expandido), `1x24` (horizontal) | — | `rgba(128, 128, 128, 0.22)` | — | `scroll_area` con `stretch=1` arriba del divisor |
| **Configuración (`gear`)** | Círculo (`radius: 16px`) | `32x32 px` | `16x16 px` | `transparent`, sin borde | `rgba(128, 128, 128, 0.24)` | Centrado en `footer_layout` |
| **About (`circle-info`)** | Círculo (`radius: 16px`) | `32x32 px` | `16x16 px` | `transparent`, sin borde | `rgba(128, 128, 128, 0.24)` | Centrado en `footer_layout` |

---

## 6. Patrones de Componentes Reutilizables

### A. Encabezado de pestaña
- Usar `utils.format_project_header(project_name)` en un `QLabel` de altura fija `26 px` para mostrar el prefijo en azul/mayúsculas + nombre en negrita (`16px`).

### B. Barra superior de pestañas con búsqueda y vistas (`TODOs`, `Notas`)
- `QLineEdit` (`padding: 5px 10px`, `border-radius: 6px`, `font-size: 13px`, `setClearButtonEnabled(True)`) con icono `magnifying-glass` en `LeadingPosition` (y opcionalmente `filter` en `TrailingPosition` cuando hay filtro por columnas).
- Botón principal `+ Nuevo` (`height: 30px`, fondo `rgba(128, 128, 128, 0.12)`, borde `rgba(128, 128, 128, 0.25)`, `border-radius: 6px`).
- **Selector segmentado de vista** (`QStackedWidget`):
  - Botón activo: fondo `#3b82f6`, texto `#ffffff`, borde `#2563eb`, `border-radius: 6px`, `padding: 4px 14px`, `font-size: 12px`, `height: 30px`.
  - Botón inactivo: fondo `rgba(128, 128, 128, 0.12)`, borde `rgba(128, 128, 128, 0.25)`, hover `rgba(128, 128, 128, 0.22)`.

### C. Checkboxes uniformes (`utils.VisibleCheckBox`)
- Usar **`VisibleCheckBox`** en lugar de `QCheckBox` plano para checkboxes de selección, `select_all_checkbox` y `secret_checkbox`.
- Características: casilla fija de `16x16 px`, esquinas `3.5 px`, azul `#3b82f6` con check blanco al marcarse, borde `#7a828e` (o `#3b82f6` en hover) al desmarcarse, soporte opcional de `icon()` entre la casilla y la etiqueta.

### D. Botones de Acciones en tablas (`project_tab.py`, `project_info_tab.py`)
- Construir siempre con `create_table_action_button(...)` + `create_table_actions_container(buttons, spacing=4)`.
- Tamaño fijo `24x24 px`, icono `14x14 px`, `border-radius: 5px`, `Qt.NoFocus`, `Qt.PointingHandCursor`.
- La columna de Acciones debe usar `QHeaderView.Fixed` con ancho calculado al número máximo de botones (`110 px` para 3 botones en Proyecto, `160 px` para 5 botones en Información).
- En `changeEvent` (`PaletteChange` / `StyleChange`), llamar a `refresh_table_action_buttons(table, actions_col, self)` (incluyendo un `QTimer.singleShot(0, ...)` para capturar cambios diferidos de paleta).

### E. Selección múltiple, confirmación inline y borrado (`Info`, `TODOs`, `Notas`, `Diagramas`)
1. **Barra `selection_bar`** (oculta por defecto; visible cuando hay `>= 1` elemento marcado):
   - Izquierda: `VisibleCheckBox(tr("select_all"))`.
   - Derecha (`addStretch()`): `delete_selected_btn` outline rojo `#e74c3c` con icono `trash` (`13x13`) y contador dinámico (`delete_selected_count`).
2. **Franja `confirmation_widget`** (oculta por defecto; layout horizontal arriba de la lista/tabla):
   - Etiqueta de confirmación en rojo negrita (`wordWrap=True`).
   - Botón confirmar `btn_yes_delete` (`#e74c3c`, texto blanco, `border-radius: 4px`, `padding: 5px 12px`).
   - Botón cancelar `btn_cancel`.
3. **Atajo `Qt.Key_Delete`**: interceptado vía `eventFilter` en listas/tablas cuando hay filas marcadas o seleccionadas.
4. **Regla de filtrado:** al aplicar búsqueda o filtro de categoría, desmarcar o limpiar ítems que queden ocultos para evitar borrados accidentales fuera de vista.

### F. Filas fijadas (`pinned`) en Información (`project_info_tab.py`)
- Las filas con `pinned=True` siempre permanecen arriba al ordenar ascendente o descendente (`_SortableInfoKeyItem`), con texto en negrita y resaltadas mediante `_PinnedInfoRowDelegate`: tinte azul `QColor(59, 130, 246, 22)` y franja izquierda de `3 px` en `#3b82f6` en la columna `0`.

### G. Notificaciones y atajos globales (`main.py`)
- **Snackbar flotante:** píldora centrada abajo (`border-radius: 18px`, `rgba(30, 41, 59, 0.94)`, texto `#ffffff` `13px`, `2500 ms` por defecto), ignorando clics (`WA_TransparentForMouseEvents`).
- **Atajos:** `Ctrl+K` (`GlobalSearchDialog`), `Ctrl+F` (foco en buscador de la pestaña activa), `Ctrl+S` (guardado inmediato), `Ctrl+N` (nuevo ítem según pestaña).

---

## 7. Checklist rápido al crear o modificar UI

- [ ] Usa `tr(...)` en todos los textos/tooltips y los actualiza en `retranslate_ui()`.
- [ ] Reacciona a `changeEvent` (`PaletteChange` / `StyleChange`) si pinta colores o iconos adaptativos.
- [ ] Usa `VisibleCheckBox` en lugar de `QCheckBox` sin estilo.
- [ ] Usa `create_table_action_button()` / `create_table_actions_container()` si agrega acciones en tablas.
- [ ] Usa `selection_bar` + `confirmation_widget` inline en lugar de `QMessageBox` para eliminar.
- [ ] Probado offscreen en `dark_theme` y `light_theme` sin advertencias de layout o contraste.
