"""Testes unitários de Monitoramento de Segurança (opt-in) e Sistema de 10 Idiomas."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from snxlinux import __version__
from snxlinux.core.backend import MockVPNBackend
from snxlinux.core.config_generator import SnxConfigGenerator
from snxlinux.core.i18n import (
    LANGUAGE_NAMES,
    SUPPORTED_LANGUAGES,
    TRANSLATIONS,
    detect_system_language,
    get_language,
    normalize_language,
    set_language,
    t,
    translate_status,
)
from snxlinux.core.log_sanitizer import LogSanitizer
from snxlinux.core.models import (
    AppSettings,
    ConnectionState,
    ConnectionStatus,
    SystemDiagnostics,
    VPNProfile,
)
from snxlinux.core.credential_store import InMemoryCredentialStore
from snxlinux.core.profile_repository import (
    ProfileRepository,
    SettingsRepository,
)
from snxlinux.core.security_monitor import (
    ALLOWED_MANAGED_COMPONENTS,
    AlertKind,
    AlertSeverity,
    SecurityAlert,
    SecurityBackupInfo,
    SecurityMonitorService,
    SecurityUpdateManager,
    TrustedReferenceSources,
    UpdatePolicy,
    build_developer_issue_url,
    clean_markdown_summary,
    extract_fixed_version,
    is_version_affected,
)
from snxlinux.core.vpn_store import VPNStore


class _SpyHttpClient:
    """Cliente HTTP fake que contabiliza chamadas e serve payloads simulados."""

    def __init__(
        self,
        responses: dict[str, Any] | None = None,
        exc: BaseException | None = None,
    ) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.responses = responses or {}
        self.exc = exc

    def __call__(
        self,
        method: str,
        url: str,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        TrustedReferenceSources.validate_url(url)
        self.calls.append((method, url, payload))
        if self.exc is not None:
            raise self.exc
        for pattern, resp_payload in self.responses.items():
            if pattern in url:
                return resp_payload
        return {}


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def _make_store(
    tmp_path: Path,
    *,
    settings: AppSettings | None = None,
    http_client: Any = None,
    update_manager: SecurityUpdateManager | None = None,
) -> VPNStore:
    settings_repo = SettingsRepository(tmp_path / "settings.json")
    settings_repo.save(settings or AppSettings())
    profile_repo = ProfileRepository(tmp_path / "profiles.json")
    profile_repo.save_all(
        [VPNProfile(name="Corp", server_address="vpn.example.com", username="alice")]
    )
    sanitizer = LogSanitizer()
    monitor = SecurityMonitorService(
        http_client=http_client,
        update_manager=update_manager or SecurityUpdateManager(backup_root=tmp_path / "backups"),
    )
    return VPNStore(
        profile_repo=profile_repo,
        settings_repo=settings_repo,
        credential_store=InMemoryCredentialStore(),
        log_sanitizer=sanitizer,
        backend=MockVPNBackend(log_sanitizer=sanitizer, connect_delay=0.01),
        config_generator=SnxConfigGenerator(tmp_path / "snx-rs"),
        autostart_dir=tmp_path / "autostart",
        security_monitor=monitor,
        security_update_manager=monitor.update_manager,
    )


def test_security_monitor_disabled_by_default_zero_network_calls(tmp_path: Path) -> None:
    spy = _SpyHttpClient()
    store = _make_store(tmp_path, settings=AppSettings(), http_client=spy)

    assert store.settings.security_monitor_enabled is False
    assert spy.calls == []

    # Salvar configurações mantendo desabilitado ou iniciar scheduler não pode disparar rede
    _run(store.save_settings(AppSettings(security_monitor_enabled=False)))
    store.start_security_scheduler()
    store.stop_security_scheduler()
    assert spy.calls == []


def test_trusted_reference_sources_strict_https_whitelist() -> None:
    valid_urls = [
        "https://api.github.com/repos/ancwrd1/snx-rs/releases/latest",
        "https://github.com/ancwrd1/snx-rs/releases/tag/v6.7.0",
        "https://api.osv.dev/v1/query",
        "https://osv.dev/vulnerability/GHSA-1234-5678-9abc",
    ]
    for url in valid_urls:
        assert TrustedReferenceSources.is_trusted_url(url) is True
        assert TrustedReferenceSources.validate_url(url) == url

    invalid_urls = [
        "http://api.github.com/repos/ancwrd1/snx-rs/releases/latest",
        "http://api.osv.dev/v1/query",
        "file:///etc/passwd",
        "ftp://github.com/ancwrd1/snx-rs",
        "https://user:pass@api.github.com/repos/ancwrd1/snx-rs",
        "https://github.com.evil.com/repos/ancwrd1/snx-rs",
        "https://evil.org/advisory",
        "https://raw.githubusercontent.com/ancwrd1/snx-rs/main/Cargo.toml",
    ]
    for url in invalid_urls:
        assert TrustedReferenceSources.is_trusted_url(url) is False
        with pytest.raises(ValueError):
            TrustedReferenceSources.validate_url(url)


def test_advisory_filtering_zero_false_positives_and_markdown_cleanup(tmp_path: Path) -> None:
    # Testa extract_fixed_version lendo patched_versions E first_patched_version
    assert extract_fixed_version({"patched_versions": ">= 6.6.1"}) == "6.6.1"
    assert extract_fixed_version({"first_patched_version": {"identifier": "6.6.0"}}) == "6.6.0"
    assert extract_fixed_version({"first_patched_version": "6.7.0"}) == "6.7.0"

    assert is_version_affected("6.7.0", fixed_version="6.6.1") is False
    assert is_version_affected("6.6.1", fixed_version="6.6.1") is False
    assert is_version_affected("6.6.0", fixed_version="6.6.1") is True
    assert is_version_affected("6.5.0", fixed_version="6.6.0") is True

    cleaned = clean_markdown_summary(
        "### Impact\n- Fixed **critical** leak\n* Improved tunnel stability\n**Full Changelog**: https://github.com/a/b"
    )
    assert "###" not in cleaned
    assert "**" not in cleaned
    assert "Full Changelog" not in cleaned
    assert "Fixed critical leak" in cleaned

    responses = {
        "repos/ancwrd1/snx-rs/releases/latest": {
            "tag_name": "v6.7.0",
            "name": "snx-rs 6.7.0",
            "html_url": "https://github.com/ancwrd1/snx-rs/releases/tag/v6.7.0",
            "body": "### What's Changed\n- Better MTU handling",
        },
        "repos/ancwrd1/snx-rs/security-advisories": [
            {
                "ghsa_id": "GHSA-old1-0000-0001",
                "cve_id": "CVE-2025-1001",
                "severity": "high",
                "summary": "Old privilege issue",
                "description": "### Impact\n- Fixed in 6.6.1",
                "html_url": "https://github.com/ancwrd1/snx-rs/security/advisories/GHSA-old1-0000-0001",
                "vulnerabilities": [{"patched_versions": "6.6.1"}],
            },
            {
                "ghsa_id": "GHSA-old2-0000-0002",
                "severity": "medium",
                "summary": "Older issue via first_patched_version",
                "description": "- Legacy advisory",
                "html_url": "https://github.com/ancwrd1/snx-rs/security/advisories/GHSA-old2-0000-0002",
                "vulnerabilities": [{"first_patched_version": {"identifier": "6.6.0"}}],
            },
        ],
        "repos/fsconrado/snxlinux/releases/latest": {
            "tag_name": f"v{__version__}",
            "name": f"SNXLinux v{__version__}",
            "html_url": f"https://github.com/fsconrado/snxlinux/releases/tag/v{__version__}",
            "body": "Current release",
        },
        "repos/fsconrado/snxlinux/security-advisories": [],
        "api.osv.dev/v1/query": {
            "vulns": [
                {
                    "id": "RUSTSEC-2025-0001",
                    "aliases": ["GHSA-old1-0000-0001"],
                    "summary": "### Impact\n* Fixed in 6.6.1",
                    "affected": [{"ranges": [{"events": [{"introduced": "6.0.0"}, {"fixed": "6.6.1"}]}]}],
                }
            ]
        },
    }

    spy = _SpyHttpClient(responses=responses)
    service = SecurityMonitorService(
        http_client=spy,
        update_manager=SecurityUpdateManager(backup_root=tmp_path / "backups"),
    )

    diag_new = SystemDiagnostics(
        snxctl_found=True,
        snxctl_version="snxctl 6.7.0",
        snx_rs_found=True,
        daemon_running=True,
    )
    report_new = _run(service.check_all(diagnostics=diag_new))
    snx_alerts = [
        a for a in report_new.alerts if a.component == "snx-rs" and a.kind == AlertKind.VULNERABILITY
    ]
    assert snx_alerts == []

    # Se versão instalada for 6.5.0 (< 6.6.0 e 6.6.1), GHSA-old1 + OSV devem ser deduplicados e ambos os antigos detectados
    diag_old = SystemDiagnostics(
        snxctl_found=True,
        snxctl_version="snxctl 6.5.0",
        snx_rs_found=True,
        daemon_running=True,
    )
    report_old = _run(service.check_all(diagnostics=diag_old))
    vuln_ids = {
        a.id for a in report_old.alerts if a.component == "snx-rs" and a.kind == AlertKind.VULNERABILITY
    }
    assert "GHSA-old1-0000-0001" in vuln_ids
    assert "GHSA-old2-0000-0002" in vuln_ids
    assert "RUSTSEC-2025-0001" not in vuln_ids  # Deduplicado pelo alias GHSA
    for alert in report_old.alerts:
        assert "###" not in alert.summary
        assert alert.source_label


def test_network_timeout_isolation_does_not_impact_vpn_state(tmp_path: Path) -> None:
    spy_fail = _SpyHttpClient(exc=TimeoutError("network timed out"))
    store = _make_store(
        tmp_path,
        settings=AppSettings(security_monitor_enabled=True),
        http_client=spy_fail,
    )

    # Conecta a VPN mock primeiro e testa verificação falhando em paralelo/em seguida
    async def exercise() -> Any:
        await store.connect(store.profiles[0].id, password_override="secret-password")
        assert store.state.status == ConnectionStatus.CONNECTED
        rep = await store.check_security_now()
        assert store.state.status == ConnectionStatus.CONNECTED
        await store.disconnect()
        return rep

    report = _run(exercise())
    assert report.components
    assert report.error_message and "timed out" in report.error_message


def test_ignore_and_restore_security_alerts_persistence(tmp_path: Path) -> None:
    responses = {
        "repos/ancwrd1/snx-rs/releases/latest": {
            "tag_name": "v9.9.0",
            "name": "snx-rs 9.9.0",
            "html_url": "https://github.com/ancwrd1/snx-rs/releases/tag/v9.9.0",
            "body": "### Highlights\n- Performance boost",
        },
        "repos/ancwrd1/snx-rs/security-advisories": [],
        "repos/fsconrado/snxlinux/releases/latest": {
            "tag_name": f"v{__version__}",
            "name": f"SNXLinux v{__version__}",
            "html_url": f"https://github.com/fsconrado/snxlinux/releases/tag/v{__version__}",
            "body": "OK",
        },
        "repos/fsconrado/snxlinux/security-advisories": [],
        "api.osv.dev/v1/query": {"vulns": []},
    }
    spy = _SpyHttpClient(responses=responses)
    store = _make_store(
        tmp_path,
        settings=AppSettings(security_monitor_enabled=True),
        http_client=spy,
    )
    store.diagnostics = SystemDiagnostics(
        snxctl_found=True,
        snxctl_version="snxctl 6.7.0",
        snx_rs_found=True,
        daemon_running=True,
    )
    report = _run(store.check_security_now())
    assert len(report.alerts) >= 1
    first_id = report.alerts[0].id

    store.ignore_security_alert(first_id)
    assert first_id in store.settings.ignored_security_alerts
    assert all(
        a.id != first_id
        for a in store.security_report.visible_alerts(store.settings.ignored_security_alerts)
    )

    # Recarregando do disco mantém alerta ignorado
    reloaded = SettingsRepository(tmp_path / "settings.json").load()
    assert first_id in reloaded.ignored_security_alerts

    store.restore_ignored_security_alerts()
    assert store.settings.ignored_security_alerts == []
    assert any(
        a.id == first_id
        for a in store.security_report.visible_alerts(store.settings.ignored_security_alerts)
    )


def test_report_to_developer_issue_url_and_managed_snx_rs_lifecycle(tmp_path: Path) -> None:
    alert = SecurityAlert(
        id="snxlinux-update-2.0.0",
        component="snxlinux",
        title="SNXLinux 2.0.0 available",
        summary="New release ready.",
        severity=AlertSeverity.MEDIUM,
        kind=AlertKind.UPDATE,
        policy=UpdatePolicy.REPORT_TO_DEVELOPER,
        installed_version=__version__,
        latest_version="2.0.0",
        source_label="GitHub Oficial (fsconrado/snxlinux)",
        reference_url="https://github.com/fsconrado/snxlinux/releases/tag/v2.0.0",
    )
    issue_url = build_developer_issue_url(alert)
    parsed = urlparse(issue_url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "github.com"
    assert "/fsconrado/snxlinux/issues/new" in parsed.path
    qs = parse_qs(parsed.query)
    assert "2.0.0" in qs["body"][0]
    assert "password" not in qs["body"][0].lower()
    assert "token" not in qs["body"][0].lower()

    # Ciclo gerenciado de snx-rs: backup -> atualização -> rollback -> exclusão + whitelist estrita
    assert ALLOWED_MANAGED_COMPONENTS == frozenset({"snx-rs"})
    backup_root = tmp_path / "backups"
    unrelated_file = tmp_path / "unrelated.txt"
    unrelated_file.write_text("do-not-touch", encoding="utf-8")

    installed_state = {"version": "6.6.0", "binary_content": "old-6.6.0"}

    def fake_snapshot(component: str, target_dir: Path) -> list[str]:
        snap = target_dir / f"{component}.bin"
        snap.write_text(installed_state["binary_content"], encoding="utf-8")
        return [str(snap)]

    def fake_download(url: str, dest_path: Path) -> Path:
        TrustedReferenceSources.validate_url(url, allow_download_redirects=True)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_text("new-6.7.0", encoding="utf-8")
        return dest_path

    def fake_install(downloaded_path: Path, component: str, target_version: str) -> None:
        installed_state["version"] = target_version
        installed_state["binary_content"] = downloaded_path.read_text(encoding="utf-8")

    def fake_restore(info: SecurityBackupInfo) -> None:
        installed_state["version"] = info.version
        installed_state["binary_content"] = (
            Path(info.backup_path) / f"{info.component}.bin"
        ).read_text(encoding="utf-8")

    manager = SecurityUpdateManager(
        backup_root=backup_root,
        downloader=fake_download,
        installer=fake_install,
        restorer=fake_restore,
        snapshotter=fake_snapshot,
    )

    # Whitelist estrita rejeita qualquer componente fora de {"snx-rs"}
    for forbidden in ("snxlinux", "openssl", "../etc", "systemd"):
        with pytest.raises(ValueError):
            manager.update_component(
                forbidden,
                "https://github.com/ancwrd1/snx-rs/releases/tag/v6.7.0",
                "6.7.0",
                "1.0.0",
            )
        with pytest.raises(ValueError):
            manager.rollback_component(forbidden)
        with pytest.raises(ValueError):
            manager.delete_old_backup(forbidden)

    # Atualização cria snapshot da 6.6.0 e instala 6.7.0
    backup_info = manager.update_component(
        "snx-rs",
        "https://github.com/ancwrd1/snx-rs/releases/download/v6.7.0/snx-rs.tar.gz",
        "6.7.0",
        "6.6.0",
    )
    assert backup_info.version == "6.6.0"
    assert installed_state["version"] == "6.7.0"
    assert manager.get_backup_info("snx-rs") is not None

    # Reverter restaura 6.6.0 e mantém diretório fora do escopo intocado
    restored = manager.rollback_component("snx-rs")
    assert restored.version == "6.6.0"
    assert installed_state["version"] == "6.6.0"
    assert installed_state["binary_content"] == "old-6.6.0"
    assert unrelated_file.read_text(encoding="utf-8") == "do-not-touch"

    # Nova atualização seguida de exclusão definitiva da versão antiga
    manager.update_component(
        "snx-rs",
        "https://github.com/ancwrd1/snx-rs/releases/download/v6.7.0/snx-rs.tar.gz",
        "6.7.0",
        "6.6.0",
    )
    assert manager.delete_old_backup("snx-rs") is True
    assert manager.get_backup_info("snx-rs") is None
    assert unrelated_file.read_text(encoding="utf-8") == "do-not-touch"


def test_ten_languages_complete_translations_and_os_locale_detection() -> None:
    expected_langs = ("pt-BR", "en", "es", "fr", "it", "de", "nl", "ru", "zh", "ja")
    assert SUPPORTED_LANGUAGES == expected_langs
    assert set(LANGUAGE_NAMES.keys()) == set(expected_langs)

    base_catalog = TRANSLATIONS["pt-BR"]
    base_keys = set(base_catalog.keys())
    placeholder_re = re.compile(r"\{([a-zA-Z0-9_]+)\}")

    for lang in expected_langs:
        catalog = TRANSLATIONS[lang]
        assert set(catalog.keys()) == base_keys, f"Chaves divergentes em {lang}"
        for key, pt_text in base_catalog.items():
            translated = catalog[key]
            assert isinstance(translated, str) and translated.strip(), f"{lang}.{key} vazio"
            expected_vars = set(placeholder_re.findall(pt_text))
            actual_vars = set(placeholder_re.findall(translated))
            assert actual_vars == expected_vars, f"Placeholders divergentes em {lang}.{key}"

    assert detect_system_language({"LC_ALL": "pt_BR.UTF-8"}) == "pt-BR"
    assert detect_system_language({"LANG": "es_ES.UTF-8"}) == "es"
    assert detect_system_language({"LANG": "fr_FR.UTF-8"}) == "fr"
    assert detect_system_language({"LANG": "it_IT.UTF-8"}) == "it"
    assert detect_system_language({"LANG": "de_DE.UTF-8"}) == "de"
    assert detect_system_language({"LANG": "nl_NL.UTF-8"}) == "nl"
    assert detect_system_language({"LANG": "ru_RU.UTF-8"}) == "ru"
    assert detect_system_language({"LANG": "zh_CN.UTF-8"}) == "zh"
    assert detect_system_language({"LANG": "ja_JP.UTF-8"}) == "ja"
    assert detect_system_language({"LC_ALL": "C.UTF-8"}, locale_getter=lambda: "C") == "en"
    assert detect_system_language({"LANG": "ko_KR.UTF-8"}, locale_getter=lambda: "ko_KR") == "en"
    assert normalize_language("pt_PT") == "pt-BR"

    previous = get_language()
    try:
        set_language("en")
        assert t("action.connect") == "Connect"
        for status in ConnectionStatus:
            state = ConnectionState(
                status=status,
                status_message="err" if status == ConnectionStatus.ERROR else "",
            )
            assert translate_status(state, detailed=True)
            assert translate_status(state, detailed=False)
        set_language("ja")
        assert t("action.connect")
    finally:
        set_language(previous)


def test_install_latest_snx_rs_and_asset_resolution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import platform
    import shutil

    from snxlinux import resolve_app_asset

    assert resolve_app_asset("snxlinux.png").is_file()
    assert resolve_app_asset("snxlinux.svg").is_file()

    arch_token = "arm64" if platform.machine().lower() in ("aarch64", "arm64") else "x86_64"
    responses = {
        "repos/ancwrd1/snx-rs/releases/latest": {
            "tag_name": "v6.7.2",
            "assets": [
                {
                    "name": f"snx-rs-v6.7.2-webkit-linux-{arch_token}.deb",
                    "browser_download_url": f"https://github.com/ancwrd1/snx-rs/releases/download/v6.7.2/snx-rs-v6.7.2-webkit-linux-{arch_token}.deb",
                },
                {
                    "name": f"snx-rs-v6.7.2-linux-{arch_token}.deb",
                    "browser_download_url": f"https://github.com/ancwrd1/snx-rs/releases/download/v6.7.2/snx-rs-v6.7.2-linux-{arch_token}.deb",
                },
                {
                    "name": f"snx-rs-v6.7.2-webkit-linux-{arch_token}.rpm",
                    "browser_download_url": f"https://github.com/ancwrd1/snx-rs/releases/download/v6.7.2/snx-rs-v6.7.2-webkit-linux-{arch_token}.rpm",
                },
                {
                    "name": f"snx-rs-v6.7.2-linux-{arch_token}.rpm",
                    "browser_download_url": f"https://github.com/ancwrd1/snx-rs/releases/download/v6.7.2/snx-rs-v6.7.2-linux-{arch_token}.rpm",
                },
            ],
        }
    }
    spy = _SpyHttpClient(responses=responses)
    downloaded_urls: list[str] = []
    installed_calls: list[tuple[str, str, str]] = []

    def fake_dl(url: str, dest: Path) -> Path:
        TrustedReferenceSources.validate_url(url, allow_download_redirects=True)
        downloaded_urls.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("pkg-payload", encoding="utf-8")
        return dest

    def fake_inst(pkg: Path, comp: str, ver: str) -> None:
        installed_calls.append((pkg.name, comp, ver))

    mgr = SecurityUpdateManager(
        backup_root=tmp_path / "backups",
        downloader=fake_dl,
        installer=fake_inst,
    )
    service = SecurityMonitorService(http_client=spy, update_manager=mgr)

    # 1. Sem pkexec retorna fallback seguro com URL oficial
    monkeypatch.setattr(shutil, "which", lambda _cmd: None)
    ok_no_pkg, detail_no_pkg = _run(service.install_latest_snx_rs())
    assert ok_no_pkg is False
    assert detail_no_pkg == "https://github.com/ancwrd1/snx-rs/releases"
    assert installed_calls == []

    # 2. Em sistema Debian/Ubuntu prefere o .deb padrão (sem webkit) mesmo quando webkit vem antes
    monkeypatch.setattr(
        shutil,
        "which",
        lambda cmd: f"/usr/bin/{cmd}" if cmd in ("dpkg", "pkexec") else None,
    )
    ok_deb, version_deb = _run(service.install_latest_snx_rs())
    assert ok_deb is True
    assert version_deb == "6.7.2"
    assert installed_calls[-1] == (f"snx-rs-v6.7.2-linux-{arch_token}.deb", "snx-rs", "6.7.2")
    assert "webkit" not in downloaded_urls[-1]

    # 3. Em sistema Fedora/RPM (sem dpkg, com rpm + pkexec) seleciona o .rpm padrão (sem webkit)
    monkeypatch.setattr(
        shutil,
        "which",
        lambda cmd: f"/usr/bin/{cmd}" if cmd in ("rpm", "dnf", "pkexec") else None,
    )
    ok_rpm, version_rpm = _run(service.install_latest_snx_rs())
    assert ok_rpm is True
    assert version_rpm == "6.7.2"
    assert installed_calls[-1] == (f"snx-rs-v6.7.2-linux-{arch_token}.rpm", "snx-rs", "6.7.2")
    assert "webkit" not in downloaded_urls[-1]
