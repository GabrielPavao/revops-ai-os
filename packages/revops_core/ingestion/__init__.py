"""BUILD 3 ingestion: turns a raw CSV export into a `RevenueDataset`.

    Raw CSV -> CSVInspector -> MappingSuggester -> confirmed mapping
    -> normalization -> CRDM -> IngestionResult

CSV is the only source implemented here. No CRM API integrations
(HubSpot, Salesforce, Pipedrive, RD Station, ...) and no LLM-based
mapping -- see docs/ingestion/README.md#limitations.
"""

from __future__ import annotations

from .csv_inspector import CSVInspection, CSVInspector, ColumnProfile, read_csv_rows
from .csv_ingestor import CSVIngestor
from .result import IngestionResult, SourceMetadata
from .row_issue import RowIssue

__all__ = [
    "CSVIngestor",
    "CSVInspector",
    "CSVInspection",
    "ColumnProfile",
    "read_csv_rows",
    "IngestionResult",
    "SourceMetadata",
    "RowIssue",
]
