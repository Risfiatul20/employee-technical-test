"""Idempotent demo seed: two users and two pre-indexed reports."""

from __future__ import annotations

import logging
from typing import Any

from . import db, rag
from .auth import hash_password
from .llm import mock_analyze

logger = logging.getLogger(__name__)

CIT30_REPORT = """Project: CIT-30
Technician Work Report
Pada hari ini teknisi telah menyelesaikan instalasi access point di lokasi pelanggan. Konfigurasi VLAN masih dalam proses pengerjaan. Pengujian koneksi jaringan belum dilakukan karena akses ke switch utama belum diberikan oleh tim terkait. Dokumentasi pekerjaan juga belum dibuat."""

NET14_REPORT = """Project: NET-14
SOW: NET-14-004
Pada hari ini tim melakukan perawatan jaringan inti di gedung operasional. Penggantian modul SFP pada switch distribusi telah selesai dikerjakan. Konfigurasi ulang routing BGP masih dalam proses pengerjaan. Pengujian failover belum dilakukan karena menunggu jadwal pemeliharaan dari tim data center. Backup konfigurasi perangkat belum dibuat karena akses ke server TFTP belum diberikan."""

DEMO_USERS = (
    ("Demo Admin", "admin@halcom.local", "Admin123!", "admin"),
    ("Demo Technician", "tech@halcom.local", "Tech123!", "technician"),
)


def _seed_report(report_text: str) -> int:
    analysis: dict[str, Any] = mock_analyze(report_text)
    report_id = db.save_report(
        user_id=None,
        session_id=db.SEED_SESSION,
        report_text=report_text,
        analysis=analysis,
        llm_mode="mock",
    )
    rag.index_report(report_id, {**analysis, "report_text": report_text})
    return report_id


def seed_demo_data() -> None:
    if not db.is_empty():
        return
    for name, email, password, role in DEMO_USERS:
        if db.get_user_by_email(email) is None:
            db.create_user(name, email, hash_password(password), role)
    _seed_report(CIT30_REPORT)
    _seed_report(NET14_REPORT)
    logger.info("Demo data seeded: 2 users, 2 reports.")
