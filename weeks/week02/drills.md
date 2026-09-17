# Week02 Linux命令练习


## 1. 统计WARN数量


命令：

grep -c WARN app.log


输出：

90


说明：

-c表示统计匹配行数量。


---

## 2. 查看日志前5行和后5行


命令：

head -5 app.log

输出：

2026-09-08 15:31:17 ERROR api request_id=1000
2026-09-08 21:27:02 INFO api request_id=1001
2026-09-08 19:57:38 INFO db request_id=1002
2026-09-08 13:38:27 WARN api request_id=1003
2026-09-08 10:26:07 INFO cache request_id=1004


命令：

tail -5 app.log


输出：

2026-09-09 00:21:09 WARN api request_id=1195
2026-09-09 08:40:56 INFO api request_id=1196
2026-09-09 05:50:53 WARN auth request_id=1197
2026-09-08 23:38:47 WARN auth request_id=1198
2026-09-09 08:23:29 WARN db request_id=1199


---

## 3. 统计不包含INFO的日志数量


命令：

grep -v INFO app.log | wc -l


输出：

110


说明：

-v表示排除匹配内容。


---

## 4. ERROR日志模块统计


命令：

grep ERROR app.log | awk '{print $4}' | sort | uniq -c


输出：

      7 api
      1 auth
      7 cache
      5 db


说明：

awk用于提取模块字段。


---

## 5. 保存ERROR日志


命令：

grep ERROR app.log > errors.log


输出：

无输出


统计：

wc -l errors.log


输出：

20 errors.log


验证：

grep -c ERROR app.log


输出：

20


---

## 6. 提取request_id


命令：

grep ERROR app.log | awk '{print $5}' | head -3


输出：

request_id=1000
request_id=1007
request_id=1008


---

## 7. 错误命令测试


命令：

grep ERRROR app.log | wc -l


输出：

0


说明：

ERRROR拼写错误，因此没有匹配结果。