"""Auditoría de flujos (27-dic-2026): partes de corillo-api que se prueban sin PocketBase.
Las pruebas de punta a punta (PocketBase local, chat, auth, Playwright) se corrieron aparte; ver el commit."""
import server


def test_endpoint_push_solo_servicios_conocidos():
    buenos = ["https://fcm.googleapis.com/fcm/send/abc", "https://updates.push.services.mozilla.com/wpush/v2/x",
              "https://wns2-bl2p.notify.windows.com/w/?token=x", "https://web.push.apple.com/QAbc",
              "https://api.push.apple.com/3/device/x"]
    malos = ["http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://10.77.0.2:9997/v3/config", "https://localhost/x",
             "https://fcm.googleapis.com:8443/x", "https://fcm.googleapis.com.attacker.net/x", "https://notify.windows.com/x",
             "https://user:pw@fcm.googleapis.com/x", "https://push.apple.com.evil.com/x", "", None, "https://" + "a" * 1100]
    assert all(server.endpoint_push_valido(e) for e in buenos)
    assert not any(server.endpoint_push_valido(e) for e in malos)


def test_token_sospechoso():
    assert server.token_sospechoso(401, 0) and server.token_sospechoso(403, 0)
    assert server.token_sospechoso(404, 600)          # token viejo: PocketBase da 404 a un "invitado" al editar por id
    assert not server.token_sospechoso(404, 10)       # token recién pedido: es un 404 de verdad
    assert not server.token_sospechoso(200, 9999) and not server.token_sospechoso(500, 9999)


def test_rutas_nuevas():
    rutas = {(getattr(r, "path", ""), tuple(sorted(getattr(r, "methods", []) or []))) for r in server.app.routes}
    paths = {p for p, _ in rutas}
    assert {"/subscribe/estado", "/publicacion/rechazo", "/internal/nombres"} <= paths
