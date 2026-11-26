"""
Camada de persistência SQLite e seed inicial da loja MOVA.
Mantém integralmente o esquema relacional original (tabelas e colunas)
para compatibilidade com a integração de banco de dados da equipe.
"""

import os
import secrets
import sqlite3
from datetime import datetime
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "mova_store.db")


def get_db_path() -> str:
    """Resolve o caminho do banco SQLite a partir de MOVA_DB_PATH ou padrão local."""
    return os.environ.get("MOVA_DB_PATH") or DEFAULT_DB_PATH


def get_db(db_path: str | None = None) -> sqlite3.Connection:
    """Abre conexão SQLite com Row factory e chaves estrangeiras habilitadas."""
    conn = sqlite3.connect(db_path or get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str | None = None) -> None:
    """Cria as tabelas relacionais caso não existam e popula dados iniciais."""
    db = get_db(db_path)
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
    migrate_legacy_images(db)
    db.close()


def migrate_legacy_images(db: sqlite3.Connection) -> None:
    """Atualiza URLs legadas do Unsplash ou SVGs antigos para as fotos fotorrealistas (.jpg)."""
    rows = db.execute("SELECT id, sku_prefix, image_main FROM products;").fetchall()
    changed = False
    for r in rows:
        slug = r["sku_prefix"].lower()
        target_main = f"/static/img/products/{slug}-main.jpg"
        target_alt = f"/static/img/products/{slug}-alt.svg"
        if r["image_main"].startswith("https://images.unsplash.com") or (
            r["image_main"].startswith("/static/img/products/") and r["image_main"] != target_main
        ):
            db.execute(
                "UPDATE products SET image_main = ?, image_alt = ? WHERE id = ?;",
                (target_main, target_alt, r["id"]),
            )
            changed = True
    if changed:
        db.commit()


def _resolve_seed_credentials() -> tuple[str, str, str, str, bool]:
    """
    Obtém credenciais iniciais via variáveis de ambiente ou gera senhas aleatórias
    no primeiro uso, evitando credenciais fixas no código-fonte.
    """
    admin_email = (os.environ.get("MOVA_ADMIN_EMAIL") or "admin@movawellness.com.br").strip().lower()
    client_email = (os.environ.get("MOVA_CLIENT_EMAIL") or "sofia@movawellness.com.br").strip().lower()

    admin_pwd = os.environ.get("MOVA_ADMIN_PASSWORD")
    client_pwd = os.environ.get("MOVA_CLIENT_PASSWORD")
    generated = False

    if not admin_pwd:
        admin_pwd = secrets.token_urlsafe(12)
        generated = True
    if not client_pwd:
        client_pwd = secrets.token_urlsafe(12)
        generated = True

    return admin_email, admin_pwd, client_email, client_pwd, generated


def seed_database(db: sqlite3.Connection) -> None:
    """Popula o banco com dados iniciais caso não existam usuários cadastrados."""
    cur = db.cursor()
    existing_users = cur.execute("SELECT COUNT(*) FROM users;").fetchone()[0]
    if existing_users > 0:
        return

    now = datetime.now().strftime("%d/%m/%Y %H:%M")
    admin_email, admin_pwd, client_email, client_pwd, generated = _resolve_seed_credentials()

    if generated:
        print("\n[MOVA SEED] Senhas iniciais geradas automaticamente (defina MOVA_ADMIN_PASSWORD e MOVA_CLIENT_PASSWORD no .env para fixar):")
        print(f"  Admin  -> {admin_email} | senha: {admin_pwd}")
        print(f"  Client -> {client_email} | senha: {client_pwd}\n")

    cur.execute("""
        INSERT INTO users (name, email, password_hash, role, cpf, phone, created_at)
        VALUES (?, ?, ?, 'admin', '111.222.333-44', '(11) 99000-0001', ?);
    """, ("Gestor MOVA Studio", admin_email, generate_password_hash(admin_pwd), now))

    cur.execute("""
        INSERT INTO users (name, email, password_hash, role, cpf, phone, created_at)
        VALUES (?, ?, ?, 'cliente', '384.910.228-09', '(11) 99842-1104', ?);
    """, ("Sofia Alencar", client_email, generate_password_hash(client_pwd), now))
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

    # NOTA SOBRE IMAGENS:
    # As imagens abaixo apontam para ilustrações vetoriais locais em /static/img/products/
    # condizentes com cada peça. Para usar fotos reais próprias, substitua os caminhos abaixo.
    products_seed = [
        ("MV-LEG-01", "Legging Sculpt Seamless High-Waist",
         "Poliamida biodegradável com compressão arquitetônica sem costuras laterais e opacidade total.",
         "84% Poliamida Amni Soul Eco®, 16% Elastano Creora® • UV50+",
         "Modelagem Justa • Alta Compressão • Modelo veste P (1,76m)",
         "Calças & Leggings", "Feminino", 389.00, 329.00, 1, 1, 4.9,
         "/static/img/products/mv-leg-01-main.jpg",
         "/static/img/products/mv-leg-01-alt.svg",
         ["Sálvia", "Areia", "Preto Suave"]),

        ("MV-TOP-02", "Top Arquitetônico Assimétrico Pure",
         "Sustentação média com decote geométrico de um ombro e acabamento embutido para Pilates e Yoga.",
         "82% Poliamida Microfibra, 18% Elastano",
         "Modelagem Justa • Média Sustentação • Modelo veste P (1,76m)",
         "Tops & Camisetas", "Feminino", 269.00, None, 1, 1, 4.8,
         "/static/img/products/mv-top-02-main.jpg",
         "/static/img/products/mv-top-02-alt.svg",
         ["Areia", "Off-White", "Preto Suave"]),

        ("MV-OUT-03", "Jaqueta Corta-Vento Técnica Flow",
         "Camada externa ultraleve repelente à água com cortes a laser para ventilação estratégica nas costas.",
         "100% Poliamida Ripstop Ultraleve com DWR Ecológico",
         "Modelagem Regular • Ultraleve • Modelo veste G (1,85m)",
         "Casacos & Outerwear", "Masculino", 740.00, 649.00, 0, 1, 5.0,
         "/static/img/products/mv-out-03-main.jpg",
         "/static/img/products/mv-out-03-alt.svg",
         ["Grafite", "Areia", "Preto Suave"]),

        ("MV-TEE-04", "Camiseta Performance Modal Breath",
         "Blend de Modal botânico e poliamida térmica que regula a temperatura corporal durante treinos.",
         "65% Modal Lenzing™, 30% Poliamida, 5% Elastano",
         "Modelagem Regular • Toque Botânico • Modelo veste M (1,82m)",
         "Tops & Camisetas", "Masculino", 249.00, None, 1, 1, 4.9,
         "/static/img/products/mv-tee-04-main.jpg",
         "/static/img/products/mv-tee-04-alt.svg",
         ["Off-White", "Sálvia", "Grafite", "Preto Suave"]),

        ("MV-SHO-05", "Shorts Duplo Kinetic 2-em-1",
         "Shorts externo em tecido plano multidirecional com bermuda interna de compressão muscular.",
         "88% Poliéster Reciclado, 12% Elastano",
         "Modelagem Regular • Compressão Interna • Modelo veste M (1,82m)",
         "Calças & Leggings", "Masculino", 329.00, None, 0, 0, 4.7,
         "/static/img/products/mv-sho-05-main.jpg",
         "/static/img/products/mv-sho-05-alt.svg",
         ["Preto Suave", "Grafite", "Sálvia"]),

        ("MV-LNG-06", "Moletom Cropped Lounge Organic Fleece",
         "Moletom encorpado 420gsm em algodão orgânico peletizado com logo MOVA bordado em relevo tonal.",
         "100% Algodão Orgânico Certificado GOTS",
         "Modelagem Ampla • Algodão 420gsm • Modelo veste P (1,76m)",
         "Casacos & Outerwear", "Feminino", 520.00, 459.00, 0, 1, 4.9,
         "/static/img/products/mv-lng-06-main.jpg",
         "/static/img/products/mv-lng-06-alt.svg",
         ["Off-White", "Areia", "Sálvia"]),

        ("MV-MAC-07", "Macacão Unitard Ribbed Studio",
         "Peça única canelada com decote reto minimalista e costura anatômica que acompanha cada movimento.",
         "86% Poliamida Canelada, 14% Elastano",
         "Modelagem Justa • Média Compressão • Modelo veste P (1,76m)",
         "Conjuntos & Macacões", "Feminino", 489.00, None, 1, 0, 4.8,
         "/static/img/products/mv-mac-07-main.jpg",
         "/static/img/products/mv-mac-07-alt.svg",
         ["Sálvia", "Preto Suave"]),

        ("MV-CAL-08", "Calça Jogger Alfaiataria Tech",
         "Calça masculina com elasticidade 4-way, bolsos selados a laser e punho limpo para transição urbana.",
         "90% Poliamida Tecnológica, 10% Elastano",
         "Modelagem Regular • Elasticidade 4-Way • Modelo veste G (1,85m)",
         "Calças & Leggings", "Masculino", 449.00, 399.00, 1, 0, 4.8,
         "/static/img/products/mv-cal-08-main.jpg",
         "/static/img/products/mv-cal-08-alt.svg",
         ["Grafite", "Areia", "Preto Suave"]),

        ("MV-TOP-09", "Top Alta Sustentação Cross-Back",
         "Alças cruzadas nas costas com elástico interno embutido e bojo removível respirável.",
         "80% Poliamida High-Compression, 20% Elastano",
         "Modelagem Justa • Alta Sustentação • Modelo veste M (1,76m)",
         "Tops & Camisetas", "Feminino", 289.00, 249.00, 0, 1, 4.9,
         "/static/img/products/mv-top-09-main.jpg",
         "/static/img/products/mv-top-09-alt.svg",
         ["Preto Suave", "Sálvia", "Off-White"]),

        ("MV-REG-10", "Regata Seamless Mesh Runner",
         "Microperfurações a laser nas zonas de maior transpiração com acabamento termocolado sem atrito.",
         "92% Poliamida Ultraleve, 8% Elastano",
         "Modelagem Regular • Ultraventilada • Modelo veste M (1,82m)",
         "Tops & Camisetas", "Masculino", 219.00, None, 1, 0, 4.7,
         "/static/img/products/mv-reg-10-main.jpg",
         "/static/img/products/mv-reg-10-alt.svg",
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
