import pandas as pd
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from guba_crawler import crawl_stock_bar, get_max_page


# ============================================================
#   读取 AF_Co.xlsx（去掉前两行说明内容）
# ============================================================
def load_stock_info(file_path="AF_Co.xlsx"):
    """
    - 读取 sheet1
    - header=0：第一行为列名（Stkcd, Stknmec, ...）
    - skiprows=[1,2] 跳过掉第二行和第三行
    """
    df = pd.read_excel(file_path, sheet_name="sheet1", header=0, skiprows=[1, 2])

    symbols = []
    for _, row in df.iterrows():
        code = str(row["Stkcd"]).strip()
        if not code or code.lower() == "nan":
            continue
        stock_code = code.zfill(6)
        symbols.append(stock_code)

    # 测试阶段建议控制数量，例如只跑前 5 个：
    # symbols = symbols[:5]

    return symbols


# ============================================================
#   动态代理池（保持你的原逻辑）
# ============================================================
def get_dynamic_proxy():
    return "http://k114.kdltps.com:15818"


# ============================================================
#   单股票处理逻辑
# ============================================================
def crawl_one_stock(stock_code):
    filename = os.path.join("output", f"{stock_code}_posts.csv")

    if os.path.exists(filename):
        print(f"⏭️ 股票 {stock_code} 已存在 CSV，跳过")
        return

    proxy = get_dynamic_proxy()

    try:
        # 👇 使用代理动态获取最大页数
        max_page = get_max_page(stock_code, proxy=proxy)
        print(f"🚀 开始抓取股票 {stock_code}，动态最大页 {max_page} ...")

        crawl_stock_bar(stock_code, max_page, proxy=proxy)

        print(f"✅ 股票 {stock_code} 抓取完成")

    except Exception as e:
        print(f"❌ 股票 {stock_code} 抓取出错: {e}")


# ============================================================
#   线程池监控
# ============================================================
def monitor_pool(futures, interval=30):
    while True:
        running = sum(1 for f in futures if not f.done())
        print(f"🕒 当前还有 {running} 个股票线程在运行")

        if running == 0:
            print("✅ 全部线程已完成！")
            break

        time.sleep(interval)


# ============================================================
#   线程池执行
# ============================================================
def run_threadpool(stock_info, max_workers=20):
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(crawl_one_stock, code) for code in stock_info]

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


# ============================================================
#   主程序
# ============================================================
if __name__ == "__main__":
    stock_info = load_stock_info("AF_Co.xlsx")
    print(f"📈 共加载 {len(stock_info)} 只股票，开始爬取（代理池 + 动态 max_page）...")

    # 生产用 20~50，测试用 3~5
    run_threadpool(stock_info, max_workers=50)
