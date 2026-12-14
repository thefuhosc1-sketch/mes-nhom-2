
-- =============================================
-- Q1. Dây chuyền 5 trạm theo thứ tự
-- Kết quả mong đợi: 5 dòng từ T1 đến T5
-- =============================================

SELECT
    ma_tram,
    ten_tram,
    thu_tu_tren_day_chuyen
FROM tram
ORDER BY thu_tu_tren_day_chuyen;


-- =============================================
-- Q2. Quy trình công nghệ của SP-001 kèm tên trạm
-- Sử dụng JOIN
-- Kết quả: 5 dòng, tổng 20 phút/sản phẩm
-- =============================================

SELECT
    q.thu_tu,
    q.ma_tram,
    t.ten_tram,
    q.ten_cong_doan,
    q.thoi_gian_chuan_phut
FROM quy_trinh q
JOIN tram t
    ON t.ma_tram = q.ma_tram
WHERE q.ma_san_pham = 'SP-001'
ORDER BY q.thu_tu;


-- =============================================
-- Q3. Đơn hàng kèm tên khách hàng
-- Sắp xếp theo hạn giao
-- Kết quả: 8 dòng, DH-2611-006 giao sớm nhất
-- =============================================

SELECT
    d.ma_dh,
    k.ten_kh,
    d.ma_san_pham,
    d.so_luong,
    d.ngay_giao
FROM don_hang d
JOIN khach_hang k
    ON k.ma_kh = d.ma_kh
ORDER BY
    d.ngay_giao,
    d.ma_dh;


-- =============================================
-- Q4. Tổng thời gian chuẩn mỗi sản phẩm
-- Sử dụng GROUP BY
-- Kết quả:
-- SP-001: 20.0 phút
-- SP-002: 22.5 phút
-- SP-003: 17.0 phút
-- =============================================

SELECT
    ma_san_pham,
    SUM(thoi_gian_chuan_phut) AS tong_phut_moi_sp
FROM quy_trinh
GROUP BY ma_san_pham;


-- =============================================
-- Q5. Vật tư có tồn dưới mức tối thiểu
-- Sử dụng LEFT JOIN và HAVING
-- Kết quả: VT-005, VT-006 (tồn 0)
-- =============================================

SELECT
    v.ma_vat_tu,
    v.ten_vat_tu,
    v.ton_toi_thieu,
    IFNULL(SUM(l.so_luong_con), 0) AS ton
FROM vat_tu v
LEFT JOIN lo_vat_tu l
    ON l.ma_vat_tu = v.ma_vat_tu
GROUP BY
    v.ma_vat_tu,
    v.ten_vat_tu,
    v.ton_toi_thieu
HAVING ton < v.ton_toi_thieu;


-- =============================================
-- Q6. Số công nhân có kỹ năng tại từng trạm
-- Kết quả kỳ vọng: 4 người mỗi trạm T1-T5
-- =============================================

SELECT
    t.ma_tram,
    t.ten_tram,
    COUNT(k.ma_nv) AS so_cong_nhan
FROM tram t
LEFT JOIN ky_nang k
    ON t.ma_tram = k.ma_tram
GROUP BY
    t.ma_tram,
    t.ten_tram
ORDER BY t.thu_tu_tren_day_chuyen;


-- =============================================
-- Q7. Tổng nhu cầu phút gia công của 8 đơn hàng
-- Gom nhóm theo sản phẩm
-- Sử dụng JOIN với truy vấn con và GROUP BY
-- =============================================

SELECT
    d.ma_san_pham,
    SUM(d.so_luong * q_tong.tong_phut_moi_sp)
        AS tong_nhu_cau_phut
FROM don_hang d
JOIN (
    SELECT
        ma_san_pham,
        SUM(thoi_gian_chuan_phut) AS tong_phut_moi_sp
    FROM quy_trinh
    GROUP BY ma_san_pham
) q_tong
    ON d.ma_san_pham = q_tong.ma_san_pham
GROUP BY d.ma_san_pham
ORDER BY d.ma_san_pham;

-- Q1. Dây chuyen 5 tram theo thu tu
SELECT
    ma_tram,
    ten_tram,
    thu_tu_tren_day_chuyen
FROM tram
ORDER BY thu_tu_tren_day_chuyen;


-- Q2. Quy trinh cong nghe cua SP-001 kem ten tram
SELECT
    q.thu_tu,
    q.ma_tram,
    t.ten_tram,
    q.ten_cong_doan,
    q.thoi_gian_chuan_phut
FROM quy_trinh q
JOIN tram t
    ON t.ma_tram = q.ma_tram
WHERE q.ma_san_pham = 'SP-001'
ORDER BY q.thu_tu;


-- Q3. Don hang kem ten khach hang, sap theo han giao
SELECT
    d.ma_dh,
    k.ten_kh,
    d.ma_san_pham,
    d.so_luong,
    d.ngay_giao
FROM don_hang d
JOIN khach_hang k
    ON k.ma_kh = d.ma_kh
ORDER BY
    d.ngay_giao,
    d.ma_dh;


-- Q4. Tong thoi gian chuan moi san pham
SELECT
    ma_san_pham,
    SUM(thoi_gian_chuan_phut) AS tong_phut_moi_sp
FROM quy_trinh
GROUP BY ma_san_pham;


-- Q5. Vat tu co ton duoi muc toi thieu
SELECT
    v.ma_vat_tu,
    v.ten_vat_tu,
    v.ton_toi_thieu,
    IFNULL(SUM(l.so_luong_con), 0) AS ton
FROM vat_tu v
LEFT JOIN lo_vat_tu l
    ON l.ma_vat_tu = v.ma_vat_tu
GROUP BY
    v.ma_vat_tu,
    v.ten_vat_tu,
    v.ton_toi_thieu
HAVING ton < v.ton_toi_thieu;


-- Q6. So cong nhan co ky nang tai tung tram
SELECT
    t.ma_tram,
    t.ten_tram,
    COUNT(k.ma_nv) AS so_cong_nhan
FROM tram t
LEFT JOIN ky_nang k
    ON t.ma_tram = k.ma_tram
GROUP BY
    t.ma_tram,
    t.ten_tram
ORDER BY t.thu_tu_tren_day_chuyen;


-- Q7. Tong nhu cau phut gia cong cua 8 don hang
SELECT
    d.ma_san_pham,
    SUM(d.so_luong * q_tong.tong_phut_moi_sp)
        AS tong_nhu_cau_phut
FROM don_hang d
JOIN (
    SELECT
        ma_san_pham,
        SUM(thoi_gian_chuan_phut) AS tong_phut_moi_sp
    FROM quy_trinh
    GROUP BY ma_san_pham
) q_tong
    ON d.ma_san_pham = q_tong.ma_san_pham
GROUP BY d.ma_san_pham
ORDER BY d.ma_san_pham;
