"""パッケージ製造実績の検索。

対象は ``te_package_base_new``（パッケージ基本情報）**1 テーブルだけ**。
第２工場製造実績が 2 つのテーブルを結合していたのに対し、
こちらは 1 行がそのまま 1 件になる。

絞り込みの規則は React 版（``react_src/src/PackageReport/filterPackageLotRows.ts``）に
そろえてある。**同じ条件で Web と Android が違う結果を出すと現場が混乱する。**
"""
from __future__ import annotations

import datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.entities.te_package_base_new.model import TePackageBaseNew
from app.schemas.package_report_result import (
    PackageLotPartInfo,
    PackageReportResultResponse,
    PackageReportResultRow,
)

# 上限を指定しなかったときに使う件数。
# 第２工場製造実績と同じ値にしてある（画面の作りが同じで、件数の規模も近いため）。
DEFAULT_LIMIT = 2000

# 指定できる上限の最大。これ以上は受け付けない（422）。
MAX_LIMIT = 5000


def _to_float(value: Any) -> float | None:
    """jsonb から出てきた数量を float にする。数値でなければ None。

    **ここで例外を投げないこと。** ``lot_part_info`` は jsonb なので、
    DB 側に型の縛りが無い。古い行に文字列が入っていても、
    その 1 件の数量が空欄になるだけで済むようにしてある。
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _to_parts(raw: Any) -> list[PackageLotPartInfo]:
    """``lot_part_info``（jsonb）を使用部品の一覧にする。

    DB が NULL／配列でない／要素が壊れている、のいずれでも**空や欠けで返す**。
    1 行の部品情報が壊れているせいで一覧全体が 500 になるのは割に合わない。
    """
    if not isinstance(raw, list):
        return []

    parts: list[PackageLotPartInfo] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        lot_no = entry.get("part_lot_no")
        if isinstance(lot_no, bool) or not isinstance(lot_no, int):
            # 部品ロットNO が無い要素は、画面に出しても何も指さない
            continue
        parts.append(
            PackageLotPartInfo(
                part_lot_no=lot_no,
                out_quantity=_to_float(entry.get("out_quantity")),
                use_quantity=_to_float(entry.get("use_quantity")),
                rem_quantity=_to_float(entry.get("rem_quantity")),
            )
        )
    return parts


def _apply_filters(
    stmt: Select,
    *,
    make_year: int,
    lot_status: str | None,
    organic_class: str | None,
    work_date: datetime.date | None,
    item_no: int | None,
) -> Select:
    """検索条件を足す。

    ### 年度は作業日の西暦年
    ``te_package_base_new`` に年度の列は無い。React 版も ``work_date`` の
    先頭 4 桁を年として扱っているので、同じにしてある
    （``filterPackageLotRows.ts`` の ``matchesPackageLotWorkDateYear``）。

    **``extract(year from work_date)`` を使っていない。** 列に関数を掛けると
    ``work_date`` の索引が効かなくなるうえ、SQLAlchemy の ``func.extract`` は
    ``extract(:p, col)`` という PostgreSQL では通らない形を吐く。
    代わりに ``1/1 以上 翌年の 1/1 未満`` の範囲で絞っている。
    結果は同じで、索引もそのまま効く。

    **年度は必須。** 作業日は ``not null`` の列なので、
    範囲条件で漏れる行は無い。
    """
    stmt = stmt.where(
        TePackageBaseNew.work_date >= datetime.date(make_year, 1, 1),
        TePackageBaseNew.work_date < datetime.date(make_year + 1, 1, 1),
    )
    if lot_status is not None:
        stmt = stmt.where(TePackageBaseNew.lot_status == lot_status)
    if organic_class is not None:
        stmt = stmt.where(TePackageBaseNew.organic_class == organic_class)
    if work_date is not None:
        stmt = stmt.where(TePackageBaseNew.work_date == work_date)
    if item_no is not None:
        stmt = stmt.where(TePackageBaseNew.item_no == item_no)
    return stmt


def _to_row(pkg: TePackageBaseNew) -> PackageReportResultRow:
    return PackageReportResultRow(
        product_no=pkg.product_no,
        lot_status=pkg.lot_status,
        organic_class=pkg.organic_class,
        item_no=pkg.item_no,
        product_name=pkg.product_name,
        work_date=pkg.work_date,
        complete_quantity=pkg.complete_quantity,
        sample_quantity=pkg.sample_quantity,
        fail_quantity=pkg.fail_quantity,
        use_tea_no=pkg.use_tea_no,
        part_name=pkg.part_name,
        remarks=pkg.remarks,
        lot_part_info=_to_parts(pkg.lot_part_info),
    )


def search_package_report_result(
    session: Session,
    *,
    make_year: int,
    lot_status: str | None = None,
    organic_class: str | None = None,
    work_date: datetime.date | None = None,
    item_no: int | None = None,
    limit: int = DEFAULT_LIMIT,
) -> PackageReportResultResponse:
    """パッケージ製造実績を検索する。

    並びは **製造NO の昇順**。製造NO は主キーなので、これだけで並びが一意に決まる
    （第２工場製造実績はロットNO を第 2 キーに足していたが、こちらは要らない）。

    全件数は上限とは別に数える。「ちょうど上限と同じ件数だった」のか
    「上限で切られた」のかを呼び元が区別できるようにするため。
    """
    filters = dict(
        make_year=make_year,
        lot_status=lot_status,
        organic_class=organic_class,
        work_date=work_date,
        item_no=item_no,
    )

    total = session.scalar(
        _apply_filters(select(func.count()).select_from(TePackageBaseNew), **filters)
    ) or 0

    stmt = (
        _apply_filters(select(TePackageBaseNew), **filters)
        .order_by(TePackageBaseNew.product_no)
        .limit(limit)
    )

    rows = [_to_row(pkg) for pkg in session.scalars(stmt)]

    return PackageReportResultResponse(
        total=total,
        limit=limit,
        truncated=total > len(rows),
        rows=rows,
    )
