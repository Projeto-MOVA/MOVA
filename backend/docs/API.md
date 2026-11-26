# Contrato de integração — API

Base local: `http://localhost:8000`. Datas de entrada/saída são ISO-8601; valores monetários são reais (`BRL`) e retornados como decimal. JSON usa UTF-8. Rotas sem indicação de autenticação são públicas. Para as demais, enviar `Authorization: Bearer <access_token>`.

O documento OpenAPI gerado pela aplicação (`/openapi.json`) e Swagger (`/docs`) são a referência executável dos schemas.

## Autenticação, usuários e privacidade

### `POST /auth/register` — cadastro obrigatório do cliente

`201` retorna token:

```json
{
  "name": "Ana Silva",
  "email": "ana@example.com",
  "phone": "11999990000",
  "cpf": "12345678901",
  "password": "uma-senha-forte-de-12",
  "marketing_consent": false,
  "address_line": "Rua A",
  "address_number": "10",
  "address_complement": null,
  "neighborhood": "Centro",
  "city": "São Paulo",
  "state": "SP",
  "postal_code": "01001000"
}
```

Resposta: `{"access_token":"...","token_type":"bearer","expires_in":1800}`. A senha exige ao menos 12 caracteres. CPF e CEP são normalizados para dígitos. Uma chave Fernet (`PII_ENCRYPTION_KEY`) é necessária para gravar dados pessoais.

### `POST /auth/login`

`{"email":"ana@example.com","password":"...","totp_code":null}`. Cliente não envia TOTP; funcionários devem enviar o código atual. `200` retorna o mesmo formato do token. `GET /auth/me` retorna `id`, `name`, `email`, `role`.

### `POST /admin/users` — somente `owner`

`{"name":"Equipe","email":"estoque@example.com","role":"inventory","temporary_password":"senha-temporaria-forte"}`. `201` retorna id, papel e URI TOTP que deve ser mostrada uma única vez. Papéis aceitos: `manager`, `inventory`, `sales`, `marketing`.

### Privacidade

- `GET /privacy/me` — exportação dos dados do cliente autenticado.
- `DELETE /privacy/me` — anonimiza o cadastro e invalida o acesso; registros de pedidos permanecem sujeitos a retenção legal.

## Catálogo e estoque

### `GET /products`

Filtros opcionais: `audience=female|male|unisex`, `size=M`, `color_family=neutras`. Produtos sem estoque no tamanho filtrado não aparecem. Cada variante retorna SKU, cor (nome, hex, família), tamanho e ordem, quantidade, `available`, `last_units` (estoque de 1 a 3), preço e preço efetivo.

### `GET /products/{product_id}` e `GET /products/{product_id}/availability`

Retornam dados do produto e todas as variantes ativas. `availability` descreve combinação esgotada como `available:false`, `stock:0`; a API não omite a cor. O front-end deve apresentar o tamanho na ordem `size_order`.
Essas respostas incluem `Cache-Control: no-store`; para atualização visível em até 5 s numa página já aberta, o front-end deve reconsultar a disponibilidade em intervalo de até 5 s enquanto ela estiver ativa e antes do checkout.

### Cadastro/edição — `owner`, `manager`, `inventory` (edição também `marketing`)

- `POST /products` cria produto e variantes opcionais; `201`. Payload de produto: `name`, `description`, `composition`, `category`, `audience`, `size_scale`, peso/dimensões, conteúdo técnico e `variants`.
- `PATCH /products/{id}` altera nome, descrição, composição, categoria, público e ativo.
- `POST /products/{id}/variants` cria SKU; se o payload trouxer estoque inicial positivo, a entrada é registrada como movimentação.
- `PATCH /variants/{id}` altera preço, promoção, estoque mínimo e ativo. Mudança de estoque deve usar movimentação, nunca este PATCH.

`audience`: `female`, `male`, `unisex`; `size_scale`: `letters`, `numeric_br`, `one_size`. O payload de variante exige SKU, cor e HEX, família de cor, tamanho, `size_order` e `price`; `stock` começa em zero por padrão.

### Movimentação

`POST /variants/{variant_id}/stock-movements` — `owner`, `manager`, `inventory`.

```json
{"quantity_delta": 8, "reason": "Recebimento da compra 123", "movement_type": "receipt"}
```

Tipos: `receipt`/`return` devem ser positivos; `outbound` negativo; `adjustment` e `inventory_count` aceitam ambos os sinais, mas nunca podem deixar estoque negativo. Resposta `201` inclui id da movimentação e delta. Movimentações e logs de auditoria são append-only protegidos por trigger no banco.

### Planilha XLSX

- `GET /inventory/export` retorna arquivo `inventory.xlsx` com abas `products` e `variants`.
- `POST /inventory/import` recebe o conteúdo XLSX bruto (`Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`). As duas abas devem manter os cabeçalhos do arquivo exportado. Importação é transacional; se uma linha for inválida, nada é importado. Estoques importados geram movimentos.

## Frete e pedidos

### `GET /shipping/quote?postal_code=01001000&variant_id=12&quantity=1&option=pickup`

`pickup` retorna frete `0.00`, prazo zero. `correios` ou `carrier` chamam o adaptador e hoje retornam `503 shipping_provider_not_configured` até credenciais e operador serem definidos.

### `POST /orders` — cliente autenticado

Cria pedido de checkout sem reservar nem baixar estoque. Exemplo:

```json
{
  "items": [{"variant_id": 12, "quantity": 1}],
  "shipping_postal_code": "01001000",
  "shipping_option": "pickup"
}
```

Responde `201` com `order_id` (UUID), canal `site`, status `awaiting_payment`, itens com preço congelado, subtotal, frete e total. No checkout e no pagamento, a API verifica estoque e preço atuais; a criação do pagamento devolve `409 price_changed` ou `409 insufficient_stock` se o carrinho estiver desatualizado.

### Pagamento

`POST /orders/{order_id}/payments` — proprietário do pedido:
`{"method":"pix","installments":1}`. Métodos: `pix`, `card`, `boleto`; parcelas de 1 a 12 somente para cartão. O adaptador real não está habilitado: no estado atual responde `503 payment_provider_not_configured`, sem cobrar nem criar pagamento fictício.

`POST /integrations/payments/webhook` recebe JSON:
`{"event_id":"evt-123","provider_reference":"ref-456","outcome":"paid","amount":"100.00","currency":"BRL"}`.
O header `X-Payment-Signature` é o HMAC-SHA256 hexadecimal do corpo HTTP bruto usando `PAYMENT_WEBHOOK_SECRET`. `outcome` pode ser `paid` ou `failed`. Referência desconhecida: `404`; assinatura inválida: `401`. Evento repetido não repete a baixa.

### Pedido presencial

`POST /pos/sales` — `owner`, `manager` ou `sales`:
`{"items":[{"variant_id":12,"quantity":1}],"payment_method":"cash"}`. Métodos `cash`, `pix`, `card`. Venda lançada é criada como paga e desconta estoque em transação atômica; canal `physical_store` e usuário responsável são gravados.

### Consulta, andamento e devolução

- `GET /orders?status=paid&channel=site&limit=50&offset=0`: lista pedidos do cliente autenticado ou pedidos operacionais conforme papel. Cliente só vê os próprios.
- `GET /orders/{order_id}`: dono do pedido ou equipe autorizada. `GET /orders/{order_id}/history`: trilha de status.
- `PATCH /orders/{order_id}/status`: `{"status":"preparing"}`. Transições válidas: `paid→preparing→shipped→delivered→return_requested`; `awaiting_payment` ou `payment_failed` podem ser cancelados. Venda paga não pode ser simplesmente cancelada e reposta no estoque.
- `POST /orders/{order_id}/returns` — equipe (`owner`, `manager`, `sales`, `inventory`), após recebimento físico:
  `{"items":[{"variant_id":12,"quantity":1}],"reason":"Devolução recebida"}`. Quantidades devolvidas não podem exceder as compradas; movimento positivo fica vinculado ao pedido.

## Relatórios e auditoria

- `GET /reports/inventory`: saldo por variante, mínimo e alerta `low_stock`.
- `GET /reports/stockouts`: SKUs ativos zerados.
- `GET /reports/turnover?start=2026-11-01T00:00:00-03:00&end=2026-12-01T00:00:00-03:00`: unidades vendidas, saldos de início/fim e giro (`unidades vendidas / estoque médio`).
- `GET /reports/sales-by-channel?start=...&end=...`: pedidos pagos, receita e ticket médio por canal.
- `GET /reports/cancellations`: cancelamentos e pagamentos confirmados sem estoque (que precisam de estorno).
- `GET /audit?since=...` — somente `owner`, máximo de 1000 eventos; não retorna dados pessoais em claro.

Relatórios que recebem período exigem timestamps com fuso. Padrão: últimos 30 dias.

## Erros e códigos HTTP

Todos os erros usam `{"error":"codigo_estavel","message":"Descrição","details":null}`. `422` pode trazer `details.fields` com os campos inválidos.

| HTTP | Uso |
|---|---|
| `400` | corpo de importação vazio |
| `401` | token/credenciais/TOTP inválido ou assinatura de webhook inválida |
| `403` | papel sem permissão ou usuário tentando ver pedido de outra conta |
| `404` | produto, variante, pedido ou referência de pagamento inexistente |
| `409` | SKU/e-mail duplicado, estoque insuficiente, preço/valor de pagamento divergente, transição inválida |
| `422` | payload, escala de tamanho, movimento ou período inválido |
| `503` | gateway/frete/chave de criptografia não configurados |

IDs de pedido são o UUID público retornado como `order_id`, não o inteiro interno.
