import streamlit as st
import plotly.express as px
from db.database import query_df
from services import equipment as E
from ui import require_role, show_error # noqa: F401
st.set_page_config(page_title="Thiet bi, OEE", layout="wide")
require_role("Tổ trưởng ca")
st.title("M6 Thiet bị, dừng may va OEE")
# TODO Buổi 5: xây dựng trang theo thiết kế giao diện (Bước 5, mục 5):
# 1. Form ghi dừng may: thiết bị, bắt đầu, ket thuc, nguyên nhân -> E.record_downtime
with st.expander("Ghi dừng máy"):
    tb_df = query_df("SELECT * FROM thiet_bi")
    nn_df = query_df("SELECT * FROM nguyen_nhan_dung")
    lsx_df = query_df("SELECT ma_lsx FROM lenh_san_xuat ORDER BY ma_lsx DESC")

    col_tb_id = tb_df.columns[0] if not tb_df.empty else "ma_tb"
    col_tb_name = "ten" if "ten" in tb_df.columns else (tb_df.columns[1] if len(tb_df.columns) > 1 else col_tb_id)
    col_nn_id = nn_df.columns[0] if not nn_df.empty else "ma_nguyen_nhan"
    col_nn_name = "ten" if "ten" in nn_df.columns else (nn_df.columns[1] if len(nn_df.columns) > 1 else col_nn_id)

    with st.form("form_ghi_dung_may", clear_on_submit=True):
        c1, c2 = st.columns(2)
        ma_tb = c1.selectbox(
            "Thiết bị",
            tb_df[col_tb_id].tolist() if not tb_df.empty else [],
            format_func=lambda x: f"{x} - {tb_df.loc[tb_df[col_tb_id] == x, col_tb_name].values[0]}"
            if not tb_df.empty else x,
        )
        ma_nn = c2.selectbox(
            "Nguyên nhân",
            nn_df[col_nn_id].tolist() if not nn_df.empty else [],
            format_func=lambda x: f"{x} - {nn_df.loc[nn_df[col_nn_id] == x, col_nn_name].values[0]}"
            if not nn_df.empty else x,
        )

        c3, c4, c5 = st.columns(3)
        bat_dau = c3.text_input("Bắt đầu (YYYY-MM-DD HH:MM:SS)", "2026-11-10 08:00:00")
        ket_thuc = c4.text_input("Kết thúc (YYYY-MM-DD HH:MM:SS)", "2026-11-10 08:30:00")
        ds_lsx = [""] + (lsx_df["ma_lsx"].tolist() if not lsx_df.empty else [])
        ma_lsx = c5.selectbox("Mã lệnh sản xuất (tùy chọn)", ds_lsx)

        if st.form_submit_button("Lưu dừng máy"):
            ok = show_error(E.record_downtime, ma_tb, bat_dau, ket_thuc, ma_nn, ma_lsx or None)
            if ok is not None:
                st.success("Đã ghi nhận dừng máy.")
                st.rerun()
# 2. Khoảng thoi gian mac định E.production_window; bieu đo cot nhom A, P, Q, OEE theo tram (E.oee_all)
default_from, default_to = E.production_window()
col_from, col_to = st.columns(2)
tu = col_from.text_input("Từ", value=default_from)
den = col_to.text_input("Đến", value=default_to)

oee_df = show_error(E.oee_all, tu, den)

if oee_df is not None and not oee_df.empty:
    melted = oee_df.melt(
        id_vars=["ma_tram"],
        value_vars=["A", "P", "Q", "OEE"],
        var_name="variable",
        value_name="value",
    )
    fig = px.bar(
        melted,
        x="ma_tram",
        y="value",
        color="variable",
        barmode="group",
        range_y=[0, 1.05],
        color_discrete_map={
            "A": "#0068C9",
            "P": "#83C9FF",
            "Q": "#FF2B2B",
            "OEE": "#FFABAB",
        },
    )
    fig.update_layout(
        xaxis_title="ma_tram",
        yaxis_title="value",
        legend_title_text="variable",
        margin=dict(t=20, b=20),
    )
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(oee_df, use_container_width=True, hide_index=True)
# 3. Bång E.downtime_summary
st.subheader("Thời gian dừng theo nguyên nhân")
dt_df = show_error(E.downtime_summary)
if dt_df is not None and not dt_df.empty:
    st.dataframe(dt_df, use_container_width=True, hide_index=True)
# Gọi hàm nghiệp vụ qua show_error( ... ) để lỗi quy tắc hiện thành thông báo.
st.info("Trang đang xây dựng (Buoi 5).")
