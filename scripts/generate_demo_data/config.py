"""Constants shared by every synthetic dataset generator.

Everything here is synthetic-only: names, companies, owners, and values
are invented for this project and do not reference any real company,
customer, contact, or CRM record.
"""

from __future__ import annotations

from datetime import date, timedelta

# ---------------------------------------------------------------------------
# Demo company
# ---------------------------------------------------------------------------

COMPANY_NAME = "Northstar Cloud"
COMPANY_TYPE = "B2B SaaS"
COMPANY_MARKET = "Brazil"
CURRENCY = "BRL"
TYPICAL_DEAL_SIZE = 80_000
TYPICAL_SALES_CYCLE_DAYS = (45, 75)

# ---------------------------------------------------------------------------
# Reference ("as of") date
# ---------------------------------------------------------------------------
# All datasets are generated as of this fixed, synthetic reference date
# rather than the real "today". This keeps "recent vs. historical"
# comparisons (and therefore the planted anomalies) reproducible forever,
# regardless of when the generator is actually run. See
# docs/data-model/demo-datasets.md for the rationale.
ANALYSIS_DATE = date(2026, 6, 30)
WINDOW_DAYS = 365
WINDOW_START = ANALYSIS_DATE - timedelta(days=WINDOW_DAYS)

# Boundary used throughout to split "recent" vs. "historical" cohorts for
# trend-style comparisons (proposal dwell, win rate, sales cycle, etc.).
RECENT_WINDOW_DAYS = 90
RECENT_CUTOFF = ANALYSIS_DATE - timedelta(days=RECENT_WINDOW_DAYS)

# ---------------------------------------------------------------------------
# Pipeline structure
# ---------------------------------------------------------------------------

OPEN_STAGES = [
    "Qualification",
    "Discovery",
    "Demo",
    "Proposal",
    "Negotiation",
]
CLOSED_WON_STAGE = "Closed Won"
CLOSED_LOST_STAGE = "Closed Lost"
ALL_STAGES = OPEN_STAGES + [CLOSED_WON_STAGE, CLOSED_LOST_STAGE]

STAGE_PROBABILITY = {
    "Qualification": 10,
    "Discovery": 25,
    "Demo": 40,
    "Proposal": 60,
    "Negotiation": 80,
    CLOSED_WON_STAGE: 100,
    CLOSED_LOST_STAGE: 0,
}

STATUS_OPEN = "OPEN"
STATUS_WON = "WON"
STATUS_LOST = "LOST"
VALID_STATUSES = {STATUS_OPEN, STATUS_WON, STATUS_LOST}

# ---------------------------------------------------------------------------
# Owners, sources, segments
# ---------------------------------------------------------------------------

OWNERS = ["Ana", "Bruno", "Carla", "Diego", "Eduardo"]

SOURCES = [
    "Inbound",
    "Outbound",
    "Paid",
    "Organic",
    "Referral",
    "Partner",
    "Event",
]

SEGMENTS = ["SMB", "Mid-Market", "Enterprise"]
SEGMENT_WEIGHTS = [45, 40, 15]

# amount range (BRL) sampled uniformly per segment, then rounded to 500
SEGMENT_AMOUNT_RANGE = {
    "SMB": (15_000, 60_000),
    "Mid-Market": (50_000, 150_000),
    "Enterprise": (120_000, 450_000),
}

# ---------------------------------------------------------------------------
# Descriptive / categorical fields
# ---------------------------------------------------------------------------

INDUSTRIES = [
    "Fintech",
    "Varejo",
    "Logística",
    "Saúde",
    "Manufatura",
    "Educação",
    "Serviços Profissionais",
    "Energia",
]

PRODUCTS = ["Northstar Core", "Northstar Analytics", "Northstar Payments"]

PIPELINES = ["New Business", "Expansion"]
PIPELINE_WEIGHTS = [85, 15]

REGIONS = ["Sudeste", "Sul", "Nordeste", "Centro-Oeste", "Norte"]
REGION_WEIGHTS = [45, 20, 20, 10, 5]

SOURCE_CHANNELS = {
    "Inbound": ["Website Chat", "Content Download", "Free Trial Signup"],
    "Outbound": ["SDR Cold Call", "SDR Email Sequence", "LinkedIn Outreach"],
    "Paid": ["Google Ads", "LinkedIn Ads", "Meta Ads"],
    "Organic": ["Organic Search", "Blog"],
    "Referral": ["Customer Referral", "Employee Referral"],
    "Partner": ["Reseller Partner", "Technology Partner"],
    "Event": ["Webinar", "Trade Show", "Conference"],
}

# sources that plausibly carry a marketing campaign code
CAMPAIGN_SOURCES = {"Inbound", "Paid", "Organic", "Event"}
CAMPAIGNS = [
    "NC-Growth-2025",
    "NC-ABM-Enterprise",
    "NC-Webinar-Q3",
    "NC-Content-SaaS",
    "NC-Brand-BR",
    "NC-Retarget-2025",
]

LOSS_REASONS = [
    "Budget Constraints",
    "Chose Competitor",
    "No Decision / Timing",
    "Champion Left Company",
    "Feature Gap",
]

# ---------------------------------------------------------------------------
# Synthetic naming word lists (account/deal names)
# ---------------------------------------------------------------------------

NAME_WORD_A = [
    "Vertex", "Nimbus", "Prisma", "Solano", "Atlas", "Cerrado", "Ipê",
    "Aurora", "Zenith", "Delta", "Bravo", "Litoral", "Andina", "Pampa",
    "Cariri", "Amazonia", "Palmares", "Bandeira", "Horizonte", "Lumen",
]
NAME_WORD_B = [
    "Tech", "Sistemas", "Soluções", "Digital", "Logística", "Consultoria",
    "Comércio", "Serviços", "Dados", "Cloud", "Manufatura", "Educação",
    "Saúde", "Varejo", "Energia",
]
NAME_SUFFIX = ["Ltda", "S.A.", "ME", "EIRELI"]

# ---------------------------------------------------------------------------
# CSV data contract
# ---------------------------------------------------------------------------

CSV_COLUMNS = [
    "deal_id",
    "deal_name",
    "account_id",
    "account_name",
    "stage",
    "amount",
    "currency",
    "status",
    "owner",
    "created_at",
    "stage_entered_at",
    "expected_close_date",
    "closed_at",
    "last_activity_at",
    "source",
    "channel",
    "campaign",
    "segment",
    "industry",
    "product",
    "pipeline",
    "probability",
    "loss_reason",
    "activity_count",
    "region",
]

DATE_FORMAT = "%Y-%m-%d"
