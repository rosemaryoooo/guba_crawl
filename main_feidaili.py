# 非代理池测试
import pandas as pd
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from guba_crawler import crawl_stock_bar


def load_stock_info(file_path="AF_Co.xlsx"):
    """
    从 AF_Co.xlsx 中读取股票代码 Stkcd。
    - 第 0 行是列名（Stkcd, Stknmec, ...）
    - 第 1、2 行是说明/“没有单位”，需要跳过
    """
    df = pd.read_excel(file_path, sheet_name="sheet1", header=0, skiprows=[1, 2])

    symbols = []
    for _, row in df.iterrows():
        code = str(row["Stkcd"]).strip()
        if not code or code.lower() == "nan":
            continue
        stock_code = code.zfill(6)
        symbols.append(stock_code)

    # 测试时可以只取前几只：
    # symbols = symbols[:5]

    return symbols


def crawl_one_stock(stock_code):
    """
    单只股票的抓取逻辑，不用任何代理，直接本机访问。
    """
    filename = os.path.join("output", f"{stock_code}_posts.csv")
    if os.path.exists(filename):
        print(f"⏭️ 股票 {stock_code} 已存在 CSV，跳过")
        return

    try:
        print(f"🚀 开始抓取股票 {stock_code}（连续空页停止策略）...")
        crawl_stock_bar(stock_code)  # 不传 proxy，也不传 max_page
        print(f"✅ 股票 {stock_code} 抓取完成")
    except Exception as e:
        print(f"❌ 股票 {stock_code} 抓取出错: {e}")


def monitor_pool(futures, interval=30):
    """
    简单的线程池监控：每 interval 秒打印一次还有多少任务在跑。
    """
    while True:
        running = sum(1 for f in futures if not f.done())
        print(f"🕒 当前还有 {running} 个股票线程在运行")
        if running == 0:
            print("✅ 全部线程已完成！")
            break
        time.sleep(interval)


def run_threadpool(stock_info, max_workers=5):
    """
    使用线程池并发抓取。
    建议测试时 max_workers 先用 3~5，确认逻辑没问题再调大。
    """
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [
            executor.submit(crawl_one_stock, stock_code)
            for stock_code in stock_info
        ]

        monitor_thread = threading.Thread(
            target=monitor_pool, args=(futures, 30), daemon=True
        )
        monitor_thread.start()

        for future in as_completed(futures):
            try:
                future.result()
            except Exception as e:
                print(f"线程出现异常: {e}")

        monitor_thread.join()


if __name__ == "__main__":
    stock_info = load_stock_info("AF_Co.xlsx")
    print(f"📈 共加载 {len(stock_info)} 只股票，开始爬取（无代理，仅测试逻辑）...")
    run_threadpool(stock_info, max_workers=1)
