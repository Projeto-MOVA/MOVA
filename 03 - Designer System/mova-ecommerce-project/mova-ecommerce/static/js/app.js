'use strict';

const APP_STATE = {
  route: 'home',
  user: null,
  favorites: [],
  cart: JSON.parse(localStorage.getItem('mova_cart_v1') || '[]'),
  couponCode: '',
  shippingMethod: 'Transportadora Expressa',
  cep: '01424-001',
  catalogFilters: {
    page: 1,
    per_page: 6,
    gender: 'Todos',
    category: 'Todos',
    color: 'Todas',
    size: 'Todos',
    max_price: 1000,
    search: '',
    sort: 'featured',
    onlyNew: false,
    onlyPromo: false,
  },
  selectedProductId: 1,
  currentProductData: null,
  pdpColor: '',
  pdpSize: '',
  pdpQty: 1,
  pdpActiveImg: 0,
  checkoutStep: 1,
  selectedAddressText: 'Alameda Lorena, 1420 - Apto 82, São Paulo - SP (CEP 01424-001)',
  selectedPayment: 'Cartão de Crédito (6x sem juros)',
  lastOrderResult: null,
  customerTab: 'orders',
  adminSection: 'dashboard',
  editingProduct: null,
  isSubmitting: false,
  authMode: 'login',
  csrfToken: document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '',
};

function escapeHtml(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatBRL(val) {
  return Number(val || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

function fallbackSvg(title) {
  const safeTitle = escapeHtml((title || 'FITNESS').toUpperCase());
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="600" height="800" viewBox="0 0 600 800"><rect width="600" height="800" fill="#EAE5DC"/><rect x="24" y="24" width="552" height="752" fill="none" stroke="#7B8F7C" stroke-width="2"/><text x="300" y="385" font-family="sans-serif" font-size="24" font-weight="700" letter-spacing="6" fill="#161717" text-anchor="middle">MOVA</text><text x="300" y="420" font-family="sans-serif" font-size="12" letter-spacing="3" fill="#5B6F5C" text-anchor="middle">${safeTitle}</text></svg>`;
  return 'data:image/svg+xml;charset=UTF-8,' + encodeURIComponent(svg);
}

function showToast(msg, type = 'success') {
  const el = document.getElementById('toast-banner');
  el.textContent = msg;
  el.className = type === 'error' ? 'is-error' : 'is-success';
  el.hidden = false;
  clearTimeout(window._movaToastTimer);
  window._movaToastTimer = setTimeout(() => {
    el.hidden = true;
  }, 3600);
}

async function apiFetch(url, options = {}) {
  const method = (options.method || 'GET').toUpperCase();
  const headers = new Headers(options.headers || {});
  if (['POST', 'PUT', 'DELETE', 'PATCH'].includes(method)) {
    headers.set('X-CSRF-Token', APP_STATE.csrfToken);
  }
  const response = await fetch(url, { ...options, method, headers });
  const data = await response.json().catch(() => ({}));
  if (data && data.csrf_token) {
    APP_STATE.csrfToken = data.csrf_token;
  }
  return { ok: response.ok, status: response.status, data };
}

function saveCartStorage() {
  localStorage.setItem('mova_cart_v1', JSON.stringify(APP_STATE.cart));
  const count = APP_STATE.cart.reduce((sum, it) => sum + Number(it.quantity || 0), 0);
  const badge = document.getElementById('nav-cart-count');
  if (badge) badge.textContent = String(count);
}

async function syncSession() {
  const { data } = await apiFetch('/api/session');
  APP_STATE.user = data.user || null;
  APP_STATE.favorites = data.favorites || [];
  updateHeaderAuthUI();
}

function updateHeaderAuthUI() {
  const favCountEl = document.getElementById('nav-fav-count');
  if (favCountEl) favCountEl.textContent = String(APP_STATE.favorites.length);
  saveCartStorage();

  const slot = document.getElementById('nav-auth-slot');
  if (!slot) return;

  if (!APP_STATE.user) {
    slot.innerHTML = `<button type="button" data-action="open-auth" class="btn-primary">Entrar</button>`;
  } else if (APP_STATE.user.role === 'admin') {
    slot.innerHTML = `
      <div class="header-auth-group">
        <button type="button" data-nav="admin" class="btn-sage">Painel Admin</button>
        <button type="button" data-action="logout" class="icon-btn">Sair</button>
      </div>`;
  } else {
    const firstName = escapeHtml((APP_STATE.user.name || 'Cliente').split(' ')[0]);
    slot.innerHTML = `
      <div class="header-auth-group">
        <button type="button" data-nav="customer" class="btn-outline">Olá, ${firstName}</button>
        <button type="button" data-action="logout" class="icon-btn">Sair</button>
      </div>`;
  }
}

function setActiveNavHighlight() {
  document.querySelectorAll('.main-nav button').forEach((btn) => {
    const nav = btn.getAttribute('data-nav');
    const gender = btn.getAttribute('data-gender');
    const onlyNew = btn.getAttribute('data-only-new') === '1';
    const onlyPromo = btn.getAttribute('data-only-promo') === '1';
    let active = false;
    if (APP_STATE.route === 'home' && nav === 'home') active = true;
    if (APP_STATE.route === 'catalog' && nav === 'catalog') {
      const f = APP_STATE.catalogFilters;
      if (onlyNew && f.onlyNew) active = true;
      else if (onlyPromo && f.onlyPromo) active = true;
      else if (gender && !f.onlyNew && !f.onlyPromo && f.gender === gender) active = true;
    }
    btn.classList.toggle('is-active', active);
  });
}

function closeMobileDrawer() {
  const drawer = document.getElementById('mobile-nav-drawer');
  const toggle = document.getElementById('mobile-menu-toggle');
  if (drawer && toggle) {
    drawer.hidden = true;
    toggle.setAttribute('aria-expanded', 'false');
  }
}

function openAuthModal(mode = 'login') {
  switchAuthMode(mode);
  const errBox = document.getElementById('auth-error-box');
  if (errBox) {
    errBox.hidden = true;
    errBox.textContent = '';
  }
  const modal = document.getElementById('auth-modal');
  if (modal) modal.hidden = false;
}

function closeAuthModal() {
  const modal = document.getElementById('auth-modal');
  if (modal) modal.hidden = true;
}

function switchAuthMode(mode) {
  APP_STATE.authMode = mode;
  const regFields = document.getElementById('register-only-fields');
  const titleEl = document.getElementById('auth-modal-title');
  const loginTab = document.getElementById('tab-login-btn');
  const regTab = document.getElementById('tab-register-btn');
  if (regFields) regFields.hidden = mode !== 'register';
  if (titleEl) titleEl.textContent = mode === 'register' ? 'Criar Conta Cliente' : 'Entrar na MOVA';
  if (loginTab) loginTab.classList.toggle('active', mode === 'login');
  if (regTab) regTab.classList.toggle('active', mode === 'register');
}

function navigate(route, params = {}) {
  closeMobileDrawer();
  APP_STATE.route = route;
  if (route === 'catalog') {
    APP_STATE.catalogFilters = {
      ...APP_STATE.catalogFilters,
      page: 1,
      gender: params.gender !== undefined ? params.gender : APP_STATE.catalogFilters.gender,
      category: params.category !== undefined ? params.category : APP_STATE.catalogFilters.category,
      onlyNew: params.onlyNew !== undefined ? params.onlyNew : false,
      onlyPromo: params.onlyPromo !== undefined ? params.onlyPromo : false,
    };
  }
  if (route === 'product' && params.id) {
    APP_STATE.selectedProductId = Number(params.id);
    APP_STATE.currentProductData = null;
    APP_STATE.pdpColor = '';
    APP_STATE.pdpSize = '';
    APP_STATE.pdpQty = 1;
    APP_STATE.pdpActiveImg = 0;
  }
  window.scrollTo({ top: 0, behavior: 'auto' });
  renderCurrentRoute();
}

async function renderCurrentRoute() {
  setActiveNavHighlight();
  const container = document.getElementById('app-content');
  if (!container) return;
  if (!container.innerHTML.trim()) {
    container.innerHTML = `<div class="loading-box" role="status">Carregando MOVA...</div>`;
  }

  try {
    let html = '';
    if (APP_STATE.route === 'home') html = await viewHome();
    else if (APP_STATE.route === 'catalog') html = await viewCatalog();
    else if (APP_STATE.route === 'product') html = await viewProductDetail();
    else if (APP_STATE.route === 'cart') html = await viewCart();
    else if (APP_STATE.route === 'checkout') html = await viewCheckout();
    else if (APP_STATE.route === 'customer') html = await viewCustomerArea();
    else if (APP_STATE.route === 'admin') html = await viewAdminPanel();
    container.innerHTML = html;
  } catch (err) {
    container.innerHTML = `
      <div class="container section-pad">
        <div class="alert-banner error" role="alert">Não foi possível carregar esta seção. Tente novamente.</div>
      </div>`;
  }
}

function renderProductCardHTML(p) {
  const isFav = APP_STATE.favorites.includes(p.id);
  const hasPromo = p.promo_price !== null && p.promo_price < p.price;
  const finalPrice = hasPromo ? p.promo_price : p.price;
  const safeName = escapeHtml(p.name);
  const safeGender = escapeHtml(p.gender);
  const safeCat = escapeHtml(p.category);
  const safeImg = escapeHtml(p.image_main);

  return `
    <article class="product-card">
      <div class="product-thumb">
        <img src="${safeImg}" alt="${safeName}" data-fallback-title="${safeCat}" data-nav="product" data-id="${p.id}" />
        <div class="card-badges">
          ${p.is_new ? '<span class="tag-badge tag-new">Novo</span>' : ''}
          ${hasPromo ? '<span class="tag-badge tag-promo">Oferta</span>' : ''}
          ${p.is_best_seller ? '<span class="tag-badge tag-best">Destaque</span>' : ''}
        </div>
        <button type="button" data-action="toggle-fav" data-id="${p.id}" class="fav-btn ${isFav ? 'active' : ''}" title="Favoritar" aria-label="Favoritar ${safeName}">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="${isFav ? '#E11D48' : 'none'}" stroke="${isFav ? '#E11D48' : 'currentColor'}" stroke-width="1.8" aria-hidden="true">
            <path d="M12 20.5s-7.5-4.8-7.5-10.2A4.3 4.3 0 018.8 6c1.5 0 2.6.8 3.2 1.8.6-1 1.7-1.8 3.2-1.8a4.3 4.3 0 014.3 4.3c0 5.4-7.5 10.2-7.5 10.2z"/>
          </svg>
        </button>
      </div>
      <span class="product-meta">${safeGender} • ${safeCat}</span>
      <button type="button" data-nav="product" data-id="${p.id}" class="product-title-btn">${safeName}</button>
      <div style="display:flex;align-items:baseline;gap:8px;">
        <strong style="font-size:14px;color:var(--ink);">${formatBRL(finalPrice)}</strong>
        ${hasPromo ? `<span style="font-size:12px;color:var(--muted);text-decoration:line-through;">${formatBRL(p.price)}</span>` : ''}
      </div>
      <p style="font-size:11px;color:var(--sage-dark);margin-top:3px;">${formatBRL(finalPrice * 0.95)} no PIX • ou 6x sem juros</p>
    </article>
  `;
}

// -----------------------------------------------------------------------------
// HOME
// -----------------------------------------------------------------------------
async function viewHome() {
  const { data } = await apiFetch('/api/products?per_page=8');
  const items = data.items || [];
  const bestSellers = items.slice(0, 4);
  const promoItems = items.filter((p) => p.promo_price !== null).slice(0, 4);

  return `
    <section class="hero-grid">
      <div class="hero-copy">
        <div>
          <span class="eyebrow">Coleção 2026 • Studio &amp; Urban</span>
          <h1 class="display-title hero-title">Movimento em estado puro.</h1>
          <p class="hero-subtitle">
            Engenharia têxtil biodegradável e alfaiataria esportiva pensadas para o equilíbrio entre treino, wellness e rotina urbana.
          </p>
        </div>
        <div class="hero-cta-row">
          <button type="button" data-nav="catalog" data-only-new="1" class="btn-primary">Ver Lançamentos</button>
          <button type="button" data-nav="catalog" data-gender="Todos" class="btn-outline">Catálogo Completo</button>
        </div>
      </div>
      <div class="hero-media">
        <img src="/static/img/products/mv-leg-01-main.jpg" alt="Campanha MOVA Wellness" data-fallback-title="MOVA 2026" />
      </div>
    </section>

    <section class="container section-pad">
      <div class="universe-grid">
        <button type="button" data-nav="catalog" data-gender="Feminino" class="universe-card">
          <img src="/static/img/products/mv-top-02-main.jpg" alt="Coleção Feminina" data-fallback-title="FEMININO" />
          <div class="universe-label">
            <span class="eyebrow">Universo</span>
            <h2 class="display-title" style="font-size:20px;margin-top:2px;">Coleção Feminina →</h2>
          </div>
        </button>
        <button type="button" data-nav="catalog" data-gender="Masculino" class="universe-card">
          <img src="/static/img/products/mv-out-03-main.jpg" alt="Coleção Masculina" data-fallback-title="MASCULINO" />
          <div class="universe-label">
            <span class="eyebrow">Universo</span>
            <h2 class="display-title" style="font-size:20px;margin-top:2px;">Coleção Masculina →</h2>
          </div>
        </button>
      </div>
    </section>

    <section class="container section-pad" style="padding-top:12px;">
      <div class="section-header">
        <div>
          <span class="eyebrow">Curadoria MOVA</span>
          <h2 class="display-title" style="font-size:26px;margin-top:4px;">Mais Vendidos</h2>
        </div>
        <button type="button" data-nav="catalog" data-gender="Todos" class="btn-outline">Ver Todos</button>
      </div>
      <div class="products-grid">${bestSellers.map(renderProductCardHTML).join('')}</div>
    </section>

    <section class="promo-band">
      <div class="container">
        <div class="section-header">
          <div>
            <span class="eyebrow">Oportunidades</span>
            <h2 class="display-title" style="font-size:26px;margin-top:4px;">Seleção em Promoção</h2>
          </div>
          <button type="button" data-nav="catalog" data-only-promo="1" class="btn-sage">Ver Ofertas</button>
        </div>
        <div class="products-grid">${promoItems.map(renderProductCardHTML).join('')}</div>
      </div>
    </section>
  `;
}

// -----------------------------------------------------------------------------
// CATÁLOGO
// -----------------------------------------------------------------------------
async function viewCatalog() {
  const f = APP_STATE.catalogFilters;
  const qs = new URLSearchParams({
    page: f.page,
    per_page: f.per_page,
    gender: f.gender,
    category: f.category,
    color: f.color,
    size: f.size,
    max_price: f.max_price,
    search: f.search,
    sort: f.sort,
    only_new: f.onlyNew ? '1' : '0',
    only_promo: f.onlyPromo ? '1' : '0',
  });
  const { data } = await apiFetch(`/api/products?${qs.toString()}`);
  const items = data.items || [];
  const pagination = data.pagination || { page: 1, total_items: 0, total_pages: 1 };

  const titleText = f.onlyNew
    ? 'Lançamentos 2026'
    : f.onlyPromo
    ? 'Promoções Especiais'
    : f.gender !== 'Todos'
    ? `Coleção ${escapeHtml(f.gender)}`
    : 'Todas as Peças';

  return `
    <div class="container">
      <div class="section-header" style="padding-top:32px;margin-bottom:0;">
        <div>
          <span class="eyebrow">Catálogo Paginado (${pagination.total_items} peças)</span>
          <h1 class="display-title" style="font-size:30px;margin-top:6px;">${titleText}</h1>
        </div>
        <div style="display:flex;align-items:center;gap:10px;">
          <label for="catalog-sort-select" style="font-size:11px;color:var(--muted);font-weight:600;">Ordenar:</label>
          <select id="catalog-sort-select" data-filter-select="sort" style="padding:9px 12px;border:1px solid var(--border);background:var(--white);font-size:12px;">
            <option value="featured" ${f.sort === 'featured' ? 'selected' : ''}>Mais Vendidos</option>
            <option value="newest" ${f.sort === 'newest' ? 'selected' : ''}>Novidades</option>
            <option value="price-asc" ${f.sort === 'price-asc' ? 'selected' : ''}>Menor Preço</option>
            <option value="price-desc" ${f.sort === 'price-desc' ? 'selected' : ''}>Maior Preço</option>
          </select>
        </div>
      </div>

      <div class="catalog-layout">
        <aside class="filter-sidebar" aria-label="Filtros do Catálogo">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong style="font-size:11px;letter-spacing:0.16em;text-transform:uppercase;">Filtros</strong>
            <button type="button" data-action="reset-filters" style="background:none;border:none;font-size:11px;text-decoration:underline;color:var(--sage-dark);font-weight:600;">Limpar tudo</button>
          </div>

          <div class="filter-group">
            <h4>Gênero</h4>
            <div class="chip-row">
              ${['Todos', 'Feminino', 'Masculino']
                .map((g) => `<button type="button" data-filter-key="gender" data-filter-val="${g}" class="chip ${f.gender === g ? 'active' : ''}">${g}</button>`)
                .join('')}
            </div>
          </div>

          <div class="filter-group">
            <h4>Categoria</h4>
            <div class="chip-row">
              ${['Todos', 'Tops & Camisetas', 'Calças & Leggings', 'Casacos & Outerwear', 'Conjuntos & Macacões']
                .map((c) => `<button type="button" data-filter-key="category" data-filter-val="${escapeHtml(c)}" class="chip ${f.category === c ? 'active' : ''}">${escapeHtml(c)}</button>`)
                .join('')}
            </div>
          </div>

          <div class="filter-group">
            <h4>Tamanho com Estoque</h4>
            <div class="chip-row">
              ${['Todos', 'PP', 'P', 'M', 'G', 'GG']
                .map((s) => `<button type="button" data-filter-key="size" data-filter-val="${s}" class="chip ${f.size === s ? 'active' : ''}">${s}</button>`)
                .join('')}
            </div>
          </div>

          <div class="filter-group">
            <h4>Cor</h4>
            <div class="chip-row">
              ${['Todas', 'Sálvia', 'Areia', 'Off-White', 'Grafite', 'Preto Suave']
                .map((col) => `<button type="button" data-filter-key="color" data-filter-val="${escapeHtml(col)}" class="chip ${f.color === col ? 'active' : ''}">${escapeHtml(col)}</button>`)
                .join('')}
            </div>
          </div>

          <div class="filter-group">
            <label for="filter-max-price" style="font-size:10px;letter-spacing:0.18em;text-transform:uppercase;color:var(--muted);display:block;margin-bottom:8px;font-weight:700;">
              Preço Máximo: ${formatBRL(f.max_price)}
            </label>
            <input id="filter-max-price" type="range" min="200" max="1000" step="50" value="${f.max_price}" data-filter-range="max_price" style="width:100%;accent-color:var(--sage-dark);" />
          </div>
        </aside>

        <div>
          ${
            items.length === 0
              ? `
            <div class="panel-box" style="padding:48px;text-align:center;">
              <p style="font-size:14px;color:var(--muted);margin-bottom:16px;">Nenhuma peça encontrada para esta combinação de filtros.</p>
              <button type="button" data-action="reset-filters" class="btn-primary">Resetar Filtros</button>
            </div>`
              : `<div class="products-grid">${items.map(renderProductCardHTML).join('')}</div>`
          }

          <nav class="pagination-bar" aria-label="Paginação do Catálogo">
            <button type="button" ${pagination.page <= 1 ? 'disabled' : ''} data-filter-key="page" data-filter-val="${pagination.page - 1}" class="chip">← Anterior</button>
            ${Array.from({ length: pagination.total_pages }, (_, idx) => idx + 1)
              .map((pg) => `<button type="button" data-filter-key="page" data-filter-val="${pg}" class="chip ${pg === pagination.page ? 'active' : ''}">${pg}</button>`)
              .join('')}
            <button type="button" ${pagination.page >= pagination.total_pages ? 'disabled' : ''} data-filter-key="page" data-filter-val="${pagination.page + 1}" class="chip">Próxima →</button>
          </nav>
        </div>
      </div>
    </div>
  `;
}

// -----------------------------------------------------------------------------
// PÁGINA DE DETALHES DO PRODUTO (PDP)
// -----------------------------------------------------------------------------
async function viewProductDetail() {
  let data = APP_STATE.currentProductData;
  if (!data || !data.product || data.product.id !== APP_STATE.selectedProductId) {
    const res = await apiFetch(`/api/products/${APP_STATE.selectedProductId}`);
    if (!res.ok || !res.data.product) {
      return `<div class="container section-pad"><div class="alert-banner error">Produto não encontrado.</div></div>`;
    }
    data = res.data;
    APP_STATE.currentProductData = data;
  }
  const { product, reviews, related } = data;

  if (!APP_STATE.pdpColor || !product.colors.includes(APP_STATE.pdpColor)) {
    APP_STATE.pdpColor = product.colors[0];
  }
  if (!APP_STATE.pdpSize) {
    const firstAvail = product.variants.find((v) => v.color === APP_STATE.pdpColor && v.stock > 0);
    APP_STATE.pdpSize = firstAvail ? firstAvail.size : 'M';
  }

  const activeVariant = product.variants.find((v) => v.color === APP_STATE.pdpColor && v.size === APP_STATE.pdpSize);
  const stockAvail = activeVariant ? activeVariant.stock : 0;
  const gallery = [product.image_main, product.image_alt];
  const hasPromo = product.promo_price !== null && product.promo_price < product.price;

  return `
    <div class="container section-pad">
      <nav aria-label="Breadcrumb" style="font-size:11px;color:var(--muted);margin-bottom:22px;">
        <a href="#home" data-nav="home" style="color:var(--muted);text-decoration:none;">Início</a> /
        <a href="#catalog" data-nav="catalog" style="color:var(--muted);text-decoration:none;">${escapeHtml(product.gender)}</a> /
        <strong style="color:var(--ink);">${escapeHtml(product.name)}</strong>
      </nav>

      <div class="two-col-grid">
        <div>
          <div class="pdp-main-frame">
            <img src="${escapeHtml(gallery[APP_STATE.pdpActiveImg] || gallery[0])}" alt="${escapeHtml(product.name)}" data-fallback-title="${escapeHtml(product.category)}" />
          </div>
          <div class="pdp-thumbs">
            ${gallery
              .map(
                (img, idx) => `
              <button type="button" data-action="pdp-img" data-val="${idx}" class="pdp-thumb-btn ${APP_STATE.pdpActiveImg === idx ? 'active' : ''}" aria-label="Ver imagem ${idx + 1}">
                <img src="${escapeHtml(img)}" alt="Ângulo ${idx + 1}" data-fallback-title="MOVA" />
              </button>`
              )
              .join('')}
          </div>
        </div>

        <div style="display:flex;flex-direction:column;gap:18px;">
          <div>
            <span class="eyebrow">${escapeHtml(product.gender)} • ${escapeHtml(product.category)} • SKU ${escapeHtml(product.sku_prefix)}</span>
            <h1 class="display-title" style="font-size:28px;margin:8px 0;">${escapeHtml(product.name)}</h1>
            <div style="display:flex;align-items:baseline;gap:12px;">
              <strong style="font-size:22px;color:var(--ink);">${formatBRL(product.effective_price)}</strong>
              ${hasPromo ? `<span style="font-size:14px;color:var(--muted);text-decoration:line-through;">${formatBRL(product.price)}</span>` : ''}
            </div>
            <p style="font-size:12px;color:var(--sage-dark);margin-top:4px;font-weight:600;">
              ${formatBRL(product.effective_price * 0.95)} à vista no PIX (5% OFF) • Boleto ou até 6x de ${formatBRL(product.effective_price / 6)} sem juros
            </p>
          </div>

          <p style="font-size:13.5px;line-height:1.7;color:var(--graphite);">${escapeHtml(product.description)}</p>

          <div>
            <span style="display:block;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.14em;margin-bottom:8px;">Cor: ${escapeHtml(APP_STATE.pdpColor)}</span>
            <div class="chip-row">
              ${product.colors
                .map((c) => `<button type="button" data-action="pdp-color" data-val="${escapeHtml(c)}" class="chip ${APP_STATE.pdpColor === c ? 'active' : ''}">${escapeHtml(c)}</button>`)
                .join('')}
            </div>
          </div>

          <div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
              <span style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.14em;">Tamanho: ${escapeHtml(APP_STATE.pdpSize)}</span>
              <button type="button" data-action="open-size-modal" style="background:none;border:none;font-size:11px;text-decoration:underline;color:var(--sage-dark);font-weight:600;">Guia de Medidas</button>
            </div>
            <div class="chip-row">
              ${product.sizes
                .map((sz) => {
                  const v = product.variants.find((item) => item.color === APP_STATE.pdpColor && item.size === sz);
                  const out = !v || v.stock <= 0;
                  return `<button type="button" ${out ? 'disabled' : `data-action="pdp-size" data-val="${sz}"`} class="chip ${APP_STATE.pdpSize === sz && !out ? 'active' : ''}" style="${out ? 'text-decoration:line-through;' : ''}">${sz}</button>`;
                })
                .join('')}
            </div>
            <p style="font-size:11.5px;margin-top:8px;color:${stockAvail > 0 ? 'var(--sage-dark)' : 'var(--danger)'};font-weight:600;">
              ${stockAvail > 0 ? `● Disponível em estoque (${stockAvail} unidades nesta combinação)` : '● Combinação esgotada no momento'}
            </p>
          </div>

          <div class="pdp-actions-row">
            <div class="qty-stepper">
              <button type="button" data-action="pdp-qty" data-val="-1" aria-label="Diminuir quantidade">−</button>
              <span>${APP_STATE.pdpQty}</span>
              <button type="button" data-action="pdp-qty" data-val="1" data-max="${Math.max(1, stockAvail)}" aria-label="Aumentar quantidade">+</button>
            </div>
            <button type="button" ${stockAvail <= 0 ? 'disabled' : ''} data-action="add-to-cart" data-id="${product.id}" data-name="${escapeHtml(product.name)}" class="btn-primary" style="flex:1;">
              ${stockAvail <= 0 ? 'Indisponível' : 'Adicionar ao Carrinho'}
            </button>
          </div>

          <div class="summary-box" style="font-size:12px;line-height:1.6;">
            <p><strong>Composição:</strong> ${escapeHtml(product.fabric_info)}</p>
            <p><strong>Caimento:</strong> ${escapeHtml(product.fit_info)}</p>
            <p><strong>Entrega &amp; Troca:</strong> Frete Cortesia acima de R$ 450 • Primeira troca gratuita em até 7 dias.</p>
          </div>
        </div>
      </div>

      <div style="margin-top:48px;padding-top:32px;border-top:1px solid var(--border);">
        <h2 class="display-title" style="font-size:20px;margin-bottom:16px;">Avaliações de Clientes (${reviews.length})</h2>
        <div style="display:grid;gap:12px;">
          ${reviews
            .map(
              (r) => `
            <div class="panel-box" style="padding:16px;">
              <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:6px;flex-wrap:wrap;gap:6px;">
                <strong>${escapeHtml(r.author_name)} • ${'★'.repeat(Math.min(5, Math.max(1, Number(r.rating || 5))))} <span style="font-weight:400;color:var(--muted);">(Tam. ${escapeHtml(r.size_bought)})</span></strong>
                <span style="color:var(--muted);">${escapeHtml(r.created_at)}</span>
              </div>
              <p style="font-size:13px;color:var(--graphite);">${escapeHtml(r.comment)}</p>
            </div>`
            )
            .join('')}
        </div>
      </div>

      <div style="margin-top:48px;padding-top:32px;border-top:1px solid var(--border);">
        <h2 class="display-title" style="font-size:22px;margin-bottom:22px;">Produtos Semelhantes</h2>
        <div class="products-grid">${related.map(renderProductCardHTML).join('')}</div>
      </div>
    </div>
  `;
}

// -----------------------------------------------------------------------------
// CARRINHO
// -----------------------------------------------------------------------------
async function viewCart() {
  if (APP_STATE.cart.length === 0) {
    return `
      <div class="container section-pad" style="text-align:center;">
        <h1 class="display-title" style="font-size:28px;margin-bottom:12px;">Sua sacola está vazia</h1>
        <p style="font-size:13px;color:var(--muted);margin-bottom:24px;">Explore nossas coleções femininas e masculinas de performance.</p>
        <button type="button" data-nav="catalog" class="btn-primary">Explorar Catálogo</button>
      </div>`;
  }

  const { data: summary } = await apiFetch('/api/cart/calculate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      items: APP_STATE.cart,
      coupon_code: APP_STATE.couponCode,
      shipping_method: APP_STATE.shippingMethod,
      cep: APP_STATE.cep,
    }),
  });

  return `
    <div class="container section-pad">
      <h1 class="display-title" style="font-size:30px;padding-bottom:18px;border-bottom:1px solid var(--border);margin-bottom:28px;">Carrinho de Compras</h1>
      <div class="two-col-grid">
        <div style="display:flex;flex-direction:column;gap:14px;">
          ${(summary.items || [])
            .map(
              (it, idx) => `
            <div class="panel-box" style="display:flex;gap:16px;padding:16px;">
              <img src="${escapeHtml(it.image_main)}" alt="${escapeHtml(it.name)}" data-fallback-title="MOVA" style="width:84px;height:108px;object-fit:cover;background:var(--bg-sand);" />
              <div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;">
                <div>
                  <strong style="font-size:14px;color:var(--ink);">${escapeHtml(it.name)}</strong>
                  <p style="font-size:12px;color:var(--muted);margin-top:4px;">Cor: ${escapeHtml(it.color)} • Tamanho: ${escapeHtml(it.size)}</p>
                </div>
                <div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px;">
                  <div style="display:inline-flex;border:1px solid var(--border);">
                    <button type="button" data-action="cart-qty" data-idx="${idx}" data-delta="-1" aria-label="Remover 1 unidade" style="border:none;background:none;padding:6px 12px;">−</button>
                    <span style="padding:6px 12px;font-size:12px;font-weight:600;">${it.quantity}</span>
                    <button type="button" data-action="cart-qty" data-idx="${idx}" data-delta="1" aria-label="Adicionar 1 unidade" style="border:none;background:none;padding:6px 12px;">+</button>
                  </div>
                  <strong style="font-size:14px;">${formatBRL(it.line_total)}</strong>
                </div>
              </div>
            </div>`
            )
            .join('')}
        </div>

        <div class="summary-box">
          <h2 class="eyebrow" style="margin-bottom:16px;">Resumo &amp; Regras de Negócio (Servidor)</h2>

          <div class="form-field">
            <label for="cart-coupon-field">Cupom de Desconto (MOVA10 ou BEMVINDO15)</label>
            <div style="display:flex;gap:8px;">
              <input id="cart-coupon-field" type="text" value="${escapeHtml(APP_STATE.couponCode)}" placeholder="Digite o cupom" style="text-transform:uppercase;" />
              <button type="button" data-action="apply-coupon" class="btn-outline">Aplicar</button>
            </div>
            ${
              summary.coupon_message
                ? `<p style="font-size:11.5px;margin-top:6px;color:${summary.coupon_valid ? 'var(--sage-dark)' : 'var(--danger)'};font-weight:600;">${escapeHtml(summary.coupon_message)}</p>`
                : ''
            }
          </div>

          <div class="form-field">
            <label for="cart-cep-field">Simulação de Frete (CEP + Modalidade)</label>
            <div style="display:flex;gap:8px;margin-bottom:8px;">
              <input id="cart-cep-field" type="text" value="${escapeHtml(APP_STATE.cep)}" placeholder="01424-001" />
              <button type="button" data-action="calc-cep" class="btn-outline">Calcular</button>
            </div>
            <label for="cart-shipping-select" class="sr-only">Modalidade de Envio</label>
            <select id="cart-shipping-select" data-action="change-shipping">
              ${['Transportadora Expressa', 'Retirada na Loja (Grátis)', 'Same-Day Express']
                .map((m) => `<option value="${m}" ${APP_STATE.shippingMethod === m ? 'selected' : ''}>${m}</option>`)
                .join('')}
            </select>
          </div>

          <div style="border-top:1px solid var(--border);padding-top:14px;margin-top:14px;display:flex;flex-direction:column;gap:8px;font-size:13px;">
            <div style="display:flex;justify-content:space-between;"><span>Subtotal</span><span>${formatBRL(summary.subtotal)}</span></div>
            ${summary.discount_amount > 0 ? `<div style="display:flex;justify-content:space-between;color:var(--sage-dark);font-weight:600;"><span>Desconto Cupom</span><span>- ${formatBRL(summary.discount_amount)}</span></div>` : ''}
            <div style="display:flex;justify-content:space-between;"><span>Frete</span><span>${summary.shipping_cost === 0 ? 'Cortesia' : formatBRL(summary.shipping_cost)}</span></div>
            <div style="display:flex;justify-content:space-between;font-size:16px;font-weight:700;color:var(--ink);border-top:1px solid var(--border);padding-top:10px;margin-top:4px;">
              <span>Total</span><span>${formatBRL(summary.total)}</span>
            </div>
          </div>

          <button type="button" data-action="start-checkout" class="btn-primary full-width" style="margin-top:18px;">Finalizar Compra →</button>
        </div>
      </div>
    </div>
  `;
}

// -----------------------------------------------------------------------------
// CHECKOUT EM 3 ETAPAS
// -----------------------------------------------------------------------------
async function viewCheckout() {
  if (APP_STATE.checkoutStep === 4 && APP_STATE.lastOrderResult) {
    const o = APP_STATE.lastOrderResult;
    return `
      <div class="container section-pad" style="max-width:680px;text-align:center;">
        <span class="eyebrow">Pedido Registrado no Banco SQLite</span>
        <h1 class="display-title" style="font-size:32px;margin:12px 0;">Compra Confirmada!</h1>
        <p style="font-size:14px;color:var(--muted);margin-bottom:22px;">
          Código do pedido: <strong style="color:var(--ink);">${escapeHtml(o.order_code)}</strong> • Status: <strong>${escapeHtml(o.status)}</strong>
        </p>
        <div class="panel-box" style="text-align:left;margin-bottom:22px;font-size:13px;">
          <p><strong>Forma de Pagamento:</strong> ${escapeHtml(o.payment_method)}</p>
          <p style="margin-top:6px;"><strong>Total Pago:</strong> ${formatBRL(o.total)}</p>
          ${o.boleto_line ? `<div style="margin-top:14px;padding:12px;background:var(--bg-sand);border:1px solid var(--border);"><strong style="font-size:11px;text-transform:uppercase;">Linha Digitável do Boleto Bancário:</strong><p style="font-family:monospace;margin-top:6px;">${escapeHtml(o.boleto_line)}</p></div>` : ''}
        </div>
        <button type="button" data-nav="customer" class="btn-primary">Acompanhar na Área do Cliente</button>
      </div>
    `;
  }

  if (!APP_STATE.user) {
    return `
      <div class="container section-pad" style="max-width:560px;text-align:center;">
        <span class="eyebrow">Identificação Obrigatória</span>
        <h1 class="display-title" style="font-size:28px;margin:12px 0;">Entre ou cadastre-se para continuar</h1>
        <p style="font-size:13px;color:var(--muted);margin-bottom:24px;">O login é obrigatório para emissão do pedido e rastreamento.</p>
        <button type="button" data-action="open-auth" class="btn-primary">Entrar ou Criar Conta</button>
      </div>`;
  }

  if (APP_STATE.cart.length === 0) {
    return `
      <div class="container section-pad" style="text-align:center;">
        <h1 class="display-title" style="font-size:28px;margin-bottom:12px;">Sua sacola está vazia</h1>
        <p style="font-size:13px;color:var(--muted);margin-bottom:24px;">Adicione produtos antes de finalizar a compra.</p>
        <button type="button" data-nav="catalog" class="btn-primary">Explorar Catálogo</button>
      </div>`;
  }

  const { data: summary } = await apiFetch('/api/cart/calculate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      items: APP_STATE.cart,
      coupon_code: APP_STATE.couponCode,
      shipping_method: APP_STATE.shippingMethod,
      cep: APP_STATE.cep,
      payment_method: APP_STATE.selectedPayment,
    }),
  });

  return `
    <div class="container section-pad">
      <div class="chip-row" style="margin-bottom:28px;">
        ${[
          { n: 1, label: '1. Entrega & Envio' },
          { n: 2, label: '2. Pagamento' },
          { n: 3, label: '3. Revisão & Confirmação' },
        ]
          .map((st) => `<button type="button" data-action="checkout-step" data-val="${st.n}" class="chip ${APP_STATE.checkoutStep === st.n ? 'active' : ''}">${st.label}</button>`)
          .join('')}
      </div>

      <div class="two-col-grid">
        <div class="panel-box">
          ${
            APP_STATE.checkoutStep === 1
              ? `
            <h2 class="display-title" style="font-size:22px;margin-bottom:18px;">Endereço de Entrega &amp; Envio</h2>
            <div class="form-field">
              <label for="checkout-address-input">Endereço Completo</label>
              <input id="checkout-address-input" type="text" value="${escapeHtml(APP_STATE.selectedAddressText)}" required />
            </div>
            <div class="form-field">
              <label for="checkout-shipping-select">Modalidade de Envio</label>
              <select id="checkout-shipping-select" data-action="change-shipping">
                ${['Transportadora Expressa', 'Retirada na Loja (Grátis)', 'Same-Day Express']
                  .map((m) => `<option value="${m}" ${APP_STATE.shippingMethod === m ? 'selected' : ''}>${m}</option>`)
                  .join('')}
              </select>
            </div>
            <button type="button" data-action="checkout-next-2" class="btn-primary">Continuar para Pagamento →</button>`
              : ''
          }

          ${
            APP_STATE.checkoutStep === 2
              ? `
            <h2 class="display-title" style="font-size:22px;margin-bottom:18px;">Forma de Pagamento</h2>
            <div style="display:flex;flex-direction:column;gap:12px;margin-bottom:20px;">
              ${['Cartão de Crédito (6x sem juros)', 'PIX Instantâneo (5% OFF)', 'Boleto Bancário']
                .map(
                  (pm, idx) => `
                <label for="pm-opt-${idx}" style="border:1px solid ${APP_STATE.selectedPayment === pm ? 'var(--sage-dark)' : 'var(--border)'};padding:14px;display:flex;align-items:center;gap:10px;cursor:pointer;background:${APP_STATE.selectedPayment === pm ? 'var(--sage-soft)' : 'var(--white)'};">
                  <input id="pm-opt-${idx}" type="radio" name="pm" value="${pm}" data-action="select-payment" ${APP_STATE.selectedPayment === pm ? 'checked' : ''} />
                  <strong>${pm}</strong>
                </label>`
                )
                .join('')}
            </div>
            <button type="button" data-action="checkout-step" data-val="3" class="btn-primary">Revisar Pedido →</button>`
              : ''
          }

          ${
            APP_STATE.checkoutStep === 3
              ? `
            <h2 class="display-title" style="font-size:22px;margin-bottom:18px;">Revisão Final</h2>
            <p style="font-size:13px;margin-bottom:8px;"><strong>Cliente:</strong> ${escapeHtml(APP_STATE.user.name)} (${escapeHtml(APP_STATE.user.email)})</p>
            <p style="font-size:13px;margin-bottom:8px;"><strong>Entrega:</strong> ${escapeHtml(APP_STATE.selectedAddressText)} (${escapeHtml(APP_STATE.shippingMethod)})</p>
            <p style="font-size:13px;margin-bottom:20px;"><strong>Pagamento:</strong> ${escapeHtml(APP_STATE.selectedPayment)}</p>
            <button type="button" data-action="finalize-order" ${APP_STATE.isSubmitting ? 'disabled' : ''} class="btn-primary full-width">Confirmar Pedido &amp; Baixar Estoque</button>`
              : ''
          }
        </div>

        <div class="summary-box">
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

// -----------------------------------------------------------------------------
// ÁREA DO CLIENTE
// -----------------------------------------------------------------------------
async function viewCustomerArea() {
  if (!APP_STATE.user) {
    return `
      <div class="container section-pad" style="max-width:520px;text-align:center;">
        <span class="eyebrow">Área Pessoal MOVA</span>
        <h1 class="display-title" style="font-size:28px;margin:12px 0;">Acesse sua conta de cliente</h1>
        <p style="font-size:13px;color:var(--muted);margin-bottom:24px;">Consulte seus pedidos, endereços cadastrados e produtos favoritos.</p>
        <button type="button" data-action="open-auth" class="btn-primary">Entrar / Cadastrar</button>
      </div>`;
  }

  const { data } = await apiFetch('/api/customer/dashboard');
  const orders = data.orders || [];
  const favorites = data.favorites || [];
  const addresses = data.addresses || [];

  return `
    <div class="container section-pad">
      <div class="section-header">
        <div>
          <span class="eyebrow">Área do Cliente</span>
          <h1 class="display-title" style="font-size:28px;margin-top:4px;">Olá, ${escapeHtml(APP_STATE.user.name)}</h1>
        </div>
        <div class="chip-row">
          <button type="button" data-action="customer-tab" data-val="orders" class="chip ${APP_STATE.customerTab === 'orders' ? 'active' : ''}">Meus Pedidos (${orders.length})</button>
          <button type="button" data-action="customer-tab" data-val="favorites" class="chip ${APP_STATE.customerTab === 'favorites' ? 'active' : ''}">Favoritos (${favorites.length})</button>
          <button type="button" data-action="customer-tab" data-val="addresses" class="chip ${APP_STATE.customerTab === 'addresses' ? 'active' : ''}">Endereços (${addresses.length})</button>
          <button type="button" data-action="customer-tab" data-val="profile" class="chip ${APP_STATE.customerTab === 'profile' ? 'active' : ''}">Meu Perfil</button>
        </div>
      </div>

      <div style="padding-top:20px;">
        ${
          APP_STATE.customerTab === 'orders'
            ? `<div style="display:flex;flex-direction:column;gap:14px;">
              ${orders
                .map(
                  (o) => `
                <div class="panel-box" style="padding:18px;">
                  <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:10px;padding-bottom:10px;border-bottom:1px solid var(--border);">
                    <div><strong>Pedido ${escapeHtml(o.order_code)}</strong> • <span style="font-size:12px;color:var(--muted);">${escapeHtml(o.created_at)} (${escapeHtml(o.channel)})</span></div>
                    <div><span class="status-badge ok">${escapeHtml(o.status)}</span> <strong style="margin-left:10px;">${formatBRL(o.total_amount)}</strong></div>
                  </div>
                  <div style="padding-top:10px;font-size:12.5px;color:var(--graphite);">
                    ${(o.items || []).map((it) => `<p>• ${it.quantity}x ${escapeHtml(it.product_name)} (${escapeHtml(it.color)} / ${escapeHtml(it.size)}) — ${formatBRL(it.unit_price)}</p>`).join('')}
                    <p style="color:var(--muted);margin-top:6px;">Pagamento: ${escapeHtml(o.payment_method)} • Rastreio: ${escapeHtml(o.tracking_code)}</p>
                  </div>
                </div>`
                )
                .join('')}
            </div>`
            : ''
        }

        ${APP_STATE.customerTab === 'favorites' ? `<div class="products-grid">${favorites.map(renderProductCardHTML).join('')}</div>` : ''}

        ${
          APP_STATE.customerTab === 'addresses'
            ? `<div class="two-col-grid">
              <div style="display:flex;flex-direction:column;gap:12px;">
                ${addresses
                  .map(
                    (a) => `
                  <div class="panel-box" style="padding:16px;">
                    <strong>${escapeHtml(a.label)}</strong>
                    <p style="font-size:13px;margin-top:4px;">${escapeHtml(a.street)}</p>
                    <p style="font-size:12px;color:var(--muted);">${escapeHtml(a.city_state)} • CEP ${escapeHtml(a.cep)}</p>
                  </div>`
                  )
                  .join('')}
              </div>
              <form id="customer-address-form" class="summary-box">
                <h2 class="eyebrow" style="margin-bottom:14px;">Cadastrar Novo Endereço</h2>
                <div class="form-field"><label for="addr-label">Identificação</label><input id="addr-label" name="label" required placeholder="Ex: Casa / Trabalho" /></div>
                <div class="form-field"><label for="addr-cep">CEP</label><input id="addr-cep" name="cep" required placeholder="01424-001" /></div>
                <div class="form-field"><label for="addr-street">Rua e Número</label><input id="addr-street" name="street" required placeholder="Rua Oscar Freire, 500" /></div>
                <div class="form-field"><label for="addr-city">Cidade - UF</label><input id="addr-city" name="city_state" required placeholder="São Paulo - SP" /></div>
                <button type="submit" class="btn-primary">Salvar Endereço</button>
              </form>
            </div>`
            : ''
        }

        ${
          APP_STATE.customerTab === 'profile'
            ? `<div class="panel-box" style="max-width:520px;font-size:13px;display:flex;flex-direction:column;gap:10px;">
              <p><strong>Nome:</strong> ${escapeHtml(APP_STATE.user.name)}</p>
              <p><strong>E-mail:</strong> ${escapeHtml(APP_STATE.user.email)}</p>
              <p><strong>CPF:</strong> ${escapeHtml(APP_STATE.user.cpf || 'Não informado')}</p>
              <p><strong>Telefone:</strong> ${escapeHtml(APP_STATE.user.phone || 'Não informado')}</p>
            </div>`
            : ''
        }
      </div>
    </div>
  `;
}

// -----------------------------------------------------------------------------
// GRÁFICOS SVG PUROS PARA O PAINEL ADMIN
// -----------------------------------------------------------------------------
function renderSalesSvgChart(dailyEarnings) {
  const maxVal = Math.max(...dailyEarnings, 1);
  const w = 720;
  const h = 210;
  const padL = 48;
  const padR = 14;
  const padT = 16;
  const padB = 26;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const stepX = plotW / Math.max(1, dailyEarnings.length - 1);
  const barW = Math.max(8, Math.floor(plotW / dailyEarnings.length) - 5);

  const gridLines = [0, 0.25, 0.5, 0.75, 1]
    .map((ratio) => {
      const y = Math.round(padT + plotH * (1 - ratio));
      const lbl = Math.round(maxVal * ratio);
      return `
        <line x1="${padL}" y1="${y}" x2="${w - padR}" y2="${y}" stroke="#E6EAE6" stroke-dasharray="3 3" stroke-width="1" />
        <text x="${padL - 6}" y="${y + 3}" font-size="9" text-anchor="end" fill="#6E7270">R$${lbl}</text>`;
    })
    .join('');

  const linePoints = [];
  const bars = dailyEarnings
    .map((val, idx) => {
      const barH = Math.max(6, Math.round((plotH * val) / maxVal));
      const marginH = Math.max(3, Math.round(barH * 0.34));
      const cx = Math.round(padL + idx * stepX);
      const x = Math.round(cx - barW / 2);
      const yTotal = padT + plotH - barH;
      const yMargin = padT + plotH - marginH;
      const isLiveDay = idx === dailyEarnings.length - 1;
      linePoints.push(`${cx},${yTotal}`);
      return `
        <g>
          <rect x="${x}" y="${yTotal}" width="${barW}" height="${barH}" rx="3" fill="${isLiveDay ? '#161717' : '#C9D6C9'}">
            <title>Dia ${idx + 1}: Receita ${formatBRL(val)} | Margem est. ${formatBRL(val * 0.34)}</title>
          </rect>
          <rect x="${x}" y="${yMargin}" width="${barW}" height="${marginH}" rx="2" fill="${isLiveDay ? '#5B6F5C' : '#5B6F5C'}" opacity="0.88" />
          ${idx % 5 === 0 || isLiveDay ? `<text x="${cx}" y="${h - 7}" font-size="9.5" font-weight="600" text-anchor="middle" fill="#6E7270">D${idx + 1}</text>` : ''}
        </g>`;
    })
    .join('');

  const areaPoints = `${padL},${padT + plotH} ${linePoints.join(' ')} ${padL + (dailyEarnings.length - 1) * stepX},${padT + plotH}`;

  return `
    <div class="svg-chart-wrap">
      <svg viewBox="0 0 ${w} ${h}" width="100%" height="210" role="img" aria-label="Gráfico de evolução de vendas e margem nos últimos 31 dias">
        <defs>
          <linearGradient id="movaAreaGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#5B6F5C" stop-opacity="0.22" />
            <stop offset="100%" stop-color="#5B6F5C" stop-opacity="0.02" />
          </linearGradient>
        </defs>
        ${gridLines}
        <polygon points="${areaPoints}" fill="url(#movaAreaGrad)" />
        ${bars}
        <polyline points="${linePoints.join(' ')}" fill="none" stroke="#161717" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
    </div>`;
}

function renderDonutSvg(segments, centerTop, centerSub) {
  const total = segments.reduce((acc, s) => acc + s.value, 0) || 1;
  const r = 52;
  const c = 2 * Math.PI * r;
  let offset = 0;

  const circles = segments
    .filter((s) => s.value > 0)
    .map((s) => {
      const len = (s.value / total) * c;
      const dash = `${len.toFixed(2)} ${(c - len).toFixed(2)}`;
      const curOffset = (-offset).toFixed(2);
      offset += len;
      return `<circle cx="70" cy="70" r="${r}" fill="none" stroke="${s.color}" stroke-width="18" stroke-dasharray="${dash}" stroke-dashoffset="${curOffset}" transform="rotate(-90 70 70)"><title>${escapeHtml(s.label)}: ${s.display || s.value}</title></circle>`;
    })
    .join('');

  return `
    <div class="donut-layout">
      <svg viewBox="0 0 140 140" class="donut-svg-wrap" role="img" aria-label="${escapeHtml(centerSub)}">
        <circle cx="70" cy="70" r="${r}" fill="none" stroke="#EAEFE9" stroke-width="18" />
        ${circles}
        <text x="70" y="67" font-family="Syne, sans-serif" font-size="14" font-weight="700" text-anchor="middle" fill="#161717">${escapeHtml(centerTop)}</text>
        <text x="70" y="83" font-size="9" font-weight="600" text-anchor="middle" fill="#6E7270">${escapeHtml(centerSub)}</text>
      </svg>
      <div class="donut-legend-list">
        ${segments
          .map((s) => {
            const pct = Math.round((s.value / total) * 100);
            return `
              <div class="hbar-row">
                <div class="hbar-meta">
                  <span><span class="legend-dot" style="background:${s.color};"></span>${escapeHtml(s.label)}</span>
                  <strong>${escapeHtml(s.display || String(s.value))} (${pct}%)</strong>
                </div>
                <div class="hbar-track"><div class="hbar-fill" style="width:${pct}%;background:${s.color};"></div></div>
              </div>`;
          })
          .join('')}
      </div>
    </div>`;
}

function renderCategoryMixChart(products) {
  const groups = {};
  (products || []).forEach((p) => {
    if (!groups[p.category]) groups[p.category] = { count: 0, stock: 0 };
    groups[p.category].count += 1;
    groups[p.category].stock += Number(p.total_stock || 0);
  });
  const entries = Object.entries(groups);
  const maxStock = Math.max(...entries.map(([, g]) => g.stock), 1);
  return `
    <div class="hbar-list">
      ${entries
        .map(([cat, g]) => {
          const pct = Math.max(8, Math.round((g.stock / maxStock) * 100));
          return `
            <div class="hbar-row">
              <div class="hbar-meta">
                <span>${escapeHtml(cat)} <small style="color:var(--muted);">(${g.count} modelos)</small></span>
                <strong>${g.stock} un.</strong>
              </div>
              <div class="hbar-track"><div class="hbar-fill" style="width:${pct}%;background:#5B6F5C;"></div></div>
            </div>`;
        })
        .join('')}
    </div>`;
}

function renderStockEvolutionChart(stockMovements) {
  const entries = (stockMovements || []).slice(0, 7).reverse();
  if (entries.length === 0) {
    return `<p style="font-size:12px;color:var(--muted);">Sem movimentações de estoque.</p>`;
  }
  const maxAbs = Math.max(...entries.map((m) => Math.abs(m.delta)), 1);
  return `
    <div class="hbar-list">
      ${entries
        .map((m) => {
          const pct = Math.max(12, Math.round((Math.abs(m.delta) / maxAbs) * 100));
          const isIn = m.delta > 0;
          return `
            <div class="hbar-row">
              <div class="hbar-meta">
                <span>${escapeHtml(m.product_name)} (${escapeHtml(m.size)})</span>
                <strong style="color:${isIn ? 'var(--sage-dark)' : 'var(--danger)'};">${isIn ? '+' + m.delta : m.delta} un.</strong>
              </div>
              <div class="hbar-track">
                <div class="hbar-fill" style="width:${pct}%;background:${isIn ? '#5B6F5C' : '#B91C1C'};"></div>
              </div>
            </div>`;
        })
        .join('')}
    </div>`;
}

// -----------------------------------------------------------------------------
// PAINEL ADMINISTRATIVO
// -----------------------------------------------------------------------------
async function viewAdminPanel() {
  if (!APP_STATE.user || APP_STATE.user.role !== 'admin') {
    return `
      <div class="container section-pad" style="max-width:540px;text-align:center;">
        <span class="eyebrow">Acesso Restrito (RBAC)</span>
        <h1 class="display-title" style="font-size:28px;margin:12px 0;">Painel Administrativo MOVA</h1>
        <p style="font-size:13px;color:var(--muted);margin-bottom:24px;">Faça login com perfil Administrador para acessar indicadores, PDV presencial e CRUD de produtos.</p>
        <button type="button" data-action="open-auth" class="btn-primary">Entrar como Administrador</button>
      </div>`;
  }

  const { ok, data } = await apiFetch('/api/admin/overview');
  if (!ok) {
    return `<div class="container section-pad"><div class="alert-banner error">${escapeHtml(data.error || 'Erro ao carregar painel.')}</div></div>`;
  }

  const { kpis, daily_earnings, top_selling, low_stock_alerts, stock_movements, products, orders, customers } = data;
  const editing = APP_STATE.editingProduct;

  return `
    <div class="admin-shell">
      <aside class="admin-sidebar" aria-label="Menu Administrativo">
        <div>
          <div class="admin-brand-box">
            <div class="admin-brand-icon">M</div>
            <div>
              <h2 style="font-family:'Syne',sans-serif;font-size:15px;color:#fff;line-height:1;">MOVA Studio</h2>
              <span style="font-size:10px;color:#9CA3AF;">Admin • ERP / POS</span>
            </div>
          </div>

          <div class="admin-nav-group">Dashboard</div>
          <button type="button" data-action="admin-section" data-val="dashboard" class="admin-nav-btn ${APP_STATE.adminSection === 'dashboard' ? 'active' : ''}"><span>Visão Geral &amp; Gráficos</span></button>

          <div class="admin-nav-group">Operação &amp; Vendas</div>
          <button type="button" data-action="admin-section" data-val="pdv" class="admin-nav-btn ${APP_STATE.adminSection === 'pdv' ? 'active' : ''}"><span>Venda Rápida (PDV)</span></button>
          <button type="button" data-action="admin-section" data-val="orders" class="admin-nav-btn ${APP_STATE.adminSection === 'orders' ? 'active' : ''}"><span>Gestão de Pedidos</span><span class="badge-pill">${orders.length}</span></button>

          <div class="admin-nav-group">Catálogo &amp; Clientes</div>
          <button type="button" data-action="admin-section" data-val="products" class="admin-nav-btn ${APP_STATE.adminSection === 'products' ? 'active' : ''}"><span>Produtos &amp; Estoque</span><span class="badge-pill">${products.length}</span></button>
          <button type="button" data-action="admin-section" data-val="customers" class="admin-nav-btn ${APP_STATE.adminSection === 'customers' ? 'active' : ''}"><span>Clientes &amp; Auditoria</span></button>
        </div>
        <button type="button" data-nav="home" class="btn-outline" style="color:#fff;border-color:#383E4A;width:100%;">← Voltar à Loja</button>
      </aside>

      <div class="admin-main">
        <div class="admin-topbar">
          <div>
            <h1 class="display-title" style="font-size:24px;">Dashboard Executivo MOVA</h1>
            <p style="font-size:12px;color:var(--muted);">Seção: ${escapeHtml(APP_STATE.adminSection)} • Site Online + Loja Física</p>
          </div>
          <button type="button" data-action="admin-section" data-val="pdv" class="btn-sage">+ Nova Venda PDV</button>
        </div>

        ${
          APP_STATE.adminSection === 'dashboard'
            ? `
          <div class="kpi-grid">
            <div class="kpi-card tint-sage">
              <div class="kpi-head"><span class="kpi-icon">R$</span><span class="kpi-pill">Omnichannel</span></div>
              <div class="kpi-label">Faturamento Total</div>
              <div class="kpi-value">${formatBRL(kpis.total_revenue)}</div>
              <div class="kpi-note">Inclui linha de base demo (+R$ 18.450)</div>
            </div>
            <div class="kpi-card tint-blue">
              <div class="kpi-head"><span class="kpi-icon">34%</span><span class="kpi-pill">Lucro</span></div>
              <div class="kpi-label">Margem Líquida Estimada</div>
              <div class="kpi-value">${formatBRL(kpis.net_margin)}</div>
              <div class="kpi-note">Ticket médio: ${formatBRL(kpis.avg_ticket)}</div>
            </div>
            <div class="kpi-card tint-amber">
              <div class="kpi-head"><span class="kpi-icon">#</span><span class="kpi-pill">SQLite</span></div>
              <div class="kpi-label">Pedidos Registrados</div>
              <div class="kpi-value">${kpis.total_orders}</div>
              <div class="kpi-note">Site Online + PDV presencial</div>
            </div>
            <div class="kpi-card tint-sage">
              <div class="kpi-head"><span class="kpi-icon">UN</span><span class="kpi-pill">${products.length} modelos</span></div>
              <div class="kpi-label">Peças em Estoque</div>
              <div class="kpi-value">${kpis.items_in_stock} un.</div>
              <div class="kpi-note">Grades PP ao GG ativas</div>
            </div>
            <div class="kpi-card tint-rose">
              <div class="kpi-head"><span class="kpi-icon">!</span><span class="kpi-pill warn">Ruptura</span></div>
              <div class="kpi-label">Variantes Esgotadas</div>
              <div class="kpi-value">${kpis.out_of_stock_variants} SKUs</div>
              <div class="kpi-note">Requer reposição imediata</div>
            </div>
          </div>

          <div class="admin-panel-box">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:12px;">
              <div>
                <h2 style="font-size:15px;font-weight:700;color:var(--ink);">Receita &amp; Margem Operacional (31 Dias)</h2>
                <p style="font-size:11px;color:var(--muted);">Dias 1–30: série histórica de demonstração • Dia 31: soma real do banco + base demo</p>
              </div>
              <div class="chart-legend">
                <span><span class="legend-dot" style="background:#161717;"></span>Receita: ${formatBRL(kpis.total_revenue)}</span>
                <span><span class="legend-dot" style="background:#5B6F5C;"></span>Margem (34%): ${formatBRL(kpis.net_margin)}</span>
              </div>
            </div>
            ${renderSalesSvgChart(daily_earnings || [])}
          </div>

          <div class="charts-grid-2">
            <div class="admin-panel-box" style="margin-bottom:0;">
              <h2 style="font-size:14px;font-weight:700;color:var(--ink);margin-bottom:14px;">Receita por Canal de Venda</h2>
              ${renderDonutSvg(
                [
                  { label: 'Site Online', value: Number(kpis.online_revenue || 0), display: formatBRL(kpis.online_revenue), color: '#161717' },
                  { label: 'Loja Física (PDV)', value: Number(kpis.store_revenue || 0), display: formatBRL(kpis.store_revenue), color: '#5B6F5C' },
                ],
                '100%',
                'Canais'
              )}
            </div>
            <div class="admin-panel-box" style="margin-bottom:0;">
              <h2 style="font-size:14px;font-weight:700;color:var(--ink);margin-bottom:14px;">Pedidos por Status (SQLite)</h2>
              ${renderDonutSvg(
                [
                  { label: 'Entregue', value: Number(kpis.status_counts?.['Entregue'] || 0), color: '#5B6F5C' },
                  { label: 'Em Trânsito', value: Number(kpis.status_counts?.['Em Trânsito'] || 0), color: '#2C2E2D' },
                  { label: 'Pedido Confirmado', value: Number(kpis.status_counts?.['Pedido Confirmado'] || 0), color: '#7B8F7C' },
                  { label: 'Aguardando Pagamento', value: Number(kpis.status_counts?.['Aguardando Pagamento'] || 0), color: '#C69C72' },
                ],
                String(kpis.total_orders),
                'Pedidos'
              )}
            </div>
          </div>

          <div class="charts-grid-2">
            <div class="admin-panel-box" style="margin-bottom:0;">
              <h2 style="font-size:14px;font-weight:700;color:var(--ink);margin-bottom:12px;">Estoque por Categoria de Produto</h2>
              ${renderCategoryMixChart(products)}
            </div>
            <div class="admin-panel-box" style="margin-bottom:0;">
              <h2 style="font-size:14px;font-weight:700;color:var(--ink);margin-bottom:12px;">Evolução de Estoque (Entradas vs Saídas)</h2>
              ${renderStockEvolutionChart(stock_movements)}
            </div>
          </div>

          <div class="admin-panel-box" style="margin-top:20px;">
            <h2 style="font-size:15px;font-weight:700;color:var(--ink);margin-bottom:12px;">Produtos em Destaque (Mais Vendidos)</h2>
            <div class="table-scroll">
              <table class="data-table">
                <thead><tr><th>Produto</th><th>Categoria</th><th>Preço</th><th>Avaliação</th><th>Estoque Total</th></tr></thead>
                <tbody>
                  ${(top_selling || [])
                    .map(
                      (p) => `
                    <tr>
                      <td>
                        <div class="admin-prod-cell">
                          <img src="${escapeHtml(p.image_main)}" alt="${escapeHtml(p.name)}" class="admin-thumb" />
                          <strong>${escapeHtml(p.name)}</strong>
                        </div>
                      </td>
                      <td>${escapeHtml(p.category)}</td>
                      <td>${formatBRL(p.promo_price || p.price)}</td>
                      <td>★ ${p.rating}</td>
                      <td><span class="status-badge ok">${p.total_stock} un.</span></td>
                    </tr>`
                    )
                    .join('')}
                </tbody>
              </table>
            </div>
          </div>

          <div class="admin-panel-box">
            <h2 style="font-size:15px;font-weight:700;color:var(--ink);margin-bottom:12px;">Alertas de Estoque Baixo</h2>
            <div class="table-scroll">
              <table class="data-table">
                <thead><tr><th>SKU</th><th>Produto</th><th>Variante</th><th>Saldo</th><th>Ação</th></tr></thead>
                <tbody>
                  ${(low_stock_alerts || [])
                    .map(
                      (a) => `
                    <tr>
                      <td><strong>${escapeHtml(a.sku_prefix)}</strong></td>
                      <td>${escapeHtml(a.name)}</td>
                      <td>${escapeHtml(a.color)} / ${escapeHtml(a.size)}</td>
                      <td><span class="status-badge ${a.stock === 0 ? 'danger' : 'warn'}">${a.stock} un.</span></td>
                      <td><button type="button" data-action="admin-restock" data-id="${a.variant_id}" class="chip">+5 un. Reposição</button></td>
                    </tr>`
                    )
                    .join('')}
                </tbody>
              </table>
            </div>
          </div>`
            : ''
        }

        ${
          APP_STATE.adminSection === 'products'
            ? `
          <div class="two-col-grid">
            <form id="admin-product-form" class="admin-panel-box">
              <h2 class="display-title" style="font-size:18px;margin-bottom:14px;">${editing ? 'Editar Produto' : 'Novo Produto'}</h2>
              <div class="form-field">
                <label for="adm-prod-name">Nome do Produto</label>
                <input id="adm-prod-name" name="name" required value="${escapeHtml(editing?.name || '')}" placeholder="Ex: Legging Flow" />
              </div>
              <div class="form-grid-2">
                <div class="form-field">
                  <label for="adm-prod-cat">Categoria</label>
                  <select id="adm-prod-cat" name="category">
                    ${['Tops & Camisetas', 'Calças & Leggings', 'Casacos & Outerwear', 'Conjuntos & Macacões']
                      .map((c) => `<option value="${c}" ${editing?.category === c ? 'selected' : ''}>${c}</option>`)
                      .join('')}
                  </select>
                </div>
                <div class="form-field">
                  <label for="adm-prod-gender">Gênero</label>
                  <select id="adm-prod-gender" name="gender">
                    ${['Feminino', 'Masculino']
                      .map((g) => `<option value="${g}" ${editing?.gender === g ? 'selected' : ''}>${g}</option>`)
                      .join('')}
                  </select>
                </div>
              </div>
              <div class="form-grid-2">
                <div class="form-field"><label for="adm-prod-price">Preço (R$)</label><input id="adm-prod-price" name="price" type="number" step="0.01" min="1" required value="${editing ? editing.price : ''}" /></div>
                <div class="form-field"><label for="adm-prod-promo">Preço Promo (opcional)</label><input id="adm-prod-promo" name="promo_price" type="number" step="0.01" min="1" value="${editing?.promo_price || ''}" /></div>
              </div>
              <div class="form-field"><label for="adm-prod-stock">Estoque por Variante (PP–GG)</label><input id="adm-prod-stock" name="stock" type="number" min="0" value="${editing ? '' : '5'}" placeholder="${editing ? 'Deixe vazio para manter' : '5'}" /></div>
              <div style="display:flex;gap:8px;">
                <button type="submit" class="btn-primary">${editing ? 'Salvar Alterações' : 'Cadastrar Produto'}</button>
                ${editing ? `<button type="button" data-action="admin-cancel-edit" class="btn-outline">Cancelar</button>` : ''}
              </div>
            </form>

            <div class="admin-panel-box">
              <h2 class="display-title" style="font-size:18px;margin-bottom:14px;">Catálogo (${products.length})</h2>
              <div class="table-scroll">
                <table class="data-table">
                  <thead><tr><th>Produto</th><th>Preço</th><th>Estoque</th><th>Ações</th></tr></thead>
                  <tbody>
                    ${products
                      .map(
                        (p) => `
                      <tr>
                        <td><strong>${escapeHtml(p.name)}</strong><br><small style="color:var(--muted);">${escapeHtml(p.sku_prefix)} • ${escapeHtml(p.category)}</small></td>
                        <td>${formatBRL(p.promo_price || p.price)}</td>
                        <td>${p.total_stock} un.</td>
                        <td style="display:flex;gap:6px;">
                          <button type="button" data-action="admin-edit-prod" data-id="${p.id}" class="chip">Editar</button>
                          <button type="button" data-action="admin-del-prod" data-id="${p.id}" class="chip">Excluir</button>
                        </td>
                      </tr>`
                      )
                      .join('')}
                  </tbody>
                </table>
              </div>
            </div>
          </div>`
            : ''
        }

        ${
          APP_STATE.adminSection === 'pdv'
            ? `
          <div class="admin-panel-box" style="max-width:620px;">
            <h2 class="display-title" style="font-size:22px;margin-bottom:8px;">Venda Rápida Loja Física (PDV)</h2>
            <p style="font-size:12.5px;color:var(--muted);margin-bottom:18px;">Baixa atômica na tabela <code>product_variants</code> integrada ao e-commerce.</p>
            <form id="admin-pdv-form">
              <div class="form-field">
                <label for="pdv-variant">Produto &amp; Variante</label>
                <select id="pdv-variant" name="variant_id">
                  ${products
                    .flatMap((p) =>
                      p.variants.map(
                        (v) => `<option value="${v.id}">${escapeHtml(p.name)} — ${escapeHtml(v.color)} / ${escapeHtml(v.size)} (${v.stock} un.)</option>`
                      )
                    )
                    .join('')}
                </select>
              </div>
              <div class="form-field"><label for="pdv-qty">Quantidade</label><input id="pdv-qty" name="quantity" type="number" min="1" value="1" required /></div>
              <div class="form-field">
                <label for="pdv-payment">Forma de Pagamento Presencial</label>
                <select id="pdv-payment" name="payment_method">
                  <option>Cartão Presencial (Maquininha)</option>
                  <option>PIX Loja Física</option>
                  <option>Boleto Bancário</option>
                </select>
              </div>
              <button type="submit" class="btn-primary">Confirmar Venda Presencial</button>
            </form>
          </div>`
            : ''
        }

        ${
          APP_STATE.adminSection === 'orders'
            ? `
          <div class="admin-panel-box">
            <h2 class="display-title" style="font-size:22px;margin-bottom:14px;">Controle de Pedidos (Site &amp; PDV)</h2>
            <div class="table-scroll">
              <table class="data-table">
                <thead><tr><th>Pedido</th><th>Canal</th><th>Cliente</th><th>Total</th><th>Status</th></tr></thead>
                <tbody>
                  ${orders
                    .map(
                      (o) => `
                    <tr>
                      <td><strong>${escapeHtml(o.order_code)}</strong><br><small style="color:var(--muted);">${escapeHtml(o.created_at)}</small></td>
                      <td><span class="status-badge ok">${escapeHtml(o.channel)}</span></td>
                      <td>${escapeHtml(o.customer_name)}</td>
                      <td><strong>${formatBRL(o.total_amount)}</strong></td>
                      <td>
                        <label for="order-st-${o.id}" class="sr-only">Status do pedido ${escapeHtml(o.order_code)}</label>
                        <select id="order-st-${o.id}" data-action="admin-order-status" data-id="${o.id}" style="padding:6px;border:1px solid var(--border);font-size:12px;">
                          ${['Aguardando Pagamento', 'Pedido Confirmado', 'Em Separação', 'Em Trânsito', 'Entregue', 'Cancelado']
                            .map((st) => `<option value="${st}" ${o.status === st ? 'selected' : ''}>${st}</option>`)
                            .join('')}
                        </select>
                      </td>
                    </tr>`
                    )
                    .join('')}
                </tbody>
              </table>
            </div>
          </div>`
            : ''
        }

        ${
          APP_STATE.adminSection === 'customers'
            ? `
          <div class="admin-panel-box">
            <h2 class="display-title" style="font-size:20px;margin-bottom:12px;">Clientes Cadastrados</h2>
            <div class="table-scroll">
              <table class="data-table">
                <thead><tr><th>Nome</th><th>E-mail</th><th>CPF</th><th>Pedidos</th><th>Total Gasto</th></tr></thead>
                <tbody>
                  ${customers
                    .map(
                      (c) => `<tr><td><strong>${escapeHtml(c.name)}</strong></td><td>${escapeHtml(c.email)}</td><td>${escapeHtml(c.cpf || '-')}</td><td>${c.total_orders}</td><td>${formatBRL(c.total_spent)}</td></tr>`
                    )
                    .join('')}
                </tbody>
              </table>
            </div>
          </div>
          <div class="admin-panel-box">
            <h2 class="display-title" style="font-size:20px;margin-bottom:12px;">Movimentações de Estoque</h2>
            <div class="table-scroll">
              <table class="data-table">
                <thead><tr><th>Data</th><th>Produto</th><th>Variante</th><th>Operação</th><th>Qtd</th><th>Operador / Ref</th></tr></thead>
                <tbody>
                  ${stock_movements
                    .map(
                      (m) => `<tr><td>${escapeHtml(m.created_at)}</td><td>${escapeHtml(m.product_name)}</td><td>${escapeHtml(m.color)} / ${escapeHtml(m.size)}</td><td>${escapeHtml(m.movement_type)}</td><td><strong>${m.delta > 0 ? '+' + m.delta : m.delta}</strong></td><td>${escapeHtml(m.operator_name)} (${escapeHtml(m.reference_code)})</td></tr>`
                    )
                    .join('')}
                </tbody>
              </table>
            </div>
          </div>`
            : ''
        }
      </div>
    </div>
  `;
}

// -----------------------------------------------------------------------------
// DELEGAÇÃO GLOBAL DE EVENTOS (SEM INLINE HANDLERS — COMPATÍVEL COM CSP STRICT)
// -----------------------------------------------------------------------------
document.addEventListener('DOMContentLoaded', async () => {
  await syncSession();
  renderCurrentRoute();
});

window.addEventListener('error', (event) => {
  const target = event.target;
  if (target && target.tagName === 'IMG' && !target.dataset.fallbackApplied) {
    target.dataset.fallbackApplied = '1';
    target.src = fallbackSvg(target.getAttribute('data-fallback-title') || 'MOVA');
  }
}, true);

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    closeMobileDrawer();
    closeAuthModal();
    const sizeModal = document.getElementById('size-modal');
    if (sizeModal) sizeModal.hidden = true;
  }
});

document.addEventListener('click', async (e) => {
  const navEl = e.target.closest('[data-nav]');
  if (navEl) {
    e.preventDefault();
    const route = navEl.getAttribute('data-nav');
    const params = {};
    if (navEl.hasAttribute('data-gender')) params.gender = navEl.getAttribute('data-gender');
    if (navEl.hasAttribute('data-only-new')) params.onlyNew = navEl.getAttribute('data-only-new') === '1';
    if (navEl.hasAttribute('data-only-promo')) params.onlyPromo = navEl.getAttribute('data-only-promo') === '1';
    if (navEl.hasAttribute('data-id')) params.id = Number(navEl.getAttribute('data-id'));
    navigate(route, params);
    return;
  }

  const filterBtn = e.target.closest('[data-filter-key]');
  if (filterBtn) {
    const key = filterBtn.getAttribute('data-filter-key');
    const rawVal = filterBtn.getAttribute('data-filter-val');
    APP_STATE.catalogFilters[key] = key === 'page' ? Number(rawVal) : rawVal;
    if (key !== 'page') APP_STATE.catalogFilters.page = 1;
    renderCurrentRoute();
    return;
  }

  const actionEl = e.target.closest('[data-action]');
  if (actionEl) {
    const action = actionEl.getAttribute('data-action');
    if (action === 'open-auth') {
      openAuthModal('login');
    } else if (action === 'logout') {
      await apiFetch('/api/auth/logout', { method: 'POST' });
      APP_STATE.user = null;
      APP_STATE.favorites = [];
      updateHeaderAuthUI();
      showToast('Sessão encerrada com segurança.');
      navigate('home');
    } else if (action === 'toggle-fav') {
      const prodId = Number(actionEl.getAttribute('data-id'));
      if (!APP_STATE.user) {
        openAuthModal('login');
        showToast('Entre na sua conta para salvar favoritos.', 'error');
        return;
      }
      const { ok, data } = await apiFetch('/api/customer/favorites/toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ product_id: prodId }),
      });
      if (ok) {
        APP_STATE.favorites = data.favorites || [];
        updateHeaderAuthUI();
        showToast(data.added ? 'Adicionado aos favoritos.' : 'Removido dos favoritos.');
        renderCurrentRoute();
      }
    } else if (action === 'reset-filters') {
      APP_STATE.catalogFilters = {
        page: 1,
        per_page: 6,
        gender: 'Todos',
        category: 'Todos',
        color: 'Todas',
        size: 'Todos',
        max_price: 1000,
        search: '',
        sort: 'featured',
        onlyNew: false,
        onlyPromo: false,
      };
      const inp = document.getElementById('global-search-input');
      if (inp) inp.value = '';
      renderCurrentRoute();
    } else if (action === 'pdp-img') {
      APP_STATE.pdpActiveImg = Number(actionEl.getAttribute('data-val'));
      renderCurrentRoute();
    } else if (action === 'pdp-color') {
      APP_STATE.pdpColor = actionEl.getAttribute('data-val');
      renderCurrentRoute();
    } else if (action === 'pdp-size') {
      APP_STATE.pdpSize = actionEl.getAttribute('data-val');
      renderCurrentRoute();
    } else if (action === 'pdp-qty') {
      const delta = Number(actionEl.getAttribute('data-val'));
      const max = Number(actionEl.getAttribute('data-max') || 99);
      APP_STATE.pdpQty = Math.max(1, Math.min(max, APP_STATE.pdpQty + delta));
      renderCurrentRoute();
    } else if (action === 'open-size-modal') {
      const sm = document.getElementById('size-modal');
      if (sm) sm.hidden = false;
    } else if (action === 'add-to-cart') {
      const id = Number(actionEl.getAttribute('data-id'));
      const name = actionEl.getAttribute('data-name') || 'Produto';
      const existing = APP_STATE.cart.find(
        (i) => i.product_id === id && i.color === APP_STATE.pdpColor && i.size === APP_STATE.pdpSize
      );
      if (existing) existing.quantity += APP_STATE.pdpQty;
      else {
        APP_STATE.cart.push({
          product_id: id,
          color: APP_STATE.pdpColor,
          size: APP_STATE.pdpSize,
          quantity: APP_STATE.pdpQty,
        });
      }
      saveCartStorage();
      showToast(`"${name}" (${APP_STATE.pdpColor} / ${APP_STATE.pdpSize}) adicionado à sacola.`);
    } else if (action === 'cart-qty') {
      const idx = Number(actionEl.getAttribute('data-idx'));
      const delta = Number(actionEl.getAttribute('data-delta'));
      if (APP_STATE.cart[idx]) {
        APP_STATE.cart[idx].quantity += delta;
        if (APP_STATE.cart[idx].quantity <= 0) APP_STATE.cart.splice(idx, 1);
        saveCartStorage();
        renderCurrentRoute();
      }
    } else if (action === 'apply-coupon') {
      APP_STATE.couponCode = (document.getElementById('cart-coupon-field')?.value || '').trim();
      renderCurrentRoute();
    } else if (action === 'calc-cep') {
      APP_STATE.cep = (document.getElementById('cart-cep-field')?.value || '').trim();
      renderCurrentRoute();
    } else if (action === 'start-checkout') {
      const couponInp = document.getElementById('cart-coupon-field');
      const cepInp = document.getElementById('cart-cep-field');
      if (couponInp) APP_STATE.couponCode = couponInp.value.trim();
      if (cepInp) APP_STATE.cep = cepInp.value.trim();
      APP_STATE.checkoutStep = 1;
      navigate('checkout');
    } else if (action === 'checkout-step') {
      const addrInp = document.getElementById('checkout-address-input');
      if (addrInp && addrInp.value.trim()) APP_STATE.selectedAddressText = addrInp.value.trim();
      APP_STATE.checkoutStep = Number(actionEl.getAttribute('data-val'));
      renderCurrentRoute();
    } else if (action === 'checkout-next-2') {
      const addr = (document.getElementById('checkout-address-input')?.value || '').trim();
      if (!addr) {
        showToast('Informe o endereço de entrega completo.', 'error');
        return;
      }
      APP_STATE.selectedAddressText = addr;
      APP_STATE.checkoutStep = 2;
      renderCurrentRoute();
    } else if (action === 'finalize-order') {
      if (APP_STATE.isSubmitting) return;
      APP_STATE.isSubmitting = true;
      try {
        const { ok, data } = await apiFetch('/api/checkout', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            items: APP_STATE.cart,
            shipping_address: APP_STATE.selectedAddressText,
            shipping_method: APP_STATE.shippingMethod,
            payment_method: APP_STATE.selectedPayment,
            coupon_code: APP_STATE.couponCode,
            cep: APP_STATE.cep,
            idempotency_key: `tx-${APP_STATE.user?.id || 'guest'}-${Date.now()}`,
          }),
        });
        if (!ok) {
          showToast(data.error || 'Erro ao finalizar pedido.', 'error');
          return;
        }
        APP_STATE.lastOrderResult = data;
        APP_STATE.currentProductData = null;
        APP_STATE.cart = [];
        APP_STATE.couponCode = '';
        saveCartStorage();
        APP_STATE.checkoutStep = 4;
        renderCurrentRoute();
      } finally {
        APP_STATE.isSubmitting = false;
      }
    } else if (action === 'customer-tab') {
      APP_STATE.customerTab = actionEl.getAttribute('data-val');
      renderCurrentRoute();
    } else if (action === 'admin-section') {
      APP_STATE.adminSection = actionEl.getAttribute('data-val');
      renderCurrentRoute();
    } else if (action === 'admin-restock') {
      const variantId = Number(actionEl.getAttribute('data-id'));
      const { ok, data } = await apiFetch('/api/admin/stock/adjust', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ variant_id: variantId, delta: 5, reason: 'Reposição Rápida Dashboard' }),
      });
      showToast(data.message || data.error, ok ? 'success' : 'error');
      APP_STATE.currentProductData = null;
      renderCurrentRoute();
    } else if (action === 'admin-edit-prod') {
      const pid = Number(actionEl.getAttribute('data-id'));
      const { data } = await apiFetch(`/api/products/${pid}`);
      if (data.product) {
        APP_STATE.editingProduct = data.product;
        renderCurrentRoute();
      }
    } else if (action === 'admin-cancel-edit') {
      APP_STATE.editingProduct = null;
      renderCurrentRoute();
    } else if (action === 'admin-del-prod') {
      const pid = Number(actionEl.getAttribute('data-id'));
      const { ok, data } = await apiFetch(`/api/admin/products/${pid}`, { method: 'DELETE' });
      APP_STATE.currentProductData = null;
      showToast(data.message || data.error, ok ? 'success' : 'error');
      renderCurrentRoute();
    }
    return;
  }

  if (e.target.id === 'mobile-menu-toggle' || e.target.closest('#mobile-menu-toggle')) {
    const drawer = document.getElementById('mobile-nav-drawer');
    const toggle = document.getElementById('mobile-menu-toggle');
    if (drawer && toggle) {
      const nextHidden = !drawer.hidden;
      drawer.hidden = nextHidden;
      toggle.setAttribute('aria-expanded', String(!nextHidden));
    }
  } else if (e.target.id === 'nav-fav-btn' || e.target.closest('#nav-fav-btn')) {
    APP_STATE.customerTab = 'favorites';
    navigate('customer');
  } else if (e.target.id === 'close-auth-modal' || e.target.id === 'auth-modal') {
    closeAuthModal();
  } else if (e.target.id === 'close-size-modal' || e.target.id === 'size-modal') {
    const sm = document.getElementById('size-modal');
    if (sm) sm.hidden = true;
  } else if (e.target.id === 'tab-login-btn') {
    switchAuthMode('login');
  } else if (e.target.id === 'tab-register-btn') {
    switchAuthMode('register');
  }
});

document.addEventListener('change', async (e) => {
  const target = e.target;
  if (target.hasAttribute('data-filter-select')) {
    APP_STATE.catalogFilters[target.getAttribute('data-filter-select')] = target.value;
    APP_STATE.catalogFilters.page = 1;
    renderCurrentRoute();
  } else if (target.hasAttribute('data-filter-range')) {
    APP_STATE.catalogFilters[target.getAttribute('data-filter-range')] = Number(target.value);
    APP_STATE.catalogFilters.page = 1;
    renderCurrentRoute();
  } else if (target.getAttribute('data-action') === 'change-shipping') {
    APP_STATE.shippingMethod = target.value;
    renderCurrentRoute();
  } else if (target.getAttribute('data-action') === 'select-payment') {
    APP_STATE.selectedPayment = target.value;
    renderCurrentRoute();
  } else if (target.getAttribute('data-action') === 'admin-order-status') {
    const orderId = Number(target.getAttribute('data-id'));
    const { ok, data } = await apiFetch(`/api/admin/orders/${orderId}/status`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: target.value }),
    });
    showToast(data.message || data.error, ok ? 'success' : 'error');
    renderCurrentRoute();
  }
});

document.addEventListener('submit', async (e) => {
  const form = e.target;
  if (form.id === 'header-search-form') {
    e.preventDefault();
    APP_STATE.catalogFilters.search = (document.getElementById('global-search-input')?.value || '').trim();
    APP_STATE.catalogFilters.page = 1;
    navigate('catalog');
  } else if (form.id === 'newsletter-form') {
    e.preventDefault();
    showToast('Inscrito! Use o cupom MOVA10 no carrinho.');
    form.reset();
  } else if (form.id === 'auth-form') {
    e.preventDefault();
    const errBox = document.getElementById('auth-error-box');
    const payload = Object.fromEntries(new FormData(form).entries());
    const endpoint = APP_STATE.authMode === 'register' ? '/api/auth/register' : '/api/auth/login';
    const { ok, data } = await apiFetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!ok) {
      if (errBox) {
        errBox.textContent = data.error || 'Falha na autenticação.';
        errBox.hidden = false;
      }
      showToast(data.error || 'Falha na autenticação.', 'error');
      return;
    }
    closeAuthModal();
    form.reset();
    showToast(data.message);
    await syncSession();
    navigate(data.user.role === 'admin' ? 'admin' : APP_STATE.route);
  } else if (form.id === 'customer-address-form') {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(form).entries());
    const { ok, data } = await apiFetch('/api/customer/addresses', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!ok) {
      showToast(data.error || 'Erro ao salvar endereço.', 'error');
      return;
    }
    showToast(data.message);
    renderCurrentRoute();
  } else if (form.id === 'admin-product-form') {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(form).entries());
    const isEdit = Boolean(APP_STATE.editingProduct);
    const url = isEdit ? `/api/admin/products/${APP_STATE.editingProduct.id}` : '/api/admin/products';
    const method = isEdit ? 'PUT' : 'POST';
    const { ok, data } = await apiFetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!ok) {
      showToast(data.error || 'Erro ao salvar produto.', 'error');
      return;
    }
    APP_STATE.editingProduct = null;
    APP_STATE.currentProductData = null;
    showToast(data.message);
    renderCurrentRoute();
  } else if (form.id === 'admin-pdv-form') {
    e.preventDefault();
    const fd = new FormData(form);
    const { ok, data } = await apiFetch('/api/admin/pdv/sale', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        items: [{ variant_id: Number(fd.get('variant_id')), quantity: Number(fd.get('quantity')) }],
        payment_method: fd.get('payment_method'),
      }),
    });
    if (!ok) {
      showToast(data.error || 'Erro na venda PDV.', 'error');
      return;
    }
    APP_STATE.currentProductData = null;
    showToast(data.message);
    renderCurrentRoute();
  }
});
