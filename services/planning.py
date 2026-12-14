"""M2 - Lệnh sản xuất, điều độ, phân công và phát lệnh."""
from __future__ import annotations

import pandas as pd

from db.database import fetch_one, query_df, transaction
from services.common import (
    due_in_work_minutes,
    now_str,
    to_dt,
    to_str,
    work_minutes_to_dt,
)

# Trạng thái lệnh sản xuất
MOI_TAO, DA_LAP_LICH, DA_PHAT_LENH = "Mới tạo", "Đã lập lịch", "Đã phát lệnh"
DANG_SX, TAM_DUNG, HOAN_THANH, DA_DONG, DA_HUY = (
    "Đang sản xuất", "Tạm dừng", "Hoàn thành", "Đã đóng", "Đã hủy"
)

TRANSITIONS = {
    MOI_TAO: {DA_LAP_LICH, DA_HUY},
    DA_LAP_LICH: {DA_PHAT_LENH, DA_HUY, DA_LAP_LICH},
    DA_PHAT_LENH: {DANG_SX},
    DANG_SX: {TAM_DUNG, HOAN_THANH},
    TAM_DUNG: {DANG_SX},
    HOAN_THANH: {DA_DONG},
    DA_DONG: set(),
    DA_HUY: set(),
}
RULES = {
    "FIFO": "Đến trước làm trước (ngày đặt)",
    "EDD": "Hạn giao sớm nhất trước",
    "SPT": "Thời gian gia công ngắn nhất trước",
}


def can_transition(cur: str, new: str) -> bool:
    return new in TRANSITIONS.get(cur, set())


def change_status(ma_lsx, new, ts=None, conn=None):
    """Đổi trạng thái lệnh và ghi lịch sử trong cùng một giao dịch."""
    def _do(c):
        row = c.execute(
            "SELECT trang_thai FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Không có lệnh {ma_lsx}")
        current = row["trang_thai"]
        if not can_transition(current, new):
            raise ValueError(
                f"Không được chuyển {ma_lsx} từ '{current}' sang '{new}'"
            )
        c.execute(
            "UPDATE lenh_san_xuat SET trang_thai = ? WHERE ma_lsx = ?",
            (new, ma_lsx),
        )
        c.execute(
            """INSERT INTO lich_su_trang_thai
               (ma_lsx, tu_trang_thai, den_trang_thai, thoi_diem)
               VALUES (?, ?, ?, ?)""",
            (ma_lsx, current, new, ts or now_str()),
        )

    if conn is not None:
        _do(conn)
    else:
        with transaction() as c:
            _do(c)


def new_order_code(day, conn):
    """Sinh mã LSX-yyMMdd-xx kế tiếp cho ngày day."""
    prefix = f"LSX-{to_dt(day):%y%m%d}-"
    n = conn.execute(
        "SELECT COUNT(*) FROM lenh_san_xuat WHERE ma_lsx LIKE ?",
        (prefix + "%",),
    ).fetchone()[0]
    return f"{prefix}{n + 1:02d}"


def create_work_order(ma_dh, ts=None):
    """Tạo lệnh từ đơn hàng trạng thái 'mới'; không cho tạo trùng."""
    ts = ts or now_str()
    with transaction() as c:
        order = c.execute(
            "SELECT * FROM don_hang WHERE ma_dh = ?", (ma_dh,)
        ).fetchone()
        if order is None:
            raise ValueError(f"Không có đơn hàng {ma_dh}")
        if order["trang_thai"] != "mới":
            raise ValueError(
                f"Đơn {ma_dh} đang ở trạng thái '{order['trang_thai']}', không lập lệnh được"
            )

        ma_lsx = new_order_code(ts, c)
        c.execute(
            """INSERT INTO lenh_san_xuat
               (ma_lsx, ma_dh, ma_san_pham, so_luong_ke_hoach,
                trang_thai, ngay_tao)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (ma_lsx, ma_dh, order["ma_san_pham"], order["so_luong"], MOI_TAO, ts),
        )
        c.execute(
            """INSERT INTO lich_su_trang_thai
               (ma_lsx, tu_trang_thai, den_trang_thai, thoi_diem)
               VALUES (?, ?, ?, ?)""",
            (ma_lsx, None, MOI_TAO, ts),
        )
        c.execute(
            "UPDATE don_hang SET trang_thai = 'đã lập lệnh' WHERE ma_dh = ?",
            (ma_dh,),
        )
    return ma_lsx


def get_routing(ma_san_pham):
    return query_df(
        "SELECT * FROM quy_trinh WHERE ma_san_pham = ? ORDER BY thu_tu",
        (ma_san_pham,),
    )


def material_requirements(ma_lsx):
    """Tính nhu cầu BOM, tồn kho và lượng thiếu của một lệnh."""
    order = fetch_one(
        "SELECT ma_san_pham, so_luong_ke_hoach FROM lenh_san_xuat WHERE ma_lsx = ?",
        (ma_lsx,),
    )
    if order is None:
        raise ValueError(f"Không có lệnh {ma_lsx}")

    df = query_df(
        """SELECT b.ma_vat_tu, v.ten_vat_tu, b.don_vi,
                  ROUND(b.dinh_muc * (1 + COALESCE(b.ty_le_hao_hut_pct, 0) / 100.0)
                        * l.so_luong_ke_hoach, 3) AS can,
                  (SELECT COALESCE(SUM(x.so_luong_con), 0)
                     FROM lo_vat_tu x WHERE x.ma_vat_tu = b.ma_vat_tu) AS ton
           FROM lenh_san_xuat l
           JOIN bom b ON b.ma_san_pham = l.ma_san_pham
           JOIN vat_tu v ON v.ma_vat_tu = b.ma_vat_tu
           WHERE l.ma_lsx = ?
           ORDER BY b.ma_vat_tu""",
        (ma_lsx,),
    )
    if df.empty:
        raise ValueError(f"Sản phẩm của lệnh {ma_lsx} chưa có định mức BOM")
    df["thieu"] = (df["can"] - df["ton"]).clip(lower=0).round(3)
    return df


def schedule_orders(rule, start_day, orders=None):
    """Lập lịch flow shop 5 trạm theo FIFO, EDD hoặc SPT.

    Trả về (plan, summary). Mỗi lệnh chuyển nguyên lô giữa các trạm; một trạm
    chỉ xử lý một lệnh tại một thời điểm.
    """
    rule = str(rule).upper()
    if rule not in RULES:
        raise ValueError(f"Quy tắc không hợp lệ: {rule}")

    if orders is None:
        orders = query_df(
            """SELECT l.ma_lsx, l.ma_san_pham, l.so_luong_ke_hoach,
                      d.ngay_dat, d.ngay_giao
               FROM lenh_san_xuat l
               JOIN don_hang d ON d.ma_dh = l.ma_dh
               WHERE l.trang_thai IN (?, ?)""",
            (MOI_TAO, DA_LAP_LICH),
        )
    else:
        orders = orders.copy()

    if orders.empty:
        return pd.DataFrame(), pd.DataFrame()

    required = {"ma_lsx", "ma_san_pham", "so_luong_ke_hoach", "ngay_dat", "ngay_giao"}
    missing = required.difference(orders.columns)
    if missing:
        raise ValueError(f"Thiếu cột đầu vào điều độ: {', '.join(sorted(missing))}")

    routes = query_df("SELECT * FROM quy_trinh ORDER BY ma_san_pham, thu_tu")
    stations = query_df(
        "SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen"
    )["ma_tram"].tolist()
    if not stations:
        raise ValueError("Chưa khai báo trạm sản xuất")

    def route_for(product):
        route = routes[routes["ma_san_pham"] == product].copy()
        if route.empty:
            raise ValueError(f"Sản phẩm {product} chưa có quy trình sản xuất")
        if set(route["ma_tram"]) != set(stations):
            raise ValueError(f"Quy trình sản phẩm {product} không đủ các trạm của dây chuyền")
        route["thoi_gian_chuan_bi_phut"] = route["thoi_gian_chuan_bi_phut"].fillna(0)
        return route.set_index("ma_tram")

    route_cache = {p: route_for(p) for p in orders["ma_san_pham"].unique()}

    def process_minutes(row):
        route = route_cache[row.ma_san_pham]
        qty = float(row.so_luong_ke_hoach)
        return float(
            (route.loc[stations, "thoi_gian_chuan_bi_phut"].astype(float)
             + route.loc[stations, "thoi_gian_chuan_phut"].astype(float) * qty).sum()
        )

    orders["tong_phut"] = orders.apply(process_minutes, axis=1)
    sort_keys = {
        "FIFO": ["ngay_dat", "ma_lsx"],
        "EDD": ["ngay_giao", "ma_lsx"],
        "SPT": ["tong_phut", "ma_lsx"],
    }[rule]
    orders = orders.sort_values(sort_keys, kind="stable").reset_index(drop=True)

    free_at = {station: 0.0 for station in stations}
    plan_rows, summary_rows = [], []
    for sequence, order in enumerate(orders.itertuples(index=False), start=1):
        t = 0.0
        route = route_cache[order.ma_san_pham]
        for station in stations:
            prep = float(route.loc[station, "thoi_gian_chuan_bi_phut"] or 0)
            cycle = float(route.loc[station, "thoi_gian_chuan_phut"])
            duration = prep + cycle * float(order.so_luong_ke_hoach)
            start_min = max(t, free_at[station])
            end_min = start_min + duration
            t = end_min
            free_at[station] = end_min
            plan_rows.append({
                "thu_tu": sequence,
                "ma_lsx": order.ma_lsx,
                "ma_tram": station,
                "start_min": start_min,
                "end_min": end_min,
                "bat_dau": work_minutes_to_dt(start_day, start_min),
                "ket_thuc": work_minutes_to_dt(start_day, end_min),
            })

        due_min = due_in_work_minutes(start_day, order.ngay_giao)
        summary_rows.append({
            "thu_tu": sequence,
            "ma_lsx": order.ma_lsx,
            "ngay_giao": order.ngay_giao,
            "hoan_thanh": work_minutes_to_dt(start_day, t),
            "tre_phut": max(0.0, t - due_min),
        })

    return pd.DataFrame(plan_rows), pd.DataFrame(summary_rows)


def compare_rules(start_day):
    """So sánh makespan, tổng phút trễ và số lệnh trễ của ba quy tắc."""
    rows = []
    for rule in RULES:
        plan, summary = schedule_orders(rule, start_day)
        if plan.empty:
            continue
        rows.append({
            "quy_tac": rule,
            "makespan_phut": float(plan["end_min"].max()),
            "tong_tre_phut": float(summary["tre_phut"].sum()),
            "so_lenh_tre": int((summary["tre_phut"] > 0).sum()),
        })
    return pd.DataFrame(rows, columns=["quy_tac", "makespan_phut", "tong_tre_phut", "so_lenh_tre"])


def save_schedule(plan):
    """Lưu lịch, cập nhật ưu tiên/thời gian kế hoạch và trạng thái lệnh."""
    if plan is None or plan.empty:
        raise ValueError("Không có lịch để lưu")
    needed = {"ma_lsx", "thu_tu", "bat_dau", "ket_thuc"}
    if not needed.issubset(plan.columns):
        raise ValueError("Bảng lịch thiếu cột cần thiết")

    with transaction() as c:
        for ma_lsx, group in plan.groupby("ma_lsx", sort=False):
            start_value = min(group["bat_dau"])
            end_value = max(group["ket_thuc"])
            c.execute(
                """UPDATE lenh_san_xuat
                   SET uu_tien = ?, bat_dau_kh = ?, ket_thuc_kh = ?
                   WHERE ma_lsx = ?""",
                (
                    int(group["thu_tu"].iloc[0]),
                    to_str(to_dt(start_value)),
                    to_str(to_dt(end_value)),
                    ma_lsx,
                ),
            )
            if c.execute("SELECT changes()").fetchone()[0] == 0:
                raise ValueError(f"Không tìm thấy lệnh {ma_lsx} để lưu lịch")
            change_status(ma_lsx, DA_LAP_LICH, conn=c)


def eligible_workers(ma_tram, ma_ca=None):
    """Danh sách công nhân có kỹ năng tại trạm, ưu tiên người thành thạo hơn."""
    sql = """SELECT n.ma_nv, n.ho_ten, n.ma_ca, k.muc_thanh_thao
             FROM nhan_vien n JOIN ky_nang k ON k.ma_nv = n.ma_nv
             WHERE k.ma_tram = ? AND n.vai_tro = 'công nhân'"""
    params = [ma_tram]
    if ma_ca:
        sql += " AND n.ma_ca = ?"
        params.append(ma_ca)
    return query_df(sql + " ORDER BY k.muc_thanh_thao DESC, n.ma_nv", tuple(params))


def assign_worker(ma_lsx, ma_tram, ma_nv, ma_ca, ngay):
    """Phân công công nhân; chặn người chưa có kỹ năng tại trạm."""
    order = fetch_one("SELECT trang_thai FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    if order is None:
        raise ValueError(f"Không có lệnh {ma_lsx}")
    if order["trang_thai"] not in (MOI_TAO, DA_LAP_LICH):
        raise ValueError("Chỉ phân công khi lệnh chưa phát")
    skill = fetch_one(
        "SELECT 1 FROM ky_nang WHERE ma_nv = ? AND ma_tram = ?",
        (ma_nv, ma_tram),
    )
    if skill is None:
        raise ValueError(f"{ma_nv} chưa được đào tạo vận hành trạm {ma_tram}")
    worker = fetch_one("SELECT ma_ca FROM nhan_vien WHERE ma_nv = ?", (ma_nv,))
    if worker is None:
        raise ValueError(f"Không có nhân viên {ma_nv}")
    if worker["ma_ca"] != ma_ca:
        raise ValueError(f"{ma_nv} không thuộc ca {ma_ca}")
    with transaction() as c:
        c.execute(
            """INSERT OR REPLACE INTO phan_cong
               (ma_lsx, ma_tram, ma_nv, ma_ca, ngay) VALUES (?, ?, ?, ?, ?)""",
            (ma_lsx, ma_tram, ma_nv, ma_ca, str(ngay)[:10]),
        )


def auto_assign(ma_lsx, ma_ca, ngay):
    """Tự gán công nhân thành thạo nhất ở từng trạm trong ca đã chọn."""
    if fetch_one("SELECT 1 FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,)) is None:
        raise ValueError(f"Không có lệnh {ma_lsx}")
    stations = query_df(
        "SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen"
    )["ma_tram"].tolist()
    for station in stations:
        workers = eligible_workers(station, ma_ca)
        if workers.empty:
            raise ValueError(f"Ca {ma_ca} không có công nhân cho trạm {station}")
        assign_worker(ma_lsx, station, workers.iloc[0]["ma_nv"], ma_ca, ngay)


def release_order(ma_lsx, ts=None):
    """Phát lệnh khi đủ vật tư và đã phân công đủ người ở tất cả các trạm."""
    order = fetch_one("SELECT trang_thai FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    if order is None:
        raise ValueError(f"Không có lệnh {ma_lsx}")
    if order["trang_thai"] != DA_LAP_LICH:
        raise ValueError("Chỉ phát lệnh ở trạng thái 'Đã lập lịch'")

    requirements = material_requirements(ma_lsx)
    short = requirements[requirements["thieu"] > 0]
    if not short.empty:
        details = ", ".join(
            f"{row.ma_vat_tu} thiếu {row.thieu:g}" for row in short.itertuples()
        )
        raise ValueError(f"Thiếu vật tư: {details}")

    missing = fetch_one(
        """SELECT COUNT(*) AS n FROM tram t
           WHERE NOT EXISTS (
               SELECT 1 FROM phan_cong p
               WHERE p.ma_lsx = ? AND p.ma_tram = t.ma_tram
           )""",
        (ma_lsx,),
    )["n"]
    if missing:
        raise ValueError(f"Còn {missing} trạm chưa phân công công nhân")
    change_status(ma_lsx, DA_PHAT_LENH, ts)
