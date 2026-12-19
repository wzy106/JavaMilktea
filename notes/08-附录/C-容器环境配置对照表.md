# 📎 附录 C：容器/环境配置对照表（本地 vs Docker）

> 🧭 [总目录](../README.md) · [附录导读](README.md) · ⬅️ 上一份：[📎 附录 B：核心依赖一览（Spring Boot 3.x）](B-核心依赖一览.md) · ➡️ 下一份：[📎 附录 D：全流程高频踩坑速查总表](D-高频踩坑速查总表.md)

| 配置项 | 本地开发 (`dev`) | Docker Compose (`docker`) |
| :--- | :--- | :--- |
| MySQL URL | `jdbc:mysql://localhost:3306/milktea_planet?...` | `jdbc:mysql://mysql:3306/milktea_planet?...` |
| Redis Host | `localhost` | `redis` |
| RabbitMQ Host | `localhost` | `rabbitmq` |
| AI 服务 Base URL | `http://localhost:8000` | `http://python-ai:8000` |
| 访问宿主机服务 | `localhost` | `host.docker.internal`（Linux 加 `extra_hosts: host-gateway`） |
| 容器内应用监听地址 | 默认即可 | Python 必须 `0.0.0.0`；Java 默认 `0.0.0.0` |
| 数据库初始化 | 手动执行 sql | `/docker-entrypoint-initdb.d/init.sql`（仅首次空卷执行） |
| 数据持久化 | 本地文件 | named volume（`mysql-data` 等） |
| 时区 | 本机时区 | `TZ=Asia/Shanghai` + MySQL `--default-time-zone=+08:00` + JVM `-Duser.timezone` |
| 前端 API 地址 | `VITE_API_BASE_URL=/api`（Vite 代理到 `localhost:8080`） | 前端构建产物里仍为 `/api`，由 Nginx 反代到 `http://java-backend:8080`（同源） |
| 前端访问地址 | `http://localhost:5173`（`npm run dev`） | `http://localhost`（Nginx :80 容器） |
| 敏感配置 | `.env` / 本地配置 | 环境变量 / Compose `.env` / Docker secrets，不进镜像源码；前端只有公开的 `VITE_*` |

---

> 🧭 [返回总目录](../README.md) · [返回附录导读](README.md)
