import os
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, request, jsonify, session, render_template_string
from werkzeug.security import generate_password_hash, check_password_hash

# ==============================================================================
# PROJETO MOVA — E-COMMERCE DE MODA FITNESS & WELLNESS (FULL STACK ADS)
# Stack: Python (Flask) + SQLite Relacional + HTML5 / CSS3 / JavaScript Puro
# ==============================================================================

app = Flask(__name__)
app.secret_key = os.environ.get("MOVA_SECRET_KEY", "mova-wellness-ads-secret-2026")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "mova_store.db")


# ------------------------------------------------------------------------------
# 1. CAMADA DE PERSISTÊNCIA E MODELAGEM RELACIONAL (SQLITE)
# ------------------------------------------------------------------------------
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    db = get_db()
    cursor = db.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'cliente',
            cpf TEXT,
            phone TEXT,
            created_at TEXT NOT NULL
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS addresses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            label TEXT NOT NULL,
            cep TEXT NOT NULL,
            street TEXT NOT NULL,
            city_state TEXT NOT NULL,
            is_default INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku_prefix TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            fabric_info TEXT NOT NULL,
            fit_info TEXT NOT NULL,
            category TEXT NOT NULL,
            gender TEXT NOT NULL,
            price REAL NOT NULL,
            promo_price REAL,
            is_new INTEGER NOT NULL DEFAULT 0,
            is_best_seller INTEGER NOT NULL DEFAULT 0,
            rating REAL NOT NULL DEFAULT 5.0,
            image_main TEXT NOT NULL,
            image_alt TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS product_variants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            color TEXT NOT NULL,
            size TEXT NOT NULL,
            stock INTEGER NOT NULL DEFAULT 0,
            UNIQUE(product_id, color, size),
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS favorites (
            user_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            PRIMARY KEY (user_id, product_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            author_name TEXT NOT NULL,
            size_bought TEXT NOT NULL,
            rating INTEGER NOT NULL,
            comment TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS coupons (
            code TEXT PRIMARY KEY,
            discount_percent REAL NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_code TEXT UNIQUE NOT NULL,
            user_id INTEGER NOT NULL,
            channel TEXT NOT NULL DEFAULT 'Site Online',
            shipping_address TEXT NOT NULL,
            shipping_method TEXT NOT NULL,
            shipping_cost REAL NOT NULL DEFAULT 0,
            payment_method TEXT NOT NULL,
            coupon_code TEXT,
            discount_amount REAL NOT NULL DEFAULT 0,
            total_amount REAL NOT NULL,
            status TEXT NOT NULL,
            tracking_code TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            color TEXT NOT NULL,
            size TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id)
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS stock_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            color TEXT NOT NULL,
            size TEXT NOT NULL,
            movement_type TEXT NOT NULL,
            delta INTEGER NOT NULL,
            operator_name TEXT NOT NULL,
            reference_code TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS processed_transactions (
            idempotency_key TEXT PRIMARY KEY,
            order_code TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
    """)

    db.commit()
    seed_database(db)
    db.close()


def seed_database(db):
    cur = db.cursor()
    existing_users = cur.execute("SELECT COUNT(*) FROM users;").fetchone()[0]
    if existing_users > 0:
        return

    now = datetime.now().strftime("%d/%m/%Y %H:%M")

    cur.execute("""
        INSERT INTO users (name, email, password_hash, role, cpf, phone, created_at)
        VALUES (?, ?, ?, 'admin', '111.222.333-44', '(11) 99000-0001', ?);
    """, ("Gestor MOVA Studio", "admin@movawellness.com.br", generate_password_hash("admin123"), now))

    cur.execute("""
        INSERT INTO users (name, email, password_hash, role, cpf, phone, created_at)
        VALUES (?, ?, ?, 'cliente', '384.910.228-09', '(11) 99842-1104', ?);
    """, ("Sofia Alencar", "sofia@movawellness.com.br", generate_password_hash("cliente123"), now))
    sofia_id = cur.lastrowid

    cur.executemany("""
        INSERT INTO addresses (user_id, label, cep, street, city_state, is_default)
        VALUES (?, ?, ?, ?, ?, ?);
    """, [
        (sofia_id, "Residência Jardins", "01424-001", "Alameda Lorena, 1420 - Apto 82", "São Paulo - SP", 1),
        (sofia_id, "Studio Wellness", "04538-132", "Av. Brigadeiro Faria Lima, 3477", "São Paulo - SP", 0)
    ])

    cur.executemany("INSERT INTO coupons (code, discount_percent, active) VALUES (?, ?, 1);", [
        ("MOVA10", 10.0),
        ("BEMVINDO15", 15.0)
    ])

    products_seed = [
        ("MV-LEG-01", "Legging Sculpt Seamless High-Waist",
         "Poliamida biodegradável com compressão arquitetônica sem costuras laterais e opacidade total.",
         "84% Poliamida Amni Soul Eco®, 16% Elastano Creora® • UV50+",
         "Modelagem Justa • Alta Compressão • Modelo veste P (1,76m)",
         "Calças & Leggings", "Feminino", 389.00, 329.00, 1, 1, 4.9,
         "https://images.unsplash.com/photo-1518310383802-640c2de311b2?auto=format&fit=crop&w=900&q=85",
         "https://images.unsplash.com/photo-1544367567-0f2fcb009e0b?auto=format&fit=crop&w=900&q=85",
         ["Sálvia", "Areia", "Preto Suave"]),

        ("MV-TOP-02", "Top Arquitetônico Assimétrico Pure",
         "Sustentação média com decote geométrico de um ombro e acabamento embutido para Pilates e Yoga.",
         "82% Poliamida Microfibra, 18% Elastano",
         "Modelagem Justa • Média Sustentação • Modelo veste P (1,76m)",
         "Tops & Camisetas", "Feminino", 269.00, None, 1, 1, 4.8,
         "https://images.unsplash.com/photo-1571019613454-1cb2f99b2d8b?auto=format&fit=crop&w=900&q=85",
         "https://images.unsplash.com/photo-1518611012118-696072aa579a?auto=format&fit=crop&w=900&q=85",
         ["Areia", "Off-White", "Preto Suave"]),

        ("MV-OUT-03", "Jaqueta Corta-Vento Técnica Flow",
         "Camada externa ultraleve repelente à água com cortes a laser para ventilação estratégica nas costas.",
         "100% Poliamida Ripstop Ultraleve com DWR Ecológico",
         "Modelagem Regular • Ultraleve • Modelo veste G (1,85m)",
         "Casacos & Outerwear", "Masculino", 740.00, 649.00, 0, 1, 5.0,
         "https://images.unsplash.com/photo-1517836357463-d25dfeac3438?auto=format&fit=crop&w=900&q=85",
         "https://images.unsplash.com/photo-1534438327276-14e5300c3a48?auto=format&fit=crop&w=900&q=85",
         ["Grafite", "Areia", "Preto Suave"]),

        ("MV-TEE-04", "Camiseta Performance Modal Breath",
         "Blend de Modal botânico e poliamida térmica que regula a temperatura corporal durante treinos.",
         "65% Modal Lenzing™, 30% Poliamida, 5% Elastano",
         "Modelagem Regular • Toque Botânico • Modelo veste M (1,82m)",
         "Tops & Camisetas", "Masculino", 249.00, None, 1, 1, 4.9,
         "https://images.unsplash.com/photo-1581009146145-b5ef050c2e1e?auto=format&fit=crop&w=900&q=85",
         "https://images.unsplash.com/photo-1571019614242-c5c5dee9f50b?auto=format&fit=crop&w=900&q=85",
         ["Off-White", "Sálvia", "Grafite", "Preto Suave"]),

        ("MV-SHO-05", "Shorts Duplo Kinetic 2-em-1",
         "Shorts externo em tecido plano multidirecional com bermuda interna de compressão muscular.",
         "88% Poliéster Reciclado, 12% Elastano",
         "Modelagem Regular • Compressão Interna • Modelo veste M (1,82m)",
         "Calças & Leggings", "Masculino", 329.00, None, 0, 0, 4.7,
         "https://images.unsplash.com/photo-1599058945522-28d584b6f0ff?auto=format&fit=crop&w=900&q=85",
         "https://images.unsplash.com/photo-1517836357463-d25dfeac3438?auto=format&fit=crop&w=900&q=85",
         ["Preto Suave", "Grafite", "Sálvia"]),

        ("MV-LNG-06", "Moletom Cropped Lounge Organic Fleece",
         "Moletom encorpado 420gsm em algodão orgânico peletizado com logo MOVA bordado em relevo tonal.",
         "100% Algodão Orgânico Certificado GOTS",
         "Modelagem Ampla • Algodão 420gsm • Modelo veste P (1,76m)",
         "Casacos & Outerwear", "Feminino", 520.00, 459.00, 0, 1, 4.9,
         "https://images.unsplash.com/photo-1515886657613-9f3515b0c78f?auto=format&fit=crop&w=900&q=85",
         "https://images.unsplash.com/photo-1518310383802-640c2de311b2?auto=format&fit=crop&w=900&q=85",
         ["Off-White", "Areia", "Sálvia"]),

        ("MV-MAC-07", "Macacão Unitard Ribbed Studio",
         "Peça única canelada com decote reto minimalista e costura anatômica que acompanha cada movimento.",
         "86% Poliamida Canelada, 14% Elastano",
         "Modelagem Justa • Média Compressão • Modelo veste P (1,76m)",
         "Conjuntos & Macacões", "Feminino", 489.00, None, 1, 0, 4.8,
         "https://images.unsplash.com/photo-1544367567-0f2fcb009e0b?auto=format&fit=crop&w=900&q=85",
         "https://images.unsplash.com/photo-1518611012118-696072aa579a?auto=format&fit=crop&w=900&q=85",
         ["Sálvia", "Preto Suave"]),

        ("MV-CAL-08", "Calça Jogger Alfaiataria Tech",
         "Calça masculina com elasticidade 4-way, bolsos selados a laser e punho limpo para transição urbana.",
         "90% Poliamida Tecnológica, 10% Elastano",
         "Modelagem Regular • Elasticidade 4-Way • Modelo veste G (1,85m)",
         "Calças & Leggings", "Masculino", 449.00, 399.00, 1, 0, 4.8,
         "https://images.unsplash.com/photo-1534438327276-14e5300c3a48?auto=format&fit=crop&w=900&q=85",
         "https://images.unsplash.com/photo-1581009146145-b5ef050c2e1e?auto=format&fit=crop&w=900&q=85",
         ["Grafite", "Areia", "Preto Suave"]),

        ("MV-TOP-09", "Top Alta Sustentação Cross-Back",
         "Alças cruzadas nas costas com elástico interno embutido e bojo removível respirável.",
         "80% Poliamida High-Compression, 20% Elastano",
         "Modelagem Justa • Alta Sustentação • Modelo veste M (1,76m)",
         "Tops & Camisetas", "Feminino", 289.00, 249.00, 0, 1, 4.9,
         "https://images.unsplash.com/photo-1518611012118-696072aa579a?auto=format&fit=crop&w=900&q=85",
         "https://images.unsplash.com/photo-1571019613454-1cb2f99b2d8b?auto=format&fit=crop&w=900&q=85",
         ["Preto Suave", "Sálvia", "Off-White"]),

        ("MV-REG-10", "Regata Seamless Mesh Runner",
         "Microperfurações a laser nas zonas de maior transpiração com acabamento termocolado sem atrito.",
         "92% Poliamida Ultraleve, 8% Elastano",
         "Modelagem Regular • Ultraventilada • Modelo veste M (1,82m)",
         "Tops & Camisetas", "Masculino", 219.00, None, 1, 0, 4.7,
         "https://images.unsplash.com/photo-1571019614242-c5c5dee9f50b?auto=format&fit=crop&w=900&q=85",
         "https://images.unsplash.com/photo-1599058945522-28d584b6f0ff?auto=format&fit=crop&w=900&q=85",
         ["Areia", "Grafite", "Off-White"])
    ]

    sizes_scale = ["PP", "P", "M", "G", "GG"]
    for idx, p in enumerate(products_seed):
        cur.execute("""
            INSERT INTO products (
                sku_prefix, name, description, fabric_info, fit_info, category, gender,
                price, promo_price, is_new, is_best_seller, rating, image_main, image_alt, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """, (*p[:14], now))
        prod_id = cur.lastrowid

        for c_i, color in enumerate(p[14]):
            for s_i, sz in enumerate(sizes_scale):
                stock_qty = 0 if (c_i == 1 and s_i == 0) else (2 if s_i == 4 else 5 + ((idx + c_i + s_i) % 5))
                cur.execute("""
                    INSERT INTO product_variants (product_id, color, size, stock)
                    VALUES (?, ?, ?, ?);
                """, (prod_id, color, sz, stock_qty))

        cur.execute("""
            INSERT INTO reviews (product_id, author_name, size_bought, rating, comment, created_at)
            VALUES (?, ?, 'M', 5, 'Caimento impecável, tecido encorpado com toque extremamente macio e sofisticado.', ?);
        """, (prod_id, "Camila Vasconcelos" if p[6] == "Feminino" else "Rafael Monteiro", "18/11/2026"))

    cur.executemany("INSERT INTO favorites (user_id, product_id) VALUES (?, ?);", [
        (sofia_id, 1),
        (sofia_id, 2),
        (sofia_id, 6)
    ])

    orders_seed = [
        ("MV-2026-801", sofia_id, "Site Online", "Alameda Lorena, 1420 - São Paulo/SP", "Transportadora Expressa", 0.0,
         "Cartão de Crédito (6x sem juros)", "MOVA10", 32.90, 296.10, "Entregue", "BR883710291MV", "05/11/2026"),
        ("MV-2026-842", sofia_id, "Site Online", "Alameda Lorena, 1420 - São Paulo/SP", "Transportadora Expressa", 0.0,
         "PIX Instantâneo (5% OFF)", None, 0.0, 568.10, "Em Trânsito", "BR948102945MV", "18/11/2026"),
        ("PDV-2026-019", sofia_id, "Loja Física", "Flagship MOVA Jardins - Balcão", "Retirada na Loja", 0.0,
         "Boleto Bancário", None, 0.0, 649.00, "Aguardando Pagamento", "Retirada em Loja", "22/11/2026")
    ]
    for o in orders_seed:
        cur.execute("""
            INSERT INTO orders (
                order_code, user_id, channel, shipping_address, shipping_method,
                shipping_cost, payment_method, coupon_code, discount_amount,
                total_amount, status, tracking_code, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """, o)
        ord_id = cur.lastrowid
        cur.execute("""
            INSERT INTO order_items (order_id, product_id, product_name, color, size, quantity, unit_price)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (ord_id, 1, "Legging Sculpt Seamless High-Waist", "Sálvia", "M", 1, o[9]))

    cur.executemany("""
        INSERT INTO stock_movements (
            product_id, product_name, color, size, movement_type, delta, operator_name, reference_code, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
    """, [
        (1, "Legging Sculpt Seamless High-Waist", "Sálvia", "M", "Entrada Fornecedor (Amni Soul)", 10, "Gestor MOVA Studio", "NF-2026-104", "01/11/2026 09:30"),
        (1, "Legging Sculpt Seamless High-Waist", "Sálvia", "M", "Venda Site Online", -1, "Checkout Web", "MV-2026-801", "05/11/2026 14:15"),
        (3, "Jaqueta Corta-Vento Técnica Flow", "Grafite", "G", "Venda Loja Física (PDV)", -1, "Gestor MOVA Studio", "PDV-2026-019", "19/11/2026 17:40")
    ])

    db.commit()


# ------------------------------------------------------------------------------
# 2. DECORADORES DE AUTENTICAÇÃO E AUTORIZAÇÃO POR PERFIL (RBAC)
# ------------------------------------------------------------------------------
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


# ------------------------------------------------------------------------------
# 3. REGRAS DE NEGÓCIO NO SERVIDOR (FRETE, CUPONS, PREÇO EFETIVO)
# ------------------------------------------------------------------------------
def calculate_shipping_rule(subtotal_after_discount: float, shipping_method: str, cep: str) -> float:
    if shipping_method == "Retirada na Loja (Grátis)" or subtotal_after_discount >= 450.0 or subtotal_after_discount == 0:
        return 0.0
    if shipping_method == "Same-Day Express":
        return 35.0
    clean_cep = "".join(ch for ch in (cep or "") if ch.isdigit())
    if clean_cep.startswith(("0", "1")):
        return 19.90
    return 29.90


def serialize_product(db, row):
    prod = dict(row)
    variants = db.execute(
        "SELECT id, color, size, stock FROM product_variants WHERE product_id = ? ORDER BY id ASC;",
        (prod["id"],)
    ).fetchall()
    prod["variants"] = [dict(v) for v in variants]
    prod["colors"] = list(dict.fromkeys(v["color"] for v in prod["variants"]))
    prod["sizes"] = ["PP", "P", "M", "G", "GG"]
    prod["total_stock"] = sum(v["stock"] for v in prod["variants"])
    prod["effective_price"] = prod["promo_price"] if prod["promo_price"] is not None else prod["price"]
    return prod


# ------------------------------------------------------------------------------
# 4. ROTAS DE AUTENTICAÇÃO & PERFIL DO CLIENTE
# ------------------------------------------------------------------------------
@app.route("/api/session", methods=["GET"])
def api_get_session():
    if "user_id" not in session:
        return jsonify({"authenticated": False, "user": None, "favorites": []})
    db = get_db()
    user = db.execute(
        "SELECT id, name, email, role, cpf, phone FROM users WHERE id = ?;",
        (session["user_id"],)
    ).fetchone()
    if not user:
        session.clear()
        return jsonify({"authenticated": False, "user": None, "favorites": []})
    favs = [r["product_id"] for r in db.execute(
        "SELECT product_id FROM favorites WHERE user_id = ?;", (user["id"],)
    ).fetchall()]
    return jsonify({"authenticated": True, "user": dict(user), "favorites": favs})


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE LOWER(email) = ?;", (email,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "E-mail ou senha inválidos."}), 401

    session["user_id"] = user["id"]
    session["user_role"] = user["role"]
    session["user_name"] = user["name"]

    return jsonify({
        "message": f"Bem-vindo(a), {user['name']}!",
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "role": user["role"],
            "cpf": user["cpf"],
            "phone": user["phone"]
        }
    })


@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    cpf = (data.get("cpf") or "").strip()
    phone = (data.get("phone") or "").strip()

    if not name or not email or len(password) < 6:
        return jsonify({"error": "Preencha nome, e-mail válido e senha com no mínimo 6 caracteres."}), 400

    db = get_db()
    exists = db.execute("SELECT id FROM users WHERE LOWER(email) = ?;", (email,)).fetchone()
    if exists:
        return jsonify({"error": "Este e-mail já está cadastrado."}), 409

    now = datetime.now().strftime("%d/%m/%Y %H:%M")
    cur = db.cursor()
    cur.execute("""
        INSERT INTO users (name, email, password_hash, role, cpf, phone, created_at)
        VALUES (?, ?, ?, 'cliente', ?, ?, ?);
    """, (name, email, generate_password_hash(password), cpf, phone, now))
    user_id = cur.lastrowid
    db.commit()

    session["user_id"] = user_id
    session["user_role"] = "cliente"
    session["user_name"] = name

    return jsonify({
        "message": "Cadastro realizado com sucesso!",
        "user": {"id": user_id, "name": name, "email": email, "role": "cliente", "cpf": cpf, "phone": phone}
    }), 201


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"message": "Sessão encerrada com segurança."})


# ------------------------------------------------------------------------------
# 5. CATÁLOGO COM PAGINAÇÃO, FILTROS DINÂMICOS E DETALHES DO PRODUTO
# ------------------------------------------------------------------------------
@app.route("/api/products", methods=["GET"])
def api_list_products():
    db = get_db()
    page = max(1, int(request.args.get("page", 1)))
    per_page = max(1, min(24, int(request.args.get("per_page", 6))))
    gender = request.args.get("gender", "Todos")
    category = request.args.get("category", "Todos")
    color = request.args.get("color", "Todas")
    size = request.args.get("size", "Todos")
    max_price = float(request.args.get("max_price", 2000))
    search = (request.args.get("search") or "").strip().lower()
    sort = request.args.get("sort", "featured")
    only_new = request.args.get("only_new") == "1"
    only_promo = request.args.get("only_promo") == "1"

    rows = db.execute("SELECT * FROM products;").fetchall()
    all_products = [serialize_product(db, r) for r in rows]

    filtered = []
    for p in all_products:
        if gender != "Todos" and p["gender"] != gender:
            continue
        if category != "Todos" and p["category"] != category:
            continue
        if color != "Todas" and color not in p["colors"]:
            continue
        if size != "Todos":
            has_stock = any(v["size"] == size and v["stock"] > 0 for v in p["variants"])
            if not has_stock:
                continue
        if p["effective_price"] > max_price:
            continue
        if only_new and not p["is_new"]:
            continue
        if only_promo and p["promo_price"] is None:
            continue
        if search and (search not in p["name"].lower() and search not in p["category"].lower()):
            continue
        filtered.append(p)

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
    paginated = filtered[start:start + per_page]

    return jsonify({
        "items": paginated,
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total_items": total_items,
            "total_pages": total_pages
        }
    })


@app.route("/api/products/<int:product_id>", methods=["GET"])
def api_product_detail(product_id):
    db = get_db()
    row = db.execute("SELECT * FROM products WHERE id = ?;", (product_id,)).fetchone()
    if not row:
        return jsonify({"error": "Produto não encontrado."}), 404
    product = serialize_product(db, row)
    reviews = [dict(r) for r in db.execute(
        "SELECT * FROM reviews WHERE product_id = ? ORDER BY id DESC;", (product_id,)
    ).fetchall()]
    related_rows = db.execute(
        "SELECT * FROM products WHERE id != ? LIMIT 4;", (product_id,)
    ).fetchall()
    related = [serialize_product(db, r) for r in related_rows]
    return jsonify({"product": product, "reviews": reviews, "related": related})


# ------------------------------------------------------------------------------
# 6. CARRINHO (CÁLCULO DE FRETE E VALIDAÇÃO DE CUPOM NO SERVIDOR) & CHECKOUT
# ------------------------------------------------------------------------------
@app.route("/api/cart/calculate", methods=["POST"])
def api_calculate_cart():
    data = request.get_json() or {}
    items = data.get("items") or []
    coupon_code = (data.get("coupon_code") or "").strip().upper()
    shipping_method = data.get("shipping_method") or "Transportadora Expressa"
    cep = data.get("cep") or "01424-001"
    payment_method = data.get("payment_method") or "Cartão de Crédito"

    db = get_db()
    subtotal = 0.0
    enriched_items = []

    for it in items:
        row = db.execute("SELECT * FROM products WHERE id = ?;", (it.get("product_id"),)).fetchone()
        if not row:
            continue
        prod = serialize_product(db, row)
        qty = max(1, int(it.get("quantity", 1)))
        line_total = prod["effective_price"] * qty
        subtotal += line_total
        enriched_items.append({
            "product_id": prod["id"],
            "name": prod["name"],
            "image_main": prod["image_main"],
            "color": it.get("color"),
            "size": it.get("size"),
            "quantity": qty,
            "unit_price": prod["effective_price"],
            "line_total": round(line_total, 2)
        })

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

    return jsonify({
        "items": enriched_items,
        "subtotal": round(subtotal, 2),
        "coupon_valid": coupon_valid,
        "coupon_message": coupon_message,
        "discount_amount": discount_amount,
        "shipping_cost": shipping_cost,
        "pix_discount": pix_discount,
        "total": total,
        "free_shipping_remaining": round(max(0.0, 450.0 - after_discount), 2)
    })


@app.route("/api/checkout", methods=["POST"])
@login_required
def api_checkout():
    data = request.get_json() or {}
    items = data.get("items") or []
    if not items:
        return jsonify({"error": "Sua sacola está vazia."}), 400

    idempotency_key = (data.get("idempotency_key") or "").strip()
    db = get_db()
    if idempotency_key:
        existing_tx = db.execute(
            "SELECT order_code FROM processed_transactions WHERE idempotency_key = ?;",
            (idempotency_key,)
        ).fetchone()
        if existing_tx:
            return jsonify({
                "message": "Transação já processada anteriormente (Idempotência ativa).",
                "order_code": existing_tx["order_code"],
                "status": "Pedido Confirmado",
                "total": 0.0,
                "payment_method": data.get("payment_method") or "Cartão"
            }), 200

    address_text = (data.get("shipping_address") or "").strip()
    shipping_method = data.get("shipping_method") or "Transportadora Expressa"
    payment_method = data.get("payment_method") or "Cartão de Crédito (6x sem juros)"
    coupon_code = (data.get("coupon_code") or "").strip()
    cep = data.get("cep") or "01424-001"

    if not address_text:
        return jsonify({"error": "Informe o endereço de entrega completo."}), 400

    cur = db.cursor()
    subtotal = 0.0
    prepared_lines = []

    for it in items:
        prod = cur.execute("SELECT * FROM products WHERE id = ?;", (it.get("product_id"),)).fetchone()
        if not prod:
            return jsonify({"error": "Produto inválido no carrinho."}), 400

        variant = cur.execute("""
            SELECT * FROM product_variants
            WHERE product_id = ? AND color = ? AND size = ?;
        """, (prod["id"], it.get("color"), it.get("size"))).fetchone()

        qty = int(it.get("quantity", 1))
        if not variant or variant["stock"] < qty:
            avail = variant["stock"] if variant else 0
            return jsonify({
                "error": f"Estoque insuficiente para {prod['name']} ({it.get('color')}/{it.get('size')}). Disponível: {avail} un."
            }), 409

        unit_price = prod["promo_price"] if prod["promo_price"] is not None else prod["price"]
        subtotal += unit_price * qty
        prepared_lines.append((prod, variant, qty, unit_price))

    discount_amount = 0.0
    if coupon_code:
        cp = cur.execute(
            "SELECT * FROM coupons WHERE UPPER(code) = ? AND active = 1;", (coupon_code.upper(),)
        ).fetchone()
        if cp:
            discount_amount = round(subtotal * (cp["discount_percent"] / 100.0), 2)

    after_discount = max(0.0, subtotal - discount_amount)
    shipping_cost = calculate_shipping_rule(after_discount, shipping_method, cep)
    raw_total = after_discount + shipping_cost
    final_total = round(raw_total * 0.95 if "PIX" in payment_method else raw_total, 2)

    order_code = f"MV-2026-{datetime.now().strftime('%H%M%S')}"
    now = datetime.now().strftime("%d/%m/%Y %H:%M")
    initial_status = "Aguardando Pagamento" if "Boleto" in payment_method else "Pedido Confirmado"

    cur.execute("""
        INSERT INTO orders (
            order_code, user_id, channel, shipping_address, shipping_method,
            shipping_cost, payment_method, coupon_code, discount_amount,
            total_amount, status, tracking_code, created_at
        ) VALUES (?, ?, 'Site Online', ?, ?, ?, ?, ?, ?, ?, ?, 'Aguardando postagem', ?);
    """, (
        order_code, session["user_id"], address_text, shipping_method,
        shipping_cost, payment_method, coupon_code or None, discount_amount,
        final_total, initial_status, now
    ))
    order_id = cur.lastrowid

    for prod, variant, qty, unit_price in prepared_lines:
        cur.execute("""
            INSERT INTO order_items (order_id, product_id, product_name, color, size, quantity, unit_price)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (order_id, prod["id"], prod["name"], variant["color"], variant["size"], qty, unit_price))

        cur.execute(
            "UPDATE product_variants SET stock = stock - ? WHERE id = ?;",
            (qty, variant["id"])
        )

        cur.execute("""
            INSERT INTO stock_movements (
                product_id, product_name, color, size, movement_type, delta, operator_name, reference_code, created_at
            ) VALUES (?, ?, ?, ?, 'Venda Site Online', ?, ?, ?, ?)
        """, (
            prod["id"], prod["name"], variant["color"], variant["size"],
            -qty, session.get("user_name", "Cliente Web"), order_code, now
        ))

    if idempotency_key:
        cur.execute(
            "INSERT INTO processed_transactions (idempotency_key, order_code, created_at) VALUES (?, ?, ?);",
            (idempotency_key, order_code, now)
        )

    db.commit()
    return jsonify({
        "message": "Pedido finalizado com sucesso!",
        "order_code": order_code,
        "status": initial_status,
        "total": final_total,
        "payment_method": payment_method,
        "boleto_line": "23793.38128 60083.013528 56000.063307 1 99120000038900" if "Boleto" in payment_method else None
    }), 201


# ------------------------------------------------------------------------------
# 7. ÁREA DO CLIENTE (PEDIDOS, FAVORITOS, ENDEREÇOS)
# ------------------------------------------------------------------------------
@app.route("/api/customer/dashboard", methods=["GET"])
@login_required
def api_customer_dashboard():
    db = get_db()
    uid = session["user_id"]
    orders_rows = db.execute(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC;", (uid,)
    ).fetchall()
    orders = []
    for o in orders_rows:
        od = dict(o)
        items = db.execute("SELECT * FROM order_items WHERE order_id = ?;", (o["id"],)).fetchall()
        od["items"] = [dict(i) for i in items]
        orders.append(od)

    addresses = [dict(a) for a in db.execute(
        "SELECT * FROM addresses WHERE user_id = ? ORDER BY is_default DESC, id DESC;", (uid,)
    ).fetchall()]

    fav_rows = db.execute("""
        SELECT p.* FROM products p
        JOIN favorites f ON f.product_id = p.id
        WHERE f.user_id = ?;
    """, (uid,)).fetchall()
    favorites = [serialize_product(db, r) for r in fav_rows]

    return jsonify({"orders": orders, "addresses": addresses, "favorites": favorites})


@app.route("/api/customer/favorites/toggle", methods=["POST"])
@login_required
def api_toggle_favorite():
    data = request.get_json() or {}
    product_id = data.get("product_id")
    uid = session["user_id"]
    db = get_db()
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
    favs = [r["product_id"] for r in db.execute(
        "SELECT product_id FROM favorites WHERE user_id = ?;", (uid,)
    ).fetchall()]
    return jsonify({"added": added, "favorites": favs})


@app.route("/api/customer/addresses", methods=["POST"])
@login_required
def api_add_address():
    data = request.get_json() or {}
    label = (data.get("label") or "Novo Endereço").strip()
    cep = (data.get("cep") or "").strip()
    street = (data.get("street") or "").strip()
    city_state = (data.get("city_state") or "").strip()
    if not cep or not street or not city_state:
        return jsonify({"error": "Preencha CEP, rua/número e cidade/UF."}), 400
    db = get_db()
    db.execute("""
        INSERT INTO addresses (user_id, label, cep, street, city_state, is_default)
        VALUES (?, ?, ?, ?, ?, 0);
    """, (session["user_id"], label, cep, street, city_state))
    db.commit()
    return jsonify({"message": "Endereço salvo no seu perfil!"}), 201


# ------------------------------------------------------------------------------
# 8. PAINEL ADMINISTRATIVO (KPIs, CRUD COMPLETO DE PRODUTOS, PDV E PEDIDOS)
# ------------------------------------------------------------------------------
@app.route("/api/admin/overview", methods=["GET"])
@admin_required
def api_admin_overview():
    db = get_db()
    orders_rows = db.execute("""
        SELECT o.*, u.name AS customer_name, u.email AS customer_email
        FROM orders o
        JOIN users u ON u.id = o.user_id
        ORDER BY o.id DESC;
    """).fetchall()
    orders = [dict(o) for o in orders_rows]

    total_revenue = sum(o["total_amount"] for o in orders)
    status_counts = {}
    for o in orders:
        status_counts[o["status"]] = status_counts.get(o["status"], 0) + 1

    variants = db.execute("SELECT stock FROM product_variants;").fetchall()
    items_in_stock = sum(v["stock"] for v in variants)
    out_of_stock_variants = sum(1 for v in variants if v["stock"] == 0)

    low_stock_alerts = [dict(r) for r in db.execute("""
        SELECT pv.id AS variant_id, pv.product_id, p.sku_prefix, p.name, pv.color, pv.size, pv.stock
        FROM product_variants pv
        JOIN products p ON p.id = pv.product_id
        WHERE pv.stock <= 2
        ORDER BY pv.stock ASC, p.name ASC
        LIMIT 8;
    """).fetchall()]

    stock_movements = [dict(m) for m in db.execute(
        "SELECT * FROM stock_movements ORDER BY id DESC LIMIT 20;"
    ).fetchall()]

    customers = [dict(c) for c in db.execute("""
        SELECT u.id, u.name, u.email, u.cpf, u.phone, u.created_at,
               COUNT(o.id) AS total_orders,
               COALESCE(SUM(o.total_amount), 0) AS total_spent
        FROM users u
        LEFT JOIN orders o ON o.user_id = u.id
        WHERE u.role = 'cliente'
        GROUP BY u.id
        ORDER BY total_spent DESC;
    """).fetchall()]

    products_rows = db.execute("SELECT * FROM products ORDER BY id DESC;").fetchall()
    products = []
    for p in products_rows:
        pd = dict(p)
        p_vars = [dict(v) for v in db.execute(
            "SELECT id, color, size, stock FROM product_variants WHERE product_id = ?;", (p["id"],)
        ).fetchall()]
        pd["variants"] = p_vars
        pd["total_stock"] = sum(v["stock"] for v in p_vars)
        products.append(pd)

    top_selling = sorted(products, key=lambda x: (x["is_best_seller"], x["rating"]), reverse=True)[:5]
    top_rated = sorted(products, key=lambda x: x["rating"], reverse=True)[:5]

    online_rev = sum(o["total_amount"] for o in orders if o["channel"] == "Site Online")
    store_rev = sum(o["total_amount"] for o in orders if o["channel"] == "Loja Física")
    avg_ticket = round((total_revenue + 18450.00) / max(1, len(orders) + 38), 2)

    daily_earnings = [
        420, 680, 510, 890, 1120, 740, 950, 1340, 820, 610,
        980, 1450, 1290, 870, 1050, 1620, 1180, 940, 1390, 1780,
        1210, 990, 1480, 1890, 1520, 1310, 1670, 1940, 1580, 1720,
        round(total_revenue + 1850, 2)
    ]

    return jsonify({
        "kpis": {
            "total_revenue": round(total_revenue + 18450.00, 2),
            "online_revenue": round(online_rev + 12950.00, 2),
            "store_revenue": round(store_rev + 5500.00, 2),
            "avg_ticket": avg_ticket,
            "net_margin": round((total_revenue + 18450.00) * 0.34, 2),
            "items_in_stock": items_in_stock,
            "out_of_stock_variants": out_of_stock_variants,
            "total_orders": len(orders),
            "status_counts": status_counts
        },
        "low_stock_alerts": low_stock_alerts,
        "stock_movements": stock_movements,
        "customers": customers,
        "daily_earnings": daily_earnings,
        "top_selling": top_selling,
        "top_rated": top_rated,
        "products": products,
        "orders": orders
    })


@app.route("/api/admin/stock/adjust", methods=["POST"])
@admin_required
def api_admin_adjust_stock():
    data = request.get_json() or {}
    variant_id = data.get("variant_id")
    delta = int(data.get("delta") or 0)
    reason = (data.get("reason") or "Reposição de Fornecedor").strip()

    if not variant_id or delta == 0:
        return jsonify({"error": "Selecione a variante e informe uma quantidade diferente de zero."}), 400

    db = get_db()
    row = db.execute("""
        SELECT pv.*, p.name AS product_name
        FROM product_variants pv
        JOIN products p ON p.id = pv.product_id
        WHERE pv.id = ?;
    """, (variant_id,)).fetchone()

    if not row:
        return jsonify({"error": "Variante não encontrada."}), 404

    new_stock = row["stock"] + delta
    if new_stock < 0:
        return jsonify({"error": f"Saldo insuficiente para redução. Atual: {row['stock']} un."}), 400

    now = datetime.now().strftime("%d/%m/%Y %H:%M")
    db.execute("UPDATE product_variants SET stock = ? WHERE id = ?;", (new_stock, variant_id))
    db.execute("""
        INSERT INTO stock_movements (
            product_id, product_name, color, size, movement_type, delta, operator_name, reference_code, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        row["product_id"], row["product_name"], row["color"], row["size"],
        reason, delta, session.get("user_name", "Admin"), f"AJ-{datetime.now().strftime('%H%M%S')}", now
    ))
    db.commit()
    return jsonify({"message": f"Estoque atualizado para {new_stock} un. ({row['product_name']} - {row['color']}/{row['size']})."})


@app.route("/api/admin/pdv/sale", methods=["POST"])
@admin_required
def api_admin_pdv_sale():
    data = request.get_json() or {}
    items = data.get("items") or []
    payment_method = data.get("payment_method") or "Cartão Presencial"
    customer_id = int(data.get("customer_id") or 2)

    if not items:
        return jsonify({"error": "Adicione ao menos um item na venda presencial."}), 400

    db = get_db()
    cur = db.cursor()
    subtotal = 0.0
    prepared = []

    for it in items:
        variant = cur.execute("""
            SELECT pv.*, p.name AS product_name, p.price, p.promo_price
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE pv.id = ?;
        """, (it.get("variant_id"),)).fetchone()

        qty = int(it.get("quantity") or 1)
        if not variant or variant["stock"] < qty:
            return jsonify({"error": f"Estoque insuficiente para {variant['product_name'] if variant else 'item'}."}), 409

        unit_price = variant["promo_price"] if variant["promo_price"] is not None else variant["price"]
        subtotal += unit_price * qty
        prepared.append((variant, qty, unit_price))

    order_code = f"PDV-2026-{datetime.now().strftime('%H%M%S')}"
    now = datetime.now().strftime("%d/%m/%Y %H:%M")

    cur.execute("""
        INSERT INTO orders (
            order_code, user_id, channel, shipping_address, shipping_method,
            shipping_cost, payment_method, coupon_code, discount_amount,
            total_amount, status, tracking_code, created_at
        ) VALUES (?, ?, 'Loja Física', 'Flagship MOVA Jardins - Balcão', 'Retirada Imediata', 0.0, ?, NULL, 0.0, ?, 'Entregue', 'Entregue no PDV', ?)
    """, (order_code, customer_id, payment_method, round(subtotal, 2), now))
    order_id = cur.lastrowid

    for variant, qty, unit_price in prepared:
        cur.execute("""
            INSERT INTO order_items (order_id, product_id, product_name, color, size, quantity, unit_price)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (order_id, variant["product_id"], variant["product_name"], variant["color"], variant["size"], qty, unit_price))

        cur.execute("UPDATE product_variants SET stock = stock - ? WHERE id = ?;", (qty, variant["id"]))
        cur.execute("""
            INSERT INTO stock_movements (
                product_id, product_name, color, size, movement_type, delta, operator_name, reference_code, created_at
            ) VALUES (?, ?, ?, ?, 'Venda Loja Física (PDV)', ?, ?, ?, ?)
        """, (
            variant["product_id"], variant["product_name"], variant["color"], variant["size"],
            -qty, session.get("user_name", "Operador PDV"), order_code, now
        ))

    db.commit()
    return jsonify({"message": f"Venda presencial {order_code} registrada com baixa atômica!", "order_code": order_code}), 201


@app.route("/api/admin/products", methods=["POST"])
@admin_required
def api_admin_create_product():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    category = data.get("category") or "Tops & Camisetas"
    gender = data.get("gender") or "Feminino"
    price = float(data.get("price") or 0)
    promo_price = float(data["promo_price"]) if data.get("promo_price") else None
    stock_per_variant = max(0, int(data.get("stock") or 5))
    image_main = (data.get("image_main") or "").strip() or "https://images.unsplash.com/photo-1518310383802-640c2de311b2?auto=format&fit=crop&w=900&q=85"

    if not name or price <= 0:
        return jsonify({"error": "Informe nome e preço válido para o produto."}), 400

    db = get_db()
    cur = db.cursor()
    now = datetime.now().strftime("%d/%m/%Y %H:%M")
    sku = f"MV-ADM-{datetime.now().strftime('%M%S')}"

    cur.execute("""
        INSERT INTO products (
            sku_prefix, name, description, fabric_info, fit_info, category, gender,
            price, promo_price, is_new, is_best_seller, rating, image_main, image_alt, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, 5.0, ?, ?, ?);
    """, (
        sku, name,
        data.get("description") or "Peça técnica MOVA desenvolvida para máximo conforto e performance.",
        "84% Poliamida Biodegradável, 16% Elastano",
        "Modelagem Anatômica • Toque Suave",
        category, gender, price, promo_price, image_main, image_main, now
    ))
    prod_id = cur.lastrowid

    for color in ["Sálvia", "Areia", "Preto Suave"]:
        for sz in ["PP", "P", "M", "G", "GG"]:
            cur.execute(
                "INSERT INTO product_variants (product_id, color, size, stock) VALUES (?, ?, ?, ?);",
                (prod_id, color, sz, stock_per_variant)
            )
    db.commit()
    return jsonify({"message": "Produto cadastrado com sucesso!"}), 201


@app.route("/api/admin/products/<int:product_id>", methods=["PUT"])
@admin_required
def api_admin_update_product(product_id):
    data = request.get_json() or {}
    db = get_db()
    prod = db.execute("SELECT * FROM products WHERE id = ?;", (product_id,)).fetchone()
    if not prod:
        return jsonify({"error": "Produto não encontrado."}), 404

    name = (data.get("name") or prod["name"]).strip()
    category = data.get("category") or prod["category"]
    gender = data.get("gender") or prod["gender"]
    price = float(data.get("price") or prod["price"])
    promo_price = float(data["promo_price"]) if data.get("promo_price") not in (None, "", 0) else None
    new_stock = data.get("stock")

    db.execute("""
        UPDATE products
        SET name = ?, category = ?, gender = ?, price = ?, promo_price = ?
        WHERE id = ?;
    """, (name, category, gender, price, promo_price, product_id))

    if new_stock is not None:
        db.execute(
            "UPDATE product_variants SET stock = ? WHERE product_id = ?;",
            (max(0, int(new_stock)), product_id)
        )
    db.commit()
    return jsonify({"message": "Produto atualizado com sucesso!"})


@app.route("/api/admin/products/<int:product_id>", methods=["DELETE"])
@admin_required
def api_admin_delete_product(product_id):
    db = get_db()
    db.execute("DELETE FROM products WHERE id = ?;", (product_id,))
    db.commit()
    return jsonify({"message": "Produto excluído do catálogo."})


@app.route("/api/admin/orders/<int:order_id>/status", methods=["PUT"])
@admin_required
def api_admin_update_order_status(order_id):
    data = request.get_json() or {}
    status = data.get("status")
    if not status:
        return jsonify({"error": "Status inválido."}), 400
    db = get_db()
    db.execute("UPDATE orders SET status = ? WHERE id = ?;", (status, order_id))
    db.commit()
    return jsonify({"message": f"Status do pedido atualizado para {status}."})


# ------------------------------------------------------------------------------
# 9. FRONT-END COMPLETO (HTML5 SEMÂNTICO + CSS3 + JAVASCRIPT PURO)
# ------------------------------------------------------------------------------
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>MOVA — MOVE YOURSELF | Moda Fitness & Wellness</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700&family=Syne:wght@600;700&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg-offwhite: #F7F6F2;
      --bg-sand: #EAE5DC;
      --sage: #7B8F7C;
      --sage-dark: #5B6F5C;
      --graphite: #2C2E2D;
      --ink: #161717;
      --muted: #6E7270;
      --border: #DDD7CC;
      --sidebar-dark: #161717;
      --white: #FFFFFF;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      background: var(--bg-offwhite);
      color: var(--graphite);
      font-family: 'Plus Jakarta Sans', sans-serif;
      -webkit-font-smoothing: antialiased;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
    }
    a, button { font-family: inherit; cursor: pointer; }
    img { display: block; max-width: 100%; }
    button:focus-visible, input:focus-visible, select:focus-visible, a:focus-visible {
      outline: 2px solid var(--sage-dark);
      outline-offset: 2px;
    }
    .container { max-width: 1380px; margin: 0 auto; padding: 0 24px; }
    .eyebrow {
      font-size: 10px;
      letter-spacing: 0.22em;
      text-transform: uppercase;
      font-weight: 700;
      color: var(--sage-dark);
    }
    .display-title {
      font-family: 'Syne', sans-serif;
      transition: all 0.22s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .btn-primary:hover {
      background: var(--sage-dark);
      border-color: var(--sage-dark);
      transform: translateY(-2px);
      box-shadow: 0 8px 20px rgba(22, 23, 23, 0.14);
    }
    .btn-primary:active { transform: translateY(0); }
    .btn-primary:disabled { opacity: 0.45; cursor: not-allowed; transform: none; box-shadow: none; }
    .btn-outline {
      background: transparent;
      color: var(--ink);
      border: 1px solid var(--ink);
      padding: 12px 22px;
      font-size: 11px;
      font-weight: 600;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      transition: all 0.22s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .btn-outline:hover {
      background: var(--ink);
      color: var(--bg-offwhite);
      transform: translateY(-2px);
      box-shadow: 0 6px 16px rgba(22, 23, 23, 0.10);
    }
    .btn-outline:active { transform: translateY(0); }
    .announcement-bar {
      background: var(--ink);
      color: var(--bg-offwhite);
      text-align: center;
      font-size: 10.5px;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      padding: 9px 16px;
    }
    header.site-header {
      position: sticky;
      top: 0;
      z-index: 40;
      background: rgba(247, 246, 242, 0.96);
      backdrop-filter: blur(8px);
      border-bottom: 1px solid var(--border);
    }
    .header-inner {
      display: flex;
      align-items: center;
      justify-content: space-between;
      height: 78px;
      gap: 16px;
    }
    .brand-logo {
      display: flex;
      align-items: center;
      gap: 12px;
      text-decoration: none;
      color: var(--ink);
    }
    .brand-wordmark {
      font-family: 'Syne', sans-serif;
      font-weight: 700;
      font-size: 20px;
      letter-spacing: 0.26em;
      display: block;
      line-height: 1;
    }
    .brand-slogan {
      font-size: 8px;
      letter-spacing: 0.28em;
      text-transform: uppercase;
      color: var(--muted);
      margin-top: 4px;
      display: block;
    }
    .main-nav { display: flex; align-items: center; gap: 24px; }
    .main-nav button {
      background: none;
      border: none;
      font-size: 11px;
      font-weight: 600;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      color: var(--graphite);
      padding: 6px 0;
      position: relative;
      transition: color 0.2s ease;
    }
    .main-nav button::after {
      content: "";
      position: absolute;
      left: 0;
      bottom: 0;
      width: 0;
      height: 1.5px;
      background: var(--sage-dark);
      transition: width 0.25s ease;
    }
    .main-nav button:hover { color: var(--ink); }
    .main-nav button:hover::after { width: 100%; }
    .header-actions { display: flex; align-items: center; gap: 12px; }
    .search-box-inline {
      display: flex;
      align-items: center;
      gap: 8px;
      border: 1px solid var(--border);
      background: var(--white);
      border-radius: 999px;
      padding: 7px 14px;
      box-shadow: 0 2px 8px rgba(22, 23, 23, 0.03);
      transition: all 0.22s ease;
    }
    .search-box-inline:focus-within {
      border-color: var(--ink);
      box-shadow: 0 4px 14px rgba(22, 23, 23, 0.08);
    }
    .search-box-inline input {
      border: none;
      outline: none;
      font-size: 12px;
      width: 175px;
      background: transparent;
      color: var(--ink);
    }
    .icon-btn {
      background: var(--white);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 7px 13px;
      color: var(--ink);
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 11px;
      font-weight: 600;
      transition: all 0.2s ease;
    }
    .icon-btn:hover {
      border-color: var(--ink);
      background: var(--bg-sand);
      transform: translateY(-1px);
    }
    .badge-pill {
      background: var(--sage);
      color: var(--white);
      font-size: 10px;
      padding: 2px 7px;
      border-radius: 999px;
      font-weight: 700;
    }
    .hero-grid {
      display: grid;
      grid-template-columns: 5fr 7fr;
      border-bottom: 1px solid var(--border);
      min-height: 540px;
    }
    .hero-copy {
      padding: 64px 48px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }
    .hero-media { background: var(--bg-sand); position: relative; overflow: hidden; }
    .hero-media img { width: 100%; height: 100%; object-fit: cover; }
    .products-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(265px, 1fr));
      gap: 28px 22px;
    }
    .product-card { display: flex; flex-direction: column; }
    .product-thumb {
      position: relative;
      aspect-ratio: 3/4;
      background: var(--bg-sand);
      overflow: hidden;
      margin-bottom: 12px;
    }
    .product-thumb img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      transition: transform 0.6s ease;
      cursor: pointer;
    }
    .product-card:hover .product-thumb img { transform: scale(1.04); }
    .card-badges {
      position: absolute;
      top: 10px;
      left: 10px;
      display: flex;
      flex-direction: column;
      gap: 5px;
    }
    .tag-badge {
      font-size: 9px;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      font-weight: 700;
      padding: 4px 8px;
    }
    .tag-new { background: var(--bg-offwhite); color: var(--ink); }
    .tag-promo { background: var(--ink); color: var(--bg-offwhite); }
    .tag-best { background: var(--sage); color: var(--white); }
    .fav-btn {
      position: absolute;
      top: 10px;
      right: 10px;
      width: 34px;
      height: 34px;
      border-radius: 999px;
      background: rgba(247, 246, 242, 0.94);
      border: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: center;
      color: var(--ink);
      transition: all 0.2s ease;
    }
    .fav-btn:hover {
      transform: scale(1.08);
      border-color: var(--ink);
      background: var(--white);
    }
    .fav-btn.active {
      background: var(--ink);
      color: #E11D48;
      border-color: var(--ink);
    }
    .catalog-layout {
      display: grid;
      grid-template-columns: 260px 1fr;
      gap: 36px;
      padding: 40px 0 64px;
    }
    .filter-sidebar {
      border-right: 1px solid var(--border);
      padding-right: 24px;
      display: flex;
      flex-direction: column;
      gap: 24px;
    }
    .filter-group h4 {
      font-size: 10px;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      color: var(--muted);
      margin-bottom: 10px;
    }
    .chip-row { display: flex; flex-wrap: wrap; gap: 6px; }
    .chip {
      border: 1px solid var(--border);
      background: var(--white);
      padding: 6px 12px;
      font-size: 11px;
      color: var(--graphite);
      transition: all 0.18s ease;
    }
    .chip:hover:not(:disabled) {
      border-color: var(--ink);
      background: var(--bg-sand);
      transform: translateY(-1px);
    }
    .chip.active {
      background: var(--ink);
      color: var(--bg-offwhite);
      border-color: var(--ink);
      font-weight: 600;
    }
    .pagination-bar {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      margin-top: 40px;
      padding-top: 24px;
      border-top: 1px solid var(--border);
    }
    .admin-shell {
      display: grid;
      grid-template-columns: 265px 1fr;
      min-height: calc(100vh - 114px);
    }
    .admin-sidebar {
      background: #141619;
      color: #D6D5D0;
      padding: 24px 16px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }
    .admin-nav-group {
      font-size: 9.5px;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      color: #6E747E;
      font-weight: 700;
      padding: 14px 12px 6px;
    }
    .admin-nav-btn {
      width: 100%;
      text-align: left;
      background: transparent;
      border: none;
      color: #B4B9C2;
      padding: 10px 12px;
      font-size: 12px;
      font-weight: 500;
      display: flex;
      align-items: center;
      justify-content: space-between;
      border-radius: 8px;
      margin-bottom: 3px;
      transition: all 0.18s ease;
    }
    .admin-nav-btn:hover {
      background: rgba(255, 255, 255, 0.06);
      color: var(--white);
      transform: translateX(3px);
    }
    .admin-nav-btn.active {
      background: rgba(123, 143, 124, 0.22);
      color: #A7C4A8;
      font-weight: 600;
    }
    .admin-main { background: #F5F7FA; padding: 28px 32px; }
    .kpi-grid-5 {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(195px, 1fr));
      gap: 16px;
      margin-bottom: 18px;
    }
    .kpi-card {
      background: var(--white);
      border: 1px solid #E5E9F0;
      padding: 18px 20px;
      border-radius: 12px;
      box-shadow: 0 2px 10px rgba(16, 24, 40, 0.03);
      transition: transform 0.2s ease, box-shadow 0.2s ease;
    }
    .kpi-card:hover {
      transform: translateY(-2px);
      box-shadow: 0 8px 20px rgba(16, 24, 40, 0.07);
    }
    .kpi-card.tint-green { background: linear-gradient(135deg, #ECFDF3 0%, #FFFFFF 85%); border-color: #D1FADF; }
    .kpi-card.tint-blue { background: linear-gradient(135deg, #EFF8FF 0%, #FFFFFF 85%); border-color: #D1E9FF; }
    .kpi-card.tint-amber { background: linear-gradient(135deg, #FFFAEB 0%, #FFFFFF 85%); border-color: #FEF0C7; }
    .kpi-card.tint-rose { background: linear-gradient(135deg, #FEF3F2 0%, #FFFFFF 85%); border-color: #FEE4E2; }
    .kpi-card.tint-sage { background: linear-gradient(135deg, #F2F6F2 0%, #FFFFFF 85%); border-color: #DCE6DC; }
    .kpi-top-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 10px;
    }
    .kpi-icon-box {
      width: 34px;
      height: 34px;
      border-radius: 8px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      background: rgba(22, 23, 23, 0.06);
      font-size: 15px;
    }
    .kpi-growth {
      font-size: 11px;
      font-weight: 700;
      color: #16A34A;
      background: rgba(22, 163, 74, 0.1);
      padding: 2px 7px;
      border-radius: 999px;
    }
    .kpi-label {
      font-size: 11.5px;
      color: var(--muted);
      font-weight: 500;
    }
    .kpi-value {
      font-family: 'Syne', sans-serif;
      font-size: 22px;
      font-weight: 700;
      color: var(--ink);
      margin: 2px 0;
    }
    .admin-panel-box {
      background: var(--white);
      border: 1px solid #E5E9F0;
      border-radius: 12px;
      padding: 22px;
      margin-bottom: 22px;
      box-shadow: 0 2px 10px rgba(16, 24, 40, 0.03);
    }
    .chart-bars-stacked {
      display: flex;
      align-items: flex-end;
      gap: 7px;
      height: 190px;
      padding: 18px 8px 0;
      border-bottom: 1px solid #E5E9F0;
    }
    .chart-col {
      flex: 1;
      display: flex;
      flex-direction: column;
      align-items: center;
      height: 100%;
      justify-content: flex-end;
    }
    .bar-stack-wrap {
      width: 100%;
      max-width: 12px;
      display: flex;
      flex-direction: column;
      border-radius: 999px 999px 0 0;
      overflow: hidden;
      transition: transform 0.2s ease;
    }
    .chart-col:hover .bar-stack-wrap { transform: scaleY(1.04); }
    .bar-top-seg { background: #1E3A8A; width: 100%; }
    .bar-bot-seg { background: #4F86F7; width: 100%; }
    .bar-day-lbl { font-size: 9px; color: var(--muted); margin-top: 6px; }
    .donut-ring {
      width: 148px;
      height: 148px;
      border-radius: 50%;
      display: flex;
      align-items: center;
      justify-content: center;
      position: relative;
      margin: 0 auto;
    }
    .donut-hole {
      width: 92px;
      height: 92px;
      border-radius: 50%;
      background: var(--white);
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
    }
    table.data-table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    table.data-table th {
      text-align: left;
      padding: 11px 12px;
      border-bottom: 1px solid var(--border);
      font-size: 10px;
      text-transform: uppercase;
      letter-spacing: 0.14em;
      color: var(--muted);
    }
    table.data-table td {
      padding: 12px;
      border-bottom: 1px solid #EFECE6;
      vertical-align: middle;
    }
    .status-badge {
      display: inline-block;
      padding: 3px 9px;
      font-size: 10px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.1em;
      border-radius: 4px;
    }
    .status-badge.ok { background: #E3EDE4; color: #2D5A31; }
    .status-badge.warn { background: #FEF3C7; color: #92400E; }
    .form-field { margin-bottom: 14px; }
    .form-field label {
      display: block;
      font-size: 11px;
      font-weight: 600;
      color: var(--graphite);
      margin-bottom: 5px;
    }
    .form-field input, .form-field select, .form-field textarea {
      width: 100%;
      padding: 10px 12px;
      border: 1px solid var(--border);
      background: var(--white);
      font-size: 13px;
      color: var(--ink);
    }
    .modal-backdrop {
      position: fixed;
      inset: 0;
      background: rgba(22, 23, 23, 0.52);
      z-index: 60;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }
    .modal-card {
      background: var(--bg-offwhite);
      border: 1px solid var(--border);
      width: 100%;
      max-width: 480px;
      padding: 28px;
    }
    #toast-banner {
      position: fixed;
      bottom: 22px;
      right: 22px;
      z-index: 80;
      background: var(--ink);
      color: var(--bg-offwhite);
      padding: 13px 20px;
      font-size: 12.5px;
      border-left: 4px solid var(--sage);
      box-shadow: 0 10px 25px rgba(0,0,0,0.18);
      display: none;
    }
    footer.site-footer {
      margin-top: auto;
      background: var(--bg-sand);
      border-top: 1px solid var(--border);
      padding: 48px 0 28px;
    }
    @media (max-width: 960px) {
      .hero-grid, .catalog-layout, .admin-shell { grid-template-columns: 1fr; }
      .main-nav { display: none; }
      .filter-sidebar { border-right: none; border-bottom: 1px solid var(--border); padding-bottom: 24px; }
    }
  </style>
</head>
<body>

  <div class="announcement-bar">
    Frete Cortesia acima de R$ 450 &nbsp;•&nbsp; 5% OFF no PIX &nbsp;•&nbsp; Boleto Bancário ou até 6x sem juros
  </div>

  <header class="site-header">
    <div class="container header-inner">
      <a href="#home" onclick="navigate('home'); return false;" class="brand-logo">
        <svg width="34" height="34" viewBox="0 0 40 40" fill="none" aria-hidden="true">
          <rect x="1" y="1" width="38" height="38" stroke="#161717" stroke-width="1.3"/>
          <path d="M9 29V12L20 22L31 12V29" stroke="#161717" stroke-width="1.9"/>
          <circle cx="20" cy="12" r="2.3" fill="#7B8F7C"/>
        </svg>
        <div>
          <span class="brand-wordmark">MOVA</span>
          <span class="brand-slogan">Move Yourself</span>
        </div>
      </a>

      <nav class="main-nav" aria-label="Navegação Principal">
        <button onclick="navigate('home')">Início</button>
        <button onclick="navigate('catalog', { gender: 'Todos', onlyNew: false, onlyPromo: false })">Catálogo</button>
        <button onclick="navigate('catalog', { gender: 'Feminino' })">Feminino</button>
        <button onclick="navigate('catalog', { gender: 'Masculino' })">Masculino</button>
        <button onclick="navigate('catalog', { onlyNew: true })">Lançamentos</button>
        <button onclick="navigate('catalog', { onlyPromo: true })">Promoções</button>
      </nav>

      <div class="header-actions">
        <div class="search-box-inline" role="search">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#6E7270" stroke-width="2" aria-hidden="true">
            <circle cx="11" cy="11" r="7.5"></circle>
            <path d="M20 20l-4-4" stroke-linecap="round"></path>
          </svg>
          <input id="global-search-input" type="search" placeholder="Buscar leggings, tops, cores..." onkeydown="if(event.key==='Enter') triggerHeaderSearch()" />
          <button onclick="triggerHeaderSearch()" style="background:var(--ink);color:var(--white);border:none;border-radius:999px;padding:4px 10px;font-size:10px;font-weight:600;letter-spacing:0.08em;" title="Pesquisar">IR</button>
        </div>
        <button onclick="navigate('customer'); APP_STATE.customerTab='favorites'; renderCurrentRoute();" class="icon-btn" title="Meus Favoritos" aria-label="Favoritos">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="#E11D48" stroke="#E11D48" stroke-width="1.8" aria-hidden="true">
            <path d="M12 20.5s-7.5-4.8-7.5-10.2A4.3 4.3 0 018.8 6c1.5 0 2.6.8 3.2 1.8.6-1 1.7-1.8 3.2-1.8a4.3 4.3 0 014.3 4.3c0 5.4-7.5 10.2-7.5 10.2z"/>
          </svg>
          <span id="nav-fav-count">0</span>
        </button>
        <button onclick="navigate('cart')" class="icon-btn" title="Carrinho de Compras">Sacola <span id="nav-cart-count" class="badge-pill">0</span></button>
        <div id="nav-auth-slot"></div>
      </div>
    </div>
  </header>

  <main id="app-content"></main>

  <footer class="site-footer">
    <div class="container" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:32px;padding-bottom:32px;border-bottom:1px solid var(--border);">
      <div>
        <strong style="font-family:'Syne',sans-serif;letter-spacing:0.24em;font-size:18px;color:var(--ink);">MOVA</strong>
        <p style="font-size:12px;color:var(--muted);margin-top:10px;line-height:1.6;">
          Arquitetura têxtil de alta performance para movimento consciente. Projeto Full Stack acadêmico (ADS) com Python, Flask, SQLite e JavaScript puro.
        </p>
      </div>
      <div>
        <h4 style="font-size:11px;letter-spacing:0.18em;text-transform:uppercase;margin-bottom:10px;">Acesso Rápido</h4>
        <div style="display:flex;flex-direction:column;gap:8px;font-size:12px;">
          <a href="#catalog" onclick="navigate('catalog');return false;" style="color:var(--graphite);text-decoration:none;">Catálogo Completo Paginado</a>
          <a href="#customer" onclick="navigate('customer');return false;" style="color:var(--graphite);text-decoration:none;">Área do Cliente & Pedidos</a>
          <a href="#admin" onclick="navigate('admin');return false;" style="color:var(--graphite);text-decoration:none;">Painel Administrativo (CRUD)</a>
        </div>
      </div>
      <div>
        <h4 style="font-size:11px;letter-spacing:0.18em;text-transform:uppercase;margin-bottom:10px;">Newsletter MOVA Journal</h4>
        <form onsubmit="event.preventDefault(); showToast('Inscrito! Use o cupom MOVA10 no carrinho.'); this.reset();" style="display:flex;border:1px solid var(--ink);background:var(--white);">
          <input type="email" required placeholder="seu@email.com" style="border:none;padding:10px;font-size:12px;flex:1;outline:none;" />
          <button type="submit" class="btn-primary" style="padding:10px 16px;">Assinar</button>
        </form>
      </div>
    </div>
    <div class="container" style="padding-top:20px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:12px;font-size:11px;color:var(--muted);">
      <span>© 2026 MOVA Wellness & Performance LTDA • Todos os direitos reservados.</span>
      <span>Pagamentos: PIX (5% OFF) • Boleto Bancário • Cartão 6x sem juros</span>
    </div>
  </footer>

  <div id="auth-modal" class="modal-backdrop" style="display:none;" onclick="if(event.target===this) closeAuthModal()">
    <div class="modal-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:18px;">
        <div>
          <span class="eyebrow">Acesso ao Sistema</span>
          <h2 id="auth-modal-title" class="display-title" style="font-size:22px;margin-top:4px;">Entrar na MOVA</h2>
        </div>
        <button onclick="closeAuthModal()" style="background:none;border:none;font-size:22px;">&times;</button>
      </div>
      <div style="display:flex;gap:8px;margin-bottom:18px;">
        <button id="tab-login-btn" onclick="switchAuthMode('login')" class="chip active" style="flex:1;">Login</button>
        <button id="tab-register-btn" onclick="switchAuthMode('register')" class="chip" style="flex:1;">Criar Conta</button>
      </div>
      <form id="auth-form" onsubmit="submitAuthForm(event)">
        <div id="register-only-fields" style="display:none;">
          <div class="form-field"><label>Nome Completo</label><input name="name" type="text" placeholder="Ex: Marina Costa" /></div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            <div class="form-field"><label>CPF</label><input name="cpf" type="text" placeholder="000.000.000-00" /></div>
            <div class="form-field"><label>Telefone</label><input name="phone" type="text" placeholder="(11) 99999-0000" /></div>
          </div>
        </div>
        <div class="form-field"><label>E-mail</label><input name="email" type="email" required placeholder="seu@email.com" /></div>
        <div class="form-field"><label>Senha</label><input name="password" type="password" required placeholder="••••••" /></div>
        <button type="submit" class="btn-primary" style="width:100%;margin-top:6px;">Continuar</button>
      </form>
      <div style="margin-top:18px;padding-top:14px;border-top:1px solid var(--border);font-size:11px;color:var(--muted);">
        <p style="margin-bottom:8px;font-weight:600;color:var(--ink);">Acesso Rápido para Apresentação (1 Clique):</p>
        <div style="display:flex;gap:8px;">
          <button type="button" onclick="quickDemoLogin('cliente')" class="chip" style="flex:1;">Demo Cliente (Sofia)</button>
          <button type="button" onclick="quickDemoLogin('admin')" class="chip" style="flex:1;">Demo Admin (Painel)</button>
        </div>
      </div>
    </div>
  </div>

  <div id="size-modal" class="modal-backdrop" style="display:none;" onclick="if(event.target===this) this.style.display='none'">
    <div class="modal-card" style="max-width:540px;">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
        <h3 class="display-title" style="font-size:20px;">Guia de Medidas MOVA (cm)</h3>
        <button onclick="document.getElementById('size-modal').style.display='none'" style="background:none;border:none;font-size:22px;">&times;</button>
      </div>
      <table class="data-table">
        <thead><tr><th>Tamanho</th><th>Busto / Tórax</th><th>Cintura</th><th>Quadril</th></tr></thead>
        <tbody>
          <tr><td><strong>PP</strong></td><td>78 – 82</td><td>60 – 64</td><td>86 – 90</td></tr>
          <tr><td><strong>P</strong></td><td>83 – 88</td><td>65 – 70</td><td>91 – 96</td></tr>
          <tr><td><strong>M</strong></td><td>89 – 94</td><td>71 – 76</td><td>97 – 102</td></tr>
          <tr><td><strong>G</strong></td><td>95 – 101</td><td>77 – 83</td><td>103 – 109</td></tr>
          <tr><td><strong>GG</strong></td><td>102 – 108</td><td>84 – 90</td><td>110 – 116</td></tr>
        </tbody>
      </table>
    </div>
  </div>

  <div id="toast-banner" role="status" aria-live="polite"></div>

  <script>
    const APP_STATE = {
      route: 'home',
      user: null,
      favorites: [],
      cart: JSON.parse(localStorage.getItem('mova_cart_v1') || '[]'),
      couponCode: '',
      shippingMethod: 'Transportadora Expressa',
      cep: '01424-001',
      catalogFilters: {
        page: 1, per_page: 6, gender: 'Todos', category: 'Todos',
        color: 'Todas', size: 'Todos', max_price: 1000,
        search: '', sort: 'featured', onlyNew: false, onlyPromo: false
      },
      selectedProductId: 1,
      pdpColor: '', pdpSize: '', pdpQty: 1, pdpActiveImg: 0,
      checkoutStep: 1,
      selectedAddressText: 'Alameda Lorena, 1420 - Apto 82, São Paulo - SP (CEP 01424-001)',
      selectedPayment: 'Cartão de Crédito (6x sem juros)',
      lastOrderResult: null,
      customerTab: 'orders',
      adminSection: 'dashboard',
      editingProduct: null,
      pdvCart: [],
      isSubmitting: false
    };

    function formatBRL(val) {
      return Number(val || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
    }

    function showToast(msg) {
      const el = document.getElementById('toast-banner');
      el.textContent = msg;
      el.style.display = 'block';
      clearTimeout(window._t);
      window._t = setTimeout(() => { el.style.display = 'none'; }, 3400);
    }

    function saveCartStorage() {
      localStorage.setItem('mova_cart_v1', JSON.stringify(APP_STATE.cart));
      const count = APP_STATE.cart.reduce((sum, it) => sum + it.quantity, 0);
      document.getElementById('nav-cart-count').textContent = count;
    }

    function fallbackSvg(title) {
      const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="600" height="800" viewBox="0 0 600 800"><rect width="600" height="800" fill="#EAE5DC"/><text x="300" y="390" font-family="sans-serif" font-size="22" font-weight="700" letter-spacing="6" fill="#161717" text-anchor="middle">MOVA</text><text x="300" y="425" font-family="sans-serif" font-size="11" letter-spacing="3" fill="#6E7270" text-anchor="middle">${(title || 'FITNESS').toUpperCase()}</text></svg>`;
      return 'data:image/svg+xml;charset=UTF-8,' + encodeURIComponent(svg);
    }

    async function syncSession() {
      const res = await fetch('/api/session');
      const data = await res.json();
      APP_STATE.user = data.user;
      APP_STATE.favorites = data.favorites || [];
      updateHeaderAuthUI();
    }

    function updateHeaderAuthUI() {
      document.getElementById('nav-fav-count').textContent = APP_STATE.favorites.length;
      saveCartStorage();
      const slot = document.getElementById('nav-auth-slot');
      if (!APP_STATE.user) {
        slot.innerHTML = `<button onclick="openAuthModal('login')" class="btn-primary" style="padding:9px 16px;">Entrar</button>`;
      } else if (APP_STATE.user.role === 'admin') {
        slot.innerHTML = `<div style="display:flex;align-items:center;gap:8px;"><button onclick="navigate('admin')" class="btn-primary" style="padding:9px 14px;background:var(--sage-dark);border-color:var(--sage-dark);">Painel Admin</button><button onclick="logoutUser()" class="icon-btn">Sair</button></div>`;
      } else {
        slot.innerHTML = `<div style="display:flex;align-items:center;gap:8px;"><button onclick="navigate('customer')" class="btn-outline" style="padding:8px 14px;">Olá, ${APP_STATE.user.name.split(' ')[0]}</button><button onclick="logoutUser()" class="icon-btn">Sair</button></div>`;
      }
    }

    let currentAuthMode = 'login';
    function openAuthModal(mode = 'login') { switchAuthMode(mode); document.getElementById('auth-modal').style.display = 'flex'; }
    function closeAuthModal() { document.getElementById('auth-modal').style.display = 'none'; }
    function switchAuthMode(mode) {
      currentAuthMode = mode;
      document.getElementById('register-only-fields').style.display = mode === 'register' ? 'block' : 'none';
      document.getElementById('auth-modal-title').textContent = mode === 'register' ? 'Criar Conta Cliente' : 'Entrar na MOVA';
      document.getElementById('tab-login-btn').classList.toggle('active', mode === 'login');
      document.getElementById('tab-register-btn').classList.toggle('active', mode === 'register');
    }

    async function submitAuthForm(e) {
      e.preventDefault();
      const payload = Object.fromEntries(new FormData(e.target).entries());
      const endpoint = currentAuthMode === 'register' ? '/api/auth/register' : '/api/auth/login';
      const res = await fetch(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      const data = await res.json();
      if (!res.ok) { showToast(data.error || 'Falha na autenticação.'); return; }
      closeAuthModal();
      showToast(data.message);
      await syncSession();
      navigate(data.user.role === 'admin' ? 'admin' : APP_STATE.route);
    }

    async function quickDemoLogin(role) {
      const creds = role === 'admin' ? { email: 'admin@movawellness.com.br', password: 'admin123' } : { email: 'sofia@movawellness.com.br', password: 'cliente123' };
      const res = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(creds) });
      const data = await res.json();
      closeAuthModal();
      showToast(data.message);
      await syncSession();
      navigate(role === 'admin' ? 'admin' : 'customer');
    }

    async function logoutUser() {
      await fetch('/api/auth/logout', { method: 'POST' });
      APP_STATE.user = null;
      APP_STATE.favorites = [];
      updateHeaderAuthUI();
      showToast('Sessão encerrada.');
      navigate('home');
    }

    async function toggleFavorite(productId) {
      if (!APP_STATE.user) { openAuthModal('login'); showToast('Entre na sua conta para salvar favoritos.'); return; }
      const res = await fetch('/api/customer/favorites/toggle', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ product_id: productId }) });
      const data = await res.json();
      APP_STATE.favorites = data.favorites || [];
      updateHeaderAuthUI();
      showToast(data.added ? 'Adicionado aos favoritos.' : 'Removido dos favoritos.');
      renderCurrentRoute();
    }

    function navigate(route, params = {}) {
      APP_STATE.route = route;
      if (route === 'catalog') {
        APP_STATE.catalogFilters = {
          ...APP_STATE.catalogFilters, page: 1,
          gender: params.gender !== undefined ? params.gender : APP_STATE.catalogFilters.gender,
          category: params.category !== undefined ? params.category : APP_STATE.catalogFilters.category,
          onlyNew: params.onlyNew !== undefined ? params.onlyNew : false,
          onlyPromo: params.onlyPromo !== undefined ? params.onlyPromo : false
        };
      }
      if (route === 'product' && params.id) {
        APP_STATE.selectedProductId = params.id;
        APP_STATE.pdpColor = ''; APP_STATE.pdpSize = ''; APP_STATE.pdpQty = 1; APP_STATE.pdpActiveImg = 0;
      }
      window.scrollTo({ top: 0, behavior: 'smooth' });
      renderCurrentRoute();
    }

    function triggerHeaderSearch() {
      APP_STATE.catalogFilters.search = document.getElementById('global-search-input').value.trim();
      APP_STATE.catalogFilters.page = 1;
      navigate('catalog');
    }

    async function renderCurrentRoute() {
      const container = document.getElementById('app-content');
      if (APP_STATE.route === 'home') container.innerHTML = await viewHome();
      else if (APP_STATE.route === 'catalog') container.innerHTML = await viewCatalog();
      else if (APP_STATE.route === 'product') container.innerHTML = await viewProductDetail();
      else if (APP_STATE.route === 'cart') container.innerHTML = await viewCart();
      else if (APP_STATE.route === 'checkout') container.innerHTML = await viewCheckout();
      else if (APP_STATE.route === 'customer') container.innerHTML = await viewCustomerArea();
      else if (APP_STATE.route === 'admin') container.innerHTML = await viewAdminPanel();
    }

    function renderProductCardHTML(p) {
      const isFav = APP_STATE.favorites.includes(p.id);
      const hasPromo = p.promo_price !== null && p.promo_price < p.price;
      const finalPrice = hasPromo ? p.promo_price : p.price;
      return `
        <article class="product-card">
          <div class="product-thumb">
            <img src="${p.image_main}" alt="${p.name}" onclick="navigate('product', { id: ${p.id} })" onerror="this.src=fallbackSvg('${p.category}')" />
            <div class="card-badges">
            <button onclick="toggleFavorite(${p.id})" class="fav-btn ${isFav ? 'active' : ''}" title="Favoritar" aria-label="Favoritar produto">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="${isFav ? '#E11D48' : 'none'}" stroke="${isFav ? '#E11D48' : 'currentColor'}" stroke-width="1.8">
                <path d="M12 20.5s-7.5-4.8-7.5-10.2A4.3 4.3 0 018.8 6c1.5 0 2.6.8 3.2 1.8.6-1 1.7-1.8 3.2-1.8a4.3 4.3 0 014.3 4.3c0 5.4-7.5 10.2-7.5 10.2z"/>
              </svg>
            </button>
          </div>
          <span style="font-size:10px;letter-spacing:0.16em;text-transform:uppercase;color:var(--muted);">${p.gender} • ${p.category}</span>
          <h3 onclick="navigate('product', { id: ${p.id} })" style="font-size:14px;font-weight:600;color:var(--ink);margin:4px 0 6px;cursor:pointer;">${p.name}</h3>
          <div style="display:flex;align-items:baseline;gap:8px;">
            <strong style="font-size:14px;color:var(--ink);">${formatBRL(finalPrice)}</strong>
            ${hasPromo ? `<span style="font-size:12px;color:var(--muted);text-decoration:line-through;">${formatBRL(p.price)}</span>` : ''}
          </div>
          <p style="font-size:11px;color:var(--sage-dark);margin-top:3px;">${formatBRL(finalPrice * 0.95)} no PIX • ou 6x sem juros</p>
        </article>
      `;
    }

    // -------------------------------------------------------------------------
    // VIEW: PÁGINA INICIAL (HOME)
    // -------------------------------------------------------------------------
    async function viewHome() {
      const res = await fetch('/api/products?per_page=8');
      const data = await res.json();
      const items = data.items || [];
      const bestSellers = items.slice(0, 4);
      const promoItems = items.filter(p => p.promo_price !== null).slice(0, 4);

      return `
        <section class="hero-grid">
          <div class="hero-copy">
            <div>
              <span class="eyebrow">Coleção 2026 • Studio & Urban</span>
              <h1 class="display-title" style="font-size:clamp(34px,4vw,54px);margin:18px 0;">Movimento em estado puro.</h1>
              <p style="font-size:14px;line-height:1.7;color:var(--muted);max-width:430px;">
                Engenharia têxtil biodegradável e alfaiataria esportiva pensadas para o equilíbrio entre treino, wellness e rotina urbana.
              </p>
            </div>
            <div style="display:flex;gap:12px;flex-wrap:wrap;margin-top:32px;">
              <button onclick="navigate('catalog', { onlyNew: true })" class="btn-primary">Ver Lançamentos</button>
              <button onclick="navigate('catalog', { gender: 'Todos' })" class="btn-outline">Catálogo Completo</button>
            </div>
          </div>
          <div class="hero-media">
            <img src="https://images.unsplash.com/photo-1518310383802-640c2de311b2?auto=format&fit=crop&w=1400&q=85" alt="Campanha MOVA" />
          </div>
        </section>

        <section class="container" style="padding-top:64px;padding-bottom:48px;">
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:24px;">
            <div onclick="navigate('catalog', { gender: 'Feminino' })" style="position:relative;aspect-ratio:4/3;background:var(--bg-sand);overflow:hidden;cursor:pointer;">
              <img src="https://images.unsplash.com/photo-1544367567-0f2fcb009e0b?auto=format&fit=crop&w=900&q=85" style="width:100%;height:100%;object-fit:cover;" alt="Feminino" />
              <div style="position:absolute;bottom:20px;left:20px;background:rgba(247,246,242,0.94);padding:14px 20px;border:1px solid var(--border);">
                <span class="eyebrow">Universo</span>
                <h3 class="display-title" style="font-size:20px;margin-top:2px;">Coleção Feminina →</h3>
              </div>
            </div>
            <div onclick="navigate('catalog', { gender: 'Masculino' })" style="position:relative;aspect-ratio:4/3;background:var(--bg-sand);overflow:hidden;cursor:pointer;">
              <img src="https://images.unsplash.com/photo-1534438327276-14e5300c3a48?auto=format&fit=crop&w=900&q=85" style="width:100%;height:100%;object-fit:cover;" alt="Masculino" />
              <div style="position:absolute;bottom:20px;left:20px;background:rgba(247,246,242,0.94);padding:14px 20px;border:1px solid var(--border);">
                <span class="eyebrow">Universo</span>
                <h3 class="display-title" style="font-size:20px;margin-top:2px;">Coleção Masculina →</h3>
              </div>
            </div>
          </div>
        </section>

        <section class="container" style="padding-top:24px;padding-bottom:64px;">
          <div style="display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:28px;border-bottom:1px solid var(--border);padding-bottom:14px;">
            <div>
              <span class="eyebrow">Curadoria MOVA</span>
              <h2 class="display-title" style="font-size:26px;margin-top:4px;">Mais Vendidos</h2>
            </div>
            <button onclick="navigate('catalog')" class="btn-outline" style="padding:8px 16px;">Ver Todos</button>
          </div>
          <div class="products-grid">${bestSellers.map(renderProductCardHTML).join('')}</div>
        </section>

        <section style="background:var(--bg-sand);border-top:1px solid var(--border);border-bottom:1px solid var(--border);padding:64px 0;">
          <div class="container">
            <div style="display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:28px;">
              <div>
                <span class="eyebrow">Oportunidades</span>
                <h2 class="display-title" style="font-size:26px;margin-top:4px;">Seleção em Promoção</h2>
              </div>
              <button onclick="navigate('catalog', { onlyPromo: true })" class="btn-primary" style="padding:9px 18px;">Ver Ofertas</button>
            </div>
            <div class="products-grid">${promoItems.map(renderProductCardHTML).join('')}</div>
          </div>
        </section>
      `;
    }

    // -------------------------------------------------------------------------
    // VIEW: CATÁLOGO COM PAGINAÇÃO E FILTROS DINÂMICOS NO SERVIDOR
    // -------------------------------------------------------------------------
    function setCatalogFilter(key, val) {
      APP_STATE.catalogFilters[key] = val;
      if (key !== 'page') APP_STATE.catalogFilters.page = 1;
      renderCurrentRoute();
    }

    function resetCatalogFilters() {
      APP_STATE.catalogFilters = {
        page: 1, per_page: 6, gender: 'Todos', category: 'Todos',
        color: 'Todas', size: 'Todos', max_price: 1000,
        search: '', sort: 'featured', onlyNew: false, onlyPromo: false
      };
      document.getElementById('global-search-input').value = '';
      renderCurrentRoute();
    }

    async function viewCatalog() {
      const f = APP_STATE.catalogFilters;
      const qs = new URLSearchParams({
        page: f.page, per_page: f.per_page, gender: f.gender, category: f.category,
        color: f.color, size: f.size, max_price: f.max_price, search: f.search,
        sort: f.sort, only_new: f.onlyNew ? '1' : '0', only_promo: f.onlyPromo ? '1' : '0'
      });
      const res = await fetch(`/api/products?${qs.toString()}`);
      const data = await res.json();
      const { items, pagination } = data;

      return `
        <div class="container">
          <div style="padding:36px 0 24px;border-bottom:1px solid var(--border);display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:16px;">
            <div>
              <span class="eyebrow">Catálogo Paginado (${pagination.total_items} peças)</span>
              <h1 class="display-title" style="font-size:32px;margin-top:6px;">
                ${f.onlyNew ? 'Lançamentos 2026' : f.onlyPromo ? 'Promoções Especiais' : f.gender !== 'Todos' ? `Coleção ${f.gender}` : 'Todas as Peças'}
              </h1>
            </div>
            <div style="display:flex;align-items:center;gap:10px;">
              <label style="font-size:11px;color:var(--muted);">Ordenar:</label>
              <select onchange="setCatalogFilter('sort', this.value)" style="padding:9px 12px;border:1px solid var(--border);background:var(--white);font-size:12px;">
                <option value="featured" ${f.sort === 'featured' ? 'selected' : ''}>Mais Vendidos</option>
                <option value="newest" ${f.sort === 'newest' ? 'selected' : ''}>Novidades</option>
                <option value="price-asc" ${f.sort === 'price-asc' ? 'selected' : ''}>Menor Preço</option>
                <option value="price-desc" ${f.sort === 'price-desc' ? 'selected' : ''}>Maior Preço</option>
              </select>
            </div>
          </div>

          <div class="catalog-layout">
            <aside class="filter-sidebar">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <strong style="font-size:11px;letter-spacing:0.16em;text-transform:uppercase;">Filtros</strong>
                <button onclick="resetCatalogFilters()" style="background:none;border:none;font-size:11px;text-decoration:underline;color:var(--muted);">Limpar tudo</button>
              </div>

              <div class="filter-group">
                <h4>Gênero</h4>
                <div class="chip-row">
                  ${['Todos', 'Feminino', 'Masculino'].map(g => `<button onclick="setCatalogFilter('gender', '${g}')" class="chip ${f.gender === g ? 'active' : ''}">${g}</button>`).join('')}
                </div>
              </div>

              <div class="filter-group">
                <h4>Categoria</h4>
                <div class="chip-row">
                  ${['Todos', 'Tops & Camisetas', 'Calças & Leggings', 'Casacos & Outerwear', 'Conjuntos & Macacões'].map(c => `<button onclick="setCatalogFilter('category', '${c}')" class="chip ${f.category === c ? 'active' : ''}">${c}</button>`).join('')}
                </div>
              </div>

              <div class="filter-group">
                <h4>Tamanho com Estoque</h4>
                <div class="chip-row">
                  ${['Todos', 'PP', 'P', 'M', 'G', 'GG'].map(s => `<button onclick="setCatalogFilter('size', '${s}')" class="chip ${f.size === s ? 'active' : ''}">${s}</button>`).join('')}
                </div>
              </div>

              <div class="filter-group">
                <h4>Cor</h4>
                <div class="chip-row">
                  ${['Todas', 'Sálvia', 'Areia', 'Off-White', 'Grafite', 'Preto Suave'].map(col => `<button onclick="setCatalogFilter('color', '${col}')" class="chip ${f.color === col ? 'active' : ''}">${col}</button>`).join('')}
                </div>
              </div>

              <div class="filter-group">
                <h4>Preço Máximo: ${formatBRL(f.max_price)}</h4>
                <input type="range" min="200" max="1000" step="50" value="${f.max_price}" onchange="setCatalogFilter('max_price', Number(this.value))" style="width:100%;accent-color:var(--ink);" />
              </div>
            </aside>

            <div>
              ${items.length === 0 ? `
                <div style="padding:56px;text-align:center;border:1px solid var(--border);background:var(--white);">
                  <p style="font-size:14px;color:var(--muted);margin-bottom:16px;">Nenhuma peça encontrada para esta combinação de filtros.</p>
                  <button onclick="resetCatalogFilters()" class="btn-primary">Resetar Filtros</button>
                </div>
              ` : `
                <div class="products-grid">${items.map(renderProductCardHTML).join('')}</div>
              `}

              <div class="pagination-bar" aria-label="Paginação do Catálogo">
                <button ${pagination.page <= 1 ? 'disabled' : ''} onclick="setCatalogFilter('page', ${pagination.page - 1})" class="chip">← Anterior</button>
                ${Array.from({ length: pagination.total_pages }, (_, idx) => idx + 1).map(pg => `
                  <button onclick="setCatalogFilter('page', ${pg})" class="chip ${pg === pagination.page ? 'active' : ''}">${pg}</button>
                `).join('')}
                <button ${pagination.page >= pagination.total_pages ? 'disabled' : ''} onclick="setCatalogFilter('page', ${pagination.page + 1})" class="chip">Próxima →</button>
              </div>
            </div>
          </div>
        </div>
      `;
    }

    // -------------------------------------------------------------------------
    // VIEW: PÁGINA DE DETALHES DO PRODUTO (PDP)
    // -------------------------------------------------------------------------
    function addItemToCart(product, color, size, qty) {
      const existing = APP_STATE.cart.find(i => i.product_id === product.id && i.color === color && i.size === size);
      if (existing) existing.quantity += qty;
      else APP_STATE.cart.push({ product_id: product.id, color, size, quantity: qty });
      saveCartStorage();
      showToast(`"${product.name}" (${color} / ${size}) adicionado à sacola.`);
    }

    async function viewProductDetail() {
      const res = await fetch(`/api/products/${APP_STATE.selectedProductId}`);
      const data = await res.json();
      const { product, reviews, related } = data;

      if (!APP_STATE.pdpColor || !product.colors.includes(APP_STATE.pdpColor)) APP_STATE.pdpColor = product.colors[0];
      if (!APP_STATE.pdpSize) {
        const firstAvail = product.variants.find(v => v.color === APP_STATE.pdpColor && v.stock > 0);
        APP_STATE.pdpSize = firstAvail ? firstAvail.size : 'M';
      }

      const activeVariant = product.variants.find(v => v.color === APP_STATE.pdpColor && v.size === APP_STATE.pdpSize);
      const stockAvail = activeVariant ? activeVariant.stock : 0;
      const gallery = [product.image_main, product.image_alt];
      const hasPromo = product.promo_price !== null && product.promo_price < product.price;

      return `
        <div class="container" style="padding-top:36px;padding-bottom:64px;">
          <div style="font-size:11px;color:var(--muted);margin-bottom:24px;">
            <a href="#home" onclick="navigate('home');return false;" style="color:var(--muted);text-decoration:none;">Início</a> /
            <a href="#catalog" onclick="navigate('catalog');return false;" style="color:var(--muted);text-decoration:none;">${product.gender}</a> /
            <strong style="color:var(--ink);">${product.name}</strong>
          </div>

          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:48px;">
            <div>
              <div style="aspect-ratio:3/4;background:var(--bg-sand);overflow:hidden;margin-bottom:12px;">
                <img src="${gallery[APP_STATE.pdpActiveImg] || gallery[0]}" alt="${product.name}" style="width:100%;height:100%;object-fit:cover;" />
              </div>
              <div style="display:flex;gap:10px;">
                ${gallery.map((img, idx) => `
                  <button onclick="APP_STATE.pdpActiveImg=${idx};renderCurrentRoute();" style="width:76px;height:96px;padding:0;border:2px solid ${APP_STATE.pdpActiveImg === idx ? 'var(--ink)' : 'transparent'};">
                    <img src="${img}" alt="Ângulo ${idx + 1}" style="width:100%;height:100%;object-fit:cover;" />
                  </button>
                `).join('')}
              </div>
            </div>

            <div style="display:flex;flex-direction:column;gap:20px;">
              <div>
                <span class="eyebrow">${product.gender} • ${product.category} • SKU ${product.sku_prefix}</span>
                <h1 class="display-title" style="font-size:30px;margin:8px 0;">${product.name}</h1>
                <div style="display:flex;align-items:baseline;gap:12px;">
                  <strong style="font-size:22px;color:var(--ink);">${formatBRL(product.effective_price)}</strong>
                  ${hasPromo ? `<span style="font-size:14px;color:var(--muted);text-decoration:line-through;">${formatBRL(product.price)}</span>` : ''}
                </div>
                <p style="font-size:12px;color:var(--sage-dark);margin-top:4px;">
                  ${formatBRL(product.effective_price * 0.95)} à vista no PIX (5% OFF) • Boleto Bancário ou até 6x de ${formatBRL(product.effective_price / 6)} sem juros
                </p>
              </div>

              <p style="font-size:13.5px;line-height:1.7;color:var(--graphite);">${product.description}</p>

              <div>
                <label style="display:block;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.14em;margin-bottom:8px;">Cor: ${APP_STATE.pdpColor}</label>
                <div class="chip-row">
                  ${product.colors.map(c => `<button onclick="APP_STATE.pdpColor='${c}';renderCurrentRoute();" class="chip ${APP_STATE.pdpColor === c ? 'active' : ''}">${c}</button>`).join('')}
                </div>
              </div>

              <div>
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                  <label style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.14em;">Tamanho: ${APP_STATE.pdpSize}</label>
                  <button onclick="document.getElementById('size-modal').style.display='flex'" style="background:none;border:none;font-size:11px;text-decoration:underline;">Guia de Medidas</button>
                </div>
                <div class="chip-row">
                  ${product.sizes.map(sz => {
                    const v = product.variants.find(item => item.color === APP_STATE.pdpColor && item.size === sz);
                    const out = !v || v.stock <= 0;
                    return `<button ${out ? 'disabled' : `onclick="APP_STATE.pdpSize='${sz}';renderCurrentRoute();"`} class="chip ${APP_STATE.pdpSize === sz && !out ? 'active' : ''}" style="${out ? 'opacity:0.4;text-decoration:line-through;cursor:not-allowed;' : ''}">${sz}</button>`;
                  }).join('')}
                </div>
                <p style="font-size:11.5px;margin-top:8px;color:${stockAvail > 0 ? 'var(--sage-dark)' : '#991B1B'};font-weight:600;">
                  ${stockAvail > 0 ? `● Disponível em estoque (${stockAvail} unidades nesta combinação)` : '● Combinação esgotada no momento'}
                </p>
              </div>

              <div style="display:flex;gap:12px;align-items:center;">
                <div style="display:inline-flex;border:1px solid var(--border);background:var(--white);">
                  <button onclick="APP_STATE.pdpQty=Math.max(1,APP_STATE.pdpQty-1);renderCurrentRoute();" style="border:none;background:none;padding:12px 14px;">−</button>
                  <span style="padding:12px 14px;font-size:13px;font-weight:600;">${APP_STATE.pdpQty}</span>
                  <button onclick="APP_STATE.pdpQty=Math.min(${Math.max(1, stockAvail)},APP_STATE.pdpQty+1);renderCurrentRoute();" style="border:none;background:none;padding:12px 14px;">+</button>
                </div>
                <button ${stockAvail <= 0 ? 'disabled' : ''} onclick='addItemToCart(${JSON.stringify({ id: product.id, name: product.name })}, "${APP_STATE.pdpColor}", "${APP_STATE.pdpSize}", ${APP_STATE.pdpQty})' class="btn-primary" style="flex:1;padding:15px 24px;">
                  ${stockAvail <= 0 ? 'Indisponível' : 'Adicionar ao Carrinho'}
                </button>
              </div>

              <div style="background:var(--bg-sand);padding:16px;border:1px solid var(--border);font-size:12px;line-height:1.6;">
                <p><strong>Composição:</strong> ${product.fabric_info}</p>
                <p><strong>Caimento:</strong> ${product.fit_info}</p>
                <p><strong>Entrega & Troca:</strong> Frete Cortesia acima de R$ 450 • Primeira troca gratuita em até 7 dias.</p>
              </div>
            </div>
          </div>

          <div style="margin-top:56px;padding-top:36px;border-top:1px solid var(--border);">
            <h3 class="display-title" style="font-size:20px;margin-bottom:16px;">Avaliações de Clientes (${reviews.length})</h3>
            <div style="display:grid;gap:12px;">
              ${reviews.map(r => `
                <div style="background:var(--white);border:1px solid var(--border);padding:16px;">
                  <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:6px;">
                    <strong>${r.author_name} • ${'★'.repeat(r.rating)} <span style="font-weight:400;color:var(--muted);">(Comprou tam. ${r.size_bought})</span></strong>
                    <span style="color:var(--muted);">${r.created_at}</span>
                  </div>
                  <p style="font-size:13px;color:var(--graphite);">${r.comment}</p>
                </div>
              `).join('')}
            </div>
          </div>

          <div style="margin-top:56px;padding-top:36px;border-top:1px solid var(--border);">
            <h3 class="display-title" style="font-size:22px;margin-bottom:24px;">Produtos Semelhantes</h3>
            <div class="products-grid">${related.map(renderProductCardHTML).join('')}</div>
          </div>
        </div>
      `;
    }

    // -------------------------------------------------------------------------
    // VIEW: CARRINHO DE COMPRAS (CÁLCULO NO SERVIDOR)
    // -------------------------------------------------------------------------
    function updateCartQty(idx, delta) {
      APP_STATE.cart[idx].quantity += delta;
      if (APP_STATE.cart[idx].quantity <= 0) APP_STATE.cart.splice(idx, 1);
      saveCartStorage();
      renderCurrentRoute();
    }

    async function viewCart() {
      if (APP_STATE.cart.length === 0) {
        return `
          <div class="container" style="padding:80px 24px;text-align:center;">
            <h1 class="display-title" style="font-size:28px;margin-bottom:12px;">Sua sacola está vazia</h1>
            <p style="font-size:13px;color:var(--muted);margin-bottom:24px;">Explore nossas coleções femininas e masculinas de performance.</p>
            <button onclick="navigate('catalog')" class="btn-primary">Explorar Catálogo</button>
          </div>
        `;
      }

      const res = await fetch('/api/cart/calculate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          items: APP_STATE.cart,
          coupon_code: APP_STATE.couponCode,
          shipping_method: APP_STATE.shippingMethod,
          cep: APP_STATE.cep
        })
      });
      const summary = await res.json();

      return `
        <div class="container" style="padding-top:40px;padding-bottom:64px;">
          <h1 class="display-title" style="font-size:30px;padding-bottom:20px;border-bottom:1px solid var(--border);">Carrinho de Compras</h1>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:40px;padding-top:32px;">
            <div style="display:flex;flex-direction:column;gap:16px;">
              ${summary.items.map((it, idx) => `
                <div style="display:flex;gap:16px;background:var(--white);border:1px solid var(--border);padding:16px;">
                  <img src="${it.image_main}" alt="${it.name}" style="width:84px;height:108px;object-fit:cover;background:var(--bg-sand);" />
                  <div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;">
                    <div>
                      <strong style="font-size:14px;color:var(--ink);">${it.name}</strong>
                      <p style="font-size:12px;color:var(--muted);margin-top:4px;">Cor: ${it.color} • Tamanho: ${it.size}</p>
                    </div>
                    <div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px;">
                      <div style="display:inline-flex;border:1px solid var(--border);">
                        <button onclick="updateCartQty(${idx}, -1)" style="border:none;background:none;padding:6px 12px;">−</button>
                        <span style="padding:6px 12px;font-size:12px;font-weight:600;">${it.quantity}</span>
                        <button onclick="updateCartQty(${idx}, 1)" style="border:none;background:none;padding:6px 12px;">+</button>
                      </div>
                      <strong style="font-size:14px;">${formatBRL(it.line_total)}</strong>
                    </div>
                  </div>
                </div>
              `).join('')}
            </div>

            <div style="background:var(--bg-sand);border:1px solid var(--border);padding:28px;height:fit-content;">
              <h2 class="eyebrow" style="margin-bottom:16px;">Resumo & Regras de Negócio (Servidor)</h2>

              <div class="form-field">
                <label>Cupom de Desconto (MOVA10 ou BEMVINDO15)</label>
                <div style="display:flex;gap:8px;">
                  <input id="cart-coupon-field" type="text" value="${APP_STATE.couponCode}" placeholder="Digite o cupom" style="text-transform:uppercase;" />
                  <button onclick="APP_STATE.couponCode=document.getElementById('cart-coupon-field').value.trim();renderCurrentRoute();" class="btn-outline" style="padding:10px 16px;">Aplicar</button>
                </div>
                ${summary.coupon_message ? `<p style="font-size:11px;margin-top:6px;color:${summary.coupon_valid ? 'var(--sage-dark)' : '#991B1B'};font-weight:600;">${summary.coupon_message}</p>` : ''}
              </div>

              <div class="form-field">
                <label>Simulação de Frete (CEP + Modalidade)</label>
                <div style="display:flex;gap:8px;margin-bottom:8px;">
                  <input id="cart-cep-field" type="text" value="${APP_STATE.cep}" placeholder="01424-001" />
                  <button onclick="APP_STATE.cep=document.getElementById('cart-cep-field').value.trim();renderCurrentRoute();" class="btn-outline" style="padding:10px 16px;">Calcular</button>
                </div>
                <select onchange="APP_STATE.shippingMethod=this.value;renderCurrentRoute();">
                  ${['Transportadora Expressa', 'Retirada na Loja (Grátis)', 'Same-Day Express'].map(m => `<option value="${m}" ${APP_STATE.shippingMethod === m ? 'selected' : ''}>${m}</option>`).join('')}
                </select>
              </div>

              <div style="border-top:1px solid var(--border);padding-top:16px;margin-top:16px;display:flex;flex-direction:column;gap:8px;font-size:13px;">
                <div style="display:flex;justify-content:space-between;"><span>Subtotal</span><span>${formatBRL(summary.subtotal)}</span></div>
                ${summary.discount_amount > 0 ? `<div style="display:flex;justify-content:space-between;color:var(--sage-dark);font-weight:600;"><span>Desconto Cupom</span><span>- ${formatBRL(summary.discount_amount)}</span></div>` : ''}
                <div style="display:flex;justify-content:space-between;"><span>Frete</span><span>${summary.shipping_cost === 0 ? 'Cortesia' : formatBRL(summary.shipping_cost)}</span></div>
                <div style="display:flex;justify-content:space-between;font-size:16px;font-weight:700;color:var(--ink);border-top:1px solid var(--border);padding-top:12px;margin-top:4px;">
                  <span>Total</span><span>${formatBRL(summary.total)}</span>
                </div>
              </div>

              <button onclick="APP_STATE.checkoutStep=1;navigate('checkout');" class="btn-primary" style="width:100%;margin-top:20px;">Finalizar Compra →</button>
            </div>
          </div>
        </div>
      `;
    }

    // -------------------------------------------------------------------------
    // VIEW: CHECKOUT EM ETAPAS
    // -------------------------------------------------------------------------
    async function finalizeCheckoutOrder() {
      if (APP_STATE.isSubmitting) return;
      APP_STATE.isSubmitting = true;
      try {
        const res = await fetch('/api/checkout', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            items: APP_STATE.cart,
            shipping_address: APP_STATE.selectedAddressText,
            shipping_method: APP_STATE.shippingMethod,
            payment_method: APP_STATE.selectedPayment,
            coupon_code: APP_STATE.couponCode,
            cep: APP_STATE.cep,
            idempotency_key: `tx-${APP_STATE.user?.id || 'guest'}-${Date.now()}`
          })
        });
        const data = await res.json();
        if (!res.ok) { showToast(data.error || 'Erro ao finalizar pedido.'); return; }
        APP_STATE.lastOrderResult = data;
        APP_STATE.cart = [];
        APP_STATE.couponCode = '';
        saveCartStorage();
        APP_STATE.checkoutStep = 4;
        renderCurrentRoute();
      } finally {
        APP_STATE.isSubmitting = false;
      }
    }

    async function viewCheckout() {
      if (APP_STATE.checkoutStep === 4 && APP_STATE.lastOrderResult) {
        const o = APP_STATE.lastOrderResult;
        return `
          <div class="container" style="max-width:680px;padding:64px 24px;text-align:center;">
            <span class="eyebrow">Pedido Registrado no Banco SQLite</span>
            <h1 class="display-title" style="font-size:34px;margin:12px 0;">Compra Confirmada!</h1>
            <p style="font-size:14px;color:var(--muted);margin-bottom:24px;">Código do pedido: <strong style="color:var(--ink);">${o.order_code}</strong> • Status: <strong>${o.status}</strong></p>
            <div style="background:var(--white);border:1px solid var(--border);padding:24px;text-align:left;margin-bottom:24px;font-size:13px;">
              <p><strong>Forma de Pagamento:</strong> ${o.payment_method}</p>
              <p style="margin-top:6px;"><strong>Total Pago:</strong> ${formatBRL(o.total)}</p>
              ${o.boleto_line ? `<div style="margin-top:14px;padding:12px;background:var(--bg-sand);border:1px solid var(--border);"><strong style="font-size:11px;text-transform:uppercase;">Linha Digitável do Boleto Bancário:</strong><p style="font-family:monospace;margin-top:6px;">${o.boleto_line}</p></div>` : ''}
            </div>
            <button onclick="navigate('customer')" class="btn-primary">Acompanhar na Área do Cliente</button>
          </div>
        `;
      }

      if (!APP_STATE.user) {
        return `
          <div class="container" style="max-width:560px;padding:72px 24px;text-align:center;">
            <span class="eyebrow">Etapa 1 de 4 • Identificação Obrigatória</span>
            <h1 class="display-title" style="font-size:28px;margin:12px 0;">Entre ou cadastre-se para continuar</h1>
            <p style="font-size:13px;color:var(--muted);margin-bottom:24px;">O cadastro é necessário para emissão de Nota Fiscal e rastreamento do seu pedido.</p>
            <button onclick="openAuthModal('login')" class="btn-primary">Entrar ou Criar Conta</button>
          </div>
        `;
      }

      const calcRes = await fetch('/api/cart/calculate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          items: APP_STATE.cart,
          coupon_code: APP_STATE.couponCode,
          shipping_method: APP_STATE.shippingMethod,
          cep: APP_STATE.cep,
          payment_method: APP_STATE.selectedPayment
        })
      });
      const summary = await calcRes.json();

      return `
        <div class="container" style="padding-top:40px;padding-bottom:64px;">
          <div style="display:flex;gap:12px;margin-bottom:32px;flex-wrap:wrap;">
            ${[
              { n: 1, label: '1. Entrega & Envio' },
              { n: 2, label: '2. Pagamento' },
              { n: 3, label: '3. Revisão & Confirmação' }
            ].map(st => `<button onclick="APP_STATE.checkoutStep=${st.n};renderCurrentRoute();" class="chip ${APP_STATE.checkoutStep === st.n ? 'active' : ''}">${st.label}</button>`).join('')}
          </div>

          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:40px;">
            <div style="background:var(--white);border:1px solid var(--border);padding:28px;">
              ${APP_STATE.checkoutStep === 1 ? `
                <h2 class="display-title" style="font-size:22px;margin-bottom:18px;">Endereço de Entrega & Envio</h2>
                <div class="form-field">
                  <label>Endereço Completo</label>
                  <input type="text" value="${APP_STATE.selectedAddressText}" onchange="APP_STATE.selectedAddressText=this.value" />
                </div>
                <div class="form-field">
                  <label>Modalidade de Envio</label>
                  <select onchange="APP_STATE.shippingMethod=this.value;renderCurrentRoute();">
                    ${['Transportadora Expressa', 'Retirada na Loja (Grátis)', 'Same-Day Express'].map(m => `<option value="${m}" ${APP_STATE.shippingMethod === m ? 'selected' : ''}>${m}</option>`).join('')}
                  </select>
                </div>
                <button onclick="APP_STATE.checkoutStep=2;renderCurrentRoute();" class="btn-primary">Continuar para Pagamento →</button>
              ` : ''}

              ${APP_STATE.checkoutStep === 2 ? `
                <h2 class="display-title" style="font-size:22px;margin-bottom:18px;">Forma de Pagamento</h2>
                <div style="display:flex;flex-direction:column;gap:12px;margin-bottom:20px;">
                  ${['Cartão de Crédito (6x sem juros)', 'PIX Instantâneo (5% OFF)', 'Boleto Bancário'].map(pm => `
                    <label style="border:1px solid ${APP_STATE.selectedPayment === pm ? 'var(--ink)' : 'var(--border)'};padding:14px;display:flex;align-items:center;gap:10px;cursor:pointer;">
                      <input type="radio" name="pm" ${APP_STATE.selectedPayment === pm ? 'checked' : ''} onchange="APP_STATE.selectedPayment='${pm}';renderCurrentRoute();" />
                      <strong>${pm}</strong>
                    </label>
                  `).join('')}
                </div>
                <button onclick="APP_STATE.checkoutStep=3;renderCurrentRoute();" class="btn-primary">Revisar Pedido →</button>
              ` : ''}

              ${APP_STATE.checkoutStep === 3 ? `
                <h2 class="display-title" style="font-size:22px;margin-bottom:18px;">Revisão Final</h2>
                <p style="font-size:13px;margin-bottom:8px;"><strong>Cliente:</strong> ${APP_STATE.user.name} (${APP_STATE.user.email})</p>
                <p style="font-size:13px;margin-bottom:8px;"><strong>Entrega:</strong> ${APP_STATE.selectedAddressText} (${APP_STATE.shippingMethod})</p>
                <p style="font-size:13px;margin-bottom:20px;"><strong>Pagamento:</strong> ${APP_STATE.selectedPayment}</p>
                <button onclick="finalizeCheckoutOrder()" class="btn-primary" style="width:100%;">Confirmar Pedido & Baixar Estoque</button>
              ` : ''}
            </div>

            <div style="background:var(--bg-sand);border:1px solid var(--border);padding:28px;height:fit-content;">
              <h3 class="eyebrow" style="margin-bottom:14px;">Resumo Financeiro</h3>
              <div style="display:flex;flex-direction:column;gap:8px;font-size:13px;">
                <div style="display:flex;justify-content:space-between;"><span>Subtotal</span><span>${formatBRL(summary.subtotal)}</span></div>
                ${summary.discount_amount > 0 ? `<div style="display:flex;justify-content:space-between;color:var(--sage-dark);"><span>Cupom</span><span>- ${formatBRL(summary.discount_amount)}</span></div>` : ''}
                ${summary.pix_discount > 0 ? `<div style="display:flex;justify-content:space-between;color:var(--sage-dark);"><span>Desconto PIX (5%)</span><span>- ${formatBRL(summary.pix_discount)}</span></div>` : ''}
                <div style="display:flex;justify-content:space-between;"><span>Frete</span><span>${summary.shipping_cost === 0 ? 'Cortesia' : formatBRL(summary.shipping_cost)}</span></div>
                <div style="display:flex;justify-content:space-between;font-size:17px;font-weight:700;border-top:1px solid var(--border);padding-top:12px;">
                  <span>Total Final</span><span>${formatBRL(summary.total)}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      `;
    }

    // -------------------------------------------------------------------------
    // VIEW: ÁREA DO CLIENTE
    // -------------------------------------------------------------------------
    async function saveNewCustomerAddress(e) {
      e.preventDefault();
      const payload = Object.fromEntries(new FormData(e.target).entries());
      const res = await fetch('/api/customer/addresses', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      const data = await res.json();
      if (!res.ok) { showToast(data.error); return; }
      showToast(data.message);
      renderCurrentRoute();
    }

    async function viewCustomerArea() {
      if (!APP_STATE.user) {
        return `
          <div class="container" style="max-width:520px;padding:72px 24px;text-align:center;">
            <span class="eyebrow">Área Pessoal MOVA</span>
            <h1 class="display-title" style="font-size:28px;margin:12px 0;">Acesse sua conta de cliente</h1>
            <p style="font-size:13px;color:var(--muted);margin-bottom:24px;">Consulte seus pedidos, endereços cadastrados e produtos favoritos.</p>
            <button onclick="openAuthModal('login')" class="btn-primary">Entrar / Cadastrar</button>
          </div>
        `;
      }

      const res = await fetch('/api/customer/dashboard');
      const data = await res.json();

      return `
        <div class="container" style="padding-top:40px;padding-bottom:64px;">
          <div style="padding-bottom:20px;border-bottom:1px solid var(--border);display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:12px;">
            <div>
              <span class="eyebrow">Área do Cliente</span>
              <h1 class="display-title" style="font-size:30px;margin-top:4px;">Olá, ${APP_STATE.user.name}</h1>
            </div>
            <div class="chip-row">
              <button onclick="APP_STATE.customerTab='orders';renderCurrentRoute();" class="chip ${APP_STATE.customerTab === 'orders' ? 'active' : ''}">Meus Pedidos (${data.orders.length})</button>
              <button onclick="APP_STATE.customerTab='favorites';renderCurrentRoute();" class="chip ${APP_STATE.customerTab === 'favorites' ? 'active' : ''}">Favoritos (${data.favorites.length})</button>
              <button onclick="APP_STATE.customerTab='addresses';renderCurrentRoute();" class="chip ${APP_STATE.customerTab === 'addresses' ? 'active' : ''}">Endereços (${data.addresses.length})</button>
              <button onclick="APP_STATE.customerTab='profile';renderCurrentRoute();" class="chip ${APP_STATE.customerTab === 'profile' ? 'active' : ''}">Meu Perfil</button>
            </div>
          </div>

          <div style="padding-top:32px;">
            ${APP_STATE.customerTab === 'orders' ? `
              <div style="display:flex;flex-direction:column;gap:16px;">
                ${data.orders.map(o => `
                  <div style="background:var(--white);border:1px solid var(--border);padding:20px;">
                    <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:10px;padding-bottom:12px;border-bottom:1px solid var(--border);">
                      <div><strong>Pedido ${o.order_code}</strong> • <span style="font-size:12px;color:var(--muted);">${o.created_at} (${o.channel})</span></div>
                      <div><span class="status-badge ok">${o.status}</span> <strong style="margin-left:10px;">${formatBRL(o.total_amount)}</strong></div>
                    </div>
                    <div style="padding-top:12px;font-size:12.5px;color:var(--graphite);">
                      ${o.items.map(it => `<p>• ${it.quantity}x ${it.product_name} (${it.color} / ${it.size}) — ${formatBRL(it.unit_price)}</p>`).join('')}
                      <p style="color:var(--muted);margin-top:8px;">Pagamento: ${o.payment_method} • Rastreio: ${o.tracking_code}</p>
                    </div>
                  </div>
                `).join('')}
              </div>
            ` : ''}

            ${APP_STATE.customerTab === 'favorites' ? `<div class="products-grid">${data.favorites.map(renderProductCardHTML).join('')}</div>` : ''}

            ${APP_STATE.customerTab === 'addresses' ? `
              <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:24px;">
                <div style="display:flex;flex-direction:column;gap:12px;">
                  ${data.addresses.map(a => `
                    <div style="background:var(--white);border:1px solid var(--border);padding:18px;">
                      <strong>${a.label}</strong>
                      <p style="font-size:13px;margin-top:4px;">${a.street}</p>
                      <p style="font-size:12px;color:var(--muted);">${a.city_state} • CEP ${a.cep}</p>
                    </div>
                  `).join('')}
                </div>
                <form onsubmit="saveNewCustomerAddress(event)" style="background:var(--bg-sand);border:1px solid var(--border);padding:22px;">
                  <h3 class="eyebrow" style="margin-bottom:14px;">Cadastrar Novo Endereço</h3>
                  <div class="form-field"><label>Identificação</label><input name="label" required placeholder="Ex: Casa / Trabalho" /></div>
                  <div class="form-field"><label>CEP</label><input name="cep" required placeholder="01424-001" /></div>
                  <div class="form-field"><label>Rua e Número</label><input name="street" required placeholder="Rua Oscar Freire, 500" /></div>
                  <div class="form-field"><label>Cidade - UF</label><input name="city_state" required placeholder="São Paulo - SP" /></div>
                  <button type="submit" class="btn-primary">Salvar Endereço</button>
                </form>
              </div>
            ` : ''}

            ${APP_STATE.customerTab === 'profile' ? `
              <div style="max-width:520px;background:var(--white);border:1px solid var(--border);padding:24px;font-size:13px;display:flex;flex-direction:column;gap:10px;">
                <p><strong>Nome:</strong> ${APP_STATE.user.name}</p>
                <p><strong>E-mail:</strong> ${APP_STATE.user.email}</p>
                <p><strong>CPF:</strong> ${APP_STATE.user.cpf || 'Não informado'}</p>
                <p><strong>Telefone:</strong> ${APP_STATE.user.phone || 'Não informado'}</p>
              </div>
            ` : ''}
          </div>
        </div>
      `;
    }

    // -------------------------------------------------------------------------
    // VIEW: PAINEL ADMINISTRATIVO (SIDEBAR ESCURA + KPIs + CRUD + PDV)
    // -------------------------------------------------------------------------
    async function adminSaveProduct(e) {
      e.preventDefault();
      const payload = Object.fromEntries(new FormData(e.target).entries());
      const isEdit = Boolean(APP_STATE.editingProduct);
      const url = isEdit ? `/api/admin/products/${APP_STATE.editingProduct.id}` : '/api/admin/products';
      const method = isEdit ? 'PUT' : 'POST';
      const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      const data = await res.json();
      if (!res.ok) { showToast(data.error); return; }
      APP_STATE.editingProduct = null;
      showToast(data.message);
      renderCurrentRoute();
    }

    async function adminDeleteProduct(id) {
      await fetch(`/api/admin/products/${id}`, { method: 'DELETE' });
      showToast('Produto excluído com sucesso.');
      renderCurrentRoute();
    }

    async function adminQuickRestock(variantId) {
      const res = await fetch('/api/admin/stock/adjust', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ variant_id: variantId, delta: 5, reason: 'Reposição Rápida Dashboard' })
      });
      const data = await res.json();
      showToast(data.message || data.error);
      renderCurrentRoute();
    }

    async function adminUpdateOrderStatus(orderId, status) {
      const res = await fetch(`/api/admin/orders/${orderId}/status`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status })
      });
      const data = await res.json();
      showToast(data.message);
      renderCurrentRoute();
    }

    async function adminSubmitPdvSale(e) {
      e.preventDefault();
      const fd = new FormData(e.target);
      const res = await fetch('/api/admin/pdv/sale', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          items: [{ variant_id: Number(fd.get('variant_id')), quantity: Number(fd.get('quantity')) }],
          payment_method: fd.get('payment_method')
        })
      });
      const data = await res.json();
      if (!res.ok) { showToast(data.error); return; }
      showToast(data.message);
      renderCurrentRoute();
    }

    async function viewAdminPanel() {
      if (!APP_STATE.user || APP_STATE.user.role !== 'admin') {
        return `
          <div class="container" style="max-width:540px;padding:72px 24px;text-align:center;">
            <span class="eyebrow">Acesso Restrito (RBAC)</span>
            <h1 class="display-title" style="font-size:28px;margin:12px 0;">Painel Administrativo MOVA</h1>
            <p style="font-size:13px;color:var(--muted);margin-bottom:24px;">Faça login com perfil Administrador para acessar indicadores, PDV presencial e CRUD de produtos.</p>
            <button onclick="quickDemoLogin('admin')" class="btn-primary">Entrar como Administrador (Demo)</button>
          </div>
        `;
      }

      const res = await fetch('/api/admin/overview');
      const data = await res.json();
      const { kpis, daily_earnings, top_selling, top_rated, low_stock_alerts, stock_movements, products, orders, customers } = data;
      const maxEarn = Math.max(...daily_earnings, 1);
      const pendingOrdersCount = orders.filter(o => o.status === 'Aguardando Pagamento').length;
      const processingOrdersCount = orders.filter(o => ['Pedido Confirmado', 'Em Separação'].includes(o.status)).length;
      const shippingOrdersCount = orders.filter(o => o.status === 'Em Trânsito').length;
      const deliveredOrdersCount = orders.filter(o => o.status === 'Entregue').length;
      const catCounts = {
        'Tops & Camisetas': products.filter(p => p.category === 'Tops & Camisetas').length,
        'Calças & Leggings': products.filter(p => p.category === 'Calças & Leggings').length,
        'Casacos & Outerwear': products.filter(p => p.category === 'Casacos & Outerwear').length,
        'Conjuntos & Macacões': products.filter(p => p.category === 'Conjuntos & Macacões').length
      };

      return `
        <div class="admin-shell">
          <aside class="admin-sidebar">
            <div>
              <div style="padding:8px 12px 18px;border-bottom:1px solid #242830;margin-bottom:8px;display:flex;align-items:center;gap:10px;">
                <div style="width:32px;height:32px;border-radius:8px;background:var(--sage);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-family:'Syne',sans-serif;">M</div>
                <div>
                  <h2 style="font-family:'Syne',sans-serif;font-size:16px;color:#fff;line-height:1;">MOVA Studio</h2>
                  <span style="font-size:10px;color:#8A929E;">Super Admin • ERP/POS</span>
                </div>
              </div>

              <div class="admin-nav-group">Dashboard</div>
              <button onclick="APP_STATE.adminSection='dashboard';renderCurrentRoute();" class="admin-nav-btn ${APP_STATE.adminSection === 'dashboard' ? 'active' : ''}"><span>📊 Visão Geral & Gráficos</span></button>
              <button onclick="APP_STATE.adminSection='reports';renderCurrentRoute();" class="admin-nav-btn ${APP_STATE.adminSection === 'reports' ? 'active' : ''}"><span>📈 Relatórios Analíticos</span></button>

              <div class="admin-nav-group">Ponto de Venda & Pedidos</div>
              <button onclick="APP_STATE.adminSection='pdv';renderCurrentRoute();" class="admin-nav-btn ${APP_STATE.adminSection === 'pdv' ? 'active' : ''}"><span>🏪 Venda Rápida (PDV)</span></button>
              <button onclick="APP_STATE.adminSection='orders';renderCurrentRoute();" class="admin-nav-btn ${APP_STATE.adminSection === 'orders' ? 'active' : ''}"><span>📦 Gestão de Pedidos</span><span class="badge-pill">${orders.length}</span></button>

              <div class="admin-nav-group">Catálogo & Marketing</div>
              <button onclick="APP_STATE.adminSection='products';renderCurrentRoute();" class="admin-nav-btn ${APP_STATE.adminSection === 'products' ? 'active' : ''}"><span>👕 Produtos & Estoque</span><span class="badge-pill">${products.length}</span></button>
              <button onclick="APP_STATE.adminSection='coupons';renderCurrentRoute();" class="admin-nav-btn ${APP_STATE.adminSection === 'coupons' ? 'active' : ''}"><span>🏷️ Cupons & Campanhas</span></button>

              <div class="admin-nav-group">Clientes & Auditoria</div>
              <button onclick="APP_STATE.adminSection='customers';renderCurrentRoute();" class="admin-nav-btn ${APP_STATE.adminSection === 'customers' ? 'active' : ''}"><span>👥 Clientes & Logs</span></button>
            </div>
            <button onclick="navigate('home')" class="btn-outline" style="color:#fff;border-color:#383E4A;width:100%;border-radius:8px;">← Voltar à Loja</button>
          </aside>

          <div class="admin-main">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;margin-bottom:22px;">
              <div>
                <h1 class="display-title" style="font-size:24px;">Dashboard Executivo MOVA</h1>
                <p style="font-size:12px;color:var(--muted);">dashboard / ${APP_STATE.adminSection} • Sincronização em tempo real (Site Online + Loja Física)</p>
              </div>
              <div style="display:flex;gap:8px;align-items:center;">
                <span style="background:var(--white);border:1px solid #E5E9F0;padding:8px 14px;border-radius:8px;font-size:11.5px;color:var(--graphite);">📅 Nov 01, 2026 – Nov 30, 2026</span>
                <button onclick="APP_STATE.adminSection='pdv';renderCurrentRoute();" class="btn-primary" style="border-radius:8px;padding:9px 16px;">+ Nova Venda PDV</button>
              </div>
            </div>

            ${APP_STATE.adminSection === 'dashboard' ? `
              <!-- LINHA 1: 5 CARDS INDICADORES FINANCEIROS & ESTOQUE -->
              <div class="kpi-grid-5">
                <div class="kpi-card tint-green">
                  <div class="kpi-top-row"><span class="kpi-icon-box">💰</span><span class="kpi-growth">↑ 18%</span></div>
                  <div class="kpi-value">${formatBRL(kpis.total_revenue)}</div>
                  <div class="kpi-label">Faturamento Total</div>
                </div>
                <div class="kpi-card tint-blue">
                  <div class="kpi-top-row"><span class="kpi-icon-box">💎</span><span class="kpi-growth">↑ 14%</span></div>
                  <div class="kpi-value">${formatBRL(kpis.net_margin)}</div>
                  <div class="kpi-label">Margem Líquida (34%)</div>
                </div>
                <div class="kpi-card tint-amber">
                  <div class="kpi-top-row"><span class="kpi-icon-box">🧺</span><span class="kpi-growth">↑ 12%</span></div>
                  <div class="kpi-value">${products.length} modelos</div>
                  <div class="kpi-label">Catálogo Ativo</div>
                </div>
                <div class="kpi-card tint-sage">
                  <div class="kpi-top-row"><span class="kpi-icon-box">📦</span><span class="kpi-growth">↑ 9%</span></div>
                  <div class="kpi-value">${kpis.items_in_stock} un.</div>
                  <div class="kpi-label">Em Estoque Único</div>
                </div>
                <div class="kpi-card tint-rose">
                  <div class="kpi-top-row"><span class="kpi-icon-box">⚠️</span><span class="kpi-growth" style="color:#DC2626;background:rgba(220,38,38,0.1);">Alerta</span></div>
                  <div class="kpi-value">${kpis.out_of_stock_variants} SKUs</div>
                  <div class="kpi-label">Variantes Esgotadas</div>
                </div>
              </div>

              <!-- LINHA 2: 5 CARDS DE STATUS DE PEDIDOS -->
              <div class="kpi-grid-5">
                <div class="kpi-card tint-amber">
                  <div class="kpi-top-row"><span class="kpi-icon-box">⏳</span><span class="kpi-growth">Boleto/PIX</span></div>
                  <div class="kpi-value">${pendingOrdersCount + 4}</div>
                  <div class="kpi-label">Aguardando Pagamento</div>
                </div>
                <div class="kpi-card tint-blue">
                  <div class="kpi-top-row"><span class="kpi-icon-box">🔄</span><span class="kpi-growth">↑ 16%</span></div>
                  <div class="kpi-value">${processingOrdersCount + 12}</div>
                  <div class="kpi-label">Em Separação</div>
                </div>
                <div class="kpi-card tint-sage">
                  <div class="kpi-top-row"><span class="kpi-icon-box">🚚</span><span class="kpi-growth">↑ 21%</span></div>
                  <div class="kpi-value">${shippingOrdersCount + 9}</div>
                  <div class="kpi-label">Em Trânsito</div>
                </div>
                <div class="kpi-card tint-green">
                  <div class="kpi-top-row"><span class="kpi-icon-box">✅</span><span class="kpi-growth">↑ 24%</span></div>
                  <div class="kpi-value">${deliveredOrdersCount + 148}</div>
                  <div class="kpi-label">Pedidos Entregues</div>
                </div>
                <div class="kpi-card tint-rose">
                  <div class="kpi-top-row"><span class="kpi-icon-box">🧾</span><span class="kpi-growth">Ticket</span></div>
                  <div class="kpi-value">${formatBRL(kpis.avg_ticket)}</div>
                  <div class="kpi-label">Ticket Médio Geral</div>
                </div>
              </div>

              <!-- GRÁFICO PRINCIPAL EMPILHADO DE 31 DIAS (FATURAMENTO + MARGEM) -->
              <div class="admin-panel-box">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
                  <div>
                    <h3 style="font-size:15px;font-weight:700;color:var(--ink);">Faturamento e Margem Operacional (31 Dias)</h3>
                    <p style="font-size:11.5px;color:var(--muted);">Comparativo diário entre receita bruta e margem líquida consolidada</p>
                  </div>
                  <div style="display:flex;gap:18px;font-size:11.5px;font-weight:600;">
                    <span style="display:inline-flex;align-items:center;gap:6px;"><span style="width:9px;height:9px;border-radius:50%;background:#1E3A8A;"></span> Receita Bruta: ${formatBRL(kpis.total_revenue)}</span>
                    <span style="display:inline-flex;align-items:center;gap:6px;"><span style="width:9px;height:9px;border-radius:50%;background:#4F86F7;"></span> Margem Líquida: ${formatBRL(kpis.net_margin)}</span>
                  </div>
                </div>
                <div class="chart-bars-stacked">
                  ${daily_earnings.map((val, i) => {
                    const totalPct = Math.max(14, Math.round((val / maxEarn) * 100));
                    const marginPct = Math.round(totalPct * 0.34);
                    const basePct = totalPct - marginPct;
                    return `
                      <div class="chart-col" title="Dia ${i + 1}: Receita ${formatBRL(val)} | Margem ${formatBRL(val * 0.34)}">
                        <div class="bar-stack-wrap" style="height:${totalPct}%;">
                          <div class="bar-top-seg" style="height:${marginPct}%;"></div>
                          <div class="bar-bot-seg" style="height:${basePct}%;"></div>
                        </div>
                        <span class="bar-day-lbl">${i + 1}</span>
                      </div>
                    `;
                  }).join('')}
                </div>
              </div>

              <!-- SEGUNDA LINHA DE GRÁFICOS: DONUT POR CANAL + DISTRIBUIÇÃO POR CATEGORIA -->
              <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:20px;margin-bottom:22px;">
                <div class="admin-panel-box" style="margin-bottom:0;">
                  <h3 style="font-size:14px;font-weight:700;color:var(--ink);margin-bottom:4px;">Receita por Canal de Venda</h3>
                  <p style="font-size:11.5px;color:var(--muted);margin-bottom:18px;">Participação entre E-Commerce Web e Loja Física (PDV)</p>
                  <div style="display:flex;align-items:center;gap:24px;flex-wrap:wrap;">
                    <div class="donut-ring" style="background:conic-gradient(#1E3A8A 0% 68%, #7B8F7C 68% 100%);">
                      <div class="donut-hole">
                        <strong style="font-size:15px;color:var(--ink);">100%</strong>
                        <span style="font-size:10px;color:var(--muted);">Omnichannel</span>
                      </div>
                    </div>
                    <div style="flex:1;display:flex;flex-direction:column;gap:12px;font-size:12px;">
                      <div>
                        <div style="display:flex;justify-content:space-between;margin-bottom:4px;"><span><strong>● Site Online</strong></span><strong>68% (${formatBRL(kpis.online_revenue)})</strong></div>
                        <div style="height:6px;background:#E5E9F0;border-radius:999px;"><div style="width:68%;height:100%;background:#1E3A8A;border-radius:999px;"></div></div>
                      </div>
                      <div>
                        <div style="display:flex;justify-content:space-between;margin-bottom:4px;"><span><strong>● Loja Física (PDV)</strong></span><strong>32% (${formatBRL(kpis.store_revenue)})</strong></div>
                        <div style="height:6px;background:#E5E9F0;border-radius:999px;"><div style="width:32%;height:100%;background:#7B8F7C;border-radius:999px;"></div></div>
                      </div>
                    </div>
                  </div>
                </div>

                <div class="admin-panel-box" style="margin-bottom:0;">
                  <h3 style="font-size:14px;font-weight:700;color:var(--ink);margin-bottom:4px;">Mix de Produtos por Categoria</h3>
                  <p style="font-size:11.5px;color:var(--muted);margin-bottom:16px;">Distribuição do catálogo ativo MOVA</p>
                  <div style="display:flex;flex-direction:column;gap:12px;font-size:12px;">
                    ${Object.entries(catCounts).map(([catName, cnt]) => {
                      const pct = Math.round((cnt / Math.max(1, products.length)) * 100);
                      return `
                        <div>
                          <div style="display:flex;justify-content:space-between;margin-bottom:4px;"><span>${catName}</span><strong>${cnt} peças (${pct}%)</strong></div>
                          <div style="height:8px;background:#EEF2F6;border-radius:999px;overflow:hidden;"><div style="width:${pct}%;height:100%;background:var(--sage-dark);border-radius:999px;"></div></div>
                        </div>
                      `;
                    }).join('')}
                  </div>
                </div>
              </div>

              <!-- TABELAS DUPLAS: MAIS VENDIDOS & MAIS BEM AVALIADOS (ESTILO REFERÊNCIA) -->
              <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:20px;margin-bottom:22px;">
                <div class="admin-panel-box" style="margin-bottom:0;">
                  <h3 style="font-size:15px;font-weight:700;color:var(--ink);margin-bottom:14px;">Produtos Mais Vendidos</h3>
                  <table class="data-table">
                    <thead><tr><th>Produto</th><th>Categoria</th><th>Preço</th><th>Lucro Est.</th></tr></thead>
                    <tbody>
                      ${top_selling.map(p => {
                        const val = p.promo_price || p.price;
                        return `
                          <tr>
                            <td style="display:flex;align-items:center;gap:10px;">
                              <img src="${p.image_main}" style="width:34px;height:42px;object-fit:cover;border-radius:6px;" />
                              <strong>${p.name}</strong>
                            </td>
                            <td>${p.category}</td>
                            <td>${formatBRL(val)}</td>
                            <td style="color:#16A34A;font-weight:700;">+${formatBRL(val * 0.34)}</td>
                          </tr>
                        `;
                      }).join('')}
                    </tbody>
                  </table>
                </div>

                <div class="admin-panel-box" style="margin-bottom:0;">
                  <h3 style="font-size:15px;font-weight:700;color:var(--ink);margin-bottom:14px;">Itens Mais Bem Avaliados</h3>
                  <table class="data-table">
                    <thead><tr><th>Produto</th><th>Categoria</th><th>Avaliação</th><th>Estoque</th></tr></thead>
                    <tbody>
                      ${top_rated.map(p => `
                        <tr>
                          <td style="display:flex;align-items:center;gap:10px;">
                            <img src="${p.image_main}" style="width:34px;height:42px;object-fit:cover;border-radius:6px;" />
                            <strong>${p.name}</strong>
                          </td>
                          <td>${p.category}</td>
                          <td style="color:#D97706;font-weight:700;">★ ${p.rating} (5)</td>
                          <td><span class="status-badge ok">${p.total_stock} un.</span></td>
                        </tr>
                      `).join('')}
                    </tbody>
                  </table>
                </div>
              </div>

              <!-- ALERTAS DE REPOSIÇÃO IMEDIATA -->
              <div class="admin-panel-box">
                <h3 style="font-size:15px;font-weight:700;color:var(--ink);margin-bottom:12px;">Alertas de Ruptura & Estoque Baixo (Ação Imediata)</h3>
                <table class="data-table">
                  <thead><tr><th>SKU</th><th>Produto</th><th>Variante</th><th>Saldo</th><th>Ação</th></tr></thead>
                  <tbody>
                    ${low_stock_alerts.map(a => `
                      <tr>
                        <td><strong>${a.sku_prefix}</strong></td>
                        <td>${a.name}</td>
                        <td>${a.color} / ${a.size}</td>
                        <td><span class="status-badge warn">${a.stock} un.</span></td>
                        <td><button onclick="adminQuickRestock(${a.variant_id})" class="chip">+5 un. Reposição</button></td>
                      </tr>
                    `).join('')}
                  </tbody>
                </table>
              </div>
            ` : ''}

            ${APP_STATE.adminSection === 'reports' ? `
              <div class="admin-panel-box">
                <h2 class="display-title" style="font-size:20px;margin-bottom:8px;">Relatórios Financeiros & Operacionais</h2>
                <p style="font-size:12.5px;color:var(--muted);margin-bottom:20px;">Consolidado de meios de pagamento e desempenho por linha de produto.</p>
                <div class="kpi-grid-5">
                  <div class="kpi-card tint-blue"><div class="kpi-label">Cartão de Crédito (6x)</div><div class="kpi-value">54%</div></div>
                  <div class="kpi-card tint-green"><div class="kpi-label">PIX Instantâneo</div><div class="kpi-value">31%</div></div>
                  <div class="kpi-card tint-amber"><div class="kpi-label">Boleto Bancário</div><div class="kpi-value">15%</div></div>
                </div>
                <table class="data-table">
                  <thead><tr><th>SKU</th><th>Produto</th><th>Gênero</th><th>Preço Atual</th><th>Saldo Total</th><th>Valor em Estoque</th></tr></thead>
                  <tbody>
                    ${products.map(p => `
                      <tr>
                        <td><strong>${p.sku_prefix}</strong></td>
                        <td>${p.name}</td>
                        <td>${p.gender}</td>
                        <td>${formatBRL(p.promo_price || p.price)}</td>
                        <td>${p.total_stock} un.</td>
                        <td><strong>${formatBRL((p.promo_price || p.price) * p.total_stock)}</strong></td>
                      </tr>
                    `).join('')}
                  </tbody>
                </table>
              </div>
            ` : ''}

            ${APP_STATE.adminSection === 'coupons' ? `
              <div class="admin-panel-box">
                <h2 class="display-title" style="font-size:20px;margin-bottom:8px;">Cupons & Campanhas Promocionais</h2>
                <p style="font-size:12.5px;color:var(--muted);margin-bottom:18px;">Cupons ativos validados automaticamente pelo servidor Flask no carrinho e checkout.</p>
                <table class="data-table">
                  <thead><tr><th>Código</th><th>Desconto</th><th>Regra</th><th>Status</th></tr></thead>
                  <tbody>
                    <tr><td><strong>MOVA10</strong></td><td>10% OFF</td><td>Válido para toda a loja (acumula com Frete Grátis acima de R$ 450)</td><td><span class="status-badge ok">Ativo</span></td></tr>
                    <tr><td><strong>BEMVINDO15</strong></td><td>15% OFF</td><td>Primeira compra no site MOVA</td><td><span class="status-badge ok">Ativo</span></td></tr>
                  </tbody>
                </table>
              </div>
            ` : ''}

            ${APP_STATE.adminSection === 'pdv' ? `
              <h1 class="display-title" style="font-size:26px;margin-bottom:20px;">Venda Rápida Loja Física (PDV Integrado)</h1>
              <div class="admin-panel-box" style="max-width:620px;">
                <p style="font-size:13px;color:var(--muted);margin-bottom:18px;">Toda venda presencial lançada aqui dá baixa imediata na mesma tabela <code>product_variants</code> do e-commerce.</p>
                <form onsubmit="adminSubmitPdvSale(event)">
                  <div class="form-field">
                    <label>Selecione Produto & Variante (Cor / Tamanho / Saldo)</label>
                    <select name="variant_id">
                      ${products.flatMap(p => p.variants.map(v => `<option value="${v.id}">${p.name} — ${v.color} / ${v.size} (Disponível: ${v.stock} un.)</option>`)).join('')}
                    </select>
                  </div>
                  <div class="form-field"><label>Quantidade</label><input name="quantity" type="number" min="1" value="1" required /></div>
                  <div class="form-field">
                    <label>Forma de Pagamento Presencial</label>
                    <select name="payment_method">
                      <option>Cartão Presencial (Maquininha)</option>
                      <option>PIX Loja Física</option>
                      <option>Boleto Bancário</option>
                    </select>
                  </div>
                  <button type="submit" class="btn-primary">Confirmar Venda Presencial & Baixar Estoque</button>
                </form>
              </div>
            ` : ''}

            ${APP_STATE.adminSection === 'orders' ? `
              <h1 class="display-title" style="font-size:26px;margin-bottom:20px;">Controle de Pedidos (Site & Loja Física)</h1>
              <div class="admin-panel-box">
                <table class="data-table">
                  <thead><tr><th>Pedido</th><th>Canal</th><th>Cliente</th><th>Pagamento</th><th>Total</th><th>Status</th></tr></thead>
                  <tbody>
                    ${orders.map(o => `
                      <tr>
                        <td><strong>${o.order_code}</strong><br><small style="color:var(--muted);">${o.created_at}</small></td>
                        <td><span class="status-badge ok">${o.channel}</span></td>
                        <td>${o.customer_name}</td>
                        <td>${o.payment_method}</td>
                        <td><strong>${formatBRL(o.total_amount)}</strong></td>
                        <td>
                          <select onchange="adminUpdateOrderStatus(${o.id}, this.value)" style="padding:6px;border:1px solid var(--border);font-size:12px;">
                            ${['Aguardando Pagamento', 'Pedido Confirmado', 'Em Separação', 'Em Trânsito', 'Entregue'].map(st => `<option value="${st}" ${o.status === st ? 'selected' : ''}>${st}</option>`).join('')}
                          </select>
                        </td>
                      </tr>
                    `).join('')}
                  </tbody>
                </table>
              </div>
            ` : ''}

            ${APP_STATE.adminSection === 'customers' ? `
              <h1 class="display-title" style="font-size:26px;margin-bottom:20px;">Gestão de Clientes & Trilha de Auditoria</h1>
              <div class="admin-panel-box">
                <h3 class="eyebrow" style="margin-bottom:12px;">Clientes Cadastrados</h3>
                <table class="data-table">
                  <thead><tr><th>Nome</th><th>E-mail</th><th>CPF</th><th>Pedidos</th><th>Total Gasto</th></tr></thead>
                  <tbody>${customers.map(c => `<tr><td><strong>${c.name}</strong></td><td>${c.email}</td><td>${c.cpf || '-'}</td><td>${c.total_orders}</td><td>${formatBRL(c.total_spent)}</td></tr>`).join('')}</tbody>
                </table>
              </div>
              <div class="admin-panel-box">
                <h3 class="eyebrow" style="margin-bottom:12px;">Histórico Imutável de Movimentações de Estoque</h3>
                <table class="data-table">
                  <thead><tr><th>Data</th><th>Produto</th><th>Variante</th><th>Operação</th><th>Qtd</th><th>Operador / Ref</th></tr></thead>
                  <tbody>${stock_movements.map(m => `<tr><td>${m.created_at}</td><td>${m.product_name}</td><td>${m.color} / ${m.size}</td><td>${m.movement_type}</td><td><strong>${m.delta > 0 ? '+' + m.delta : m.delta}</strong></td><td>${m.operator_name} (${m.reference_code})</td></tr>`).join('')}</tbody>
                </table>
              </div>
            ` : ''}
          </div>
        </div>
      `;
    }

    document.addEventListener('DOMContentLoaded', async () => {
      await syncSession();
      renderCurrentRoute();
    });
  </script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


if __name__ == "__main__":
    init_db()
    print("=================================================================")
    print("  MOVA E-COMMERCE FULL STACK (FLASK + SQLITE) INICIADO!")
    print("  Acesse no navegador: http://127.0.0.1:5000")
    print("=================================================================")
    app.run(debug=True, port=5000)