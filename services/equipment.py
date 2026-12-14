"""M6 Thiết bị, dừng máy và OEE."""
import pandas as pd

from db.database import execute, query_df
from services.common import minutes_between, to_dt


def record_downtime(ma_tb, bat_dau, ket_thuc, ma_nguyen_nhan, ma_lsx=None, ghi_chu=None):
    if to_dt(ket_thuc) <= to_dt(bat_dau):
        raise ValueError("Thời điểm kết thúc dừng máy phải sau thời điểm bắt đầu")
    return execute("""INSERT INTO dung_may (ma_tb, ma_lsx, thoi_diem_bat_dau, thoi_diem_ket_thuc,
                      ma_nguyen_nhan, ghi_chu) VALUES (?,?,?,?,?,?)""",
                   (ma_tb, ma_lsx, bat_dau, ket_thuc, ma_nguyen_nhan, ghi_chu))



def downtime_summary():
    """Tổng phút dừng theo trạm và nguyên nhân."""
    df = query_df("""SELECT t.ma_tram, d.ma_nguyen_nhan, n.ten, n.anh_huong_oee,
                     d.thoi_diem_bat_dau, d.thoi_diem_ket_thuc
                     FROM dung_may d JOIN thiet_bi t ON t.ma_tb = d.ma_tb
                     JOIN nguyen_nhan_dung n ON n.ma_nguyen_nhan = d.ma_nguyen_nhan""")
    if df.empty:                                     # chưa có dừng máy: trả bảng rỗng đúng cột
        return pd.DataFrame(columns=["ma_tram", "ma_nguyen_nhan", "ten", "phut"])
    df["phut"] = [minutes_between(a, b) for a, b in zip(df.thoi_diem_bat_dau, df.thoi_diem_ket_thuc)]
    return df.groupby(["ma_tram", "ma_nguyen_nhan", "ten"], as_index=False)["phut"].sum()



def _overlap(a0, a1, b0, b1):
    s, e = max(to_dt(a0), to_dt(b0)), min(to_dt(a1), to_dt(b1))
    return max(0.0, (e - s).total_seconds() / 60)


def _overlap(a0, a1, b0, b1):                        # số phút giao của [a0,a1] và [b0,b1]
    s, e = max(to_dt(a0), to_dt(b0)), min(to_dt(a1), to_dt(b1))
    return max(0.0, (e - s).total_seconds() / 60)

def calc_oee(ma_tram, tu, den):
    dm = query_df("""SELECT d.thoi_diem_bat_dau a, d.thoi_diem_ket_thuc b, n.anh_huong_oee
                     FROM dung_may d JOIN thiet_bi t ON t.ma_tb = d.ma_tb
                     JOIN nguyen_nhan_dung n ON n.ma_nguyen_nhan = d.ma_nguyen_nhan
                     WHERE t.ma_tram = ?""", (ma_tram,))
    planned_stop = sum(_overlap(r.a, r.b, tu, den) for r in dm.itertuples()
                       if r.anh_huong_oee == "không tính")
    avail_loss = sum(_overlap(r.a, r.b, tu, den) for r in dm.itertuples()
                     if r.anh_huong_oee == "khả dụng")
    planned = minutes_between(tu, den) - planned_stop
    run = planned - avail_loss
    logs = query_df("""SELECT n.so_luong_dat, n.so_luong_loi, q.thoi_gian_chuan_phut
                       FROM nhat_ky_cong_doan n JOIN lenh_san_xuat l ON l.ma_lsx = n.ma_lsx
                       JOIN quy_trinh q ON q.ma_san_pham = l.ma_san_pham AND q.ma_tram = n.ma_tram
                       WHERE n.ma_tram = ? AND n.thoi_diem_ket_thuc BETWEEN ? AND ?""",
                    (ma_tram, tu, den))
    total = float((logs.so_luong_dat + logs.so_luong_loi).sum()) if not logs.empty else 0.0
    good = float(logs.so_luong_dat.sum()) if not logs.empty else 0.0
    ideal = float(((logs.so_luong_dat + logs.so_luong_loi) * logs.thoi_gian_chuan_phut).sum()) \
        if not logs.empty else 0.0
    A = run / planned if planned > 0 else 0.0
    Pf = min(ideal / run, 1.0) if run > 0 else 0.0
    Q = good / total if total > 0 else 0.0
    return {"ma_tram": ma_tram, "ke_hoach_phut": round(planned, 1), "dung_phut": round(avail_loss, 1),
            "A": round(A, 4), "P": round(Pf, 4), "Q": round(Q, 4), "OEE": round(A * Pf * Q, 4)}



def oee_all(tu, den):
    stations = query_df("SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen")["ma_tram"]
    return pd.DataFrame([calc_oee(s, tu, den) for s in stations])


def production_window():
    """Khoảng thời gian từ lúc trạm đầu bắt đầu đến lúc công đoạn cuối kết thúc (mặc định để tính OEE)."""
    r = query_df("SELECT MIN(thoi_diem_bat_dau) a, MAX(thoi_diem_ket_thuc) b FROM nhat_ky_cong_doan")
    return (r.a[0], r.b[0]) if r.a[0] else (None, None)
