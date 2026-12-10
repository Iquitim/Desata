"""Spec 066: o modelo da lista da vista Dados (data_model.js), no Node: a árvore de grupos, as subpastas, as séries no
lugar da primeira fonte, as Arquivadas no fim, Ver só esta pasta, a ordem, as linhas achatadas e o filtro Tipo."""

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

FOLDERS = [
    {"id": "fin", "name": "Financeiro", "parent": ""},
    {"id": "fech", "name": "Fechamento", "parent": "fin"},
    {"id": "ano", "name": "2026", "parent": "fech"},
    {"id": "ven", "name": "Vendas", "parent": ""},
]
KINDS = {"file": {"title": "Arquivos"}, "const": {"title": "Constantes"}}


def _src(key: str, folder: str = "", kind: str = "file", **info: Any) -> dict[str, Any]:
    name = key.split(":", 1)[1]
    return {
        "key": key,
        "kind": kind,
        "title": name,
        "name": name,
        "raw": {"name": name},
        "info": {"folder": folder, **info},
        "state": {"tone": "ok"},
    }


SOURCES = [
    _src("file:fechamento_jan.csv", "ano"),
    _src("file:caixa.csv", "fin"),
    _src("file:fechamento_mar.csv", "ano"),
    _src("file:fechamento_fev.csv", "ano"),
    _src("file:despesas.csv", "fech"),
    _src("file:metas.csv", "ven", pinned=True),
    _src("file:solta.csv", ""),
    _src("const:mes", "", kind="const"),
]

PRELUDE = f"""
const F = {json.dumps(FOLDERS)}; const S = {json.dumps(SOURCES)}; const K = {json.dumps(KINDS)};
const opts = (o = {{}}) => ({{ mode: 'folders', folders: F, kinds: K, colorOf: () => 'c', closed: (id, d) => (o.shut || []).includes(id) || (d && !(o.open || []).includes(id)),
  problem: (s) => s.state.tone !== 'ok', sheetsOf: () => [], narrowed: false, series: {{}}, ...o }});
const brief = (nodes) => nodes.map((n) => n.type === 'group' ? [n.id, n.count, n.depth, brief(n.children)] : n.type === 'series' ? ['série:' + n.series.template, n.count, n.depth] : n.type === 'source' ? n.key : n.type);
"""


def _run(tmp_path: Path, body: str) -> Any:
    script = tmp_path / "t.mjs"
    script.write_text(
        f"import * as M from {json.dumps((JS / 'data_model.js').as_uri())};\n"
        f"import * as FI from {json.dumps((JS / 'data_filters.js').as_uri())};\n"
        f"{PRELUDE}\nconst out = (() => {{ {body} }})();\nconsole.log(JSON.stringify(out));\n",
        encoding="utf-8",
    )
    assert NODE is not None
    done = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


def test_folders_with_subfolders_pinned_series_and_loose(tmp_path: Path) -> None:
    got = _run(tmp_path, "return brief(M.buildTree(S, opts()));")
    assert got[0] == ["pinned", 1, 0, ["file:metas.csv"]]
    fin = got[1]
    assert fin[:3] == ["fin", 5, 0]  # as fontes de todos os níveis contam na pasta de cima
    fech = fin[3][0]
    assert fech[:3] == ["fech", 4, 1]
    ano = fech[3][0]
    assert ano[:3] == ["ano", 3, 2] and ano[3] == [["série:fechamento_*.csv", 3, 3]]
    assert fin[3][1] == "file:caixa.csv"  # as subpastas antes das fontes da pasta
    assert got[2][:2] == ["ven", 0]  # a fixada fica só em Fixadas
    assert got[3] == ["loose", 2, 0, ["file:solta.csv", "const:mes"]]
    assert got[4] == "new-folder"


def test_series_take_the_place_of_their_first_file_and_open_in_calendar_order(tmp_path: Path) -> None:
    got = _run(
        tmp_path,
        "const sorted = [...S].sort(M.comparator('name', -1, {}));"
        "const tree = M.buildTree(sorted, opts({ open: ['series:ano:month|fechamento_*.csv'] }));"
        "const rows = M.flatten(tree);"
        "const ano = rows.find((r) => r.id === 'ano'); const i = rows.indexOf(ano);"
        "return { next: rows.slice(i + 1, i + 5).map((r) => r.part || r.type), keys: M.pickableKeys(rows), groups: M.groupIds(tree) };",
    )
    assert got["next"] == ["series", "jan", "fev", "mar"]  # a série abre na ordem dos meses, não na do nome
    assert got["keys"][0] == "file:metas.csv" and "file:fechamento_jan.csv" in got["keys"]
    assert "series:ano:month|fechamento_*.csv" not in got["groups"]  # Recolher tudo mexe só nos grupos
    assert {"fin", "fech", "ano", "ven", "loose", "pinned"} <= set(got["groups"])


def test_closed_groups_hide_their_rows_and_empty_folders_offer_the_drop(tmp_path: Path) -> None:
    got = _run(
        tmp_path,
        "const rows = M.flatten(M.buildTree(S, opts({ shut: ['fin'] })));"
        "return rows.map((r) => r.key || r.id || r.type);",
    )
    assert "fech" not in got and "file:caixa.csv" not in got  # Financeiro fechada esconde tudo de dentro
    assert got[got.index("ven") + 1] == "ven:empty"  # Vendas vazia: "Arraste fontes para cá"


def test_narrowed_hides_empty_groups_and_scope_shows_only_the_folder(tmp_path: Path) -> None:
    got = _run(
        tmp_path,
        "const some = S.filter((s) => s.key.includes('caixa'));"
        "return { narrowed: brief(M.buildTree(some, opts({ narrowed: true }))),"
        " scope: brief(M.buildTree(S.filter((s) => ['fech', 'ano'].includes(s.info.folder)), opts({ scope: 'fech' }))) };",
    )
    assert got["narrowed"] == [["fin", 1, 0, ["file:caixa.csv"]]]  # sem Vendas, sem Sem pasta, sem Nova pasta
    assert got["scope"][0][:3] == ["ano", 3, 0]  # Ver só Fechamento: 2026 sobe para o primeiro nível
    assert got["scope"][1] == "file:despesas.csv"


def test_archived_group_at_the_end_closed_by_default(tmp_path: Path) -> None:
    got = _run(
        tmp_path,
        "const arch = [{ ...S[1], info: { ...S[1].info, archived: true } }];"
        "const tree = M.buildTree(S.slice(2), opts({ archived: arch }));"
        "const last = tree.at(-1);"
        "return { last: [last.id, last.count, last.closed, last.defaultClosed], open: M.buildTree(S.slice(2), opts({ archived: arch, open: ['archived'] })).at(-1).closed };",
    )
    assert got["last"] == ["archived", 1, True, True]
    assert got["open"] is False


def test_kinds_mode_and_no_folders_group_by_type(tmp_path: Path) -> None:
    got = _run(
        tmp_path,
        "return { kinds: brief(M.buildTree(S, opts({ mode: 'kinds' }))).map((g) => (Array.isArray(g) ? g[0] : g)),"
        " none: brief(M.buildTree(S, opts({ folders: [] }))).map((g) => (Array.isArray(g) ? g[0] : g)) };",
    )
    assert got["kinds"] == ["pinned", "kind:file", "kind:const"]
    assert got["none"] == ["pinned", "kind:file", "kind:const", "new-folder"]


def test_comparator_by_column_and_direction(tmp_path: Path) -> None:
    got = _run(
        tmp_path,
        "const deps = { size: (s) => ({ 'caixa.csv': 30, 'solta.csv': 10, 'metas.csv': 20 })[s.title] || 0, folder: (s) => s.info.folder, kind: (s) => s.kind };"
        "const three = S.filter((s) => ['caixa.csv', 'solta.csv', 'metas.csv'].includes(s.title));"
        "return { big: [...three].sort(M.comparator('size', -1, deps)).map((s) => s.title),"
        " small: [...three].sort(M.comparator('size', 1, deps)).map((s) => s.title),"
        " name: [...three].sort(M.comparator('name', 1, deps)).map((s) => s.title), dir: M.SORT_DIR };",
    )
    assert got["big"] == ["caixa.csv", "metas.csv", "solta.csv"]
    assert got["small"] == ["solta.csv", "metas.csv", "caixa.csv"]
    assert got["name"] == ["caixa.csv", "metas.csv", "solta.csv"]
    assert got["dir"]["updated"] == -1 and got["dir"]["name"] == 1  # datas do mais novo; nomes de A a Z


def test_flows_mode_groups_by_flow_with_unused_last(tmp_path: Path) -> None:
    got = _run(
        tmp_path,
        "const flows = [{ open: true, tab: 0, name: 'Aberto', active: true, items: [{ source: S[1], readers: [{ type: 'io.input_data' }] }] },"
        " { open: false, workflow_id: 'w1', name: 'Salvo', items: [{ source: S[4], readers: [] }] }];"
        "const tree = M.flowTree({ flows, unused: [S[6]] }, opts());"
        "return tree.map((g) => [g.id, g.children.map((c) => c.key), Boolean(g.children[0].readers)]);",
    )
    assert got == [
        ["flow:tab:0", ["file:caixa.csv"], True],
        ["flow:w1", ["file:despesas.csv"], True],
        ["flow:unused", ["file:solta.csv"], False],
    ]


def test_filter_kind_puts_excel_apart_and_database_together(tmp_path: Path) -> None:
    got = _run(
        tmp_path,
        "const k = (kind, format) => FI.filterKind({ kind, raw: { format } });"
        "const all = [{ kind: 'file', raw: { format: 'excel' } }, { kind: 'file', raw: { format: 'csv' } }, { kind: 'conn', raw: {} }];"
        "return { kinds: [k('file', 'excel'), k('file', 'csv'), k('query'), k('conn'), k('jiraconn'), k('api')],"
        " excel: FI.applyFilters(all, { kinds: ['excel'] }, { kindOf: FI.filterKind, uses: () => [] }).length,"
        " db: FI.applyFilters(all, { kinds: ['db'] }, { kindOf: FI.filterKind, uses: () => [] }).length };",
    )
    assert got["kinds"] == ["excel", "file", "db", "db", "jira", "api"]
    assert got["excel"] == 1 and got["db"] == 1
