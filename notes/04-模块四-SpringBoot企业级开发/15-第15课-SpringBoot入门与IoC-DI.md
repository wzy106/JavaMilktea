# 第 15 课：Spring Boot 入门与 IoC / DI

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 14 课：Maven 与 MyBatis](../03-模块三-数据库与持久化/14-第14课-Maven与MyBatis.md) · ➡️ 下一课：[第 16 课：三层架构、RESTful API 与事务](16-第16课-三层架构RESTful与事务.md)

> 🎬 **项目进度**：第 14 课我们用 `main` 方法手动读 MyBatis 配置、开 `SqlSession`、拿 Mapper —— 每次操作都要写一堆仪式代码。现在引入 Spring Boot：它会在启动时自动把数据源、SqlSessionFactory、Mapper 代理统统创建好放进容器，我们只管写业务。
>
> 🎯 **本课目标**：理解 Spring 解决了什么问题；会创建 Spring Boot 项目并说清 `@SpringBootApplication` 的组合；理解 IoC 容器与 Bean 生命周期；掌握构造器注入等 DI 方式；能排查"找不到 Bean / 数据源没配 / 端口占用"等常见启动错误。

## 1. 从「手动挡」到「自动挡」：为什么需要 Spring

回忆第 14 课 `App.java` 里干的活：

- 读取 `mybatis-config.xml`、`SqlSessionFactoryBuilder.build` —— 创建**基础设施对象**；
- `openSession()`、`getMapper()`、`commit()`、`close()` —— 管理**对象的生命周期**；
- 如果再加 Web 服务：解析 HTTP 报文、创建 Tomcat、路由 URL、JSON 序列化、数据库连接池、事务……**90% 的代码都在做"胶水工作"，真正的业务代码只有一小段。**

**Spring 家族**：

| 项目 | 作用 |
| :--- | :--- |
| **Spring Framework** | 核心容器（IoC/AOP）、Web MVC、事务管理、JDBC 抽象等基础设施 |
| **Spring Boot** | 在 Spring 之上的"脚手架/自动配置"：快速创建可独立运行的生产级应用 |
| **Spring Cloud** | 微服务治理（注册发现、网关、配置中心、熔断）—— 模块六再聊 |
| **Spring Security** | 认证与授权（第 20 课） |
| **Spring Data** | 统一的数据访问抽象（Redis、JPA、MongoDB 等） |
| **Spring AI** | AI 应用集成（ChatClient、向量库、工具调用）—— 模块六聊 |

**Spring Boot 的三大核心卖点**：

1. **自动配置（Auto-Configuration）**：类路径里有什么依赖，就自动给你配什么。有 `mysql-connector-j` + `mybatis-spring-boot-starter` → 自动配数据源、SqlSessionFactory；有 `spring-boot-starter-web` → 自动配 Spring MVC + 内嵌 Tomcat + Jackson；配 `application.properties` 里的几个属性就能覆盖默认值。
2. **Starter 起步依赖**：一个 pom 坐标打包一整套相关依赖（如 `spring-boot-starter-web` = Spring MVC + Tomcat + Jackson + Validation 基础 + Logback），版本由 Spring Boot 父 POM 统一管理。
3. **内嵌服务器 + 可执行 JAR**：`java -jar app.jar` 直接启动，不需要单独安装 Tomcat、不用打 war 包。**约定优于配置**：目录结构 / 配置文件位置 / 默认端口 8080 等都有约定，零 XML。

> **版本注意（2024 之后的新项目）**：Spring Boot 3.x 要求 **Java 17+**（本项目用 Java 21），底层迁移到了 **Jakarta EE**，所有 `javax.servlet.*`、`javax.validation.*` 变成 **`jakarta.servlet.*`、`jakarta.validation.*`**；网上大量 Spring Boot 2.x 教程里的 `javax` 包名在 3.x 会直接编译报错 —— 这是新手最大的坑之一。Spring Security 6 的配置写法（Lambda DSL）也和 5.x 老教程差别很大（第 20 课会给新写法）。

## 2. 创建项目与标准结构

**方式一**：VSCode 安装 **Extension Pack for Java** + **Spring Boot Extension Pack**，命令面板 `Spring Initializr: Create a Maven Project`；**方式二**：访问 `start.spring.io` 网页生成 ZIP 下载。选择：

- Project: Maven，Language: Java，**Spring Boot: 3.x**（例如 3.3.x/3.4.x）；
- Group: `com.milktea`，Artifact: `milktea-planet`，Packaging: Jar，**Java: 21**；
- Dependencies: Spring Web、Validation、MyBatis Framework、MySQL Driver、Lombok、Spring Data Redis、Spring for RabbitMQ、Spring Security、Spring Boot AOP（或用小步学习：先只选前几个，后续每课再加，体会依赖逐步长出来的感觉）。

**生成的 `pom.xml` 骨架**：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0" ...>
    <modelVersion>4.0.0</modelVersion>

    <parent>
        <groupId>org.springframework.boot</groupId>
        <artifactId>spring-boot-starter-parent</artifactId>
        <version>3.3.5</version>
        <relativePath/>
    </parent>

    <groupId>com.milktea</groupId>
    <artifactId>milktea-planet</artifactId>
    <version>0.4.0</version>
    <name>milktea-planet</name>
    <description>奶茶星球智能点单与 AI 客服系统</description>

    <properties>
        <java.version>21</java.version>
        <mybatis-spring-boot.version>3.0.3</mybatis-spring-boot.version>
    </properties>

    <dependencies>
        <!-- Web：Spring MVC + 内嵌 Tomcat + Jackson -->
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-web</artifactId>
        </dependency>
        <!-- 参数校验：注意 web starter 从 Boot 2.3 起不再包含 validation，要单独加 -->
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-validation</artifactId>
        </dependency>
        <!-- MyBatis -->
        <dependency>
            <groupId>org.mybatis.spring.boot</groupId>
            <artifactId>mybatis-spring-boot-starter</artifactId>
            <version>${mybatis-spring-boot.version}</version>
        </dependency>
        <!-- MySQL 驱动 -->
        <dependency>
            <groupId>com.mysql</groupId>
            <artifactId>mysql-connector-j</artifactId>
            <scope>runtime</scope>
        </dependency>
        <!-- Lombok：编译期生成 getter/setter/构造器等 -->
        <dependency>
            <groupId>org.projectlombok</groupId>
            <artifactId>lombok</artifactId>
            <optional>true</optional>
        </dependency>
        <!-- 测试 -->
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-test</artifactId>
            <scope>test</scope>
        </dependency>
    </dependencies>

    <build>
        <plugins>
            <plugin>
                <groupId>org.springframework.boot</groupId>
                <artifactId>spring-boot-maven-plugin</artifactId>
                <configuration>
                    <excludes>
                        <exclude>
                            <groupId>org.projectlombok</groupId>
                            <artifactId>lombok</artifactId>
                        </exclude>
                    </excludes>
                </configuration>
            </plugin>
        </plugins>
    </build>
</project>
```

**项目结构（最终形态）**：

```text
milktea-planet/
├── pom.xml
├── mvnw / mvnw.cmd
└── src/
    ├── main/
    │   ├── java/com/milktea/planet/
    │   │   ├── MilkTeaPlanetApplication.java        // 启动类（注意放在根包！）
    │   │   ├── controller/                          // 控制层：接客
    │   │   │   ├── DrinkController.java
    │   │   │   ├── OrderController.java
    │   │   │   ├── AuthController.java
    │   │   │   └── AiChatController.java
    │   │   ├── service/                             // 业务接口
    │   │   │   ├── DrinkService.java
    │   │   │   ├── OrderService.java
    │   │   │   └── impl/                            // 业务实现
    │   │   │       ├── DrinkServiceImpl.java
    │   │   │       └── OrderServiceImpl.java
    │   │   ├── mapper/                              // 数据访问层（MyBatis 接口）
    │   │   │   ├── DrinkMapper.java
    │   │   │   ├── MemberMapper.java
    │   │   │   ├── OrderMapper.java
    │   │   │   └── OrderItemMapper.java
    │   │   ├── entity/                              // PO：与表一一对应的实体
    │   │   │   ├── Drink.java
    │   │   │   ├── Member.java
    │   │   │   ├── Order.java
    │   │   │   └── OrderItem.java
    │   │   ├── dto/                                 // 请求/响应传输对象
    │   │   │   ├── CreateOrderRequest.java
    │   │   │   ├── LoginRequest.java
    │   │   │   └── DrinkVO.java
    │   │   ├── common/                              // 通用组件
    │   │   │   ├── Result.java
    │   │   │   ├── ErrorCode.java
    │   │   │   └── GlobalExceptionHandler.java
    │   │   ├── exception/                           // 自定义异常
    │   │   │   ├── BusinessException.java
    │   │   │   └── InsufficientStockException.java
    │   │   ├── config/                              // 配置类
    │   │   │   ├── MybatisConfig.java
    │   │   │   ├── RestTemplateConfig.java
    │   │   │   ├── RedisConfig.java
    │   │   │   ├── RabbitConfig.java
    │   │   │   └── SecurityConfig.java
    │   │   ├── security/                            // 安全相关（第 20 课）
    │   │   │   ├── JwtUtils.java
    │   │   │   └── JwtAuthenticationFilter.java
    │   │   ├── aspect/                              // 切面（第 21 课）
    │   │   │   └── OperationLogAspect.java
    │   │   ├── task/                                // 定时/异步任务（第 22 课）
    │   │   │   └── OrderTimeoutTask.java
    │   │   └── properties/                          // 配置绑定类
    │   │       └── AiServiceProperties.java
    │   └── resources/
    │       ├── application.yml                      // 主配置
    │       ├── application-dev.yml
    │       ├── application-docker.yml
    │       └── mapper/
    │           ├── DrinkMapper.xml
    │           ├── MemberMapper.xml
    │           ├── OrderMapper.xml
    │           └── OrderItemMapper.xml
    └── test/java/com/milktea/planet/...             // 测试
```

**启动类**：

```java
package com.milktea.planet;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableAsync;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication
@MapperScan("com.milktea.planet.mapper")   // 扫描 MyBatis Mapper 接口生成代理 Bean（也可在每个接口上写 @Mapper）
@EnableScheduling                           // 第 22 课：开启定时任务
@EnableAsync                                // 第 22 课：开启 @Async 异步
public class MilkTeaPlanetApplication {
    public static void main(String[] args) {
        SpringApplication.run(MilkTeaPlanetApplication.class, args);
    }
}
```

**`@SpringBootApplication` 是一个"复合注解"**：

```java
@SpringBootConfiguration      // 等同 @Configuration，标记这是一个配置类
@EnableAutoConfiguration      // 开启自动配置（根据 classpath 依赖自动装配 Bean）
@ComponentScan                // 扫描当前类所在包及其子包下的 @Component/@Service/@Controller/@Mapper 等
public @interface SpringBootApplication { ... }
```

> **重要约定**：启动类必须放在**所有业务类的根包**（如 `com.milktea.planet`），因为 `@ComponentScan` 默认只扫启动类所在包及子包。放到 `com.milktea.planet.config` 里会导致 Controller/Service 全部扫描不到，出现 404 或 `NoSuchBeanDefinitionException`。

## 3. 配置文件与启动

`src/main/resources/application.yml`（YAML 用缩进表示层级，比 properties 更清晰；注意冒号后必须有空格、不能用 Tab）：

```yaml
server:
  port: 8080

spring:
  application:
    name: milktea-planet
  datasource:
    url: jdbc:mysql://localhost:3306/milktea_planet?sslMode=DISABLED&serverTimezone=Asia/Shanghai&characterEncoding=utf8&allowPublicKeyRetrieval=true
    username: root
    password: 123456
    driver-class-name: com.mysql.cj.jdbc.Driver
    hikari:
      maximum-pool-size: 10          # 连接池最大连接数
      minimum-idle: 2
      connection-timeout: 3000       # 获取连接超时（毫秒）

mybatis:
  mapper-locations: classpath:mapper/*.xml
  type-aliases-package: com.milktea.planet.entity
  configuration:
    map-underscore-to-camel-case: true
    log-impl: org.apache.ibatis.logging.stdout.StdOutImpl   # 开发打印 SQL，生产关闭

logging:
  level:
    com.milktea.planet.mapper: debug   # 生产环境可开 Sql 日志，但别长期开 debug
```

等价 properties 写法（原笔记里的样式，两者任选其一，别混在一个文件里）：

```properties
server.port=8080
spring.datasource.url=jdbc:mysql://localhost:3306/milktea_planet?sslMode=DISABLED&serverTimezone=Asia/Shanghai&characterEncoding=utf8&allowPublicKeyRetrieval=true
spring.datasource.username=root
spring.datasource.password=123456
spring.datasource.driver-class-name=com.mysql.cj.jdbc.Driver
mybatis.mapper-locations=classpath:mapper/*.xml
mybatis.configuration.map-underscore-to-camel-case=true
```

**多环境配置（Profiles）**：

```yaml
# application.yml
spring:
  profiles:
    active: dev      # 默认激活开发环境

# application-dev.yml   开发：本地 MySQL/Redis
# application-docker.yml 容器：连 mysql / redis 服务名（第 24 课）
```

启动时切换：`java -jar app.jar --spring.profiles.active=docker` 或环境变量 `SPRING_PROFILES_ACTIVE=docker`。**敏感配置（数据库密码、JWT 密钥、AI Key）不要提交到 Git**：用环境变量或 `${DB_PASSWORD:123456}` 占位符。

**启动方式**：

```bash
./mvnw spring-boot:run          # 开发时直接跑（或 IDE 运行 main 方法）
./mvnw clean package -DskipTests
java -jar target/milktea-planet-0.4.0.jar
```

启动成功日志会打印 banner、Tomcat 端口、`Started MilkTeaPlanetApplication in x.xxx seconds`。**第一个接口**：

```java
package com.milktea.planet.controller;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class HelloController {
    @GetMapping("/hello")
    public String hello() {
        return "Hello, 奶茶星球！我终于跑起来了！";
    }
}
```

浏览器访问 `http://localhost:8080/hello`。

## 4. IoC（控制反转）与 DI（依赖注入）：把"造对象"的权力交给容器

**没有 IoC 的写法（传统）**：

```java
public class DrinkController {
    // Controller 自己 new Service，Service 自己 new Mapper…… 一层层强耦合
    private DrinkService drinkService = new DrinkServiceImpl();
    private DrinkMapper drinkMapper = new DrinkMapperImpl();   // 实际上 MyBatis Mapper 没有实现类
}
```

问题：**耦合太死**。换一种 Service 实现要改源码；测试时没法塞入 Mock；对象生命周期和依赖关系全靠手工维护。

**IoC（Inversion of Control，控制反转）**：

- 传统：你的代码主动 `new` 依赖；
- 反转后：**由 Spring 容器（ApplicationContext）负责创建、装配、管理所有对象（称为 Bean）**，你的类只需要声明"我需要什么"，容器把造好的对象注入给你。
- 类比：以前你自己买菜做饭（new 依赖）；现在你是餐厅的厨师（Service），厨房供应链（IoC 容器）把处理好的食材（Bean）送到你手上。

**DI（Dependency Injection，依赖注入）** 是 IoC 的实现方式：容器在创建 Bean 时，把它依赖的其他 Bean 注入进来。

**把对象变成受管 Bean 的注解**：

| 注解 | 语义 | 标注在 |
| :--- | :--- | :--- |
| `@Component` | 通用组件 | 任意类 |
| `@Controller` | Web 控制层（返回视图名，前后端不分离） | 控制器类 |
| **`@RestController`** | `@Controller + @ResponseBody`，返回值直接转 JSON | REST API 控制器 |
| `@Service` | 业务层（语义注解，本质也是 @Component） | Service 实现类 |
| `@Repository` | 持久层（额外把异常翻译为 Spring DataAccessException） | DAO/仓储类 |
| `@Configuration` + `@Bean` | 配置类；`@Bean` 方法返回的对象注册为 Bean（适合第三方类的实例化） | 配置类方法 |
| `@Mapper` / `@MapperScan` | MyBatis 接口代理 Bean | Mapper 接口 |

**依赖注入的三种方式**：

```java
@Service
public class DrinkServiceImpl implements DrinkService {

    // ✅ 方式一：构造器注入（官方推荐）
    private final DrinkMapper drinkMapper;
    private final ResetableCache cache;

    public DrinkServiceImpl(DrinkMapper drinkMapper, ResetableCache cache) {
        this.drinkMapper = drinkMapper;
        this.cache = cache;
    }

    // ⚠️ 方式二：Setter 注入（适合可选依赖）
    private AuditLogger auditLogger;
    @Autowired
    public void setAuditLogger(AuditLogger auditLogger) { this.auditLogger = auditLogger; }

    // ❌ 方式三：字段注入（不推荐）
    // @Autowired
    // private SomeService someService;
}
```

**为什么推荐构造器注入？**

1. **字段可以是 `final`**，对象创建后依赖不可变，线程安全、不会 NPE；
2. **依赖关系一目了然**：构造器参数多说明类职责太重（代码坏味道，帮助重构）；字段注入把依赖藏在类内部，看代码看不出它依赖谁；
3. **易于单元测试**：直接 `new DrinkServiceImpl(mockMapper, mockCache)`，不需要启动 Spring 容器、不需要反射工具；
4. **启动时快速失败**：缺少依赖在容器启动时报错，而不是运行到某个请求才 NPE；
5. **能发现循环依赖**：A 构造依赖 B，B 构造依赖 A → 直接启动报错（Spring Boot 2.6+ 默认禁止循环引用，需要你重构设计），字段注入会悄悄帮你解决（掩盖设计问题）。
6. 只有一个构造器时 `@Autowired` 可以省略；有多个构造器时需要在要用的那个上加 `@Autowired`。

**`@Autowired` 的匹配规则**：

- 默认 **按类型（byType）** 找；找到多个同类型 Bean 时：
  - 先看字段/参数名是否与某个 Bean 名称一致（byName 兜底）；
  - 或用 `@Qualifier("beanName")` 明确指定；
  - 或在某个候选 Bean 上加 `@Primary` 设为首选；
  - 否则报 `NoUniqueBeanDefinitionException`（期望 1 个，找到 2 个）。
- 找不到任何 Bean：`NoSuchBeanDefinitionException`。
- `@Resource` 是 JDK 的注解，默认按名字注入，找不到再按类型；Spring 也支持。
- 注入集合：`List<DiscountPolicy>` 会注入所有实现类；`Map<String, DiscountPolicy>` 的 key 是 Bean 名。

**`@Bean` 配置第三方类**（类是我们不能改的，没法加 `@Component`）：

```java
@Configuration
public class AppConfig {

    @Bean
    public RestTemplate restTemplate(RestTemplateBuilder builder) {
        return builder
                .connectTimeout(Duration.ofSeconds(2))
                .readTimeout(Duration.ofSeconds(10))
                .build();
    }
}
```

- `@Bean` 方法的方法名默认就是 Bean 名字；方法参数由容器自动注入。

## 5. Bean 的生命周期与作用域

**作用域（Scope）**：

| 作用域 | 说明 | 使用注意 |
| :--- | :--- | :--- |
| **`singleton`（默认）** | 整个容器里只有一个实例 | **绝大多数 Bean 都是单例** —— 所以 **Bean 里不要放可变状态**（如 member 字段），否则多线程共享会互相打架！ |
| `prototype` | 每次获取都创建新对象 | 每次注入新实例；容器不负责销毁 |
| `request` | 每个 HTTP 请求一个实例 | 仅 Web 环境 |
| `session` | 每个用户会话一个实例 | 仅 Web 环境 |

- 单例 Bean 并不是容器启动时全部创建：默认**饿汉式**（启动时实例化），可用 `@Lazy` 延迟到第一次使用时创建。
- **单例 Bean 注入原型 Bean 的坑**：注入只发生一次，每次拿到的还是同一个原型实例；需要每次新的要用 `ObjectProvider<T>` / `@Lookup`。

**生命周期回调（简版顺序）**：

```text
容器启动
  ├─ 扫描组件 -> 解析 BeanDefinition（bean 的元数据）
  ├─ 实例化（调用构造器）         ← 构造器注入发生在这里
  ├─ 属性填充（setter/字段注入）
  ├─ 初始化前：BeanPostProcessor.postProcessBeforeInitialization
  ├─ 初始化：@PostConstruct -> InitializingBean.afterPropertiesSet -> 自定义 init-method
  ├─ 初始化后：BeanPostProcessor.postProcessAfterInitialization  ← AOP 代理对象通常在这一步生成
  ▼
运行期使用（getBean / 注入到别处）
  ▼
容器关闭
  └─ 销毁：@PreDestroy -> DisposableBean.destroy（仅 singleton 生效）
```

```java
@Component
public class StartupWarmer {
    @PostConstruct
    public void init() {
        System.out.println("Bean 初始化完成，可以在这里预热本地缓存/校验配置");
    }

    @PreDestroy
    public void destroy() {
        System.out.println("应用关闭前执行，释放线程池等资源");
    }
}
```

- 注意 `@PostConstruct` 导入的是 `jakarta.annotation.PostConstruct`（Boot 3）。

## 6. 项目代码实战：用 IoC/DI 组织三层（先看个雏形）

```java
// 1. 持久层：MyBatis 接口，交给 @MapperScan 生成代理 Bean
package com.milktea.planet.mapper;

import com.milktea.planet.entity.Drink;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import java.util.List;

@Mapper
public interface DrinkMapper {
    List<Drink> selectOnSale();
    Drink selectById(@Param("id") Long id);
    int deductStock(@Param("drinkId") Long drinkId, @Param("quantity") int quantity);
}
```

```java
// 2. 业务接口
package com.milktea.planet.service;

import com.milktea.planet.entity.Drink;
import java.util.List;

public interface DrinkService {
    List<Drink> listOnSaleDrinks();
    Drink getById(Long id);
    void deductStock(Long drinkId, int quantity);
}
```

```java
// 3. 业务实现：@Service 注册为 Bean，构造器注入 Mapper
package com.milktea.planet.service.impl;

import com.milktea.planet.entity.Drink;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.mapper.DrinkMapper;
import com.milktea.planet.service.DrinkService;
import org.springframework.stereotype.Service;

import java.util.List;

@Service
public class DrinkServiceImpl implements DrinkService {

    private final DrinkMapper drinkMapper;

    public DrinkServiceImpl(DrinkMapper drinkMapper) {   // 容器会自动传入 DrinkMapper 代理 Bean
        this.drinkMapper = drinkMapper;
    }

    @Override
    public List<Drink> listOnSaleDrinks() {
        return drinkMapper.selectOnSale();
    }

    @Override
    public Drink getById(Long id) {
        Drink drink = drinkMapper.selectById(id);
        if (drink == null) {
            throw new BusinessException(404, "饮品不存在：" + id);
        }
        return drink;
    }

    @Override
    public void deductStock(Long drinkId, int quantity) {
        if (quantity <= 0) throw new BusinessException(400, "数量必须大于 0");
        int affected = drinkMapper.deductStock(drinkId, quantity);
        if (affected == 0) throw new BusinessException(409, "库存不足或饮品已下架");
    }
}
```

```java
// 4. 控制层：@RestController 注册为 Bean，构造器注入 Service 接口
package com.milktea.planet.controller;

import com.milktea.planet.entity.Drink;
import com.milktea.planet.service.DrinkService;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/drinks")
public class DrinkController {

    private final DrinkService drinkService;

    public DrinkController(DrinkService drinkService) {
        this.drinkService = drinkService;
    }

    @GetMapping
    public List<Drink> list() {
        return drinkService.listOnSaleDrinks();
    }

    @GetMapping("/{id}")
    public Drink detail(@PathVariable Long id) {
        return drinkService.getById(id);
    }
}
```

> 注意：此时还没有统一返回格式/异常处理/校验，请求 `GET /api/drinks/999` 会返回 Spring 默认的 500/错误 JSON；下一课和第 17 课我们会把它包装成企业级的样子。**现在最重要的是看懂"容器创建 Bean → 按类型注入"的链条**：`DrinkController` 依赖 `DrinkService` 接口 → 容器找到唯一实现 `DrinkServiceImpl`（`@Service`）→ 创建它时依赖 `DrinkMapper` → 容器再找到 MyBatis 生成的代理 Bean → 全部装配完成。

## 7. 启动 / 环境踩坑排查

| 现象 / 报错 | 原因 | 解决 |
| :--- | :--- | :--- |
| `Failed to configure a DataSource: 'url' attribute is not specified` | 引入了 JDBC/MyBatis starter 但没配数据源 | 在 `application.yml` 补 `spring.datasource.url/username/password`；或先去掉数据库依赖 |
| `NoSuchBeanDefinitionException: No qualifying bean of type ...` | 实现类没加 `@Service/@Component`；包不在启动类扫描范围；接口和实现没对上 | 检查注解、确认在根包下、检查 `@MapperScan` 路径 |
| `NoUniqueBeanDefinitionException` | 同一接口有多个实现，容器不知道注入哪个 | `@Primary` / `@Qualifier("beanName")` / 构造器参数名匹配 |
| `Circular dependency` / `BeanCurrentlyInCreationException` | 构造器循环依赖 A↔B | 重构拆分职责，或抽公共依赖；别用字段注入掩盖 |
| 404 访问不到接口 | Controller 不在启动类子包；路径拼错；请求方法不对；返回了 Whitelabel 页面 | 把启动类放根包；核对 `@RequestMapping`+方法注解；开 debug 日志看映射 |
| 端口被占用 `Port 8080 was already in use` | 已有进程占用 | 改 `server.port` 或杀掉占用进程（Windows 用 `netstat -ano` 找 PID / macOS·Linux 用 `lsof -i:8080`） |
| `javax.servlet` 找不到 / `jakarta.validation` 包不存在 | Spring Boot 3 迁移到了 Jakarta；或没加 validation starter | 统一改成 `jakarta.*`；加 `spring-boot-starter-validation` |
| 改动代码后启动还是老行为 | 旧进程没停 / 没重新编译 / 运行了错误目录 | 停掉旧进程重跑；`./mvnw clean compile` |
| 框架/IDE 报 OOM（VSCode Java 语言服务器） | JVM 内存太小 | VSCode `settings.json` 设置 `"java.jdt.ls.vmargs": "-Xms1G -Xmx2G"`，重启语言服务器/清理工作区 |
| 依赖下载超慢 / 找不到 | Maven 中央仓库网络慢 | 配国内镜像 `settings.xml`；确认 `pom.xml` 坐标写对 |
| `Lombok` 的 getter 报红找不到符号 | IDE 未启用注解处理，或版本与 JDK 不兼容 | 安装 Lombok 插件（VSCode 新版本 Extension Pack 已含）/ 开启 annotation processing；升级 Lombok >= 1.18.30 |

## 8. 本课小结与思考

- Spring Boot = Spring 的自动配置 + Starter + 内嵌容器 + 约定优于配置；`@SpringBootApplication` = `@SpringBootConfiguration` + `@EnableAutoConfiguration` + `@ComponentScan`；Boot 3 用 Java 17+ 和 Jakarta 包名。
- IoC：对象创建与依赖关系交给容器；DI：容器把依赖注入进来。
- 注解分工：`@RestController` / `@Service` / `@Repository` / `@Component` / `@Mapper` / `@Configuration + @Bean`。
- **构造器注入**是首选（final、显式、易测、启动即校验）；按类型注入冲突用 `@Primary` / `@Qualifier`；默认单例 Bean 不要放可变状态。

**课后思考题**：

1. 如果 `DrinkService` 有两个实现类都加了 `@Service`，`DrinkController` 构造器参数是 `DrinkService`，会发生什么？怎么解决？→ 启动报 `NoUniqueBeanDefinitionException`；在其中一个实现上加 `@Primary`，或注入处 `@Qualifier("beanName")`，或拆成两个更细的接口。
2. 为什么把 `@RestController` 类里的字段 `private int count;` 做成 `count++` 会有并发问题？→ Controller 是单例 Bean，所有请求线程共享同一个实例，字段是共享可变状态；Web 层应无状态，状态放方法局部变量或数据库/Redis。
3. `@Component`、`@Service`、`@Repository` 功能上几乎一样，为什么还区分？→ 语义化分层便于阅读与工具处理；`@Repository` 额外开启异常翻译；Spring AOP 可按注解类型切点（如只拦截 `@Service`）。
4. 启动日志显示 Tomcat started on port 8080 但没有 Started 日志、随后报错退出？→ 大概率是某个 Bean 初始化失败（数据库连不上/配置错误/循环依赖），看日志最下面的 `Caused by`。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
