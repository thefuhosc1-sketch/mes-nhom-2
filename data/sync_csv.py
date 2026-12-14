import os
import sqlite3
import pandas as pd

conn = sqlite3.connect("data/mes.db")
cur = conn.cursor()
cur.execute("PRAGMA foreign_keys = OFF;")

thu_muc = "data/csv_nhom"
for f in sorted(os.listdir(thu_muc)):
    if f.endswith(".csv"):
        bang = f[:-4]
        df = pd.read_csv(os.path.join(thu_muc, f), encoding="utf-8-sig")
        cur.execute(f"DELETE FROM {bang};")
        df.to_sql(bang, conn, if_exists="append", index=False)
        print(f"Da dong bo bang {bang}: {len(df)} dong")

cur.execute("PRAGMA foreign_keys = ON;")
conn.commit()
conn.close()
print("Hoan tat dong bo du lieu len web!")