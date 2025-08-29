CREATE TABLE vendas_cafe (
    hour_of INT,
    tipo_pagamento VARCHAR(50),
    valor_transacao DECIMAL(10, 2),
    nome_cafe VARCHAR(255),
    periodo_do_dia VARCHAR(50),
    dia_da_semana VARCHAR(20),
    mes VARCHAR(20),
    numero_dia_semana INT CHECK (numero_dia_semana BETWEEN 1 AND 7),
    numero_mes INT CHECK (numero_mes BETWEEN 1 AND 12),
    data_venda DATE,
    timestamp_venda TIMESTAMP
);
