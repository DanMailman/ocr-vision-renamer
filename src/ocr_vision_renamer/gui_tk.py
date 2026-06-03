from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional, Set

from .core import (
    RenameSettings,
    RenameProposal,
    apply_renames,
    init_openai_client,
    plan_renames,
)

# Optional: Pillow for richer image preview
try:
    from PIL import Image, ImageTk  # type: ignore
except ImportError:  # pragma: no cover
    Image = None      # type: ignore
    ImageTk = None    # type: ignore


class OCRRenamerGUI(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("OCR/Vision Image Renamer")
        self.geometry("1000x650")

        self.folder_var = tk.StringVar()
        self.recursive_var = tk.BooleanVar(value=True)
        self.max_len_var = tk.IntVar(value=80)

        self.root_dir: Optional[Path] = None
        self.proposals: List[RenameProposal] = []
        self.tree_iid_to_index: Dict[str, int] = {}
        self.row_selected: Dict[str, bool] = {}
        self.edited_rows: Set[str] = set()

        self.edit_entry: Optional[tk.Entry] = None
        self.edit_iid: Optional[str] = None
        self.edit_column: Optional[str] = None

        # Preview widgets
        self.preview_image_label: Optional[tk.Label] = None
        self.preview_text_var: tk.StringVar = tk.StringVar(value="(no image)")
        self.preview_photo: Optional["ImageTk.PhotoImage"] = None

        self._build_widgets()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_widgets(self) -> None:
        # Folder chooser
        top_frame = ttk.Frame(self)
        top_frame.pack(fill="x", padx=8, pady=8)

        ttk.Label(top_frame, text="Folder:").pack(side="left")
        entry = ttk.Entry(top_frame, textvariable=self.folder_var, width=60)
        entry.pack(side="left", padx=4)

        ttk.Button(top_frame, text="Browse...", command=self.on_browse).pack(
            side="left", padx=4
        )

        # Options
        opt_frame = ttk.Frame(self)
        opt_frame.pack(fill="x", padx=8, pady=(0, 8))

        ttk.Checkbutton(
            opt_frame,
            text="Recursive",
            variable=self.recursive_var,
        ).pack(side="left", padx=(0, 10))

        ttk.Label(opt_frame, text="Max name length:").pack(side="left", padx=(10, 2))
        ttk.Spinbox(
            opt_frame,
            from_=20,
            to=200,
            textvariable=self.max_len_var,
            width=5,
        ).pack(side="left")

        # Buttons
        btn_frame = ttk.Frame(self)
        btn_frame.pack(fill="x", padx=8, pady=(0, 8))

        ttk.Button(
            btn_frame, text="Generate Preview", command=self.on_generate_preview
        ).pack(side="left")

        ttk.Button(
            btn_frame, text="Apply Renames", command=self.on_apply_renames
        ).pack(side="left", padx=4)

        ttk.Button(
            btn_frame, text="Select All", command=self.on_select_all
        ).pack(side="left", padx=4)

        ttk.Button(
            btn_frame, text="Select None", command=self.on_select_none
        ).pack(side="left", padx=4)

        # Main center area: tree on the left, preview on the right
        center_frame = ttk.Frame(self)
        center_frame.pack(fill="both", expand=True, padx=8, pady=(0, 4))

        # Left: Treeview for preview
        tree_container = ttk.Frame(center_frame)
        tree_container.pack(side="left", fill="both", expand=True)

        columns = ("sel", "old", "new")
        self.tree = ttk.Treeview(tree_container, columns=columns, show="headings")
        self.tree.heading("sel", text="✓")
        self.tree.heading("old", text="Old name")
        self.tree.heading("new", text="New name")
        self.tree.column("sel", width=30, anchor="center")
        self.tree.column("old", width=260, anchor="w")
        self.tree.column("new", width=520, anchor="w")

        # Tag for manually edited rows
        self.tree.tag_configure("edited", background="#fff8b3")  # pale yellow

        vsb = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)

        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # Row selection toggle + editing
        self.tree.bind("<Button-1>", self.on_tree_click)
        self.tree.bind("<Double-1>", self.on_tree_double_click)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)

        # Right: single-image preview pane
        preview_frame = ttk.LabelFrame(center_frame, text="Preview")
        preview_frame.pack(side="right", fill="both", expand=False, padx=(8, 0))

        self.preview_image_label = tk.Label(
            preview_frame, bg="black", width=260, height=260
        )
        self.preview_image_label.pack(fill="both", expand=True, padx=4, pady=4)

        ttk.Label(
            preview_frame,
            textvariable=self.preview_text_var,
            wraplength=220,
            justify="center",
        ).pack(fill="x", padx=4, pady=(0, 4))

        # Log area
        log_frame = ttk.Frame(self)
        log_frame.pack(fill="both", expand=False, padx=8, pady=(0, 8))

        ttk.Label(log_frame, text="Log:").pack(anchor="w")
        self.log_text = tk.Text(log_frame, height=6, wrap="word")
        self.log_text.pack(fill="both", expand=True)

    # ------------------------------------------------------------------
    # Helper methods
    # ------------------------------------------------------------------

    def log(self, msg: str) -> None:
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        print(msg)

    def on_browse(self) -> None:
        folder = filedialog.askdirectory(
            parent=self, title="Select folder of images"
        )
        if folder:
            self.folder_var.set(folder)
            self.root_dir = Path(folder)

    def _get_root_dir(self) -> Optional[Path]:
        if self.root_dir is not None:
            return self.root_dir
        path_str = self.folder_var.get().strip()
        if not path_str:
            return None
        p = Path(path_str)
        if not p.exists():
            return None
        self.root_dir = p
        return p

    # ------------------------------------------------------------------
    # Preview + rename logic
    # ------------------------------------------------------------------

    def on_generate_preview(self) -> None:
        root_dir = self._get_root_dir()
        if root_dir is None:
            messagebox.showerror("Error", "Please select a valid folder first.")
            return

        settings = RenameSettings(
            recursive=self.recursive_var.get(),
            max_basename_chars=self.max_len_var.get(),
        )

        self.log(f"Generating preview for {root_dir} (recursive={settings.recursive})...")
        self.tree.delete(*self.tree.get_children())
        self.tree_iid_to_index.clear()
        self.row_selected.clear()
        self.edited_rows.clear()
        self._clear_preview()

        try:
            proposals = plan_renames(root_dir, settings)
        except Exception as e:
            messagebox.showerror("Error", f"Failed to generate preview:\n{e}")
            self.log(f"ERROR during preview: {e}")
            return

        self.proposals = proposals

        for idx, prop in enumerate(proposals):
            iid = str(idx)
            sel_mark = "✓"
            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(sel_mark, prop.old_path.name, prop.new_name),
            )
            self.tree_iid_to_index[iid] = idx
            self.row_selected[iid] = True

        # Auto-select first row and show preview
        if self.tree_iid_to_index:
            first_iid = next(iter(self.tree_iid_to_index.keys()))
            self.tree.selection_set(first_iid)
            self.tree.focus(first_iid)
            self._update_preview_for_row(first_iid)
        else:
            self._clear_preview()

        self.log(f"Preview generated: {len(proposals)} file(s) analyzed.")

    def on_apply_renames(self) -> None:
        root_dir = self._get_root_dir()
        if root_dir is None:
            messagebox.showerror("Error", "Please select a valid folder first.")
            return

        if not self.proposals:
            messagebox.showinfo("Nothing to do", "No preview available. Generate a preview first.")
            return

        selected_indices = [
            self.tree_iid_to_index[iid]
            for iid, selected in self.row_selected.items()
            if selected
        ]
        if not selected_indices:
            messagebox.showinfo("Nothing to do", "No rows are selected.")
            return

        to_rename: List[RenameProposal] = []
        for idx in selected_indices:
            prop = self.proposals[idx]
            if prop.old_path != prop.new_path:
                to_rename.append(prop)

        if not to_rename:
            messagebox.showinfo("Nothing to do", "No selected files need renaming.")
            return

        answer = messagebox.askyesno(
            "Confirm",
            f"Apply renames for {len(to_rename)} selected file(s)?",
        )
        if not answer:
            return

        settings = RenameSettings(
            recursive=self.recursive_var.get(),
            max_basename_chars=self.max_len_var.get(),
        )

        self.log(f"Applying renames to {len(to_rename)} file(s)...")

        try:
            apply_renames(root_dir, to_rename, settings)
        except Exception as e:
            messagebox.showerror("Error", f"Failed to apply renames:\n{e}")
            self.log(f"ERROR applying renames: {e}")
            return

        self.log("Renaming complete (see logs/ for undo info).")
        messagebox.showinfo("Done", "Renaming complete (see log for details).")

        # Refresh preview after rename
        self.on_generate_preview()

    # ------------------------------------------------------------------
    # Selection helpers
    # ------------------------------------------------------------------

    def on_select_all(self) -> None:
        for iid in self.tree_iid_to_index.keys():
            self.row_selected[iid] = True
            self.tree.set(iid, "sel", "✓")

    def on_select_none(self) -> None:
        for iid in self.tree_iid_to_index.keys():
            self.row_selected[iid] = False
            self.tree.set(iid, "sel", "")

    # ------------------------------------------------------------------
    # Tree interactions: selection + editing + open
    # ------------------------------------------------------------------

    def on_tree_click(self, event: tk.Event) -> str | None:
        """
        Single-click handler:
        - If click is on the 'sel' column, toggle that row's checkbox.
        - Otherwise, let Treeview handle selection as usual.
        """
        # Cancel any active edit
        self._cancel_edit()

        row = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)

        if not row:
            return None

        if col == "#1":  # 'sel' column
            current = self.row_selected.get(row, True)
            new_val = not current
            self.row_selected[row] = new_val
            self.tree.set(row, "sel", "✓" if new_val else "")
            # prevent the Treeview from also changing selection focus
            return "break"

        return None

    def on_tree_double_click(self, event: tk.Event) -> None:
        row = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        if not row:
            return

        if col == "#2":  # Old name -> open file
            self._open_file_for_row(row)
        elif col == "#3":  # New name -> edit
            self._begin_edit(row, "new")

    def on_tree_select(self, event: tk.Event) -> None:
        sel = self.tree.selection()
        if not sel:
            self._clear_preview()
            return
        iid = sel[0]
        self._update_preview_for_row(iid)

    # ------------------------------------------------------------------
    # File open + preview + editing logic
    # ------------------------------------------------------------------

    def _open_file_for_row(self, iid: str) -> None:
        idx = self.tree_iid_to_index.get(iid)
        if idx is None:
            return
        prop = self.proposals[idx]
        path = prop.old_path

        try:
            os.startfile(path)  # type: ignore[attr-defined]
        except Exception as e:
            messagebox.showerror("Error", f"Could not open file:\n{e}")
            self.log(f"ERROR opening file {path}: {e}")

    # --- preview ---

    def _clear_preview(self) -> None:
        if self.preview_image_label is not None:
            self.preview_image_label.config(image="")
        self.preview_photo = None
        self.preview_text_var.set("(no image)")

    def _update_preview_for_row(self, iid: str) -> None:
        idx = self.tree_iid_to_index.get(iid)
        if idx is None or not self.proposals:
            self._clear_preview()
            return

        prop = self.proposals[idx]
        path = prop.old_path

        if Image is None or ImageTk is None:
            # Pillow not installed
            self.preview_photo = None
            self.preview_text_var.set(
                f"{path.name}\n(Install Pillow for image preview.)"
            )
            if self.preview_image_label is not None:
                self.preview_image_label.config(image="")
            return

        try:
            img = Image.open(path)
            max_size = (260, 260)
            img.thumbnail(max_size, Image.LANCZOS)
            photo = ImageTk.PhotoImage(img)
            self.preview_photo = photo
            if self.preview_image_label is not None:
                self.preview_image_label.config(image=photo)
            self.preview_text_var.set(path.name)
        except Exception as e:
            self.preview_photo = None
            if self.preview_image_label is not None:
                self.preview_image_label.config(image="")
            self.preview_text_var.set(f"{path.name}\n(Preview error: {e})")

    # --- editing ---

    def _begin_edit(self, iid: str, column_id: str) -> None:
        """
        Begin editing the 'new' column for the given iid.
        """
        if column_id != "new":
            return

        # Get cell bounding box
        bbox = self.tree.bbox(iid, column_id)
        if not bbox:
            return

        x, y, width, height = bbox
        # Convert tree-relative coords to absolute inside the window
        x_root = self.tree.winfo_rootx() - self.winfo_rootx() + x
        y_root = self.tree.winfo_rooty() - self.winfo_rooty() + y

        value = self.tree.set(iid, column_id)

        self.edit_entry = tk.Entry(self, borderwidth=1)
        self.edit_entry.insert(0, value)
        self.edit_entry.select_range(0, "end")
        self.edit_entry.focus_set()
        self.edit_entry.place(x=x_root, y=y_root, width=width, height=height)

        self.edit_iid = iid
        self.edit_column = column_id

        self.edit_entry.bind("<Return>", self._commit_edit)
        self.edit_entry.bind("<Escape>", self._cancel_edit_event)
        self.edit_entry.bind("<FocusOut>", self._commit_edit)

    def _commit_edit(self, event: Optional[tk.Event] = None) -> None:
        if not self.edit_entry or not self.edit_iid or not self.edit_column:
            self._cancel_edit()
            return

        new_value = self.edit_entry.get().strip()
        iid = self.edit_iid
        col = self.edit_column

        # Update Treeview cell
        self.tree.set(iid, col, new_value)

        # Update underlying proposal.new_name and new_path
        idx = self.tree_iid_to_index.get(iid)
        if idx is not None and 0 <= idx < len(self.proposals):
            prop = self.proposals[idx]
            dir_path = prop.old_path.parent
            ext = prop.old_path.suffix

            if not new_value:
                # If user clears name, keep original name/path
                prop.new_path = prop.old_path
                prop.new_name = prop.old_path.name
            else:
                if not new_value.lower().endswith(ext.lower()):
                    new_value = new_value + ext
                new_name_only = os.path.basename(new_value)
                new_path = dir_path / new_name_only
                prop.new_path = new_path
                prop.new_name = new_name_only

            # Mark row as edited: highlight with yellow background
            self.edited_rows.add(iid)
            self.tree.item(iid, tags=("edited",))

        self._destroy_edit_entry()

    def _cancel_edit_event(self, event: Optional[tk.Event] = None) -> None:
        self._cancel_edit()

    def _cancel_edit(self) -> None:
        self._destroy_edit_entry()
        self.edit_iid = None
        self.edit_column = None

    def _destroy_edit_entry(self) -> None:
        if self.edit_entry is not None:
            try:
                self.edit_entry.destroy()
            except Exception:
                pass
        self.edit_entry = None

    # ----------------------------------------------------------------------
    # Entry point
    # ----------------------------------------------------------------------


def launch_gui() -> None:
    # Initialize OpenAI client first; fail fast if unavailable.
    ok = init_openai_client()
    if not ok:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "OpenAI not available",
            "This app requires a valid OPENAI_API_KEY and the 'openai' "
            "Python package.\n\nPlease set them up and restart.",
        )
        root.destroy()
        return

    app = OCRRenamerGUI()
    app.mainloop()


if __name__ == "__main__":
    launch_gui()
