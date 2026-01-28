import requests
import re
import json
import time
import os
import threading
from collections import Counter

import pandas as pd
from bs4 import BeautifulSoup

from utils import qps_limiter, save_posts_to_csv

# 全局日志锁，确保多线程写日志是串行的
LOG_LOCK = threading.Lock()


def get_url(stock_code, page):
    if page == 1:
        return f"https://guba.eastmoney.com/list,{stock_code},f.html"
    else:
        return f"https://guba.eastmoney.com/list,{stock_code},f_{page}.html"


def get_page_html(stock_code, page, proxy=None):
    url = get_url(stock_code, page)
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.9',
        'Connection': 'keep-alive',
    }
    proxies = {'http': proxy, 'https': proxy} if proxy else None
    try:
        resp = requests.get(url, headers=headers, proxies=proxies, timeout=10)
        resp.encoding = 'utf-8'
        return resp.text
    except Exception as e:
        print(f"❌ 请求失败（股票 {stock_code} 第 {page} 页）: {e}")
        return None


def parse_posts_from_html(html, stock_code):
    soup = BeautifulSoup(html, 'html.parser')
    script_tags = soup.find_all('script')
    for script in script_tags:
        if script.string and 'var article_list' in script.string:
            match = re.search(r'var article_list\s*=\s*({.*?});', script.string, re.DOTALL)
            if match:
                try:
                    json_str = match.group(1)
                    # 修掉末尾多余逗号
                    json_str = re.sub(r',\s*}', '}', json_str)
                    json_str = re.sub(r',\s*]', ']', json_str)
                    data = json.loads(json_str)
                    return extract_post_data(data, stock_code)
                except Exception as e:
                    print(f"⚠️ JSON 解析失败: {e}")
    return []


def extract_post_data(data, stock_code):
    posts = []
    for post in data.get('re', []):
        posts.append({
            'id': post.get('post_id'),
            'title': post.get('post_title', ''),
            'author': post.get('user_nickname'),
            'click_count': post.get('post_click_count'),
            'comment_count': post.get('post_comment_count'),
            'publish_time': post.get('post_publish_time'),
            'last_reply_time': post.get('post_last_time'),
            'url': f"https://guba.eastmoney.com/news,{stock_code},{post.get('post_id')}.html"
        })
    return posts


def parse_posts_with_retry(stock_code, page, proxy=None, retries=5, empty_retries=3):
    """
    保持你原来的语义：
    - 网络失败 / 解析失败 / 连续空页面超过 empty_retries -> 返回 []
    - 中间会根据 retries 做多次尝试
    """
    empty_count = 0

    for attempt in range(retries):
        qps_limiter.acquire()
        html = get_page_html(stock_code, page, proxy)
        if not html:
            print(f"⚠️ 股票 {stock_code} 第 {page} 页请求失败，第 {attempt+1} 次")
            continue

        posts = parse_posts_from_html(html, stock_code)

        if isinstance(posts, list) and len(posts) == 0:
            empty_count += 1
            print(f"⚠️ 股票 {stock_code} 第 {page} 页抓取成功但无帖子，第 {empty_count} 次空重试")
            if empty_count > empty_retries:
                print(f"🚫 股票 {stock_code} 第 {page} 页连续空页面达到上限，停止重试")
                return []
            continue  # 再试一次

        if posts:
            return posts
        else:
            print(f"⚠️ 股票 {stock_code} 第 {page} 页解析失败，第 {attempt+1} 次")

    print(f"❌ 股票 {stock_code} 第 {page} 页连续失败，跳过")
    return []


def all_post_ids_in_csv(posts, stock_code):
    """
    判断这一页的所有帖子 id 是否已经全部存在于历史 CSV 中。
    如果 CSV 不存在 / 读取失败，返回 False（不认为是重复）。
    """
    filename = os.path.join("output", f"{stock_code}_posts.csv")
    if not os.path.exists(filename):
        return False
    try:
        df = pd.read_csv(filename, usecols=["id"], dtype=str)
        existing_ids = set(df["id"].astype(str))
        page_ids = set(str(p["id"]) for p in posts if p.get("id") is not None)
        if not page_ids:
            return False
        return page_ids.issubset(existing_ids)
    except Exception as e:
        print(f"⚠️ 读取 CSV 出错（股票 {stock_code}）: {e}")
        return False


def remove_fake_page_from_csv(stock_code, fake_ids):
    """
    从 CSV 中删除 id 属于 fake_ids 的记录。
    这里既可以用在“批量删除”，也可以直接传入当前页 ids_set。
    """
    if not fake_ids:
        return
    filename = os.path.join("output", f"{stock_code}_posts.csv")
    if not os.path.exists(filename):
        return
    try:
        df = pd.read_csv(filename, dtype=str)
        original_len = len(df)
        df = df[~df["id"].isin(fake_ids)]
        df.to_csv(filename, index=False, encoding="utf-8-sig")
        print(f"🧹 股票 {stock_code} 删除假页面记录 {original_len - len(df)} 条")
    except Exception as e:
        print(f"⚠️ 删除假页面失败（股票 {stock_code}）: {e}")


def write_log(msg, logfile="run_complete.log"):
    """
    多线程安全写日志。
    """
    with LOG_LOCK:
        with open(logfile, "a", encoding="utf-8") as f:
            f.write(msg + "\n")



# ========= 主抓取逻辑：重复页立刻删 + 立刻重爬 =========

def crawl_stock_bar(stock_code, proxy=None,
                    max_empty_pages=2,
                    max_pages_limit=9999):
    """
    不使用 max_page：
    从第 1 页开始抓，
    - 连续 max_empty_pages 页为空则停止
    - 页码超过 max_pages_limit 也强制停止（防止跑飞）
    """

    failed_pages = []
    page_count = 0
    total_count = 0
    empty_page_count = 0
    max_dup_retries = 3

    page = 1
    stop_crawling = False

    while True:

        # 🛑 ----------- 硬上限保护 -----------
        if page > max_pages_limit:
            print(
                f"🛑 股票 {stock_code} 爬取页码超过 {max_pages_limit}，"
                f"触发安全停止机制，终止本股票抓取"
            )
            break

        dup_retry = 0

        while True:
            posts = parse_posts_with_retry(
                stock_code, page, proxy, retries=5, empty_retries=4
            )

            # ① ----------- 空页 -----------
            if not posts:
                failed_pages.append(page)
                empty_page_count += 1
                print(
                    f"📭 股票 {stock_code} 第 {page} 页为空（或失败），"
                    f"连续空页 {empty_page_count}/{max_empty_pages}"
                )

                if empty_page_count >= max_empty_pages:
                    print(f"✅ 股票 {stock_code} 连续空页达到 {max_empty_pages}，停止抓取")
                    stop_crawling = True

                page += 1
                break

            # 有数据，清零空页计数
            empty_page_count = 0

            ids_set = {str(p["id"]) for p in posts if p.get("id") is not None}
            if not ids_set:
                failed_pages.append(page)
                print(f"⚠️ 股票 {stock_code} 第 {page} 页无有效 ID，视为失败页")
                page += 1
                break

            # ② ----------- 判断假页面（全部旧数据）-----------
            if all_post_ids_in_csv(posts, stock_code):
                dup_retry += 1
                print(
                    f"🚫 股票 {stock_code} 第 {page} 页全部为历史数据，"
                    f"第 {dup_retry}/{max_dup_retries} 次判定为假页面"
                )

                remove_fake_page_from_csv(stock_code, ids_set)

                if dup_retry >= max_dup_retries:
                    failed_pages.append(page)

                    # 🔥🔥🔥 把假页面也计入空页 🔥🔥🔥
                    empty_page_count += 1
                    print(
                        f"📭 假页面已计为空页，"
                        f"当前连续空页 {empty_page_count}/{max_empty_pages}"
                    )

                    if empty_page_count >= max_empty_pages:
                        print(
                            f"✅ 股票 {stock_code} 连续空页（含假页）达到 {max_empty_pages}，停止抓取"
                        )
                        stop_crawling = True

                    page += 1
                    break

                time.sleep(1)
                continue

            # ③ ----------- 正常新数据 -----------
            page_count += 1
            total_count += len(posts)
            print(f"📌 股票 {stock_code} 第 {page} 页抓取成功，共 {len(posts)} 条")

            save_posts_to_csv(posts, stock_code, append=True)

            page += 1
            break

        if stop_crawling:
            break

    summary = (
        f"✅ 股票 {stock_code} 抓取结束：成功 {page_count} 页，共 {total_count} 条"
    )
    print(summary)
    write_log(summary)

    if failed_pages:
        fail_msg = f"⚠️ 股票 {stock_code} 失败/跳过页面: {sorted(set(failed_pages))}"
        print(fail_msg)
        write_log(fail_msg)


