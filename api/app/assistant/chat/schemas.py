from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

type ProposalKind = Literal["feed", "schedule_switch", "cage_switch"]
type ChatKind = Literal["question", "briefing"]
type ChartKind = Literal["series", "meters"]
type ChartView = Literal["chart", "table"]
type ChartMark = Literal["line", "bar"]
type SeriesStyle = Literal["solid", "dashed"]
type SensorStatusName = Literal["normal", "warning", "danger"]
type ThresholdBand = tuple[float | None, float | None]


class ChatRequest(BaseModel):
    """A `question` carries the user's message. A `briefing` asks for today's recommendations when the chat opens."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"example": {"message": "How's the water right now?", "thread_id": None}},
    )

    kind: ChatKind = "question"
    message: str | None = Field(default=None, min_length=1, max_length=2000)
    thread_id: UUID | None = None

    @model_validator(mode="after")
    def check_message_fits_kind(self) -> Self:
        if self.kind == "question" and self.message is None:
            raise ValueError("A question needs a message")
        if self.kind == "briefing" and self.message is not None:
            raise ValueError("A briefing takes no message")
        return self


class ThreadEvent(BaseModel):
    """First event of every reply: the thread to send back with the next message."""

    thread_id: UUID


class ToolEvent(BaseModel):
    """The assistant started reading farm data; `label` names the source for the user."""

    name: str
    label: str


class TokenEvent(BaseModel):
    content: str


class ProposalEvent(BaseModel):
    """An action the user may confirm. The web runs it through the same endpoint as the manual action;
    the assistant itself never changes anything."""

    id: UUID = Field(default_factory=uuid4)
    kind: ProposalKind
    title: str
    detail: str
    confirm_title: str
    confirm_body: str
    confirm_label: str
    pending_label: str
    success_title: str
    cage_ids: list[UUID] | None = None
    cage_names: list[str] | None = None
    schedule_id: UUID | None = None
    cage_id: UUID | None = None
    is_enabled: bool | None = None


class ChartSeries(BaseModel):
    name: str
    style: SeriesStyle = "solid"
    values: list[float | None]


class ChartBand(BaseModel):
    """The normal range drawn behind a sensor's line; None means no limit on that side."""

    min: float | None = None
    max: float | None = None


class ChartPanel(BaseModel):
    """One axis: a line or bar chart with a one-line summary of what it shows."""

    mark: ChartMark
    title: str
    summary: str
    unit: str = ""
    labels: list[str]
    series: list[ChartSeries] = Field(min_length=1)
    band: ChartBand | None = None
    statuses: list[SensorStatusName] | None = None

    @model_validator(mode="after")
    def check_every_point_has_a_label(self) -> Self:
        lengths = [len(series.values) for series in self.series]
        if self.statuses is not None:
            lengths.append(len(self.statuses))
        if any(length != len(self.labels) for length in lengths):
            raise ValueError("Every series and the statuses must be as long as the labels")
        return self


class ChartMeter(BaseModel):
    """One sensor's value now against its configured bands."""

    sensor: str
    value: float
    status: SensorStatusName
    warning: list[ThresholdBand]
    danger: list[ThresholdBand]
    normal_min: float | None = None
    normal_max: float | None = None
    normal_range: str


class ChartTable(BaseModel):
    """The same data as rows, shown when the user asks for a table."""

    columns: list[str]
    rows: list[list[str]]
    note: str | None = None


class ChartEvent(BaseModel):
    """Data a read tool loaded, for the web to draw under the answer. The numbers never pass through the model."""

    id: UUID = Field(default_factory=uuid4)
    kind: ChartKind
    view: ChartView = "chart"
    title: str
    panels: list[ChartPanel] | None = None
    meters: list[ChartMeter] | None = None
    table: ChartTable

    @model_validator(mode="after")
    def check_data_fits_kind(self) -> Self:
        expected, other = (self.panels, self.meters) if self.kind == "series" else (self.meters, self.panels)
        if not expected or other is not None:
            raise ValueError("A series chart carries only panels, a meters chart only meters")
        return self


class SuggestionsEvent(BaseModel):
    questions: list[str] = Field(min_length=1, max_length=3)


class DoneEvent(BaseModel):
    pass


class ErrorEvent(BaseModel):
    detail: str
