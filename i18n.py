"""
GNU Mau - Internationalization (i18n) module.
Provides translations for English (default) and Spanish.
"""

import os
import json

CURRENT_LANGUAGE = "en"

TRANSLATIONS = {
    "en": {
        # App & Window
        "app_title": "GNU Mau",
        "projects_dock": "Projects",
        "create_project": "Create Project",
        "tools_btn": "Tools",
        "settings_tooltip": "Settings",
        "about_tooltip": "About",
        "tray_show": "Show",
        "tray_quit": "Quit",
        "back_to_projects": "Back to Projects",
        "collapse_sidebar": "Collapse sidebar",
        "expand_sidebar": "Expand sidebar",
        
        # Tabs
        "tab_project": "Project",
        "tab_information": "Information",
        "tab_todo": "Todo",
        "tab_note": "Note",
        "tab_diagram": "Diagram",
        
        # Project Tab
        "project_prefix": "Project:",
        "project_name": "Project name",
        "project_description": "Project description",
        "key_placeholder": "Key...",
        "value_placeholder": "Value...",
        "category_placeholder": "Category",
        "action_none": "None",
        "action_terminal": "Terminal",
        "action_browser": "Browser",
        "table_key": "Key",
        "table_value": "Value",
        "table_actions": "Actions",
        "btn_save": "Save",
        "btn_gif": "Gif",
        "register_key_value": "Register key-value",
        "secret_field": "Secret",
        "secret_field_tooltip": "Mask this value in tables (can be revealed or copied safely)",
        "reveal_secret": "Show secret value",
        "hide_secret": "Hide secret value",
        "copy_tooltip": "Copy to clipboard",
        "copied_key_success": "✓ Copied '{key}' to clipboard!",
        "search_by_key": "Search by key...",
        "all_categories": "All categories",
        "select_all": "Select all",
        "delete_selected": "Delete selected",
        "delete_selected_count": "Delete selected ({count})",
        "confirm_delete_record": "Are you sure you want to delete '{key}'?",
        "confirm_delete_selected_records": "Are you sure you want to delete {count} selected records?",
        "record_deleted_key": "Key '{key}' deleted.",
        "records_deleted_count": "{count} records deleted.",
        "pin_info": "Pin record",
        "unpin_info": "Unpin record",
        "info_pinned_status": "Key '{key}' pinned.",
        "info_unpinned_status": "Key '{key}' unpinned.",
        
        # Todo Tab
        "view_list": "List View",
        "view_board": "Board View",
        "search_tasks_placeholder": "Search tasks...",
        "add_column": "Add Column",
        "add_column_prompt": "Column name:",
        "rename_column": "Rename Column",
        "delete_column": "Delete Column",
        "card_moved": "Moved to",
        "card_detail_title": "Edit Task",
        "column_label": "Column:",
        "new_list": "New List",
        "refresh": "Refresh",
        "delete_list": "Delete List",
        "insert_task": "Insert task",
        "clean_format": "Clean format",
        "bold": "Bold",
        "copy_tasks": "Copy tasks",
        "list_title_placeholder": "List title...",
        "no_tasks_placeholder": "No tasks in this project. Click 'New List' to create one.",
        "status_saved": "✓ Saved",
        "status_saving": "⏳ Saving...",
        "copied_to_clipboard": "✓ Copied to clipboard!",
        "nothing_to_copy": "Nothing to copy.",
        "delete_todo_confirm": "Delete this TODO list?",
        "confirm_delete_selected_lists": "Are you sure you want to delete {count} selected lists?",
        "list_deleted_title": "List '{title}' deleted.",
        "lists_deleted_count": "{count} lists deleted.",
        "btn_yes_delete": "Yes, Delete",
        "btn_cancel": "Cancel",
        "default_new_todo_title": "New List",
        "default_new_task": "☐ My first task",
        "filter_by_column": "Filter by column",
        "filter_all_columns": "All columns",
        "priority_label": "Priority:",
        "priority_lowest": "Lowest",
        "priority_low": "Low",
        "priority_medium": "Medium",
        "priority_high": "High",
        "priority_highest": "Highest",
        
        # Notes Tab
        "view_cards": "Cards View",
        "search_note": "Search note...",
        "new_note": "New note",
        "new_note_title": "New Note",
        "note_type_card": "Quick Note",
        "note_type_md": "Markdown (.md)",
        "note_type_txt": "Rich Text (.txt)",
        "note_type_label": "Note Type:",
        "note_name_label": "Note Name:",
        "note_name_placeholder": "Enter note name...",
        "rename_note": "Rename Note",
        "note_name_prompt": "New note name:",
        "note_already_exists": "Note '{name}' already exists.",
        "note_cards_empty": "No quick notes yet. Click 'New note' to create one.",
        "note_title_placeholder": "Note title...",
        "note_card_content_placeholder": "Write your note here...",
        "pin_note": "Pin note",
        "unpin_note": "Unpin note",
        "pinned_badge": "Pinned",
        "edit_note": "Edit note",
        "copy_note": "Copy note",
        "note_color": "Card accent",
        "note_no_accent": "None",
        "note_untitled": "Untitled Note",
        "confirm_delete_selected_notes": "Are you sure you want to delete {count} selected notes?",
        "note_deleted_title": "Note '{title}' deleted.",
        "notes_deleted_count": "{count} notes deleted.",
        "delete_note_confirm": "Delete note?",
        "write_notes_placeholder": "Write your notes here... Use Markdown or formatting buttons!",
        
        # Diagram Tab
        "new_diagram": "New",
        "center_view": "Center View",
        "export_image": "Export Image",
        "clear_scene": "Clear Scene",
        "rename_diagram": "Rename Diagram",
        "diagram_name_prompt": "New diagram name:",
        "confirm_delete_selected_diagrams": "Are you sure you want to delete {count} selected diagrams?",
        "diagram_deleted_name": "Diagram '{name}' deleted.",
        "diagrams_deleted_count": "{count} diagrams deleted.",
        "diagram_type_mindmap": "Mind Map",
        "mindmap_edit_text": "Edit Text",
        "mindmap_add_child": "Add Child Idea",
        "mindmap_branch_color": "Branch Color",
        "mindmap_text_prompt": "Idea text:",
        
        # Settings Tab
        "settings_title": "Settings",
        "theme_label": "Theme:",
        "language_label": "Language:",
        "sidebar_position": "Sidebar position",
        "pos_left": "Left",
        "pos_right": "Right",
        "pos_top": "Top",
        "pos_bottom": "Bottom",
        "minimize_to_tray": "Minimize to tray when closing",
        "allow_ai": "Allow AI to create and manage tasks (AI Integration)",
        "allow_ai_tooltip": "Enables external AI assistants to manage tasks and notes in GNU Mau.",
        "check_updates": "Check for updates",
        "lang_restart_notice": "Language updated successfully.",
        
        # About Tab
        "about_title": "About GNU Mau",
        "about_subtitle": "Modular Application Utility",
    },
    "es": {
        # App & Window
        "app_title": "GNU Mau",
        "projects_dock": "Proyectos",
        "create_project": "Crear Proyecto",
        "tools_btn": "Herramientas",
        "settings_tooltip": "Configuración",
        "about_tooltip": "Acerca de",
        "tray_show": "Mostrar",
        "tray_quit": "Salir",
        "back_to_projects": "Volver a Proyectos",
        "collapse_sidebar": "Colapsar barra lateral",
        "expand_sidebar": "Expandir barra lateral",
        
        # Tabs
        "tab_project": "Proyecto",
        "tab_information": "Información",
        "tab_todo": "Tareas",
        "tab_note": "Notas",
        "tab_diagram": "Diagramas",
        
        # Project Tab
        "project_prefix": "Proyecto:",
        "project_name": "Nombre del proyecto",
        "project_description": "Descripción del proyecto",
        "key_placeholder": "Clave...",
        "value_placeholder": "Valor...",
        "category_placeholder": "Categoría",
        "action_none": "Ninguna",
        "action_terminal": "Terminal",
        "action_browser": "Navegador",
        "table_key": "Clave",
        "table_value": "Valor",
        "table_actions": "Acciones",
        "btn_save": "Guardar",
        "btn_gif": "Gif",
        "register_key_value": "Registrar clave valor",
        "secret_field": "Secreto",
        "secret_field_tooltip": "Oculta este valor en las tablas (se puede revelar o copiar de forma segura)",
        "reveal_secret": "Mostrar valor secreto",
        "hide_secret": "Ocultar valor secreto",
        "copy_tooltip": "Copiar al portapapeles",
        "copied_key_success": "✓ ¡'{key}' copiado al portapapeles!",
        "search_by_key": "Buscar por clave...",
        "all_categories": "Todas las categorías",
        "select_all": "Seleccionar todo",
        "delete_selected": "Eliminar seleccionados",
        "delete_selected_count": "Eliminar seleccionados ({count})",
        "confirm_delete_record": "¿Estás seguro de eliminar '{key}'?",
        "confirm_delete_selected_records": "¿Estás seguro de eliminar {count} registros seleccionados?",
        "record_deleted_key": "Clave '{key}' eliminada.",
        "records_deleted_count": "{count} registros eliminados.",
        "pin_info": "Fijar registro",
        "unpin_info": "Desfijar registro",
        "info_pinned_status": "Clave '{key}' fijada.",
        "info_unpinned_status": "Clave '{key}' desfijada.",
        
        # Todo Tab
        "view_list": "Vista Lista",
        "view_board": "Vista Tablero",
        "search_tasks_placeholder": "Buscar tareas...",
        "add_column": "Nueva Columna",
        "add_column_prompt": "Nombre de la columna:",
        "rename_column": "Renombrar Columna",
        "delete_column": "Eliminar Columna",
        "card_moved": "Movido a",
        "card_detail_title": "Editar Tarea",
        "column_label": "Columna:",
        "new_list": "Nueva lista",
        "refresh": "Actualizar",
        "delete_list": "Eliminar lista",
        "insert_task": "Insertar tarea",
        "clean_format": "Limpiar formato",
        "bold": "Negrita",
        "copy_tasks": "Copiar tareas",
        "list_title_placeholder": "Título de la lista...",
        "no_tasks_placeholder": "No hay tareas en este proyecto. Haz clic en 'Nueva lista'.",
        "status_saved": "✓ Guardado",
        "status_saving": "⏳ Guardando...",
        "copied_to_clipboard": "✓ ¡Copiado al portapapeles!",
        "nothing_to_copy": "Nada que copiar.",
        "delete_todo_confirm": "¿Eliminar esta lista de tareas?",
        "confirm_delete_selected_lists": "¿Estás seguro de eliminar {count} listas seleccionadas?",
        "list_deleted_title": "Lista '{title}' eliminada.",
        "lists_deleted_count": "{count} listas eliminadas.",
        "btn_yes_delete": "Sí, Eliminar",
        "btn_cancel": "Cancelar",
        "default_new_todo_title": "Nueva lista",
        "default_new_task": "☐ Mi primera tarea",
        "filter_by_column": "Filtrar por columna",
        "filter_all_columns": "Todas las columnas",
        "priority_label": "Prioridad:",
        "priority_lowest": "Muy baja",
        "priority_low": "Baja",
        "priority_medium": "Media",
        "priority_high": "Alta",
        "priority_highest": "Muy alta",
        
        # Notes Tab
        "view_cards": "Vista Cuadro",
        "search_note": "Buscar nota...",
        "new_note": "Nueva nota",
        "new_note_title": "Nueva nota",
        "note_type_card": "Nota rápida",
        "note_type_md": "Markdown (.md)",
        "note_type_txt": "Texto enriquecido (.txt)",
        "note_type_label": "Tipo de nota:",
        "note_name_label": "Nombre de la nota:",
        "note_name_placeholder": "Ingresa el nombre de la nota...",
        "rename_note": "Renombrar nota",
        "note_name_prompt": "Nuevo nombre de la nota:",
        "note_already_exists": "La nota '{name}' ya existe.",
        "note_cards_empty": "No hay notas rápidas todavía. Haz clic en 'Nueva nota' para crear una.",
        "note_title_placeholder": "Título de la nota...",
        "note_card_content_placeholder": "Escribe tu nota aquí...",
        "pin_note": "Fijar nota",
        "unpin_note": "Desfijar nota",
        "pinned_badge": "Fijada",
        "edit_note": "Editar nota",
        "copy_note": "Copiar nota",
        "note_color": "Color de acento",
        "note_no_accent": "Sin acento",
        "note_untitled": "Nota sin título",
        "confirm_delete_selected_notes": "¿Estás seguro de eliminar {count} notas seleccionadas?",
        "note_deleted_title": "Nota '{title}' eliminada.",
        "notes_deleted_count": "{count} notas eliminadas.",
        "delete_note_confirm": "¿Eliminar nota?",
        "write_notes_placeholder": "Escribe tus notas aquí... ¡Usa Markdown o los botones de formato!",
        
        # Diagram Tab
        "new_diagram": "Nuevo",
        "center_view": "Centrar vista",
        "export_image": "Exportar imagen",
        "clear_scene": "Limpiar escena",
        "rename_diagram": "Renombrar diagrama",
        "diagram_name_prompt": "Nuevo nombre del diagrama:",
        "confirm_delete_selected_diagrams": "¿Estás seguro de eliminar {count} diagramas seleccionados?",
        "diagram_deleted_name": "Diagrama '{name}' eliminado.",
        "diagrams_deleted_count": "{count} diagramas eliminados.",
        "diagram_type_mindmap": "Mapa Mental",
        "mindmap_edit_text": "Editar texto",
        "mindmap_add_child": "Agregar sub-idea",
        "mindmap_branch_color": "Color de rama",
        "mindmap_text_prompt": "Texto de la idea:",
        
        # Settings Tab
        "settings_title": "Configuración",
        "theme_label": "Tema:",
        "language_label": "Idioma:",
        "sidebar_position": "Posición de barra lateral",
        "pos_left": "Izquierda",
        "pos_right": "Derecha",
        "pos_top": "Arriba",
        "pos_bottom": "Abajo",
        "minimize_to_tray": "Minimizar a la bandeja al cerrar",
        "allow_ai": "Permitir que la IA cree y gestione tareas (Integración IA)",
        "allow_ai_tooltip": "Permite a asistentes de IA gestionar tareas y notas en GNU Mau.",
        "check_updates": "Buscar actualizaciones",
        "lang_restart_notice": "Idioma actualizado correctamente.",
        
        # About Tab
        "about_title": "Acerca de GNU Mau",
        "about_subtitle": "Modular Application Utility",
    }
}


def get_language() -> str:
    """Returns the current language code ('en' or 'es')."""
    return CURRENT_LANGUAGE


def set_language(lang_code: str):
    """Sets the active language code."""
    global CURRENT_LANGUAGE
    if lang_code in TRANSLATIONS:
        CURRENT_LANGUAGE = lang_code
    else:
        CURRENT_LANGUAGE = "en"


def tr(key: str, default: str = None) -> str:
    """
    Translates a key into the currently active language.
    Falls back to English, then to default, then to key itself.
    """
    lang_dict = TRANSLATIONS.get(CURRENT_LANGUAGE, TRANSLATIONS["en"])
    if key in lang_dict:
        return lang_dict[key]
    en_dict = TRANSLATIONS.get("en", {})
    if key in en_dict:
        return en_dict[key]
    return default if default is not None else key


def get_supported_languages() -> dict:
    """Returns supported language codes mapped to their display names."""
    return {
        "en": "English",
        "es": "Español"
    }
