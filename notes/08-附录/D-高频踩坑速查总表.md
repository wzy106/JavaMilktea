# 📎 附录 D：全流程高频踩坑速查总表

> 🧭 [总目录](../README.md) · [附录导读](README.md) · ⬅️ 上一份：[📎 附录 C：容器/环境配置对照表（本地 vs Docker）](C-容器环境配置对照表.md) · ➡️ 下一份：[📎 附录 E：高频面试题速答（用项目话术回答）](E-高频面试题速答.md)

| 阶段 / 报错 | 原因 | 解决方案 | 对应课 |
| :--- | :--- | :--- | :--- |
| `javac` 不是内部或外部命令 | PATH 未配或未重开终端 | 配 `JAVA_HOME` + `%JAVA_HOME%\bin`，重开终端 | 第 1 课 |
| `class X is public, should be in X.java` | 文件名与 public 类名不一致 | 完全一致（大小写敏感） | 第 1 课 |
| `Main method not found` | `main` 大小写或签名错 | 严格写 `public static void main(String[] args)` | 第 1 课 |
| 整数相除丢小数 / 金额精度错 | int 除法截断 / double 二进制误差 | `(double)` 或 `BigDecimal("...")` / 存"分"整数 | 第 2 课 |
| `long x = 10000000000;` 编译错 | 整数字面量默认 int | 加 `L` | 第 2 课 |
| `if (stock)` 编译报错 | Java 条件必须 boolean | 写关系表达式 | 第 3 课 |
| `switch` 穿透 / 不支持类型报错 | 缺 `break` / 用了 long、double、boolean | 补 `break` 或 `case ->`；改 if/else | 第 3 课 |
| 字符串 `==` 比较时对时错 | `==` 比引用地址 | `.equals()` / `Objects.equals()` | 第 3 课 |
| 写了有参构造后无参构造报错 | 默认无参构造被覆盖 | 显式定义无参构造 | 第 4 课 |
| `NullPointerException` | 引用为 null 调方法/取字段 | 判空；`"常量".equals(var)`；Optional；日志定位 | 第 4/12 课 |
| 多态下字段值总是父类的 | 字段不参与多态，只有实例方法参与 | 用 getter 方法 | 第 5 课 |
| `ClassCastException` | 向下转型实际类型不匹配 | `instanceof` 先判断（可用模式匹配） | 第 5 课 |
| 抽象类 `new` 报错 / 接口有构造方法想不通 | 抽象类不可实例化但有构造；接口无状态无构造 | 理解 is-a 与 can-do；见第 6 课 | 第 6 课 |
| 遍历集合删除元素抛 `ConcurrentModificationException` | for-each 中直接删 | `Iterator.remove()` / `removeIf` | 第 7 课 |
| `HashSet` 没去重 / `HashMap` 取不到 | 重写 equals 没重写 hashCode | 成对重写；Key 用不可变对象 | 第 7 课 |
| `List.of`/`Arrays.asList` 调用 add 报错 | 不可变/定长视图 | 复制到 `new ArrayList<>()` | 第 7 课 |
| `Scanner.nextInt()` 后 `nextLine()` 为空 | 残留换行符 | 统一 `nextLine().trim()` + `parseInt` | 第 8 课 |
| `NumberFormatException` | 文本不是合法数字 | 校验 + `trim` + try-catch | 第 8 课 |
| 中文乱码 / 找不到文件 | 编码未显式指定 / 相对路径基于工作目录 | 显式 UTF-8；路径配置化，打印绝对路径排查 | 第 8 课 |
| 循环字符串 `+=` 很慢 | 每次生成新对象 | `StringBuilder` | 第 8 课 |
| `finally` 里 return 吞异常 | finally 覆盖返回值/异常 | 禁止在 finally 中 return/throw | 第 8 课 |
| 调 `run()` 不开新线程 / 二次 `start()` 抛异常 | 方法调用 vs 启动线程；线程生命周期一次 | `start()`；每次新建或线程池 | 第 9 课 |
| 多线程超卖 / 库存变负 | 读-改-写非原子；volatile 不保原子 | `synchronized` / `ReentrantLock` / `AtomicInteger` / SQL 条件更新 | 第 9/13 课 |
| 加了锁还超卖 | 锁对象不共享 / 锁范围不对 | 共享 final 锁对象；统一所有写路径 | 第 9 课 |
| `OutOfMemoryError: Java heap space` | 堆对象过多/泄漏/无界集合 | dump 分析；有界集合/缓存；调 `-Xmx` 需先查明原因 | 第 10/7 课 |
| `StackOverflowError` | 无限递归/递归过深 | 终止条件；改迭代 | 第 10 课 |
| `Metaspace` OOM / Direct buffer OOM | 动态类过多 / 堆外内存泄漏 | 查代理/类加载器泄漏；限制大小；查 NIO/Netty | 第 10 课 |
| 反射报 `IllegalAccessException` / `NoSuchMethodException` | 非 public 未 `setAccessible` / 参数类型没精确匹配 / 重载 | `getDeclaredMethod` + 参数类型数组 + `setAccessible(true)` | 第 11 课 |
| 反射调用报 `InvocationTargetException` | 目标方法内部抛了异常 | `getCause()` 取真实异常 | 第 11 课 |
| 注解运行时读不到 | `@Retention` 不是 RUNTIME | `@Retention(RetentionPolicy.RUNTIME)` | 第 11/21 课 |
| 流重复使用抛 `IllegalStateException` | Stream 一次性 | 从数据源重新创建流 | 第 12 课 |
| `Collectors.toMap` 重复 Key / NPE | Key 重复无合并函数 / Value 为 null | 传 merge 函数；过滤 null | 第 12 课 |
| MySQL `Public Key Retrieval is not allowed` | MySQL 8 `caching_sha2_password` + 关闭 SSL | URL 加 `allowPublicKeyRetrieval=true`（开发） | 第 13 课 |
| XML 中 `&` 报错 | XML 语法转义 | 写 `&amp;` 或换 properties/yml | 第 13/14 课 |
| `No suitable driver` / 驱动类找不到 | 驱动未在 classpath / 旧类名 | 加 `mysql-connector-j`；用 `com.mysql.cj.jdbc.Driver` | 第 13 课 |
| SQL 注入 / 登录绕过 | Statement 拼接 SQL | 全部 `PreparedStatement` 的 `?`；MyBatis 用 `#{}` | 第 13/14 课 |
| 库存超卖（数据库层） | 先查后改有竞态 | `UPDATE ... WHERE stock >= ?` 看影响行数；事务 + 条件更新 | 第 13/16 课 |
| 事务不回滚 / 部分成功 | 没开事务、不同连接、受检异常默认不回滚、异常被吞 | 同连接 `setAutoCommit(false)` / `@Transactional(rollbackFor=Exception.class)` | 第 13/16 课 |
| MyBatis `Invalid bound statement (not found)` | namespace/方法名/XML 扫描路径不对 | 核对 namespace 与接口全限定名、id 与方法名、mapper-locations | 第 14 课 |
| MyBatis 插入成功但查不到 | SqlSession 没 commit | `session.commit()` / Spring 事务 | 第 14 课 |
| MyBatis 字段映射为 null | 下划线转驼峰没开 / 列名不一致 | 配置 `map-underscore-to-camel-case` 或 resultMap | 第 14 课 |
| Spring Boot `Failed to configure a DataSource` | 引入 JDBC/MyBatis starter 但没配数据源 | 补全 `spring.datasource.*` | 第 15 课 |
| `NoSuchBeanDefinitionException` / `NoUniqueBeanDefinitionException` | 没注解/不在扫描包/多个实现 | 加注解、启动类根包、`@Primary`/`@Qualifier` | 第 15 课 |
| 启动循环依赖报错 | 构造器循环依赖 | 重构拆分；不要用字段注入掩盖 | 第 15 课 |
| 端口 8080 被占用 | 旧进程占端口 | 改 `server.port` 或结束旧进程 | 第 15 课 |
| 接口 404 / Whitelabel 页 | Controller 未被扫描/路径错/方法不对 | 检查包位置、Mapping、请求方法 | 第 15/16 课 |
| 接口 415 | 缺 `Content-Type: application/json` | 加请求头 | 第 16 课 |
| 请求 JSON 反序列化失败 | 字段缺失/类型错误/无无参构造 | 对照 DTO；Jackson 需无参构造或 record；看 400 handler 信息 | 第 16/17 课 |
| `@Transactional` 不生效 | 自调用、非 public、final、异常被吞、受检异常 | 拆 Bean；public；`rollbackFor = Exception.class` | 第 16 课 |
| 参数校验不生效 | 没加 validation starter / 没加 `@Valid` / 嵌套缺级联 | 加依赖和注解；嵌套加 `@Valid` | 第 17 课 |
| 500 返回泄露 SQL/类名 | 把异常 message 直接返回前端 | 兜底异常只返回通用提示，堆栈只进日志 | 第 17 课 |
| Redis 乱码二进制值 | 用默认 JDK 序列化的 RedisTemplate | 用 `StringRedisTemplate` + Jackson JSON | 第 18 课 |
| 缓存与 DB 不一致 | 先删缓存再改库 / 删除失败 / 并发回填 | 先更新 DB 再删缓存；TTL 兜底；删除失败重试/binlog | 第 18 课 |
| 缓存穿透/击穿/雪崩 | 查不存在数据 / 热点 Key 过期 / 大批 Key 同时过期 | 空值缓存+布隆 / 互斥锁+逻辑过期 / TTL 抖动+多级缓存+限流 | 第 18 课 |
| RabbitMQ `Connection refused` / guest 被拒 | 没启动/端口错/guest 仅限 localhost | 检查容器；自定义用户；用 5672（非 15672） | 第 19 课 |
| 消息没被消费 / `NOT_FOUND - no queue` | 队列未声明 / routing key 不匹配 | 看管理后台 Exchange-Bindings-Queue；核对 routing key | 第 19 课 |
| 消息重复消费 / 消费失败无限重试 | at-least-once 投递 / `requeue=true` 循环 | 消费幂等（Redis/唯一索引）；手动 ACK + 失败 Nack 不重入 → 死信 | 第 19 课 |
| 所有接口突然 401 / 提示登录 | 加了 Security 没放行公开接口 / Token 无效 | 配 `permitAll`、检查 Token 有效期与 `Authorization: Bearer ` 格式 | 第 20 课 |
| 管理员接口 403 | 权限名缺 `ROLE_` 前缀 / 规则顺序错 | `ROLE_` + role；具体规则在 `anyRequest` 之前 | 第 20 课 |
| `WeakKeyException` | JWT 密钥不足 32 字节 | 用足够长随机密钥（环境变量） | 第 20 课 |
| 401/403 响应的不是统一 Result 格式 | 安全异常在过滤器链，不进全局异常处理 | 配置 `authenticationEntryPoint`/`accessDeniedHandler` 写 JSON | 第 20 课 |
| 切面不生效 | 没 `@Aspect`/`@Component`/没 AOP starter/自调用/非 public | 检查注解与依赖；拆 Bean 调用 | 第 21 课 |
| `@Around` 后返回值变 null | 忘记 `return pjp.proceed()` | 始终 return | 第 21 课 |
| 定时任务互相阻塞 / 时间不准 | 默认调度线程池=1 / 时区 UTC | 配 `spring.task.scheduling.pool.size`；`zone="Asia/Shanghai"` | 第 22 课 |
| 多实例定时任务重复执行 | 每个实例都会触发 | 幂等条件更新 + ShedLock/XXL-JOB | 第 22 课 |
| `@Async` 没异步 / 拿不到登录态 | 自调用/非 public/final；ThreadLocal 不跨线程 | 拆 Bean；传 userId 参数；TaskDecorator 传播上下文 | 第 22 课 |
| Java 调 Python 卡死/线程耗尽 | RestTemplate 没设超时 / 下游慢 | 设 connect/read timeout；熔断降级；异步化长任务 | 第 23 课 |
| FastAPI 返回 422 | Pydantic 参数校验失败 | 查请求体字段名/范围；Java 侧打印响应体 | 第 23 课 |
| Java 反序列化 `priceCents` 为 0 | Python 返回 `price_cents`，Jackson 驼峰没对上 | `@JsonProperty("price_cents")` 或统一命名策略 | 第 23 课 |
| 容器里连接别的服务失败 | 写了 `localhost` | Compose 服务名作域名（`mysql`、`redis`、`python-ai`） | 第 24 课 |
| 容器里宿主机服务连不上 | `localhost` 指容器自己 | `host.docker.internal`；Linux 配 `host-gateway` | 第 24 课 |
| Python 容器端口访问不到 | uvicorn 绑定 127.0.0.1 | `--host 0.0.0.0` | 第 24 课 |
| `mvnw` 在容器里 `not found` / `\r` | Windows CRLF | `sed -i 's/\r$//' mvnw` 或 `.gitattributes` | 第 24 课 |
| Java 容器 OOM 被 Kill（exit 137） | JVM 堆按宿主机内存估算超过容器限制 | `-XX:MaxRAMPercentage=75.0` | 第 24 课 |
| MySQL 初始化 SQL 没执行 | 数据卷已存在，非首次初始化 | 手动导入或 `down -v` 后重建（会清数据） | 第 24 课 |
| RAG 无关问题也命中 / 有资料却 `hit=false` | 检索阈值/关键词不足；未用语义向量 | 停用词+阈值调试；Embedding 向量检索 + Rerank；建立评估集 | 第 25 课 |
| AI 回答幻觉/编造 | 缺少"仅根据资料，否则拒答"约束或检索错误 | 严格 System Prompt、低 temperature、拒答边界、Faithfulness 评估 | 第 25 课 |
| AI 接口慢/刷爆预算 | 无超时/无异步/无限流/无缓存 | 超时 + SSE 流式 + Redis 限流 + 缓存 + 异步任务 | 第 23/25 课 |
| 前端请求全部 401 / 登录后仍 401 | Token 未保存、`Authorization` 格式缺 `Bearer `、Token 过期、拦截器 401 处理死循环 | 查 localStorage 与 Network 请求头；401 拦截器只清 Token 并跳 `/login?redirect=...`，登录页不再触发跳转 | 第 26 课 |
| 前端页面数据是 `undefined` | Axios 响应拦截器已拆 `Result.data`，页面又取 `.data.data`；或后端未返回统一 `Result` | 统一只在拦截器拆包一次；页面直接用返回值；Network 看原始 JSON | 第 26 课 |
| 跨域 CORS 报错 | 前端直连 `localhost:8080` 没走代理 | 开发走 Vite `server.proxy`，生产走 Nginx `/api/` 反代（同源）；或确认后端 CORS 白名单 | 第 26 课 |
| 刷新前端路由 404（`/orders`） | SPA History 模式需要服务端回退 | Nginx `location / { try_files $uri $uri/ /index.html; }` | 第 26 课 |
| AI 打字机效果变成一次性全出 | Nginx/代理缓冲 SSE，或后端未逐块 flush | Nginx `proxy_buffering off`、响应头 `X-Accel-Buffering: no`；Python 逐块 yield；前端 `fetch` 流读取 | 第 26 课 |
| SSE 流式响应出现 `�` 乱码 | 多字节 UTF-8 字符被 chunk 切断，没用流式解码 | `new TextDecoder().decode(value, { stream: true })`；按 `\n\n` 维护 buffer 切事件 | 第 26 课 |
| `v-html` 渲染 AI 内容触发 XSS | 直接渲染未消毒 Markdown/HTML | 只用 `marked` + `DOMPurify.sanitize` 后的结果 `v-html`；其余用 `{{ }}` | 第 26 课 |
| 前端容器构建成功但 API 502 | Nginx `proxy_pass` 写了 `localhost:8080` 或后端未就绪 | 同一 Compose 网络用服务名 `http://java-backend:8080`；等后端启动；`docker compose logs frontend` | 第 26 课 |

---

> 🧭 [返回总目录](../README.md) · [返回附录导读](README.md)
