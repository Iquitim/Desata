"""Caixa Data e hora (spec 062, RF-6241..6250): cartões com as perguntas comuns sobre tempo.

A configuração fica aqui; as contas estão em ``engine/datetime_recipes.py`` (as mesmas na memória e em partes), o tempo
útil em ``engine/business_time.py`` e o SQL em ``nodes/datetime_sql.py``.
"""

from __future__ import annotations

from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from prodata.engine import business_time, datetime_recipes
from prodata.forms import ui
from prodata.nodes.base import LazyOutput, NodeContext, NodeOutput, ToolConfig, lazy_of, tool

Recipe = Literal["convert", "parts", "diff", "shift", "round", "combine", "bands", "business"]
RECIPES: dict[str, str] = {
    "convert": "Converter texto em data/hora",
    "parts": "Separar em partes",
    "diff": "Quanto tempo entre duas",
    "shift": "Somar ou tirar tempo",
    "round": "Arredondar",
    "combine": "Juntar data e hora",
    "bands": "Faixa de horário",
    "business": "Horário comercial",
}
PART_LABELS: dict[str, str] = {
    "date": "Data",
    "time": "Hora",
    "year": "Ano",
    "month": "Mês",
    "month_name": "Nome do mês",
    "day": "Dia",
    "weekday": "Dia da semana (1 = segunda)",
    "weekday_name": "Nome do dia",
    "week": "Semana do ano",
    "quarter": "Trimestre",
    "hour": "Hora do dia (0–23)",
    "minute": "Minuto",
    "year_month": "Ano-mês",
}
Part = Literal[
    "date", "time", "year", "month", "month_name", "day", "weekday", "weekday_name", "week", "quarter", "hour",
    "minute", "year_month",
]  # fmt: skip
clock_seconds = business_time.clock_seconds


class PartItem(BaseModel):
    part: Part = Field("year", title="Parte", json_schema_extra=ui(labels=PART_LABELS))
    name: str = Field("", title="Nome da coluna", json_schema_extra=ui(placeholder="sugerido"))


class Band(BaseModel):
    name: str = Field("", title="Nome")
    start: str = Field("00:00", title="Começa às", json_schema_extra=ui(placeholder="08:00"))

    @field_validator("start")
    @classmethod
    def _clock(cls, value: str) -> str:
        clock_seconds(value)
        return value.strip()


DEFAULT_BANDS = [
    Band(name="Madrugada", start="00:00"),
    Band(name="Manhã", start="06:00"),
    Band(name="Tarde", start="12:00"),
    Band(name="Noite", start="18:00"),
]


class WorkDay(BaseModel):
    """O expediente de um dia da semana (0 = segunda)."""

    day: int = Field(0, ge=0, le=6, title="Dia")
    on: bool = Field(True, title="Tem expediente")
    start: str = Field("08:00", title="Entrada")
    end: str = Field("18:00", title="Saída")
    lunch_start: str = Field("", title="Almoço de")
    lunch_end: str = Field("", title="Almoço até")

    @model_validator(mode="after")
    def _times(self) -> WorkDay:
        if not self.on:
            return self
        start, end = clock_seconds(self.start), clock_seconds(self.end)
        day = business_time.WEEKDAYS[self.day]
        if end <= start:
            raise ValueError(f"No expediente de {day}, a saída precisa ser depois da entrada.")
        if bool(self.lunch_start.strip()) != bool(self.lunch_end.strip()):
            raise ValueError(
                f"No expediente de {day}, preencha o começo e o fim do almoço (ou deixe os dois vazios)."
            )
        if self.lunch_start.strip():
            lunch_start, lunch_end = clock_seconds(self.lunch_start), clock_seconds(self.lunch_end)
            if not start <= lunch_start < lunch_end <= end:
                raise ValueError(f"No expediente de {day}, o almoço precisa ficar dentro do expediente.")
        return self

    def shift(self) -> business_time.Shift:
        if not self.on:
            return business_time.Shift(False, 0, 0)
        lunch = (
            (clock_seconds(self.lunch_start), clock_seconds(self.lunch_end))
            if self.lunch_start.strip()
            else (0, 0)
        )
        return business_time.Shift(True, clock_seconds(self.start), clock_seconds(self.end), *lunch)


def default_week() -> list[WorkDay]:
    return [WorkDay(day=d, on=d < 5) for d in range(7)]


Unit = Literal["minutes", "hours", "days", "duration"]
UNIT_LABELS = {"minutes": "Minutos", "hours": "Horas", "days": "Dias", "duration": "Duração (1:30:00)"}
ShiftUnit = Literal["seconds", "minutes", "hours", "days", "business_days", "weeks", "months", "years"]
SHIFT_LABELS = {
    "seconds": "Segundos", "minutes": "Minutos", "hours": "Horas", "days": "Dias", "business_days": "Dias úteis",
    "weeks": "Semanas", "months": "Meses", "years": "Anos",
}  # fmt: skip
Period = Literal["minute", "5min", "15min", "30min", "hour", "day", "week", "month"]
PERIOD_LABELS = {
    "minute": "Minuto", "5min": "5 minutos", "15min": "15 minutos", "30min": "30 minutos", "hour": "Hora",
    "day": "Dia", "week": "Semana (começa na segunda)", "month": "Mês",
}  # fmt: skip
ONE_COLUMN = ["convert", "parts", "shift", "round", "bands"]
_HOLIDAY_RECIPES = ["diff", "shift", "business"]


class DateTimeConfig(ToolConfig):
    recipe: Recipe = Field(
        "convert",
        title="O que você quer fazer?",
        json_schema_extra=ui(widget="recipe_cards", source="datetime"),
    )
    column: str = Field(
        "", title="Coluna", json_schema_extra=ui(widget="column", show_if={"recipe": ONE_COLUMN})
    )
    # Converter texto em data/hora (RF-6242)
    text_format: str = Field(
        "auto",
        title="Formato do texto",
        description="Automático: o programa acha o formato nas primeiras linhas. Ou escolha um, ou escreva o seu.",
        json_schema_extra=ui(widget="datetime_format", source="result_type", show_if={"recipe": ["convert"]}),
    )
    result_type: Literal["Date", "Datetime", "Time", "Duration"] = Field(
        "Datetime",
        title="Tipo do resultado",
        json_schema_extra=ui(
            labels={"Date": "Data", "Datetime": "Data e hora", "Time": "Hora", "Duration": "Duração"},
            show_if={"recipe": ["convert"]},
        ),
    )
    # Separar em partes (RF-6243)
    parts: list[PartItem] = Field(
        default_factory=lambda: [PartItem(part="date"), PartItem(part="hour")],
        title="Partes",
        json_schema_extra=ui(widget="datetime_parts", source="column", show_if={"recipe": ["parts"]}),
    )
    # Quanto tempo entre duas (RF-6244) e tempo útil (RF-6249)
    start: str = Field(
        "", title="Início", json_schema_extra=ui(widget="column", show_if={"recipe": ["diff", "business"]})
    )
    end_now: bool = Field(
        False, title="Até agora", description="O fim é o momento em que o fluxo roda.",
        json_schema_extra=ui(show_if={"recipe": ["diff"]}),
    )  # fmt: skip
    end: str = Field(
        "",
        title="Fim",
        description="No horário comercial, vazio = dentro ou fora do expediente para o início.",
        json_schema_extra=ui(widget="column", show_if={"recipe": ["diff", "business"], "end_now": [False]}),
    )
    unit: Unit = Field(
        "hours",
        title="Resultado em",
        json_schema_extra=ui(labels=UNIT_LABELS, show_if={"recipe": ["diff", "business"]}),
    )
    business_days: bool = Field(
        False,
        title="Só dias úteis",
        description="Conta os dias úteis do início até o fim, sem fins de semana e feriados.",
        json_schema_extra=ui(show_if={"recipe": ["diff"], "unit": ["days"]}),
    )
    # Somar ou tirar tempo (RF-6245)
    amount: float = Field(1, title="Quanto", json_schema_extra=ui(show_if={"recipe": ["shift"]}))
    amount_column: str = Field(
        "",
        title="Ou a quantidade de uma coluna",
        json_schema_extra=ui(widget="column", show_if={"recipe": ["shift"]}),
    )
    shift_unit: ShiftUnit = Field(
        "days", title="Unidade", json_schema_extra=ui(labels=SHIFT_LABELS, show_if={"recipe": ["shift"]})
    )
    # Arredondar (RF-6246)
    period: Period = Field(
        "hour", title="Período", json_schema_extra=ui(labels=PERIOD_LABELS, show_if={"recipe": ["round"]})
    )
    round_mode: Literal["start", "nearest"] = Field(
        "start",
        title="Como",
        json_schema_extra=ui(
            labels={"start": "Para o início do período", "nearest": "Para o mais próximo"},
            show_if={"recipe": ["round"]},
        ),
    )
    # Juntar data e hora (RF-6247)
    date_column: str = Field(
        "", title="Coluna da data", json_schema_extra=ui(widget="column", show_if={"recipe": ["combine"]})
    )
    time_column: str = Field(
        "", title="Coluna da hora", json_schema_extra=ui(widget="column", show_if={"recipe": ["combine"]})
    )
    empty_time: Literal["midnight", "null"] = Field(
        "midnight",
        title="Hora vazia",
        json_schema_extra=ui(
            labels={"midnight": "Vale 00:00", "null": "Resultado vazio"}, show_if={"recipe": ["combine"]}
        ),
    )
    # Faixa de horário (RF-6248)
    bands: list[Band] = Field(
        default_factory=lambda: [b.model_copy() for b in DEFAULT_BANDS],
        title="Faixas",
        description="Cada faixa vai do seu começo até o começo da próxima; a última vai até a meia-noite.",
        json_schema_extra=ui(widget="time_bands", show_if={"recipe": ["bands"]}),
    )
    # Horário comercial (RF-6249)
    schedule: list[WorkDay] = Field(
        default_factory=default_week,
        title="Expediente",
        json_schema_extra=ui(widget="work_week", show_if={"recipe": ["business"]}),
    )
    place: str = Field(
        "BR",
        title="Feriados de",
        description="BR, a sigla da UF ou o código do município (7 dígitos), como na caixa de feriados.",
        json_schema_extra=ui(show_if={"recipe": _HOLIDAY_RECIPES}),
    )
    target: str = Field(
        "",
        title="Nome da coluna nova",
        description="Vazio = um nome sugerido. Na conversão, vazio troca a própria coluna.",
        json_schema_extra=ui(placeholder="sugerido"),
    )

    @field_validator("bands")
    @classmethod
    def _bands(cls, bands: list[Band]) -> list[Band]:
        if not bands:
            return bands
        starts = [clock_seconds(b.start) for b in bands]
        if starts[0] != 0:
            raise ValueError("A primeira faixa precisa começar às 00:00: senão a madrugada fica sem faixa.")
        if any(b <= a for a, b in pairwise(starts)):
            raise ValueError("As faixas precisam estar em ordem e não podem começar no mesmo horário.")
        if any(not b.name.strip() for b in bands):
            raise ValueError("Dê um nome para cada faixa.")
        return bands

    @field_validator("schedule")
    @classmethod
    def _week(cls, schedule: list[WorkDay]) -> list[WorkDay]:
        if schedule and sorted(d.day for d in schedule) != list(range(7)):
            raise ValueError("O expediente precisa ter os sete dias da semana, um de cada.")
        return schedule

    def week(self) -> list[business_time.Shift]:
        days = {d.day: d for d in self.schedule} or {d.day: d for d in default_week()}
        return [days[i].shift() for i in range(7)]


def _annotate(cfg: DateTimeConfig) -> str:
    return RECIPES[cfg.recipe]


@tool(
    type="prep.datetime",
    name="DateTime",
    category="prep",
    icon="clock",
    description=(
        "Data e hora sem fórmula: converter texto, separar em partes, tempo entre duas, somar tempo, arredondar, "
        "juntar data e hora, faixas de horário e horário comercial."
    ),
    config=DateTimeConfig,
    explainer="datetime",
    annotate=_annotate,
)
def datetime_tool(ctx: NodeContext, cfg: DateTimeConfig) -> NodeOutput:
    planned = datetime_recipes.apply(ctx.input().lazy(), cfg, _holidays(ctx, cfg))
    return NodeOutput(tables={"out": planned.frame.collect()}, extra=planned.extra())


@lazy_of("prep.datetime")
def datetime_lazy(ctx: NodeContext, cfg: DateTimeConfig) -> LazyOutput:
    planned = datetime_recipes.apply(ctx.lazy_input(), cfg, _holidays(ctx, cfg))
    return LazyOutput(tables={"out": planned.frame}, extra=planned.extra(counted=False))


def _holidays(ctx: NodeContext, cfg: DateTimeConfig) -> datetime_recipes.HolidaysFor:
    edits = business_time.edits_for(ctx.team_holidays, ctx.catalog_root)
    return lambda first, last: business_time.holiday_dates(first, last, cfg.place, edits)
