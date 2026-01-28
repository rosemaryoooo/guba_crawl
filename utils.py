import time
import os
import pandas as pd
from threading import Lock

# === QPS 限速器类 ===
class QPSLimiter:
    def __init__(self, max_qps):
        self.max_qps = max_qps
        self.lock = Lock()
        self.timestamps = []

    def acquire(self):
        with self.lock:
            now = time.time()
            self.timestamps = [t for t in self.timestamps if now - t < 1]
            if len(self.timestamps) >= self.max_qps:
                sleep_time = 1 - (now - self.timestamps[0])
                if sleep_time > 0:
                    time.sleep(sleep_time)
                now = time.time()
                self.timestamps = [t for t in self.timestamps if now - t < 1]
            self.timestamps.append(now)

# === 限速器实例 ===
qps_limiter = QPSLimiter(max_qps=20)

# === 保存函数 ===
def save_posts_to_csv(posts, stock_code, append=True):
    if not posts:
        return
    df = pd.DataFrame(posts)
    output_dir = "output"
    os.makedirs(output_dir, exist_ok=True)
    filename = os.path.join(output_dir, f"{stock_code}_posts.csv")
    if append and os.path.exists(filename):
        df.to_csv(filename, mode='a', index=False, header=False, encoding="utf-8-sig")
    else:
        df.to_csv(filename, index=False, encoding="utf-8-sig")
