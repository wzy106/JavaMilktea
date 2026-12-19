# ---------- 阶段 1：Maven + JDK 编译打包 ----------
FROM eclipse-temurin:21-jdk-alpine AS build
WORKDIR /build

COPY .mvn/ .mvn/
COPY mvnw pom.xml ./
# BuildKit 缓存 ~/.m2：重复构建/失败重试不再重新下载依赖；docker-settings.xml 使用国内 Maven 镜像
RUN --mount=type=cache,target=/root/.m2 chmod +x mvnw && sed -i 's/\r$//' mvnw \
    && ./mvnw -s .mvn/docker-settings.xml -B dependency:go-offline

COPY src ./src
RUN --mount=type=cache,target=/root/.m2 ./mvnw -s .mvn/docker-settings.xml clean package -DskipTests -B

# ---------- 阶段 2：JRE 运行 ----------
FROM eclipse-temurin:21-jre-alpine
WORKDIR /app

RUN addgroup -S app && adduser -S app -G app

ENV TZ=Asia/Shanghai \
    JAVA_OPTS="-XX:MaxRAMPercentage=75.0 -Duser.timezone=Asia/Shanghai"

COPY --from=build /build/target/milktea-planet-backend-*.jar /app/app.jar
RUN chown app:app /app/app.jar
USER app

EXPOSE 8080
ENTRYPOINT ["sh", "-c", "exec java $JAVA_OPTS -jar /app/app.jar"]
