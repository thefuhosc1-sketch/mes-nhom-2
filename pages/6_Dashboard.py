import streamlit as st
from services import kpi as K
import plotly.express as px
from services import equipment as E
from ui import require_role, show_error  # noqa: F401

st.set_page_config(page_title="Dashboard", layout="wide")
require_role("Quản đốc")
st.title("M7 Dashboard KPI")

k = K.kpi_summary()
c = st.columns(4)                                       # 4 thẻ chỉ số trên một hàng
c[0].metric("Thành phẩm đạt", k["thanh_pham_dat"])
c[1].metric("Tỷ lệ lỗi", f"{k['ty_le_loi']:.1%}")
c[2].metric("Giao đúng hạn", "-" if k["ty_le_dung_han"] is None else f"{k['ty_le_dung_han']:.0%}")
c[3].metric("Lead time TB (giờ)",
            "-" if k["lead_time_tb_phut"] is None else f"{k['lead_time_tb_phut'] / 60:.1f}")
st.bar_chart(k["lenh_theo_trang_thai"])

tu, den = E.production_window()
if tu:
    st.subheader("OEE theo trạm")
    st.plotly_chart(px.bar(E.oee_all(tu, den), x="ma_tram", y="OEE", range_y=[0, 1]),
                    width="stretch")


# TODO Buổi 5: xây dựng trang theo thiết kế giao diện (Bước 5, mục 5):
# 1. 4 thẻ st.metric: thành phẩm đạt, tỷ lệ lỗi, giao đúng hạn, lead time trung bình (K.kpi_summary)
# 2. Biểu đồ số lệnh theo trạng thái; biểu đồ OEE theo trạm
# 3. Bảng K.order_results; nút 'Xuất báo cáo về ERP' gọi K.export_erp_report
# Gọi hàm nghiệp vụ qua show_error(...) để lỗi quy tắc hiện thành thông báo.


