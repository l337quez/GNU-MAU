"""Adversarial QA test suite for GNU Mau Vault / Quick Notes separation,
Settings visible tabs, Global Search reactivation, CLI/MCP integration,
and .txt -> .md migration.

Designed to run inside localhost/gnu-mau:latest with QT_QPA_PLATFORM=offscreen
and fully isolated temporary directories (GNU_MAU_CONFIG_DIR, GNU_MAU_DATA_DIR,
GNUMAU_STORAGE_PATH, GNUMAU_DB_PATH). Cleans up all temporary data on teardown.
"""

import ast
import hashlib
import json
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS_DIR = os.path.join(REPO_ROOT, "agent-harness")
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")

for _p in (REPO_ROOT, HARNESS_DIR, SCRIPTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QDialog

import i18n
import utils
from i18n import TRANSLATIONS, set_language, tr
from main import GlobalSearchDialog, MainWindow
from notes_cards_view import NoteCardDialog
from project_vault_tab import NewVaultDocDialog, _sanitize_vault_filename as ui_sanitize_vault
import migrate_txt_to_md


def _get_qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(["gnu-mau-qa"])
    return app


class _IsolatedEnvMixin:
    """Provides a completely isolated temp directory for config, db, and storage."""

    def _enter_isolated_env(self):
        self._orig_env = {
            k: os.environ.get(k)
            for k in (
                "GNU_MAU_CONFIG_DIR",
                "GNU_MAU_DATA_DIR",
                "GNUMAU_STORAGE_PATH",
                "GNUMAU_DB_PATH",
                "MONGITA_DIR",
                "MAU_AI_IN_CONTAINER",
            )
        }
        self._tmpdir = tempfile.mkdtemp(prefix="gnu_mau_qa_")
        self.cfg_dir = os.path.join(self._tmpdir, "config")
        self.data_dir = os.path.join(self._tmpdir, "data")
        self.storage_dir = os.path.join(self.data_dir, "storage")
        self.db_dir = os.path.join(self.data_dir, "mongita_data")
        os.makedirs(self.cfg_dir, exist_ok=True)
        os.makedirs(self.storage_dir, exist_ok=True)
        os.makedirs(self.db_dir, exist_ok=True)

        os.environ["GNU_MAU_CONFIG_DIR"] = self.cfg_dir
        os.environ["GNU_MAU_DATA_DIR"] = self.data_dir
        os.environ["GNUMAU_STORAGE_PATH"] = self.storage_dir
        os.environ["GNUMAU_DB_PATH"] = self.db_dir
        os.environ["MONGITA_DIR"] = self.db_dir
        os.environ["MAU_AI_IN_CONTAINER"] = "1"

    def _exit_isolated_env(self):
        for k, v in self._orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def _cleanup_window(self, win: MainWindow):
        try:
            if getattr(win, "timer", None) is not None:
                win.timer.stop()
            if getattr(win, "reminder_monitor", None) is not None:
                win.reminder_monitor.stop()
            if getattr(win, "client", None) is not None:
                win.client.close()
        finally:
            win.close()
            win.deleteLater()
            _get_qapp().processEvents()


class TestStaticAndPackaging(unittest.TestCase):
    """Static verification: py_compile, PyInstaller specs, separation, i18n."""

    def test_py_compile_all_created_and_modified_python_files(self):
        targets = [
            "project_vault_tab.py",
            "agent-harness/cli_anything/gnu_mau/core/vault.py",
            "scripts/migrate_txt_to_md.py",
            "utils.py",
            "i18n.py",
            "notes_cards_view.py",
            "project_note_tab.py",
            "setting_tab.py",
            "main.py",
            "project_tab.py",
            "agent-harness/cli_anything/gnu_mau/core/__init__.py",
            "agent-harness/cli_anything/gnu_mau/core/notes.py",
            "agent-harness/cli_anything/gnu_mau/core/reminders.py",
            "agent-harness/cli_anything/gnu_mau/gnu_mau_cli.py",
            "mau-ai",
            "mau_mcp.py",
            "project_reminder_tab.py",
            "project_diagram_tab.py",
            "tools.py",
        ]
        with tempfile.TemporaryDirectory(prefix="gnu_mau_pyc_") as tmpdir:
            for rel in targets:
                src = os.path.join(REPO_ROOT, rel)
                self.assertTrue(os.path.isfile(src), f"Missing target file: {rel}")
                cfile = os.path.join(tmpdir, rel.replace("/", "_") + ".pyc")
                py_compile.compile(src, cfile=cfile, doraise=True)

    def test_pyinstaller_specs_hiddenimports(self):
        for spec_name in ("setup.spec", "setup_linux.spec"):
            spec_path = os.path.join(REPO_ROOT, spec_name)
            with open(spec_path, "r", encoding="utf-8") as fh:
                content = fh.read()
            ast.parse(content, filename=spec_name)
            for mod in (
                "project_vault_tab",
                "notes_cards_view",
                "markdown2",
                "project_reminder_tab",
            ):
                self.assertIn(f"'{mod}'", content, f"{spec_name} missing hiddenimport {mod}")

    def test_note_tab_strict_separation_no_file_io(self):
        with open(os.path.join(REPO_ROOT, "project_note_tab.py"), "r", encoding="utf-8") as fh:
            note_tab_src = fh.read()
        for forbidden in ("storage_dir", ".txt", ".md", "markdown2", "open("):
            self.assertNotIn(forbidden, note_tab_src)

    def test_i18n_en_and_es_keys_present(self):
        required_keys = [
            "tab_project", "tab_information", "tab_todo", "tab_note", "tab_vault",
            "tab_diagram", "tab_reminders", "visible_tabs_section",
            "tab_project_always_visible", "tab_shown_from_search",
            "global_kind_vault", "global_kind_note",
            "search_vault", "new_vault_doc", "new_vault_doc_title",
            "vault_doc_name_label", "vault_doc_name_placeholder",
            "vault_doc_name_required", "rename_vault_doc",
            "vault_doc_name_prompt", "vault_doc_already_exists",
            "confirm_delete_selected_vault_docs", "vault_doc_deleted_title",
            "vault_docs_deleted_count", "vault_editor_placeholder",
            "vault_edit_tooltip", "vault_preview_tooltip",
        ]
        for lang in ("en", "es"):
            for k in required_keys:
                self.assertIn(k, TRANSLATIONS[lang], f"Missing {lang} i18n key: {k}")
                self.assertTrue(TRANSLATIONS[lang][k].strip())


class TestUIAndSettingsVaultNotes(_IsolatedEnvMixin, unittest.TestCase):
    """Full offscreen Qt tests for SettingTab, Vault, Quick Notes, GlobalSearch, themes & i18n."""

    def setUp(self):
        _get_qapp()
        self._enter_isolated_env()
        set_language("en")
        self.win = MainWindow()
        self.win.resize(1100, 720)
        self.win.show()
        _get_qapp().processEvents()

    def tearDown(self):
        self._cleanup_window(self.win)
        self._exit_isolated_env()

    def test_setting_tab_visible_tabs_layout_2_rows_and_7_checkboxes(self):
        st = self.win.setting_tab
        self.assertEqual(st.visible_tabs_layout.rowCount(), 2)
        self.assertEqual(len(st.tab_visibility_checkboxes), 7)

        expected_keys = ("project", "information", "todo", "note", "vault", "diagram", "reminders")
        for key in expected_keys:
            cb = st.tab_visibility_checkboxes[key]
            self.assertIsInstance(cb, utils.VisibleCheckBox)
            self.assertTrue(cb.isChecked())

        # Project checkbox must be mandatory / disabled
        proj_cb = st.tab_visibility_checkboxes["project"]
        self.assertFalse(proj_cb.isEnabled())
        self.assertEqual(proj_cb.toolTip(), tr("tab_project_always_visible"))

        # All 6 optional tabs enabled
        for key in utils.OPTIONAL_TAB_KEYS:
            self.assertTrue(st.tab_visibility_checkboxes[key].isEnabled())

    def test_normalize_visible_tabs_and_config_persistence(self):
        self.assertEqual(
            utils.normalize_visible_tabs(None),
            {k: True for k in utils.OPTIONAL_TAB_KEYS},
        )
        normalized = utils.normalize_visible_tabs(
            {"vault": False, "note": None, "extra_ignored": False, "todo": 0}
        )
        self.assertFalse(normalized["vault"])
        self.assertFalse(normalized["todo"])
        self.assertTrue(normalized["note"])
        self.assertNotIn("extra_ignored", normalized)

        # Toggle vault off in SettingTab and verify config.json persistence
        self.win.setting_tab.tab_visibility_checkboxes["vault"].setChecked(False)
        _get_qapp().processEvents()

        cfg_path = utils.get_config_path()
        with open(cfg_path, "r", encoding="utf-8") as fh:
            persisted = json.load(fh)
        self.assertFalse(persisted["visible_tabs"]["vault"])
        self.assertTrue(persisted["visible_tabs"]["note"])

        reloaded = utils.load_config()
        self.assertFalse(reloaded["visible_tabs"]["vault"])

    def test_hide_active_vault_redirects_to_project_tab_and_ctrl_k_reactivates(self):
        pid = self.win.current_project_id
        self.assertTrue(pid and pid != "default_project_id")
        pdir = os.path.join(self.storage_dir, pid)
        os.makedirs(pdir, exist_ok=True)
        md_path = os.path.join(pdir, "runbook.md")
        txt_path = os.path.join(pdir, "legacy_ignored.txt")
        with open(md_path, "w", encoding="utf-8") as fh:
            fh.write("# Runbook\n\nDeployment checklist secretword42.\n")
        with open(txt_path, "w", encoding="utf-8") as fh:
            fh.write("legacy txt secretword42 should not appear\n")

        vault_idx = self.win._tab_key_map["vault"][0]
        self.win.tabs.setCurrentWidget(self.win.project_vault_tab)
        self.assertIs(self.win.tabs.currentWidget(), self.win.project_vault_tab)

        # Hide vault while active -> must redirect to project_tab
        self.win.setting_tab.tab_visibility_checkboxes["vault"].setChecked(False)
        _get_qapp().processEvents()
        self.assertFalse(self.win.tabs.isTabVisible(vault_idx))
        self.assertIs(self.win.tabs.currentWidget(), self.win.project_tab)
        self.assertFalse(self.win.is_tab_visible("vault"))

        # Open GlobalSearchDialog (Ctrl+K index)
        dlg = GlobalSearchDialog(self.win)
        dlg._apply_filter("secretword42")
        matched_entries = []
        for i in range(dlg.results_list.count()):
            data = dlg.results_list.item(i).data(Qt.UserRole)
            if isinstance(data, dict):
                matched_entries.append(data)

        # Must find runbook.md (vault) and NEVER legacy_ignored.txt
        self.assertEqual(len(matched_entries), 1)
        self.assertEqual(matched_entries[0]["kind"], "vault")
        self.assertEqual(matched_entries[0]["title"], "runbook.md")

        # Activate result -> vault becomes visible, opens doc, syncs SettingTab & config.json
        dlg._on_item_activated(dlg.results_list.item(0))
        _get_qapp().processEvents()

        self.assertTrue(self.win.tabs.isTabVisible(vault_idx))
        self.assertIs(self.win.tabs.currentWidget(), self.win.project_vault_tab)
        self.assertEqual(
            os.path.abspath(self.win.project_vault_tab.current_doc_file),
            os.path.abspath(md_path),
        )
        self.assertTrue(self.win.setting_tab.tab_visibility_checkboxes["vault"].isChecked())
        self.assertTrue(utils.load_config()["visible_tabs"]["vault"])
        self.assertTrue(self.win.snackbar.isVisible())
        self.assertIn(tr("tab_vault"), self.win.snackbar.label.text())
        dlg.deleteLater()

    def test_notes_cards_strict_mongita_focus_and_key_delete(self):
        pid = self.win.current_project_id
        # Put decoy files on disk to verify ProjectNoteTab ignores filesystem
        pdir = os.path.join(self.storage_dir, pid)
        os.makedirs(pdir, exist_ok=True)
        with open(os.path.join(pdir, "decoy.md"), "w", encoding="utf-8") as fh:
            fh.write("# Decoy\n")
        with open(os.path.join(pdir, "decoy.txt"), "w", encoding="utf-8") as fh:
            fh.write("decoy txt")

        # Insert 2 Mongita quick notes directly into db.notes
        res1 = self.win.db.notes.insert_one({
            "project_id": pid,
            "title": "Alpha Card",
            "content": "First quick note",
            "note_type": "card",
            "pinned": True,
            "color": "#3b82f6",
            "created_at": "2026-12-20T10:00:00",
            "updated_at": "2026-12-20T10:00:00",
        })
        res2 = self.win.db.notes.insert_one({
            "project_id": pid,
            "title": "Beta Card",
            "content": "Second quick note",
            "note_type": "card",
            "pinned": False,
            "color": "#10b981",
            "created_at": "2026-12-20T11:00:00",
            "updated_at": "2026-12-20T11:00:00",
        })
        id1, id2 = str(res1.inserted_id), str(res2.inserted_id)

        self.win.tabs.setCurrentWidget(self.win.project_note_tab)
        _get_qapp().processEvents()

        cards_view = self.win.project_note_tab.cards_view
        self.assertEqual(len(cards_view._card_widgets), 2)
        titles = [w._full_title for w in cards_view._card_widgets]
        # Pinned Alpha Card comes first
        self.assertEqual(titles, ["Alpha Card", "Beta Card"])

        # Filter out Beta Card, then focus_note_by_id(id2) should clear filter and find it
        self.win.project_note_tab.search_input.setText("Alpha")
        _get_qapp().processEvents()
        self.assertEqual(len(cards_view._filtered_widgets), 1)

        with patch.object(cards_view, "open_edit_card_dialog") as mock_edit:
            found = self.win.project_note_tab.focus_note_by_id(id2, open_editor=True)
            self.assertTrue(found)
            mock_edit.assert_called_once_with(id2)
        self.assertEqual(self.win.project_note_tab.search_input.text(), "")
        self.assertEqual(len(cards_view._filtered_widgets), 2)

        # Check card 2 and trigger Qt.Key_Delete on NotesCardGridWidget
        card2 = next(w for w in cards_view._filtered_widgets if w.note_id == id2)
        card2.set_checked(True)
        _get_qapp().processEvents()
        self.assertTrue(cards_view.selection_bar.isVisible())

        del_evt = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Delete, Qt.NoModifier)
        cards_view.keyPressEvent(del_evt)
        _get_qapp().processEvents()
        self.assertTrue(cards_view.confirmation_widget.isVisible())

        cards_view.confirm_deletion()
        _get_qapp().processEvents()
        self.assertEqual(len(cards_view._card_widgets), 1)
        self.assertIsNone(self.win.db.notes.find_one({"_id": res2.inserted_id}))
        # Decoy files on disk must be untouched
        self.assertTrue(os.path.isfile(os.path.join(pdir, "decoy.md")))
        self.assertTrue(os.path.isfile(os.path.join(pdir, "decoy.txt")))

    def test_vault_tab_md_only_shortcuts_crud_and_sanitization(self):
        pid = self.win.current_project_id
        pdir = os.path.join(self.storage_dir, pid)
        os.makedirs(pdir, exist_ok=True)
        with open(os.path.join(pdir, "arch.md"), "w", encoding="utf-8") as fh:
            fh.write("# Architecture\n\n> Important note\n\n```python\nx = 1\n```\n")
        with open(os.path.join(pdir, "ignored.txt"), "w", encoding="utf-8") as fh:
            fh.write("legacy txt ignored")
        os.makedirs(os.path.join(pdir, "dir_ending.md"), exist_ok=True)

        vt = self.win.project_vault_tab
        self.win.tabs.setCurrentWidget(vt)
        _get_qapp().processEvents()

        # Only real .md files appear
        self.assertEqual(vt.docs_list_widget.count(), 1)
        self.assertEqual(vt._get_item_display_name(vt.docs_list_widget.item(0)), "arch.md")

        # Open doc -> preview mode (index 1), HTML rendered, format buttons disabled
        vt.open_selected_doc(vt.docs_list_widget.item(0))
        self.assertEqual(vt.stack.currentIndex(), 1)
        self.assertTrue(vt.mode_btn.isChecked())
        self.assertIn("Architecture", vt.view_area.toHtml())
        self.assertTrue(all(not b.isEnabled() for b in vt.format_btns))

        # Switch to edit mode -> format buttons enabled, insert_md works
        vt.mode_btn.setChecked(False)
        self.assertEqual(vt.stack.currentIndex(), 0)
        self.assertTrue(all(b.isEnabled() for b in vt.format_btns))

        vt.edit_area.setPlainText("# Architecture\n\nUpdated via Ctrl+S\n")
        # Trigger Ctrl+S via MainWindow shortcut handler
        self.win._shortcut_save()
        with open(os.path.join(pdir, "arch.md"), "r", encoding="utf-8") as fh:
            self.assertIn("Updated via Ctrl+S", fh.read())

        # Trigger Ctrl+F via MainWindow shortcut handler
        vt.search_input.setText("arch")
        self.win._shortcut_focus_search()
        self.assertEqual(vt.search_input.selectedText(), "arch")
        vt.search_input.clear()

        # Trigger Ctrl+N via MainWindow shortcut handler (mock NewVaultDocDialog)
        with patch("project_vault_tab.NewVaultDocDialog") as mock_dlg_cls:
            inst = mock_dlg_cls.return_value
            inst.exec.return_value = QDialog.Accepted
            inst.get_filename.return_value = "guide.md"
            self.win._shortcut_new()

        guide_path = os.path.join(pdir, "guide.md")
        self.assertTrue(os.path.isfile(guide_path))
        self.assertEqual(vt.docs_list_widget.count(), 2)
        self.assertEqual(vt.stack.currentIndex(), 0)  # newly created doc opens in edit mode

        # Dialog inline validation (empty, .., duplicate)
        dlg = NewVaultDocDialog(vt, vault_dir=pdir)
        dlg.show()
        _get_qapp().processEvents()
        dlg.name_input.setText("   ")
        dlg._on_accept()
        self.assertTrue(dlg.error_label.isVisible())
        dlg.name_input.setText("..")
        dlg._on_accept()
        self.assertTrue(dlg.error_label.isVisible())
        dlg.name_input.setText("arch.md")
        dlg._on_accept()
        self.assertTrue(dlg.error_label.isVisible())
        self.assertEqual(ui_sanitize_vault("../../evil.md"), "evil.md")
        self.assertEqual(ui_sanitize_vault(".."), "")
        self.assertEqual(ui_sanitize_vault(".md"), "")
        dlg.close()
        dlg.deleteLater()

        # Key_Delete on docs_list_widget triggers inline delete confirmation
        vt.docs_list_widget.setCurrentRow(0)
        del_evt = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Delete, Qt.NoModifier)
        handled = vt.eventFilter(vt.docs_list_widget, del_evt)
        self.assertTrue(handled)
        self.assertTrue(vt.confirmation_widget.isVisible())
        vt.confirm_deletion()
        self.assertFalse(os.path.exists(os.path.join(pdir, "arch.md")))
        self.assertEqual(vt.docs_list_widget.count(), 1)

    def test_project_lifecycle_propagation_and_retranslate(self):
        # show_create_project_form disables and clears vault & note tabs
        self.win.show_create_project_form()
        self.assertIsNone(self.win.project_vault_tab.project_id)
        self.assertFalse(self.win.project_vault_tab.isEnabled())
        self.assertEqual(self.win.project_vault_tab.current_project_name, "")
        self.assertIsNone(self.win.project_note_tab.project_id)
        self.assertFalse(self.win.project_note_tab.isEnabled())

        # Create a brand new project via ProjectTab.save_project_metadata
        self.win.project_tab.name_input.setText("Phoenix")
        self.win.project_tab.description_input.setPlainText("Next-gen service")
        self.win.project_tab.save_project_metadata()
        _get_qapp().processEvents()

        new_pid = self.win.current_project_id
        self.assertEqual(self.win.project_vault_tab.project_id, new_pid)
        self.assertTrue(self.win.project_vault_tab.isEnabled())
        self.assertEqual(self.win.project_vault_tab.current_project_name, "Phoenix")
        self.assertIn("Phoenix", self.win.project_vault_tab.project_header_label.text())
        self.assertEqual(self.win.project_note_tab.project_id, new_pid)

        # Rename existing project -> propagates to project_vault_tab
        self.win.project_tab.name_input.setText("Phoenix v2")
        self.win.project_tab.save_project_metadata()
        self.assertEqual(self.win.project_vault_tab.current_project_name, "Phoenix v2")
        self.assertIn("Phoenix v2", self.win.project_vault_tab.project_header_label.text())

        # Switch back to first project via display_project_info
        first_item = self.win.project_list_widget.item(0)
        self.win.display_project_info(first_item)
        self.assertEqual(self.win.project_vault_tab.project_id, first_item.data(Qt.UserRole))
        self.assertEqual(self.win.project_vault_tab.current_project_name, self.win.current_project_name)

        # Language switch EN -> ES -> EN updates tabs, vault, notes, settings
        set_language("es")
        self.win.retranslate_ui()
        vault_idx = self.win._tab_key_map["vault"][0]
        note_idx = self.win._tab_key_map["note"][0]
        self.assertEqual(self.win.tabs.tabText(vault_idx), "Baúl")
        self.assertEqual(self.win.tabs.tabText(note_idx), "Notas")
        self.assertEqual(self.win.project_vault_tab.new_doc_btn.text(), "Nuevo documento")
        self.assertEqual(self.win.setting_tab.tab_visibility_checkboxes["vault"].text(), "Baúl")

        # Theme switch dark_theme <-> light_theme
        self.assertTrue(self.win.apply_theme("dark_theme"))
        self.assertTrue(self.win._dark_theme)
        self.assertTrue(self.win.apply_theme("light_theme"))
        self.assertFalse(self.win._dark_theme)


class TestCliAndMcpIntegration(_IsolatedEnvMixin, unittest.TestCase):
    """Tests mau-ai CLI, mau_mcp.py JSON-RPC 2.0 server, core/notes, core/vault, and gnu_mau_cli."""

    def setUp(self):
        self._enter_isolated_env()
        from cli_anything.gnu_mau.core import create_project

        self.proj_alpha = create_project("Alpha App", "Main service")
        self.proj_alpha2 = create_project("Alpha Beta", "Secondary service")
        self.pid = self.proj_alpha["_id"]

    def tearDown(self):
        self._exit_isolated_env()

    def _run_mau_ai(self, *args):
        env = os.environ.copy()
        return subprocess.run(
            [sys.executable, os.path.join(REPO_ROOT, "mau-ai"), *args],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_mau_ai_needs_project_notes_vault_and_security(self):
        # status & list-projects
        st = self._run_mau_ai("status")
        self.assertEqual(st.returncode, 0, st.stderr)
        self.assertTrue(json.loads(st.stdout)["enabled"])

        lp = self._run_mau_ai("list-projects")
        self.assertEqual(lp.returncode, 0)
        self.assertEqual(len(json.loads(lp.stdout)), 2)

        # Missing project -> exit 2 + needs_project
        np = self._run_mau_ai("list-vault")
        self.assertEqual(np.returncode, 2)
        payload = json.loads(np.stdout)
        self.assertEqual(payload["status"], "needs_project")
        self.assertEqual(payload["action_required"], "ask_user")
        self.assertEqual(len(payload["projects"]), 2)

        # Ambiguous project -> exit 2 + ambiguous_project
        amb = self._run_mau_ai("list-notes", "-p", "Alpha")
        self.assertEqual(amb.returncode, 2)
        self.assertEqual(json.loads(amb.stdout)["status"], "ambiguous_project")

        # Nonexistent project -> exit 2 + project_not_found
        nf = self._run_mau_ai("list-notes", "-p", "Nonexistent")
        self.assertEqual(nf.returncode, 2)
        self.assertEqual(json.loads(nf.stdout)["status"], "project_not_found")

        # Quick notes (Mongita cards)
        an = self._run_mau_ai(
            "add-note", "-p", "Alpha App", "-t", "Standup",
            "-c", "Line1\\nLine2", "--pinned", "--color", "#3b82f6"
        )
        self.assertEqual(an.returncode, 0, an.stderr)
        created_note = json.loads(an.stdout)
        self.assertEqual(created_note["note_type"], "card")
        self.assertTrue(created_note["pinned"])
        self.assertEqual(created_note["color"], "#3b82f6")
        self.assertIn("Line1\nLine2", created_note["content"])

        ln = self._run_mau_ai("list-notes", "-p", "Alpha App")
        self.assertEqual(ln.returncode, 0)
        self.assertEqual(len(json.loads(ln.stdout)), 1)

        gn = self._run_mau_ai("get-note", "-p", "Alpha App", "-n", "Standup")
        self.assertEqual(gn.returncode, 0)
        self.assertEqual(json.loads(gn.stdout)["id"], created_note["id"])

        # Vault .md CRUD
        av = self._run_mau_ai("add-vault", "-p", "Alpha App", "-n", "spec.md", "-c", "# Spec\\nHello")
        self.assertEqual(av.returncode, 0, av.stderr)
        vdoc = json.loads(av.stdout)
        self.assertEqual(vdoc["filename"], "spec.md")
        self.assertTrue(vdoc["created"])

        # --no-overwrite fails if already exists
        av_dup = self._run_mau_ai("add-vault", "-p", "Alpha App", "-n", "spec.md", "-c", "dup", "--no-overwrite")
        self.assertNotEqual(av_dup.returncode, 0)

        # Reject .txt
        av_txt = self._run_mau_ai("add-vault", "-p", "Alpha App", "-n", "legacy.txt", "-c", "nope")
        self.assertNotEqual(av_txt.returncode, 0)
        self.assertIn(".txt", av_txt.stderr)

        # Invalid names / traversal
        for bad in ("..", ".", "../..", ".md", "..md", "../bad.txt"):
            r = self._run_mau_ai("add-vault", "-p", "Alpha App", "-n", bad, "-c", "x")
            self.assertNotEqual(r.returncode, 0, f"Expected failure for {bad!r}")

        # Traversal prefix with valid basename is clamped strictly inside project vault_dir
        r_trav = self._run_mau_ai("add-vault", "-p", "Alpha App", "-n", "../../escape.md", "-c", "safe")
        self.assertEqual(r_trav.returncode, 0)
        escaped_outside = os.path.abspath(os.path.join(self.storage_dir, self.pid, "../../escape.md"))
        self.assertFalse(os.path.exists(escaped_outside))
        self.assertTrue(os.path.isfile(os.path.join(self.storage_dir, self.pid, "escape.md")))

        # Verify list-vault ignores .txt on disk
        with open(os.path.join(self.storage_dir, self.pid, "stray.txt"), "w", encoding="utf-8") as fh:
            fh.write("stray")
        lv = self._run_mau_ai("list-vault", "-p", "Alpha App")
        self.assertEqual(lv.returncode, 0)
        fnames = [d["filename"] for d in json.loads(lv.stdout)]
        self.assertEqual(fnames, ["escape.md", "spec.md"])

        # Disable AI integration -> blocks writes
        with open(os.path.join(self.cfg_dir, "config.json"), "w", encoding="utf-8") as fh:
            json.dump({"enable_ai_integration": False}, fh)
        blocked = self._run_mau_ai("add-vault", "-p", "Alpha App", "-n", "blocked.md", "-c", "x")
        self.assertEqual(blocked.returncode, 1)
        self.assertFalse(json.loads(blocked.stdout)["enabled"])

    def test_mau_mcp_stdio_jsonrpc_full_flow(self):
        requests_payload = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "mau_list_vault", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {
                "name": "mau_add_note",
                "arguments": {"project": "Alpha App", "title": "MCP Card", "content": "Card body", "pinned": True, "color": "#10b981"},
            }},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {
                "name": "mau_list_notes", "arguments": {"project": "Alpha App"},
            }},
            {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {
                "name": "mau_get_note", "arguments": {"project": "Alpha App", "name": "MCP Card"},
            }},
            {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {
                "name": "mau_add_vault_md",
                "arguments": {"project": "Alpha App", "filename": "design.md", "content": "# Design\nOK"},
            }},
            {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {
                "name": "mau_get_vault_md",
                "arguments": {"project": "Alpha App", "filename": "design.md"},
            }},
            {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {
                "name": "mau_add_vault_md",
                "arguments": {"project": "Alpha App", "filename": "bad.txt", "content": "nope"},
            }},
            {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {
                "name": "mau_get_vault_md",
                "arguments": {"project": "Alpha App", "filename": ".."},
            }},
            {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {
                "name": "mau_add_vault_md",
                "arguments": {"project": "Alpha App", "filename": "../../etc/passwd", "content": "clamped"},
            }},
            {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {
                "name": "mau_add_note",
                "arguments": {"project": "Alpha App", "title": "Bad Color", "content": "x", "color": "#123456"},
            }},
        ]
        stdin_text = "\n".join(json.dumps(r) for r in requests_payload) + "\n"
        proc = subprocess.run(
            [sys.executable, os.path.join(REPO_ROOT, "mau_mcp.py")],
            input=stdin_text,
            capture_output=True,
            text=True,
            env=os.environ.copy(),
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        responses = {json.loads(line)["id"]: json.loads(line) for line in proc.stdout.strip().splitlines()}

        # initialize & ping
        self.assertEqual(responses[1]["result"]["serverInfo"]["name"], "gnu-mau-mcp")
        self.assertEqual(responses[2]["result"], {})

        # tools/list includes all 15 tools
        tool_names = {t["name"] for t in responses[3]["result"]["tools"]}
        for expected in (
            "mau_status", "mau_list_projects", "mau_create_project",
            "mau_list_todos", "mau_add_todo",
            "mau_list_notes", "mau_get_note", "mau_add_note",
            "mau_list_vault", "mau_get_vault_md", "mau_add_vault_md",
            "mau_list_reminders", "mau_add_reminder", "mau_complete_reminder",
            "mau_create_mindmap",
        ):
            self.assertIn(expected, tool_names)

        # id=4 needs_project
        r4 = json.loads(responses[4]["result"]["content"][0]["text"])
        self.assertEqual(r4["status"], "needs_project")
        self.assertFalse(responses[4]["result"]["isError"])

        # id=5,6,7 notes cards
        r5 = json.loads(responses[5]["result"]["content"][0]["text"])
        self.assertEqual(r5["status"], "ok")
        self.assertEqual(r5["note"]["note_type"], "card")
        r6 = json.loads(responses[6]["result"]["content"][0]["text"])
        self.assertEqual(len(r6["notes"]), 1)
        r7 = json.loads(responses[7]["result"]["content"][0]["text"])
        self.assertEqual(r7["note"]["content"], "Card body")

        # id=8,9 vault md
        r8 = json.loads(responses[8]["result"]["content"][0]["text"])
        self.assertEqual(r8["document"]["filename"], "design.md")
        r9 = json.loads(responses[9]["result"]["content"][0]["text"])
        self.assertEqual(r9["document"]["content"], "# Design\nOK")

        # id=10 .txt rejected, id=11 ".." rejected, id=13 invalid color rejected
        self.assertTrue(responses[10]["result"]["isError"])
        self.assertTrue(responses[11]["result"]["isError"])
        self.assertTrue(responses[13]["result"]["isError"])

        # id=12 traversal clamped inside vault_dir as passwd.md
        r12 = json.loads(responses[12]["result"]["content"][0]["text"])
        expected_clamped = os.path.join(self.storage_dir, self.pid, "passwd.md")
        self.assertEqual(os.path.abspath(r12["document"]["path"]), os.path.abspath(expected_clamped))
        self.assertTrue(os.path.isfile(expected_clamped))

    def test_core_notes_and_vault_and_optional_click_cli(self):
        from cli_anything.gnu_mau.core.notes import (
            create_quick_note, delete_quick_note, get_note, list_notes, update_quick_note,
        )
        from cli_anything.gnu_mau.core.vault import (
            delete_vault_doc, get_vault_doc, list_vault_docs, rename_vault_doc, save_vault_doc,
        )

        n = create_quick_note(self.pid, "Core Note", "Body", pinned=False, color="#f59e0b")
        self.assertEqual(n["note_type"], "card")
        updated = update_quick_note(self.pid, n["id"], content="Updated", pinned=True)
        self.assertTrue(updated["pinned"])
        self.assertEqual(get_note(self.pid, "Core Note")["content"], "Updated")
        self.assertEqual(len(list_notes(self.pid)), 1)
        delete_quick_note(self.pid, n["id"])
        self.assertEqual(len(list_notes(self.pid)), 0)

        save_vault_doc(self.pid, "readme", "# Hi", overwrite=False)
        self.assertEqual(get_vault_doc(self.pid, "readme.md")["content"], "# Hi")
        rename_vault_doc(self.pid, "readme.md", "docs.md")
        self.assertEqual([d["filename"] for d in list_vault_docs(self.pid)], ["docs.md"])
        with self.assertRaises(ValueError):
            save_vault_doc(self.pid, "forbidden.txt", "x")
        delete_vault_doc(self.pid, "docs.md")
        self.assertEqual(list_vault_docs(self.pid), [])

        # If click is available in the environment, test gnu_mau_cli commands end-to-end
        try:
            from click.testing import CliRunner
            from cli_anything.gnu_mau.gnu_mau_cli import cli as gnu_cli
        except ImportError:
            return

        runner = CliRunner()
        res = runner.invoke(
            gnu_cli,
            ["--json", "--db-path", self.db_dir, "note", "new", "-p", self.pid, "-t", "CLI Card", "-c", "Hello", "--pinned"],
        )
        self.assertEqual(res.exit_code, 0, res.output)
        card = json.loads(res.output)
        self.assertEqual(card["title"], "CLI Card")

        res_list = runner.invoke(gnu_cli, ["--json", "--db-path", self.db_dir, "note", "list", "-p", self.pid])
        self.assertEqual(res_list.exit_code, 0, res_list.output)
        self.assertEqual(len(json.loads(res_list.output)), 1)

        res_vnew = runner.invoke(
            gnu_cli,
            ["--json", "--db-path", self.db_dir, "vault", "new", "-p", self.pid, "-n", "cli_doc.md", "-c", "# CLI"],
        )
        self.assertEqual(res_vnew.exit_code, 0, res_vnew.output)
        self.assertEqual(json.loads(res_vnew.output)["filename"], "cli_doc.md")

        res_vshow = runner.invoke(
            gnu_cli,
            ["--json", "--db-path", self.db_dir, "vault", "show", "-p", self.pid, "cli_doc.md"],
        )
        self.assertEqual(res_vshow.exit_code, 0, res_vshow.output)
        self.assertEqual(json.loads(res_vshow.output)["content"], "# CLI")

        res_vren = runner.invoke(
            gnu_cli,
            ["--json", "--db-path", self.db_dir, "vault", "rename", "-p", self.pid, "cli_doc.md", "cli_doc2.md"],
        )
        self.assertEqual(res_vren.exit_code, 0, res_vren.output)

        res_vdel = runner.invoke(
            gnu_cli,
            ["--json", "--db-path", self.db_dir, "vault", "delete", "-p", self.pid, "cli_doc2.md"],
        )
        self.assertEqual(res_vdel.exit_code, 0, res_vdel.output)


class TestMigrationScript(unittest.TestCase):
    """Tests scripts/migrate_txt_to_md.py on isolated fixtures."""

    def test_qt_html_consecutive_pre_merge_and_elements(self):
        qt_html = """<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.0//EN" "http://www.w3.org/TR/REC-html40/strict.dtd">
<html><head><meta name="qrichtext" content="1" /><style type="text/css">p, li { white-space: pre-wrap; }</style></head>
<body>
<h1>Deploy Guide</h1>
<p>Run <span style="font-weight:700;">bold</span> and <span style="font-style:italic;">italic</span> with <span style="font-family:'Consolas';">cmd</span> &amp; <a href="https://example.com">docs</a>.</p>
<pre>echo "line 1"</pre>
<pre>echo "line 2"</pre>
<p><br /></p>
<pre>echo "line 3"</pre>
<ul><li class="unchecked">Pending task</li><li class="checked">Done task</li></ul>
<blockquote><p>Quoted text</p></blockquote>
</body></html>"""
        md, kind = migrate_txt_to_md.convert_txt_to_markdown(qt_html)
        self.assertEqual(kind, "qt_html")
        self.assertFalse(migrate_txt_to_md.has_html_remnants(md))
        self.assertIn("# Deploy Guide", md)
        self.assertIn("**bold**", md)
        self.assertIn("*italic*", md)
        self.assertIn("`cmd`", md)
        self.assertIn("[docs](https://example.com)", md)
        self.assertIn("- [ ] Pending task", md)
        self.assertIn("- [x] Done task", md)
        self.assertIn("> Quoted text", md)
        # All 3 consecutive <pre> blocks merged into a single fenced block (2 triple-backtick fences)
        self.assertEqual(md.count("```"), 2)
        self.assertIn('echo "line 1"\necho "line 2"\n\necho "line 3"', md)

    def test_dry_run_vs_apply_collisions_backup_sha256_report(self):
        with tempfile.TemporaryDirectory(prefix="gnu_mau_mig_") as root:
            storage = os.path.join(root, "storage")
            pdir = os.path.join(storage, "proj1")
            os.makedirs(pdir, exist_ok=True)

            html_src = os.path.join(pdir, "notes.txt")
            plain_src = os.path.join(pdir, "plain.txt")
            coll_existing = os.path.join(pdir, "collide.md")
            coll_src = os.path.join(pdir, "collide.txt")

            with open(html_src, "w", encoding="utf-8") as fh:
                fh.write("<html><body><h2>Title</h2><pre>a = 1</pre><pre>b = 2</pre></body></html>")
            with open(plain_src, "w", encoding="utf-8") as fh:
                fh.write("Line A\r\n\r\n\r\n\r\nLine B   \r\n")
            with open(coll_existing, "w", encoding="utf-8") as fh:
                fh.write("# Existing Markdown\n")
            with open(coll_src, "w", encoding="utf-8") as fh:
                fh.write("Plain collision content\n")

            def _read_bytes(path):
                with open(path, "rb") as _fh:
                    return _fh.read()

            def _read_text(path):
                with open(path, "r", encoding="utf-8") as _fh:
                    return _fh.read()

            orig_hashes = {
                "proj1/notes.txt": hashlib.sha256(_read_bytes(html_src)).hexdigest(),
                "proj1/plain.txt": hashlib.sha256(_read_bytes(plain_src)).hexdigest(),
                "proj1/collide.txt": hashlib.sha256(_read_bytes(coll_src)).hexdigest(),
            }

            script_path = os.path.join(SCRIPTS_DIR, "migrate_txt_to_md.py")

            # 1. --dry-run (nothing modified, no backup dir)
            dry = subprocess.run(
                [sys.executable, script_path, "--dry-run", storage],
                capture_output=True, text=True, check=True,
            )
            dry_rep = json.loads(dry.stdout)
            self.assertEqual(dry_rep["mode"], "dry_run")
            self.assertEqual(dry_rep["txt_found"], 3)
            self.assertEqual(dry_rep["remaining_txt"], 3)
            self.assertIsNone(dry_rep["backup_dir"])
            self.assertTrue(os.path.isfile(html_src))
            self.assertFalse(os.path.exists(os.path.join(pdir, "collide_migrated.md")))

            # 2. --apply
            app = subprocess.run(
                [sys.executable, script_path, "--apply", storage],
                capture_output=True, text=True, check=True,
            )
            app_rep = json.loads(app.stdout)
            self.assertEqual(app_rep["mode"], "apply")
            self.assertEqual(app_rep["txt_found"], 3)
            self.assertEqual(app_rep["migrated_count"], 3)
            self.assertEqual(app_rep["remaining_txt"], 0)

            bdir = app_rep["backup_dir"]
            self.assertTrue(os.path.isdir(bdir))
            report_file = os.path.join(bdir, "migration_report.json")
            self.assertTrue(os.path.isfile(report_file))

            # Verify backup SHA-256 matches originals and report
            for entry in app_rep["entries"]:
                rel = entry["relative_path"]
                bpath = entry["backup_path"]
                self.assertTrue(os.path.isfile(bpath))
                bhash = hashlib.sha256(_read_bytes(bpath)).hexdigest()
                self.assertEqual(bhash, entry["sha256"])
                self.assertEqual(bhash, orig_hashes[rel])

            # Verify collision preserved existing.md and created collide_migrated.md
            self.assertEqual(_read_text(coll_existing), "# Existing Markdown\n")
            coll_mig = os.path.join(pdir, "collide_migrated.md")
            self.assertTrue(os.path.isfile(coll_mig))
            self.assertEqual(_read_text(coll_mig), "Plain collision content\n")

            # Verify merged <pre> in notes.md and normalized plain.md
            notes_md = _read_text(os.path.join(pdir, "notes.md"))
            self.assertEqual(notes_md.count("```"), 2)
            self.assertIn("a = 1\nb = 2", notes_md)
            self.assertFalse(migrate_txt_to_md.has_html_remnants(notes_md))

            plain_md = _read_text(os.path.join(pdir, "plain.md"))
            self.assertEqual(plain_md, "Line A\n\nLine B\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
