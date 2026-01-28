# 删除爬取代码中 跳过页面过多的股票代码 非爬虫部分
import os
import re

def get_stocks_to_delete(logfile, threshold=10):
    skip_counts = {}
    pattern = re.compile(r"⚠️ 股票 (\d{6}) 跳过页面: \[([^\]]*)\]")
    with open(logfile, encoding="utf-8") as f:
        for line in f:
            m = pattern.search(line)
            if m:
                stock_code = m.group(1)
                pages = m.group(2)
                skipped_pages = [p.strip() for p in pages.split(',') if p.strip()]
                skip_counts[stock_code] = len(skipped_pages)
    # 找出跳过页面超过阈值的股票代码
    to_delete = {k for k, v in skip_counts.items() if v > threshold}
    print(f"⚠️ 跳过页面超过 {threshold} 的股票有 {len(to_delete)} 只：{sorted(to_delete)}")
    return to_delete

def delete_output_files(output_dir, stock_codes):
    deleted = 0
    for fname in os.listdir(output_dir):
        if fname.endswith("_posts.csv"):
            stock_code = fname[:6]
            if stock_code in stock_codes:
                fpath = os.path.join(output_dir, fname)
                os.remove(fpath)
                print(f"🗑️ 删除 output 目录下的 {fname}")
                deleted += 1
    print(f"共删除了 {deleted} 个 output 里的 CSV 文件。")

def clean_log(logfile, stock_codes):
    temp_logfile = logfile + ".tmp"
    with open(logfile, encoding="utf-8") as fin, open(temp_logfile, "w", encoding="utf-8") as fout:
        for line in fin:
            # 如果这一行里含有目标股票代码，就跳过不写
            if any(f"股票 {code}" in line for code in stock_codes):
                continue
            fout.write(line)
    os.replace(temp_logfile, logfile)
    print(f"日志 {logfile} 中相关股票的所有记录已删除。")

if __name__ == "__main__":
    output_dir = "output"
    logfile = "run_complete.log"
    threshold = 10

    to_delete = get_stocks_to_delete(logfile, threshold)
    if to_delete:
        delete_output_files(output_dir, to_delete)
        clean_log(logfile, to_delete)
    else:
        print("没有符合条件需要删除的股票。")
