"""Testes do SnxConfigGenerator, classificação de erros e fluxo PTY real."""

from __future__ import annotations

import socket
import stat
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

from snxlinux.core.backend import (
    SnxRsBackend,
    classify_snx_error,
    parse_gateway_info,
    parse_status_output,
)
from snxlinux.core.config_generator import SnxConfigGenerator
from snxlinux.core.log_sanitizer import LogSanitizer
from snxlinux.core.models import (
    AuthMethod,
    IKEVersion,
    LogLevel,
    TransportMode,
    VPNProfile,
)
from snxlinux.core.network_inspector import NetworkInterfaceInspector


def test_generates_exact_snx_rs_keys_and_0600_permissions(tmp_path: Path) -> None:
    gen = SnxConfigGenerator(config_dir=tmp_path)
    profile = VPNProfile(
        name="Prod",
        server_address="https://vpn.empresa.com.br/",
        port=8443,
        username="joao.silva",
        login_type="vpn_employees",
        transport=TransportMode.IPSEC,
        ike_version=IKEVersion.V2,
        certificate_path="/home/user/certs/client.p12",
        ca_cert_path="/home/user/certs/corp-ca.pem",
        ignore_server_cert=True,
        ike_persist=True,
    )

    conf_path = gen.generate(profile)
    assert conf_path.parent == tmp_path
    assert conf_path.name == f"snxlinux-{profile.id}.conf"

    mode = stat.S_IMODE(conf_path.stat().st_mode)
    assert mode == 0o600

    content = conf_path.read_text(encoding="utf-8")
    lines = content.splitlines()

    assert "server-name=vpn.empresa.com.br:8443" in lines
    assert "user-name=joao.silva" in lines
    assert "login-type=vpn_employees" in lines
    assert "cert-type=pkcs12" in lines
    assert "cert-path=/home/user/certs/client.p12" in lines
    assert "ca-cert=/home/user/certs/corp-ca.pem" in lines
    assert "ignore-server-cert=true" in lines
    assert "tunnel-type=ipsec" in lines
    assert "ike-version=2" in lines
    assert "ike-persist=true" in lines
    assert "ike-lifetime=604800" in lines
    assert "log-level=info" in lines

    # Chaves proibidas nunca podem existir
    for forbidden in ("server=", "username=", "protocol=", "password="):
        assert forbidden not in content


def test_defaults_login_type_to_vpn_and_omits_default_port_443(tmp_path: Path) -> None:
    gen = SnxConfigGenerator(config_dir=tmp_path)
    profile = VPNProfile(
        name="SSL",
        server_address="vpn.example.org",
        port=443,
        username="",
        login_type=None,
        transport=TransportMode.SSL,
        ike_version=IKEVersion.V1,
        ignore_server_cert=False,
        ike_persist=False,
    )

    rendered = gen.render(profile)
    lines = rendered.splitlines()

    assert "server-name=vpn.example.org" in lines
    assert "login-type=vpn" in lines
    assert "tunnel-type=ssl" in lines
    assert "ike-version=1" in lines
    assert all(not line.startswith("user-name=") for line in lines)
    assert "ignore-server-cert=true" not in rendered
    assert "ike-persist=true" not in rendered


def test_classify_snx_errors_and_parse_gateway_info() -> None:
    daemon_err = classify_snx_error("Error: sem conexão ao serviço snx-rs (socket refused)")
    assert daemon_err.code == "daemon_not_running"
    assert "sudo systemctl enable --now snx-rs" in daemon_err.message

    cert_err = classify_snx_error("TLS handshake failed: certificate was not trusted")
    assert cert_err.code == "certificate_error"
    assert cert_err.suggestion and "Ignorar validação" in cert_err.suggestion

    auth_err = classify_snx_error("Server rejected: Authentication Failed")
    assert auth_err.code == "auth_failed"

    info_out = (
        "Gateway supports Username/Password and OTP Token + SAML SSO\n"
        "Login types: vpn_corp_main, vpn_contractors, vpn_corp_main\n"
    )
    methods, login_types, suggested = parse_gateway_info(info_out)
    assert "Usuário e Senha" in methods
    assert "Token / OTP" in methods
    assert "SAML / SSO" in methods
    assert login_types == ["vpn_corp_main", "vpn_contractors"]
    assert suggested == "vpn_corp_main"


async def test_snx_rs_backend_pty_password_and_mfa(tmp_path: Path) -> None:
    """Valida comunicação real via pty.openpty() usando script stub executável."""
    fake_snxctl = tmp_path / "snxctl"
    fake_snxctl.write_text(
        f"""#!{sys.executable}
import sys
if len(sys.argv) >= 2 and sys.argv[1] == "connect":
    sys.stdout.write("Password: ")
    sys.stdout.flush()
    pwd = sys.stdin.readline().strip()
    if pwd != "Secret#Pass":
        sys.stdout.write("Authentication failed\\n")
        sys.exit(1)
    sys.stdout.write("Enter One-Time Password (OTP): ")
    sys.stdout.flush()
    otp = sys.stdin.readline().strip()
    if otp != "654321":
        sys.stdout.write("Authentication failed: wrong otp\\n")
        sys.exit(1)
    sys.stdout.write("Connected! Interface tunsnx0 IP 10.99.88.77\\n")
    sys.exit(0)
elif "status" in sys.argv:
    sys.stdout.write("Status: Connected\\nInterface: tunsnx0\\nIP: 10.99.88.77\\n")
    sys.exit(0)
elif "disconnect" in sys.argv:
    sys.stdout.write("Disconnected\\n")
    sys.exit(0)
""",
        encoding="utf-8",
    )
    fake_snxctl.chmod(0o755)

    sanitizer = LogSanitizer()
    gen = SnxConfigGenerator(config_dir=tmp_path / "snx-rs")
    backend = SnxRsBackend(
        log_sanitizer=sanitizer,
        config_generator=gen,
        custom_snxctl_path=str(fake_snxctl),
    )

    profile = VPNProfile(
        name="PTY Test",
        server_address="vpn.pty.local",
        username="user1",
        auth_method=AuthMethod.PASSWORD_WITH_OTP,
    )

    logs: list[tuple[LogLevel, str]] = []
    mfa_prompts: list[str] = []

    async def on_mfa(prompt: str) -> Optional[str]:
        mfa_prompts.append(prompt)
        return "654321"

    session = await backend.connect(
        profile=profile,
        password="Secret#Pass",
        on_log=lambda lvl, msg: logs.append((lvl, msg)),
        on_status=lambda _s: None,
        on_mfa_required=on_mfa,
    )

    assert session.assigned_ip == "10.99.88.77"
    assert session.interface_name == "tunsnx0"
    assert len(mfa_prompts) == 1
    assert "One-Time Password" in mfa_prompts[0]

    joined_logs = "\n".join(msg for _, msg in logs)
    assert "Secret#Pass" not in joined_logs
    assert "654321" not in joined_logs


def test_parse_status_output_snxctl_6_7_pt_br() -> None:
    ssl_out = """
       Conectado desde: 2026-12-02 12:28:07
     Perfil de conexão: Padrão
      Nome do servidor: vpn.nti.ufal.br
               Usuário: 04765939480
         Tipo de login: vpn
         Tipo de túnel: SSL
           Endereço IP: 172.26.0.17/23
             Interface: snx-tun
"""
    ssl_res = parse_status_output(ssl_out, 0)
    assert ssl_res.is_connected is True
    assert ssl_res.assigned_ip == "172.26.0.17"
    assert ssl_res.interface_name == "snx-tun"

    ipsec_out = """
         Conectado desde: 2026-12-02 12:29:13
       Perfil de conexão: Padrão
        Nome do servidor: vpn.nti.ufal.br
           Tipo de túnel: IPsec
Tipo de transporte IPsec: UDP XFRM
             Endereço IP: 172.26.0.18/23
               Interface: snx-xfrm
"""
    ipsec_res = parse_status_output(ipsec_out, 0)
    assert ipsec_res.is_connected is True
    assert ipsec_res.assigned_ip == "172.26.0.18"
    assert ipsec_res.interface_name == "snx-xfrm"

    down_res = parse_status_output("Desconectado\n", 0)
    assert down_res.is_connected is False


def test_network_inspector_recognizes_snx_tun_and_snx_xfrm(monkeypatch) -> None:
    fake_addrs = {
        "lo": [SimpleNamespace(family=socket.AF_INET, address="127.0.0.1")],
        "snx-tun": [SimpleNamespace(family=socket.AF_INET, address="172.26.0.17")],
        "snx-xfrm": [SimpleNamespace(family=socket.AF_INET, address="172.26.0.18")],
    }
    fake_stats = {
        "lo": SimpleNamespace(isup=True),
        "snx-tun": SimpleNamespace(isup=False),
        "snx-xfrm": SimpleNamespace(isup=True),
    }

    monkeypatch.setattr("psutil.net_if_addrs", lambda: fake_addrs)
    monkeypatch.setattr("psutil.net_if_stats", lambda: fake_stats)

    inspector = NetworkInterfaceInspector()
    ifaces = inspector.list_tunnel_interfaces()
    names = [iface.name for iface in ifaces]
    assert "snx-tun" in names
    assert "snx-xfrm" in names

    active = inspector.find_active_tunnel("snx-xfrm")
    assert active is not None
    assert active.name == "snx-xfrm"
    assert active.ip_addresses == ["172.26.0.18"]
