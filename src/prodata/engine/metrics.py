"""Memória e CPU do programa durante a execução (spec 051, RF-5101..5105), sem biblioteca extra.

A memória vem do sistema: conjunto de trabalho do processo no Windows (``GetProcessMemoryInfo``), memória residente
em ``/proc/self/statm`` no Linux. É a memória do **programa inteiro**: o pico de uma caixa medido assim é aproximado
(inclui o que outras partes usaram ao mesmo tempo) e a tela marca com "~" (constituição VI). A caixa que roda num
processo separado (spec 052) tem o pico exato do processo dela.

O amostrador é uma thread só por execução, ligada e desligada por caixa, para medir custar menos de 3% (RF-5105).
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

INTERVAL = 0.05  # 50 ms


class _Counters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _windows_memory() -> int:
    counters = _Counters()
    counters.cb = ctypes.sizeof(_Counters)
    windll = getattr(ctypes, "windll")  # noqa: B009 (só existe no Windows, e o mypy do CI roda no Linux)
    psapi, kernel32 = windll.psapi, windll.kernel32
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    handle = kernel32.GetCurrentProcess()
    if not psapi.GetProcessMemoryInfo(ctypes.c_void_p(handle), ctypes.byref(counters), counters.cb):
        return 0
    return int(counters.WorkingSetSize)


_PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096


def process_memory() -> int:
    """Memória que o programa ocupa agora, em bytes (0 se o sistema não disser)."""
    try:
        if sys.platform == "win32":
            return _windows_memory()
        return int(Path("/proc/self/statm").read_text(encoding="ascii").split()[1]) * int(_PAGE)
    except OSError, ValueError, AttributeError, IndexError:
        return 0


def available_memory() -> int:
    """Memória livre do computador agora, em bytes (spec 061: o resumo da barra avisa quando falta); 0 se o sistema
    não disser."""
    try:
        if sys.platform == "win32":

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (name, ctypes.c_ulonglong)
                    for name in ("total", "free", "page", "page_free", "virtual", "virtual_free", "extended")
                ]

            status = Status()
            status.length = ctypes.sizeof(Status)
            windll = getattr(ctypes, "windll")  # noqa: B009 (só existe no Windows, e o mypy do CI roda no Linux)
            return int(status.free) if windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else 0
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
        return 0
    except OSError, ValueError, AttributeError, IndexError:
        return 0


def cpu_seconds() -> float:
    """Tempo de CPU do processo (todas as threads), em segundos."""
    return time.process_time()


@dataclass
class Reading:
    """O que o amostrador viu durante um trecho: memória no começo, pico e CPU usada."""

    start_bytes: int = 0
    peak_bytes: int = 0
    cpu_s: float = 0.0
    wall_s: float = 0.0

    @property
    def peak_delta(self) -> int:
        """Quanto a memória subiu acima do começo, no pico (nunca negativo)."""
        return max(0, self.peak_bytes - self.start_bytes)


@dataclass
class MemorySampler:
    """Uma thread que lê a memória a cada ``interval`` enquanto há um trecho aberto (``start``/``stop``)."""

    interval: float = INTERVAL
    _peak: int = 0
    _active: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _wake: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None
    _closed: bool = False
    _t0: float = 0.0
    _c0: float = 0.0
    _m0: int = 0

    def _loop(self) -> None:
        while not self._closed:
            self._wake.wait()
            if self._closed:
                return
            current = process_memory()
            with self._lock:
                if self._active and current > self._peak:
                    self._peak = current
            time.sleep(self.interval)

    @property
    def enabled(self) -> bool:
        """``PRODATA_METRICAS=0`` desliga (só para medir quanto as métricas custam, RF-5105)."""
        return os.environ.get("PRODATA_METRICAS", "1") != "0"

    def start(self) -> None:
        if not self.enabled:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="prodata-memoria", daemon=True)
            self._thread.start()
        now = process_memory()
        with self._lock:
            self._m0 = self._peak = now
            self._active = True
        self._t0, self._c0 = time.perf_counter(), cpu_seconds()
        self._wake.set()

    def stop(self) -> Reading:
        if not self.enabled:
            return Reading()
        end = process_memory()
        self._wake.clear()
        with self._lock:
            self._active = False
            peak = max(self._peak, end)
        return Reading(self._m0, peak, cpu_seconds() - self._c0, time.perf_counter() - self._t0)

    def close(self) -> None:
        self._closed = True
        self._wake.set()

    def __enter__(self) -> MemorySampler:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
