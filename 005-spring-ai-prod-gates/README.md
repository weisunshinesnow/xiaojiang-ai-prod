# 005 Spring AI 2.0 接进采购与合同系统

文章：[Spring AI 2.0 接进采购与合同系统：Demo 能跑，上线要过的几道闸](https://blog.csdn.net/wei_wei10/article/details/172997363)

这篇文章讲的是“能 demo”和“能上线”之间那几道闸：动作分档、草稿隔离、字段校验、权限透传、幂等、人工确认、超时降级、评测回归、审计和成本归因。这里放的是文中提到的全部可复制资产。

## 文件

| 文件 | 解决什么问题 |
|---|---|
| `AI上线生产检查表.csv` | 19 项上线闸口，字段是「闸口 / 上线前要确认 / 怎么验证 / 不通过怎么办 / 严重度」。评审前逐项过一遍 |
| `迁移检查表.csv` | 版本升级项：JDK、Boot 4、Jakarta、Jackson 3 包名、Cloud 版本线、ChatModel 工具循环、会话 id 等 |
| `springai_fit.py` | 读 pom 给三档结论：能接 2.x / 只能停 1.x / 接不上；退出码可直接给 CI |
| `pom-最小接入.xml` | Boot 4.2 + Spring AI 2.1.1 + Cloud 2026.0 + JDK 21 的最小可用组合 |
| `fixtures/` | 三份样例 pom（2.7 / 3.5 / 4.1），用来复现脚本输出 |

## 先跑判断脚本

```bash
python springai_fit.py \
  --pom fixtures/pom-boot27.xml \
  --pom fixtures/pom-boot35.xml \
  --pom fixtures/pom-boot41.xml
```

实测输出（2026-12 口径，日期相关数字会随当天变化）：

```text
= fixtures/pom-boot27.xml =
  JDK 8｜Boot 2.7.18｜Cloud 2021.0.5｜Spring AI 未引入
  判定：接不上
  路线：侧车：独立 AI 服务跑 4.x + Spring AI 2.x，老系统只加一个 HTTP 客户端

= fixtures/pom-boot35.xml =
  JDK 17｜Boot 3.5.15｜Cloud 2025.0.3｜Spring AI 未引入
  判定：只能停 1.x
  路线：Spring AI 1.1.8 / 1.0.9（Boot 3.5 线），或直接排期升 4.1

= fixtures/pom-boot41.xml =
  JDK 21｜Boot 4.1.4｜Cloud 2025.1.6｜Spring AI 2.1.1
  判定：能接 2.x
  路线：原地升级：Spring AI 2.0.4 / 2.1.1 + Cloud 2025.1 / 2026.0 + JDK 17+
```

退出码：全部“能接”返回 0；只要有一份接不上或只能停 1.x 就返回 1，可以直接塞进 CI 卡门。

脚本只看四件事：JDK、Spring Boot、Spring Cloud、Jackson。pom 里读不到 Boot 版本会直接判“接不上”，因为它不敢猜。

## 检查表怎么用

1. 先给每个 AI 功能定档（只读 / 草稿 / 受控写 / 长流程 Agent），定完再谈开放范围。
2. 硬拦项不通过就别排上线：草稿隔离、权限透传、写操作确认、幂等控制。
3. 「怎么验证」那列写的是构造什么样本，不是“点一遍看看”。样本要能复现，最好沉淀进回归集。
4. 高危项集中在写操作和权限：金额币种、主数据匹配、越权单据号、重复提交、超时后状态未知。

## 边界

- 场景是泛化的采购 / 合同 / 付款流程，不对应任何具体客户，也没有真实单据数据。
- 版本结论按 2026-12 的官方发布记录核对；OSS 支持日期会变，用前建议对一遍官方公告。
- 脚本只做静态读取，不做依赖解析，也不联网查版本，所以它不会替你判断某个 starter 是否真的能跑。
