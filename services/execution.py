"""M3 - Theo dõi WIP/truy xuất và M4 - ghi nhận công đoạn sản xuất."""
from __future__ import annotations

import pandas as pd

from db.database import fetch_one, query_df, transaction
from services import planning as P
from services.common import now_str


def stations_in_order(ma_san_pham):
    return query_df(
        "SELECT ma_tram FROM quy_trinh WHERE ma_san_pham = ? ORDER BY thu_tu",
        (ma_san_pham,),
    )["ma_tram"].tolist()


def next_station(ma_lsx):
    """Trạm kế tiếp lệnh phải qua; trả None nếu đã hoàn thành toàn tuyến."""
    order = fetch_one(
        "SELECT ma_san_pham FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,)
    )
    if order is None:
        raise ValueError(f"Không có lệnh {ma_lsx}")
    route = stations_in_order(order["ma_san_pham"])
    done = set(query_df(
        """SELECT ma_tram FROM nhat_ky_cong_doan
           WHERE ma_lsx = ? AND thoi_diem_ket_thuc IS NOT NULL""",
        (ma_lsx,),
    )["ma_tram"])
    return next((station for station in route if station not in done), None)


def input_quantity(ma_lsx, ma_tram):
    """Đầu vào trạm đầu là SL kế hoạch; trạm sau là SL đạt của trạm liền trước."""
    order = fetch_one(
        "SELECT ma_san_pham, so_luong_ke_hoach FROM lenh_san_xuat WHERE ma_lsx = ?",
        (ma_lsx,),
    )
    if order is None:
        raise ValueError(f"Không có lệnh {ma_lsx}")
    route = stations_in_order(order["ma_san_pham"])
    if ma_tram not in route:
        raise ValueError(f"Trạm {ma_tram} không thuộc quy trình của lệnh {ma_lsx}")
    index = route.index(ma_tram)
    if index == 0:
        return int(order["so_luong_ke_hoach"])
    previous = fetch_one(
        """SELECT so_luong_dat FROM nhat_ky_cong_doan
           WHERE ma_lsx = ? AND ma_tram = ? AND thoi_diem_ket_thuc IS NOT NULL
           ORDER BY id DESC LIMIT 1""",
        (ma_lsx, route[index - 1]),
    )
    return int(previous["so_luong_dat"]) if previous else 0


def issue_material(ma_lsx, ts, conn):
    """Xuất toàn bộ BOM theo FIFO; conn thuộc giao dịch của start_operation."""
    needs = P.material_requirements(ma_lsx)
    main_lot = None
    for row in needs.itertuples(index=False):
        remaining = float(row.can)
        lots = conn.execute(
            """SELECT ma_lo, so_luong_con FROM lo_vat_tu
               WHERE ma_vat_tu = ? AND so_luong_con > 0
               ORDER BY ngay_nhap, ma_lo""",
            (row.ma_vat_tu,),
        ).fetchall()
        available = sum(float(lot["so_luong_con"]) for lot in lots)
        if available + 1e-9 < remaining:
            raise ValueError(
                f"Không đủ tồn kho {row.ma_vat_tu} cho lệnh {ma_lsx}: "
                f"cần {remaining:g}, còn {available:g}"
            )
        for lot in lots:
            if remaining <= 1e-9:
                break
            take = min(remaining, float(lot["so_luong_con"]))
            conn.execute(
                "UPDATE lo_vat_tu SET so_luong_con = so_luong_con - ? WHERE ma_lo = ?",
                (take, lot["ma_lo"]),
            )
            conn.execute(
                """INSERT INTO giao_dich_kho (ma_lo, loai, so_luong, ma_lsx, thoi_diem)
                   VALUES (?, 'xuất', ?, ?, ?)""",
                (lot["ma_lo"], take, ma_lsx, ts),
            )
            remaining -= take
            if main_lot is None:
                main_lot = lot["ma_lo"]
        if remaining > 1e-7:
            # Bảo vệ bổ sung; toàn bộ transaction sẽ rollback nếu chạm nhánh này.
            raise ValueError(f"Không đủ tồn kho {row.ma_vat_tu} cho lệnh {ma_lsx}")
    return main_lot


def start_operation(ma_lsx, ma_tram, ts=None, ma_nv=None):
    """Bắt đầu công đoạn đúng thứ tự; T1 đồng thời xuất vật tư và chuyển trạng thái."""
    ts = ts or now_str()
    order = fetch_one("SELECT * FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    if order is None:
        raise ValueError(f"Không có lệnh {ma_lsx}")
    if order["trang_thai"] not in (P.DA_PHAT_LENH, P.DANG_SX):
        raise ValueError(
            f"Lệnh {ma_lsx} đang '{order['trang_thai']}', chưa được sản xuất"
        )
    expected = next_station(ma_lsx)
    if expected != ma_tram:
        raise ValueError(f"Lệnh {ma_lsx} phải làm ở trạm {expected} trước")
    active = fetch_one(
        """SELECT id FROM nhat_ky_cong_doan
           WHERE ma_lsx = ? AND ma_tram = ? AND thoi_diem_ket_thuc IS NULL
           ORDER BY id DESC LIMIT 1""",
        (ma_lsx, ma_tram),
    )
    if active:
        raise ValueError(f"Trạm {ma_tram} đang làm lệnh {ma_lsx}")

    if ma_nv is None:
        assignment = fetch_one(
            "SELECT ma_nv FROM phan_cong WHERE ma_lsx = ? AND ma_tram = ?",
            (ma_lsx, ma_tram),
        )
        ma_nv = assignment["ma_nv"] if assignment else None

    with transaction() as conn:
        lot = None
        if order["trang_thai"] == P.DA_PHAT_LENH:
            lot = issue_material(ma_lsx, ts, conn)
            P.change_status(ma_lsx, P.DANG_SX, ts, conn=conn)
        cursor = conn.execute(
            """INSERT INTO nhat_ky_cong_doan
               (ma_lsx, ma_tram, ma_nv, ma_lo_vat_tu, thoi_diem_bat_dau)
               VALUES (?, ?, ?, ?, ?)""",
            (ma_lsx, ma_tram, ma_nv, lot, ts),
        )
        return cursor.lastrowid


def finish_operation(log_id, so_dat, so_loi, ts=None):
    """Kết thúc công đoạn; trạm cuối cập nhật số lượng và hoàn thành lệnh."""
    ts = ts or now_str()
    log = fetch_one("SELECT * FROM nhat_ky_cong_doan WHERE id = ?", (log_id,))
    if log is None or log["thoi_diem_ket_thuc"] is not None:
        raise ValueError("Nhật ký không tồn tại hoặc đã kết thúc")
    if ts < log["thoi_diem_bat_dau"]:
        raise ValueError("Thời điểm kết thúc trước thời điểm bắt đầu")

    so_dat, so_loi = int(so_dat), int(so_loi)
    qty_in = input_quantity(log["ma_lsx"], log["ma_tram"])
    if so_dat < 0 or so_loi < 0 or so_dat + so_loi > qty_in:
        raise ValueError(f"Số đạt + số lỗi phải từ 0 đến {qty_in}")

    order = fetch_one(
        "SELECT ma_san_pham FROM lenh_san_xuat WHERE ma_lsx = ?",
        (log["ma_lsx"],),
    )
    route = stations_in_order(order["ma_san_pham"])
    is_final_station = bool(route) and log["ma_tram"] == route[-1]

    with transaction() as conn:
        conn.execute(
            """UPDATE nhat_ky_cong_doan
               SET thoi_diem_ket_thuc = ?, so_luong_dat = ?, so_luong_loi = ?
               WHERE id = ?""",
            (ts, so_dat, so_loi, log_id),
        )
        if is_final_station:
            total_defects = conn.execute(
                "SELECT COALESCE(SUM(so_luong_loi), 0) FROM nhat_ky_cong_doan WHERE ma_lsx = ?",
                (log["ma_lsx"],),
            ).fetchone()[0]
            conn.execute(
                "UPDATE lenh_san_xuat SET so_luong_dat = ?, so_luong_loi = ? WHERE ma_lsx = ?",
                (so_dat, int(total_defects), log["ma_lsx"]),
            )
            P.change_status(log["ma_lsx"], P.HOAN_THANH, ts, conn=conn)


def wip_status():
    """Các lệnh đã phát/đang sản xuất/tạm dừng và vị trí WIP hiện tại."""
    df = query_df(
        """SELECT l.ma_lsx, l.ma_san_pham, l.so_luong_ke_hoach, l.trang_thai,
                  (SELECT COUNT(*) FROM nhat_ky_cong_doan n
                   WHERE n.ma_lsx = l.ma_lsx AND n.thoi_diem_ket_thuc IS NOT NULL)
                  AS so_tram_da_qua
           FROM lenh_san_xuat l
           WHERE l.trang_thai IN (?, ?, ?)
           ORDER BY COALESCE(l.uu_tien, 999), l.ma_lsx""",
        (P.DA_PHAT_LENH, P.DANG_SX, P.TAM_DUNG),
    )
    if df.empty:
        df["tram_hien_tai"] = pd.Series(dtype="object")
        return df
    df["tram_hien_tai"] = [next_station(ma_lsx) for ma_lsx in df["ma_lsx"]]
    return df


def trace_order(ma_lsx):
    """Hồ sơ truy xuất xuôi của lệnh qua 5 nhóm dữ liệu."""
    if fetch_one("SELECT 1 FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,)) is None:
        raise ValueError(f"Không có lệnh {ma_lsx}")
    return {
        "cong_doan": query_df(
            """SELECT n.id, n.ma_lsx, n.ma_tram, t.ten_tram, n.ma_nv, nv.ho_ten,
                      n.ma_lo_vat_tu, n.thoi_diem_bat_dau, n.thoi_diem_ket_thuc,
                      n.so_luong_dat, n.so_luong_loi
               FROM nhat_ky_cong_doan n
               JOIN tram t ON t.ma_tram = n.ma_tram
               LEFT JOIN nhan_vien nv ON nv.ma_nv = n.ma_nv
               WHERE n.ma_lsx = ? ORDER BY n.id""",
            (ma_lsx,),
        ),
        "vat_tu": query_df(
            """SELECT g.ma_lsx, g.ma_lo, l.ma_vat_tu, v.ten_vat_tu,
                      l.ma_ncc, nc.ten_ncc, g.so_luong, v.don_vi,
                      g.thoi_diem, g.loai
               FROM giao_dich_kho g
               JOIN lo_vat_tu l ON l.ma_lo = g.ma_lo
               JOIN vat_tu v ON v.ma_vat_tu = l.ma_vat_tu
               LEFT JOIN nha_cung_cap nc ON nc.ma_ncc = l.ma_ncc
               WHERE g.ma_lsx = ? ORDER BY g.thoi_diem, g.id""",
            (ma_lsx,),
        ),
        "kiem_tra": query_df(
            """SELECT k.*, m.ten_loi FROM kiem_tra_chat_luong k
               LEFT JOIN ma_loi m ON m.ma_loi = k.ma_loi
               WHERE k.ma_lsx = ? ORDER BY k.thoi_diem, k.id""",
            (ma_lsx,),
        ),
        "dung_may": query_df(
            """SELECT d.*, tb.ten_tb, d.ma_nguyen_nhan, nn.ten AS ten_nguyen_nhan
               FROM dung_may d
               JOIN thiet_bi tb ON tb.ma_tb = d.ma_tb
               JOIN nguyen_nhan_dung nn ON nn.ma_nguyen_nhan = d.ma_nguyen_nhan
               WHERE d.ma_lsx = ? ORDER BY d.thoi_diem_bat_dau""",
            (ma_lsx,),
        ),
        "trang_thai": query_df(
            """SELECT tu_trang_thai, den_trang_thai, thoi_diem
               FROM lich_su_trang_thai WHERE ma_lsx = ?
               ORDER BY thoi_diem, id""",
            (ma_lsx,),
        ),
    }


def trace_lot(ma_lo):
    """Truy xuất ngược từ lô vật tư đến lệnh, đơn hàng và khách hàng."""
    return query_df(
        """SELECT DISTINCT g.ma_lsx, l.ma_dh, d.ma_kh, k.ten_kh, l.trang_thai
           FROM giao_dich_kho g
           JOIN lenh_san_xuat l ON l.ma_lsx = g.ma_lsx
           JOIN don_hang d ON d.ma_dh = l.ma_dh
           JOIN khach_hang k ON k.ma_kh = d.ma_kh
           WHERE g.ma_lo = ? AND g.loai = 'xuất'
           ORDER BY g.ma_lsx""",
        (ma_lo,),
    )
