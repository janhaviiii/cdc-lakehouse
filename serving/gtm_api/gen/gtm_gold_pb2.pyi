from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class AccountHealthRequest(_message.Message):
    __slots__ = ("account_id",)
    ACCOUNT_ID_FIELD_NUMBER: _ClassVar[int]
    account_id: int
    def __init__(self, account_id: _Optional[int] = ...) -> None: ...

class AccountHealth(_message.Message):
    __slots__ = ("account_id", "name", "segment", "region", "contacts", "open_pipeline", "won_deals", "lost_deals", "open_tickets", "open_breached_tickets", "health_score", "health_band")
    ACCOUNT_ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    SEGMENT_FIELD_NUMBER: _ClassVar[int]
    REGION_FIELD_NUMBER: _ClassVar[int]
    CONTACTS_FIELD_NUMBER: _ClassVar[int]
    OPEN_PIPELINE_FIELD_NUMBER: _ClassVar[int]
    WON_DEALS_FIELD_NUMBER: _ClassVar[int]
    LOST_DEALS_FIELD_NUMBER: _ClassVar[int]
    OPEN_TICKETS_FIELD_NUMBER: _ClassVar[int]
    OPEN_BREACHED_TICKETS_FIELD_NUMBER: _ClassVar[int]
    HEALTH_SCORE_FIELD_NUMBER: _ClassVar[int]
    HEALTH_BAND_FIELD_NUMBER: _ClassVar[int]
    account_id: int
    name: str
    segment: str
    region: str
    contacts: int
    open_pipeline: float
    won_deals: int
    lost_deals: int
    open_tickets: int
    open_breached_tickets: int
    health_score: float
    health_band: str
    def __init__(self, account_id: _Optional[int] = ..., name: _Optional[str] = ..., segment: _Optional[str] = ..., region: _Optional[str] = ..., contacts: _Optional[int] = ..., open_pipeline: _Optional[float] = ..., won_deals: _Optional[int] = ..., lost_deals: _Optional[int] = ..., open_tickets: _Optional[int] = ..., open_breached_tickets: _Optional[int] = ..., health_score: _Optional[float] = ..., health_band: _Optional[str] = ...) -> None: ...

class PipelineRequest(_message.Message):
    __slots__ = ("stage", "from_date", "to_date")
    STAGE_FIELD_NUMBER: _ClassVar[int]
    FROM_DATE_FIELD_NUMBER: _ClassVar[int]
    TO_DATE_FIELD_NUMBER: _ClassVar[int]
    stage: str
    from_date: str
    to_date: str
    def __init__(self, stage: _Optional[str] = ..., from_date: _Optional[str] = ..., to_date: _Optional[str] = ...) -> None: ...

class PipelineRow(_message.Message):
    __slots__ = ("close_date", "stage", "opportunity_count", "total_amount", "weighted_amount")
    CLOSE_DATE_FIELD_NUMBER: _ClassVar[int]
    STAGE_FIELD_NUMBER: _ClassVar[int]
    OPPORTUNITY_COUNT_FIELD_NUMBER: _ClassVar[int]
    TOTAL_AMOUNT_FIELD_NUMBER: _ClassVar[int]
    WEIGHTED_AMOUNT_FIELD_NUMBER: _ClassVar[int]
    close_date: str
    stage: str
    opportunity_count: int
    total_amount: float
    weighted_amount: float
    def __init__(self, close_date: _Optional[str] = ..., stage: _Optional[str] = ..., opportunity_count: _Optional[int] = ..., total_amount: _Optional[float] = ..., weighted_amount: _Optional[float] = ...) -> None: ...

class PipelineResponse(_message.Message):
    __slots__ = ("rows", "table_version")
    ROWS_FIELD_NUMBER: _ClassVar[int]
    TABLE_VERSION_FIELD_NUMBER: _ClassVar[int]
    rows: _containers.RepeatedCompositeFieldContainer[PipelineRow]
    table_version: int
    def __init__(self, rows: _Optional[_Iterable[_Union[PipelineRow, _Mapping]]] = ..., table_version: _Optional[int] = ...) -> None: ...

class TicketSlaRequest(_message.Message):
    __slots__ = ("product",)
    PRODUCT_FIELD_NUMBER: _ClassVar[int]
    product: str
    def __init__(self, product: _Optional[str] = ...) -> None: ...

class TicketSlaRow(_message.Message):
    __slots__ = ("product", "total_tickets", "open_backlog", "open_high_priority", "sla_breached", "open_breached", "breach_rate_pct", "avg_resolution_hours")
    PRODUCT_FIELD_NUMBER: _ClassVar[int]
    TOTAL_TICKETS_FIELD_NUMBER: _ClassVar[int]
    OPEN_BACKLOG_FIELD_NUMBER: _ClassVar[int]
    OPEN_HIGH_PRIORITY_FIELD_NUMBER: _ClassVar[int]
    SLA_BREACHED_FIELD_NUMBER: _ClassVar[int]
    OPEN_BREACHED_FIELD_NUMBER: _ClassVar[int]
    BREACH_RATE_PCT_FIELD_NUMBER: _ClassVar[int]
    AVG_RESOLUTION_HOURS_FIELD_NUMBER: _ClassVar[int]
    product: str
    total_tickets: int
    open_backlog: int
    open_high_priority: int
    sla_breached: int
    open_breached: int
    breach_rate_pct: float
    avg_resolution_hours: float
    def __init__(self, product: _Optional[str] = ..., total_tickets: _Optional[int] = ..., open_backlog: _Optional[int] = ..., open_high_priority: _Optional[int] = ..., sla_breached: _Optional[int] = ..., open_breached: _Optional[int] = ..., breach_rate_pct: _Optional[float] = ..., avg_resolution_hours: _Optional[float] = ...) -> None: ...

class TicketSlaResponse(_message.Message):
    __slots__ = ("rows", "table_version")
    ROWS_FIELD_NUMBER: _ClassVar[int]
    TABLE_VERSION_FIELD_NUMBER: _ClassVar[int]
    rows: _containers.RepeatedCompositeFieldContainer[TicketSlaRow]
    table_version: int
    def __init__(self, rows: _Optional[_Iterable[_Union[TicketSlaRow, _Mapping]]] = ..., table_version: _Optional[int] = ...) -> None: ...
