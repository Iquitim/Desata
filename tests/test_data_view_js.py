"""Spec 066: as contas da vista Dados (árvore de pastas, séries de arquivos, filtros e busca), no Node."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

JS = Path(__file__).resolve().parents[1] / "src" / "prodata" / "web" / "js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="sem Node")


def _run(tmp_path: Path, module: str, body: str) -> Any:
    script = tmp_path / "t.mjs"
    script.write_text(
        f"import * as M from {json.dumps((JS / module).as_uri())};\nconst out = (() => {{ {body} }})();\n"
        "console.log(JSON.stringify(out));\n",
        encoding="utf-8",
    )
    assert NODE is not None
    done = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


FOLDERS = [
    {"id": "fin", "name": "Financeiro", "parent": ""},
    {"id": "fech", "name": "Fechamento", "parent": "fin"},
    {"id": "ano", "name": "2026", "parent": "fech"},
    {"id": "ven", "name": "Vendas", "parent": ""},
    {"id": "sub", "name": "Sul", "parent": "ven"},
]


def test_tree_paths_counts_and_where_a_folder_can_go(tmp_path: Path) -> None:
    sources = [
        {"key": "a", "info": {"folder": "fin"}},
        {"key": "b", "info": {"folder": "ano"}},
        {"key": "c", "info": {"folder": "ven"}},
    ]
    got = _run(
        tmp_path,
        "data_tree.js",
        f"const F = {json.dumps(FOLDERS)}; const S = {json.dumps(sources)};"
        "return { path: M.pathText(F, 'ano'), depth: M.depthOf(F, 'ano'), sub: M.subtreeIds(F, 'fin'),"
        " count: M.sourcesIn(F, S, 'fin').map((s) => s.key), height: M.heightOf(F, 'fin'),"
        " fechTo: M.moveTargets(F, 'fech'), anoTo: M.moveTargets(F, 'ano'), child: M.canHaveChild(F, 'ano'),"
        " flat: M.flatTree(F).map((x) => x.folder.id + ':' + x.level) };",
    )
    assert got["path"] == "Financeiro › Fechamento › 2026" and got["depth"] == 3
    assert sorted(got["sub"]) == ["ano", "fech", "fin"] and got["height"] == 3
    assert sorted(got["count"]) == ["a", "b"]  # a fonte de 2026 conta em Financeiro
    assert got["fechTo"] == ["", "fin", "ven"]  # Fechamento tem 2 níveis: não cabe dentro de Sul (nível 2)
    assert got["anoTo"] == ["", "fin", "fech", "ven", "sub"]
    assert got["child"] is False
    assert got["flat"] == ["fin:1", "fech:2", "ano:3", "ven:1", "sub:2"]


def test_folder_whose_parent_vanished_shows_at_the_root(tmp_path: Path) -> None:
    folders = [{"id": "x", "name": "Órfã", "parent": "sumiu"}, {"id": "y", "name": "Filha", "parent": "x"}]
    got = _run(
        tmp_path,
        "data_tree.js",
        f"return M.flatTree({json.dumps(folders)}).map((x) => x.folder.id + ':' + x.level);",
    )
    assert got == ["x:1", "y:2"]


def _files(names: list[str]) -> list[dict[str, Any]]:
    return [{"kind": "file", "key": f"file:{n}", "name": n, "raw": {"name": n}} for n in names]


SPLITS = [
    ("fechamento_jan.csv", "fechamento_*.csv", "month", "jan"),
    ("fechamento_Março.csv", "fechamento_*.csv", "month", "mar"),
    ("vendas_2026-01.xlsx", "vendas_*.xlsx", "ym", "jan/2026"),
    ("vendas_202602.xlsx", "vendas_*.xlsx", "ym", "fev/2026"),
    ("extrato_03-2026.csv", "extrato_*.csv", "ym", "mar/2026"),
    ("caixa_jan2026.csv", "caixa_*.csv", "ym", "jan/2026"),
    ("posicao_2026-01-31.parquet", "posicao_*.parquet", "date", "31/01/2026"),
    ("balanco_2025.xlsx", "balanco_*.xlsx", "year", "2025"),
    ("parte1.csv", "parte*.csv", "num", "1"),
    ("mercado_central.csv", None, None, None),
    ("2026-01.csv", None, None, None),
]


@pytest.mark.parametrize(("name", "template", "kind", "label"), SPLITS)
def test_the_part_that_varies(
    tmp_path: Path, name: str, template: str | None, kind: str | None, label: str | None
) -> None:
    got = _run(tmp_path, "data_series.js", f"return M.splitName({json.dumps(name)});")
    if template is None:
        assert got is None
    else:
        assert (got["template"], got["kind"], got["label"]) == (template, kind, label)


def test_a_month_series_in_calendar_order_with_the_gap(tmp_path: Path) -> None:
    months = ["jan", "fev", "mar", "abr", "mai", "jul", "ago", "set", "out", "nov", "dez"]  # sem junho
    names = [f"fechamento_{m}.csv" for m in sorted(months)] + ["outro.csv", "fechamento_jan.xlsx"]
    got = _run(
        tmp_path,
        "data_series.js",
        f"const r = M.groupSeries({json.dumps(_files(names))});"
        "return { n: r.series.length, s: r.series[0], gaps: M.gapsText(r.series[0].gaps), rest: r.rest.map((x) => x.name) };",
    )
    assert got["n"] == 1
    assert [i["label"] for i in got["s"]["items"]] == months
    assert got["s"]["summary"] == "fechamento_*.csv · 11 arquivos · jan a dez"
    assert got["gaps"] == "falta: jun"
    assert sorted(got["rest"]) == ["fechamento_jan.xlsx", "outro.csv"]  # outro formato não entra na série


def test_two_files_are_not_a_series_and_separating_or_turning_off_works(tmp_path: Path) -> None:
    three = _files(["vendas_2026-01.xlsx", "vendas_2026-02.xlsx", "vendas_2026-04.xlsx"])
    got = _run(
        tmp_path,
        "data_series.js",
        f"const T = {json.dumps(three)};"
        "const id = M.groupSeries(T).series[0].id;"
        "return { two: M.groupSeries(T.slice(0, 2)).series.length, gaps: M.groupSeries(T).series[0].gaps,"
        " sep: M.groupSeries(T, { separated: [id] }).series.length, off: M.groupSeries(T, { off: true }).rest.length };",
    )
    assert got["two"] == 0 and got["gaps"] == ["mar/2026"] and got["sep"] == 0 and got["off"] == 3


def test_search_finds_by_column_folder_and_flow(tmp_path: Path) -> None:
    source = {
        "kind": "file",
        "title": "Clientes",
        "name": "clientes.csv",
        "meta": "CSV",
        "usageKey": "clientes.csv",
        "info": {"owner": "Ana Lima"},
    }
    got = _run(
        tmp_path,
        "data_filters.js",
        f"const s = {json.dumps(source)};"
        "const deps = { folderPath: () => 'Financeiro › Fechamento', uses: () => [{ workflow: 'Conciliação' }],"
        " columns: () => ['id', 'CNPJ_cliente', 'valor'] };"
        "const hit = (q) => M.searchHit(s, q, deps);"
        "return { col: hit('coluna:cnpj'), colAndText: hit('clientes coluna:cnpj'), noCol: hit('coluna:cpf'),"
        " folder: hit('fechamento'), flow: hit('concilia'), owner: hit('ana'), plain: hit('cnpj'), none: hit('xyz') };",
    )
    assert got["col"]["field"] == "column" and got["col"]["text"] == "CNPJ_cliente"
    assert got["colAndText"]["field"] == "title" and got["noCol"] is None
    assert (
        got["folder"]["field"] == "folder"
        and got["flow"]["field"] == "flow"
        and got["owner"]["field"] == "owner"
    )
    assert got["plain"]["field"] == "column"  # sem "coluna:", a coluna também acha
    assert got["none"] is None


def test_filters_combine_and_archived_stay_out(tmp_path: Path) -> None:
    now = 1_800_000_000_000
    day = 86_400_000
    sources = [
        {"key": "a", "kind": "file", "info": {}, "t": now - 2 * day, "uses": ["f1"]},
        {"key": "b", "kind": "file", "info": {"pinned": True}, "t": now - 100 * day, "uses": []},
        {"key": "c", "kind": "query", "info": {}, "t": now - 40 * day, "uses": ["f2"]},
        {"key": "d", "kind": "file", "info": {"archived": True}, "t": now, "uses": ["f1"]},
    ]
    got = _run(
        tmp_path,
        "data_filters.js",
        f"const S = {json.dumps(sources)}; const now = {now};"
        "const deps = { hasProblem: () => false, isUnused: (s) => !s.uses.length,"
        " uses: (s) => s.uses.map((w) => ({ workflow_id: w, workflow: w })), updatedAt: (s) => s.t, now };"
        "const keys = (f) => M.applyFilters(S, f, deps).map((s) => s.key);"
        "return { all: keys({}), files: keys({ kinds: ['file'] }), old30files: keys({ kinds: ['file'], updated: 'old30' }),"
        " flow: keys({ flows: ['f1'] }), withArch: keys({ flows: ['f1'], archived: true }), unused: keys({ state: 'unused' }),"
        " counts: M.countsFor(S, { updated: 'old30' }, 'kinds', ['file', 'query'], deps),"
        " active: M.activeCount({ ...M.noFilters(), kinds: ['file'], updated: 'old90' }),"
        " ten: M.inUpdated(now - 10 * 86400000, 'old30', now), fifty: M.inUpdated(now - 50 * 86400000, 'old30', now) };",
    )
    assert got["all"] == ["a", "b", "c"]
    assert got["files"] == ["a", "b"] and got["old30files"] == ["b"]
    assert got["flow"] == ["a"] and got["withArch"] == ["a", "d"]
    assert got["unused"] == ["b"]
    assert got["counts"] == {"file": 1, "query": 1} and got["active"] == 2
    assert got["ten"] is False and got["fifty"] is True
