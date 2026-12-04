# 卷潮 · 海边社区风向布广告屏待展选线

贝棚海边社区有四个布面展示位。志愿组登记背景布与方向布，到场后可能遇到临时人员占位、新风向或撤展。以往会在公告口继续流转旧站位纸，另一组只看风速而忘记固定架用途。服务保存物料清查、候选位置及容量、当前时窗和实际反馈，再发一次可复核的位置签。工作流、实景和阈值均为合成演示。

| 身份 | 工作 |
|---|---|
| admin | 管理位点状态、签实际展示位置、导入历史观察 |
| operator | 核查布幅、写现场占位和风况，生成排序，记真实演出 |
| viewer | 查看布库、位置负载和已签交接 |

1. 值班读取 HARBOR-01 背景布和贝棚站位。
2. 为十八人演出登记 SHOW-28000 当日时窗。
3. 读取当前覆盖全段的两处风向公告，计算第一版候选。
4. 贝棚主位临时加入十人，只给本组留下十四人容量，旧推荐失效。
5. 现场核实潮阶备位、适配的布幅和当地公告。
6. 新候选绑同一现场签后签一次潮阶演出位。
7. 签时借一个已复检的实物架；演出结束填现场十七人到场、布料留展，并把架子放回。
8. 若现场记录来得迟又记了松脱，新候选和旧签都作废，按复检清单先查该查的一侧。

## 启动

```sh
python3 -m app demo
python3 -m unittest discover -s tests -q
python3 -m app seed
python3 -m app call shore-map --role viewer
cp .env.example .env
docker compose up -d --build --wait
```

`POST /session` 传 `role` 与 `password` 取得演示令牌，三密码为 `admin-demo`、`operator-demo`、`viewer-demo`。命令通过 `POST /commands/<command>` 执行。 `GET /health` 返回健康， `python3 -m app commands --role operator` 列出操作集。

仅使用 Python 3.11.2 标准库，SQLite 保存各类现场证据和状态，运行配置与访问规则见 docs。 [物料和占位](docs/shore-constraints.md) [排序和复盘](docs/rolling-stage-model.md) [现场签领](docs/field-signoff.md) [架子与复检](docs/mount-recheck.md)。MIT License。
