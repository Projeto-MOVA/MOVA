import os
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from app import LOGIN_ATTEMPTS, create_app

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def app_ctx(tmp_path, monkeypatch):
    LOGIN_ATTEMPTS.clear()
    db_file = tmp_path / "test_mova.db"
    monkeypatch.setenv("MOVA_SECRET_KEY", "pytest-super-secret-key-2026-mova")
    monkeypatch.setenv("MOVA_DEBUG", "false")
    monkeypatch.setenv("MOVA_ADMIN_EMAIL", "admin@movatest.com")
    monkeypatch.setenv("MOVA_ADMIN_PASSWORD", "AdminTest#2026!")
    monkeypatch.setenv("MOVA_CLIENT_EMAIL", "client@movatest.com")
    monkeypatch.setenv("MOVA_CLIENT_PASSWORD", "ClientTest#2026!")
    application = create_app(db_path=str(db_file))
    application.config["TESTING"] = True
    yield application


@pytest.fixture()
def client(app_ctx):
    return app_ctx.test_client()


def get_csrf_token(client):
    res = client.get("/api/session")
    assert res.status_code == 200
    return res.get_json()["csrf_token"]


def login_as(client, email, password):
    token = get_csrf_token(client)
    return client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"X-CSRF-Token": token},
    )


def test_missing_secret_key_fails(tmp_path, monkeypatch):
    monkeypatch.delenv("MOVA_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="MOVA_SECRET_KEY"):
        create_app(db_path=str(tmp_path / "fail.db"))


def test_debug_mode_off_by_default(app_ctx):
    assert app_ctx.debug is False
    assert app_ctx.config["DEBUG"] is False


def test_no_hardcoded_secrets_in_source():
    forbidden = ["admin123", "cliente123", "mova-wellness-ads-secret-2026"]
    files_to_scan = [
        PROJECT_ROOT / "app.py",
        PROJECT_ROOT / "database.py",
        PROJECT_ROOT / "static" / "js" / "app.js",
        PROJECT_ROOT / "templates" / "index.html",
    ]
    for fpath in files_to_scan:
        content = fpath.read_text(encoding="utf-8")
        for secret in forbidden:
            assert secret not in content, f"Segredo '{secret}' encontrado em {fpath}"


def test_security_headers_present(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "Content-Security-Policy" in res.headers
    assert "script-src 'self'" in res.headers["Content-Security-Policy"]
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_csrf_protection_blocks_missing_token(client):
    res = client.post("/api/cart/calculate", json={"items": []})
    assert res.status_code == 403
    assert "CSRF" in res.get_json()["error"]


def test_auth_and_rbac_routes(client):
    token = get_csrf_token(client)

    # Sem login -> 401 nas rotas de cliente, 403 nas rotas de admin
    assert client.get("/api/customer/dashboard").status_code == 401
    assert client.post("/api/checkout", json={"items": []}, headers={"X-CSRF-Token": token}).status_code == 401
    assert client.get("/api/admin/overview").status_code == 403

    # Login como cliente -> acessa área do cliente, bloqueado no admin (403)
    res_login = login_as(client, "client@movatest.com", "ClientTest#2026!")
    assert res_login.status_code == 200
    assert client.get("/api/customer/dashboard").status_code == 200
    assert client.get("/api/admin/overview").status_code == 403
    assert (
        client.post(
            "/api/admin/products",
            json={"name": "Teste", "price": 100},
            headers={"X-CSRF-Token": token},
        ).status_code
        == 403
    )

    # Login como admin -> acessa painel admin
    res_admin = login_as(client, "admin@movatest.com", "AdminTest#2026!")
    assert res_admin.status_code == 200
    assert client.get("/api/admin/overview").status_code == 200


def test_login_rate_limiting(client):
    token = get_csrf_token(client)
    for _ in range(4):
        res = client.post(
            "/api/auth/login",
            json={"email": "client@movatest.com", "password": "wrong-password"},
            headers={"X-CSRF-Token": token},
        )
        assert res.status_code == 401

    res_lock = client.post(
        "/api/auth/login",
        json={"email": "client@movatest.com", "password": "wrong-password"},
        headers={"X-CSRF-Token": token},
    )
    assert res_lock.status_code == 429


def test_shipping_pix_and_coupon_rules(client):
    token = get_csrf_token(client)

    # Produto 10 custa 219.00 (< 450)
    # 1) Cupom inválido deve ser rejeitado e CEP iniciado em 0 custa R$ 19,90
    res1 = client.post(
        "/api/cart/calculate",
        json={
            "items": [{"product_id": 10, "color": "Areia", "size": "M", "quantity": 1}],
            "coupon_code": "INVALIDO99",
            "shipping_method": "Transportadora Expressa",
            "cep": "01424-001",
            "payment_method": "Cartão de Crédito",
        },
        headers={"X-CSRF-Token": token},
    )
    d1 = res1.get_json()
    assert res1.status_code == 200
    assert d1["coupon_valid"] is False
    assert d1["discount_amount"] == 0.0
    assert d1["shipping_cost"] == 19.90
    assert d1["total"] == 238.90

    # 2) CEP não iniciado em 0 ou 1 custa R$ 29,90 + cupom MOVA10 (10%)
    res2 = client.post(
        "/api/cart/calculate",
        json={
            "items": [{"product_id": 10, "color": "Areia", "size": "M", "quantity": 1}],
            "coupon_code": "MOVA10",
            "shipping_method": "Transportadora Expressa",
            "cep": "30130-000",
            "payment_method": "Cartão de Crédito",
        },
        headers={"X-CSRF-Token": token},
    )
    d2 = res2.get_json()
    assert d2["coupon_valid"] is True
    assert d2["discount_amount"] == 21.90
    assert d2["shipping_cost"] == 29.90
    assert d2["total"] == 227.00

    # 3) Same-Day Express custa R$ 35,00 + BEMVINDO15 (15%) + PIX 5% OFF
    res3 = client.post(
        "/api/cart/calculate",
        json={
            "items": [{"product_id": 10, "color": "Areia", "size": "M", "quantity": 1}],
            "coupon_code": "BEMVINDO15",
            "shipping_method": "Same-Day Express",
            "cep": "01424-001",
            "payment_method": "PIX Instantâneo (5% OFF)",
        },
        headers={"X-CSRF-Token": token},
    )
    d3 = res3.get_json()
    assert d3["coupon_valid"] is True
    assert d3["discount_amount"] == 32.85
    assert d3["shipping_cost"] == 35.0
    assert d3["pix_discount"] > 0

    # 4) Frete grátis >= R$ 450,00
    res4 = client.post(
        "/api/cart/calculate",
        json={
            "items": [{"product_id": 7, "color": "Sálvia", "size": "M", "quantity": 1}],
            "shipping_method": "Transportadora Expressa",
            "cep": "80000-000",
        },
        headers={"X-CSRF-Token": token},
    )
    assert res4.get_json()["shipping_cost"] == 0.0

    # 5) Retirada na Loja grátis mesmo abaixo de R$ 450,00
    res5 = client.post(
        "/api/cart/calculate",
        json={
            "items": [{"product_id": 10, "color": "Areia", "size": "M", "quantity": 1}],
            "shipping_method": "Retirada na Loja (Grátis)",
            "cep": "80000-000",
        },
        headers={"X-CSRF-Token": token},
    )
    assert res5.get_json()["shipping_cost"] == 0.0


def test_checkout_stock_validation_and_idempotency(client):
    login_res = login_as(client, "client@movatest.com", "ClientTest#2026!")
    token = login_res.get_json()["csrf_token"]

    # Tenta comprar mais unidades do que há em estoque -> 409
    res_over = client.post(
        "/api/checkout",
        json={
            "items": [{"product_id": 1, "color": "Sálvia", "size": "M", "quantity": 999}],
            "shipping_address": "Alameda Lorena, 1420",
            "shipping_method": "Transportadora Expressa",
            "payment_method": "PIX Instantâneo (5% OFF)",
            "cep": "01424-001",
            "idempotency_key": "tx-over-stock",
        },
        headers={"X-CSRF-Token": token},
    )
    assert res_over.status_code == 409

    # Consulta estoque atual da variante Sálvia / M do produto 1
    prod_before = client.get("/api/products/1").get_json()["product"]
    stock_before = next(v["stock"] for v in prod_before["variants"] if v["color"] == "Sálvia" and v["size"] == "M")

    # Checkout válido com chave de idempotência
    payload = {
        "items": [{"product_id": 1, "color": "Sálvia", "size": "M", "quantity": 2}],
        "shipping_address": "Alameda Lorena, 1420",
        "shipping_method": "Transportadora Expressa",
        "payment_method": "PIX Instantâneo (5% OFF)",
        "coupon_code": "MOVA10",
        "cep": "01424-001",
        "idempotency_key": "tx-idemp-001",
    }
    res_ok = client.post("/api/checkout", json=payload, headers={"X-CSRF-Token": token})
    assert res_ok.status_code == 201
    order_code = res_ok.get_json()["order_code"]

    # Reenvio com a mesma chave -> 200 e mesmo order_code, sem baixar estoque novamente
    res_dup = client.post("/api/checkout", json=payload, headers={"X-CSRF-Token": token})
    assert res_dup.status_code == 200
    assert res_dup.get_json()["order_code"] == order_code

    prod_after = client.get("/api/products/1").get_json()["product"]
    stock_after = next(v["stock"] for v in prod_after["variants"] if v["color"] == "Sálvia" and v["size"] == "M")
    assert stock_after == stock_before - 2


def test_sql_injection_protection_in_search(client):
    res = client.get("/api/products?search=' OR 1=1--")
    assert res.status_code == 200
    data = res.get_json()
    assert data["pagination"]["total_items"] == 0
    assert data["items"] == []


def test_input_sanitization_and_xss_prevention(client):
    login_res = login_as(client, "admin@movatest.com", "AdminTest#2026!")
    token = login_res.get_json()["csrf_token"]

    # Control characters removidos no backend e texto tratado com segurança
    res = client.post(
        "/api/admin/products",
        json={
            "name": "Top\x00 Teste <script>alert(1)</script>",
            "price": 199.90,
            "category": "Tops & Camisetas",
            "gender": "Feminino",
            "stock": 3,
        },
        headers={"X-CSRF-Token": token},
    )
    assert res.status_code == 201
    prod_id = res.get_json()["id"]
    prod = client.get(f"/api/products/{prod_id}").get_json()["product"]
    assert "\x00" not in prod["name"]

    # Garante que o front-end usa escapeHtml para prevenir XSS na renderização
    js_content = (PROJECT_ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "function escapeHtml(" in js_content
    assert "escapeHtml(p.name)" in js_content


def test_all_product_svgs_are_valid_xml(client):
    svg_dir = PROJECT_ROOT / "static" / "img" / "products"
    svgs = list(svg_dir.glob("*.svg"))
    assert len(svgs) >= 23
    for svg_path in svgs:
        ET.fromstring(svg_path.read_text(encoding="utf-8"))
        res = client.get(f"/static/img/products/{svg_path.name}")
        assert res.status_code == 200

