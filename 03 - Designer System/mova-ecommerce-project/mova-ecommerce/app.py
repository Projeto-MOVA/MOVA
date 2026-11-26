"""
PROJETO MOVA — E-COMMERCE DE MODA FITNESS & WELLNESS
Servidor Flask refatorado com foco em segurança, separação de camadas e rotas JSON.
"""

import hmac
import os
import re
import secrets
import time
from datetime import datetime
from functools import wraps
from urllib.parse import urlparse

from flask import Flask, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_db, init_db

# Controle em memória de tentativas de login falhas por (ip, email)
LOGIN_ATTEMPTS: dict[tuple[str, str], dict] = {}
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 300

ALLOWED_ORDER_STATUSES = {
    "Aguardando Pagamento",
    "Pedido Confirmado",
    "Em Separação",
    "Em Trânsito",
    "Entregue",
    "Cancelado",
}

ALLOWED_SHIPPING_METHODS = {
    "Transportadora Expressa",
    "Retirada na Loja (Grátis)",
    "Same-Day Express",
}


def clean_text(value: str | None, max_len: int = 300) -> str:
    """Remove caracteres de controle perigosos e limita tamanho da entrada."""
    if not value:
        return ""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(value))
    return text.strip()[:max_len]


def is_valid_email(email: str) -> bool:
    """Valida formato básico de e-mail."""
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email))


def is_valid_image_url(url: str) -> bool:
    """Aceita apenas caminhos relativos seguros (/static/...) ou URLs http(s)."""
    if not url:
        return False
    if url.startswith("/static/"):
        return True
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def calculate_shipping_rule(subtotal_after_discount: float, shipping_method: str, cep: str) -> float:
    """
    Regra de frete MOVA:
    - R$ 450,00 ou mais, subtotal 0, ou Retirada na Loja: grátis (0.0)
    - Same-Day Express: R$ 35,00
    - CEP iniciado em 0 ou 1: R$ 19,90
    - Demais CEPs: R$ 29,90
    """
    if shipping_method == "Retirada na Loja (Grátis)" or subtotal_after_discount >= 450.0 or subtotal_after_discount == 0:
        return 0.0
    if shipping_method == "Same-Day Express":
        return 35.0
    clean_cep = "".join(ch for ch in (cep or "") if ch.isdigit())
    if clean_cep.startswith(("0", "1")):
        return 19.90
    return 29.90


def serialize_product(db, row) -> dict:
    """Serializa produto com variantes, cores, tamanhos e preço efetivo."""
    prod = dict(row)
    variants = db.execute(
        "SELECT id, color, size, stock FROM product_variants WHERE product_id = ? ORDER BY id ASC;",
        (prod["id"],),
    ).fetchall()
    prod["variants"] = [dict(v) for v in variants]
    prod["colors"] = list(dict.fromkeys(v["color"] for v in prod["variants"]))
    prod["sizes"] = ["PP", "P", "M", "G", "GG"]
    prod["total_stock"] = sum(v["stock"] for v in prod["variants"])
    prod["effective_price"] = prod["promo_price"] if prod["promo_price"] is not None else prod["price"]
    return prod


def get_or_create_csrf_token() -> str:
    """Obtém ou gera o token CSRF da sessão atual."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["csrf_token"] = token
    return token


def create_app(db_path: str | None = None) -> Flask:
    """Factory da aplicação Flask com validações obrigatórias de segurança."""
    secret_key = os.environ.get("MOVA_SECRET_KEY", "").strip()
    if not secret_key:
        raise RuntimeError(
            "ERRO DE SEGURANÇA: A variável de ambiente MOVA_SECRET_KEY é obrigatória. "
            "Defina MOVA_SECRET_KEY antes de iniciar a aplicação."
        )

    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.secret_key = secret_key
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["DB_PATH"] = db_path

    debug_env = os.environ.get("MOVA_DEBUG", "false").strip().lower()
    app.config["DEBUG"] = debug_env in ("1", "true", "yes")
    app.debug = app.config["DEBUG"]

    def _db():
        return get_db(app.config.get("DB_PATH"))

    init_db(app.config.get("DB_PATH"))

    # --------------------------------------------------------------------------
    # HOOKS DE SEGURANÇA (CSRF E CABEÇALHOS HTTP)
    # --------------------------------------------------------------------------
    @app.before_request
    def enforce_csrf():
        if request.method in ("POST", "PUT", "DELETE", "PATCH"):
            expected = session.get("csrf_token")
            provided = request.headers.get("X-CSRF-Token")
            if not provided and request.is_json:
                body = request.get_json(silent=True) or {}
                provided = body.get("_csrf_token")
            if not expected or not provided or not hmac.compare_digest(str(expected), str(provided)):
                return jsonify({"error": "Token CSRF ausente ou inválido."}), 403

    @app.after_request
    def add_security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "img-src 'self' https://images.unsplash.com data:; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "script-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    # --------------------------------------------------------------------------
    # DECORADORES DE AUTENTICAÇÃO E RBAC
    # --------------------------------------------------------------------------
    def login_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return jsonify({"error": "Autenticação obrigatória. Faça login para continuar."}), 401
            return fn(*args, **kwargs)

        return wrapper

    def admin_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if "user_id" not in session or session.get("user_role") != "admin":
                return jsonify({"error": "Acesso restrito ao perfil Administrador."}), 403
            return fn(*args, **kwargs)

        return wrapper

    # --------------------------------------------------------------------------
    # ROTA PRINCIPAL (HTML)
    # --------------------------------------------------------------------------
    @app.route("/")
    def index():
        csrf_token = get_or_create_csrf_token()
        return render_template("index.html", csrf_token=csrf_token)

    # --------------------------------------------------------------------------
    # ROTAS DE AUTENTICAÇÃO & SESSÃO
    # --------------------------------------------------------------------------
    @app.route("/api/session", methods=["GET"])
    def api_get_session():
        csrf_token = get_or_create_csrf_token()
        if "user_id" not in session:
            return jsonify({"authenticated": False, "user": None, "favorites": [], "csrf_token": csrf_token})

        db = _db()
        try:
            user = db.execute(
                "SELECT id, name, email, role, cpf, phone FROM users WHERE id = ?;",
                (session["user_id"],),
            ).fetchone()
            if not user:
                session.clear()
                csrf_token = get_or_create_csrf_token()
                return jsonify({"authenticated": False, "user": None, "favorites": [], "csrf_token": csrf_token})

            favs = [
                r["product_id"]
                for r in db.execute("SELECT product_id FROM favorites WHERE user_id = ?;", (user["id"],)).fetchall()
            ]
            return jsonify(
                {
                    "authenticated": True,
                    "user": dict(user),
                    "favorites": favs,
                    "csrf_token": csrf_token,
                }
            )
        finally:
            db.close()

    @app.route("/api/auth/login", methods=["POST"])
    def api_login():
        data = request.get_json(silent=True) or {}
        email = clean_text(data.get("email"), 160).lower()
        password = str(data.get("password") or "")

        client_ip = request.remote_addr or "unknown"
        attempt_key = (client_ip, email)
        now_ts = time.time()
        record = LOGIN_ATTEMPTS.get(attempt_key)

        if record and record.get("locked_until", 0) > now_ts:
            remaining = int(record["locked_until"] - now_ts)
            return jsonify(
                {"error": f"Muitas tentativas de login falhas. Tente novamente em {remaining} segundos."}
            ), 429

        db = _db()
        try:
            user = db.execute("SELECT * FROM users WHERE LOWER(email) = ?;", (email,)).fetchone()
            if not user or not check_password_hash(user["password_hash"], password):
                if not record or (now_ts - record.get("first_fail", 0)) > LOCKOUT_SECONDS:
                    record = {"count": 1, "first_fail": now_ts, "locked_until": 0}
                else:
                    record["count"] += 1
                    if record["count"] >= MAX_LOGIN_ATTEMPTS:
                        record["locked_until"] = now_ts + LOCKOUT_SECONDS
                LOGIN_ATTEMPTS[attempt_key] = record
                if record.get("locked_until", 0) > now_ts:
                    return jsonify(
                        {"error": "Muitas tentativas de login falhas. Conta temporariamente bloqueada por 5 minutos."}
                    ), 429
                return jsonify({"error": "E-mail ou senha inválidos."}), 401

            LOGIN_ATTEMPTS.pop(attempt_key, None)
            session["user_id"] = user["id"]
            session["user_role"] = user["role"]
            session["user_name"] = user["name"]
            csrf_token = get_or_create_csrf_token()

            return jsonify(
                {
                    "message": f"Bem-vindo(a), {user['name']}!",
                    "csrf_token": csrf_token,
                    "user": {
                        "id": user["id"],
                        "name": user["name"],
                        "email": user["email"],
                        "role": user["role"],
                        "cpf": user["cpf"],
                        "phone": user["phone"],
                    },
                }
            )
        finally:
            db.close()

    @app.route("/api/auth/register", methods=["POST"])
    def api_register():
        data = request.get_json(silent=True) or {}
        name = clean_text(data.get("name"), 120)
        email = clean_text(data.get("email"), 160).lower()
        password = str(data.get("password") or "")
        cpf = clean_text(data.get("cpf"), 20)
        phone = clean_text(data.get("phone"), 30)

        if not name or not is_valid_email(email) or len(password) < 6:
            return jsonify({"error": "Preencha nome, e-mail válido e senha com no mínimo 6 caracteres."}), 400

        db = _db()
        try:
            exists = db.execute("SELECT id FROM users WHERE LOWER(email) = ?;", (email,)).fetchone()
            if exists:
                return jsonify({"error": "Este e-mail já está cadastrado."}), 409

            now = datetime.now().strftime("%d/%m/%Y %H:%M")
            cur = db.cursor()
            cur.execute(
                """
                INSERT INTO users (name, email, password_hash, role, cpf, phone, created_at)
                VALUES (?, ?, ?, 'cliente', ?, ?, ?);
                """,
                (name, email, generate_password_hash(password), cpf, phone, now),
            )
            user_id = cur.lastrowid
            db.commit()

            session["user_id"] = user_id
            session["user_role"] = "cliente"
            session["user_name"] = name
            csrf_token = get_or_create_csrf_token()

            return (
                jsonify(
                    {
                        "message": "Cadastro realizado com sucesso!",
                        "csrf_token": csrf_token,
                        "user": {
                            "id": user_id,
                            "name": name,
                            "email": email,
                            "role": "cliente",
                            "cpf": cpf,
                            "phone": phone,
                        },
                    }
                ),
                201,
            )
        finally:
            db.close()

    @app.route("/api/auth/logout", methods=["POST"])
    def api_logout():
        session.clear()
        new_token = get_or_create_csrf_token()
        return jsonify({"message": "Sessão encerrada com segurança.", "csrf_token": new_token})

    # --------------------------------------------------------------------------
    # CATÁLOGO COM CONSULTAS PARAMETRIZADAS, PAGINAÇÃO E DETALHES
    # --------------------------------------------------------------------------
    @app.route("/api/products", methods=["GET"])
    def api_list_products():
        db = _db()
        try:
            try:
                page = max(1, int(request.args.get("page", 1)))
                per_page = max(1, min(24, int(request.args.get("per_page", 6))))
                max_price = float(request.args.get("max_price", 2000))
            except (TypeError, ValueError):
                return jsonify({"error": "Parâmetros de paginação ou preço inválidos."}), 400

            gender = clean_text(request.args.get("gender", "Todos"), 40)
            category = clean_text(request.args.get("category", "Todos"), 60)
            color = clean_text(request.args.get("color", "Todas"), 40)
            size = clean_text(request.args.get("size", "Todos"), 10)
            search = clean_text(request.args.get("search", ""), 100).lower()
            sort = clean_text(request.args.get("sort", "featured"), 20)
            only_new = request.args.get("only_new") == "1"
            only_promo = request.args.get("only_promo") == "1"

            conditions = ["COALESCE(p.promo_price, p.price) <= ?"]
            params: list = [max_price]

            if gender != "Todos":
                conditions.append("p.gender = ?")
                params.append(gender)
            if category != "Todos":
                conditions.append("p.category = ?")
                params.append(category)
            if only_new:
                conditions.append("p.is_new = 1")
            if only_promo:
                conditions.append("p.promo_price IS NOT NULL")
            if search:
                conditions.append("(LOWER(p.name) LIKE ? OR LOWER(p.category) LIKE ?)")
                like_term = f"%{search}%"
                params.extend([like_term, like_term])
            if color != "Todas":
                conditions.append(
                    "EXISTS (SELECT 1 FROM product_variants pv WHERE pv.product_id = p.id AND pv.color = ?)"
                )
                params.append(color)
            if size != "Todos":
                conditions.append(
                    "EXISTS (SELECT 1 FROM product_variants pv WHERE pv.product_id = p.id AND pv.size = ? AND pv.stock > 0)"
                )
                params.append(size)

            where_sql = " AND ".join(conditions)
            query = f"SELECT p.* FROM products p WHERE {where_sql};"
            rows = db.execute(query, params).fetchall()
            filtered = [serialize_product(db, r) for r in rows]

            if sort == "price-asc":
                filtered.sort(key=lambda x: x["effective_price"])
            elif sort == "price-desc":
                filtered.sort(key=lambda x: x["effective_price"], reverse=True)
            elif sort == "newest":
                filtered.sort(key=lambda x: (x["is_new"], x["id"]), reverse=True)
            else:
                filtered.sort(key=lambda x: (x["is_best_seller"], x["rating"]), reverse=True)

            total_items = len(filtered)
            total_pages = max(1, (total_items + per_page - 1) // per_page)
            page = min(page, total_pages)
            start = (page - 1) * per_page
            paginated = filtered[start : start + per_page]

            return jsonify(
                {
                    "items": paginated,
                    "pagination": {
                        "page": page,
                        "per_page": per_page,
                        "total_items": total_items,
                        "total_pages": total_pages,
                    },
                }
            )
        finally:
            db.close()

    @app.route("/api/products/<int:product_id>", methods=["GET"])
    def api_product_detail(product_id: int):
        db = _db()
        try:
            row = db.execute("SELECT * FROM products WHERE id = ?;", (product_id,)).fetchone()
            if not row:
                return jsonify({"error": "Produto não encontrado."}), 404
            product = serialize_product(db, row)
            reviews = [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM reviews WHERE product_id = ? ORDER BY id DESC;", (product_id,)
                ).fetchall()
            ]
            related_rows = db.execute("SELECT * FROM products WHERE id != ? LIMIT 4;", (product_id,)).fetchall()
            related = [serialize_product(db, r) for r in related_rows]
            return jsonify({"product": product, "reviews": reviews, "related": related})
        finally:
            db.close()

    # --------------------------------------------------------------------------
    # CARRINHO (FRETE, CUPONS, PIX) & CHECKOUT IDEMPOTENTE
    # --------------------------------------------------------------------------
    @app.route("/api/cart/calculate", methods=["POST"])
    def api_calculate_cart():
        data = request.get_json(silent=True) or {}
        items = data.get("items") or []
        if not isinstance(items, list):
            return jsonify({"error": "Formato de itens inválido."}), 400

        coupon_code = clean_text(data.get("coupon_code"), 40).upper()
        shipping_method = clean_text(data.get("shipping_method") or "Transportadora Expressa", 60)
        if shipping_method not in ALLOWED_SHIPPING_METHODS:
            shipping_method = "Transportadora Expressa"
        cep = clean_text(data.get("cep") or "01424-001", 15)
        payment_method = clean_text(data.get("payment_method") or "Cartão de Crédito", 80)

        db = _db()
        try:
            subtotal = 0.0
            enriched_items = []

            for it in items:
                if not isinstance(it, dict):
                    continue
                try:
                    prod_id = int(it.get("product_id"))
                    qty = max(1, int(it.get("quantity", 1)))
                except (TypeError, ValueError):
                    continue

                row = db.execute("SELECT * FROM products WHERE id = ?;", (prod_id,)).fetchone()
                if not row:
                    continue
                prod = serialize_product(db, row)
                line_total = prod["effective_price"] * qty
                subtotal += line_total
                enriched_items.append(
                    {
                        "product_id": prod["id"],
                        "name": prod["name"],
                        "image_main": prod["image_main"],
                        "color": clean_text(it.get("color"), 40),
                        "size": clean_text(it.get("size"), 10),
                        "quantity": qty,
                        "unit_price": prod["effective_price"],
                        "line_total": round(line_total, 2),
                    }
                )

            discount_percent = 0.0
            coupon_valid = False
            coupon_message = ""
            if coupon_code:
                cp = db.execute(
                    "SELECT * FROM coupons WHERE UPPER(code) = ? AND active = 1;", (coupon_code,)
                ).fetchone()
                if cp:
                    discount_percent = cp["discount_percent"]
                    coupon_valid = True
                    coupon_message = f"Cupom {cp['code']} aplicado ({int(discount_percent)}% OFF)."
                else:
                    coupon_message = "Cupom inválido ou expirado. Experimente MOVA10 ou BEMVINDO15."

            discount_amount = round(subtotal * (discount_percent / 100.0), 2)
            after_discount = max(0.0, subtotal - discount_amount)
            shipping_cost = calculate_shipping_rule(after_discount, shipping_method, cep)
            pix_discount = round((after_discount + shipping_cost) * 0.05, 2) if "PIX" in payment_method else 0.0
            total = round(max(0.0, after_discount + shipping_cost - pix_discount), 2)

            return jsonify(
                {
                    "items": enriched_items,
                    "subtotal": round(subtotal, 2),
                    "coupon_valid": coupon_valid,
                    "coupon_message": coupon_message,
                    "discount_amount": discount_amount,
                    "shipping_cost": shipping_cost,
                    "pix_discount": pix_discount,
                    "total": total,
                    "free_shipping_remaining": round(max(0.0, 450.0 - after_discount), 2),
                }
            )
        finally:
            db.close()

    @app.route("/api/checkout", methods=["POST"])
    @login_required
    def api_checkout():
        data = request.get_json(silent=True) or {}
        items = data.get("items") or []
        if not isinstance(items, list) or not items:
            return jsonify({"error": "Sua sacola está vazia."}), 400

        idempotency_key = clean_text(data.get("idempotency_key"), 120)
        db = _db()
        try:
            if idempotency_key:
                existing_tx = db.execute(
                    "SELECT order_code FROM processed_transactions WHERE idempotency_key = ?;",
                    (idempotency_key,),
                ).fetchone()
                if existing_tx:
                    existing_order = db.execute(
                        "SELECT order_code, status, total_amount, payment_method FROM orders WHERE order_code = ?;",
                        (existing_tx["order_code"],),
                    ).fetchone()
                    return (
                        jsonify(
                            {
                                "message": "Transação já processada anteriormente (Idempotência ativa).",
                                "order_code": existing_tx["order_code"],
                                "status": existing_order["status"] if existing_order else "Pedido Confirmado",
                                "total": existing_order["total_amount"] if existing_order else 0.0,
                                "payment_method": existing_order["payment_method"]
                                if existing_order
                                else (data.get("payment_method") or "Cartão"),
                            }
                        ),
                        200,
                    )

            address_text = clean_text(data.get("shipping_address"), 240)
            shipping_method = clean_text(data.get("shipping_method") or "Transportadora Expressa", 60)
            if shipping_method not in ALLOWED_SHIPPING_METHODS:
                shipping_method = "Transportadora Expressa"
            payment_method = clean_text(data.get("payment_method") or "Cartão de Crédito (6x sem juros)", 80)
            coupon_code = clean_text(data.get("coupon_code"), 40).upper()
            cep = clean_text(data.get("cep") or "01424-001", 15)

            if not address_text:
                return jsonify({"error": "Informe o endereço de entrega completo."}), 400

            cur = db.cursor()
            subtotal = 0.0
            prepared_lines = []

            for it in items:
                if not isinstance(it, dict):
                    return jsonify({"error": "Item inválido no carrinho."}), 400
                try:
                    prod_id = int(it.get("product_id"))
                    qty = int(it.get("quantity", 1))
                except (TypeError, ValueError):
                    return jsonify({"error": "Produto ou quantidade inválidos."}), 400

                if qty <= 0:
                    return jsonify({"error": "Quantidade de item deve ser maior que zero."}), 400

                color = clean_text(it.get("color"), 40)
                size = clean_text(it.get("size"), 10)

                prod = cur.execute("SELECT * FROM products WHERE id = ?;", (prod_id,)).fetchone()
                if not prod:
                    return jsonify({"error": "Produto inválido no carrinho."}), 400

                variant = cur.execute(
                    """
                    SELECT * FROM product_variants
                    WHERE product_id = ? AND color = ? AND size = ?;
                    """,
                    (prod["id"], color, size),
                ).fetchone()

                if not variant or variant["stock"] < qty:
                    avail = variant["stock"] if variant else 0
                    return (
                        jsonify(
                            {
                                "error": f"Estoque insuficiente para {prod['name']} ({color}/{size}). Disponível: {avail} un."
                            }
                        ),
                        409,
                    )

                unit_price = prod["promo_price"] if prod["promo_price"] is not None else prod["price"]
                subtotal += unit_price * qty
                prepared_lines.append((prod, variant, qty, unit_price))

            discount_amount = 0.0
            applied_coupon = None
            if coupon_code:
                cp = cur.execute(
                    "SELECT * FROM coupons WHERE UPPER(code) = ? AND active = 1;", (coupon_code,)
                ).fetchone()
                if cp:
                    discount_amount = round(subtotal * (cp["discount_percent"] / 100.0), 2)
                    applied_coupon = cp["code"]

            after_discount = max(0.0, subtotal - discount_amount)
            shipping_cost = calculate_shipping_rule(after_discount, shipping_method, cep)
            raw_total = after_discount + shipping_cost
            final_total = round(raw_total * 0.95 if "PIX" in payment_method else raw_total, 2)

            order_code = f"MV-2026-{datetime.now().strftime('%H%M%S')}-{secrets.token_hex(2).upper()}"
            now = datetime.now().strftime("%d/%m/%Y %H:%M")
            initial_status = "Aguardando Pagamento" if "Boleto" in payment_method else "Pedido Confirmado"

            cur.execute(
                """
                INSERT INTO orders (
                    order_code, user_id, channel, shipping_address, shipping_method,
                    shipping_cost, payment_method, coupon_code, discount_amount,
                    total_amount, status, tracking_code, created_at
                ) VALUES (?, ?, 'Site Online', ?, ?, ?, ?, ?, ?, ?, ?, 'Aguardando postagem', ?);
                """,
                (
                    order_code,
                    session["user_id"],
                    address_text,
                    shipping_method,
                    shipping_cost,
                    payment_method,
                    applied_coupon,
                    discount_amount,
                    final_total,
                    initial_status,
                    now,
                ),
            )
            order_id = cur.lastrowid

            for prod, variant, qty, unit_price in prepared_lines:
                cur.execute(
                    """
                    UPDATE product_variants
                    SET stock = stock - ?
                    WHERE id = ? AND stock >= ?;
                    """,
                    (qty, variant["id"], qty),
                )
                if cur.rowcount == 0:
                    db.rollback()
                    return jsonify({"error": f"Concorrência de estoque para {prod['name']}."}), 409

                cur.execute(
                    """
                    INSERT INTO order_items (order_id, product_id, product_name, color, size, quantity, unit_price)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (order_id, prod["id"], prod["name"], variant["color"], variant["size"], qty, unit_price),
                )

                cur.execute(
                    """
                    INSERT INTO stock_movements (
                        product_id, product_name, color, size, movement_type, delta, operator_name, reference_code, created_at
                    ) VALUES (?, ?, ?, ?, 'Venda Site Online', ?, ?, ?, ?)
                    """,
                    (
                        prod["id"],
                        prod["name"],
                        variant["color"],
                        variant["size"],
                        -qty,
                        session.get("user_name", "Cliente Web"),
                        order_code,
                        now,
                    ),
                )

            if idempotency_key:
                cur.execute(
                    "INSERT INTO processed_transactions (idempotency_key, order_code, created_at) VALUES (?, ?, ?);",
                    (idempotency_key, order_code, now),
                )

            db.commit()
            return (
                jsonify(
                    {
                        "message": "Pedido finalizado com sucesso!",
                        "order_code": order_code,
                        "status": initial_status,
                        "total": final_total,
                        "payment_method": payment_method,
                        "boleto_line": (
                            "23793.38128 60083.013528 56000.063307 1 99120000038900"
                            if "Boleto" in payment_method
                            else None
                        ),
                    }
                ),
                201,
            )
        finally:
            db.close()

    # --------------------------------------------------------------------------
    # ÁREA DO CLIENTE
    # --------------------------------------------------------------------------
    @app.route("/api/customer/dashboard", methods=["GET"])
    @login_required
    def api_customer_dashboard():
        db = _db()
        try:
            uid = session["user_id"]
            orders_rows = db.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC;", (uid,)).fetchall()
            orders = []
            for o in orders_rows:
                od = dict(o)
                items = db.execute("SELECT * FROM order_items WHERE order_id = ?;", (o["id"],)).fetchall()
                od["items"] = [dict(i) for i in items]
                orders.append(od)

            addresses = [
                dict(a)
                for a in db.execute(
                    "SELECT * FROM addresses WHERE user_id = ? ORDER BY is_default DESC, id DESC;", (uid,)
                ).fetchall()
            ]

            fav_rows = db.execute(
                """
                SELECT p.* FROM products p
                JOIN favorites f ON f.product_id = p.id
                WHERE f.user_id = ?;
                """,
                (uid,),
            ).fetchall()
            favorites = [serialize_product(db, r) for r in fav_rows]

            return jsonify({"orders": orders, "addresses": addresses, "favorites": favorites})
        finally:
            db.close()

    @app.route("/api/customer/favorites/toggle", methods=["POST"])
    @login_required
    def api_toggle_favorite():
        data = request.get_json(silent=True) or {}
        try:
            product_id = int(data.get("product_id"))
        except (TypeError, ValueError):
            return jsonify({"error": "Produto inválido."}), 400

        uid = session["user_id"]
        db = _db()
        try:
            prod = db.execute("SELECT id FROM products WHERE id = ?;", (product_id,)).fetchone()
            if not prod:
                return jsonify({"error": "Produto não encontrado."}), 404

            exists = db.execute(
                "SELECT 1 FROM favorites WHERE user_id = ? AND product_id = ?;", (uid, product_id)
            ).fetchone()
            if exists:
                db.execute("DELETE FROM favorites WHERE user_id = ? AND product_id = ?;", (uid, product_id))
                added = False
            else:
                db.execute("INSERT INTO favorites (user_id, product_id) VALUES (?, ?);", (uid, product_id))
                added = True
            db.commit()
            favs = [
                r["product_id"]
                for r in db.execute("SELECT product_id FROM favorites WHERE user_id = ?;", (uid,)).fetchall()
            ]
            return jsonify({"added": added, "favorites": favs})
        finally:
            db.close()

    @app.route("/api/customer/addresses", methods=["POST"])
    @login_required
    def api_add_address():
        data = request.get_json(silent=True) or {}
        label = clean_text(data.get("label") or "Novo Endereço", 60)
        cep = clean_text(data.get("cep"), 15)
        street = clean_text(data.get("street"), 160)
        city_state = clean_text(data.get("city_state"), 80)
        if not cep or not street or not city_state:
            return jsonify({"error": "Preencha CEP, rua/número e cidade/UF."}), 400

        db = _db()
        try:
            db.execute(
                """
                INSERT INTO addresses (user_id, label, cep, street, city_state, is_default)
                VALUES (?, ?, ?, ?, ?, 0);
                """,
                (session["user_id"], label, cep, street, city_state),
            )
            db.commit()
            return jsonify({"message": "Endereço salvo no seu perfil!"}), 201
        finally:
            db.close()

    # --------------------------------------------------------------------------
    # PAINEL ADMINISTRATIVO (KPIs, ESTOQUE, PDV, CRUD DE PRODUTOS E PEDIDOS)
    # --------------------------------------------------------------------------
    @app.route("/api/admin/overview", methods=["GET"])
    @admin_required
    def api_admin_overview():
        db = _db()
        try:
            orders_rows = db.execute(
                """
                SELECT o.*, u.name AS customer_name, u.email AS customer_email
                FROM orders o
                JOIN users u ON u.id = o.user_id
                ORDER BY o.id DESC;
                """
            ).fetchall()
            orders = [dict(o) for o in orders_rows]

            total_revenue = sum(o["total_amount"] for o in orders)
            status_counts: dict[str, int] = {}
            for o in orders:
                status_counts[o["status"]] = status_counts.get(o["status"], 0) + 1

            variants = db.execute("SELECT stock FROM product_variants;").fetchall()
            items_in_stock = sum(v["stock"] for v in variants)
            out_of_stock_variants = sum(1 for v in variants if v["stock"] == 0)

            low_stock_alerts = [
                dict(r)
                for r in db.execute(
                    """
                    SELECT pv.id AS variant_id, pv.product_id, p.sku_prefix, p.name, pv.color, pv.size, pv.stock
                    FROM product_variants pv
                    JOIN products p ON p.id = pv.product_id
                    WHERE pv.stock <= 2
                    ORDER BY pv.stock ASC, p.name ASC
                    LIMIT 8;
                    """
                ).fetchall()
            ]

            stock_movements = [
                dict(m) for m in db.execute("SELECT * FROM stock_movements ORDER BY id DESC LIMIT 20;").fetchall()
            ]

            customers = [
                dict(c)
                for c in db.execute(
                    """
                    SELECT u.id, u.name, u.email, u.cpf, u.phone, u.created_at,
                           COUNT(o.id) AS total_orders,
                           COALESCE(SUM(o.total_amount), 0) AS total_spent
                    FROM users u
                    LEFT JOIN orders o ON o.user_id = u.id
                    WHERE u.role = 'cliente'
                    GROUP BY u.id
                    ORDER BY total_spent DESC;
                    """
                ).fetchall()
            ]

            products_rows = db.execute("SELECT * FROM products ORDER BY id DESC;").fetchall()
            products = []
            for p in products_rows:
                pd = dict(p)
                p_vars = [
                    dict(v)
                    for v in db.execute(
                        "SELECT id, color, size, stock FROM product_variants WHERE product_id = ?;", (p["id"],)
                    ).fetchall()
                ]
                pd["variants"] = p_vars
                pd["total_stock"] = sum(v["stock"] for v in p_vars)
                products.append(pd)

            top_selling = sorted(products, key=lambda x: (x["is_best_seller"], x["rating"]), reverse=True)[:5]
            top_rated = sorted(products, key=lambda x: x["rating"], reverse=True)[:5]

            online_rev = sum(o["total_amount"] for o in orders if o["channel"] == "Site Online")
            store_rev = sum(o["total_amount"] for o in orders if o["channel"] == "Loja Física")

            # ORIGEM DE DADOS DE DEMONSTRAÇÃO (preservado do mova1.py original):
            # Os valores abaixo somam uma linha de base histórica fixa (+18450, +12950, +5500, +38 pedidos
            # e os primeiros 30 dias de daily_earnings) aos dados reais do SQLite para fins de exibição.
            demo_baseline_total = 18450.00
            demo_baseline_online = 12950.00
            demo_baseline_store = 5500.00
            avg_ticket = round((total_revenue + demo_baseline_total) / max(1, len(orders) + 38), 2)

            daily_earnings = [
                420, 680, 510, 890, 1120, 740, 950, 1340, 820, 610,
                980, 1450, 1290, 870, 1050, 1620, 1180, 940, 1390, 1780,
                1210, 990, 1480, 1890, 1520, 1310, 1670, 1940, 1580, 1720,
                round(total_revenue + 1850, 2),
            ]

            return jsonify(
                {
                    "kpis": {
                        "total_revenue": round(total_revenue + demo_baseline_total, 2),
                        "online_revenue": round(online_rev + demo_baseline_online, 2),
                        "store_revenue": round(store_rev + demo_baseline_store, 2),
                        "avg_ticket": avg_ticket,
                        "net_margin": round((total_revenue + demo_baseline_total) * 0.34, 2),
                        "items_in_stock": items_in_stock,
                        "out_of_stock_variants": out_of_stock_variants,
                        "total_orders": len(orders),
                        "status_counts": status_counts,
                    },
                    "low_stock_alerts": low_stock_alerts,
                    "stock_movements": stock_movements,
                    "customers": customers,
                    "daily_earnings": daily_earnings,
                    "top_selling": top_selling,
                    "top_rated": top_rated,
                    "products": products,
                    "orders": orders,
                }
            )
        finally:
            db.close()

    @app.route("/api/admin/stock/adjust", methods=["POST"])
    @admin_required
    def api_admin_adjust_stock():
        data = request.get_json(silent=True) or {}
        try:
            variant_id = int(data.get("variant_id"))
            delta = int(data.get("delta") or 0)
        except (TypeError, ValueError):
            return jsonify({"error": "Variante ou quantidade inválida."}), 400

        reason = clean_text(data.get("reason") or "Reposição de Fornecedor", 120)
        if not variant_id or delta == 0:
            return jsonify({"error": "Selecione a variante e informe uma quantidade diferente de zero."}), 400

        db = _db()
        try:
            row = db.execute(
                """
                SELECT pv.*, p.name AS product_name
                FROM product_variants pv
                JOIN products p ON p.id = pv.product_id
                WHERE pv.id = ?;
                """,
                (variant_id,),
            ).fetchone()

            if not row:
                return jsonify({"error": "Variante não encontrada."}), 404

            new_stock = row["stock"] + delta
            if new_stock < 0:
                return jsonify({"error": f"Saldo insuficiente para redução. Atual: {row['stock']} un."}), 400

            now = datetime.now().strftime("%d/%m/%Y %H:%M")
            db.execute("UPDATE product_variants SET stock = ? WHERE id = ?;", (new_stock, variant_id))
            db.execute(
                """
                INSERT INTO stock_movements (
                    product_id, product_name, color, size, movement_type, delta, operator_name, reference_code, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["product_id"],
                    row["product_name"],
                    row["color"],
                    row["size"],
                    reason,
                    delta,
                    session.get("user_name", "Admin"),
                    f"AJ-{datetime.now().strftime('%H%M%S')}",
                    now,
                ),
            )
            db.commit()
            return jsonify(
                {
                    "message": f"Estoque atualizado para {new_stock} un. ({row['product_name']} - {row['color']}/{row['size']})."
                }
            )
        finally:
            db.close()

    @app.route("/api/admin/pdv/sale", methods=["POST"])
    @admin_required
    def api_admin_pdv_sale():
        data = request.get_json(silent=True) or {}
        items = data.get("items") or []
        payment_method = clean_text(data.get("payment_method") or "Cartão Presencial", 80)
        try:
            customer_id = int(data.get("customer_id") or 2)
        except (TypeError, ValueError):
            return jsonify({"error": "Cliente inválido."}), 400

        if not isinstance(items, list) or not items:
            return jsonify({"error": "Adicione ao menos um item na venda presencial."}), 400

        db = _db()
        try:
            cur = db.cursor()
            subtotal = 0.0
            prepared = []

            for it in items:
                try:
                    var_id = int(it.get("variant_id"))
                    qty = int(it.get("quantity") or 1)
                except (TypeError, ValueError):
                    return jsonify({"error": "Item ou quantidade inválidos."}), 400

                if qty <= 0:
                    return jsonify({"error": "Quantidade deve ser maior que zero."}), 400

                variant = cur.execute(
                    """
                    SELECT pv.*, p.name AS product_name, p.price, p.promo_price
                    FROM product_variants pv
                    JOIN products p ON p.id = pv.product_id
                    WHERE pv.id = ?;
                    """,
                    (var_id,),
                ).fetchone()

                if not variant or variant["stock"] < qty:
                    return (
                        jsonify(
                            {"error": f"Estoque insuficiente para {variant['product_name'] if variant else 'item'}."}
                        ),
                        409,
                    )

                unit_price = variant["promo_price"] if variant["promo_price"] is not None else variant["price"]
                subtotal += unit_price * qty
                prepared.append((variant, qty, unit_price))

            order_code = f"PDV-2026-{datetime.now().strftime('%H%M%S')}-{secrets.token_hex(2).upper()}"
            now = datetime.now().strftime("%d/%m/%Y %H:%M")

            cur.execute(
                """
                INSERT INTO orders (
                    order_code, user_id, channel, shipping_address, shipping_method,
                    shipping_cost, payment_method, coupon_code, discount_amount,
                    total_amount, status, tracking_code, created_at
                ) VALUES (?, ?, 'Loja Física', 'Flagship MOVA Jardins - Balcão', 'Retirada Imediata', 0.0, ?, NULL, 0.0, ?, 'Entregue', 'Entregue no PDV', ?)
                """,
                (order_code, customer_id, payment_method, round(subtotal, 2), now),
            )
            order_id = cur.lastrowid

            for variant, qty, unit_price in prepared:
                cur.execute(
                    "UPDATE product_variants SET stock = stock - ? WHERE id = ? AND stock >= ?;",
                    (qty, variant["id"], qty),
                )
                if cur.rowcount == 0:
                    db.rollback()
                    return jsonify({"error": "Concorrência de estoque no PDV."}), 409

                cur.execute(
                    """
                    INSERT INTO order_items (order_id, product_id, product_name, color, size, quantity, unit_price)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id,
                        variant["product_id"],
                        variant["product_name"],
                        variant["color"],
                        variant["size"],
                        qty,
                        unit_price,
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO stock_movements (
                        product_id, product_name, color, size, movement_type, delta, operator_name, reference_code, created_at
                    ) VALUES (?, ?, ?, ?, 'Venda Loja Física (PDV)', ?, ?, ?, ?)
                    """,
                    (
                        variant["product_id"],
                        variant["product_name"],
                        variant["color"],
                        variant["size"],
                        -qty,
                        session.get("user_name", "Operador PDV"),
                        order_code,
                        now,
                    ),
                )

            db.commit()
            return (
                jsonify(
                    {
                        "message": f"Venda presencial {order_code} registrada com baixa atômica!",
                        "order_code": order_code,
                    }
                ),
                201,
            )
        finally:
            db.close()

    @app.route("/api/admin/products", methods=["POST"])
    @admin_required
    def api_admin_create_product():
        data = request.get_json(silent=True) or {}
        name = clean_text(data.get("name"), 140)
        category = clean_text(data.get("category") or "Tops & Camisetas", 60)
        gender = clean_text(data.get("gender") or "Feminino", 30)
        description = clean_text(
            data.get("description") or "Peça técnica MOVA desenvolvida para máximo conforto e performance.", 400
        )

        try:
            price = float(data.get("price") or 0)
            promo_raw = data.get("promo_price")
            promo_price = float(promo_raw) if promo_raw not in (None, "", 0) else None
            stock_per_variant = max(0, int(data.get("stock") or 5))
        except (TypeError, ValueError):
            return jsonify({"error": "Valores numéricos de preço ou estoque inválidos."}), 400

        raw_img = clean_text(data.get("image_main"), 500)
        default_img = "/static/img/products/mv-leg-01-main.svg"
        image_main = raw_img if is_valid_image_url(raw_img) else default_img

        if not name or price <= 0:
            return jsonify({"error": "Informe nome e preço válido para o produto."}), 400

        db = _db()
        try:
            cur = db.cursor()
            now = datetime.now().strftime("%d/%m/%Y %H:%M")
            sku = f"MV-ADM-{datetime.now().strftime('%M%S')}-{secrets.token_hex(2).upper()}"

            cur.execute(
                """
                INSERT INTO products (
                    sku_prefix, name, description, fabric_info, fit_info, category, gender,
                    price, promo_price, is_new, is_best_seller, rating, image_main, image_alt, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, 5.0, ?, ?, ?);
                """,
                (
                    sku,
                    name,
                    description,
                    "84% Poliamida Biodegradável, 16% Elastano",
                    "Modelagem Anatômica • Toque Suave",
                    category,
                    gender,
                    price,
                    promo_price,
                    image_main,
                    image_main,
                    now,
                ),
            )
            prod_id = cur.lastrowid

            for color in ["Sálvia", "Areia", "Preto Suave"]:
                for sz in ["PP", "P", "M", "G", "GG"]:
                    cur.execute(
                        "INSERT INTO product_variants (product_id, color, size, stock) VALUES (?, ?, ?, ?);",
                        (prod_id, color, sz, stock_per_variant),
                    )
            db.commit()
            return jsonify({"message": "Produto cadastrado com sucesso!", "id": prod_id}), 201
        finally:
            db.close()

    @app.route("/api/admin/products/<int:product_id>", methods=["PUT"])
    @admin_required
    def api_admin_update_product(product_id: int):
        data = request.get_json(silent=True) or {}
        db = _db()
        try:
            prod = db.execute("SELECT * FROM products WHERE id = ?;", (product_id,)).fetchone()
            if not prod:
                return jsonify({"error": "Produto não encontrado."}), 404

            name = clean_text(data.get("name") or prod["name"], 140)
            category = clean_text(data.get("category") or prod["category"], 60)
            gender = clean_text(data.get("gender") or prod["gender"], 30)

            try:
                price = float(data.get("price") or prod["price"])
                promo_raw = data.get("promo_price")
                promo_price = float(promo_raw) if promo_raw not in (None, "", 0) else None
                new_stock = data.get("stock")
                parsed_stock = max(0, int(new_stock)) if new_stock not in (None, "") else None
            except (TypeError, ValueError):
                return jsonify({"error": "Valores numéricos inválidos."}), 400

            db.execute(
                """
                UPDATE products
                SET name = ?, category = ?, gender = ?, price = ?, promo_price = ?
                WHERE id = ?;
                """,
                (name, category, gender, price, promo_price, product_id),
            )

            if parsed_stock is not None:
                db.execute("UPDATE product_variants SET stock = ? WHERE product_id = ?;", (parsed_stock, product_id))
            db.commit()
            return jsonify({"message": "Produto atualizado com sucesso!"})
        finally:
            db.close()

    @app.route("/api/admin/products/<int:product_id>", methods=["DELETE"])
    @admin_required
    def api_admin_delete_product(product_id: int):
        db = _db()
        try:
            cur = db.execute("DELETE FROM products WHERE id = ?;", (product_id,))
            db.commit()
            if cur.rowcount == 0:
                return jsonify({"error": "Produto não encontrado."}), 404
            return jsonify({"message": "Produto excluído do catálogo."})
        finally:
            db.close()

    @app.route("/api/admin/orders/<int:order_id>/status", methods=["PUT"])
    @admin_required
    def api_admin_update_order_status(order_id: int):
        data = request.get_json(silent=True) or {}
        status = clean_text(data.get("status"), 60)
        if not status or status not in ALLOWED_ORDER_STATUSES:
            return jsonify({"error": "Status inválido."}), 400
        db = _db()
        try:
            cur = db.execute("UPDATE orders SET status = ? WHERE id = ?;", (status, order_id))
            db.commit()
            if cur.rowcount == 0:
                return jsonify({"error": "Pedido não encontrado."}), 404
            return jsonify({"message": f"Status do pedido atualizado para {status}."})
        finally:
            db.close()

    return app


if __name__ == "__main__":
    application = create_app()
    port = int(os.environ.get("MOVA_PORT", "5000"))
    print("=================================================================")
    print("  MOVA E-COMMERCE FULL STACK (FLASK + SQLITE) INICIADO!")
    print(f"  Acesse no navegador: http://127.0.0.1:{port}")
    print(f"  Modo Debug: {application.debug}")
    print("=================================================================")
    application.run(debug=application.debug, port=port)
