# 📎 附录 E：高频面试题速答（用项目话术回答）

> 🧭 [总目录](../README.md) · [附录导读](README.md) · ⬅️ 上一份：[📎 附录 D：全流程高频踩坑速查总表](D-高频踩坑速查总表.md) · ➡️ 下一份：[📎 附录 F：项目验收清单（学完自测）](F-项目验收清单.md)

1. **HashMap 和 ConcurrentHashMap 原理区别？**
   HashMap：数组 + 链表 + 红黑树（JDK 8），扰动函数 `h ^ (h >>> 16)`，容量 2 的幂，负载因子 0.75，链表长度 8 且容量 ≥ 64 树化；非线程安全。ConcurrentHashMap JDK 8 用 `Node` 数组 + CAS（put 空桶）+ `synchronized`（锁桶头节点），并发扩容多线程协助迁移，`size` 用 `baseCount + CounterCell` 近似统计；不允许 null key/value。
2. **ArrayList 扩容机制？** 默认构造不分配数组（共享空数组），首次 add 扩到 10；之后 `oldCapacity + (oldCapacity >> 1)` 即约 1.5 倍；`Arrays.copyOf` 复制。新增/删除中间元素 O(n)。
3. **synchronized 和 ReentrantLock 区别？** 前者 JVM 实现自动释放、非公平、单条件队列；后者 JDK AQS 实现需手动 unlock、可 tryLock 超时/可中断/公平锁/多 Condition。JDK 6 后 synchronized 有偏向/轻量/重量锁升级优化。
4. **volatile 能保证什么？** 可见性（强制刷新/读取主内存）+ 禁止指令重排（内存屏障）；不保证原子性（`i++` 仍不安全）；典型用途状态标志、双重检查单例的 instance 字段。
5. **线程池核心参数和执行流程？** corePoolSize、maximumPoolSize、keepAliveTime、workQueue、threadFactory、handler（+ 可选 allowCoreThreadTimeOut 等 7 个）；先核心线程 → 进队列 → 到最大线程 → 拒绝策略。为什么不用 Executors？无界队列 OOM / 无界线程数。
6. **JVM 内存区域与 GC？** 线程私有：PC、JVM 栈、本地方法栈；共享：堆（Eden/Survivor/Old）、方法区（元空间 Metaspace 存类元数据，本地内存）；GC 用可达性分析；新生代复制、老年代标记整理/清除；G1 分 Region 可预测停顿（JDK 9+ 默认），ZGC 超低停顿。OOM 排查：`-XX:+HeapDumpOnOutOfMemoryError` + MAT，`jmap -histo:live`。
7. **Spring IoC/DI 和 Bean 生命周期？** 容器管理 Bean 定义、实例化、依赖注入、初始化、代理、销毁；默认 singleton；推荐构造器注入（final、易测、显式依赖）。`@SpringBootApplication` = 配置 + 自动配置 + 组件扫描。
8. **Spring 如何解决循环依赖？三级缓存是什么？** 单例 Bean 的字段/Setter 循环依赖通过三级缓存解决：一级成品单例池、二级早期引用（已实例化未初始化/未代理）、三级 ObjectFactory 用于 AOP 提前生成代理对象；构造器循环依赖无法解决。Spring Boot 2.6+ 默认禁止循环引用（可配置允许但不推荐，应重构）。
9. **`@Transactional` 原理和失效场景？** AOP 代理（CGLIB/JDK）+ TransactionInterceptor；开启事务在连接上、方法正常 commit、异常按规则 rollback；失效：自调用、非 public、final/static、异常被 catch、受检异常没 rollbackFor、多线程、注入的是原始对象等。
10. **AOP 原理、JDK 代理 vs CGLIB？** Spring 启动时 BeanPostProcessor 创建代理；JDK 代理基于接口 + InvocationHandler（只能代理接口方法）；CGLIB 字节码生成子类（不能代理 final 类/方法/private/static）；Spring Boot 默认 CGLIB（proxyTargetClass=true）。自调用不走代理。
11. **Bean 生命周期？** 实例化（构造器/工厂）→ 属性填充 DI → BeanPostProcessor 前置 → `@PostConstruct`/`InitializingBean`/init-method → BeanPostProcessor 后置（AOP 代理常在此）→ 使用 → `@PreDestroy`/`DisposableBean`/destroy-method（仅 singleton）。
12. **缓存穿透、击穿、雪崩的区别与解决方案？** 见第 18 课表格：不存在的数据反复查（穿透：空值/布隆/参数校验）；热点 key 过期瞬间（击穿：互斥锁/逻辑过期）；大量 key 同时过期或 Redis 宕机（雪崩：TTL 抖动/多级缓存/高可用/限流熔断）。写路径先更新 DB 再删缓存，一致性极强场景不依赖普通缓存。
13. **RabbitMQ 如何保证消息不丢失？** 三段：生产者 Confirm + Returns / 本地消息表；Exchange/Queue/消息都持久化；消费者手动 ACK，失败 Nack(requeue=false) 进死信队列重试/告警。还要消费幂等（至少一次投递）。
14. **JWT 原理、优缺点、如何注销？** 三段式 Header.Payload.Signature，Payload Base64URL 可解码不可修改（签名防篡改）；无状态易扩展、跨语言；无法提前失效（黑名单 jti 或版本号/改密时间）、Token 泄露风险（HTTPS、短过期、刷新令牌、httpOnly Cookie 与 XSS/CSRF 权衡）。密码用 BCrypt。
15. **RAG 原理和优化思路？** 检索增强生成：离线解析/分块/Embedding/入库；在线检索 Top-K → Rerank → 拼 Prompt → LLM 生成 + 引用；降低幻觉、知识可更新可溯源。优化：分块策略、Embedding 模型、混合检索 BM25+向量、Rerank、查询改写、Prompt 约束、评估集（Hit Rate/Ragas）、拒答边界、流式体验。
16. **Java 如何调用 AI 服务并保证稳定性？** 超时（连接/读取）+ 异常分类（网络/超时降级、4xx 不重试、5xx 有限重试）+ 熔断（Resilience4j）+ 隔离（独立线程池/信号量）+ 限流 + 降级兜底结果；长耗时改异步/流式；日志 traceId 跨服务透传。
17. **进程和线程的区别？** 进程是资源分配的基本单位，有独立地址空间；线程是调度的基本单位，同进程线程共享堆/方法区但各有栈和 PC；线程切换开销远小于进程；线程通信容易出并发问题。
18. **前后端分离项目如何设计鉴权、跨域与登录态？** 登录成功后端签发 JWT，前端保存（localStorage 简单但需防 XSS；或 httpOnly+Secure+SameSite Cookie 但需启用 CSRF 防护）；请求通过 Axios 拦截器带 `Authorization: Bearer <token>`；后端 Security 过滤器非对称验证签名/过期并做角色与资源归属校验（前端权限判断只是 UX）；开发环境 Vite 代理、生产 Nginx 同源反向代理 `/api` 避免跨域，若直连则后端配置 CORS 白名单；401 统一清 Token 跳登录并保留 redirect 回跳；Token 密码等敏感信息不进前端环境变量与 Payload。
19. **SSE 和 WebSocket 怎么选？前端如何带 JWT 消费 SSE？** SSE 基于 HTTP 单向服务器推送，适合 LLM 流式回答/进度通知，自动重连、实现简单；WebSocket 全双工，适合聊天室/协同/语音。原生 `EventSource` 只支持 GET 且不能自定义请求头，所以 JWT 方案常用 `fetch` + `ReadableStream` 手动解析 `data:` 事件（或把 token 放 Cookie）；生产要关闭代理缓冲（`proxy_buffering off` / `X-Accel-Buffering: no`）并用 `AbortController` 支持停止生成。

---

> 🧭 [返回总目录](../README.md) · [返回附录导读](README.md)
