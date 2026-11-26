# 槐里社区口述史话筒服务

编导登记当天的节目单，主持人按序开轮、发麦和下调发言上限，话筒值班员逐拍报送声音或静音。记录员用轮次摘录和整场总表核对实际播出的次序与时长。结束服务后，以同一状态目录重开即可按原号复领。声音拍是整数计时事件。

## 运行

使用 Python 3.11 标准库。在项目根目录运行。

```sh
python3 -B check_project.py
python3 -B demo.py
python3 -B -m program.service --directory state --port 8080 --sample
```

第一条命令通过物化时提供的标准入口执行完整正常回归。演示使用独立临时目录，经真实环回 HTTP 完成两轮并重开，输出包含实播计量和收场证据的 `POINTWISE_SCENARIO`。服务命令监听 `127.0.0.1`，在状态目录分别保存 `host.sqlite3` 和 `booth.sqlite3`。`--sample` 只初始化尚未存在的 `huaili` 场次，保留已经登记的配置和首执。

## HTTP 接口

提交 UTF-8 JSON 对象。`program_id`、`round_id`、`turn_id`、`request_id` 和 `tick_id` 是非空白字符串。包含特殊字符的查询原号需按 URL 路径段编码。轮号在服务内全局唯一。时长为 SQLite 有符号整数范围内的秒数，节目单初始上限至少为 1，下调可到 0。`sound` 必须显式提交 JSON 布尔值。

| 方法和路径 | 请求 JSON 示例 | 业务结果 |
| --- | --- | --- |
| `POST /agenda` | `{"program_id":"huaili","rounds":[{"round_id":"old-street","title":"老街开铺","initial_limit_seconds":8}]}` | 整单登记或编辑，返回有序轮次、初始上限和开轮事实。已开轮次的次序、名称及初始上限固定。整场发布后范围固定。样例文档列有完整两轮。 |
| `POST /rounds/open` | `{"program_id":"huaili","round_id":"old-street","request_id":"open-1"}` | 固定开轮事实和初始规则。任何前轮没有完成停麦，或前轮又在开麦办理中，均拒绝。 |
| `POST /mic` | `{"round_id":"old-street","request_id":"mic-1","action":"open"}` | 为当前轮开麦。开麦原号用作 `turn_id`，话筒端提交后才确认。 |
| `POST /mic` | `{"round_id":"old-street","request_id":"stop-1","action":"stop","turn_id":"mic-1"}` | 停掉匹配的任次。轮次仍可操作时能用新号重新开麦，累计和上限随轮保留。 |
| `POST /ticks` | `{"round_id":"old-street","turn_id":"mic-1","tick_id":"P20","sound":true}` | 实播返回 `played`、实播 `sequence` 和 `played_seconds`。静音返回 `silence`，序号为空且不增时。 |
| `POST /limits/lower` | `{"round_id":"old-street","request_id":"L1","limit_seconds":5}` | 在当前轮申请降低累计上限。确认结果带办理时的有效 `limit_seconds` 和实播 `played_seconds`。 |
| `POST /closeouts` | `{"program_id":"huaili","round_id":"old-street","request_id":"clip-1"}` | 停麦后固定轮次摘录，含实播拍的原拍号、任次和序号。 |
| `POST /closeouts` | `{"program_id":"huaili","request_id":"total-1"}` | 全部摘录齐备后固定总表，按节目单次序列出各摘录并合计。 |
| `GET /receipts/{request_id}` | 无请求体 | 按原号查看办理状态、原首执和固定成果。 |

正常应答为 HTTP 200，业务拒绝为 409，输入错误为 400，未知原号为 404。`pending` 和 `waiting` 为 202，表示下调待查或收场待办。终局回复包含 `receipt.request_id`，收场首执同时包含 `receipt.artifact_ref` 与 `artifact`。原号绑定操作和全部原入参，同号同参续办或复领，同号异参返回 `request_conflict`。待定下调可以续投查询未送达的请求，查单也能取回已确认但原回包未送达的裁决。已登记下调只在原轮办理，其他轮次可以在满足顺序条件时继续推进。

话筒以实播累计加 1 与当时有效上限比较，等于上限仍可播。静音、拒播和等待均不入实播计数。同任次下原拍重投保留原结果及序号，返回的累计为本次读取时的实播量。同拍异标记报冲突。已停任次的报拍拒绝。下调必须严格降低当时有效上限，拟上限低于已经实播的秒数时拒绝。尚无话筒端规则的已开轮次会在第一次开麦或第一次下调时装入初始规则。

收场请求未取得确认停麦与稳定证据时返回待办。之后继续提交原请求即可结轮。静音轮可生成 0 秒空摘录。轮次冻结或下一轮开启后，前轮不再发麦。对一场先结第二轮再结第一轮，整场总表仍按节目单次序排列。已冻结成果在同库重开后按原号原范围复领。

## 样例核对

首轮报送 P20、静音 S1、P10 和 P20 的重投。首轮实播只有 P20 与 P10，累计 2 秒。主持人下调至 5 秒后停麦。次轮实播 R3、R1、R2，累计 3 秒。先提交次轮摘录再提交首轮摘录时，总表仍先列《老街开铺》，后列《河埠记忆》，合计 5 秒。重开服务后，两份摘录和总表应与首次办理的结果相同。
