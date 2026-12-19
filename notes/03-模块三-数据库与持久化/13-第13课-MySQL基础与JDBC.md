# 第 13 课：MySQL 基础与 JDBC

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 12 课：Java 8 新特性（Lambda 与 Stream API）—— 报表引擎](../02-模块二-核心进阶与底层/12-第12课-Lambda与StreamAPI.md) · ➡️ 下一课：[第 14 课：Maven 与 MyBatis](14-第14课-Maven与MyBatis.md)

> 🎬 **项目进度**：奶茶星球的订单越来越多了，内存存不下、重启就丢、查个"某会员的历史订单"要遍历整个列表。是时候把数据请进专业的仓库 —— MySQL。
>
> 🎯 **本课目标**：会建库建表、写增删改查与连接查询；理解事务 ACID 与隔离级别；理解 JDBC 六步、`PreparedStatement` 防 SQL 注入；用 JDBC 事务写出"下单扣库存"的原子操作；认识连接池。

## 1. 数据库与 SQL 基础概念

| 概念 | 数据库里的对应 | 类比 |
| :--- | :--- | :--- |
| 数据库（Database） | 一个业务系统的数据集合 | 一个档案室 |
| 表（Table） | 同类实体的二维表 | 一个档案柜抽屉 |
| 行（Row / Record） | 一条具体记录 | 一份档案 |
| 列（Column / Field） | 实体的一个属性 | 档案上的栏目 |
| 主键（Primary Key） | 唯一标识一行的列 | 档案编号 |
| 外键（Foreign Key） | 关联另一张表主键的列 | 档案上写的"关联编号" |
| 索引（Index） | 加速查询的数据结构 | 书的目录 |

**SQL 四大类**：

| 分类 | 语句 | 作用 |
| :--- | :--- | :--- |
| DDL | `CREATE / ALTER / DROP / TRUNCATE` | 定义表结构 |
| DML | `INSERT / UPDATE / DELETE` | 增删改数据 |
| DQL | `SELECT` | 查询数据 |
| TCL | `BEGIN / COMMIT / ROLLBACK` | 事务控制 |
| DCL | `GRANT / REVOKE` | 权限控制 |

## 2. Docker 启动 MySQL 8 与建库建表

```bash
docker run -d \
  --name mysql-for-java \
  -e MYSQL_ROOT_PASSWORD=123456 \
  -e MYSQL_DATABASE=milktea_planet \
  -p 3306:3306 \
  -v mysql-milktea-data:/var/lib/mysql \
  mysql:8.0 \
  --character-set-server=utf8mb4 \
  --collation-server=utf8mb4_unicode_ci
```

- `--character-set-server=utf8mb4`：服务端默认使用 **utf8mb4**（真正完整的 UTF-8，能存 emoji 🧋；MySQL 里老的 `utf8` 其实是 3 字节的不完整实现）；
- `-v mysql-milktea-data:/var/lib/mysql`：数据卷持久化，容器删了数据还在；
- `-p 3306:3306`：宿主机端口映射；
- 进入容器里的 MySQL 客户端：`docker exec -it mysql-for-java mysql -uroot -p123456`（或 Windows 装了客户端直接 `mysql -h127.0.0.1 -uroot -p123456`）。

**项目建表脚本 `sql/init.sql`**（金额统一用"分"的整数 `BIGINT`，与 Java 侧一致）：

```sql
SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS milktea_planet DEFAULT CHARSET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE milktea_planet;

-- 会员表：手机号唯一，密码只存加密后的哈希
CREATE TABLE IF NOT EXISTS members (
    id            BIGINT       PRIMARY KEY AUTO_INCREMENT COMMENT '会员ID',
    phone         VARCHAR(20)  NOT NULL COMMENT '手机号（登录账号）',
    name          VARCHAR(50)  NOT NULL COMMENT '昵称',
    password_hash VARCHAR(100) NOT NULL COMMENT 'BCrypt 密码哈希',
    points        INT          NOT NULL DEFAULT 0 COMMENT '积分',
    role          VARCHAR(20)  NOT NULL DEFAULT 'MEMBER' COMMENT '角色：MEMBER/ADMIN',
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uk_members_phone (phone)
) ENGINE=InnoDB COMMENT='会员表';

-- 饮品表：price_cents 单位是“分”
CREATE TABLE IF NOT EXISTS drinks (
    id          BIGINT       PRIMARY KEY AUTO_INCREMENT,
    name        VARCHAR(50)  NOT NULL COMMENT '饮品名称',
    category    VARCHAR(20)  NOT NULL COMMENT 'MILK_TEA/FRUIT_TEA/COFFEE',
    price_cents INT          NOT NULL COMMENT '单价（分）',
    stock       INT          NOT NULL DEFAULT 0 COMMENT '库存',
    on_sale     TINYINT(1)   NOT NULL DEFAULT 1 COMMENT '是否上架：1上架 0下架',
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_drinks_category (category)
) ENGINE=InnoDB COMMENT='饮品表';

-- 订单表：状态机 UNPAID -> PAID -> MAKING -> DONE / CANCELLED
CREATE TABLE IF NOT EXISTS orders (
    id           BIGINT      PRIMARY KEY AUTO_INCREMENT,
    order_no     VARCHAR(32) NOT NULL COMMENT '业务订单号',
    member_id    BIGINT      NOT NULL,
    status       VARCHAR(20) NOT NULL DEFAULT 'UNPAID',
    total_cents  INT         NOT NULL DEFAULT 0 COMMENT '订单总额（分）',
    created_at   DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    paid_at      DATETIME    NULL,
    UNIQUE KEY uk_orders_no (order_no),
    KEY idx_orders_member (member_id, created_at),
    CONSTRAINT fk_orders_member FOREIGN KEY (member_id) REFERENCES members(id)
) ENGINE=InnoDB COMMENT='订单表';

-- 订单明细表：保存“下单那一刻”的名称与单价快照（历史订单不能因为饮品改价而变）
CREATE TABLE IF NOT EXISTS order_items (
    id               BIGINT      PRIMARY KEY AUTO_INCREMENT,
    order_id         BIGINT      NOT NULL,
    drink_id         BIGINT      NOT NULL,
    drink_name       VARCHAR(50) NOT NULL COMMENT '下单时名称快照',
    unit_price_cents INT         NOT NULL COMMENT '下单时单价快照',
    quantity         INT         NOT NULL,
    KEY idx_items_order (order_id),
    CONSTRAINT fk_items_order FOREIGN KEY (order_id) REFERENCES orders(id),
    CONSTRAINT fk_items_drink FOREIGN KEY (drink_id) REFERENCES drinks(id)
) ENGINE=InnoDB COMMENT='订单明细表';
```

**表设计要点（能聊出这些，面试官就知道你真设计过）**：

1. **金额用整数分或 DECIMAL，绝不用 FLOAT/DOUBLE**（第 2 课 IEEE 754 误差）；
2. **明细表保存价格/名称快照**：饮品明天涨价，昨天的订单金额不能跟着变；
3. **唯一索引**：手机号、订单号；**普通索引**：高频查询条件（会员的订单列表、分类查询）；
4. **字符集 utf8mb4**；存储引擎 **InnoDB**（支持事务、行锁、外键；MyISAM 不支持事务，不要用）；
5. **状态字段用可读的字符串或枚举常量**，配合代码里的状态机流转；
6. **时间字段用 DATETIME 或 TIMESTAMP**：`TIMESTAMP` 只到 2038 年且受时区影响，`DATETIME` 范围大，注意应用/数据库/连接三处时区统一为 `Asia/Shanghai`。

## 3. 常用 SQL：CRUD 与连接查询

```sql
-- 插入：显式列出列名是好习惯（表结构变更时更安全）
INSERT INTO drinks (name, category, price_cents, stock) VALUES
  ('波霸奶茶', 'MILK_TEA', 1550, 100),
  ('满杯柠檬茶', 'FRUIT_TEA', 1200, 80),
  ('生椰拿铁', 'COFFEE', 1800, 60);

-- 查询 + 排序 + 分页（LIMIT 偏移量, 条数）
SELECT id, name, price_cents, stock FROM drinks
WHERE on_sale = 1 AND stock > 0
ORDER BY price_cents DESC
LIMIT 0, 10;

-- 更新（务必写 WHERE！）
UPDATE drinks SET stock = stock - 1 WHERE id = 1 AND stock >= 1;

-- 删除（业务上一般用“下架/软删除”，不真删）
UPDATE drinks SET on_sale = 0 WHERE id = 3;

-- 聚合与分组：每个分类的饮品数量与平均价
SELECT category, COUNT(*) AS cnt, AVG(price_cents) AS avg_price
FROM drinks
GROUP BY category
HAVING cnt > 0
ORDER BY avg_price DESC;

-- 多表连接：查询某会员的订单及明细
SELECT o.order_no, o.status, o.total_cents, i.drink_name, i.unit_price_cents, i.quantity
FROM orders o
JOIN order_items i ON i.order_id = o.id
WHERE o.member_id = 1
ORDER BY o.created_at DESC;

-- 反向统计：统计每款饮品的总销量（含没卖过的饮品，用 LEFT JOIN）
SELECT d.name, COALESCE(SUM(i.quantity), 0) AS sold
FROM drinks d
LEFT JOIN order_items i ON i.drink_id = d.id
GROUP BY d.id, d.name
ORDER BY sold DESC;
```

**JOIN 类型速记**：`INNER JOIN`（两边都有才要）、`LEFT JOIN`（左表全要，右表没有补 NULL，最常用）、`RIGHT JOIN`（反过来）、`FULL JOIN`（MySQL 不直接支持，用 `UNION` 模拟）。**不要在 WHERE 里把 LEFT JOIN 当成 INNER JOIN 用**（对右表字段加 `WHERE i.id IS NULL` 以外的非空条件会把补 NULL 的行过滤掉）。

## 4. 事务（Transaction）：要么全成，要么全不成

**场景**：会员下单买 2 杯波霸奶茶：
1. 扣饮品库存 2；
2. 插入 `orders` 一条订单；
3. 插入 `order_items` 一条明细。

如果第 1 步成功后程序崩溃，库存白白少了 2 杯但订单不存在 —— 数据不一致。**事务就是把多条 SQL 打包成一个不可分割的逻辑单元**。

**ACID 四大特性**：

| 特性 | 含义 | 通俗解释 |
| :--- | :--- | :--- |
| **A 原子性（Atomicity）** | 事务内操作要么全部生效，要么全部回滚 | 转账：扣钱和加钱必须同时成功 |
| **C 一致性（Consistency）** | 事务前后数据满足完整性约束（如库存不能为负、外键有效） | 总账不变 |
| **I 隔离性（Isolation）** | 并发事务互不干扰（通过隔离级别控制"互不干扰"的程度） | 两个人同时买东西，不能买到同一杯 |
| **D 持久性（Durability）** | 事务提交后结果永久保存（redo log 刷盘） | 提交了就不能反悔 |

**SQL 写法**：

```sql
START TRANSACTION;            -- 或 BEGIN
UPDATE drinks SET stock = stock - 2 WHERE id = 1 AND stock >= 2;
INSERT INTO orders (order_no, member_id, status, total_cents) VALUES ('MT20240001', 1, 'UNPAID', 3100);
INSERT INTO order_items (order_id, drink_id, drink_name, unit_price_cents, quantity)
VALUES (LAST_INSERT_ID(), 1, '波霸奶茶', 1550, 2);
COMMIT;                       -- 全部提交；或者 ROLLBACK; 全部撤销
```

**并发事务的三大异常与隔离级别**：

| 异常 | 现象 | 例子 |
| :--- | :--- | :--- |
| **脏读** | 读到另一个事务**未提交**的数据 | 事务 A 改库存还没提交，事务 B 读到了 |
| **不可重复读** | 同一事务内两次读同一行，结果不同（被别的已提交事务 UPDATE 了） | 第一次读余额 100，第二次读余额 50 |
| **幻读** | 同一事务内两次范围查询，行数变了（被别的已提交事务 INSERT 了） | 第一次查“未支付订单”5 条，第二次变 6 条 |

| 隔离级别 | 脏读 | 不可重复读 | 幻读 | 说明 |
| :--- | :---: | :---: | :---: | :--- |
| `READ UNCOMMITTED`（读未提交） | 可能 | 可能 | 可能 | 基本不用 |
| `READ COMMITTED`（读已提交） | 避免 | 可能 | 可能 | Oracle / PostgreSQL 默认；很多互联网公司用于 MySQL（减少间隙锁） |
| **`REPEATABLE READ`（可重复读）** | 避免 | 避免 | 大部分避免* | **MySQL InnoDB 默认**；通过 MVCC（多版本并发控制）实现快照读；当前读配合 next-key lock 基本解决幻读 |
| `SERIALIZABLE`（串行化） | 避免 | 避免 | 避免 | 加读锁，并发最低，几乎不用 |

> **MVCC 一句话**：每行记录带有隐藏的 `trx_id`（最近修改它的事务 ID）和 `rollback_ptr`（指向 undo log 旧版本）；普通 `SELECT`（快照读）用 ReadView 判断哪个版本对自己可见，**读不加锁、读写不互相阻塞**；`SELECT ... FOR UPDATE` / `UPDATE` / `DELETE`（当前读）才加锁（行锁 + 间隙锁）。

**并发扣库存的两种经典写法**（比锁表优雅得多）：

```sql
-- 方案 A：条件更新（利用 InnoDB 行锁 + 原子判断），SQL 返回影响行数 1 = 扣减成功
UPDATE drinks SET stock = stock - 2 WHERE id = 1 AND stock >= 2;

-- 方案 B：先查再改 + 乐观锁版本号
SELECT stock, version FROM drinks WHERE id = 1;
UPDATE drinks SET stock = stock - 2, version = version + 1
WHERE id = 1 AND version = 3;   -- 影响行数 0 说明被别人改过，重试或失败
```

- **千万别写成** `SELECT stock FROM drinks WHERE id=1;` 在 Java 里判断 `if (stock >= 2)` 再 `UPDATE drinks SET stock = stock - 2 WHERE id=1;` —— 两个线程都读到 2，都通过判断，最后库存变 -2（和第 9 课多线程竞态一模一样，只是战场换成了数据库）！
- 更进一步：**Redis 预热 + Lua 原子扣减 + MQ 异步落库**（秒杀系统），或 `SELECT ... FOR UPDATE` 悲观锁（注意需要索引，否则锁表；事务要短）。本项目教学版用方案 A。

## 5. 索引原理速览

- MySQL InnoDB 索引底层是 **B+ 树**：非叶子节点只存键值和指针，叶子节点存行数据（聚簇索引）或用主键回表的地址（二级索引），叶子节点之间用双向链表相连 —— 适合磁盘块读取与范围查询，树高通常 2~4 层，查一条记录只需几次磁盘 IO。
- **聚簇索引**：主键索引的叶子节点直接存整行；**二级索引**叶子存 `(索引列, 主键值)`，按二级索引查非索引列需要"回表"。
- **最左前缀原则**：联合索引 `(member_id, created_at)` 可以支持 `WHERE member_id = ?` 和 `WHERE member_id = ? AND created_at > ?`，但不支持只查 `created_at`。
- **索引失效的常见场景**：
  - 对索引列做函数/运算：`WHERE DATE(created_at) = '2024-01-01'`（改成范围：`created_at >= '2024-01-01 00:00:00' AND created_at < '2024-01-02 00:00:00'`）；
  - 隐式类型转换：手机号列是 `VARCHAR`，查询写 `WHERE phone = 13800000001`（数字）会全表扫描；
  - `LIKE '%奶茶'` 前导模糊；
  - 违反最左前缀；
  - `OR` 两边有一边没索引。
- **`EXPLAIN SELECT ...`** 看执行计划：重点看 `type`（`const > eq_ref > ref > range > index > ALL`，`ALL` 全表扫描要警惕）、`key`（实际用到的索引）、`rows`（预估扫描行数）、`Extra`（`Using index` 覆盖索引、`Using filesort`、`Using temporary` 要留意）。
- **索引不是越多越好**：占空间、拖慢写入（每个索引都要维护）、可能选错索引；给高频查询条件和排序/分组字段建索引。

## 6. JAR 包、`lib` 与 Classpath

- **JAR（Java ARchive）**：本质是 ZIP 压缩包，里面是 `.class` 字节码 + 资源文件 + `META-INF/MANIFEST.MF` 清单；用 `jar tf xxx.jar` 查看内容。
- **Classpath（类路径）**：JVM 的类加载器去哪里找类。Java 的类加载器会在 classpath 列出的目录/JAR 中按包名查找 `.class`（例如 `com/milktea/DrinkMapper.class`）。
- **`-cp` / `-classpath`**：`java -cp "lib/*;out" com.milktea.Main`（Windows 用 `;` 分隔，Linux/macOS 用 `:`；`lib/*` 表示该目录下所有 JAR）。
- 早期项目把第三方 JAR 放 `lib/` 目录手动加入 classpath；**现代项目用 Maven 自动下载依赖并维护 classpath**，IDE 自动帮你拼好。

## 7. JDBC：Java 操作数据库的标准接口

**JDBC（Java Database Connectivity）** 是 Java 官方定义的一组接口（`Connection`、`PreparedStatement`、`ResultSet`…），各数据库厂商提供驱动实现（MySQL 的 `mysql-connector-j` 里的 `com.mysql.cj.jdbc.Driver`）。

```text
你的 Java 代码
    │ 只用 JDBC 接口（java.sql.*）
    ▼
JDBC DriverManager ── SPI 自动发现 ──▶ MySQL Driver JAR (com.mysql.cj.jdbc.Driver)
                                          │ 把 JDBC 调用翻译成 MySQL 网络协议
                                          ▼
                                      MySQL Server
```

**JDBC 6 步标准流程**：

```java
// 0. 依赖：mysql-connector-j（Maven 坐标见第 14 课），驱动类 com.mysql.cj.jdbc.Driver
//    JDBC 4.0+ 通过 SPI 自动注册驱动，一般不需要 Class.forName（老代码里的历史写法仍能工作）

String url = "jdbc:mysql://localhost:3306/milktea_planet"
        + "?sslMode=DISABLED"
        + "&serverTimezone=Asia/Shanghai"
        + "&characterEncoding=utf8"
        + "&allowPublicKeyRetrieval=true";

// 1. 建立连接（try-with-resources 自动关闭）
try (Connection conn = DriverManager.getConnection(url, "root", "123456");

     // 2. 创建 PreparedStatement（SQL 用 ? 占位）
     PreparedStatement ps = conn.prepareStatement(
             "INSERT INTO members (phone, name, password_hash) VALUES (?, ?, ?)",
             Statement.RETURN_GENERATED_KEYS);

) {
    // 3. 设置参数：参数索引从 1 开始！（不是 0）
    ps.setString(1, "13800000001");
    ps.setString(2, "小甜");
    ps.setString(3, "$2a$10$fakehashfakehashfakehashfakehashfakehashfakehash");
    // 4. 执行
    int rows = ps.executeUpdate();          // 增删改：返回影响行数
    System.out.println("插入行数：" + rows);

    // 获取自增主键
    try (ResultSet keys = ps.getGeneratedKeys()) {
        if (keys.next()) System.out.println("新会员 ID：" + keys.getLong(1));
    }
} catch (SQLException e) {
    System.err.println("SQLState=" + e.getSQLState() + " errorCode=" + e.getErrorCode());
    e.printStackTrace();
}
```

**查询（`executeQuery` + `ResultSet`）与手工映射为对象**：

```java
public List<Drink> findAllDrinks(Connection conn) throws SQLException {
    List<Drink> result = new ArrayList<>();
    String sql = "SELECT id, name, category, price_cents, stock FROM drinks WHERE on_sale = 1 ORDER BY id";
    try (PreparedStatement ps = conn.prepareStatement(sql);
         ResultSet rs = ps.executeQuery()) {
        while (rs.next()) {                       // 游标下移，有下一行返回 true
            String category = rs.getString("category");
            long price = rs.getLong("price_cents");
            Drink drink = switch (category) {
                case "MILK_TEA" -> new MilkTea(rs.getString("name"), price);
                case "FRUIT_TEA" -> new FruitTea(rs.getString("name"), price);
                default -> new Coffee(rs.getString("name"), price);
            };
            result.add(drink);
        }
    }
    return result;
}
```

- `rs.getXxx` 既可以传**列名**（推荐，可读性强）也可以传**列序号从 1 开始**；
- 数据库列名 `price_cents`（蛇形）→ Java 字段 `priceCents`（驼峰）需要手动映射或交给 MyBatis；
- `rs.wasNull()` 判断刚才读的数值 NULL 值；
- 每次 `getConnection` 都新建物理连接很慢（TCP 握手 + MySQL 认证），生产用**连接池**（HikariCP、Druid），`Connection.close()` 是"归还连接"不是真关；Spring Boot 默认自带 HikariCP。

## 8. `PreparedStatement` vs `Statement`：SQL 注入的血泪教训

**反例：拼接 SQL（绝对禁止！）**

```java
String phone = "13800000001";
String sql = "SELECT id, name FROM members WHERE phone = '" + phone + "'";
Statement st = conn.createStatement();
ResultSet rs = st.executeQuery(sql);
```

如果用户输入的 `phone` 是：

```text
' OR '1'='1
```

拼出来的 SQL 变成：

```sql
SELECT id, name FROM members WHERE phone = '' OR '1'='1'
```

**条件永远为真 → 全表会员信息泄露！** 更狠的输入 `'; DROP TABLE members; --` 甚至能删表（如果驱动允许多语句且权限足够）。登录框里 `admin' --` 可以绕过密码校验。

**正确：`PreparedStatement` 的 `?` 占位符**

```java
try (PreparedStatement ps = conn.prepareStatement(
        "SELECT id, name FROM members WHERE phone = ?")) {
    ps.setString(1, phone);        // 无论 phone 里包含什么引号/注释符，都被当作“纯数据”
    try (ResultSet rs = ps.executeQuery()) { ... }
}
```

**原理**：`PreparedStatement` 把 **SQL 模板的结构** 和 **参数值** 分开提交：

- 服务端预编译（`useServerPrepStmts=true` 时）先解析模板生成执行计划，参数值通过二进制协议单独传输，**永远不可能变成语法的一部分**；
- Connector/J 默认是客户端预处理（解析占位符后用转义规则安全地拼入），同样能防注入；但无论如何，**占位符机制保证参数只是数据**。

**最佳实践**：

- 所有涉及变量的 SQL 一律用 `PreparedStatement`；表名/列名/ASC/DESC 这种不能用 `?` 占位的地方（`ORDER BY ?` 不合法），用**白名单校验**后再拼；
- MyBatis 中 `#{}` 等价于 `?`（安全），`${}` 是字符串直接替换（有注入风险，仅用于确定安全的表名/排序字段且必须白名单）。

## 9. JDBC 事务：项目核心 —— 原子下单

```java
package com.milktea.planet.jdbc;

import javax.sql.DataSource;
import java.sql.*;
import java.util.UUID;

public class OrderDao {

    private final DataSource dataSource;

    public OrderDao(DataSource dataSource) { this.dataSource = dataSource; }

    /**
     * 创建订单：扣库存 + 插入订单 + 插入明细，必须在同一个事务里。
     * @return 新订单 id
     */
    public long createOrder(long memberId, long drinkId, int quantity) throws SQLException {
        Connection conn = null;
        try {
            conn = dataSource.getConnection();
            conn.setAutoCommit(false);                     // 开启事务（关闭自动提交）
            conn.setTransactionIsolation(Connection.TRANSACTION_REPEATABLE_READ);

            // ① 扣库存：条件更新一次到位，靠影响行数判断是否充足
            long unitPriceCents;
            String drinkName;
            try (PreparedStatement ps = conn.prepareStatement(
                    "UPDATE drinks SET stock = stock - ? WHERE id = ? AND stock >= ? AND on_sale = 1")) {
                ps.setInt(1, quantity);
                ps.setLong(2, drinkId);
                ps.setInt(3, quantity);
                int affected = ps.executeUpdate();
                if (affected == 0) {
                    throw new IllegalStateException("库存不足或饮品已下架，drinkId=" + drinkId);
                }
            }

            // ② 查询价格和名称（在事务里读，保证与扣减一致；实际也可先查再扣）
            try (PreparedStatement ps = conn.prepareStatement(
                    "SELECT name, price_cents FROM drinks WHERE id = ?")) {
                ps.setLong(1, drinkId);
                try (ResultSet rs = ps.executeQuery()) {
                    if (!rs.next()) throw new IllegalStateException("饮品不存在：" + drinkId);
                    drinkName = rs.getString("name");
                    unitPriceCents = rs.getLong("price_cents");
                }
            }
            long totalCents = unitPriceCents * quantity;

            // ③ 插入订单，拿回自增主键
            long orderId;
            String orderNo = "MT" + UUID.randomUUID().toString().replace("-", "").substring(0, 16).toUpperCase();
            try (PreparedStatement ps = conn.prepareStatement(
                    "INSERT INTO orders (order_no, member_id, status, total_cents) VALUES (?, ?, 'UNPAID', ?)",
                    Statement.RETURN_GENERATED_KEYS)) {
                ps.setString(1, orderNo);
                ps.setLong(2, memberId);
                ps.setLong(3, totalCents);
                ps.executeUpdate();
                try (ResultSet keys = ps.getGeneratedKeys()) {
                    keys.next();
                    orderId = keys.getLong(1);
                }
            }

            // ④ 插入订单明细（名称、单价快照）
            try (PreparedStatement ps = conn.prepareStatement(
                    "INSERT INTO order_items (order_id, drink_id, drink_name, unit_price_cents, quantity) VALUES (?, ?, ?, ?, ?)")) {
                ps.setLong(1, orderId);
                ps.setLong(2, drinkId);
                ps.setString(3, drinkName);
                ps.setLong(4, unitPriceCents);
                ps.setInt(5, quantity);
                ps.executeUpdate();
            }

            conn.commit();                                  // 全部成功才提交
            System.out.printf("下单成功：%s，订单金额 ¥%.2f%n", orderNo, totalCents / 100.0);
            return orderId;

        } catch (SQLException | RuntimeException e) {
            if (conn != null) {
                try { conn.rollback(); System.err.println("事务已回滚：" + e.getMessage()); }
                catch (SQLException rollbackEx) { System.err.println("回滚失败：" + rollbackEx); }
            }
            throw e;                                        // 继续向上抛，让调用方知道失败
        } finally {
            if (conn != null) {
                try { conn.setAutoCommit(true); conn.close(); }  // 恢复状态并归还连接池
                catch (SQLException ignored) { }
            }
        }
    }
}
```

**事务代码的黄金法则**：

1. **连接必须先关自动提交** `setAutoCommit(false)`，否则每条 SQL 都自动提交，回滚不了；
2. **连接必须来自同一个**（不能扣库用一个连接、插订单又拿一个新连接，那就不在同一事务里了）；
3. **`try-catch` 里失败必须 `rollback()`**，成功路径末尾 `commit()`；
4. **finally 里恢复 autocommit 并关闭连接**（归还连接池时连接状态会被重置，但显式恢复是好习惯；用 Spring `@Transactional` 后这些模板代码会全部消失）；
5. **事务尽量短**：不要把网络调用（调 AI 服务、发 MQ）放进数据库事务里长时间持锁。

## 10. 踩坑速查（MySQL / JDBC / 排查）

| 报错 / 现象 | 原因 | 解决 |
| :--- | :--- | :--- |
| `Public Key Retrieval is not allowed` | MySQL 8 默认 `caching_sha2_password`，在关闭 SSL 时客户端获取 RSA 公钥被禁 | 开发环境 URL 加 `&allowPublicKeyRetrieval=true`（生产用 SSL/TLS 加密连接更安全） |
| `Cannot get a connection ... Communications link failure` | MySQL 没启动 / 端口不对 / 容器未 ready | `docker ps`、`docker logs mysql-for-java`、检查 3306；等待健康检查通过 |
| `The server time zone value '...' is unrecognized` | 未指定时区 | URL 加 `serverTimezone=Asia/Shanghai` |
| 中文乱码 / emoji 报 `Incorrect string value` | 表/连接字符集不是 utf8mb4 | 库表连接都用 utf8mb4；URL `characterEncoding=utf8` 新版驱动会用 UTF-8 |
| `useSSL=false` 警告被弃用 | 新版驱动改用 `sslMode` | `sslMode=DISABLED`（开发）或 `sslMode=REQUIRED`（生产） |
| `No suitable driver found for jdbc:mysql://...` | 驱动 JAR 不在 classpath / Maven 依赖没引入 | 加 `com.mysql:mysql-connector-j` 依赖，检查 `mvn dependency:tree` |
| `Class 'com.mysql.cj.jdbc.Driver' not found` | 旧教程写 `com.mysql.jdbc.Driver`（5.x） | MySQL 8 驱动类是 `com.mysql.cj.jdbc.Driver` |
| XML 里 `&` 报错 | XML 语法要求转义 | 配置文件用 `.properties`/`.yml`；XML 里写 `&amp;` |
| `Parameter index out of range` | 参数下标从 1 开始，写成 0 | 用 1、2、3… |
| SQL 注入 / 登录绕过 | 用 Statement 拼接 SQL | 全部改 `PreparedStatement` 的 `?` |
| 多线程下单超卖/库存为负 | 先查后改存在竞态 | `UPDATE ... SET stock = stock - ? WHERE id = ? AND stock >= ?` 判断影响行数 |
| 事务回滚了但库存已变 / 部分成功 | 不同连接、自动提交没关、异常被吞 | 同一 Connection、`setAutoCommit(false)`、catch 里 rollback 并抛出 |
| 删除了整张表 | `DELETE FROM drinks WHERE` 忘写条件或条件恒真 | 生产禁用无条件 DELETE；先 `SELECT` 验证；软删除 |
| 半夜慢查询 | 无索引/索引失效/返回大字段 | `EXPLAIN` 看执行计划；加合适索引；分页 |
| `Deadlock found when trying to get lock` | 两个事务以不同顺序锁多行（如 A 先扣饮品1再扣饮品2，B 反过来） | 固定加锁顺序（先按 drinkId 排序再扣）、缩短事务、捕获死锁自动重试 |

## 11. 本课小结与思考

- MySQL：utf8mb4、InnoDB、金额用整数分、快照字段、索引设计；B+ 树 + 最左前缀 + `EXPLAIN`。
- 事务：ACID、四种隔离级别与脏读/不可重复读/幻读；InnoDB 默认 RR，靠 MVCC + next-key lock；并发扣库存用条件 UPDATE。
- JDBC 六步：DriverManager 获取 Connection → prepareStatement → 设参数（从 1 开始）→ executeQuery/Update → 处理 ResultSet → 关闭资源（try-with-resources）。
- `PreparedStatement` 占位符防 SQL 注入；JDBC 事务套路：同连接 + `setAutoCommit(false)` + commit/rollback + 还原连接状态。
- 连接池（HikariCP）避免频繁建连接。

**课后思考题**：

1. `UPDATE drinks SET stock = stock - 1 WHERE id = ?` 在多线程下会不会超卖？为什么？→ 单条 UPDATE 是原子的（InnoDB 行锁），不会出现第 9 课那种读到旧值再写的问题；但如果不加 `AND stock > 0` 条件，库存还是会扣成负数 —— 原子性不等于业务合法性，条件判断要写进 SQL。
2. 为什么金额字段不用 `DOUBLE`？→ 二进制浮点不能精确表示多数十进制小数，累计求和会产生分位误差；用整数分或 DECIMAL。
3. 怎么在 JDBC 中拿到 INSERT 后的自增主键？→ `prepareStatement(sql, Statement.RETURN_GENERATED_KEYS)`，执行后 `ps.getGeneratedKeys()` 取 `rs.getLong(1)`。
4. 什么是幻读？InnoDB RR 怎么基本解决它？→ 同一事务两次范围查询行数不一致；InnoDB 用 MVCC 快照读保证同一事务看到同一视图（可重复读），当前读用 next-key lock（行锁+间隙锁）阻止其他事务插入满足条件的行，因此大部分场景不会出现幻读。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
