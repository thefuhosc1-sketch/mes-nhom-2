"""M7 Báo cáo KPI và xuất báo cáo về ERP."""
from db.database import fetch_one, query_df
from services import planning as P
from services.common import minutes_between, to_dt


def order_results():
    """Tổng hợp kết quả hoàn thành từng lệnh sản xuất (đúng hạn & lead time)."""
    sql = """
        SELECT
            lsx.ma_lsx,
            lsx.ma_dh,
            dh.ma_san_pham,
            dh.so_luong,
            dh.ngay_dat,
            dh.ngay_giao,
            MIN(nk.thoi_diem_bat_dau) AS bat_dau_thuc_te,
            MAX(nk.thoi_diem_ket_thuc) AS hoan_thanh_thuc_te,
            CASE
                WHEN DATE(MAX(nk.thoi_diem_ket_thuc)) <= DATE(dh.ngay_giao) THEN 1
                ELSE 0
            END AS dung_han,
            ROUND(
                (JULIANDAY(MAX(nk.thoi_diem_ket_thuc)) - JULIANDAY(MIN(nk.thoi_diem_bat_dau))) * 1440.0,
                1
            ) AS lead_time_phut
        FROM lenh_san_xuat lsx
        JOIN don_hang dh ON lsx.ma_dh = dh.ma_dh
        JOIN nhat_ky_cong_doan nk ON lsx.ma_lsx = nk.ma_lsx
        WHERE nk.thoi_diem_ket_thuc IS NOT NULL
        GROUP BY lsx.ma_lsx, lsx.ma_dh, dh.ma_san_pham, dh.so_luong, dh.ngay_dat, dh.ngay_giao
    """
    return query_df(sql)


def kpi_summary():
    """Các chỉ số tổng hợp cho dashboard."""
    by_status = dict(query_df("SELECT trang_thai, COUNT(*) n FROM lenh_san_xuat GROUP BY trang_thai").values)
    prod = fetch_one("SELECT COALESCE(SUM(so_luong_dat),0) dat, COALESCE(SUM(so_luong_loi),0) loi"
                     " FROM nhat_ky_cong_doan WHERE ma_tram = (SELECT ma_tram FROM tram"
                     " ORDER BY thu_tu_tren_day_chuyen DESC LIMIT 1)")      # đầu ra trạm cuối
    all_loi = fetch_one("SELECT COALESCE(SUM(so_luong_loi),0) loi,"
                        " COALESCE(SUM(so_luong_dat+so_luong_loi),0) tong"
                        " FROM nhat_ky_cong_doan WHERE thoi_diem_ket_thuc IS NOT NULL")
    res = order_results()
    return {
        "lenh_theo_trang_thai": by_status,
        "thanh_pham_dat": int(prod["dat"]),
        "ty_le_loi": round(all_loi["loi"] / all_loi["tong"], 4) if all_loi["tong"] else 0.0,
        "ty_le_dung_han": round(float(res.dung_han.mean()), 4) if not res.empty else None,
        "lead_time_tb_phut": round(float(res.lead_time_phut.mean()), 1) if not res.empty else None,
    }


def export_erp_report(path):
    """Xuất báo cáo sản lượng, tiêu hao về ERP giả lập (CSV UTF-8)."""
    df = order_results()
    use = query_df("""SELECT g.ma_lsx, l.ma_vat_tu, SUM(g.so_luong) AS tieu_hao FROM giao_dich_kho g
                      JOIN lo_vat_tu l ON l.ma_lo = g.ma_lo WHERE g.loai = 'xuất'
                      GROUP BY g.ma_lsx, l.ma_vat_tu""")
    if not df.empty:
        df = df.merge(use.pivot(index="ma_lsx", columns="ma_vat_tu", values="tieu_hao").reset_index(),
                      how="left")                     # mỗi vật tư thành một cột
    df.to_csv(path, index=False, encoding="utf-8")
    return df

