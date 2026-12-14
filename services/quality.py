"""M5 - Nghiệp vụ quản lý chất lượng.

Các chức năng:
- record_inspection: ghi phiếu kiểm tra chất lượng;
- pareto_defects: tổng hợp lỗi theo mã lỗi và tỷ lệ tích lũy;
- defect_rate_by_station: tỷ lệ lỗi tại từng trạm từ nhật ký công đoạn;
- quality_alerts: lọc các trạm vượt ngưỡng cảnh báo.
"""
from __future__ import annotations

import pandas as pd

from db.database import execute, query_df
from services.common import now_str


def record_inspection(
    ma_lsx,
    ma_tram,
    so_mau,
    so_dat,
    ma_loi=None,
    so_luong_loi=0,
    ma_nv_qc=None,
    ts=None,
):
    """Ghi phiếu QC.

    Quy tắc theo tài liệu MES:
    - Số mẫu phải lớn hơn 0;
    - Số đạt và số lỗi không âm;
    - Tổng số đạt + lỗi không vượt số mẫu;
    - Nếu có sản phẩm lỗi thì bắt buộc chọn mã lỗi.

    Trả về ID bản ghi vừa tạo.
    """
    try:
        so_mau = int(so_mau)
        so_dat = int(so_dat)
        so_luong_loi = int(so_luong_loi)
    except (TypeError, ValueError) as exc:
        raise ValueError("Số mẫu, số đạt và số lỗi phải là số nguyên") from exc

    if so_mau <= 0 or so_dat < 0 or so_luong_loi < 0 or so_dat + so_luong_loi > so_mau:
        raise ValueError("Số liệu kiểm tra không hợp lệ")
    if so_luong_loi > 0 and not ma_loi:
        raise ValueError("Có sản phẩm lỗi thì phải chọn mã lỗi")

    ket_luan = "đạt" if so_luong_loi == 0 else "không đạt"
    return execute(
        """INSERT INTO kiem_tra_chat_luong
           (ma_lsx, ma_tram, thoi_diem, so_mau, so_dat,
            ma_loi, so_luong_loi, ket_luan, ma_nv_qc)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            ma_lsx,
            ma_tram,
            ts or now_str(),
            so_mau,
            so_dat,
            ma_loi,
            so_luong_loi,
            ket_luan,
            ma_nv_qc,
        ),
    )


def pareto_defects():
    """Tổng số lỗi theo mã, sắp giảm dần và tính tỷ lệ lỗi tích lũy."""
    df = query_df(
        """SELECT k.ma_loi, m.ten_loi, SUM(k.so_luong_loi) AS so_luong
           FROM kiem_tra_chat_luong AS k
           JOIN ma_loi AS m ON m.ma_loi = k.ma_loi
           WHERE k.so_luong_loi > 0
           GROUP BY k.ma_loi, m.ten_loi
           ORDER BY so_luong DESC, k.ma_loi"""
    )
    if df.empty:
        df["ty_le_tich_luy"] = pd.Series(dtype="float64")
        return df

    total_defects = float(df["so_luong"].sum())
    if total_defects <= 0:
        df["ty_le_tich_luy"] = 0.0
    else:
        df["ty_le_tich_luy"] = (df["so_luong"].cumsum() / total_defects).round(4)
    return df


def defect_rate_by_station():
    """Tính tỷ lệ lỗi theo trạm từ nhật ký công đoạn đã kết thúc."""
    df = query_df(
        """SELECT ma_tram,
                  SUM(COALESCE(so_luong_dat, 0)) AS dat,
                  SUM(COALESCE(so_luong_loi, 0)) AS loi
           FROM nhat_ky_cong_doan
           WHERE thoi_diem_ket_thuc IS NOT NULL
           GROUP BY ma_tram
           ORDER BY ma_tram"""
    )
    if df.empty:
        df["ty_le_loi"] = pd.Series(dtype="float64")
        return df

    total = df["dat"] + df["loi"]
    df["ty_le_loi"] = (df["loi"] / total.where(total != 0)).fillna(0).round(4)
    return df


def quality_alerts(threshold=0.05):
    """Trả về các trạm có tỷ lệ lỗi lớn hơn ngưỡng (mặc định 5%)."""
    try:
        threshold = float(threshold)
    except (TypeError, ValueError) as exc:
        raise ValueError("Ngưỡng cảnh báo phải là số từ 0 đến 1") from exc
    if not 0 <= threshold <= 1:
        raise ValueError("Ngưỡng cảnh báo phải nằm trong khoảng 0 đến 1")

    df = defect_rate_by_station()
    if df.empty:
        return df.copy()
    return df[df["ty_le_loi"] > threshold].reset_index(drop=True)
