"""Gera capturas de tela da interface SNXLinux com dados 100% fictícios."""

from __future__ import annotations

import os
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.pop("SNXLINUX_MOCK", None)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from snxlinux.core.backend import MockVPNBackend
from snxlinux.core.config_generator import SnxConfigGenerator
from snxlinux.core.credential_store import InMemoryCredentialStore
from snxlinux.core.log_sanitizer import LogSanitizer
from snxlinux.core.models import (
    AuthMethod,
    ConnectionState,
    ConnectionStatus,
    IKEVersion,
    LogLevel,
    SystemDiagnostics,
    TransportMode,
    UILayoutMode,
    UITheme,
)
from snxlinux.core.profile_repository import ProfileRepository, SettingsRepository
from snxlinux.core.vpn_store import VPNStore
from snxlinux.ui.async_bridge import AsyncLoopRunner, QtStoreBridge
from snxlinux.ui.main_window import MainWindow


def _pump(app: QApplication, seconds: float = 0.08) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()


def main() -> int:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)

    out_dir = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="snxlinux_shots_") as td:
        tmp = Path(td)
        sanitizer = LogSanitizer()
        backend = MockVPNBackend(log_sanitizer=sanitizer, connect_delay=0.01)
        store = VPNStore(
            profile_repo=ProfileRepository(tmp / "profiles.json"),
            settings_repo=SettingsRepository(tmp / "settings.json"),
            credential_store=InMemoryCredentialStore(),
            log_sanitizer=sanitizer,
            backend=backend,
            config_generator=SnxConfigGenerator(tmp / "snx-rs"),
            autostart_dir=tmp / "autostart",
        )
        store.diagnostics = SystemDiagnostics(
            snxctl_found=True,
            snxctl_path="/usr/bin/snxctl",
            snxctl_version="6.7.0",
            snx_rs_found=True,
            snx_rs_path="/usr/bin/snx-rs",
            daemon_running=True,
        )

        p1 = store.create_profile("VPN Corporativa", "vpn.exemplo.com.br")
        p1.username = "usuario.exemplo"
        p1.transport = TransportMode.IPSEC
        p1.ike_version = IKEVersion.V2
        p1.auth_method = AuthMethod.PASSWORD
        store.update_profile(p1, password="demo-password")

        p2 = store.create_profile("VPN Filial (SSL)", "ssl.exemplo.com.br")
        p2.username = "usuario.exemplo"
        p2.transport = TransportMode.SSL
        store.update_profile(p2, password="demo-password")

        store.select_profile(p1.id)
        store.append_log(LogLevel.INFO, "Sistema", "Motor snx-rs 6.7.0 pronto.")
        store.append_log(LogLevel.INFO, "VPN", "Autenticação concluída com sucesso.")

        runner = AsyncLoopRunner()
        bridge = QtStoreBridge(store)
        win = MainWindow(store=store, bridge=bridge, loop_runner=runner)

        try:
            win.show()
            _pump(app, 0.1)

            runner.submit(store.connect(p1.id, password_override="demo-password"))
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                app.processEvents()
                if store.state.status == ConnectionStatus.CONNECTED:
                    break
                time.sleep(0.01)

            assert store.state.session is not None
            store.state.session.assigned_ip = "10.200.0.18"
            store.state.session.interface_name = "snx-xfrm"
            store.state.session.latency_ms = 14.2
            store.state.session.connected_at = datetime.now(timezone.utc) - timedelta(
                minutes=18, seconds=42
            )
            store._set_state(ConnectionState.connected(store.state.session))
            store.clear_logs()
            store.append_log(LogLevel.INFO, "Sistema", "Motor snx-rs 6.7.0 pronto.")
            store.append_log(
                LogLevel.INFO,
                "VPN",
                "Conectando perfil 'VPN Corporativa' (vpn.exemplo.com.br)...",
            )
            store.append_log(LogLevel.INFO, "VPN", "Autenticação concluída com sucesso.")
            store.append_log(
                LogLevel.INFO,
                "Túnel",
                "Interface snx-xfrm ativa — IP 10.200.0.18 (latência 14.2 ms).",
            )
            _pump(app, 0.12)

            shots = [
                (UILayoutMode.HERO_RING, UITheme.DARK, False, "layout_hero_dark.png"),
                (UILayoutMode.CARDS, UITheme.LIGHT, False, "layout_cards_light.png"),
                (UILayoutMode.COMPACT_BAR, UITheme.DARK, False, "layout_compact_dark.png"),
                (UILayoutMode.CLASSIC, UITheme.DARK, True, "layout_classic_dark.png"),
            ]
            for layout_mode, theme_mode, expanded_classic, filename in shots:
                store.set_ui_theme(theme_mode)
                store.set_ui_layout(layout_mode)
                _pump(app, 0.1)
                if expanded_classic:
                    win.set_compact_mode(False, persist=False)
                win._refresh_all_status_views()
                _pump(app, 0.15)
                px = win.grab()
                target = out_dir / filename
                px.save(str(target), "PNG")
                print(f"{filename}: {px.width()}x{px.height()}")
        finally:
            win.allow_quit()
            bridge.detach()
            win.close()
            runner.shutdown()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
