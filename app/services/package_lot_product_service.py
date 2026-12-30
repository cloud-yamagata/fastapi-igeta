"""パッケージロット指示（製造 ＞ パッケージロット指示。Android アプリ）。

仕様は ``D:\\kotlin\\パッケージロット投入指示.txt``。

### 1 回の登録で書くもの

| 順 | テーブル | 何をするか |
| --- | --- | --- |
| ① | ``package_no``          | 行を足して**製造NO を採番**する |
| ② | ``te_package_base_new`` | パッケージ基本情報を 1 行足す |
| ③ | ``te_store_inventory``  | 使った梱包の ``status`` を ``1`` に変える |
| ④ | ``te_store_history``    | 梱包 1 本につき 1 行足す（``transfer_type='4'`` / 事由「パッケージロット投入」） |

**4 つを同じトランザクションで書く。** 途中で止まると、
「在庫は減ったのにパッケージが無い」「パッケージはあるのに在庫が残っている」
のどちらかになり、どちらも後から追えない。

### 全部通るか、1 本も書かないか
指定された梱包のうち 1 本でも条件に合わなければ、**何も書かずにエラー**にする。
``bulk_tea_transfer_service`` と同じ考え方。

### 値の決めかた（仕様に書かれていないもの）

仕様書は「te_package_base_new の登録」としか書いていないが、
このテーブルは 8 列が NOT NULL なので、値を決めないと登録できない。
**決めた値はすべてこの表に集めてある。変えるならここだけ。**

| 列 | 入れる値 | 理由 |
| --- | --- | --- |
| ``product_no``        | ``package_no`` の採番 | React 版の登録と同じ |
| ``lot_status``        | ``1``（仕掛） | 指示の時点ではまだ作っていない |
| ``organic_class``     | ``tr_item`` の有機区分 | 商品が決まれば決まる |
| ``item_no``           | 選んだ商品NO | |
| ``product_name``      | ``tr_item`` の商品名 | 指示の時点では製造名の入力欄が無い |
| ``work_date``         | サーバーの今日 | 端末の時計に左右されないため |
| ``complete_quantity`` | ``0`` | まだ作っていない |
| ``sample_quantity``   | ``0`` | 同上 |
| ``fail_quantity``     | ``0`` | 同上 |
| ``use_tea_no``        | ``tr_item_bom`` の原料茶NO | 仕様② |
| ``part_name``         | 使用茶の商品名 | 仕様③ |
| ``lot_part_info``     | 製造NO ごとの内訳 | 仕様⑦① |

### ``lot_part_info`` に入れる形
``[{"part_lot_no": 製造NO, "out_quantity": 集計重量}]``

キーの綴りは React 版（``react_src/src/domain/packageReportEntities.ts``）と
Android 版（``data/PackageReportResult.kt`` の ``PackageLotPart``）に合わせてある。
**同じ JSON を 3 つの実装が読むので、キーを増やしたり変えたりしないこと。**

``use_quantity``（使用数量）と ``rem_quantity``（使用残）は**入れない**。
投入した時点ではまだ 1 gも使っていないため、
0 を入れると「使い切って残り 0」と見分けが付かなくなる。
どの梱包を投入したかは ``te_store_history`` に 1 本ずつ残る。
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entities.package_no.model import PackageNo
from app.entities.te_package_base_new.model import TePackageBaseNew
from app.entities.te_store_history.repository import TeStoreHistoryRepository
from app.entities.te_store_inventory.model import TeStoreInventory
from app.entities.tr_item.model import TrItem
from app.entities.tr_item_bom.model import TrItemBom
from app.schemas.package_lot_product import (
    MAX_USE_LOTS,
    PackageLotProductRequest,
    PackageLotUsedLot,
    UseTeaInfoResponse,
)

# --- 業務上の決めごと。値はここだけに書く ---

#: 投入する仕上茶が置いてある倉庫NO（第３工場）。仕様④
STORE_NO_FACTORY3 = "3"

#: 在庫あり。これ以外の状態の梱包は投入できない
STATUS_IN_STOCK = "0"

#: 投入済み。仕様⑦② の「status を 1 に変更」
STATUS_USED = "1"

#: 履歴の移動種別。仕様⑦③ の「移動種別は 4」
TRANSFER_TYPE_PACKAGE_LOT = "4"

#: 履歴の事由。仕様⑦③ の文言そのまま
REASON_PACKAGE_LOT = "パッケージロット投入"

#: ロット状態：仕掛。``LotStatuses.ACTIVE``（Android）と同じ値
LOT_STATUS_ACTIVE = "1"


def find_use_tea(session: Session, item_no: int) -> UseTeaInfoResponse:
    """②③ 商品NO から使用茶（原料茶）を決める。

    ``tr_item_bom`` は ``parent_item_no`` が主キーなので、
    **1 つの商品につき原料茶は 1 つ**。候補が複数になることはない。

    Args:
        item_no: 製造する商品NO

    Returns:
        商品名・有機区分・使用茶NO・使用茶名

    Raises:
        HTTPException:
            * 404 … 商品が無い／原料対照表に無い／使用茶が商品マスタに無い
    """
    item = session.get(TrItem, item_no)
    if item is None:
        raise HTTPException(status_code=404, detail=f"商品マスタにありません: 商品NO {item_no}")

    bom = session.get(TrItemBom, item_no)
    if bom is None:
        raise HTTPException(
            status_code=404,
            detail=f"商品原料対照表にありません: 商品NO {item_no}",
        )

    use_tea_no = int(bom.child_item_no)
    use_tea = session.get(TrItem, use_tea_no)
    if use_tea is None:
        # 対照表には載っているのに商品マスタに無い＝マスタの不整合。
        # 使用茶名が出ないまま先へ進ませると、現場が何を投入するのか分からない
        raise HTTPException(
            status_code=404,
            detail=f"使用茶が商品マスタにありません: 使用茶NO {use_tea_no}",
        )

    return UseTeaInfoResponse(
        item_no=int(item_no),
        item_name=item.item_name,
        organic_class=item.organic_class,
        use_tea_no=use_tea_no,
        use_tea_name=use_tea.item_name,
    )


def register_package_lot_product(
    session: Session,
    payload: PackageLotProductRequest,
) -> tuple[UseTeaInfoResponse, int, datetime.date, list[PackageLotUsedLot]]:
    """⑥ パッケージロットを登録し、使った梱包を投入済みにする。

    Args:
        payload: 商品NO と、投入する梱包の並び

    Returns:
        ``(使用茶の情報, 採番された製造NO, 使った作業日, 製造NO ごとの内訳)``

    Raises:
        HTTPException:
            * 400 … 製造NO が :data:`MAX_USE_LOTS` 件を超えている
            * 404 … 商品／原料対照表／在庫が無い
            * 409 … 第３工場に無い、または在庫ありでない（すでに投入済みを含む）
    """
    # 使用茶は**ここで引き直す**。画面から送らせていないのは schemas の表のとおり
    use_tea = find_use_tea(session, payload.item_no)

    # 同じ梱包が重なっていても 1 本として扱う。並びは (製造NO, 梱包連番) の昇順
    wanted = sorted({(u.product_no, u.unit_seq) for u in payload.units})

    # ⑦② 仕様「一覧のＭＡＸは3」。**押せてしまったときに止めるのはサーバーの仕事**
    lot_nos = sorted({product_no for product_no, _ in wanted})
    if len(lot_nos) > MAX_USE_LOTS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"使用できる製造NO は {MAX_USE_LOTS} 件までです: "
                f"{len(lot_nos)} 件（{_join(lot_nos)}）"
            ),
        )

    day = payload.work_date or datetime.date.today()

    try:
        # ★ 取り出すときに行を押さえる（SELECT ... FOR UPDATE）。
        #    2 台の端末が同じ梱包を同時に投入しようとしても、
        #    後から来たほうは前の commit を待ってから読み直す。
        #    SQLite には FOR UPDATE が無いが SQLAlchemy が黙って省くので、
        #    手元の検証（メモリDB）でもそのまま動く。
        rows = list(
            session.scalars(
                select(TeStoreInventory)
                .where(
                    TeStoreInventory.product_no.in_(lot_nos),
                    TeStoreInventory.item_no == use_tea.use_tea_no,
                )
                .order_by(TeStoreInventory.product_no, TeStoreInventory.unit_seq)
                .with_for_update()
            ).all()
        )
        by_key = {(r.product_no, r.unit_seq): r for r in rows}

        missing = [key for key in wanted if key not in by_key]
        if missing:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"在庫が見つかりません（使用茶NO {use_tea.use_tea_no}）: "
                    f"{_join_units(missing)}"
                ),
            )

        used = [by_key[key] for key in wanted]

        # 倉庫NO と状態を**ここで**確かめる。画面側でも絞っているが、
        # 一覧を出してからボタンを押すまでに他の端末が動かしているかもしれない
        not_in_factory3 = [
            (r.product_no, r.unit_seq) for r in used if r.store_no != STORE_NO_FACTORY3
        ]
        if not_in_factory3:
            raise HTTPException(
                status_code=409,
                detail=f"第３工場にありません: {_join_units(not_in_factory3)}",
            )

        not_in_stock = [
            (r.product_no, r.unit_seq) for r in used if r.status != STATUS_IN_STOCK
        ]
        if not_in_stock:
            raise HTTPException(
                status_code=409,
                detail=(
                    "在庫ありの状態ではありません（すでに投入済みの可能性）: "
                    f"{_join_units(not_in_stock)}"
                ),
            )

        # ⑦① 製造NO ごとに梱包重量を集計する。
        #     wanted が (製造NO, 梱包連番) の昇順なので、この並びがそのまま一覧の順になる
        lots = _summarize(used)

        # ① 製造NO を採番する
        product_no = _allocate_product_no(session)

        # ② パッケージ基本情報を足す。値の決めかたはこのファイル冒頭の表にある
        session.add(
            TePackageBaseNew(
                product_no=product_no,
                lot_status=LOT_STATUS_ACTIVE,
                organic_class=use_tea.organic_class,
                item_no=use_tea.item_no,
                product_name=use_tea.item_name,
                work_date=day,
                complete_quantity=0,
                sample_quantity=0,
                fail_quantity=0,
                use_tea_no=use_tea.use_tea_no,
                part_name=use_tea.use_tea_name,
                remarks=None,
                lot_part_info=[
                    {"part_lot_no": lot.product_no, "out_quantity": lot.weight}
                    for lot in lots
                ],
            )
        )

        for row in used:
            # ③ 在庫の状態を投入済みにする。**倉庫NO は動かさない**。
            #    茶は第３工場から出ていないため（受入／返品とはそこが違う）
            row.status = STATUS_USED
            # ④ 履歴を足す。history_no は DB が採番するので渡さない。
            #    store_no には**その梱包がいまいる倉庫**を入れる。
            #    仕様に倉庫NO の指定が無く、倉庫は変わらないため
            TeStoreHistoryRepository.add(
                session,
                product_no=row.product_no,
                unit_seq=row.unit_seq,
                transfer_date=day,
                store_no=row.store_no,
                transfer_type=TRANSFER_TYPE_PACKAGE_LOT,
                reason=REASON_PACKAGE_LOT,
                remarks=f"パッケージ製造NO {product_no}",
            )

        session.commit()
    except HTTPException:
        session.rollback()
        raise
    except Exception as exc:  # noqa: BLE001 - 想定外は 500 にまとめて返す
        session.rollback()
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return use_tea, product_no, day, lots


def _summarize(rows: list[TeStoreInventory]) -> list[PackageLotUsedLot]:
    """投入する梱包を製造NO ごとに畳む。仕様⑦①。

    ``rows`` は製造NO の昇順で渡ってくる前提。
    ``dict`` は入れた順を保つので、並べ替えずに一覧の順になる。
    """
    totals: dict[int, list] = {}
    for row in rows:
        entry = totals.setdefault(int(row.product_no), [0, Decimal("0")])
        entry[0] += 1
        entry[1] += Decimal(str(row.unit_weight))
    return [
        PackageLotUsedLot(product_no=no, unit_count=count, weight=float(weight))
        for no, (count, weight) in totals.items()
    ]


def _allocate_product_no(session: Session) -> int:
    """``package_no`` へ INSERT し、DB が採番した製造NO を返す。**commit はしない。**

    ``PackageNoRepository.create`` を使っていないのは、あちらが commit まで
    してしまい、在庫の書き換えと同じトランザクションに入らないため。
    ``package_lot_manufacture_service._insert_package_no`` と同じことをしている。
    """
    row = PackageNo(create_date=datetime.datetime.now())
    session.add(row)
    session.flush()
    if row.serial_no is None:
        session.refresh(row)
    if row.serial_no is None:
        raise HTTPException(
            status_code=500,
            detail="package_no から製造NO を採番できませんでした",
        )
    return int(row.serial_no)


def _join(values: list[int]) -> str:
    """製造NO を画面に出せる形に並べる（``26001, 26002``）。"""
    return ", ".join(str(v) for v in values)


def _join_units(keys: list[tuple[int, int]]) -> str:
    """梱包を画面に出せる形に並べる（``製造NO 26001 / 梱包連番 1``）。"""
    return ", ".join(f"製造NO {no} / 梱包連番 {seq}" for no, seq in keys)
