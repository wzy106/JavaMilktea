# 第 19 课：RabbitMQ 消息队列

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 18 课：Redis 缓存实战](18-第18课-Redis缓存实战.md) · ➡️ 下一课：[第 20 课：Spring Security 与 JWT](20-第20课-SpringSecurity与JWT.md)

> 🎬 **项目进度**：订单支付成功了，接下来要干三件事：给会员发优惠券、加积分、通知店员打小票。如果全都塞在支付接口里同步做：一个接口要等十几秒、任意一个步骤失败还会影响支付主流程。用 RabbitMQ 把它们变成"支付成功后发一条消息，三个消费者各自异步处理"。
>
> 🎯 **本课目标**：理解消息队列的三大价值与 RabbitMQ 的核心模型（Exchange/Queue/Binding/Consumer）；用 Docker 启动 RabbitMQ 与 Spring AMQP 集成；实现交换机/队列/绑定、生产者发送、`@RabbitListener` 消费；理解手动 ACK、消息持久化、死信队列、消息幂等；对比 `@Async` 与 MQ 的选型。

## 1. 为什么需要消息队列（MQ）？

| 价值 | 解释 | 奶茶星球场景 |
| :--- | :--- | :--- |
| **异步提速** | 主流程只做核心操作，耗时/非关键步骤扔给 MQ 异步处理，接口立刻返回 | 支付接口更新订单状态后立即返回，发券/加积分/打小票后台慢慢做 |
| **业务解耦** | 生产者只管发消息，不知道也不关心谁在消费；新增消费者不用改支付代码 | 以后新增"发短信通知"、"推送积分到外部系统"，只加一个消费者 |
| **流量削峰** | 突发流量先进入队列积压，消费端按自己的处理能力匀速消费，保护下游（数据库/第三方接口） | 秒杀下单请求先写 MQ 排队，再用有限速率创建订单 |
| **广播/ Event 分发** | 一个事件多方关心，天然适合"领域事件"架构 | "订单已支付"事件 → 发券、积分、打票、销量统计同时消费 |

**引入 MQ 的代价（面试也要能说）**：系统复杂度上升；**最终一致性**（不是立刻生效）；消息丢失/重复/乱序问题要处理；需要额外运维 RabbitMQ 集群。

## 2. RabbitMQ 核心模型

```text
┌──────────┐       ┌────────────────────── Broker ─────────────────────┐       ┌──────────┐
│ Producer │──▶ Exchange ──(Binding + Routing Key)──▶ Queue ──▶ Consumer │       │ Consumer │
│ 生产者   │       │ 交换机（负责路由）        队列（存消息）  消费者  │       │          │
└──────────┘       └──────────────────────────────────────────────────┘       └──────────┘
```

**必须搞清的四个概念**：

| 概念 | 作用 | 类比 |
| :--- | :--- | :--- |
| **Producer** | 发送消息的应用（我们的 Java 订单服务） | 寄件人 |
| **Exchange（交换机）** | 接收生产者消息，按类型和 Routing Key 决定投递到哪些队列 | 邮局分拣中心 |
| **Queue（队列）** | 存储消息的缓冲区，消费者从这里取 | 收件人的信箱 |
| **Consumer** | 从队列拉取/接收消息处理的应用 | 收件人 |
| **Binding（绑定）** | Exchange 和 Queue 之间的规则（通常带 routing key） | 分拣规则 |
| **Routing Key** | 生产者发消息时带的路由键 | 快递单上的地址 |
| **Virtual Host** | 逻辑隔离的命名空间（默认 `/`） | 小区划分 |

**四种 Exchange 类型**：

| 类型 | 路由规则 | 项目用途 |
| :--- | :--- | :--- |
| **Direct**（直连） | routing key 完全匹配 binding key | 按事件类型精确投递 |
| **Topic**（主题） | 通配符匹配：`*` 匹配一个词，`#` 匹配零或多个词 | **项目采用**：`order.paid`、`order.*`、`order.#` |
| **Fanout**（扇出/广播） | 忽略 routing key，发给所有绑定队列 | 广播通知/缓存同步 |
| **Headers** | 按消息头匹配 | 很少用 |

**默认交换机（Default Exchange）**：名称为空字符串 `""`，每个队列都自动以队列名绑定到它；`convertAndSend("email.queue", msg)` 这种只传队列名的写法就是走默认交换机，routing key 等于队列名 —— 简单但耦合了队列名，项目里用 Topic 交换机更规范。

**重点：消息什么时候会丢？可靠性三段式**：

```text
生产者 ──①──▶ Exchange ──②──▶ Queue ──③──▶ 消费者
```

| 环节 | 可能丢消息 | 解决方案 |
| :--- | :--- | :--- |
| ① 生产者 → 交换机 | 网络问题 / 交换机不存在 | **Publisher Confirm**（异步确认机制）+ 失败重试；开启 `mandatory`/`returns` 处理"到交换机但没进队列" |
| ② 交换机 → 队列 / 队列本身 | 队列不存在、rabbit 重启丢队列/消息、消息未持久化 | 交换机/队列 `durable=true`、消息持久化 `deliveryMode=PERSISTENT`；**手动 ACK**（下面③） |
| ③ 队列 → 消费者 | 自动 ACK 下消费者刚拿到消息就宕机 | **手动 ACK**：处理成功 `basicAck`，失败 `basicNack` 不重回队列 → 进**死信队列**重试/告警 |
| 消费处理本身 | 处理失败/异常、重复投递 | 重试机制 + **死信队列** + **消费幂等** |

## 3. Docker 启动 RabbitMQ 与 Spring Boot 配置

```bash
docker run -d --name rabbitmq-for-java \
  -p 5672:5672 \
  -p 15672:15672 \
  -e RABBITMQ_DEFAULT_USER=admin \
  -e RABBITMQ_DEFAULT_PASS=admin123 \
  rabbitmq:3-management
```

- `5672`：AMQP 协议端口（程序连接用）；`15672`：Web 管理后台（浏览器访问 `http://localhost:15672`，默认账号 guest/guest，上面用环境变量创建了 admin/admin123）；
- 等待启动（约 10 秒）；验证：`docker logs rabbitmq-for-java` 出现 `Server startup complete`。

**Maven 依赖**：

```xml
<dependency>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-amqp</artifactId>
</dependency>
```

**配置 `application.yml`**：

```yaml
spring:
  rabbitmq:
    host: localhost
    port: 5672
    username: admin
    password: admin123
    virtual-host: /
    # 生产者可靠性：开启 Confirm 和 Returns
    publisher-confirm-type: correlated      # 生产者→交换机 确认（异步回调）
    publisher-returns: true                 # 交换机找不到队列时退回消息
    template:
      mandatory: true                       # 配合 returns：路由失败时触发返回回调而不是静默丢弃
    listener:
      simple:
        acknowledge-mode: manual            # 手动 ACK（默认 auto：方法一返回就自动确认）
        prefetch: 10                        # 每个消费者最多同时持有多少条未确认消息（限流/公平分发）
        retry:
          enabled: false                    # 手动 ACK 模式下手动控制重试/死信，先关闭自动重试避免冲突
```

**`MessageConverter` 配置（对象 ↔ JSON）**：

Spring AMQP 默认用 JDK 序列化（`SimpleMessageConverter`）把对象转成 `\xac\xed...` 二进制，**其他语言不可读、类版本变化/反序列化有安全风险**。生产必须配置 **`Jackson2JsonMessageConverter`**：

```java
@Configuration
public class RabbitConfig {

    public static final String ORDER_EXCHANGE = "milktea.order.exchange";
    public static final String COUPON_QUEUE = "milktea.coupon.queue";
    public static final String POINTS_QUEUE = "milktea.points.queue";
    // 注：当前项目已移除打印小票队列（无消费者导致消息堆积）；下面保留 PRINT_QUEUE 仅作教学示例
    public static final String PRINT_QUEUE = "milktea.print.queue";
    public static final String ORDER_PAID_ROUTING_KEY = "order.paid";

    // 死信交换机与队列（失败消息最终去处）
    public static final String ORDER_DLX = "milktea.order.dlx";
    public static final String ORDER_DLQ = "milktea.order.dlq";

    /** 用 JSON 代替 Java 序列化，消息可读、跨语言、安全 */
    @Bean
    public MessageConverter jacksonMessageConverter() {
        return new Jackson2JsonMessageConverter();
    }

    /** 主题交换机：按 routing key 模式路由（order.paid / order.cancelled ...） */
    @Bean
    public TopicExchange orderExchange() {
        return ExchangeBuilder.topicExchange(ORDER_EXCHANGE).durable(true).build();
    }

    /** 三个业务队列：持久化 + 绑定死信交换机（消息被拒绝/过期后进入死信队列） */
    @Bean
    public Queue couponQueue() {
        return QueueBuilder.durable(COUPON_QUEUE)
                .deadLetterExchange(ORDER_DLX)
                .deadLetterRoutingKey("dlq.coupon")
                .build();
    }

    @Bean
    public Queue pointsQueue() {
        return QueueBuilder.durable(POINTS_QUEUE)
                .deadLetterExchange(ORDER_DLX)
                .deadLetterRoutingKey("dlq.points")
                .build();
    }

    @Bean
    public Queue printQueue() {
        return QueueBuilder.durable(PRINT_QUEUE)
                .deadLetterExchange(ORDER_DLX)
                .deadLetterRoutingKey("dlq.print")
                .build();
    }

    @Bean
    public Binding couponBinding() {
        return BindingBuilder.bind(couponQueue()).to(orderExchange()).with("order.paid");
    }

    @Bean
    public Binding pointsBinding() {
        return BindingBuilder.bind(pointsQueue()).to(orderExchange()).with("order.paid");
    }

    @Bean
    public Binding printBinding() {
        return BindingBuilder.bind(printQueue()).to(orderExchange()).with("order.paid");
    }

    /** 死信交换机 + 死信队列 */
    @Bean
    public DirectExchange orderDlx() {
        return ExchangeBuilder.directExchange(ORDER_DLX).durable(true).build();
    }

    @Bean
    public Queue orderDlq() {
        return QueueBuilder.durable(ORDER_DLQ).build();
    }

    @Bean
    public Binding couponDlqBinding() {
        return BindingBuilder.bind(orderDlq()).to(orderDlx()).with("dlq.coupon");
    }

    @Bean
    public Binding pointsDlqBinding() {
        return BindingBuilder.bind(orderDlq()).to(orderDlx()).with("dlq.points");
    }

    @Bean
    public Binding printDlqBinding() {
        return BindingBuilder.bind(orderDlq()).to(orderDlx()).with("dlq.print");
    }
}
```

> **声明 Bean 后什么时候真正创建队列？** `RabbitAdmin`（Boot 自动配置）会在**第一次建立连接时**自动声明这些 Exchange/Queue/Binding 到 Broker（前提是 Broker 上不存在；属性不同会报 `PRECONDITION_FAILED`，开发时可先在管理后台删掉旧队列）。也可以通过管理后台手动创建对照学习。

## 4. 消息 DTO、生产者、消费者代码

**事件消息对象**（跨进程的契约，字段用包装类型、有默认构造/Jackson 可反序列化）：

```java
package com.milktea.planet.mq.message;

public class OrderPaidMessage {
    private String messageId;       // 全局唯一消息 ID，用于消费幂等
    private Long orderId;
    private String orderNo;
    private Long memberId;
    private Long totalCents;
    private String paidAt;

    public OrderPaidMessage() {}
    // getter / setter / 构造器略（或用 Lombok @Data + @NoArgsConstructor + @AllArgsConstructor）
}
```

**生产者（发送消息）**：

```java
package com.milktea.planet.service.impl;

@Service
public class OrderPayServiceImpl implements OrderPayService {

    private final OrderMapper orderMapper;
    private final RabbitTemplate rabbitTemplate;

    // 构造器注入...

    /**
     * 支付回调：1) 数据库事务更新订单状态；2) 事务提交后发 MQ 消息
     * 简化：用 TransactionSynchronizationManager 或把发消息放到另一个方法在事务后调用
     */
    @Transactional(rollbackFor = Exception.class)
    public void markPaid(Long orderId) {
        // OrderMapper 新增方法：UPDATE orders SET status='PAID', paid_at=NOW() WHERE id=#{id} AND status='UNPAID'
        int affected = orderMapper.updateStatusPaid(orderId);
        if (affected == 0) {
            throw new BusinessException(409, "订单不存在或状态不允许支付");
        }
        // 注意：如果此时事务还没提交就发 MQ，消费者可能查到订单还是 UNPAID（幻读/脏读问题）
        // 简化演示：注册事务提交后回调，提交成功再发消息
        Order order = orderMapper.selectOrderById(orderId);
        OrderPaidMessage msg = new OrderPaidMessage();
        msg.setMessageId(java.util.UUID.randomUUID().toString());
        msg.setOrderId(order.getId());
        msg.setOrderNo(order.getOrderNo());
        msg.setMemberId(order.getMemberId());
        msg.setTotalCents(order.getTotalCents());
        msg.setPaidAt(java.time.LocalDateTime.now().toString());

        org.springframework.transaction.support.TransactionSynchronizationManager.registerSynchronization(
            new org.springframework.transaction.support.TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    sendOrderPaidEvent(msg);
                }
            });
    }

    public void sendOrderPaidEvent(OrderPaidMessage msg) {
        rabbitTemplate.convertAndSend(
                RabbitConfig.ORDER_EXCHANGE,
                RabbitConfig.ORDER_PAID_ROUTING_KEY,
                msg,
                message -> {
                    // 确保消息持久化（deliveryMode=2），Broker 重启不丢消息
                    message.getMessageProperties().setDeliveryMode(MessageDeliveryMode.PERSISTENT);
                    message.getMessageProperties().setMessageId(msg.getMessageId());
                    return message;
                });
        System.out.println("已发送订单支付成功消息：" + msg.getMessageId());
    }
}
```

> **为什么要在事务提交后再发消息？** 如果事务内发消息，MQ 消费者处理很快，可能去查数据库时订单状态还没提交（甚至事务回滚了但消息已经发出，消费者处理了一个不存在的"已支付订单"）。`afterCommit` 回调保证只有数据库真正提交后才发消息。代价是"提交成功但发消息失败"的小窗口 —— 可用**本地消息表（Outbox）+ 定时任务补偿**或事务消息解决（模块六的进阶话题）。

**消费者（手动 ACK + 幂等 + 失败进死信）**：

```java
package com.milktea.planet.mq.consumer;

import com.milktea.planet.mq.RabbitConfig;
import com.milktea.planet.mq.message.OrderPaidMessage;
import com.rabbitmq.client.Channel;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.amqp.support.AmqpHeaders;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.messaging.handler.annotation.Header;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.time.Duration;

@Component
public class CouponConsumer {

    private static final Logger log = LoggerFactory.getLogger(CouponConsumer.class);

    private final StringRedisTemplate redis;
    private final CouponService couponService;

    public CouponConsumer(StringRedisTemplate redis, CouponService couponService) {
        this.redis = redis;
        this.couponService = couponService;
    }

    @RabbitListener(queues = RabbitConfig.COUPON_QUEUE)
    public void onOrderPaid(OrderPaidMessage msg,
                            Channel channel,
                            @Header(AmqpHeaders.DELIVERY_TAG) long deliveryTag) throws IOException {
        String idempotentKey = "mq:consumed:coupon:" + msg.getMessageId();
        try {
            // 1. 消费幂等：MQ 是至少一次投递，可能重复，必须保证同一消息只处理一次
            Boolean firstTime = redis.opsForValue().setIfAbsent(idempotentKey, "1", Duration.ofHours(24));
            if (!Boolean.TRUE.equals(firstTime)) {
                log.info("重复消息，忽略：{}", msg.getMessageId());
                channel.basicAck(deliveryTag, false);
                return;
            }

            // 2. 业务处理：给会员发券（可能成功、也可能因业务原因失败）
            couponService.issuePaidOrderCoupon(msg.getMemberId(), msg.getOrderId(), msg.getTotalCents());
            log.info("发券成功，订单 {} 会员 {}", msg.getOrderNo(), msg.getMemberId());

            // 3. 成功手动 ACK（multiple=false：只确认这一条）
            channel.basicAck(deliveryTag, false);

        } catch (Exception e) {
            log.error("发券处理失败，messageId={}，转入死信队列", msg != null ? msg.getMessageId() : "null", e);
            // 处理失败：撤销幂等标记，否则消息重投/人工重放时会被误判为“已消费”而跳过
            redis.delete(idempotentKey);
            // 4. 失败 NACK，且 requeue=false：不重新放回原队列（否则可能无限循环），路由到死信交换机
            channel.basicNack(deliveryTag, false, false);
        }
    }
}
```

**打印小票消费者**（`@RabbitListener(queues = PRINT_QUEUE)`）和**积分消费者**（`POINTS_QUEUE`）结构相同：积分消费者在事务里给 `members.points` 加积分并记录积分流水；打印消费者模拟调用打印机 SDK（失败抛异常进死信）。

> 注（2026-12-31）：当前项目已移除 `milktea.print.queue` 及绑定（无消费者），上段打印消费者仅作教学示例；积分/优惠券消费者已改为同事务内用 DB 唯一索引保证幂等，不再把 Redis 去重放在关键路径。

> **`CouponService.issuePaidOrderCoupon` 的示意实现**（体会"数据库唯一索引兜底幂等"）：
>
> ```java
> @Service
> public class CouponServiceImpl implements CouponService {
>     private final CouponMapper couponMapper;
>     public CouponServiceImpl(CouponMapper couponMapper) { this.couponMapper = couponMapper; }
>
>     @Override
>     @Transactional(rollbackFor = Exception.class)
>     public void issuePaidOrderCoupon(Long memberId, Long orderId, Long totalCents) {
>         // coupons 表有唯一索引 uk_coupon_member_order (member_id, order_id, type)
>         // INSERT IGNORE 或捕获 DuplicateKeyException：重复消费时不报错也不重复发券
>         couponMapper.insertIgnore(memberId, orderId, "PAID_GIFT", totalCents >= 3000 ? 500 : 300);
>     }
> }
> ```

**管理后台怎么看**：登录 `http://localhost:15672` → Queues → 能看到 `milktea.coupon.queue` 等队列；消息接入/离开速率、未确认消息数、手动 Get Messages 查看消息体（JSON），Bindings 看路由关系。排查路由问题时，在 Exchanges → Publish message 手动发一条测试。

## 5. 生产者可靠性、死信队列与消息幂等深入

**（1）Publisher Confirm / Returns 回调**：

```java
@Component
public class RabbitConfirmCallback implements RabbitTemplate.ConfirmCallback, RabbitTemplate.ReturnsCallback {

    private final RabbitTemplate rabbitTemplate;

    public RabbitConfirmCallback(RabbitTemplate rabbitTemplate) {
        this.rabbitTemplate = rabbitTemplate;
        rabbitTemplate.setConfirmCallback(this);     // 消息到达交换机时回调 ack=true/false
        rabbitTemplate.setReturnsCallback(this);     // 消息到交换机但路由不到队列时回调
    }

    @Override
    public void confirm(CorrelationData correlationData, boolean ack, String cause) {
        if (!ack) {
            // 交换机没收到：需要记录并重试（本地重试表/定时任务补偿）
            log.error("消息发送到交换机失败：correlationData={}, cause={}", correlationData, cause);
        }
    }

    @Override
    public void returnedMessage(ReturnedMessage returned) {
        log.error("消息未路由到任何队列：exchange={}, routingKey={}, replyCode={}, replyText={}, body={}",
                returned.getExchange(), returned.getRoutingKey(),
                returned.getReplyCode(), returned.getReplyText(), returned.getMessage());
    }
}
```

发送时带 `CorrelationData` 关联消息 ID：`rabbitTemplate.convertAndSend(exchange, key, msg, new CorrelationData(msg.getMessageId()))`。更可靠的方案：**本地消息表（Outbox）**——业务数据与待发消息在**同一个数据库事务**里插入 `outbox_message` 表，再由定时任务扫描发送并确认，彻底解决"数据库提交成功但消息没发出去"的问题。

**（2）死信队列（DLX, Dead-Letter Exchange）**：消息满足以下任意条件会变成死信并被路由到死信交换机：

1. 消费者 `basicNack/basicReject` 且 `requeue=false`；
2. 消息 TTL 过期（队列设置了 `x-message-ttl` 或消息设置了过期时间）；
3. 队列达到最大长度（`x-max-length`）后溢出的消息。

死信队列用于：**保存失败消息、人工排查、告警、延迟重试**（比如给死信队列配 TTL，让消息过期后再回到业务交换机，实现"延迟 N 秒重试"；RabbitMQ 官方有延迟消息插件 `rabbitmq_delayed_message_exchange`，也可用 TTL+DLX 模拟）。

**（3）消息幂等**：RabbitMQ 是 **at-least-once（至少一次）**，网络抖动/消费者 ACK 丢失都可能重投。消费端必须幂等：

- **唯一约束兜底**：如优惠券表 `(member_id, order_id, coupon_type)` 唯一索引；积分流水表 `message_id` 唯一索引 —— 插入冲突就当作已处理；
- **Redis 去重**：`setIfAbsent("consumed:" + messageId)`；
- **状态机判断**：订单状态已经是 PAID 就不再处理；最好不要用"先查后插"，并发下会重复，靠唯一索引兜底最硬。

**（4）消息顺序**：RabbitMQ 只保证单队列单消费者顺序消费有序；多个消费者竞争同一队列时无序。如果业务要求同一订单的事件顺序，可以用订单 ID 哈希路由到特定队列/单个消费者，或按业务状态机容忍乱序（如只处理"从 UNPAID→PAID"）。

**（5）`@RabbitListener` 方法参数**：`Message`、`Channel`、`@Header(AmqpHeaders.DELIVERY_TAG)`、`@Payload` 消息体对象（配合 `Jackson2JsonMessageConverter` 反序列化）。

## 6. `@Async` vs MQ：企业里怎么选？

| 维度 | `@Async`（第 22 课会用到） | RabbitMQ |
| :--- | :--- | :--- |
| 本质 | 进程内线程池异步执行 | 独立中间件的消息队列 |
| 持久性 | 内存中的任务，进程重启/崩溃**任务丢失** | 持久化到磁盘，Broker 重启不丢 |
| 重试/可靠性 | 需自己写（定时任务扫描失败表） | ACK、死信队列、重试机制成熟 |
| 跨服务 / 解耦 | 不能跨服务；调用方必须知道被调方法 | 可跨服务、跨语言；天然发布订阅 |
| 削峰 | 内存队列无界会 OOM，有界会拒绝 | 队列可堆积百万消息（视内存/磁盘） |
| 延迟/复杂度 | 轻量、简单、延迟低 | 需运维 RabbitMQ；链路多一跳 |
| 选型 | **非核心、可丢、单机内**的耗时任务（写操作日志、异步导出、发送非关键通知） | **核心业务、不可丢、跨服务/多消费方**（支付后发券积分、订单超时关闭、秒杀削峰） |

本项目的选择：支付成功发券/积分/小票 → **MQ**（核心 + 多消费方 + 要可靠）；某些次要通知如"老板日报表生成完成提醒" → `@Async` 即可。

## 7. 踩坑速查

| 现象 / 报错 | 原因 | 解决 |
| :--- | :--- | :--- |
| `Connection refused` | RabbitMQ 没启动 / 端口 5672 不对 | `docker ps`、看容器日志等启动完成；host 用 `localhost`，容器内用服务名 |
| 管理后台 15672 打不开 | 用了不带 management 的镜像 / 端口没映射 | 用 `rabbitmq:3-management`；映射 15672 |
| `ACCESS_REFUSED - Login was refused ... user 'guest'` | guest 只允许 localhost 登录（容器内 localhost 不等于宿主机） | 创建自定义用户（如上面的 admin）或配置 `RABBITMQ_DEFAULT_USER` |
| `NOT_FOUND - no queue 'xxx' in vhost '/'` | 队列没声明/Binding 没生效/名字拼错/消费者在队列声明前启动 | 确保 RabbitConfig Bean 被扫描；管理后台确认队列存在；检查 routing key |
| 消息发送了但消费者没收到 | routing key 不匹配 binding；交换机类型不对；消息进了别的队列 | 看管理后台 Exchange 的 Bindings 和 Queue 消息数；开 `spring.rabbitmq.template.mandatory=true` + returns 日志 |
| 消息是乱码二进制 / 消费者反序列化失败 | 用了默认 `SimpleMessageConverter` 的 Java 序列化，或生产/消费端 JSON 字段不一致 | 两边都配 `Jackson2JsonMessageConverter` Bean；DTO 有默认构造 + getter/setter；字段名对齐 |
| 消费者启动报 `PRECONDITION_FAILED - inequivalent arg for queue` | 队列已存在，但新声明的属性（durable/参数）与旧队列不一致 | 删除重建队列（改名为 v2 更安全，不丢线上数据的话先用新队列名） |
| 消息重复消费 | ACK 丢失/消费者超时导致重投 | 消费端幂等（DB 唯一索引 + 与业务写同事务；旧示例的 Redis 去重易因异常丢消息，已移除） |
| 消费失败无限重试刷屏 | 默认/手动处理不当导致 requeue=true 死循环 | 手动 ACK + `basicNack(requeue=false)` 进死信；加最大重试次数 |
| 自动 ACK 下消费者宕机丢消息 | 默认 acknowledge-mode=auto：方法返回即确认 | `acknowledge-mode=manual` + 成功后 basicAck |
| 事务里发消息但消费者查不到数据 | 事务还没提交消息就发出去了 | 事务提交后发（afterCommit / 本地消息表） |
| 消费者处理慢、队列堆积内存告警 | prefetch 太大/并发不足/下游慢 | 调 prefetch、加消费者实例、优化消费逻辑；监控队列长度告警 |
| 消费者里用了 `@Transactional` 但异常被 catch 没回滚 | 同第 16 课事务失效 | 抛出让代理感知，ACK 放在事务外/成功后 |

## 8. 本课小结与思考

- MQ 三大价值：异步提速、业务解耦、流量削峰；代价是复杂度与最终一致性。
- RabbitMQ 模型：Producer → Exchange（direct/topic/fanout/headers）→ Binding + Routing Key → Queue → Consumer；默认交换机用队列名作 routing key。
- Spring AMQP：`RabbitTemplate.convertAndSend` 发送；`@RabbitListener(queues=...)` 消费；`Jackson2JsonMessageConverter` 走 JSON；`QueueBuilder`/`ExchangeBuilder`/`BindingBuilder` 声明持久化队列/交换机/绑定。
- 可靠性三段：生产者 Confirm + Returns（或本地消息表）；Exchange/Queue 持久化 + 消息持久化；消费者手动 ACK + 失败 Nack 进死信 + 幂等。
- `@Async` 适合单机非核心可丢任务；MQ 适合核心业务、跨服务、多消费方、要可靠和削峰。

**课后思考题**：

1. 一个 Topic 交换机，队列 Q1 绑定 `order.*`，Q2 绑定 `order.#`，发送 routing key 为 `order.paid` 的消息会到哪些队列？routing key `order.paid.vip` 呢？→ `order.*` 匹配一个词：`order.paid` 到 Q1、Q2；`order.paid.vip` 不匹配 Q1，匹配 Q2（`#` 匹配多个词）。
2. 消费者方法里抛出异常，但配置是手动 ACK 且没有 catch，会发生什么？→ 不会自动 ACK，消息处于 Unacked 状态；连接断开后消息会重新入队（Redelivered），可能无限重复；需要在消费者里捕获异常并 basicNack(requeue=false) 进死信。
3. 为什么必须做消费幂等？举一个本项目里"不幂等会出事"的例子。→ 重复消费"发券"消息会导致同一订单发两张券，造成资损；用 `(member_id, order_id, 券类型)` 唯一索引或 Redis messageId 去重。
4. 订单支付成功后，先用 `@Transactional` 更新订单，再直接在同一方法里 `convertAndSend`，可能有什么问题？→ 消息可能在事务提交前被消费（数据不一致），或事务回滚后消息已经发出；应在事务提交后发送（afterCommit）或使用本地消息表。
5. 生产者怎么知道消息有没有成功到达 RabbitMQ？→ 开启 `publisher-confirm-type=correlated` 并设置 `ConfirmCallback`，Broker 会异步回调 ack=true/false；再配合 `publisher-returns` + `mandatory` 处理路由失败。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
