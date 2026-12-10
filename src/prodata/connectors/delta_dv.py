"""Deletion vectors do Delta Lake (spec 064, seção D do plano): quais linhas de um arquivo Parquet foram apagadas.

O Fabric liga os deletion vectors por padrão: apagar ou atualizar linhas não reescreve o Parquet, só marca as posições
num bitmap. Formato (protocolo do Delta, "Deletion Vector Format"):

- ``storageType`` ``u``: arquivo ``deletion_vector_<uuid>.bin`` na pasta da tabela (com um prefixo de pasta opcional);
  o UUID vem em Z85 nos últimos 20 caracteres de ``pathOrInlineDv``. ``p``: caminho absoluto. ``i``: o bitmap embutido,
  em Z85;
- no arquivo, a partir de ``offset``: 4 bytes (big-endian) com o tamanho, o bitmap e 4 bytes de CRC-32;
- o bitmap é um ``RoaringBitmapArray``: número mágico 1681511377 (little-endian), quantos bitmaps de 32 bits (int64),
  e para cada um a chave (os 32 bits altos) e o bitmap "roaring" no formato portátil.
"""

from __future__ import annotations

import struct
import uuid
import zlib
from collections.abc import Callable

import numpy as np

from prodata.errors import ProdataError

Z85 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.-:+=^!/*?&<>()[]{}@%$#"
_Z85_INDEX = {c: i for i, c in enumerate(Z85)}
MAGIC = 1681511377
_NO_RUN = 12347
_WITH_RUN = 12346


class DeletionVectorError(ProdataError):
    """Deletion vector que o programa não entende: a leitura vai pelo SQL endpoint."""


def z85_decode(text: str) -> bytes:
    if len(text) % 5:
        raise DeletionVectorError("Deletion vector com Z85 de tamanho inválido.")
    out = bytearray()
    for i in range(0, len(text), 5):
        value = 0
        for ch in text[i : i + 5]:
            value = value * 85 + _Z85_INDEX[ch]
        out += value.to_bytes(4, "big")
    return bytes(out)


def z85_encode(data: bytes) -> str:
    """Só para os testes montarem tabelas (o programa não grava deletion vectors)."""
    out = []
    for i in range(0, len(data), 4):
        value = int.from_bytes(data[i : i + 4], "big")
        chunk = []
        for _ in range(5):
            value, rest = divmod(value, 85)
            chunk.append(Z85[rest])
        out.append("".join(reversed(chunk)))
    return "".join(out)


def dv_file_name(path_or_inline: str) -> str:
    """Caminho relativo à tabela do arquivo de um deletion vector ``u``."""
    prefix, encoded = path_or_inline[:-20], path_or_inline[-20:]
    name = f"deletion_vector_{uuid.UUID(bytes=z85_decode(encoded))}.bin"
    return f"{prefix}/{name}" if prefix else name


def _roaring32(data: memoryview, pos: int) -> tuple[np.ndarray, int]:
    """Um bitmap roaring de 32 bits no formato portátil; devolve os valores e onde ele termina."""
    (cookie,) = struct.unpack_from("<I", data, pos)
    pos += 4
    runs: bytes = b""
    if cookie == _NO_RUN:
        (size,) = struct.unpack_from("<I", data, pos)
        pos += 4
    elif cookie & 0xFFFF == _WITH_RUN:
        size = (cookie >> 16) + 1
        runs = bytes(data[pos : pos + (size + 7) // 8])
        pos += (size + 7) // 8
    else:
        raise DeletionVectorError("Deletion vector com bitmap em formato desconhecido.")
    header = struct.unpack_from(f"<{2 * size}H", data, pos)
    pos += 4 * size
    if cookie == _NO_RUN or size >= 4:  # tabela de posições: dá para pular, já que os blocos vêm em ordem
        pos += 4 * size
    parts = []
    for i in range(size):
        key, card = header[2 * i], header[2 * i + 1] + 1
        is_run = bool(runs) and bool(runs[i // 8] & (1 << (i % 8)))
        if is_run:
            (n,) = struct.unpack_from("<H", data, pos)
            pairs = np.frombuffer(data, dtype="<u2", count=2 * n, offset=pos + 2).astype(np.uint32)
            pos += 2 + 4 * n
            low = np.concatenate(
                [np.arange(s, s + ln + 1, dtype=np.uint32) for s, ln in pairs.reshape(-1, 2)]
            )
        elif card <= 4096:
            low = np.frombuffer(data, dtype="<u2", count=card, offset=pos).astype(np.uint32)
            pos += 2 * card
        else:
            words = np.frombuffer(data, dtype="<u8", count=1024, offset=pos)
            pos += 8192
            low = np.flatnonzero(np.unpackbits(words.view(np.uint8), bitorder="little")).astype(np.uint32)
        parts.append((np.uint32(key) << np.uint32(16)) | low)
    values = np.concatenate(parts) if parts else np.empty(0, dtype=np.uint32)
    return values, pos


def roaring_array(blob: bytes) -> np.ndarray:
    """As posições (int64, em ordem) de um ``RoaringBitmapArray`` serializado."""
    data = memoryview(blob)
    magic, count = struct.unpack_from("<iq", data, 0)
    if magic != MAGIC:
        raise DeletionVectorError("Deletion vector sem o número mágico do Delta.")
    pos, out = 12, []
    for _ in range(count):
        (key,) = struct.unpack_from("<I", data, pos)
        values, pos = _roaring32(data, pos + 4)
        out.append((np.int64(key) << np.int64(32)) | values.astype(np.int64))
    return np.concatenate(out) if out else np.empty(0, dtype=np.int64)


def deleted_rows(descriptor: dict[str, object], read: Callable[[str, int, int], bytes]) -> np.ndarray:
    """As posições apagadas de um arquivo, pelo ``deletionVector`` do ``add``. ``read(caminho, início, fim)`` lê bytes
    relativos à pasta da tabela (``u``) ou ao caminho absoluto (``p``)."""
    kind = str(descriptor.get("storageType", ""))
    where = str(descriptor.get("pathOrInlineDv", ""))
    size = int(descriptor.get("sizeInBytes") or 0)  # type: ignore[call-overload]
    if kind == "i":
        return roaring_array(z85_decode(where)[:size] if size else z85_decode(where))
    if kind not in ("u", "p"):
        raise DeletionVectorError(f"Deletion vector do tipo '{kind}', que o programa não lê.")
    path = dv_file_name(where) if kind == "u" else where
    offset = int(descriptor.get("offset") or 1)  # type: ignore[call-overload]
    raw = read(path, offset, offset + 4 + size + 4)
    (length,) = struct.unpack_from(">I", raw, 0)
    blob = raw[4 : 4 + length]
    (crc,) = struct.unpack_from(">I", raw, 4 + length)
    if zlib.crc32(blob) != crc:
        raise DeletionVectorError("Deletion vector corrompido (o CRC não confere).")
    return roaring_array(blob)


def serialize(positions: list[int]) -> bytes:
    """``RoaringBitmapArray`` com blocos de lista (só para os testes; até 4096 posições por bloco de 16 bits)."""
    by_high: dict[int, list[int]] = {}
    for p in sorted(set(positions)):
        by_high.setdefault(p >> 32, []).append(p & 0xFFFFFFFF)
    out = bytearray(struct.pack("<iq", MAGIC, len(by_high)))
    for high, lows in sorted(by_high.items()):
        blocks: dict[int, list[int]] = {}
        for v in lows:
            blocks.setdefault(v >> 16, []).append(v & 0xFFFF)
        out += struct.pack("<I", high)
        out += struct.pack("<II", _NO_RUN, len(blocks))
        for key, vals in sorted(blocks.items()):
            out += struct.pack("<HH", key, len(vals) - 1)
        offset = 8 + 8 * len(blocks)
        for vals in (blocks[k] for k in sorted(blocks)):
            out += struct.pack("<I", offset)
            offset += 2 * len(vals)
        for key in sorted(blocks):
            out += struct.pack(f"<{len(blocks[key])}H", *blocks[key])
    return bytes(out)
