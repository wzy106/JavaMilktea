# 第 14 课：Maven 与 MyBatis

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 13 课：MySQL 基础与 JDBC](13-第13课-MySQL基础与JDBC.md) · ➡️ 下一课：[第 15 课：Spring Boot 入门与 IoC / DI](../04-模块四-SpringBoot企业级开发/15-第15课-SpringBoot入门与IoC-DI.md)

> 🎬 **项目进度**：JDBC 跑通了，但每张表都要手写一遍 Connection / PreparedStatement / ResultSet 映射，改个字段名要改好几个地方。于是奶茶星球引入 Maven 管理依赖，用 MyBatis 让"写 SQL + 声明接口"就能自动完成对象映射和参数绑定。
>
> 🎯 **本课目标**：理解 Maven 坐标、依赖范围、生命周期与标准目录；能使用 Maven Wrapper；掌握 MyBatis 配置、Mapper 接口 + XML、`#{}` 与 `${}`、动态 SQL、`@Param`、自增主键回填、`resultMap`；理解 MyBatis 动态代理的工作机制。

## 1. Maven：Java 世界的"项目管家"

**Maven 解决三个痛点**：

1. **依赖管理**：自动下载 JAR 及其传递依赖，版本冲突有规则可循（不再手动去网上搜 JAR 扔 `lib`）；
2. **标准项目结构**：所有 Maven 项目长一个样，新人接手零学习成本；
3. **标准构建生命周期**：编译、测试、打包、安装、部署一条命令完成。

**标准目录结构**：

```text
mybatis-demo/
├── pom.xml                              # 项目配置：坐标、依赖、插件（核心文件）
├── mvnw / mvnw.cmd                      # Maven Wrapper：项目锁定 Maven 版本，无需单独安装
├── .mvn/wrapper/maven-wrapper.properties
└── src/
    ├── main/
    │   ├── java/com/milktea/planet/     # 源码
    │   └── resources/                    # 配置、SQL 映射 XML、静态资源
    │       ├── mybatis-config.xml
    │       └── mapper/DrinkMapper.xml
    └── test/
        └── java/com/milktea/planet/     # 测试代码（JUnit）
```

**Maven 坐标（GAV）**：唯一确定一个依赖/项目：

```xml
<groupId>com.milktea</groupId>           <!-- 组织/公司反向域名 -->
<artifactId>milktea-planet</artifactId>  <!-- 项目名 -->
<version>0.3.0-SNAPSHOT</version>        <!-- 版本；SNAPSHOT 表示开发中的快照版 -->
```

**`pom.xml` 完整示例（MyBatis 版）**：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>

    <groupId>com.milktea</groupId>
    <artifactId>milktea-planet</artifactId>
    <version>0.3.0-SNAPSHOT</version>
    <packaging>jar</packaging>

    <properties>
        <maven.compiler.release>21</maven.compiler.release>  <!-- 编译目标版本；推荐用 release 而不是 source/target -->
        <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
        <mybatis.version>3.5.16</mybatis.version>
    </properties>

    <dependencies>
        <!-- MyBatis 核心 -->
        <dependency>
            <groupId>org.mybatis</groupId>
            <artifactId>mybatis</artifactId>
            <version>${mybatis.version}</version>
        </dependency>

        <!-- MySQL 驱动（8.x 坐标是 com.mysql:mysql-connector-j） -->
        <dependency>
            <groupId>com.mysql</groupId>
            <artifactId>mysql-connector-j</artifactId>
            <version>8.4.0</version>
            <scope>runtime</scope>         <!-- 编译时不需要直接引用驱动类，运行期才用 -->
        </dependency>

        <!-- 日志实现：MyBatis 记录 SQL 执行过程需要日志门面绑定 -->
        <dependency>
            <groupId>org.slf4j</groupId>
            <artifactId>slf4j-simple</artifactId>
            <version>2.0.13</version>
        </dependency>

        <!-- 测试 -->
        <dependency>
            <groupId>org.junit.jupiter</groupId>
            <artifactId>junit-jupiter</artifactId>
            <version>5.10.2</version>
            <scope>test</scope>
        </dependency>
    </dependencies>

    <build>
        <plugins>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-compiler-plugin</artifactId>
                <version>3.13.0</version>
            </plugin>
        </plugins>
    </build>
</project>
```

**依赖范围（`<scope>`）**：

| scope | 编译时 | 测试时 | 运行时 | 打包进最终产物 | 典型依赖 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `compile`（默认） | ✅ | ✅ | ✅ | ✅ | Spring、MyBatis、工具库 |
| `test` | ❌ | ✅ | ❌ | ❌ | JUnit、Mockito |
| `runtime` | ❌ | ✅ | ✅ | ✅ | JDBC 驱动、日志实现 |
| `provided` | ✅ | ✅ | ❌（由运行环境提供） | ❌ | Servlet API（Tomcat 自带）、Lombok |
| `system` | ✅ | ✅ | ✅ | ❌ | 本地路径 JAR（不推荐） |

**依赖传递与冲突**：A 依赖 B，B 依赖 C，你的项目不用声明就能用 C（传递依赖）。当多个路径引入同一依赖的不同版本，Maven 按**最短路径优先**，路径一样长则**先声明优先**；也可用 `<exclusions>` 排除传递依赖。排查命令：

```bash
./mvnw dependency:tree          # 查看完整依赖树，找版本冲突
./mvnw dependency:tree -Dincludes=com.mysql
```

**Maven 生命周期与常用命令**：

```text
clean（清理 target）
validate -> compile（编译）-> test（跑单元测试）-> package（打 jar/war）
        -> verify（集成测试）-> install（安装到本地仓库 ~/.m2/repository）
        -> deploy（发布到远程仓库/私服）
```

| 命令 | 作用 |
| :--- | :--- |
| `./mvnw clean` | 删除 `target/` |
| `./mvnw compile` | 编译 `src/main/java` 到 `target/classes` |
| `./mvnw test` | 编译并运行测试 |
| `./mvnw package` | 打 JAR 到 `target/` |
| `./mvnw package -DskipTests` | 跳过测试（本地赶时间，**CI 上不要跳**） |
| `./mvnw spring-boot:run` | Spring Boot 项目直接启动（第 15 课） |
| `./mvnw install` | package + 放到本地 `.m2` 仓库供其他模块依赖 |
| `./mvnw dependency:tree` | 依赖树 |

- Windows 用 `mvnw.cmd`（Git Bash 里 `./mvnw` 也能跑）；VSCode 的 Extension Pack for Java 内置 Maven 支持，也可以直接点 lifeCycle 里的按钮。
- **`mvnw`（Maven Wrapper）**：项目自带 Maven 版本描述和启动脚本，首次执行会下载指定版本 Maven，保证团队每个人用同一个 Maven 版本；和 Spring Boot 项目一起生成，**推荐用 `mvnw` 而不是全局 `mvn`**。
- 配置镜像加速（国内）：在 `~/.m2/settings.xml` 的 `<mirrors>` 里配置阿里云等镜像。
- **`maven.compiler.release` 与 `source/target`**：老笔记里习惯写 `<maven.compiler.source>21</maven.compiler.source>` 和 `target`（编译插件版本建议 3.11.0+ 以支持 JDK 21）；推荐直接用 `release`，它会同时校验"没有误用高于目标版本的 JDK API"。
- **`UnsupportedClassVersionError`**：编译用的 JDK 版本比运行时的 JVM 版本高（如用 JDK 21 编译、用 JDK 17 运行）—— 编译和运行用同一个 JDK。

## 2. MyBatis 是什么？为什么用？

| 框架 | 定位 | SQL 控制 | 上手成本 | 国内使用 |
| :--- | :--- | :--- | :--- | :--- |
| **JDBC 手写** | 原生 | 全手写，样板代码海量 | 高重复劳动 | 学习/小工具 |
| **MyBatis** | **半自动 ORM**（SQL 映射框架） | **SQL 完全由你写**，映射自动 | 低 | **极高**（电商/互联网主流） |
| JPA / Hibernate | 全自动 ORM | 自动生成 SQL，可优化空间少 | 较高（应付复杂查询累） | 外企/部分银行 |
| MyBatis-Plus | MyBatis 增强 | 单表 CRUD 免写 SQL，Wrapper 条件构造 | 很低 | 极高 |

**MyBatis 的核心思想**：把"**SQL 与 Java 代码解耦**"—— SQL 写在 XML（或注解）里，Java 只定义接口；MyBatis 通过**动态代理**为接口生成实现，运行时执行对应 SQL 并自动把 `ResultSet` 映射成对象、把参数绑定到占位符。

```text
   DrinkMapper.java (接口，只有方法签名)
          │  MyBatis 动态代理生成实现
          ▼
   DrinkMapper.xml (SQL 语句 + 映射规则)
          │  namespace = 接口全限定名；statement id = 方法名
          ▼
   SqlSession -> Executor -> JDBC PreparedStatement -> MySQL
          ▲
          │  ResultSet 自动映射为 Drink 对象（按列名/resultMap）
   List<Drink>
```

## 3. MyBatis 配置与实战

**（1）核心配置文件 `src/main/resources/mybatis-config.xml`**：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE configuration
        PUBLIC "-//mybatis.org//DTD Config 3.0//EN"
        "https://mybatis.org/dtd/mybatis-3-config.dtd">
<configuration>
    <settings>
        <!-- 数据库下划线列名自动映射到 Java 驼峰属性：price_cents -> priceCents -->
        <setting name="mapUnderscoreToCamelCase" value="true"/>
        <!-- 在标准输出打印 SQL 及参数，开发排查用（生产改用 Logback 日志级别配置） -->
        <setting name="logImpl" value="STDOUT_LOGGING"/>
    </settings>

    <typeAliases>
        <!-- 给实体类起短别名：XML 里可以写 resultType="Drink" 而不是全限定名 -->
        <package name="com.milktea.planet.entity"/>
    </typeAliases>

    <environments default="development">
        <environment id="development">
            <transactionManager type="JDBC"/>          <!-- 使用 JDBC 的 Connection 提交/回滚 -->
            <dataSource type="POOLED">                  <!-- MyBatis 内置连接池（学习用；生产用 Spring + HikariCP） -->
                <property name="driver" value="com.mysql.cj.jdbc.Driver"/>
                <property name="url" value="jdbc:mysql://localhost:3306/milktea_planet?sslMode=DISABLED&amp;serverTimezone=Asia/Shanghai&amp;characterEncoding=utf8&amp;allowPublicKeyRetrieval=true"/>
                <property name="username" value="root"/>
                <property name="password" value="123456"/>
            </dataSource>
        </environment>
    </environments>

    <mappers>
        <!-- 方式一（本示例采用）：XML 放 resources/mapper/，逐个注册；XML 的 namespace 绑定接口全限定名 -->
        <mapper resource="mapper/DrinkMapper.xml"/>

        <!-- 方式二：接口与 XML 同包同名时（XML 放 resources/com/milktea/planet/mapper/DrinkMapper.xml）
             可以按接口包一次性扫描：
        <package name="com.milktea.planet.mapper"/>
        -->
    </mappers>
</configuration>
```

> **`&` 必须转义为 `&amp;`**！XML 里 `&` 是实体引用开头（如 `&lt;`），URL 参数里的 `&` 不转义会直接报 XML 解析错误。这也是老笔记里专门记的坑 —— 换成 Spring Boot 后的 `application.properties` 就没有这个问题了。

> **mapper 注册两种套路**：
> - **XML + 接口同包同名**：接口 `com.milktea.planet.mapper.DrinkMapper`，XML 放 `resources/com/milktea/planet/mapper/DrinkMapper.xml`（Maven 会把 resources 复制到 classpath 根），用 `<package name="..."/>` 自动配对；
> - 或者 XML 独立放 `resources/mapper/`，在 config 里 `<mapper resource="mapper/DrinkMapper.xml"/>`，XML 的 `namespace` 写接口全限定名。—— **namespace 对不上 / XML 没注册 = 找不到语句**，这是最常见的报错来源。

**（2）实体类 `Drink`（对应 drinks 表）**：

```java
package com.milktea.planet.entity;

public class Drink {
    private Long id;            // BigInteger/包装类：允许为 null（新建时还没主键）
    private String name;
    private String category;
    private Long priceCents;    // 与数据库 price_cents 对应（字段映射由 mapUnderscoreToCamelCase 完成）
    private Integer stock;
    private Integer onSale;

    public Drink() {}           // MyBatis 反射实例化需要无参构造

    public Drink(String name, String category, Long priceCents, Integer stock) {
        this.name = name;
        this.category = category;
        this.priceCents = priceCents;
        this.stock = stock;
    }
    // getter / setter / toString ...（真实项目可用 Lombok @Data 省去，后面 Spring Boot 会用到）
}
```

**（3）Mapper 接口 `DrinkMapper.java`**：

```java
package com.milktea.planet.mapper;

import com.milktea.planet.entity.Drink;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.List;

@Mapper   // 纯 MyBatis 项目里这个注解不起作用（Spring Boot 才扫描它），加上无害；也可省略
public interface DrinkMapper {

    Drink selectById(@Param("id") Long id);

    List<Drink> selectByCondition(@Param("keyword") String keyword,
                                  @Param("category") String category,
                                  @Param("minPriceCents") Long minPriceCents);

    int insert(Drink drink);                          // 自增主键会回填到 drink.id

    int deductStock(@Param("drinkId") Long drinkId, @Param("quantity") int quantity);
}
```

**（4）XML 映射文件 `src/main/resources/mapper/DrinkMapper.xml`**：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE mapper
        PUBLIC "-//mybatis.org//DTD Mapper 3.0//EN"
        "https://mybatis.org/dtd/mybatis-3-mapper.dtd">
<mapper namespace="com.milktea.planet.mapper.DrinkMapper">

    <!-- 1. 基础查询：resultType 自动映射列 -> 属性（开启下划线转驼峰后自动匹配） -->
    <select id="selectById" resultType="Drink">
        SELECT id, name, category, price_cents, stock, on_sale
        FROM drinks
        WHERE id = #{id}
    </select>

    <!-- 2. 动态 SQL：多条件组合查询，<where> 自动处理第一个 AND -->
    <select id="selectByCondition" resultType="Drink">
        SELECT id, name, category, price_cents, stock, on_sale
        FROM drinks
        <where>
            on_sale = 1
            <if test="keyword != null and keyword != ''">
                AND name LIKE CONCAT('%', #{keyword}, '%')
            </if>
            <if test="category != null and category != ''">
                AND category = #{category}
            </if>
            <if test="minPriceCents != null">
                AND price_cents &gt;= #{minPriceCents}     <!-- XML 里 >= 要转义或包 CDATA -->
            </if>
        </where>
        ORDER BY id
    </select>

    <!-- 3. 插入并回填自增主键 -->
    <insert id="insert" parameterType="Drink" useGeneratedKeys="true" keyProperty="id">
        INSERT INTO drinks (name, category, price_cents, stock)
        VALUES (#{name}, #{category}, #{priceCents}, #{stock})
    </insert>

    <!-- 4. 更新：条件更新防超卖，返回影响行数 -->
    <update id="deductStock">
        UPDATE drinks
        SET stock = stock - #{quantity}
        WHERE id = #{drinkId} AND stock &gt;= #{quantity} AND on_sale = 1
    </update>

</mapper>
```

**（5）App 主程序：不用写 Mapper 实现类！**

```java
package com.milktea.planet;

import com.milktea.planet.entity.Drink;
import com.milktea.planet.mapper.DrinkMapper;
import org.apache.ibatis.io.Resources;
import org.apache.ibatis.session.SqlSession;
import org.apache.ibatis.session.SqlSessionFactory;
import org.apache.ibatis.session.SqlSessionFactoryBuilder;

import java.io.InputStream;
import java.util.List;

public class App {
    public static void main(String[] args) throws Exception {
        // 1. 读取配置并构建 SqlSessionFactory（全局唯一，线程安全，应用生命周期内复用）
        String resource = "mybatis-config.xml";
        try (InputStream is = Resources.getResourceAsStream(resource)) {
            SqlSessionFactory factory = new SqlSessionFactoryBuilder().build(is);

            // 2. 每次操作打开一个 SqlSession（非线程安全，用完就关；Spring 中由框架管理）
            try (SqlSession session = factory.openSession()) {   // 默认 autoCommit=false，写操作要 commit
                // 3. 获取 Mapper 代理对象
                DrinkMapper mapper = session.getMapper(DrinkMapper.class);

                // 查
                Drink one = mapper.selectById(1L);
                System.out.println("查询结果：" + one);

                // 条件查
                List<Drink> drinks = mapper.selectByCondition("奶茶", null, 1000L);
                drinks.forEach(System.out::println);

                // 增
                Drink coffee = new Drink("燕麦拿铁", "COFFEE", 2100L, 50);
                int inserted = mapper.insert(coffee);
                System.out.println("插入行数=" + inserted + "，回填主键 id=" + coffee.getId());

                // 改：扣库存 2
                int updated = mapper.deductStock(1L, 2);
                System.out.println("扣库存影响行数=" + updated + (updated == 0 ? "（库存不足！）" : ""));

                session.commit();       // 提交事务！忘了 commit 数据不会落库
            }
        }
    }
}
```

**运行输出（示意）**：

```text
==>  Preparing: SELECT id, name, category, price_cents, stock, on_sale FROM drinks WHERE id = ?
==> Parameters: 1(Long)
<==      Total: 1
查询结果：Drink{id=1, name='波霸奶茶', category='MILK_TEA', priceCents=1550, stock=100, onSale=1}
...
==>  Preparing: INSERT INTO drinks (name, category, price_cents, stock) VALUES (?, ?, ?, ?)
==> Parameters: 燕麦拿铁(String), COFFEE(String), 2100(Long), 50(Integer)
<==    Updates: 1
插入行数=1，回填主键 id=4
扣库存影响行数=1
```

## 4. `#{}` vs `${}`、`@Param`、`resultMap` 与动态 SQL

**`#{}` 与 `${}` 的本质区别（面试必考）**：

| 写法 | 机制 | 安全性 | 用途 |
| :--- | :--- | :--- | :--- |
| **`#{param}`** | 生成 JDBC 的 `?` 占位符，**预编译绑定** | 安全，自动防 SQL 注入（字符串会加引号/转义） | **99% 的参数都用它** |
| `${param}` | **字符串直接替换**拼进 SQL | **有 SQL 注入风险** | 只能用于表名、列名、排序关键字等不能用 `?` 的位置，且必须白名单校验 |

```xml
<!-- 危险：如果 orderBy 来自用户输入，可以直接注入 -->
ORDER BY ${orderBy}
<!-- 正确姿势：Java 层白名单校验 orderBy ∈ {"price_cents","stock","name"} 后才传给 ${} -->
```

**为什么需要 `@Param`**：MyBatis 有多个参数时，默认按 `arg0/arg1` 或 `param1/param2` 命名，可读性差且依赖编译参数名；加上 `@Param("keyword")` 后在 XML 里明确用 `#{keyword}`、`#{category}`。**单个参数且类型简单时可以不加**；多个参数强烈建议加，否则报错 `Parameter 'keyword' not found. Available parameters are [arg0, arg1, param1, param2]`。

**`resultMap`：列名与属性对不上 / 需要复杂映射时用**：

```xml
<resultMap id="DrinkDetailMap" type="Drink">
    <id property="id" column="drink_id"/>
    <result property="name" column="drink_name"/>
    <result property="category" column="drink_category"/>
    <result property="priceCents" column="unit_price_cents"/>
    <result property="stock" column="stock"/>
</resultMap>

<select id="selectJoin" resultMap="DrinkDetailMap">
    SELECT d.id AS drink_id, d.name AS drink_name, d.category AS drink_category,
           d.price_cents AS unit_price_cents, d.stock
    FROM drinks d WHERE d.id = #{id}
</select>
```

- 简单字段自动映射（列名 == 属性名，或开启驼峰转换）；**列名和属性名不一致、关联对象（`<association>` 一对一、`<collection>` 一对多）、类型处理器**时用 `resultMap`。
- 还可以用 SQL 别名直接对齐属性名：`SELECT price_cents AS priceCents`。
- **一对多经典映射**（订单 + 订单明细）：

```xml
<resultMap id="OrderWithItemsMap" type="com.milktea.planet.entity.Order">
    <id property="id" column="order_id"/>
    <result property="orderNo" column="order_no"/>
    <result property="status" column="status"/>
    <result property="totalCents" column="total_cents"/>
    <collection property="items" ofType="com.milktea.planet.entity.OrderItem">
        <id property="id" column="item_id"/>
        <result property="drinkName" column="drink_name"/>
        <result property="unitPriceCents" column="unit_price_cents"/>
        <result property="quantity" column="quantity"/>
    </collection>
</resultMap>
```

**常用动态 SQL 标签**：

| 标签 | 作用 |
| :--- | :--- |
| `<if test="...">` | 条件拼接；OGNL 表达式，字符串判空写 `keyword != null and keyword != ''`，**不要写 `keyword != ''` 判数字** |
| `<where>` | 自动加 `WHERE`，并去掉开头多余的 `AND`/`OR` |
| `<set>` | UPDATE 时自动加 `SET`，并去掉末尾多余的逗号 |
| `<foreach collection="ids" item="id" open="(" separator="," close=")">#{id}</foreach>` | 批量查询/批量插入（`IN` 条件） |
| `<choose><when test>...<otherwise>...` | 类似 if-else if-else |
| `<trim>` | 自定义前后缀裁剪（`<where>/<set>` 的底层实现） |
| `<sql id="Base_Column_List">...</sql>` + `<include refid="..."/>` | 提取复用 SQL 片段 |

```xml
<!-- 批量插入示例 -->
<insert id="batchInsert">
    INSERT INTO drinks (name, category, price_cents, stock) VALUES
    <foreach collection="drinks" item="d" separator=",">
        (#{d.name}, #{d.category}, #{d.priceCents}, #{d.stock})
    </foreach>
</insert>

<!-- 批量 IN 查询 -->
<select id="selectByIds" resultType="Drink">
    SELECT * FROM drinks WHERE id IN
    <foreach collection="ids" item="id" open="(" separator="," close=")">
        #{id}
    </foreach>
</select>
```

## 5. 底层原理：Mapper 接口为什么不用写实现？

MyBatis 启动时解析 XML 生成 `Configuration` 对象，每个 `<select/insert/update/delete>` 被封装成一个 `MappedStatement`，以 `namespace + "." + id`（如 `com.milktea.planet.mapper.DrinkMapper.selectById`）为钥匙存入 `Map<String, MappedStatement>`。

```java
// 简化版：MapperProxyFactory -> Proxy.newProxyInstance
DrinkMapper mapper = (DrinkMapper) Proxy.newProxyInstance(
    DrinkMapper.class.getClassLoader(),
    new Class[]{DrinkMapper.class},
    new MapperProxy<>(session, DrinkMapper.class, methodCache));
```

调用 `mapper.selectById(1L)` 时：

1. 代理进入 `MapperProxy.invoke`；
2. 查找接口全限定名 + 方法名对应的 `MappedStatement`（找不到就抛 `BindingException: Invalid bound statement (not found)` —— 90% 是 XML namespace/id 写错、XML 没被扫描到、接口和 XML 路径不匹配）；
3. 把参数对象转成 SQL 参数（`#{id}` → 取 `id` 属性/`@Param` 值），走 `Executor`；
4. `Executor` 根据缓存、插件链、`StatementHandler` 创建 JDBC `PreparedStatement`，`ParameterHandler` 绑定参数（`ps.setXxx(1, ...)`），`ResultSetHandler` 把 `ResultSet` 映射成 `Drink`；
5. 返回结果。

所以你在第 11 课学的**反射 + 注解 + 动态代理**，在这里全部兑现成了 MyBatis 的能力。

## 6. 接入 Spring Boot（预告，第 15–16 课展开）

加入 `mybatis-spring-boot-starter` 后，上面手写的 `mybatis-config.xml` 和 `SqlSessionFactory` 全部自动配置（数据源配在 `application.properties`），你只需要：

```properties
spring.datasource.url=jdbc:mysql://localhost:3306/milktea_planet?sslMode=DISABLED&serverTimezone=Asia/Shanghai&characterEncoding=utf8&allowPublicKeyRetrieval=true
spring.datasource.username=root
spring.datasource.password=123456
spring.datasource.driver-class-name=com.mysql.cj.jdbc.Driver
mybatis.mapper-locations=classpath:mapper/*.xml
mybatis.configuration.map-underscore-to-camel-case=true
```

```java
@Mapper   // Spring Boot 扫描 Mapper 接口生成代理 Bean；或在启动类加 @MapperScan("com.milktea.planet.mapper")
public interface DrinkMapper { ... }
```

**原笔记里的三个踩坑回顾**：

1. **Maven 里搜不到 MyBatis starter**：在 `pom.xml` 手动写坐标（版本按 Spring Boot 3 选 `3.0.3` 或更高）：

   ```xml
   <dependency>
       <groupId>org.mybatis.spring.boot</groupId>
       <artifactId>mybatis-spring-boot-starter</artifactId>
       <version>3.0.3</version>
   </dependency>
   ```
2. **Spring Boot 启动报 `Failed to configure a DataSource: 'url' attribute is not specified`**：引了 `mybatis-spring-boot-starter`（自动配置看到类路径有 JDBC 驱动就要求数据源），但 `application.properties` 没写 `spring.datasource.url` 等配置 —— 要么补全数据源，要么排除自动配置（不推荐）。
3. **URL 中 `allowPublicKeyRetrieval=true` 和 XML 的 `&amp;`**：见第 13 课踩坑表与上面的 config 示例。

## 7. MyBatis-Plus 简介（知道即可）

真实业务里单表 CRUD 占 70%，MyBatis-Plus 在 MyBatis 上提供：`BaseMapper<T>`（自带 `insert/updateById/deleteById/selectById/selectList`）、`LambdaQueryWrapper` 类型安全条件构造、分页插件、逻辑删除、自动填充。

```java
public interface DrinkMapper extends BaseMapper<Drink> { }

// 使用
List<Drink> list = drinkMapper.selectList(
    new LambdaQueryWrapper<Drink>()
        .eq(Drink::getCategory, "MILK_TEA")
        .ge(Drink::getStock, 1)
        .orderByDesc(Drink::getPriceCents));
```

复杂多表查询仍然写 XML SQL —— **SQL 掌控力 + 单表偷懒**兼得。第 15 课之后可自行把项目里的 Mapper 换成 MP。

## 8. 本课踩坑速查

| 报错 / 现象 | 原因 | 解决 |
| :--- | :--- | :--- |
| `Invalid bound statement (not found)` | namespace 与接口全限定名不一致 / XML 没被扫描 / 方法名和 id 不一致 / 接口和 XML 同名但没放对路径 | 逐项核对；Boot 里配 `mybatis.mapper-locations`；检查 `target/classes` 里有没有 XML |
| `Parameter 'xxx' not found` | 多参数没加 `@Param` 或名字写错 | 每个参数加 `@Param("xxx")` |
| `There is no getter for property named 'xxx'` | `#{}` 属性名与实体/参数不匹配 | 核对实体 getter 与 `@Param` 名 |
| 插入成功但查不到数据 | `openSession()` 没 `commit()` | 查完/改完 `session.commit()`，或 Spring 中用 `@Transactional` |
| 自增主键没回填 | 忘了 `useGeneratedKeys="true" keyProperty="id"` | 在 `<insert>` 上加；确保实体有 setter |
| 列名额下划线，实体字段是驼峰映射不上为 null | 没开自动驼峰映射 | `mybatis.configuration.map-underscore-to-camel-case=true` 或写 `resultMap`/别名 |
| XML 解析报错（`<`、`&`、`<=`） | XML 特殊字符未转义 | 写 `&lt;` `&gt;` `&amp;` 或用 `<![CDATA[ ... ]]>` 包住 |
| 动态 SQL `<if test="num != ''">` 数字 0 时不生效 | `0 != ''` 在 OGNL 里被转成数字比较 | 数字只判 `!= null` |
| `TooManyResultsException` | `selectOne` 返回多行 | 确认 SQL 条件；方法返回 `List` 或用 `limit 1` |
| `MySQLSyntaxErrorException` 表名/字段名报错 | `${}` 注入/拼错或关键字冲突 | 用 `#{}`；关键字用反引号 `` `order` `` |
| 连接数耗尽 `Too many connections` | 每次手动创建 Session/Connection 未关闭 | try-with-resources；用连接池 |
| `Access denied for user` | 账号密码错误，或该账号的授权主机不允许你的来源 IP | 核对账号密码；检查 `SELECT user, host FROM mysql.user;`，必要时授权 `'user'@'%'` 或启动容器时设 `MYSQL_ROOT_HOST=%` |

## 9. 本课小结与思考

- Maven：GAV 坐标、`pom.xml`、依赖 scope、传递依赖与最短路径优先、标准目录、生命周期 `clean → ... → package → install`、`mvnw` Wrapper。
- MyBatis：XML/注解写 SQL，接口 + 动态代理执行；`namespace + id` 绑定语句；`#{}` 预编译安全 / `${}` 拼接危险；`@Param` 多参数命名；`resultType` 自动映射 + `resultMap` 自定义；`<where>/<if>/<foreach>` 动态 SQL；`useGeneratedKeys` 回填主键。
- MyBatis 用反射和动态代理把"接口方法调用"翻译成"SQL 执行 + 结果映射"，这正是第 11 课知识点的工程化。

**课后思考题**：

1. `<dependency>` 的 `<scope>test</scope>` 和 `<scope>runtime</scope>` 有什么区别？各举例一个。→ test 只在测试编译和运行时可用（JUnit）；runtime 编译时不可见但运行/测试需要（MySQL 驱动）。
2. MyBatis 中 `#{name}` 和 `${name}` 分别生成什么？在 `ORDER BY ${sortColumn}` 场景如何防注入？→ `#{}` 生成 `?` 占位符并安全绑定参数；`${}` 原样字符串替换。排序字段必须用白名单映射（如 `"price" -> "price_cents"`）而非用户输入直传。
3. 两个参数的方法 `List<Drink> search(String keyword, String category)`，XML 里怎么引用它们最稳妥？→ 接口上 `@Param("keyword") String keyword, @Param("category") String category`，XML 用 `#{keyword}`、`#{category}`。
4. 为什么 MyBatis 要求实体类通常有无参构造和 getter/setter？→ MyBatis 通过反射调用无参构造实例化结果对象，通过 setter（或字段反射）写入列值，通过 getter（或字段反射）读取参数对象的属性。
5. 数据库列 `unit_price_cents` 对应实体属性 `unitPriceCents`，有哪些方式让 MyBatis 映射成功？→ 开启 `mapUnderscoreToCamelCase`；SQL 别名 `AS unitPriceCents`；定义 `<resultMap>` 映射。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
