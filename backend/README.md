# Backend — loja de moda fitness

Escopo do Aluno 3: arquitetura, API, regras de negócio, persistência, segurança e integração com o front-end. Não contém front-end nem testes automatizados. Os cenários manuais ficam em [docs/TEST-CASES.md](./docs/TEST-CASES.md).

## 1. Arquitetura

- **FastAPI**: framework Python escolhido pela validação de payloads com Pydantic e documentação OpenAPI gerada (`/docs`), facilitando a integração do Aluno 2.
- **API**: `app/main.py` define rotas, autenticação/autorização, serialização e códigos HTTP.
- **Serviços**: `app/services.py` concentra as regras de estoque, preços, pedidos, importação e relatórios.
- **Persistência**: `app/repositories.py` contém consultas reutilizáveis; `app/models.py` define o modelo SQLAlchemy 2. A API não deve editar estoque fora dos serviços.
- **Banco**: SQLite para execução local; PostgreSQL recomendado para implantação. O estoque é lido e alterado na mesma base primária, sem cache de disponibilidade.
- **Integrações externas**: portas tipadas em `app/integrations.py`. Os adaptadores de pagamento e frete não estão configurados: não são emitidas cobranças nem cotações fictícias.
- Datas são armazenadas em UTC; o front-end deve apresentar no fuso `America/Sao_Paulo` (RNF-10).

Fluxo: **HTTP/Pydantic → endpoint FastAPI → serviço/regra de negócio → SQLAlchemy/repositório → banco**. O OpenAPI está em `/openapi.json`; Swagger UI em `/docs`.

## 2. Banco e integridade

- `products`: dados do produto, público, escala de tamanho, conteúdo e dimensões/peso para frete.
- `variants`: SKU único, combinação produto/cor/tamanho única, código de barras opcional, preço, promoção, estoque e mínimo. O estoque existe apenas na variante.
- `orders` e `order_items`: canal (`site` ou `physical_store`), responsável no balcão, totais e snapshot de preço/descrição da variante.
- `payments` e `payment_events`: referência externa, método, estado e idempotência do evento. Nenhum número de cartão ou CVV é armazenado.
- `inventory_movements`: quantidade assinada, tipo, motivo, usuário, data, origem e pedido relacionado. Triggers no SQLite/PostgreSQL rejeitam UPDATE e DELETE.
- `order_status_history` e `audit_logs`: transições e valores anteriores/novos. O endpoint de auditoria consulta no mínimo os últimos 365 dias; os registros não são apagados pela aplicação.
- `users`: papéis, senha Argon2id, CPF cifrado com Fernet, consentimento e dados de entrega. Funcionários exigem TOTP.

### Concorrência do estoque

Não há reserva ao adicionar ao carrinho nem ao criar pedido. No pagamento confirmado e na venda presencial é executado `UPDATE variants SET stock = stock - :q WHERE id = :id AND stock >= :q` na mesma transação que registra pedido e movimentação. Se uma linha falhar, toda a baixa daquele pedido é desfeita. Isso usa atualização condicional atômica/lock de escrita do banco (PostgreSQL em produção; SQLite serializa escritores localmente), sem depender de uma checagem anterior sujeita a corrida.

O evento de pagamento é idempotente e a transição do pedido de `awaiting_payment` é condicional; eventos repetidos não repetem a baixa. O site consulta a base primária em cada disponibilidade, sem cache, portanto a alteração confirmada já está disponível para os dois canais na próxima leitura da API. A meta RNF-02 de até 5 s depende também de implantação em uma única base primária e de ausência de cache externo.
As respostas `/products...` levam `Cache-Control: no-store`. Para cumprir a percepção de atualização em até 5 s enquanto a página está aberta, o front-end deve atualizar disponibilidade periodicamente/ao retomar foco e sempre revalidar no checkout.

## 3. Execução local

Requer Python 3.11+.

```powershell
Set-Location .\backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Configure segredos no terminal antes de iniciar (não use os valores de exemplo em produção):

```powershell
$env:JWT_SECRET = (python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:PII_ENCRYPTION_KEY = (python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
$env:DATABASE_URL = "sqlite:///./fitness_store.db"
uvicorn app.main:app --reload
```

O esquema é criado ao iniciar. Em outro terminal, crie o primeiro usuário proprietário; configure os valores de ambiente também nesse terminal:

```powershell
python -m app.bootstrap_admin
```

O comando exibe uma URI TOTP uma única vez. Cadastre-a em um autenticador e use o código de seis dígitos em `POST /auth/login`. Cadastre clientes em `POST /auth/register`. Para desenvolvimento, `GET /health`, `/docs` e `/openapi.json` ficam disponíveis.

Para produção: use PostgreSQL, HTTPS, backup/restore testado, chaves duráveis e protegidas, `APP_ENV=production`, segredo de webhook, `CORS_ORIGINS` restrito e migrações controladas. `create_all` serve para o protótipo; mudanças de esquema futuras devem usar Alembic/migrações. Configure monitoramento e retenção de backups com o Aluno 4.

## 4. Papéis

| Papel | Escopo |
|---|---|
| `customer` | Catálogo, próprio pedido, checkout e dados pessoais |
| `owner` | Administração total, funcionários, auditoria, relatórios e operações |
| `manager` | Operação de catálogo, estoque, pedidos e relatórios |
| `inventory` | Catálogo, variantes, estoque, importação/exportação e relatórios de estoque |
| `sales` | Venda presencial, acompanhamento de pedidos e relatórios de vendas |
| `marketing` | Edição dos campos de produto via PATCH |

Funcionários são criados somente pelo proprietário em `POST /admin/users`; a resposta contém a URI TOTP para configuração inicial. A senha temporária deve ser entregue por canal seguro e substituída segundo o processo operacional do grupo.

## 5. Rastreabilidade e limites desta entrega

Implementados no backend: RF-01/02/03/04/05/08/09/13/14/17/19/27/32/33/34/35/39/40 (contrato/adaptador)/44 (retirada e contrato)/45/48 (recebimento de devolução)/63/64/66 e RNF-01/02/06/07 (controles técnicos)/08/10. RF-18, RF-24/25 e os demais requisitos visuais/interativos são responsabilidade do front-end, mas a API de disponibilidade fornece variantes ordenadas e disponibilidade. RNF-03/04/05/15/16 também dependem do Aluno 2.

**Ainda não concluídos por dependerem de decisão/integração ou pertencerem à interface:** gateway real Pix/cartão parcelado/boleto e estorno automático; cotações dos Correios/transportadora, rastreio, e-mail e nota fiscal; regra de cupom/desconto/parcelamento; gestão de mídia (mínimo de 4 imagens por cor e vídeo), guia de medidas, avaliações/coleções/CMS; eventos de navegação com consentimento e conversão; reconciliação diária com contagem física; notificações; limitação de tentativas/rate limit; política legal de retenção de dados pessoais e documentos fiscais. Não há endpoint que finja concluir esses serviços.

## 6. Premissas para validação do grupo

1. **Framework e banco**: FastAPI + SQLAlchemy; SQLite local e PostgreSQL na operação.
2. **Operação compartilhada**: vendas de balcão são lançadas por usuário `sales`, cobradas na própria operação e finalizadas como pagas. Uma venda não é criada fora de `/pos/sales`.
3. **Pagamento confirmado sem estoque**: o pedido muda para `payment_confirmed_stock_unavailable`; não há baixa parcial nem entrega. O pagamento fica `refund_required` e requer estorno/reconciliação pelo gateway ou operador. Esta decisão é provisória e precisa ser aprovada.
4. **Devolução**: só se repõe estoque após recebimento físico; quantidade já devolvida é verificada no histórico imutável.
5. **Frete**: retirada na loja é gratuita; outras modalidades ficam indisponíveis até decisão de operador e credenciais.
6. **LGPD**: CPF cifrado, senhas com hash moderno, minimização de acesso, exportação e anonimização do cadastro. Pedido e endereço histórico ficam sujeitos à retenção fiscal/consumerista; o prazo precisa de validação jurídica. Isso não substitui política de privacidade, canal do titular ou avaliação jurídica.
7. Volumes, SLA de disponibilidade, provedor de cobrança/frete, logística e responsáveis operacionais não foram informados. Metas de negócio no DOCX continuam propostas, não dados históricos.

Fonte funcional: [Levantamento de Requisitos](../01%20-%20Requisitos/Levantamento_de_Requisitos_Site_de_Moda_Fitness_v2.docx).
