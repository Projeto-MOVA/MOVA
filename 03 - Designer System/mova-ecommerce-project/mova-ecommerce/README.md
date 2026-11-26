# MOVA — E-Commerce Fitness & Wellness (Versão Refatorada)

Refatoração do protótipo acadêmico `mova1.py` com separação de camadas (Python/Flask + SQLite, HTML5, CSS3 responsivo e JavaScript puro), foco em segurança, responsividade multi-breakpoint e painel administrativo com gráficos em SVG/JS puro.

---

## 1. Estrutura de Arquivos

```text
mova-ecommerce/
├── app.py                  # Servidor Flask, segurança, rotas JSON e regras de negócio
├── database.py             # Esquema SQLite relacional e seed inicial
├── requirements.txt        # Dependências Python
├── .env.example            # Modelo de variáveis de ambiente
├── README.md               # Documentação das mudanças, contratos e execução
├── templates/
│   └── index.html          # Template HTML5 semântico (sem scripts/handlers inline)
├── static/
│   ├── css/
│   │   └── styles.css      # Identidade visual MOVA e responsividade multi-breakpoint
│   └── js/
│       └── app.js          # SPA client-side, gráficos SVG puros, proteção XSS e CSRF
└── tests/
    └── test_mova.py        # Suíte pytest (segurança, RBAC, frete, cupons, SQLi, idempotência)
```

---

## 2. Resumo das Mudanças em Relação ao `mova1.py`

### Segurança
- **Chave secreta obrigatória (`MOVA_SECRET_KEY`)**: removido o fallback fixo (`mova-wellness-ads-secret-2026`). A aplicação falha explicitamente na inicialização (`RuntimeError`) se `MOVA_SECRET_KEY` não estiver definida.
- **Modo debug desligado por padrão**: `MOVA_DEBUG` é `false` por padrão, controlado via variável de ambiente.
- **Credenciais de demonstração fora do código-fonte**: removidas as senhas fixas (`admin123`, `cliente123`) de `database.py` e do front-end. As credenciais iniciais agora são lidas de `MOVA_ADMIN_EMAIL`/`MOVA_ADMIN_PASSWORD` e `MOVA_CLIENT_EMAIL`/`MOVA_CLIENT_PASSWORD`, ou geradas aleatoriamente com `secrets.token_urlsafe(12)` e impressas no console na primeira inicialização do banco.
- **Proteção CSRF**: token por sessão (`session["csrf_token"]`) validado com `hmac.compare_digest` em todas as requisições `POST`, `PUT`, `DELETE` e `PATCH` via cabeçalho `X-CSRF-Token` (ou campo `_csrf_token`).
- **Prevenção a XSS e sanitização**:
  - Back-end sanitiza caracteres de controle (`clean_text`) e valida URLs de imagem (`is_valid_image_url`).
  - Front-end aplica `escapeHtml()` em todas as renderizações dinâmicas e `textContent` em contadores e notificações (`#toast-banner`).
  - Removidos todos os handlers inline (`onclick`, `onsubmit`, `onerror`) em favor de delegação de eventos em `app.js`.
- **Cabeçalhos de segurança**: `Content-Security-Policy` (com `script-src 'self'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` e `Referrer-Policy: strict-origin-when-cross-origin`.
- **Bloqueio de tentativas de login**: após 5 falhas consecutivas em `/api/auth/login` para o mesmo `(IP, email)`, a conta/origem recebe bloqueio temporário de 5 minutos (`429 Too Many Requests`).
- **Consultas SQL parametrizadas**: busca e filtros em `/api/products` convertidos para cláusulas `WHERE` parametrizadas em SQLite.
- **Estoque atômico e idempotência**: baixa de estoque usa `UPDATE ... WHERE id = ? AND stock >= ?` e a chave `idempotency_key` retorna os dados reais do pedido já gravado em `orders`.

### UI/UX, Responsividade e Rodapé
- **Separação de estáticos**: CSS extraído para `static/css/styles.css` e JavaScript para `static/js/app.js`, mantendo rotas client-side e sacola em `localStorage` (`mova_cart_v1`).
- **Paleta equilibrada**: mantidos off-white (`#F7F6F2`), areia (`#EAE5DC`), grafite (`#2C2E2D`), Plus Jakarta Sans e Syne, ampliando o uso de verde-sálvia (`#7B8F7C` / `#5B6F5C`) em destaques, estados ativos, badges e botões.
- **Formulários e estados**: rótulos associados (`<label for="...">`), feedback padronizado de erro/sucesso, estado de carregamento visível e foco acessível.
- **Responsividade**: substituído o breakpoint único de `960px` por grid fluido com breakpoints em `480px`, `768px`, `1024px` e `1400px+`, além de menu drawer acessível no mobile (suporte a `Escape` e alvos de toque adequados).
- **Rodapé**: altura reduzida mantendo informações essenciais (marca, links rápidos, newsletter compacta e formas de pagamento) com acabamento em areia e verde-sálvia.
- **Imagens**: URLs do Unsplash ajustadas por categoria/peça em `database.py` (com comentários indicando onde trocar para fotos locais) e fallback SVG local automático via evento `error` em `app.js`.

### Painel Administrativo (Dashboard)
- Sidebar escura preservada com estados ativos visíveis e adaptação para telas menores.
- **Gráficos em JavaScript + SVG puro** alimentados pelos dados de `/api/admin/overview`:
  1. **Vendas ao longo do tempo (31 dias)** — gráfico de barras SVG (`daily_earnings`).
  2. **Pedidos por status** — barras proporcionais a partir de `kpis.status_counts`.
  3. **Produtos mais vendidos** — tabela de destaque (`top_selling`).
  4. **Evolução de estoque** — movimentações recentes (entradas e saídas) a partir de `stock_movements`, além de alertas de estoque baixo com reposição rápida.
- **Origem dos números fixos de demonstração**: preservados do `mova1.py` original em `api_admin_overview()` (`app.py`) e sinalizados tanto no código quanto na interface:
  - Soma de linha de base histórica nos KPIs (`+ 18450.00` no faturamento total, `+ 12950.00` no online, `+ 5500.00` no físico e `+ 38` pedidos no cálculo do ticket médio).
  - Primeiros 30 dias do array `daily_earnings` são valores fixos de demonstração; o 31º dia soma `total_revenue + 1850`.

---

## 3. Contratos das Rotas JSON e Banco de Dados

### Banco SQLite (`database.py`)
Todos os nomes de **tabelas e colunas** do `mova1.py` original foram **mantidos integralmente** (`users`, `addresses`, `products`, `product_variants`, `favorites`, `reviews`, `coupons`, `orders`, `order_items`, `stock_movements`, `processed_transactions`).

### Rotas JSON (`app.py`)
Todas as rotas originais foram mantidas nos mesmos caminhos e formatos, com as seguintes **adições retrocompatíveis** para suportar CSRF e retorno de ID:
- **`GET /api/session`**, **`POST /api/auth/login`**, **`POST /api/auth/register`**, **`POST /api/auth/logout`**:
  - Adicionado o campo `"csrf_token": "<token>"` no JSON de resposta.
- **`POST /api/admin/products`**:
  - Adicionado o campo `"id": <int>` (ID do produto recém-criado) junto a `"message"`.
- **Cabeçalho obrigatório em mutações (`POST`, `PUT`, `DELETE`, `PATCH`)**:
  - Enviar `X-CSRF-Token: <csrf_token>` (ou `_csrf_token` no corpo JSON). Requisições sem token válido retornam `403`.

Regras preservadas:
- **Frete**: `>= R$ 450,00` ou `Retirada na Loja (Grátis)` = `R$ 0,00`; `Same-Day Express` = `R$ 35,00`; CEP iniciado em `0` ou `1` = `R$ 19,90`; demais CEPs = `R$ 29,90`.
- **PIX**: 5% de desconto sobre `(subtotal com cupom + frete)`.
- **Cupons**: `MOVA10` (10%) e `BEMVINDO15` (15%) validados no servidor.

---

## 4. Como Rodar a Aplicação e os Testes

### 1. Instalar dependências
```bash
pip install -r requirements.txt
```

### 2. Configurar variáveis de ambiente
Copie `.env.example` e defina ao menos `MOVA_SECRET_KEY` (e opcionalmente as credenciais iniciais de seed).

**PowerShell (Windows):**
```powershell
$env:MOVA_SECRET_KEY = "minha-chave-secreta-mova-2026"
$env:MOVA_ADMIN_PASSWORD = "AdminPassword#2026"
$env:MOVA_CLIENT_PASSWORD = "ClientPassword#2026"
python app.py
```

**Bash (Linux/macOS):**
```bash
export MOVA_SECRET_KEY="minha-chave-secreta-mova-2026"
export MOVA_ADMIN_PASSWORD="AdminPassword#2026"
export MOVA_CLIENT_PASSWORD="ClientPassword#2026"
python app.py
```

Acesse: `http://127.0.0.1:5000`

### 3. Executar os testes automatizados (`pytest`)
```bash
pytest -v
```
