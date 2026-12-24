"""Fenêtre principale : installateur personnalisé + hub « déjà installé »."""
from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from . import freesm_setup, net, paths, sources, ui_common as ui
from .installer import STEP_TITLES, run_install

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")


class MainWindow:
    def __init__(self, install_dir: Path):
        self.install_dir = Path(install_dir)
        self.installed = paths.is_installed(self.install_dir)
        self.cfg = paths.load_config(self.install_dir)
        self.events: queue.Queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker_running = False
        self.worker: threading.Thread | None = None
        self.summary: dict = {}
        self.current_username = ""

        self.root = ctk.CTk()
        self.root.title("Beyond Depth" if self.installed else "Beyond Depth — Installateur")
        self.root.configure(fg_color=ui.BG)
        self.root.resizable(False, False)
        ui.center_window(self.root, 1000, 640)
        ui.set_window_icon(self.root)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_sidebar()
        self._build_content()
        self._show("welcome")
        self.root.after(50, self._poll)

    # ------------------------------------------------------------------ Sidebar
    def _build_sidebar(self):
        sb = ctk.CTkFrame(self.root, width=318, fg_color=ui.SIDEBAR, corner_radius=0)
        sb.pack(side="left", fill="y")
        sb.pack_propagate(False)

        hero = ctk.CTkLabel(sb, text="", image=ui.ctk_image("assets/hero.png", (318, 250)))
        hero.pack(fill="x")

        ctk.CTkLabel(sb, text="BEYOND DEPTH", font=ui.font(27, "bold", ui.FONT_DISPLAY),
                     text_color=ui.GOLD).pack(pady=(10, 0))
        ctk.CTkLabel(sb, text="INSTALLATEUR TOUT-EN-UN", font=ui.font(10, "bold"),
                     text_color=ui.MUTED).pack(pady=(2, 12))

        sep = ctk.CTkFrame(sb, height=1, fg_color=ui.BORDER)
        sep.pack(fill="x", padx=28)

        feats = [
            ("Java 17 installé automatiquement", ui.TEAL),
            ("Freesm Launcher préconfiguré", ui.GOLD),
            ("477 mods + mises à jour GitHub", ui.TEAL),
            ("Aucun compte Microsoft requis", ui.GOLD),
        ]
        box = ctk.CTkFrame(sb, fg_color="transparent")
        box.pack(fill="x", padx=30, pady=(16, 0))
        for text, color in feats:
            row = ctk.CTkFrame(box, fg_color="transparent")
            row.pack(fill="x", pady=5)
            ctk.CTkLabel(row, text="●", font=ui.font(10), text_color=color, width=16).pack(side="left", anchor="n")
            ctk.CTkLabel(row, text=text, font=ui.font(12), text_color=ui.TEXT, justify="left",
                         anchor="w", wraplength=232).pack(side="left", padx=(4, 0))

        bottom = ctk.CTkFrame(sb, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", padx=28, pady=20)
        ctk.CTkLabel(bottom, text="WINDOWS 10 / 11  •  64 BITS", font=ui.font(10, "bold"),
                     text_color=ui.DIM).pack(anchor="w")
        ctk.CTkLabel(bottom, text=f"Pack {sources.PACK_VERSION}  •  Forge {sources.PACK_FORGE}  •  MC {sources.PACK_MC}",
                     font=ui.font(10), text_color=ui.DIM).pack(anchor="w", pady=(3, 0))

    # ------------------------------------------------------------------ Content
    def _build_content(self):
        self.content = ctk.CTkFrame(self.root, fg_color=ui.BG, corner_radius=0)
        self.content.pack(side="left", fill="both", expand=True)
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        self.pages: dict[str, ctk.CTkFrame] = {}
        self.pages["welcome"] = self._build_welcome()
        self.pages["progress"] = self._build_progress()
        self.pages["finish"] = self._build_finish()
        self.pages["error"] = self._build_error()
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")

    def _show(self, name: str):
        self.pages[name].tkraise()

    # ------------------------------------------------------------------ Welcome
    def _build_welcome(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self.content, fg_color=ui.BG, corner_radius=0)
        body = ctk.CTkFrame(page, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=44, pady=38)

        installed = self.installed
        pill_text = "INSTALLATION DÉTECTÉE" if installed else "INSTALLATION RAPIDE"
        pill_color = ui.GREEN_DARK if installed else ui.TEAL_DARK
        pill_fg = ui.GREEN if installed else "#5eead4"
        ctk.CTkLabel(body, text=pill_text, font=ui.font(10, "bold"), text_color=pill_fg,
                     fg_color=pill_color, corner_radius=11, height=24, padx=10).pack(anchor="w")

        title = "Beyond Depth est prêt à jouer" if installed else "Bienvenue dans Beyond Depth"
        ctk.CTkLabel(body, text=title, font=ui.font(30, "bold"), text_color=ui.TEXT,
                     anchor="w").pack(anchor="w", pady=(14, 0))
        desc = (
            "Ton pack est déjà installé. Lance le jeu directement, ou vérifie et répare l'installation si besoin."
            if installed else
            "Ton pack Minecraft prêt à jouer en quelques minutes. L'installateur s'occupe de tout : "
            "Java, launcher, mods et configuration."
        )
        ctk.CTkLabel(body, text=desc, font=ui.font(14), text_color=ui.MUTED, justify="left",
                     anchor="w", wraplength=560).pack(anchor="w", pady=(8, 20))

        ctk.CTkLabel(body, text="TON PSEUDO EN JEU", font=ui.font(10, "bold"),
                     text_color=ui.GOLD).pack(anchor="w")
        self.username_var = ctk.StringVar(value=str(self.cfg.get("username") or paths.default_username()))
        self.username_entry = ctk.CTkEntry(
            body, textvariable=self.username_var, height=46, corner_radius=10,
            fg_color=ui.CARD, border_color=ui.BORDER, border_width=1,
            text_color=ui.TEXT, placeholder_text="Ex. ElHadji", font=ui.font(15),
        )
        self.username_entry.pack(fill="x", pady=(6, 4))
        ctk.CTkLabel(
            body, text="3 à 16 caractères : lettres, chiffres et _ uniquement. Aucun mot de passe demandé.",
            font=ui.font(11), text_color=ui.DIM, anchor="w",
        ).pack(anchor="w")
        self.welcome_error = ctk.CTkLabel(body, text="", font=ui.font(12, "bold"), text_color=ui.RED,
                                          anchor="w", height=20)
        self.welcome_error.pack(fill="x", pady=(2, 4))

        # Carte dossier d'installation
        path_card = ctk.CTkFrame(body, fg_color=ui.CARD, corner_radius=10, border_width=1, border_color=ui.BORDER)
        path_card.pack(fill="x", pady=(2, 18))
        pc_in = ctk.CTkFrame(path_card, fg_color="transparent")
        pc_in.pack(fill="x", padx=14, pady=10)
        ctk.CTkLabel(pc_in, text="DOSSIER D'INSTALLATION", font=ui.font(9, "bold"),
                     text_color=ui.DIM, anchor="w").pack(anchor="w")
        ctk.CTkLabel(pc_in, text=str(self.install_dir), font=ctk.CTkFont(family="Consolas", size=12),
                     text_color=ui.TEXT, anchor="w").pack(anchor="w", pady=(2, 0))

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.pack(fill="x")
        if installed:
            self.btn_primary = ctk.CTkButton(
                btns, text="Vérifier les mods et jouer", height=48, corner_radius=12,
                fg_color=ui.GOLD, hover_color=ui.GOLD_HOVER, text_color="#141109",
                font=ui.font(15, "bold"), command=self._on_play_clicked,
            )
            self.btn_primary.pack(fill="x")
            self.btn_secondary = ctk.CTkButton(
                btns, text="Mettre à jour / Réparer l'installation", height=44, corner_radius=12,
                fg_color="transparent", border_width=1, border_color=ui.BORDER, hover_color=ui.CARD_HOVER,
                text_color=ui.TEXT, font=ui.font(13, "bold"), command=self._on_install_clicked,
            )
            self.btn_secondary.pack(fill="x", pady=(10, 0))
            ctk.CTkButton(
                btns, text="Ouvrir le dossier d'installation", height=32, fg_color="transparent",
                hover_color=ui.CARD, text_color=ui.MUTED, font=ui.font(12),
                command=self._open_folder,
            ).pack(anchor="center", pady=(8, 0))
            note = "Un raccourci « Beyond Depth » est disponible sur ton Bureau."
        else:
            self.btn_primary = ctk.CTkButton(
                btns, text="Installer Beyond Depth", height=50, corner_radius=12,
                fg_color=ui.GOLD, hover_color=ui.GOLD_HOVER, text_color="#141109",
                font=ui.font(16, "bold"), command=self._on_install_clicked,
            )
            self.btn_primary.pack(fill="x")
            note = ("Environ 1,5 Go à télécharger • Le premier lancement installe Forge automatiquement (2–4 min) "
                    "• 8 Go de RAM conseillés")

        ctk.CTkLabel(body, text=note, font=ui.font(11), text_color=ui.DIM, justify="left",
                     anchor="w", wraplength=560).pack(anchor="w", pady=(16, 0))
        return page

    # ------------------------------------------------------------------ Progress
    def _build_progress(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self.content, fg_color=ui.BG, corner_radius=0)
        body = ctk.CTkFrame(page, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=44, pady=38)

        self.prog_page_title = ctk.CTkLabel(body, text="Installation en cours", font=ui.font(28, "bold"),
                                            text_color=ui.TEXT, anchor="w")
        self.prog_page_title.pack(anchor="w")
        ctk.CTkLabel(body, text="Laisse cette fenêtre ouverte, tout se fait automatiquement.",
                     font=ui.font(13), text_color=ui.MUTED, anchor="w").pack(anchor="w", pady=(4, 16))

        self.step_widgets = []
        for i, title in enumerate(STEP_TITLES):
            card = ctk.CTkFrame(body, fg_color=ui.CARD, corner_radius=10, border_width=1,
                                border_color=ui.BORDER, height=58)
            card.pack(fill="x", pady=4)
            card.pack_propagate(False)
            badge = ctk.CTkLabel(card, text="○", font=ui.font(13, "bold"), text_color=ui.DIM,
                                 fg_color="#101d33", corner_radius=13, width=28, height=28)
            badge.grid(row=0, column=0, padx=(12, 10), pady=14)
            t_lbl = ctk.CTkLabel(card, text=title, font=ui.font(13, "bold"), text_color=ui.TEXT, anchor="w")
            t_lbl.grid(row=0, column=1, sticky="w")
            d_lbl = ctk.CTkLabel(card, text="En attente", font=ui.font(11), text_color=ui.DIM, anchor="e")
            d_lbl.grid(row=0, column=2, sticky="e", padx=(8, 14))
            card.grid_columnconfigure(1, weight=1)
            self.step_widgets.append({"frame": card, "badge": badge, "title": t_lbl, "detail": d_lbl})

        bar_row = ctk.CTkFrame(body, fg_color="transparent")
        bar_row.pack(fill="x", pady=(20, 4))
        self.overall_bar = ctk.CTkProgressBar(bar_row, height=13, corner_radius=6, fg_color="#14233b",
                                              progress_color=ui.GOLD)
        self.overall_bar.pack(side="left", fill="x", expand=True)
        self.overall_bar.set(0)
        self.overall_pct = ctk.CTkLabel(bar_row, text="0 %", font=ui.font(13, "bold"), text_color=ui.TEXT,
                                        width=52)
        self.overall_pct.pack(side="right", padx=(10, 0))

        status_card = ctk.CTkFrame(body, fg_color=ui.CARD, corner_radius=10, border_width=1,
                                   border_color=ui.BORDER)
        status_card.pack(fill="x", pady=(12, 0))
        sc_in = ctk.CTkFrame(status_card, fg_color="transparent")
        sc_in.pack(fill="x", padx=14, pady=11)
        self.prog_status = ctk.CTkLabel(sc_in, text="Préparation…", font=ui.font(13, "bold"),
                                        text_color=ui.TEXT, anchor="w")
        self.prog_status.pack(anchor="w")
        self.prog_detail = ctk.CTkLabel(sc_in, text="Initialisation de l'installation…", font=ui.font(11),
                                        text_color=ui.MUTED, anchor="w")
        self.prog_detail.pack(anchor="w", pady=(3, 0))

        ctk.CTkLabel(body, text="Chaque fichier est vérifié par empreinte SHA-256.", font=ui.font(11),
                     text_color=ui.DIM, anchor="w").pack(anchor="w", pady=(16, 0))
        return page

    # ------------------------------------------------------------------ Finish
    def _build_finish(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self.content, fg_color=ui.BG, corner_radius=0)
        body = ctk.CTkFrame(page, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=44, pady=36)

        badge = ctk.CTkLabel(body, text="✓", font=ui.font(34, "bold"), text_color=ui.GREEN,
                             fg_color=ui.GREEN_DARK, corner_radius=18, width=68, height=68)
        badge.pack(anchor="w")
        ctk.CTkLabel(body, text="Beyond Depth est prêt !", font=ui.font(30, "bold"),
                     text_color=ui.TEXT, anchor="w").pack(anchor="w", pady=(14, 0))
        self.finish_desc = ctk.CTkLabel(body, text="", font=ui.font(14), text_color=ui.MUTED,
                                        justify="left", anchor="w", wraplength=560)
        self.finish_desc.pack(anchor="w", pady=(8, 18))

        info = ctk.CTkFrame(body, fg_color=ui.CARD, corner_radius=12, border_width=1, border_color=ui.BORDER)
        info.pack(fill="x")
        info_in = ctk.CTkFrame(info, fg_color="transparent")
        info_in.pack(fill="x", padx=16, pady=13)
        ctk.CTkLabel(info_in, text="COMMENT JOUER", font=ui.font(10, "bold"),
                     text_color=ui.GOLD, anchor="w").pack(anchor="w")
        lines = (
            "1. Double-clique sur le raccourci « Beyond Depth » de ton Bureau.\n"
            "2. Les mods manquants ou modifiés sont téléchargés automatiquement.\n"
            "3. Le jeu se lance directement sur Beyond Depth.\n"
            "4. Pour un skin Ely.by, tu pourras ajouter ton compte dans Freesm (optionnel)."
        )
        ctk.CTkLabel(info_in, text=lines, font=ui.font(12), text_color=ui.TEXT, justify="left",
                     anchor="w").pack(anchor="w", pady=(6, 0))

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.pack(fill="x", pady=(20, 0))
        ctk.CTkButton(btns, text="Lancer Beyond Depth", height=48, corner_radius=12,
                      fg_color=ui.GOLD, hover_color=ui.GOLD_HOVER, text_color="#141109",
                      font=ui.font(15, "bold"), command=self._launch_play_via_exe).pack(fill="x")
        row = ctk.CTkFrame(btns, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        ctk.CTkButton(row, text="Ouvrir le dossier", height=38, corner_radius=10,
                      fg_color="transparent", border_width=1, border_color=ui.BORDER,
                      hover_color=ui.CARD_HOVER, text_color=ui.TEXT, font=ui.font(12),
                      command=self._open_folder).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(row, text="Fermer", height=38, corner_radius=10, fg_color="transparent",
                      hover_color=ui.CARD, text_color=ui.MUTED, font=ui.font(12),
                      command=self._on_close).pack(side="left", padx=(10, 0))
        return page

    # ------------------------------------------------------------------ Error
    def _build_error(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self.content, fg_color=ui.BG, corner_radius=0)
        body = ctk.CTkFrame(page, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=44, pady=38)
        ctk.CTkLabel(body, text="Oups, un problème est survenu", font=ui.font(27, "bold"),
                     text_color=ui.RED, anchor="w").pack(anchor="w")
        ctk.CTkLabel(body, text="Vérifie ta connexion Internet puis réessaie. Les fichiers déjà téléchargés sont conservés.",
                     font=ui.font(13), text_color=ui.MUTED, anchor="w", justify="left",
                     wraplength=560).pack(anchor="w", pady=(6, 14))
        self.err_box = ctk.CTkTextbox(body, height=180, corner_radius=10, fg_color=ui.CARD,
                                      border_width=1, border_color=ui.BORDER, text_color=ui.TEXT,
                                      font=ui.font(12))
        self.err_box.pack(fill="x")
        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.pack(fill="x", pady=(18, 0))
        ctk.CTkButton(btns, text="Réessayer", height=44, corner_radius=10, fg_color=ui.GOLD,
                      hover_color=ui.GOLD_HOVER, text_color="#141109", font=ui.font(13, "bold"),
                      command=self._on_retry_clicked).pack(side="left")
        ctk.CTkButton(btns, text="Retour", height=44, corner_radius=10, fg_color="transparent",
                      border_width=1, border_color=ui.BORDER, hover_color=ui.CARD_HOVER,
                      text_color=ui.MUTED, font=ui.font(13), command=self._back_to_welcome).pack(side="left", padx=(10, 0))
        return page

    # ------------------------------------------------------------------ Actions
    def _valid_username(self) -> str | None:
        name = self.username_var.get().strip()
        if not USERNAME_RE.match(name):
            self.welcome_error.configure(text="Le pseudo doit contenir 3 à 16 caractères : lettres, chiffres ou _.")
            return None
        self.welcome_error.configure(text="")
        return name

    def _on_install_clicked(self):
        if self.worker_running:
            return
        name = self._valid_username()
        if not name:
            return
        self.current_username = name
        self._reset_progress()
        self.prog_page_title.configure(text="Mise à jour en cours" if self.installed else "Installation en cours")
        self._show("progress")
        self.worker_running = True
        self.cancel_event = threading.Event()
        self._clear_queue()

        def work():
            try:
                run_install(self.install_dir, name, emit=self.events.put, cancel=self.cancel_event)
            except net.CancelledError:
                pass
            except Exception:  # noqa: BLE001
                pass  # événement "error" déjà émis par run_install

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _reset_progress(self):
        for w in self.step_widgets:
            w["frame"].configure(border_color=ui.BORDER)
            w["badge"].configure(text="○", text_color=ui.DIM, fg_color="#101d33")
            w["title"].configure(text_color=ui.TEXT)
            w["detail"].configure(text="En attente", text_color=ui.DIM)
        self.overall_bar.set(0)
        self.overall_pct.configure(text="0 %")
        self.prog_status.configure(text="Préparation…", text_color=ui.TEXT)
        self.prog_detail.configure(text="Initialisation de l'installation…")

    def _on_play_clicked(self):
        name = self._valid_username()
        if not name:
            return
        old = str(self.cfg.get("username") or "")
        if name != old:
            try:
                freesm_setup.write_accounts_json(self.install_dir, name)
                self.cfg["username"] = name
                paths.save_config(self.install_dir, self.cfg)
            except Exception as e:  # noqa: BLE001
                self.welcome_error.configure(text=f"Impossible d'enregistrer le pseudo : {e}")
                return
        self._launch_play_via_exe()

    def _launch_play_via_exe(self):
        exe = paths.installed_exe(self.install_dir)
        if not exe.is_file():
            messagebox.showerror("Beyond Depth", "L'application installée est introuvable. Lance « Mettre à jour / Réparer ».")
            return
        self._spawn_self([str(exe), "--play"], cwd=self.install_dir)
        self.root.after(120, self.root.destroy)

    @staticmethod
    def _spawn_self(args: list[str], cwd: Path):
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        env = os.environ.copy()
        env.pop("BEYOND_DEPTH_SKIP_SYNC", None)
        subprocess.Popen(args, cwd=str(cwd), env=env, close_fds=True, creationflags=flags)

    def _open_folder(self):
        try:
            self.install_dir.mkdir(parents=True, exist_ok=True)
            os.startfile(str(self.install_dir))  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass

    def _back_to_welcome(self):
        if self.worker_running:
            return
        self._show("welcome")

    def _on_retry_clicked(self):
        if self.worker_running:
            return
        name = self._valid_username()
        if not name:
            self._show("welcome")
            return
        self._on_install_clicked()

    def _clear_queue(self):
        try:
            while True:
                self.events.get_nowait()
        except queue.Empty:
            pass

    # ------------------------------------------------------------------ Events
    def _poll(self):
        try:
            while True:
                ev = self.events.get_nowait()
                self._handle_event(ev)
        except queue.Empty:
            pass
        try:
            if self.root.winfo_exists():
                self.root.after(45, self._poll)
        except Exception:  # noqa: BLE001
            pass

    def _handle_event(self, ev: dict):
        kind = ev.get("type")
        if kind == "step":
            self._apply_step(ev["index"], ev["state"], ev.get("detail", ""))
        elif kind == "progress":
            self._apply_progress(ev)
        elif kind == "done":
            self.worker_running = False
            self.summary = ev.get("summary", {})
            self._apply_done(self.summary)
        elif kind == "error":
            self.worker_running = False
            self._apply_error(ev.get("message", "Erreur inconnue"), ev.get("detail", ""))
        elif kind == "cancelled":
            self.worker_running = False
            self._show("welcome")

    def _apply_step(self, index: int, state: str, detail: str):
        if index < 0 or index >= len(self.step_widgets):
            return
        w = self.step_widgets[index]
        if state == "running":
            w["frame"].configure(border_color=ui.GOLD)
            w["badge"].configure(text="●", text_color=ui.GOLD, fg_color=ui.GOLD_DARK)
            w["title"].configure(text_color=ui.TEXT)
            w["detail"].configure(text=ui.shorten(detail or "En cours…", 44), text_color=ui.MUTED)
            if detail:
                self.prog_status.configure(text=detail)
        elif state == "done":
            w["frame"].configure(border_color=ui.BORDER)
            w["badge"].configure(text="✓", text_color=ui.GREEN, fg_color=ui.GREEN_DARK)
            w["title"].configure(text_color=ui.TEXT)
            w["detail"].configure(text=ui.shorten(detail or "Terminé", 44), text_color=ui.GREEN)
        elif state == "error":
            w["frame"].configure(border_color="#5b2630")
            w["badge"].configure(text="✕", text_color=ui.RED, fg_color=ui.RED_DARK)
            w["detail"].configure(text=ui.shorten(detail or "Échec", 44), text_color=ui.RED)

    def _apply_progress(self, ev: dict):
        overall = max(0.0, min(1.0, float(ev.get("overall", 0.0))))
        self.overall_bar.set(overall)
        self.overall_pct.configure(text=f"{int(round(overall * 100))} %")
        title = ev.get("title") or ""
        text = ev.get("text") or ""
        if title:
            self.prog_status.configure(text=title, text_color=ui.TEXT)
        if text:
            self.prog_detail.configure(text=ui.shorten(text, 72))

    def _apply_done(self, summary: dict):
        self.installed = True
        self.cfg = paths.load_config(self.install_dir)
        name = summary.get("username") or self.cfg.get("username") or ""
        total = summary.get("total_files", 0)
        self.finish_desc.configure(
            text=f"Le pack est installé pour {name}. Le raccourci « Beyond Depth » a été créé sur ton Bureau : "
                 f"il vérifie les {total} fichiers du pack à chaque lancement et ajoute les mods manquants."
        )
        self._show("finish")

    def _apply_error(self, message: str, detail: str):
        self.err_box.configure(state="normal")
        self.err_box.delete("1.0", "end")
        self.err_box.insert("1.0", message + (f"\n\n{detail}" if detail and detail != message else ""))
        self.err_box.configure(state="disabled")
        self._show("error")

    # ------------------------------------------------------------------ Close / run
    def _on_close(self):
        if self.worker_running:
            if not messagebox.askyesno("Beyond Depth", "Une installation est en cours. Veux-tu vraiment l'interrompre ?"):
                return
            self.cancel_event.set()
        try:
            self.root.destroy()
        except Exception:  # noqa: BLE001
            pass

    def run(self):
        self.root.mainloop()
