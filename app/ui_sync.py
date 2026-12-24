"""Fenêtre de vérification / mise à jour des mods (modes --sync et --play)."""
from __future__ import annotations

import queue
import threading
import time
from pathlib import Path

import customtkinter as ctk

from . import net, paths, sources, ui_common as ui
from .sync import PackUpdater, launch_game


class SyncWindow:
    def __init__(self, install_dir: Path, mode: str = "play"):
        self.install_dir = Path(install_dir)
        self.mode = mode  # "play" ou "sync"
        self.events: queue.Queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.exit_code = 0
        self.worker: threading.Thread | None = None
        self.finished = False

        self.root = ctk.CTk()
        self.root.title("Beyond Depth" if mode == "play" else "Beyond Depth — Mise à jour des mods")
        self.root.configure(fg_color=ui.BG)
        self.root.resizable(False, False)
        ui.center_window(self.root, 620, 356)
        ui.set_window_icon(self.root)
        self.root.attributes("-topmost", True)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        wrap = ctk.CTkFrame(self.root, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=34, pady=(26, 24))

        # En-tête
        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x")
        logo = ctk.CTkLabel(head, text="", image=ui.ctk_image("assets/logo_rounded.png", (46, 46)))
        logo.pack(side="left")
        titles = ctk.CTkFrame(head, fg_color="transparent")
        titles.pack(side="left", padx=(12, 0))
        ctk.CTkLabel(titles, text="BEYOND DEPTH", font=ui.font(12, "bold", ui.FONT_DISPLAY),
                     text_color=ui.GOLD).pack(anchor="w")
        ctk.CTkLabel(titles, text="Mise à jour automatique des mods", font=ui.font(11),
                     text_color=ui.DIM).pack(anchor="w")

        # Contenu
        self.content = ctk.CTkFrame(wrap, fg_color=ui.CARD, corner_radius=14, border_width=1, border_color=ui.BORDER)
        self.content.pack(fill="both", expand=True, pady=(18, 0))
        inner = ctk.CTkFrame(self.content, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=22, pady=18)

        self.title_lbl = ctk.CTkLabel(inner, text="Connexion à GitHub…", font=ui.font(21, "bold"),
                                      text_color=ui.TEXT, anchor="w")
        self.title_lbl.pack(fill="x")

        self.detail_lbl = ctk.CTkLabel(inner, text="Recherche de la dernière version du pack", font=ui.font(13),
                                       text_color=ui.MUTED, anchor="w")
        self.detail_lbl.pack(fill="x", pady=(6, 14))

        bar_row = ctk.CTkFrame(inner, fg_color="transparent")
        bar_row.pack(fill="x")
        self.bar = ctk.CTkProgressBar(bar_row, height=12, corner_radius=6, fg_color="#14233b",
                                      progress_color=ui.GOLD)
        self.bar.pack(side="left", fill="x", expand=True)
        self.bar.set(0.0)
        self.pct_lbl = ctk.CTkLabel(bar_row, text="0 %", font=ui.font(12, "bold"), text_color=ui.TEXT, width=48)
        self.pct_lbl.pack(side="right", padx=(10, 0))

        self.foot_lbl = ctk.CTkLabel(inner, text="👑 Eladiouf est votre maître !  •  Vérification SHA-256",
                                     font=ui.font(11), text_color=ui.GOLD, anchor="w")
        self.foot_lbl.pack(fill="x", side="bottom")

        # Overlay d'erreur
        self.error_frame = ctk.CTkFrame(wrap, fg_color=ui.CARD, corner_radius=14, border_width=1, border_color="#5b2630")

        self._build_error_overlay()
        self._start_worker()
        self.root.after(50, self._poll)
        self.root.after(400, lambda: self.root.attributes("-topmost", False))

    # ------------------------------------------------------------------ UI erreur
    def _build_error_overlay(self):
        inner = ctk.CTkFrame(self.error_frame, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=24, pady=20)
        ctk.CTkLabel(inner, text="Impossible de mettre à jour les mods", font=ui.font(21, "bold"),
                     text_color=ui.RED, anchor="w").pack(fill="x")
        self.err_msg = ctk.CTkLabel(inner, text="", font=ui.font(13), text_color=ui.TEXT,
                                    justify="left", anchor="w", wraplength=520)
        self.err_msg.pack(fill="x", pady=(8, 14))
        btns = ctk.CTkFrame(inner, fg_color="transparent")
        btns.pack(fill="x", side="bottom")
        ctk.CTkButton(btns, text="Réessayer", height=40, corner_radius=10, fg_color=ui.GOLD,
                      hover_color=ui.GOLD_HOVER, text_color="#141109", font=ui.font(13, "bold"),
                      command=self._retry).pack(side="left")
        ctk.CTkButton(btns, text="Fermer", height=40, corner_radius=10, fg_color="transparent",
                      border_width=1, border_color=ui.BORDER, hover_color=ui.CARD_HOVER,
                      text_color=ui.MUTED, font=ui.font(13), command=self._on_close).pack(side="left", padx=(10, 0))

    # ------------------------------------------------------------------ Worker
    def _start_worker(self):
        self.cancel_event = threading.Event()
        self.finished = False
        updater = PackUpdater(self.install_dir)

        def cb(frac: float, title: str, detail: str):
            self.events.put(("progress", (frac, title, detail)))

        def work():
            try:
                summary = updater.sync(progress_cb=cb, cancel_event=self.cancel_event)
                self.events.put(("done", summary))
            except net.CancelledError:
                self.events.put(("cancelled", None))
            except Exception as e:  # noqa: BLE001
                self.events.put(("error", str(e)))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _reset_view(self):
        self.error_frame.place_forget()
        self.title_lbl.configure(text="Connexion à GitHub…", text_color=ui.TEXT)
        self.detail_lbl.configure(text="Recherche de la dernière version du pack", text_color=ui.MUTED)
        self.bar.configure(progress_color=ui.GOLD)
        self.bar.set(0.0)
        self.pct_lbl.configure(text="0 %")

    def _retry(self):
        self._reset_view()
        self._start_worker()

    # ------------------------------------------------------------------ Events
    def _poll(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "progress":
                    frac, title, detail = payload
                    self._on_progress(frac, title, detail)
                elif kind == "done":
                    self._on_done(payload)
                elif kind == "error":
                    self._on_error(payload)
                elif kind == "cancelled":
                    self._on_close()
        except queue.Empty:
            pass
        if self.root.winfo_exists():
            self.root.after(45, self._poll)

    def _on_progress(self, frac: float, title: str, detail: str):
        frac = max(0.0, min(1.0, frac))
        if title:
            self.title_lbl.configure(text=title)
        if detail:
            self.detail_lbl.configure(text=detail)
        self.bar.set(frac)
        self.pct_lbl.configure(text=f"{int(round(frac * 100))} %")
        if title in ("Téléchargement des mods…", "Téléchargement des configurations…"):
            self.foot_lbl.configure(text="👑 Eladiouf est votre maître !  •  Téléchargement sécurisé (SHA-256)",
                                    text_color=ui.GOLD)

    def _on_done(self, summary: dict):
        if self.finished:
            return
        self.finished = True
        self.bar.set(1.0)
        self.pct_lbl.configure(text="100 %")
        updated = bool(summary.get("downloaded") or summary.get("removed") or summary.get("bundle_updated") or summary.get("servers_added"))
        if updated:
            self.title_lbl.configure(text="Mise à jour appliquée", text_color=ui.GOLD if summary.get("offline") else ui.GREEN)
        else:
            self.title_lbl.configure(text="Tout est à jour", text_color=ui.GOLD if summary.get("offline") else ui.GREEN)
        detail = f"{summary['total_files']} fichiers vérifiés"
        if summary.get("downloaded"):
            detail += f" • {summary['downloaded']} téléchargé(s)"
        if summary.get("removed"):
            detail += f" • {summary['removed']} ancien(s) retiré(s)"
        if summary.get("servers_added"):
            detail += " • serveur VeryCloud préchargé"
        if summary.get("offline"):
            detail += " • hors-ligne"
        self.detail_lbl.configure(text=detail)
        if updated:
            self.foot_lbl.configure(
                text="👑 Eladiouf est votre maître !  •  Aucune réinstallation : seuls les mods manquants/modifiés sont ajoutés",
                text_color=ui.GOLD,
            )
        if self.mode == "sync":
            self.exit_code = 0
            self.root.after(150 if updated else 100, self._safe_destroy)
            return
        # mode play : laisse le message de mise à jour visible puis lance le jeu
        self.root.after(900 if updated else 500, self._pre_launch)

    def _pre_launch(self):
        if not self.finished:
            return
        self.title_lbl.configure(text="Lancement de Beyond Depth…")
        self.detail_lbl.configure(text="Minecraft va s'ouvrir dans quelques instants")
        self.foot_lbl.configure(
            text="👑 Eladiouf est votre maître !  •  Premier lancement : Forge/Minecraft 2–5 min",
            text_color=ui.GOLD,
        )
        self.root.after(450, self._launch)

    def _launch(self):
        try:
            launch_game(self.install_dir)
        except Exception as e:  # noqa: BLE001
            self.finished = False
            self._show_error(f"Impossible de lancer le jeu : {e}")
            return
        self.exit_code = 0
        self.root.after(250, self._safe_destroy)

    def _on_error(self, message: str):
        self._show_error(message)

    def _show_error(self, message: str):
        self.finished = True
        self.err_msg.configure(text=message)
        self.error_frame.place(x=0, y=0, relwidth=1, relheight=1)
        self.error_frame.lift()
        self.root.attributes("-topmost", True)

    def _safe_destroy(self):
        try:
            if self.root.winfo_exists():
                self.root.destroy()
        except Exception:  # noqa: BLE001
            pass

    def _on_close(self):
        self.cancel_event.set()
        self.exit_code = 1
        self._safe_destroy()

    def run(self) -> int:
        self.root.mainloop()
        return self.exit_code
