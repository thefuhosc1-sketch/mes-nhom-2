"""M1 - Dữ liệu nền: kiểm tra tính hợp lệ và tồn kho vật tư.

Quy ước tồn kho của dự án:
- Tồn hiện tại của vật tư = tổng lo_vat_tu.so_luong_con theo mã vật tư.
- Không trừ giao_dich_kho lần nữa vì dữ liệu mẫu cho thấy so_luong_con
  đã là số dư của lô; trừ thêm giao dịch sẽ gây tính trùng xuất kho.
"""
import pandas as pd

from db.database import query_df


def get_stock():
    """Trả về tồn kho tổng hợp theo từng vật tư, kèm số lô và trạng thái."""
    sql = """
        SELECT
            v.ma_vat_tu,
            v.ten_vat_tu,
            v.loai,
            v.don_vi,
            v.ton_toi_thieu,
            COALESCE(SUM(l.so_luong_con), 0) AS ton_hien_tai,
            COUNT(l.ma_lo) AS so_lo,
            CASE
                WHEN COALESCE(SUM(l.so_luong_con), 0) <= 0
                    THEN 'Hết hàng'
                WHEN COALESCE(SUM(l.so_luong_con), 0) < v.ton_toi_thieu
                    THEN 'Dưới mức tối thiểu'
                ELSE 'Đủ tồn'
            END AS trang_thai_ton
        FROM vat_tu AS v
        LEFT JOIN lo_vat_tu AS l
            ON l.ma_vat_tu = v.ma_vat_tu
        GROUP BY
            v.ma_vat_tu,
            v.ten_vat_tu,
            v.loai,
            v.don_vi,
            v.ton_toi_thieu
        ORDER BY v.ma_vat_tu
    """
    return query_df(sql)


def validate_master_data():
    """Kiểm tra một số điều kiện nghiệp vụ; trả về DataFrame các vấn đề."""
    issues = []

    # Sản phẩm phải có BOM và quy trình công nghệ.
    sp_thieu_bom = query_df("""
        SELECT s.ma_san_pham, s.ten_san_pham
        FROM san_pham AS s
        WHERE NOT EXISTS (
            SELECT 1 FROM bom AS b
            WHERE b.ma_san_pham = s.ma_san_pham
        )
    """)
    for _, row in sp_thieu_bom.iterrows():
        issues.append({
            "muc_do": "Lỗi",
            "chi_tiet": (
                f"Sản phẩm {row['ma_san_pham']} ({row['ten_san_pham']}) "
                "chưa có định mức vật tư (BOM)."
            ),
        })

    sp_thieu_qt = query_df("""
        SELECT s.ma_san_pham, s.ten_san_pham
        FROM san_pham AS s
        WHERE NOT EXISTS (
            SELECT 1 FROM quy_trinh AS q
            WHERE q.ma_san_pham = s.ma_san_pham
        )
    """)
    for _, row in sp_thieu_qt.iterrows():
        issues.append({
            "muc_do": "Lỗi",
            "chi_tiet": (
                f"Sản phẩm {row['ma_san_pham']} ({row['ten_san_pham']}) "
                "chưa khai báo quy trình công nghệ."
            ),
        })

    # Kiểm tra dữ liệu số lượng của từng lô.
    bad_lots = query_df("""
        SELECT ma_lo, ma_vat_tu, so_luong_nhap, so_luong_con
        FROM lo_vat_tu
        WHERE so_luong_nhap < 0
           OR so_luong_con < 0
           OR so_luong_con > so_luong_nhap
    """)
    for _, row in bad_lots.iterrows():
        issues.append({
            "muc_do": "Lỗi",
            "chi_tiet": (
                f"Lô {row['ma_lo']} của vật tư {row['ma_vat_tu']} "
                "có số lượng còn hoặc số lượng nhập không hợp lệ."
            ),
        })

    # Cảnh báo tồn kho dưới mức tối thiểu.
    low_stock = query_df("""
        SELECT
            v.ma_vat_tu,
            v.ten_vat_tu,
            v.ton_toi_thieu,
            COALESCE(SUM(l.so_luong_con), 0) AS ton_hien_tai
        FROM vat_tu AS v
        LEFT JOIN lo_vat_tu AS l
            ON l.ma_vat_tu = v.ma_vat_tu
        GROUP BY
            v.ma_vat_tu, v.ten_vat_tu, v.ton_toi_thieu
        HAVING COALESCE(SUM(l.so_luong_con), 0) < v.ton_toi_thieu
    """)
    for _, row in low_stock.iterrows():
        issues.append({
            "muc_do": "Cảnh báo",
            "chi_tiet": (
                f"Vật tư {row['ma_vat_tu']} ({row['ten_vat_tu']}) "
                f"có tồn {row['ton_hien_tai']:g}, thấp hơn mức tối thiểu "
                f"{row['ton_toi_thieu']:g}."
            ),
        })

    return pd.DataFrame(issues, columns=["muc_do", "chi_tiet"])
