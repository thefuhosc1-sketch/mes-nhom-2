import os
import sqlite3
import pandas as pd

def nap_folder_excel_vao_db(folder_path=r"D:\mescode01\CD01_Gia_cong_bich_thep", db_path="db/mes.db"):
    conn = sqlite3.connect(db_path)
    for file_name in os.listdir(folder_path):
        if file_name.endswith((".xlsx", ".xls")) and not file_name.startswith("~$"):
            file_path = os.path.join(folder_path, file_name)
            excel_data = pd.read_excel(file_path, sheet_name=None)
            for sheet_name, df in excel_data.items():
                ten_bang = sheet_name.strip().lower().replace(" ", "_")
                df.to_sql(ten_bang, conn, if_exists="replace", index=False)
                print(f"Da nap sheet '{sheet_name}' vao bang '{ten_bang}'")
    conn.close()

nap_folder_excel_vao_db()