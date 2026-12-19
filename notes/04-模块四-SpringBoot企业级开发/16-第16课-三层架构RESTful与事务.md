# 第 16 课：三层架构、RESTful API 与事务

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 15 课：Spring Boot 入门与 IoC / DI](15-第15课-SpringBoot入门与IoC-DI.md) · ➡️ 下一课：[第 17 课：统一响应、参数校验与全局异常处理](17-第17课-统一响应参数校验与全局异常.md)

> 🎬 **项目进度**：奶茶星球后端正式开始"接客" —— 设计 `/api/drinks`、`/api/orders` 等 RESTful 接口；按 Controller / Service / Mapper 分层把"浏览菜单 → 下单 → 查订单"跑通；下单涉及多表写入，用 Spring `@Transactional` 保证事务，告别第 13 课手动 commit/rollback 的样板代码。
>
> 🎯 **本课目标**：理解企业级分层架构与各层职责；掌握 RESTful 设计规范与常用注解；区分 PO/VO/DTO；掌握 `@RequestMapping` 系列注解与参数绑定；理解 Spring 声明式事务原理与失效场景。

## 1. 三层架构：每层只干自己该干的事

```text
浏览器 / 前端 / 移动端 / Postman / curl
                 │ HTTP + JSON
                 ▼
┌──────────────────────────────────────────────────────────┐
│  Controller 控制层（接客员）                               │
│  · 接收 HTTP 请求，解析路径/查询参数/请求体                  │
│  · 调用 Service，把结果包装成统一响应返回                   │
│  · ❌ 不写业务逻辑、不碰数据库                               │
├──────────────────────────────────────────────────────────┤
│  Service 业务层（厨师）—— 接口 + 实现类（Impl）              │
│  · 核心业务规则：校验库存、算价格、状态流转、事务边界         │
│  · 协调多个 Mapper / 缓存 / MQ / 外部服务                   │
│  · ❌ 不关心 HTTP，参数不是 HttpServletRequest             │
├──────────────────────────────────────────────────────────┤
│  Mapper / DAO 持久层（食材采购员）                          │
│  · 只负责对数据库的读写（CRUD + SQL 查询）                   │
│  · 返回实体对象；不写业务判断                                │
└──────────────────────────────────────────────────────────┘
                 │ SQL
                 ▼
              MySQL
```

- **依赖方向**：Controller → Service（接口）→ Mapper → DB；**单向**，下层不反向依赖上层。
- **为什么 Service 要"接口 + 实现类"**？接口定义"业务能做什么"（契约），实现类放具体逻辑；方便 AOP 代理（JDK 代理）、单元测试 Mock、未来替换实现。小项目里也可以省接口，但大厂规范一般保留。
- **各层常见错误**：
  - Controller 直接调 Mapper → 绕过事务和业务校验，后患无穷；
  - Service 里 `new` 一个依赖 → 脱离容器管理，失去注入和事务；
  - Mapper 里写业务判断（如根据库存决定抛异常）→ SQL 只返回影响行数，判断放 Service。

**PO / DTO / VO：三种对象各司其职**：

| 对象 | 全称 | 对应什么 | 示例 |
| :--- | :--- | :--- | :--- |
| **PO / Entity** | Persistent Object | 数据库表的一行 | `Drink`（含 `onSale`、`createdAt` 等全部列） |
| **DTO** | Data Transfer Object | 接口接收的请求参数 | `CreateOrderRequest { drinkId, quantity }`；`LoginRequest { phone, password }` |
| **VO** | View Object | 返回给前端的视图数据 | `DrinkVO { id, name, priceYuan, categoryName }` |

**为什么不让接口直接收/发 Entity？**

1. **安全（防过度绑定/越权赋值）**：注册接口如果直接收 `Member`，客户端多传一个 `"role":"ADMIN"`、`"points":99999` 就可能被赋值 —— 这就是 Mass Assignment 漏洞。DTO 只暴露允许的字段。
2. **脱敏**：`Member` 里有 `passwordHash`，直接返回会把哈希泄露给前端；VO 只返回需要展示的字段。
3. **稳定性与灵活性**：表结构调整不影响 API 契约；VO 可以组合多张表的数据（如饮品 VO 附带“是否热销”）。

## 2. RESTful API 设计规范

**核心思想**：**URL 表示资源（名词），HTTP 方法表示动作（动词）**，用 HTTP 状态码表达结果。

| 动作 | 方法 | URL 示例 | 说明 |
| :--- | :--- | :--- | :--- |
| 查列表 | GET | `GET /api/drinks?category=MILK_TEA&keyword=奶茶` | 查询参数用 `?key=value&...` |
| 查单个 | GET | `GET /api/drinks/{id}` | 路径参数表示资源 ID |
| 新增 | POST | `POST /api/orders` | 请求体 JSON |
| 全量更新 | PUT | `PUT /api/drinks/{id}` | 幂等：多次调用结果一样 |
| 局部更新 | PATCH | `PATCH /api/drinks/{id}/stock` | 只改某字段（如上下架状态） |
| 删除 | DELETE | `DELETE /api/cart/items/{id}` | 幂等 |
| 子资源动作 | POST | `POST /api/orders/{id}/cancel` | 对资源执行动作 |
| 登录 | POST | `POST /api/auth/login` | 认证动作 |

**设计要点**：

- URL 用**复数名词**、小写、连字符：`/api/drinks`、`/api/order-items`，不要写 `/api/getDrinkById`、`/api/createOrder`（那是 RPC 风格）；
- 版本号放路径：`/api/v1/drinks`（或通过 Header/域名，大项目常见）；
- **幂等性**：GET/PUT/DELETE 天然应幂等；POST 不幂等（重复提交会建两单）—— 支付/下单接口要设计**幂等键**（如前端传 `requestId`，服务端用唯一索引/Redis 去重）；
- **HTTP 状态码**：200 OK、201 Created、204 No Content、400 Bad Request、401 Unauthorized（未登录/Token 无效）、403 Forbidden（已登录无权限）、404 Not Found、409 Conflict（冲突，如库存不足/重复）、429 Too Many Requests、500 Internal Server Error、503 Service Unavailable（依赖服务不可用）。**不要所有情况都返回 200 然后在 JSON 里写 code**（很多国内团队会在统一响应里同时保留 HTTP 200 + 业务 code，需与前端约定清晰；至少 401/403/500 等状态码要合理）。
- 统一响应体（下一课细讲）：`{ code, message, data }`。

**项目完整接口清单（贯穿后续课程）**：

| 模块 | 方法 | 路径 | 说明 | 鉴权 |
| :--- | :--- | :--- | :--- | :--- |
| 认证 | POST | `/api/auth/register` | 注册 | 公开 |
| 认证 | POST | `/api/auth/login` | 登录，返回 JWT | 公开 |
| 饮品 | GET | `/api/drinks` | 菜单列表（支持 keyword/category） | 公开 |
| 饮品 | GET | `/api/drinks/{id}` | 饮品详情（缓存） | 公开 |
| 饮品 | POST | `/api/drinks` | 新增饮品 | ADMIN |
| 饮品 | PATCH | `/api/drinks/{id}/stock` | 补货/改库存 | ADMIN |
| 订单 | POST | `/api/orders` | 下单（扣库存） | MEMBER |
| 订单 | GET | `/api/orders/{id}` | 订单详情（只能查自己的） | MEMBER |
| 订单 | GET | `/api/orders/my` | 我的订单列表 | MEMBER |
| 订单 | POST | `/api/orders/{id}/pay` | 模拟支付（触发 MQ 发券） | MEMBER |
| 订单 | POST | `/api/orders/{id}/cancel` | 取消订单（回补库存） | MEMBER |
| AI | POST | `/api/ai/recommend` | AI 饮品推荐（调 Python） | MEMBER |
| AI | POST | `/api/ai/chat` | RAG 智能客服（调 Python） | MEMBER |
| AI | GET | `/api/ai/chat/stream` | RAG 智能客服流式输出（SSE，第 26 课） | MEMBER |

**这些接口怎么被前端消费？—— 前后端交互契约（前端工程见第 26 课）**

| 约定项 | 规则 |
| :--- | :--- |
| 基础路径 | 所有接口统一 `/api` 前缀；开发环境前端用 Vite 代理 `/api` → `http://localhost:8080`，生产用 Nginx 反向代理，**同源无跨域** |
| 请求体 | `Content-Type: application/json`，字段名使用后端 DTO 的驼峰命名（如 `drinkId`、`maxPriceCents`） |
| 认证 | 登录成功拿到的 JWT 存在前端，之后每个请求带 `Authorization: Bearer <token>` |
| 成功响应 | HTTP 2xx，body 为统一 `Result<T>`：`{ "code": 200, "message": "success", "data": ... }`，前端只取 `data` |
| 失败响应 | HTTP 状态码表示大类（400/401/403/404/409/429/500/503），body 仍是 `{ code, message, data: null }`；前端拦截器统一弹提示，401 清 Token 跳登录 |
| 业务字段 | 金额统一是**分**（`priceCents`、`totalCents`），前端展示时 `/ 100` 格式化为两位小数，**不要在前端做业务价格计算** |
| 状态值 | 订单状态字符串：`UNPAID` / `PAID` / `MAKING` / `DONE` / `CANCELLED`；前端只做展示映射 |

```js
// 第 26 课会完整实现：前端调用示例（Axios 封装后）
import http from '@/api/http'

const drinks = await http.get('/drinks', { params: { category: 'MILK_TEA' } })  // 返回 Result.data
const order = await http.post('/orders', { drinkId: 1, quantity: 2 })            // 自动带 Bearer Token
```

> **职责边界**：前端负责展示、交互体验、基础表单校验（提升体验）；**真正的鉴权、库存判断、价格计算、状态流转必须在后端**。前端隐藏"管理员按钮"只是 UX，不能当作权限控制。

## 3. 请求映射与参数绑定注解

```java
@RestController
@RequestMapping("/api/v1")                      // 类级别公共前缀
public class DemoController {

    // 路径参数：/api/v1/drinks/5
    @GetMapping("/drinks/{id}")
    public String path(@PathVariable("id") Long id) { ... }
    // 参数名和路径变量名一致时可省略("id")：@PathVariable Long id（依赖编译参数 -parameters，Boot 默认开启）

    // 查询参数：/api/v1/drinks?category=MILK_TEA&page=1&size=10
    @GetMapping("/drinks")
    public String query(@RequestParam(required = false) String category,
                        @RequestParam(defaultValue = "1") int page,
                        @RequestParam(defaultValue = "10") int size) { ... }
    // 同名可省略 @RequestParam 名字；required 默认 true，缺失抛 MissingServletRequestParameterException

    // 请求体 JSON：POST /api/v1/orders  body: {"drinkId":1,"quantity":2}
    @PostMapping("/orders")
    public String create(@RequestBody CreateOrderRequest req) { ... }

    // 请求头
    @GetMapping("/me")
    public String me(@RequestHeader("Authorization") String token) { ... }

    // 表单 / 文件上传
    @PostMapping("/form")
    public String form(@RequestParam String name, @RequestParam MultipartFile file) { ... }

    // 返回 ResponseEntity 可精确控制 HTTP 状态码和响应头
    @PostMapping("/drinks")
    public ResponseEntity<DrinkVO> create(@RequestBody CreateDrinkRequest req) {
        DrinkVO vo = ...;
        return ResponseEntity.status(HttpStatus.CREATED).body(vo);
    }
}
```

**JSON 序列化/反序列化：Jackson**

- Spring Boot Web 自带 Jackson；`@RequestBody` 把 JSON → Java 对象，返回值 Java 对象 → JSON；
- 坑 1：**Jackson 需要通过无参构造 + setter 反序列化**（或记录类 / `@JsonCreator`）；record 自 Jackson 2.12+ 支持，Spring Boot 3 没问题；
- 坑 2：JSON 字段名和 Java 属性名不一致（如前端传 `drink_id`）用 `@JsonProperty("drink_id")` 或全局配 `spring.jackson.property-naming-strategy=SNAKE_CASE`；
- 坑 3：`LocalDateTime` 默认序列化成 ISO 字符串（Boot 默认关闭 timestamps）如 `"2024-05-01T12:00:00"`；想自定义格式用 `@JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss")` 或全局配置；
- 坑 4：实体里的 `onSale` 为 `Integer` 1/0，前端想要 `true/false` —— 在 VO 里转换；
- 坑 5：**未知字段**默认会报 `UnrecognizedPropertyException`（Jackson `FAIL_ON_UNKNOWN_PROPERTIES` 在 Spring Boot 默认关闭），自己配 ObjectMapper 时注意；
- 坑 6：循环引用（订单 → 明细 → 订单）序列化无限递归 → StackOverflowError；用 DTO/VO 切断关系或 `@JsonIgnore`。

## 4. 项目代码实战：下单接口（Controller → Service → Mapper + `@Transactional`）

**DTO**：

```java
package com.milktea.planet.dto;

public record CreateOrderRequest(Long drinkId, Integer quantity) {}
```

> 简化的请求 DTO（下一课加校验注解）。响应暂时直接返回订单对象，下一课统一 `Result<T>`。

**OrderMapper.java**：

```java
@Mapper
public interface OrderMapper {
    int deductStock(@Param("drinkId") Long drinkId, @Param("quantity") int quantity);
    Drink selectDrinkById(@Param("id") Long id);
    int insertOrder(Order order);                       // useGeneratedKeys 回填 order.id
    int insertOrderItem(OrderItem item);
    Order selectOrderById(@Param("id") Long id);
    List<OrderItem> selectItemsByOrderId(@Param("orderId") Long orderId);
    int updateStockAdd(@Param("drinkId") Long drinkId, @Param("quantity") int quantity);  // 取消订单回补
    int cancelOrder(@Param("orderId") Long orderId, @Param("memberId") Long memberId);
}
```

**对应 XML（`OrderMapper.xml` 片段）**：

```xml
<mapper namespace="com.milktea.planet.mapper.OrderMapper">
    <update id="deductStock">
        UPDATE drinks SET stock = stock - #{quantity}
        WHERE id = #{drinkId} AND stock &gt;= #{quantity} AND on_sale = 1
    </update>

    <select id="selectDrinkById" resultType="Drink">
        SELECT id, name, category, price_cents, stock, on_sale FROM drinks WHERE id = #{id}
    </select>

    <insert id="insertOrder" parameterType="Order" useGeneratedKeys="true" keyProperty="id">
        INSERT INTO orders (order_no, member_id, status, total_cents)
        VALUES (#{orderNo}, #{memberId}, #{status}, #{totalCents})
    </insert>

    <insert id="insertOrderItem" parameterType="OrderItem" useGeneratedKeys="true" keyProperty="id">
        INSERT INTO order_items (order_id, drink_id, drink_name, unit_price_cents, quantity)
        VALUES (#{orderId}, #{drinkId}, #{drinkName}, #{unitPriceCents}, #{quantity})
    </insert>

    <update id="updateStockAdd">
        UPDATE drinks SET stock = stock + #{quantity} WHERE id = #{drinkId}
    </update>

    <update id="cancelOrder">
        UPDATE orders SET status = 'CANCELLED'
        WHERE id = #{orderId} AND member_id = #{memberId} AND status = 'UNPAID'
    </update>

    <select id="selectOrderById" resultType="Order">
        SELECT id, order_no, member_id, status, total_cents, created_at, paid_at
        FROM orders WHERE id = #{id}
    </select>

    <select id="selectItemsByOrderId" resultType="OrderItem">
        SELECT id, order_id, drink_id, drink_name, unit_price_cents, quantity
        FROM order_items WHERE order_id = #{orderId}
    </select>
</mapper>
```

**Service 接口 + 实现（事务边界在 Service！）**：

```java
public interface OrderService {
    Order createOrder(Long memberId, CreateOrderRequest request);
    OrderDetailVO getOrder(Long memberId, Long orderId);
    void cancelOrder(Long memberId, Long orderId);
}
```

```java
package com.milktea.planet.dto;

import java.util.List;

public record OrderDetailVO(
        Long id, String orderNo, Long memberId, String status, Long totalCents,
        List<OrderItem> items
) {}
```

```java
package com.milktea.planet.service.impl;

import com.milktea.planet.dto.CreateOrderRequest;
import com.milktea.planet.entity.*;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.mapper.OrderMapper;
import com.milktea.planet.service.OrderService;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.UUID;

@Service
public class OrderServiceImpl implements OrderService {

    private final OrderMapper orderMapper;

    public OrderServiceImpl(OrderMapper orderMapper) {
        this.orderMapper = orderMapper;
    }

    /** 创建订单：扣库存 + 插订单 + 插明细 —— 任何一步失败，整体回滚 */
    @Override
    @Transactional(rollbackFor = Exception.class)     // 关键！异常时回滚整个方法里的数据库操作
    public Order createOrder(Long memberId, CreateOrderRequest request) {
        Long drinkId = request.drinkId();
        Integer quantity = request.quantity();
        if (drinkId == null || quantity == null || quantity <= 0) {
            throw new BusinessException(400, "参数不合法：drinkId 与 quantity(>0) 必填");
        }

        // 1. 条件扣库存（原子，防并发超卖）
        int affected = orderMapper.deductStock(drinkId, quantity);
        if (affected == 0) {
            throw new BusinessException(409, "库存不足或饮品已下架，下单失败");
        }

        // 2. 查询饮品信息（价格/名称快照）
        Drink drink = orderMapper.selectDrinkById(drinkId);
        if (drink == null) {
            throw new BusinessException(404, "饮品不存在");    // 抛异常触发回滚，库存恢复
        }

        // 3. 创建订单
        Order order = new Order();
        order.setOrderNo("MT" + UUID.randomUUID().toString().replace("-", "").substring(0, 16).toUpperCase());
        order.setMemberId(memberId);
        order.setStatus("UNPAID");
        order.setTotalCents(drink.getPriceCents() * quantity);
        orderMapper.insertOrder(order);                     // 自增主键回填到 order.id

        // 4. 创建订单明细（保存快照）
        OrderItem item = new OrderItem();
        item.setOrderId(order.getId());
        item.setDrinkId(drinkId);
        item.setDrinkName(drink.getName());
        item.setUnitPriceCents(drink.getPriceCents());
        item.setQuantity(quantity);
        orderMapper.insertOrderItem(item);

        return order;
    }

    @Override
    public OrderDetailVO getOrder(Long memberId, Long orderId) {
        Order order = orderMapper.selectOrderById(orderId);
        if (order == null) throw new BusinessException(404, "订单不存在");
        if (!order.getMemberId().equals(memberId)) throw new BusinessException(403, "无权查看他人订单");
        return new OrderDetailVO(order.getId(), order.getOrderNo(), order.getMemberId(),
                order.getStatus(), order.getTotalCents(), orderMapper.selectItemsByOrderId(orderId));
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void cancelOrder(Long memberId, Long orderId) {
        // 先查订单+校验归属和状态（简单版本）
        Order order = orderMapper.selectOrderById(orderId);
        if (order == null) throw new BusinessException(404, "订单不存在");
        if (!order.getMemberId().equals(memberId)) throw new BusinessException(403, "无权操作他人订单");
        if (!"UNPAID".equals(order.getStatus())) throw new BusinessException(409, "当前状态不可取消");

        // 乐观条件更新：只有 UNPAID 才能改成 CANCELLED（防并发重复取消/重复回补库存）
        int affected = orderMapper.cancelOrder(orderId, memberId);
        if (affected == 0) throw new BusinessException(409, "订单状态已变化，请刷新后重试");

        // 回补库存（按明细逐条加回）
        for (OrderItem item : orderMapper.selectItemsByOrderId(orderId)) {
            orderMapper.updateStockAdd(item.getDrinkId(), item.getQuantity());
        }
    }
}
```

**Controller**：

```java
package com.milktea.planet.controller;

import com.milktea.planet.dto.CreateOrderRequest;
import com.milktea.planet.entity.Order;
import com.milktea.planet.service.OrderService;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/orders")
public class OrderController {

    private final OrderService orderService;

    public OrderController(OrderService orderService) {
        this.orderService = orderService;
    }

    @PostMapping
    public Order create(@RequestBody CreateOrderRequest request) {
        // 临时写死会员 id=1；第 20 课从 JWT 认证信息里取当前登录会员
        Long currentMemberId = 1L;
        return orderService.createOrder(currentMemberId, request);
    }

    @GetMapping("/{id}")
    public OrderDetailVO detail(@PathVariable Long id) {
        Long currentMemberId = 1L;            // 临时写死；第 20 课从 JWT 取当前会员
        return orderService.getOrder(currentMemberId, id);
    }
}
```

> 第 20 课会引入 JWT 后把 `currentMemberId` 从 SecurityContext 取出来，杜绝"前端传别人的 memberId"越权。

**用 curl 测试**：

```bash
# 查菜单（假设 DrinkController 已实现 /api/drinks）
curl http://localhost:8080/api/drinks

# 下单
curl -X POST http://localhost:8080/api/orders \
  -H "Content-Type: application/json" \
  -d '{"drinkId":1,"quantity":2}'
```

## 5. Spring 声明式事务 `@Transactional` 原理与失效场景

**原理（面试必考）**：

1. Spring 启动时，对标注 `@Transactional` 的 Bean 生成**代理对象**（有接口用 JDK 代理，默认 Boot 用 CGLIB 子类代理）；
2. 调用方法时，代理先向事务管理器（`PlatformTransactionManager`，Boot 自动配好 `DataSourceTransactionManager`）获取连接并开启事务（底层还是第 13 课的 `setAutoCommit(false)`）；
3. 执行业务方法；
4. 正常返回 → `commit`；抛出匹配回滚规则的异常 → `rollback`；
5. 释放连接回连接池。

**`@Transactional` 常用属性**：

| 属性 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `propagation` | `REQUIRED` | 传播行为：REQUIRED（有事务加入，无则新建）、REQUIRES_NEW（总是新建，原事务挂起）、NESTED、SUPPORTS、NOT_SUPPORTED、MANDATORY、NEVER |
| `isolation` | `DEFAULT`（跟随数据库） | 隔离级别 |
| `timeout` | -1 | 超时秒数，超时自动回滚 |
| `readOnly` | false | 只读事务优化（查库方法可设） |
| **`rollbackFor`** | 仅 `RuntimeException` 和 `Error` | **受检异常默认不回滚！** 写 `rollbackFor = Exception.class` 最保险 |
| `noRollbackFor` | 无 | 某些异常不回滚 |

**`@Transactional` 失效的 7 种经典场景**：

| 失效场景 | 原因 | 修正 |
| :--- | :--- | :--- |
| **同类内部自调用** `this.methodB()` 调 `@Transactional` 的 methodB | 自调用不走代理，事务拦截器根本没执行 | 注入自己/拆到另一个 Bean/用 `TransactionTemplate` |
| 方法不是 `public` | Spring AOP 默认只代理 public 方法（CGLIB 也拦不到 private/final） | 改成 public |
| 类是 `final` 或方法是 `final` | CGLIB 无法代理 final 类/方法 | 去掉 final |
| 异常被 `try-catch` 吞了 | 代理感知不到异常，正常提交 | 别吞；或 catch 后 `TransactionAspectSupport.currentTransactionStatus().setRollbackOnly()` 或重新抛 |
| 抛的是**受检异常**且没写 `rollbackFor` | 默认只回滚 RuntimeException/Error | `@Transactional(rollbackFor = Exception.class)` |
| 多线程/`@Async` 里执行 | 事务绑定在线程的 Connection 上，新线程不在事务里 | 异步方法单独开事务；事务内别开线程 |
| 注解加在接口上而非实现类 | 某些代理模式/配置下不生效 | 加在实现类/public 方法上 |
| 数据库表引擎 MyISAM | 不支持事务 | 确认 InnoDB |
| 异常被 catch 后抛出了不同类异常且不在规则内 | 看异常类型 | 显式 `rollbackFor` |
| 事务方法内调了需要新事务的远程调用耗时太长 | 事务太长 | 外部调用移出事务；或拆两步（先落库再调外部+补偿） |

> **注意**：`@Transactional` 不要加在 Controller 上（事务应限制在 Service 层，越短越好）；只读查询 `@Transactional(readOnly = true)` 可轻微优化；Service 内部调用多个 Mapper 写操作时，务必确认它们在**同一个事务**里，比如 `createOrder` 的扣库存 + 插订单 + 插明细。

## 6. 本课踩坑速查

| 现象 / 坑 | 原因 | 解决 |
| :--- | :--- | :--- |
| 接口返回 400/415 | `@RequestBody` 缺 `Content-Type: application/json`，或 JSON 格式错误 | curl 加 `-H "Content-Type: application/json"`；检查 JSON |
| 返回 405 Method Not Allowed | 用 GET 访问了 `@PostMapping` | 方法对不上；REST 用对 HTTP 方法 |
| 404 Whitelabel Error Page | 路径错误 / Controller 未被扫描 / 多了尾斜杠 / `@RequestMapping` 拼错 | 看启动日志的 RequestMappingHandlerMapping，或开 debug 日志 |
| 请求参数中文乱码 | 表单/URL 编码 | JSON 默认 UTF-8；GET 参数用 URLEncoder；配置 `server.servlet.encoding.charset=UTF-8` |
| 转 JSON 报错 `No serializer found` | 实体没有 getter | 加 getter（或 Lombok @Data），或返回 VO |
| 返回 JSON 无限递归 / StackOverflow | 双向关联实体互相引用 | 返回 DTO/VO 断开；或 `@JsonIgnore` |
| 时间差 8 小时 | 数据库时区/Jackson 时区不一致 | URL `serverTimezone=Asia/Shanghai`；JVM 设 `-Duser.timezone=Asia/Shanghai`；`spring.jackson.time-zone=Asia/Shanghai` |
| 下单后库存扣了但订单没建 / 反之 | 方法没加 `@Transactional` 或自调用失效/异常被吞 | 加在 Service public 方法；检查失效场景 |
| 明明抛了异常但没回滚 | 抛的是受检异常（默认不回滚） | `rollbackFor = Exception.class` |
| 事务里发 MQ/调 AI 接口，响应很慢、连接池耗尽 | 长事务占用连接 | 外部调用移出事务，事务提交后再发 MQ（第 19 课） |
| `LazyInitializationException`（JPA 场景）/ 关联对象 null | 查询没带出关联数据 | MyBatis 用 `<collection>/<association>` 或分步查询组装 VO |

## 7. 本课小结与思考

- 三层架构：Controller（HTTP 边界）→ Service（业务 + 事务）→ Mapper（SQL）；PO/DTO/VO 分离防越权与泄露。
- RESTful：URL 名词 + HTTP 动词 + 状态码；常用注解 `@RestController`、`@RequestMapping`、`@GetMapping/@PostMapping`、`@PathVariable`、`@RequestParam`、`@RequestBody`。
- `@Transactional` 基于代理：开启连接事务 → 执行 → 异常回滚/正常提交；默认只回滚 RuntimeException，**建议统一 `rollbackFor = Exception.class`**；避开自调用/非 public/final/catch 吞异常等失效场景。
- 防超卖用 SQL 条件更新并检查影响行数；状态流转（取消订单）用乐观条件更新 `WHERE status = 'UNPAID'` 防并发重复操作。

**课后思考题**：

1. `@PostMapping("/orders")` 方法返回 `Order` 对象，为什么前端会收到 `password` 之类的敏感字段？怎么防？→ 如果 Order 关联了 Member 且直接序列化全部字段就会泄露；返回专门的 `OrderDetailVO`，只包含前端需要的字段。
2. 如果 `OrderServiceImpl.createOrder()` 内部调用了本类的 `private void audit()`（没事务注解），和调用本类 `public @Transactional void audit()` 事务行为有何不同？→ 私有方法本身不会被代理拦截；即使改成 public 且有 `@Transactional`，自调用 `this.audit()` 也不经过代理，不会开启新事务/任何事务增强。
3. 一个方法执行了：扣库存成功 → 调用第三方支付接口超时抛异常 → 事务回滚。库存扣减会回滚吗？支付接口呢？→ 数据库库存会回滚；第三方 HTTP 请求不会撤销，这就是分布式事务问题（需补偿/对账/幂等），所以外部调用尽量放在事务外或做补偿。
4. 为什么取消订单要用 `UPDATE orders SET status='CANCELLED' WHERE id=? AND status='UNPAID'` 判断影响行数，而不是先 `SELECT` 判断状态再 `UPDATE`？→ 并发下两个请求可能同时读到 UNPAID，都执行更新并回补两次库存；条件更新是原子的，只有一个能成功。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
