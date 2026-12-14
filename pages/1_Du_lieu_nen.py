import streamlit as st
import pandas as pd
_form_idx = 0
from db import database as db
from services import master_data as M
from ui import require_role, show_error

st.set_page_config(page_title="Dữ liệu nền", layout="wide")
require_role("Quản trị hệ thống")
st.title("M1 Dữ liệu nền")

table = st.selectbox("Bảng dữ liệu", db.MASTER_TABLES)
df = db.list_rows(table)
st.dataframe(df, width="stretch", hide_index=True)
st.caption(f"Tổng số dòng: {len(df)}")

# 1. Lấy danh sách các cột bắt buộc (NOT NULL hoặc PRIMARY KEY) từ cấu trúc bảng SQLite
schema_df = db.query_df(f"PRAGMA table_info({table})")
required_cols = set(schema_df[(schema_df["notnull"] == 1) | (schema_df["pk"] > 0)]["name"])

with st.expander("Thêm một dòng"):
    with st.form("them"):
        # 2. Tự động thêm dấu sao đỏ vào nhãn nếu cột nằm trong danh sách bắt buộc
        values = {
            c: st.text_input(f"{c} :red[*]" if c in required_cols else c)
            for c in df.columns
        }
        if st.form_submit_button("Lưu"):
            data = {k: (v if v != "" else None) for k, v in values.items()}
            
            # 3. Kiểm tra nhanh trên giao diện trước khi gọi SQLite (tùy chọn)
            missing = [c for c in required_cols if data.get(c) is None]
            if missing:
                st.warning(f"Vui lòng nhập các trường bắt buộc (*): {', '.join(missing)}")
            elif show_error(db.insert_row, table, data) is not None:
                st.success("Đã thêm")
                st.rerun()

# 2. SỬA MỘT DÒNG (BƯỚC 5)
with st.expander("Sửa một dòng"):
    if df.empty:
        st.info("Bảng hiện chưa có dữ liệu để sửa.")
    else:
        # Xác định các cột khóa chính thực tế từ SQLite (hỗ trợ cả khóa đơn và khóa kết hợp)
        pk_info = db.query_df(f"PRAGMA table_info({table})")
        pk_cols = pk_info[pk_info["pk"] > 0].sort_values("pk")["name"].tolist()
        if not pk_cols:
            pk_cols = [df.columns[0]]

        # Tạo nhãn chọn dòng hiển thị đầy đủ các cột khóa chính (vd: SP-001 | VT-001)
        row_labels = df[pk_cols].astype(str).agg(" | ".join, axis=1).tolist()
        _form_idx += 1
        selected_idx = st.selectbox(
            f"Chọn dòng cần sửa ({', '.join(pk_cols)})",
            range(len(df)),
            format_func=lambda idx: row_labels[idx],
            key=f"edit_key_select_{table}_{_form_idx}",
        )
        old_row = df.iloc[selected_idx]

        with st.form(f"sua_{table}_{selected_idx}_{_form_idx}"):
            edit_values = {}
            for c in df.columns:
                raw_val = old_row[c]
                old_str = "" if pd.isna(raw_val) else str(raw_val)
                label = f"{c} :red[*]" if c in required_cols else c

                if c in pk_cols:
                    # Khóa tất cả các cột thuộc khóa chính (cả ma_san_pham lẫn ma_vat_tu)
                    st.text_input(label, value=old_str, disabled=True)
                else:
                    edit_values[c] = st.text_input(label, value=old_str)

            if st.form_submit_button("Lưu"):
                data = {k: (v if v != "" else None) for k, v in edit_values.items()}
                where_clause = " AND ".join([f"{col} = ?" for col in pk_cols])
                where_params = [old_row[col] for col in pk_cols]
                set_clause = ", ".join([f"{col} = ?" for col in data.keys()])
                sql = f"UPDATE {table} SET {set_clause} WHERE {where_clause}"

                def _do_update():
                    from db.database import execute
                    execute(sql, list(data.values()) + where_params)
                    return True

                if show_error(_do_update) is not None:
                    st.success("Đã cập nhật")
                    st.rerun()
with st.expander("Xóa một dòng"):
    key_col = df.columns[0]
    key = st.selectbox(f"Chọn {key_col}", df[key_col].astype(str).tolist() if not df.empty else [])
    if st.button("Xóa") and key:
        show_error(db.delete_row, table, key_col, key)
        st.rerun()
st.subheader("Kiểm tra dữ liệu nền")
# TODO Buổi 2: viết M.validate_master_data và M.get_stock trong services/master_data.py
def validate_master_data():
    loi = []
    canh_bao = []

    # 1. Kiểm tra các bảng danh mục gốc không được để trống
    bang_bat_buoc = [
        "san_pham", "tram", "thiet_bi", "vat_tu",
        "bom", "quy_trinh", "sop", "nhan_vien", "ca_lam_viec"
    ]
    for bang in bang_bat_buoc:
        df_b = db.query_df(f"SELECT COUNT(*) AS cnt FROM {bang}")
        if df_b.iloc[0]["cnt"] == 0:
            loi.append(f"Bảng `{bang}` đang trống dữ liệu.")

    # 2. Kiểm tra sản phẩm thiếu định mức BOM hoặc thiếu quy trình công nghệ
    sp_thieu_bom = db.query_df("""
        SELECT ma_san_pham, ten_san_pham FROM san_pham
        WHERE ma_san_pham NOT IN (SELECT DISTINCT ma_san_pham FROM bom)
    """)
    for _, r in sp_thieu_bom.iterrows():
        loi.append(f"Sản phẩm `{r['ma_san_pham']}` ({r['ten_san_pham']}) chưa có định mức vật tư (`bom`).")

    sp_thieu_qt = db.query_df("""
        SELECT ma_san_pham, ten_san_pham FROM san_pham
        WHERE ma_san_pham NOT IN (SELECT DISTINCT ma_san_pham FROM quy_trinh)
    """)
    for _, r in sp_thieu_qt.iterrows():
        loi.append(f"Sản phẩm `{r['ma_san_pham']}` ({r['ten_san_pham']}) chưa khai báo quy trình công nghệ (`quy_trinh`).")

    # 3. Kiểm tra định mức BOM và thời gian quy trình phải > 0
    bom_sai = db.query_df("""
        SELECT ma_san_pham, ma_vat_tu, dinh_muc, ty_le_hao_hut_pct
        FROM bom WHERE dinh_muc <= 0 OR ty_le_hao_hut_pct < 0
    """)
    if not bom_sai.empty:
        loi.append(f"Có {len(bom_sai)} dòng trong `bom` có `dinh_muc <= 0` hoặc `ty_le_hao_hut_pct < 0`.")

    qt_sai = db.query_df("""
        SELECT ma_san_pham, thu_tu, ten_cong_doan
        FROM quy_trinh WHERE thoi_gian_chuan_phut <= 0 OR thoi_gian_chuan_bi_phut < 0
    """)
    if not qt_sai.empty:
        loi.append(f"Có {len(qt_sai)} công đoạn trong `quy_trinh` có thời gian chuẩn `<= 0` hoặc thời gian chuẩn bị `< 0`.")

    # 4. Kiểm tra trạm sản xuất chưa gắn thiết bị hoặc công đoạn chưa gắn SOP
    tram_thieu_tb = db.query_df("""
        SELECT ma_tram, ten_tram FROM tram
        WHERE ma_tram NOT IN (SELECT DISTINCT ma_tram FROM thiet_bi WHERE ma_tram IS NOT NULL)
    """)
    for _, r in tram_thieu_tb.iterrows():
        canh_bao.append(f"Trạm `{r['ma_tram']}` ({r['ten_tram']}) chưa có thiết bị nào được gán.")

    qt_thieu_sop = db.query_df("""
        SELECT ma_san_pham, thu_tu, ten_cong_doan
        FROM quy_trinh WHERE ma_sop IS NULL OR TRIM(ma_sop) = ''
    """)
    if not qt_thieu_sop.empty:
        canh_bao.append(f"Có {len(qt_thieu_sop)} công đoạn trong `quy_trinh` chưa liên kết mã hướng dẫn công việc (`ma_sop`).")

    # 5. Cảnh báo vật tư dưới mức tồn kho tối thiểu (nếu có cột ton_hien_tai và ton_toi_thieu)
    vt_cols = db.query_df("PRAGMA table_info(vat_tu)")["name"].tolist()
    if "ton_hien_tai" in vt_cols and "ton_toi_thieu" in vt_cols:
        vt_thap = db.query_df("""
            SELECT ma_vat_tu, ten_vat_tu, ton_hien_tai, ton_toi_thieu
            FROM vat_tu WHERE ton_hien_tai < ton_toi_thieu
        """)
        for _, r in vt_thap.iterrows():
            canh_bao.append(
                f"Vật tư `{r['ma_vat_tu']}` ({r['ten_vat_tu']}) tồn kho hiện tại ({r['ton_hien_tai']}) thấp hơn mức tối thiểu ({r['ton_toi_thieu']})."
            )

    # Hiển thị kết quả lên giao diện Streamlit
    if not loi and not canh_bao:
        st.success("✅ Toàn bộ dữ liệu nền đã đầy đủ và hợp lệ!")
    else:
        if loi:
            st.error(f"Phát hiện {len(loi)} lỗi nghiêm trọng cần khắc phục:")
            for item in loi:
                st.markdown(f"- ❌ {item}")
        if canh_bao:
            st.warning(f"Có {len(canh_bao)} cảnh báo dữ liệu cần lưu ý:")
            for item in canh_bao:
                st.markdown(f"- ⚠️ {item}")

    rows = [{"muc_do": "Lỗi", "chi_tiet": msg} for msg in loi] + [
        {"muc_do": "Cảnh báo", "chi_tiet": msg} for msg in canh_bao
    ]
    return pd.DataFrame(rows, columns=["muc_do", "chi_tiet"])
issues = validate_master_data()
if issues.empty:
    st.success("Dữ liệu nền hợp lệ, không phát hiện lỗi!")
else:
    st.dataframe(issues, use_container_width=True, hide_index=True)
if issues.empty:
    st.success("Không phát hiện vấn đề")
else:
    st.dataframe(issues, width="stretch", hide_index=True)
st.subheader("Tồn kho vật tư")

stock_df = M.get_stock()

if stock_df.empty:
    st.warning("Không có dữ liệu tồn kho!")
else:
    st.dataframe(stock_df, width="stretch", hide_index=True)

st.caption(f"Tổng số vật tư: {len(stock_df)}")

# Khai báo đúng tên bảng danh mục vật tư trong SQLite (VD: "vat_tu" hoặc "materials")
target_table = "vat_tu" 

# 1. Lấy cấu trúc cột thực tế của bảng đích (loại bỏ cột id tự tăng nếu có)
schema_df = db.query_df(f"PRAGMA table_info({target_table})")
is_auto_pk = (schema_df["pk"] == 1) & (schema_df["type"].str.upper() == "INTEGER")
editable_cols = schema_df[~is_auto_pk]["name"].tolist()
required_cols = set(
    schema_df[((schema_df["notnull"] == 1) | (schema_df["pk"] > 0)) & (~is_auto_pk)]["name"]
)

with st.expander("Thêm một dòng"):
    with st.form(f"form_them_{target_table}"):
        # 2. Tạo ô nhập liệu theo đúng các cột của bảng đích kèm key duy nhất
        values = {
            c: st.text_input(
                f"{c} :red[*]" if c in required_cols else c,
                key=f"input_{target_table}_{c}"
            )
            for c in editable_cols
        }
        
        if st.form_submit_button("Lưu"):
            data = {k: (v.strip() if v.strip() != "" else None) for k, v in values.items()}
            
            # 3. Kiểm tra các trường bắt buộc
            missing = [c for c in required_cols if data.get(c) is None]
            if missing:
                st.warning(f"Vui lòng nhập các trường bắt buộc (*): {', '.join(missing)}")
            elif show_error(db.insert_row, target_table, data) is not None:
                st.success("Đã thêm")
                st.rerun()

# 2. SỬA MỘT DÒNG (BƯỚC 5)
with st.expander("Sửa một dòng"):
    if df.empty:
        st.info("Bảng hiện chưa có dữ liệu để sửa.")
    else:
        key_col = df.columns[0]
        _form_idx += 1
        key = st.selectbox(
            f"Chọn {key_col} cần sửa",
            df[key_col].astype(str).tolist(),
            key=f"edit_key_select_{table}_{_form_idx}",
        )
        # Lấy dòng dữ liệu cũ tương ứng với khóa vừa chọn
        old_row = df[df[key_col].astype(str) == key].iloc[0]

        with st.form(f"sua_{table}_{key}_{_form_idx}"):
            edit_values = {}
            for c in df.columns:
                raw_val = old_row[c]
                old_str = "" if pd.isna(raw_val) else str(raw_val)
                label = f"{c} :red[*]" if c in required_cols else c 

                if c == key_col:
                    # Khóa chính chỉ hiển thị để xem, không cho sửa trực tiếp
                    st.text_input(label, value=old_str, disabled=True)
                else:
                    edit_values[c] = st.text_input(label, value=old_str)

            if st.form_submit_button("Lưu"):
                data = {k: (v if v != "" else None) for k, v in edit_values.items()}
                if show_error(db.update_row, table, key_col, key, data) is not None:
                    st.success("Đã cập nhật")
                    st.rerun()
with st.expander("Xóa một dòng"):
    key_col = df.columns[0]
    _form_idx += 1
    key = st.selectbox(
        f"Chọn {key_col}",
        df[key_col].astype(str).tolist() if not df.empty else [],
        key=f"del_key_select_{table}_{_form_idx}",
    )
    if st.button("Xóa", key=f"del_btn_{table}_{_form_idx}") and key:
        show_error(db.delete_row, table, key_col, key)
        st.rerun()