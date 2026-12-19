# 📎 附录 F：项目验收清单（学完自测）

> 🧭 [总目录](../README.md) · [附录导读](README.md) · ⬅️ 上一份：[📎 附录 E：高频面试题速答（用项目话术回答）](E-高频面试题速答.md) · ➡️ 下一份：[🎯 结语](结语.md)

**模块一（v0.1）**
- [ ] 能独立解释 JDK/JRE/JVM 关系与编译运行流程，能用 `javap` 看字节码
- [ ] 能说清 `int`/`long`/`double`/`BigDecimal` 的区别与金额存储方案
- [ ] 能写出封装完整的 `MilkTea`/`Drink` 类及其子类，正确使用 `this`/`super`/`@Override`
- [ ] 能用多态把不同饮品放进同一个集合统一结算，不写一堆 `instanceof`
- [ ] 能说清抽象类与接口的区别，知道 `Drink` 为什么是抽象类、`Discountable` 为什么是接口

**模块二（v0.2）**
- [ ] 能手写 ArrayList/HashMap 的核心流程（扩容、哈希取下标、树化条件）
- [ ] 能说出 `==` / `equals` / `hashCode` 的契约，能用 Stream 生成分组统计报表
- [ ] 能设计自定义异常 + 全局处理流程，能用 `Files` 读写、处理 `Scanner` 坑
- [ ] 能复现秒杀超卖并用 `synchronized`/`AtomicInteger`/条件更新修复
- [ ] 能画出 JVM 运行时区域、解释可达性分析与分代 GC，能排查 OOM/StackOverflow
- [ ] 能写反射 + 注解 + 动态代理的迷你 ORM/容器，解释 MyBatis Mapper 代理原理

**模块三（v0.3）**
- [ ] 能设计订单表结构（外键、唯一索引、快照字段、金额类型）并写连接查询
- [ ] 能把"扣库存 + 建订单 + 写明细"写进 JDBC 事务，处理 rollback 与资源关闭
- [ ] 能解释 ACID、四种隔离级别、脏读/不可重复读/幻读，以及条件更新防超卖
- [ ] 能用 Maven 管理依赖和生命周期，读懂 `pom.xml` 的 scope
- [ ] 能用 MyBatis XML 完成增删改查、动态 SQL、主键回填，理解 `#{}` 与 `${}` 区别

**模块四（v0.4）**
- [ ] 能说清 `@SpringBootApplication` 三大组成与自动配置原理，构造器注入
- [ ] 能设计 RESTful 接口并用三层架构实现，知道 PO/DTO/VO 区别
- [ ] 能实现 `Result<T>` + 校验 + `@RestControllerAdvice`，区分 `@Valid`/`@Validated`
- [ ] 能手写 Cache-Aside 并用空值/互斥锁/TTL 抖动应对穿透/击穿/雪崩
- [ ] 能配置 RabbitMQ Topic 交换机 + 队列 + 手动 ACK + 死信 + 消费幂等
- [ ] 能实现 JWT 签发/验签、SecurityFilterChain、角色鉴权、防 IDOR 越权
- [ ] 能写 AOP 切面日志/审计，清楚自调用失效与 CGLIB 限制
- [ ] 能写 `@Scheduled` 超时取消与 `@Async` 自定义线程池，知道多实例重复执行防护

**模块五（v0.5）**
- [ ] 能写 FastAPI 接口（Pydantic 校验、422、`/docs`、async/sync 区别）
- [ ] 能用 RestTemplate 设超时、区分异常、实现降级，处理跨语言字段命名差异
- [ ] 能写 Java/Python 多阶段 Dockerfile，能解释 Compose 服务名 DNS、健康检查、环境变量覆盖、数据卷
- [ ] 能实现 RAG 检索 + Prompt 约束 + 拒答 + 来源 + 降级，能讲清向量库/Embedding/Rerank 生产方案

**模块五扩展（v0.6 前端工程化）**
- [ ] 能用 Vite 创建 Vue 3 工程并集成 Element Plus / Vue Router / Pinia / Axios，理解 Vite 代理与生产 Nginx 反代的区别
- [ ] 能写 Axios 请求/响应拦截器：自动带 Bearer Token、解包 `Result<T>`、401 清 Token 跳登录、统一错误提示与 `handled` 标记
- [ ] 能用 Pinia 管理登录态并在路由守卫里做登录态判断与 redirect 回跳，知道前端权限校验不能替代后端
- [ ] 能完成登录注册、菜单点单、我的订单、AI 客服四个页面，处理 loading / 空 / 错误 / 防重复提交
- [ ] 能实现 SSE 流式全链路：Python `StreamingResponse` → Java `SseEmitter`（JDK HttpClient 读流）→ 前端 `fetch` + `ReadableStream` + `TextDecoder({stream:true})`
- [ ] 能用 `marked + DOMPurify` 安全渲染 AI Markdown，理解 localStorage Token 与 XSS/CSRF 的取舍
- [ ] 能写前端多阶段 Dockerfile + Nginx 配置（SPA `try_files`、`/api` 反代、SSE 关闭缓冲）并接入 Docker Compose 一键启动

---

> 🧭 [返回总目录](../README.md) · [返回附录导读](README.md)
