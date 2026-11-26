# Casos manuais para Aluno 4 — sem automação nesta entrega

Executar primeiro com usuário `owner` e pelo menos dois usuários `customer`, além de um usuário `sales`. Anotar horário, request IDs/IDs de pedido e saldo inicial/final. Usar dois pedidos do site diferentes quando disputar a última unidade. O cadastro de dois pedidos não deve alterar saldo.

## CT-01 — Concorrência pela última unidade (RNF-01, RF-35)

1. Cadastrar uma variante `SKU-RACE` com estoque 1. Confirmar que há movimento de entrada `+1`.
2. Dois clientes autenticados criam pedidos distintos com uma unidade dessa variante; confirmar que ambos ficam `awaiting_payment` e saldo continua 1 (sem reserva).
3. Com um gateway sandbox configurado, iniciar pagamento nos dois pedidos e disparar confirmação de ambos em paralelo, com referências/eventos distintos.
4. Esperado: uma única transação muda o saldo de 1 para 0 e grava uma movimentação de venda de `-1`; nenhum saldo negativo ou baixa parcial.
5. Um pedido fica `paid`; o outro fica `payment_confirmed_stock_unavailable`, sem movimentação de baixa, `refund_required`, com auditoria. Apenas a primeira compra é atendida; o segundo pagamento exige estorno conforme política provisória a validar.
6. Repetir o mesmo webhook (mesmo `event_id`) e depois um segundo evento para o pagamento já processado. Esperado: sem nova movimentação ou alteração de saldo.
7. Sem gateway real, validar até os dois pedidos de checkout; o passo de confirmação é bloqueado com `503 payment_provider_not_configured`, não simular pagamento em produção.

## CT-02 — Cálculo do estoque compartilhado (RF-02, RF-04, RF-05, RNF-02)

1. Iniciar estoque 10 para uma SKU e conferir o movimento de entrada `+10`.
2. Registrar venda presencial paga de quantidade 2 em `/pos/sales`; conferir canal `physical_store`, usuário responsável, pedido pago, saldo 8 e movimento `-2`.
3. Consultar `GET /products/{id}/availability`; deve mostrar saldo 8. Fazer nova consulta pelo canal do site (mesma rota/base de dados) e confirmar mesmo saldo, sem esperar mais de 5 s.
4. Registrar ajuste `-3`; saldo deve passar a 5, com motivo, usuário, hora, origem e delta no movimento.
5. Tentar movimento de saída `-6`; esperar `409 insufficient_stock`, saldo ainda 5 e nenhum movimento novo.
6. Tentar alterar/excluir diretamente movimento de estoque e log de auditoria no banco de teste; os triggers devem rejeitar a operação.

## CT-03 — Sem baixa antes da confirmação (RF-03, RF-27)

1. Iniciar saldo 2 e criar pedido site com quantidade 1. Carrinho/checkout/pedido pendente devem manter saldo 2 e não criar movimento de venda.
2. Alterar o preço ou o saldo da variante antes de iniciar pagamento. Esperar `409 price_changed` ou `409 insufficient_stock`, com detalhe de variante; não cobrar nem dar baixa.
3. Com gateway sandbox, confirmar pagamento uma vez. Esperar estado pago, saldo 1 e exatamente um movimento de venda de `-1`.
4. Simular pagamento recusado. Esperar pedido `payment_failed`, saldo 2 e ausência de movimento de venda; cliente pode criar nova tentativa sem perder dados do pedido/carrinho no front-end.
5. Confirmar que Pix, cartão e boleto só ficam operacionais após selecionar gateway, credenciais e comportamento de estorno.

## CT-04 — Importação e auditoria (RF-05, RF-08, RNF-08)

1. Exportar XLSX, importar uma cópia com uma SKU inédita e saldo 4.
2. Conferir produto/variante, saldo 4 e movimento `receipt +4` associado ao usuário importador.
3. Importar planilha contendo SKU duplicada ou tamanho incompatível. Esperar conflito/erro e confirmar rollback integral (nenhuma linha do lote inserida).
4. Conferir logs com ator, data, origem e valores; validar retenção consultável por pelo menos 365 dias.

## CT-05 — Dados pessoais e acesso (RNF-06, RNF-07)

1. Cliente não autenticado tenta criar pedido ou acessar perfil: deve receber `401`.
2. Usuário `sales` tenta acessar `/admin/users` ou `/audit`: deve receber `403`.
3. Consultar banco de dados e verificar que senha está em hash e CPF não aparece em claro; nenhum dado de cartão existe nas tabelas.
4. Tentar login de equipe sem TOTP e com TOTP incorreto; ambos devem falhar. TOTP correto deve autenticar.
5. Cliente exporta e depois solicita anonimização; perfil é desativado e token deixa de autenticar. Validar com jurídico a retenção de endereço/snapshot de pedidos.

## CT-06 — Devolução após recebimento físico (RF-05, RF-48)

1. Pedido entregue passa a `return_requested`.
2. Equipe registra recebimento de uma unidade. Estoque aumenta em 1 e cria movimento `return` ligado ao pedido e ao usuário.
3. Tentar devolver quantidade cumulativa maior que a comprada; deve retornar `422` e não alterar estoque.
4. Confirmar que não se repõe estoque quando a solicitação de devolução é aberta, apenas quando a peça é recebida.
