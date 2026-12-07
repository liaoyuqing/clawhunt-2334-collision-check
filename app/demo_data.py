"""Deterministic synthetic dataset generator (10^5 fake leads).

Every value here is fabricated: company names are assembled from a fixed
token pool, USCCs start with the literal DEMO, and phone numbers are a
counter (1xxxxxxxxxx) hashed with the deployment salt. No real person or
company is represented.
"""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Iterable, Sequence

from app.hashing import hash_mobile
from app.normalize import normalize_company_name

CITIES = [
    "杭州", "宁波", "温州", "嘉兴", "绍兴", "金华", "台州", "苏州", "南京", "无锡",
    "常州", "南通", "合肥", "上海", "武汉", "长沙", "成都", "重庆", "西安", "郑州",
    "青岛", "济南", "福州", "厦门", "天津", "北京", "深圳", "广州", "东莞", "佛山",
    "珠海", "昆明", "贵阳", "南昌", "太原", "石家庄", "沈阳", "大连", "哈尔滨", "兰州",
]

_BRAND_HEAD = list("星云恒智远金华博正安嘉瑞启")
_BRAND_TAIL = list("河启达合岚诚信能泰宁成越源")

_INDUSTRY = [
    "科技", "智造", "信息", "电子", "新材料", "环保", "物流", "贸易", "文化", "教育",
    "医疗", "健康", "能源", "机械", "食品", "农业", "建筑", "装饰", "供应链", "软件",
]

_SUFFIX = ["有限公司", "股份有限公司", "有限责任公司", "集团有限公司"]

_STAGES = [(1, "new"), (2, "following"), (3, "won"), (4, "lost")]
_STAGE_WEIGHTS = [45, 30, 10, 15]

LEAD_COLUMNS = (
    "id, org_id, site_id, company_name, company_name_norm, uscc, "
    "contact_mobile_hash, owner_user_id, is_public_pool, stage, "
    "registered_at, lost_closed_at, created_at, created_by, updated_at, deleted_at"
)


def demo_user_rows(org_id: uuid.UUID, count: int = 20) -> list[tuple]:
    """(id, org_id, display_name) for the fake sales reps."""
    return [
        (uuid.uuid4(), org_id, f"演示顾问{index:02d}")
        for index in range(1, count + 1)
    ]


def demo_lead_rows(
    org_id: uuid.UUID,
    site_ids: Sequence[uuid.UUID],
    owner_ids: Sequence[uuid.UUID],
    count: int,
    salt: str,
    seed: int = 20261207,
    now: datetime | None = None,
) -> Iterable[tuple]:
    """Yield COPY-ready tuples for the leads table."""
    rng = random.Random(seed)
    now = now or datetime.now(timezone.utc)
    for index in range(count):
        name = (
            rng.choice(CITIES)
            + rng.choice(_BRAND_HEAD)
            + rng.choice(_BRAND_TAIL)
            + rng.choice(_INDUSTRY)
            + rng.choice(_SUFFIX)
        )
        uscc = f"DEMO{index:08d}{rng.randrange(16 ** 6):06X}"
        mobile_hash = hash_mobile(f"1{index:010d}", salt)
        owner_id = rng.choice(owner_ids)
        is_public = rng.random() < 0.2
        stage = rng.choices([s[1] for s in _STAGES], weights=_STAGE_WEIGHTS, k=1)[0]
        registered_at = now - timedelta(days=rng.randint(0, 365))
        lost_closed_at = None
        if stage == "lost":
            lost_closed_at = now - timedelta(days=rng.randint(0, 180))
        yield (
            uuid.uuid4(),
            org_id,
            rng.choice(site_ids),
            name,
            normalize_company_name(name),
            uscc,
            mobile_hash,
            owner_id,
            is_public,
            stage,
            registered_at,
            lost_closed_at,
            registered_at,
            owner_id,
            registered_at,
            None,
        )


def copy_rows(connection, table: str, columns: str, rows: Iterable[tuple]) -> int:
    """COPY rows through a psycopg3 connection; returns the row count."""
    written = 0
    with connection.cursor().copy(f"COPY {table} ({columns}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)
            written += 1
    connection.commit()
    return written

