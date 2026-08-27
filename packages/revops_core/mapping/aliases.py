"""Documented alias/synonym table: canonical `Deal` field -> known
source-column spellings (English and Portuguese) that should map to it at
HIGH confidence once normalized.

This table is deliberately conservative and hand-curated, not learned or
LLM-generated -- see docs/ingestion/README.md#smart-mapping. Extending it
is the safe way to add a new safe alias; it does not require touching the
matching algorithm in `mapping.suggester`.
"""

from __future__ import annotations

CANONICAL_ALIASES: dict[str, tuple[str, ...]] = {
    "deal_id": (
        "id",
        "dealid",
        "opportunity_id",
        "opportunityid",
        "deal id",
        "opportunity id",
        "record_id",
        "crm_id",
    ),
    "deal_name": (
        "deal",
        "opportunity_name",
        "opportunity",
        "deal name",
        "opportunity name",
        "nome_negocio",
        "nome_oportunidade",
    ),
    "account_id": (
        "accountid",
        "company_id",
        "account id",
        "id_conta",
    ),
    "account_name": (
        "account",
        "company",
        "company_name",
        "cliente",
        "empresa",
        "nome_conta",
        "nome_empresa",
    ),
    "stage": (
        "deal_stage",
        "pipeline_stage",
        "sales_stage",
        "etapa",
        "fase",
    ),
    "amount": (
        "value",
        "deal_value",
        "deal_amount",
        "valor",
        "price",
        "deal_size",
        "valor_negocio",
    ),
    "currency": (
        "moeda",
        "currency_code",
        "cod_moeda",
    ),
    "status": (
        "deal_status",
        "situacao",
    ),
    "owner": (
        "deal_owner",
        "sales_rep",
        "salesperson",
        "responsavel",
        "account_owner",
        "rep",
        "vendedor",
    ),
    "created_at": (
        "create_date",
        "createdate",
        "creation_date",
        "created",
        "date_created",
        "data_criacao",
    ),
    "stage_entered_at": (
        "stage_entry_date",
        "entered_stage_at",
        "data_entrada_etapa",
        "stage_entered",
    ),
    "expected_close_date": (
        "close_date",
        "expected_close",
        "forecast_close_date",
        "data_fechamento_prevista",
        "data_fechamento_previsto",
    ),
    "closed_at": (
        "actual_close_date",
        "closed_date",
        "data_fechamento",
        "date_closed",
    ),
    "last_activity_at": (
        "last_activity",
        "last_contact_date",
        "ultima_atividade",
        "data_ultima_atividade",
    ),
    "source": (
        "lead_source",
        "original_source",
        "origem",
    ),
    "channel": (
        "canal",
        "marketing_channel",
    ),
    "campaign": (
        "campanha",
    ),
    "segment": (
        "company_segment",
        "customer_segment",
        "segmento",
    ),
    "industry": (
        "setor",
        "industria",
    ),
    "product": (
        "produto",
    ),
    "pipeline": (
        "funil",
    ),
    "probability": (
        "win_probability",
        "probabilidade",
        "chance",
        "likelihood",
    ),
    "loss_reason": (
        "reason_lost",
        "lost_reason",
        "motivo_perda",
    ),
    "activity_count": (
        "num_activities",
        "activities",
        "qtd_atividades",
        "activity_total",
    ),
    "region": (
        "regiao",
    ),
}
