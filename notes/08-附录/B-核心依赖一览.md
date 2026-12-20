# 📎 附录 B：核心依赖一览（Spring Boot 3.x）

> 🧭 [总目录](../README.md) · [附录导读](README.md) · ⬅️ 上一份：[📎 附录 A：项目完整数据库脚本（最终版）](A-项目完整数据库脚本.md) · ➡️ 下一份：[📎 附录 C：容器/环境配置对照表（本地 vs Docker）](C-容器环境配置对照表.md)

| 功能 | 依赖坐标 | 加入课程 |
| :--- | :--- | :--- |
| Web / REST / Jackson / 内嵌 Tomcat | `org.springframework.boot:spring-boot-starter-web` | 第 15 课 |
| 参数校验 | `org.springframework.boot:spring-boot-starter-validation` | 第 17 课 |
| MyBatis | `org.mybatis.spring.boot:mybatis-spring-boot-starter:3.0.3` | 第 14/15 课 |
| MySQL 驱动 | `com.mysql:mysql-connector-j`（`runtime`） | 第 13 课 |
| Redis | `org.springframework.boot:spring-boot-starter-data-redis` | 第 18 课 |
| RabbitMQ | `org.springframework.boot:spring-boot-starter-amqp` | 第 19 课 |
| Spring Security | `org.springframework.boot:spring-boot-starter-security` | 第 20 课 |
| JWT | `io.jsonwebtoken:jjwt-api/impl/jackson:0.12.5` | 第 20 课 |
| AOP | `org.springframework.boot:spring-boot-starter-aop` | 第 21 课 |
| Actuator 健康检查 | `org.springframework.boot:spring-boot-starter-actuator` | 第 24 课部署健康检查 |
| Prometheus 指标 | `io.micrometer:micrometer-registry-prometheus` | 第 35 课（`/actuator/prometheus`） |
| 熔断限流重试（进阶） | `io.github.resilience4j:resilience4j-spring-boot3` | 模块六 / 第 32 课 |
| Lombok | `org.projectlombok:lombok` | 第 15 课（可选） |
| 测试 | `org.springframework.boot:spring-boot-starter-test`、`spring-security-test` | 加餐 |
| Python | `fastapi`、`uvicorn[standard]`、`pydantic`、`httpx` | 第 23/25 课 |
| Python RAG | `jieba`（BM25 中文分词）、`redis`（会话/缓存/限流）、`prometheus-client`（`/metrics`） | 第 27–32/35 课 |
| 前端框架 | `vue`（Vue 3） | 第 26 课 |
| 前端构建 | `vite`、`@vitejs/plugin-vue`、`unplugin-auto-import`、`unplugin-vue-components`（Element Plus 按需引入） | 第 26 课 |
| 前端路由/状态 | `vue-router@4`、`pinia` | 第 26 课 |
| 前端 UI | `element-plus`、`@element-plus/icons-vue` | 第 26 课 |
| 前端请求 | `axios` | 第 26 课 |
| Markdown 安全渲染 | `marked`、`dompurify` | 第 26 课 |
| 向量库/观测基础设施 | `qdrant/qdrant:v1.12.4`、`prom/prometheus:v3.1.0`、`grafana/grafana:11.4.0`（Compose `observability` profile） | 第 28/35 课 |

**依赖版本管理**：凡是 Spring 官方 starter 都不写版本号，由 `spring-boot-starter-parent` 统一管理；第三方（MyBatis starter、jjwt、resilience4j）显式指定并放在 `<properties>` 里统一管理。遇到 Spring Boot 3 相关依赖，注意选用与 Boot 3 兼容的版本（很多老库只有 javax 版本，需要找 jakarta 迁移版本或替代库）。前端依赖由 `package.json` + `package-lock.json` 锁定版本，提交 lockfile，安装用 `npm ci`。

---

> 🧭 [返回总目录](../README.md) · [返回附录导读](README.md)
