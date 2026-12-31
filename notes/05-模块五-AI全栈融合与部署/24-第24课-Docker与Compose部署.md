# 第 24 课：Docker 打包与 Docker Compose 一键部署

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 23 课：Java 集成 Python AI 服务](23-第23课-Java集成PythonAI服务.md) · ➡️ 下一课：[第 25 课：AI 全栈项目实战 —— RAG 智能问答系统](25-第25课-RAG智能问答实战.md)

> 🎬 **项目进度**：现在启动整个奶茶星球要手动做 6 件事：启动 MySQL 并导入建表脚本、启动 Redis、启动 RabbitMQ、装 Python 依赖跑 uvicorn、Maven 打包 Java 再 `java -jar`……换台电脑全都重来。用 Docker 把每个服务装进"集装箱"，用 Docker Compose 一条命令全部拉起。
>
> 🎯 **本课目标**：理解镜像/容器/仓库、Dockerfile 指令；会写 Java 多阶段构建与 Python 的 Dockerfile；掌握 Compose 的服务、网络、卷、环境变量、健康检查与依赖启动顺序；理解容器间服务名 DNS、`host.docker.internal`、端口映射；能排查常见容器故障。

## 1. Docker 核心概念：集装箱思维

| 概念 | 类比 | 说明 |
| :--- | :--- | :--- |
| **镜像（Image）** | 集装箱模板 / 安装盘 | 只读分层文件系统：操作系统基础层 + 运行时 + 应用代码 + 配置，**一次构建到处运行** |
| **容器（Container）** | 按模板造出来的集装箱实例 | 镜像 + 可写层；独立进程空间、文件系统、网络；隔离（Linux namespaces）与资源限制（cgroups） |
| **仓库（Registry）** | 集装箱码头仓库 | Docker Hub、阿里云 ACR、私服 Harbor；`docker pull/push` |
| **Dockerfile** | 造箱说明书 | 文本指令一步步构建镜像；每条指令生成一个层（Layer），层可缓存复用 |
| **数据卷（Volume）** | 外挂硬盘 | 持久化数据（数据库数据目录），容器删了数据还在 |
| **Docker Compose** | 整船调度清单 | YAML 定义多服务应用，一键 `up/down` |

**镜像 vs 虚拟机**：Docker 容器**共享宿主机内核**，只隔离进程/网络/文件系统，启动秒级、资源开销小；虚拟机要模拟整套硬件并运行完整 Guest OS，启动分钟级、占用大。

**常用命令速查**：

```bash
docker pull mysql:8.0                                     # 拉镜像
docker images                                             # 查看本地镜像
docker build -t milktea-java:v1 ./backend                 # 按 Dockerfile 构建镜像（-t 名称:标签）
docker run -d --name app -p 8080:8080 -e SPRING_PROFILES_ACTIVE=docker milktea-java:v1   # 运行容器
docker ps / docker ps -a                                  # 查看运行中/所有容器
docker logs -f <容器名>                                    # 跟踪日志（排错第一招）
docker exec -it <容器名> sh                               # 进入容器内部（调试）
docker inspect <容器名>                                    # 查看详细配置（IP、环境变量、挂载）
docker stop <容器名> && docker rm <容器名>                  # 停止、删除容器
docker rmi <镜像名>                                        # 删除镜像
docker system prune                                       # 清理无用资源（谨慎）
```

## 2. 编写 Dockerfile

**项目最终目录结构**：

```text
milktea-planet/
├── backend/                          # Java Spring Boot 项目
│   ├── src/
│   ├── pom.xml
│   ├── mvnw
│   ├── .mvn/wrapper/maven-wrapper.properties
│   ├── Dockerfile
│   └── .dockerignore
├── ai-service/                       # Python FastAPI 服务
│   ├── ai_service.py
│   ├── knowledge_base.py
│   ├── requirements.txt
│   ├── Dockerfile
│   └── .dockerignore
├── frontend/                         # Vue 3 + Vite 前端工程（第 26 课）
│   ├── src/
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   ├── nginx.conf                    # 生产 Nginx：静态资源 + /api 反向代理 + SPA 回退
│   ├── Dockerfile                    # node 构建 -> nginx 运行（多阶段）
│   └── .dockerignore
├── sql/
│   └── init.sql                      # 建库建表 + 初始数据（挂载到 MySQL 初始化目录）
└── docker-compose.yml                # 第 26 课会追加 frontend 服务（80 端口）
```

**Java 多阶段构建 `backend/Dockerfile`（推荐）**：

```dockerfile
# ---------- 阶段 1：用 Maven + JDK 编译打包 ----------
FROM eclipse-temurin:21-jdk-alpine AS build
WORKDIR /build

# 先复制依赖描述并下载依赖 —— 利用层缓存：pom.xml 没变时，改源码不会重新下载依赖
COPY .mvn/ .mvn/
COPY mvnw pom.xml ./
RUN chmod +x mvnw && sed -i 's/\r$//' mvnw && ./mvnw dependency:go-offline -B

# 再复制源码进行打包
COPY src ./src
RUN ./mvnw clean package -DskipTests -B

# ---------- 阶段 2：只用精简的 JRE 运行 ----------
FROM eclipse-temurin:21-jre-alpine
WORKDIR /app

# 非 root 用户运行更安全
RUN addgroup -S app && adduser -S app -G app

# 时区与容器内存感知的 JVM 参数
ENV TZ=Asia/Shanghai \
    JAVA_OPTS="-XX:MaxRAMPercentage=75.0 -Duser.timezone=Asia/Shanghai"

COPY --from=build /build/target/*.jar /app/app.jar
RUN chown app:app /app/app.jar
USER app

EXPOSE 8080
# 注意：exec 形式下要使用 shell 变量展开，需借助 sh -c；$JAVA_OPTS 不加引号以分词
ENTRYPOINT ["sh", "-c", "exec java $JAVA_OPTS -jar /app/app.jar"]
```

**关键点解释**：

- **多阶段构建**：构建天空用 JDK + Maven（几百 MB），最终镜像只含 JRE + jar，体积小且不泄露源码/依赖缓存；不需要在宿主机装 Maven/JDK。
- **层缓存顺序**：先 `COPY pom.xml` + `dependency:go-offline`，再 `COPY src`；pom 不变时改 Java 代码不会触发下载依赖，构建秒级完成。
- **`sed -i 's/\r$//' mvnw`**：Windows 下 Git 把 `mvnw` 换行转成了 CRLF，Linux 容器里执行会报 `/bin/sh: ./mvnw: not found` 或 `\r: not found` —— 这正是原笔记踩过的坑；也可以提交时配 `.gitattributes` 强制 `*.sh text eol=lf`。
- **`MaxRAMPercentage=75.0`**：JVM 在容器里自动感知容器内存上限并按比例设堆，避免硬编码 `-Xmx` 超过容器限额被 OOM Killer 杀掉；若固定 `-Xms/-Xmx`，确保小于容器 limits。
- **`TZ=Asia/Shanghai` / `-Duser.timezone`**：避免日志和数据库时间差 8 小时。
- **非 root 用户**：降低容器逃逸后的影响面（安全基线要求）。
- **`EXPOSE 8080`**：只是声明文档/元数据，**不发布端口**；真正映射靠 `docker run -p 8080:8080` 或 Compose `ports`。
- **为什么 `sh -c`**：`ENTRYPOINT ["java", "$JAVA_OPTS", "-jar", "app.jar"]` 的 exec 形式不会经过 shell，`$JAVA_OPTS` 不会被展开；用 `sh -c` 展开后 `exec java ...` 让 java 成为 PID 1，能正确接收 `SIGTERM` 优雅停机。
- **`.dockerignore`**（非常重要：避免把 target、.git、node_modules 等一并塞进构建上下文）：

```text
# backend/.dockerignore
target/
.git/
.idea/
.vscode/
*.iml
*.log
.env
```

**Python 服务 `ai-service/Dockerfile`**：

```dockerfile
FROM python:3.11-slim
WORKDIR /app

# 不生成 .pyc、日志实时输出（不缓冲，方便 docker logs 查看）
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# 先复制依赖文件并安装，充分利用缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# 以非 root 用户运行
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
# 必须监听 0.0.0.0，否则容器内 127.0.0.1 外部（包括端口映射）访问不到
CMD ["uvicorn", "ai_service:app", "--host", "0.0.0.0", "--port", "8000"]
```

```text
# ai-service/.dockerignore
.venv/
__pycache__/
*.pyc
.env
.git/
.pytest_cache/
```

**构建与单独运行**：

```bash
# Java
cd backend
./mvnw clean package -DskipTests          # 可选：本地验证能打包
docker build -t milktea-java:v1 .

# Python
cd ../ai-service
docker build -t milktea-ai:v1 .

# 单独运行测试（任意目录）
docker run -d --name milktea-java -p 8080:8080 \
  -e SPRING_PROFILES_ACTIVE=docker \
  milktea-java:v1

docker run -d --name milktea-ai -p 8000:8000 milktea-ai:v1

docker logs -f milktea-java               # 看启动日志
curl http://localhost:8000/health
```

## 3. Docker Compose：一条命令拉起整个奶茶星球

**`docker-compose.yml`（Compose v2，命令用 `docker compose`；老版本是 `docker-compose`）**：

```yaml
services:
  # ==================== 基础设施 ====================
  mysql:
    image: mysql:8.0
    container_name: milktea-mysql
    environment:
      MYSQL_ROOT_PASSWORD: 123456
      MYSQL_DATABASE: milktea_planet
      TZ: Asia/Shanghai
    command:
      - --character-set-server=utf8mb4
      - --collation-server=utf8mb4_unicode_ci
      - --default-time-zone=+08:00
    ports:
      - "3306:3306"                      # 宿主机 3306 -> 容器 3306（本地用客户端连接调试用；生产可不映射）
    volumes:
      - mysql-data:/var/lib/mysql        # 数据持久化
      - ./sql/init.sql:/docker-entrypoint-initdb.d/init.sql:ro   # 首次初始化自动执行
    healthcheck:
      test: ["CMD-SHELL", "mysqladmin ping -h 127.0.0.1 -uroot -p$$MYSQL_ROOT_PASSWORD --silent"]
      interval: 10s
      timeout: 5s
      retries: 10
      start_period: 30s
    restart: unless-stopped

  redis:
    image: redis:7.0
    container_name: milktea-redis
    command: ["redis-server", "--appendonly", "yes", "--maxmemory", "256mb", "--maxmemory-policy", "allkeys-lfu"]
    ports:
      - "6379:6379"
    volumes:
      - redis-data:/data
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      timeout: 3s
      retries: 5
    restart: unless-stopped

  rabbitmq:
    image: rabbitmq:3-management
    container_name: milktea-rabbitmq
    environment:
      RABBITMQ_DEFAULT_USER: admin
      RABBITMQ_DEFAULT_PASS: admin123
      TZ: Asia/Shanghai
    ports:
      - "5672:5672"                      # 程序连接
      - "15672:15672"                    # 管理后台
    volumes:
      - rabbitmq-data:/var/lib/rabbitmq
    healthcheck:
      test: ["CMD", "rabbitmq-diagnostics", "-q", "ping"]
      interval: 10s
      timeout: 5s
      retries: 10
      start_period: 20s
    restart: unless-stopped

  # ==================== 业务服务 ====================
  python-ai:
    build:
      context: ./ai-service
      dockerfile: Dockerfile
    container_name: milktea-ai
    environment:
      TZ: Asia/Shanghai
      # LLM_API_KEY: ${LLM_API_KEY:-}    # 从宿主机环境变量/.env 注入，不写死在文件里
    ports:
      - "8000:8000"                      # 调试暴露；生产可以不暴露，只让容器网络内部访问
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
      interval: 15s
      timeout: 5s
      retries: 5
      start_period: 15s
    restart: unless-stopped

  java-backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    container_name: milktea-java
    environment:
      TZ: Asia/Shanghai
      SPRING_PROFILES_ACTIVE: docker
      # Spring Boot 环境变量覆盖配置（relaxed binding）
      SPRING_DATASOURCE_URL: "jdbc:mysql://mysql:3306/milktea_planet?sslMode=DISABLED&serverTimezone=Asia/Shanghai&characterEncoding=utf8&allowPublicKeyRetrieval=true"
      SPRING_DATASOURCE_USERNAME: root
      SPRING_DATASOURCE_PASSWORD: "123456"
      SPRING_DATA_REDIS_HOST: redis
      SPRING_DATA_REDIS_PORT: "6379"
      SPRING_RABBITMQ_HOST: rabbitmq
      SPRING_RABBITMQ_PORT: "5672"
      SPRING_RABBITMQ_USERNAME: admin
      SPRING_RABBITMQ_PASSWORD: "admin123"
      AI_SERVICE_BASE_URL: "http://python-ai:8000"
      JWT_SECRET: "${JWT_SECRET:-milktea-planet-docker-demo-secret-key-please-change-2024!}"
    ports:
      - "8080:8080"
    depends_on:
      mysql:
        condition: service_healthy
      redis:
        condition: service_healthy
      rabbitmq:
        condition: service_healthy
      python-ai:
        condition: service_healthy
    restart: unless-stopped

volumes:
  mysql-data:
  redis-data:
  rabbitmq-data:
```

**Compose 核心知识点**：

**① 服务名就是容器网络里的域名（DNS）**：

```text
同一 Compose 默认网络内的容器：
  Java 连 MySQL      -> jdbc:mysql://mysql:3306/...       （不是 localhost！）
  Java 连 Redis      -> redis:6379
  Java 连 RabbitMQ   -> rabbitmq:5672
  Java 连 Python AI  -> http://python-ai:8000
```

- **不要写 `localhost` 或 `127.0.0.1`**：在容器里 `localhost` 指容器自己，不是宿主机也不是别的容器。
- **容器访问宿主机上的服务**（比如你没把 MySQL 放进 Compose，而是宿主机装的）：用 `host.docker.internal`（Docker Desktop for Windows/Mac 内置）；Linux 下在服务里加：

```yaml
    extra_hosts:
      - "host.docker.internal:host-gateway"
```

**② 启动顺序与 `depends_on`**：

- 普通 `depends_on: [mysql]` 只保证**启动顺序**，不保证 MySQL 已经**初始化好可以连接**；
- 配合 `condition: service_healthy` + 目标服务的 `healthcheck`，才能真正等它就绪再启动依赖方；
- 即便这样，应用也应有重试/启动容错（Spring Boot 连不上数据库会启动失败？—— 默认 Hikari 初始化失败可能导致启动失败，健康检查 + `restart: unless-stopped` 可恢复；生产最好配置重试/延迟初始化）；
- `init.sql` 只在 MySQL 数据卷**第一次为空**时执行；改了 SQL 想重新初始化需要 `docker compose down -v`（会删除所有数据卷，慎重）或手动进库执行。

**③ 环境变量覆盖 Spring 配置（Relaxed Binding）**：

| 配置文件属性 | 环境变量（大写、`.`→`_`、`-`→`_`） |
| :--- | :--- |
| `spring.datasource.url` | `SPRING_DATASOURCE_URL` |
| `spring.data.redis.host` | `SPRING_DATA_REDIS_HOST` |
| `spring.rabbitmq.host` | `SPRING_RABBITMQ_HOST` |
| `ai.service.base-url` | `AI_SERVICE_BASE_URL` |
| `server.port` | `SERVER_PORT` |
| `jwt.secret` | `JWT_SECRET` |

- 优先级：命令行参数 > 环境变量（SPRING_APPLICATION_JSON）> `application-{profile}.yml` > `application.yml` > 默认值；
- 这样同一个镜像在开发/测试/生产用不同环境变量启动，**不需要为每个环境重新构建镜像**。
- **敏感信息不要写进 compose 提交到 Git**：用 `.env` 文件（Compose 自动读取，加进 `.gitignore`）或 Docker Secrets/外部密钥管理；上面 YAML 里的密码仅供本地学习。

**④ 其他字段**：

- `ports: "宿主机端口:容器端口"`：`-p` 映射才能从宿主机访问；**不写 `ports` 的服务只能被同一网络内的其他容器访问**（比如生产可以不暴露 MySQL/Python 端口，更安全）；
- `volumes`：命名卷 `mysql-data:/var/lib/mysql`（Docker 管理，推荐持久化）；绑定挂载 `./sql/init.sql:/...:ro`（把宿主机文件/目录挂进容器，`ro` 只读）；
- `restart: unless-stopped`：容器异常退出自动重启（除了手动 stop 的）；`always` 无条件；`no` 不重启；
- `build`：从源码构建镜像（`context` 是构建上下文目录，里面要有 Dockerfile）；也可以直接 `image: registry.example.com/milktea-java:v1` 拉现成镜像（CI/CD 流水线通常 build & push 后再部署）。

**一键启动与日常运维命令**：

```bash
# 构建镜像并在后台启动全部服务
docker compose up -d --build

# 查看服务状态（重点看 STATUS 是否 healthy）
docker compose ps

# 跟踪某个服务日志
docker compose logs -f java-backend
docker compose logs -f python-ai

# 进入容器排查（例如在 java 容器里测试到 mysql 的连通性）
docker compose exec java-backend sh
#   (容器内) wget -qO- http://python-ai:8000/health  (alpine 有 wget)

# 停止并删除容器（保留数据卷）
docker compose down

# 停止并删除容器 + 数据卷（清空数据库！慎用）
docker compose down -v

# 只重启某一个服务（改了代码重新构建）
docker compose up -d --build java-backend

# 查看最终生效的 compose 配置（排查环境变量/YAML 问题）
docker compose config
```

启动完成后访问：

- 后端 API / Postman：`http://localhost:8080`
- **前端页面**：第 26 课会给 Compose 追加 `frontend` 服务（Nginx，`http://localhost`）；开发阶段则运行 `npm run dev` 访问 `http://localhost:5173`
- AI 服务文档：`http://localhost:8000/docs`
- RabbitMQ 管理后台：`http://localhost:15672`（admin / admin123）

## 4. 端到端验证清单

```bash
# 1. 全部服务 healthy 且 java 启动成功
docker compose ps
docker compose logs java-backend | grep "Started MilkTeaPlanetApplication"

# 2. 健康检查
curl http://localhost:8080/actuator/health     # 需在 pom 加 spring-boot-starter-actuator 并暴露 health
curl http://localhost:8000/health

# 3. 注册 -> 登录 -> 下单 -> 推荐 -> 客服问答（完整链路）
curl -X POST http://localhost:8080/api/auth/register -H "Content-Type: application/json" \
  -d '{"phone":"13800000001","name":"小甜","password":"12345678"}'
TOKEN=$(curl -s -X POST http://localhost:8080/api/auth/login -H "Content-Type: application/json" \
  -d '{"phone":"13800000001","password":"123456"}' | python -c "import sys,json;print(json.load(sys.stdin)['data']['token'])")
curl http://localhost:8080/api/drinks
curl -X POST http://localhost:8080/api/orders -H "Content-Type: application/json" -H "Authorization: Bearer $TOKEN" \
  -d '{"drinkId":1,"quantity":2}'
curl -X POST http://localhost:8080/api/ai/recommend -H "Content-Type: application/json" -H "Authorization: Bearer $TOKEN" \
  -d '{"mood":"疲惫","preference":"咖啡"}'
```

## 5. 容器化踩坑排查表

| 现象 / 报错 | 原因 | 解决 |
| :--- | :--- | :--- |
| 容器启动后立刻退出 | 启动命令报错/配置错误/端口冲突/连不上依赖 | `docker compose logs <服务>` 看真实报错（这是第一诊断手段） |
| Java 容器报 `Communications link failure` / 连不上 MySQL | 用了 `localhost` 而不是服务名 `mysql`；或 MySQL 还没初始化完成 | JDBC URL 用 `mysql:3306`；`depends_on.condition: service_healthy` + MySQL healthcheck；等初始化脚本跑完 |
| Python 服务在容器里但宿主机访问不到 | uvicorn 绑定了 `127.0.0.1` 而不是 `0.0.0.0` | `--host 0.0.0.0`（Dockerfile CMD 已写） |
| 容器里 `mvnw: not found` / `\r: not found` | Windows 换行符 CRLF | Dockerfile 里 `sed -i 's/\r$//' mvnw`；仓库加 `.gitattributes`：`mvnw text eol=lf` |
| 修改代码后镜像没变化 | Docker 层缓存 + 没重新 build | `docker compose up -d --build 服务名`；确认 COPY 顺序正确（源码在依赖之后 COPY） |
| 构建很慢/上下文巨大 | 没写 `.dockerignore`，把 target、.git、.venv 全发给了 Docker daemon | 添加 `.dockerignore` |
| `exec format error` / 架构不匹配 | 在 Apple Silicon (arm64) 构建的镜像跑在 x86 服务器（或反之） | `docker build --platform linux/amd64 -t ...` 或使用多架构构建（buildx） |
| 端口被占用 `bind: address already in use` | 宿主机 3306/8080 已被本地 MySQL/旧容器占用 | 停旧容器；改宿主机端口 `"18080:8080"`；`docker ps` 排查 |
| MySQL 初始化 SQL 没执行 / 表不存在 | 数据卷已存在（非首次），`/docker-entrypoint-initdb.d` 不会再跑；或 `init.sql` 挂载路径/权限不对 | 首次初始化会执行；已初始化的话手动 `docker compose exec -T mysql mysql -uroot -p123456 < sql/init.sql` 或 `down -v` 重来（会清数据） |
| 改了配置不生效 | 环境变量名拼错（Relaxed Binding 要求全大写）；profile 未激活 | `docker compose config` 检查；日志确认激活的 profile；`SPRING_PROFILES_ACTIVE` |
| 中文乱码 / 时间差 8 小时 | 容器默认 UTC、数据库 utf8mb4 未配 | `TZ=Asia/Shanghai`、`--default-time-zone=+08:00`、JVM `-Duser.timezone=Asia/Shanghai`；`spring.jackson.time-zone` |
| 容器被 OOM Kill（退出码 137） | 未限制/限制太小，JVM 堆按宿主机内存估算超过容器限额 | 用 `-XX:MaxRAMPercentage=75.0`；Compose `deploy.resources.limits.memory` 或 `mem_limit` |
| `host.docker.internal` 解析失败（Linux） | Linux 原生 Docker 默认不提供该主机名 | 服务加 `extra_hosts: ["host.docker.internal:host-gateway"]` |
| `docker compose` 命令不存在但 `docker-compose` 可以 | 装的是旧版 Compose v1 | 升级 Docker Desktop/Compose plugin；新写法用 `docker compose`（空格） |
| 容器时区/健康检查导致 `depends_on` 永远等待 | 健康检查命令在镜像里不存在（slim 镜像无 curl） | 用镜像里有的工具（python urllib、wget、redis-cli、mysqladmin、rabbitmq-diagnostics）；`docker inspect` 查看 Health Log |
| `down` 后数据没了 | 用了 `docker compose down -v` 或未挂数据卷 | 数据卷必须在顶层 `volumes` 声明并挂载；生产数据库还需定期备份 |

## 6. 本课小结与思考

- 镜像 = 只读分层模板；容器 = 镜像实例 + 可写层；Docker 共享宿主机内核，轻量；Dockerfile 每条指令是一层，注意指令顺序利用缓存。
- Java 多阶段构建（JDK 构建 → JRE 运行）、降低体积；`MaxRAMPercentage`、非 root、时区、`.dockerignore`、`sh -c exec java` 是生产规范。
- Python 镜像：先 `COPY requirements.txt` 再装依赖，再 `COPY .`；`--host 0.0.0.0`；`PYTHONUNBUFFERED=1`。
- Compose：服务名即 DNS；容器互联用服务名，访问宿主机用 `host.docker.internal`（Linux 需 `host-gateway`）；`depends_on + healthcheck` 保证依赖就绪；环境变量覆盖 Spring 配置；数据卷持久化；`down -v` 会删数据卷。
- 排错第一招：`docker compose logs <服务>`；第二招：`docker compose exec` 进容器验证连通性；第三招：`docker compose config` 看解析后的配置。

**课后思考题**：

1. 为什么 Java 镜像用两阶段构建而不是直接在 JDK 镜像里 `COPY target/app.jar`？→ 运行镜像不需要编译器、Maven 和源码/依赖缓存，体积小、攻击面小；构建环境隔离；也不依赖本机提前打包产物，构建可复现。
2. Compose 里 `java-backend` 的 JDBC URL 写成 `localhost:3306` 会怎样？为什么用 `mysql:3306` 就可以？→ 容器里的 localhost 是 Java 容器自己，里面没有 MySQL，连接被拒绝；Compose 为每个服务在默认网络里注册了以服务名为域名的 DNS，`mysql` 解析为 MySQL 容器 IP。
3. `depends_on: [mysql]` 和 `depends_on: mysql: {condition: service_healthy}` 有什么区别？→ 前者只保证启动顺序（先启动 mysql 容器），不等待 MySQL 初始化完成；后者要等 mysql 的 healthcheck 变 healthy 才启动依赖服务，避免应用启动时数据库还没 ready。
4. 修改了 `ai_service.py` 后怎样让改动生效？为什么？→ `docker compose up -d --build python-ai` 重新构建镜像并重建容器；因为容器运行的是镜像里打包进去的文件，直接改宿主机文件不会影响已构建镜像（开发时可挂载源码卷 `./ai-service:/app` 配合 `--reload`）。
5. 为什么 `docker compose down -v` 要慎用？→ `-v` 会删除 Compose 声明的所有命名数据卷（MySQL、Redis 数据），相当于清库；只停服务用 `docker compose down`（不加 -v）。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
