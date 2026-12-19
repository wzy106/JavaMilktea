# 第 18 课：Redis 缓存实战

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 17 课：统一响应、参数校验与全局异常处理](17-第17课-统一响应参数校验与全局异常.md) · ➡️ 下一课：[第 19 课：RabbitMQ 消息队列](19-第19课-RabbitMQ消息队列.md)

> 🎬 **项目进度**：午休高峰期，奶茶星球首页菜单接口被刷爆了 —— 每秒几千次请求全部打到 MySQL，数据库 CPU 飙红。可菜单数据一分钟也就改一次，干嘛每次都要查库？把菜单放进 Redis：**第一次查库后缓存，后面的请求直接内存返回**；顺便解决缓存穿透、击穿、雪崩三大经典问题。
>
> 🎯 **本课目标**：理解 Redis 为什么快、有哪些数据类型与淘汰策略；用 Docker 启动 Redis 并接入 Spring Boot；手写 Cache-Aside 读写流程（含空值缓存、互斥锁重建、TTL 随机化）；理解"先更新数据库再删除缓存"的一致性逻辑；知道缓存与数据库的边界（库存不能只靠普通缓存）。

## 1. 为什么需要缓存？Redis 为什么快？

**一句话**：缓存就是用**更快的存储介质（内存）**存一份**热点数据的副本**，让大部分读请求不碰慢存储（磁盘数据库），同时给后端数据库"挡子弹"。

| 对比 | MySQL（磁盘） | Redis（内存） |
| :--- | :--- | :--- |
| 数据位置 | 磁盘文件（B+ 树索引，仍要 IO） | 内存 |
| 单次读延迟 | 毫秒级（SSD 0.1~1ms 起，复杂查询更久） | 微秒~亚毫秒级（本地/内网 RTT ~0.1ms） |
| 并发能力 | 连接数有限、行锁竞争、CPU 解析 SQL | 单机轻松扛 10 万级 QPS |
| 数据可靠性 | ACID 事务、持久化完善 | 内存易失（虽有 RDB/AOF 持久化），适合缓存/临时状态 |

**Redis 为什么这么快？**

1. **纯内存操作**：没有磁盘 IO；
2. **命令执行单线程模型**：Redis 的核心命令处理是单线程事件循环（避免加锁和线程上下文切换，天然原子）；
   - 注意：**Redis 6.0+ 引入了多线程处理网络 IO（读写 socket 与协议解析）**，但命令执行仍然是单线程；
3. **高效数据结构**：动态字符串 SDS、哈希表 + 渐进式 rehash、跳表（ZSet）、压缩列表/listpack、整数集合 intset、quicklist；
4. **IO 多路复用**（epoll/kqueue）：单线程管理海量连接；
5. **自定义协议 RESP**：简单、解析快（文本协议，定位简单）。

> **单线程的代价提醒**：任何一条慢命令（`KEYS *`、大 Key `HGETALL` 百万字段、`FLUSHALL`）都会阻塞所有请求。生产禁用 `KEYS *`，用 `SCAN` 游标遍历；大 Key 拆分。

## 2. Redis 核心数据类型与适用场景

| 类型 | 结构 | 项目中的用法 | 常用命令 |
| :--- | :--- | :--- | :--- |
| **String** | 键 → 字符串/二进制（最大 512MB） | 缓存 JSON、验证码、计数器、分布式锁 | `SET key value EX 30 NX`、`GET`、`INCR`、`SETNX`、`DEL`、`TTL` |
| **Hash** | 键 → 字段 → 值 | 存对象字段（如用户会话信息），可局部更新 | `HSET`、`HGET`、`HGETALL`、`HINCRBY` |
| **List** | 双向链表（新版本 quicklist），有序可重复 | 简单队列、最新消息列表 | `LPUSH`、`RPOP`、`LRANGE`、`BLPOP` |
| **Set** | 无序唯一集合 | 去重、抽奖、共同关注 | `SADD`、`SISMEMBER`、`SMEMBERS`、`SINTER` |
| **ZSet（Sorted Set）** | 唯一成员 + 分数，按分数排序（跳表） | **热销榜**、排行榜、延迟队列 | `ZINCRBY`、`ZREVRANGE`、`ZSCORE`、`ZRANK` |
| 其他 | Bitmap（签到）、HyperLogLog（UV 基数）、GEO（附近门店）、Stream（消息流） | 按需了解 | — |

**过期与淘汰策略**：

- **过期删除**：惰性删除（访问时检查是否过期）+ 定期删除（周期抽样扫过期 key）；
- **内存淘汰**（内存达到 `maxmemory` 时）：
  - `noeviction`（默认）：写命令直接报错 —— 做缓存必须改；
  - `allkeys-lru`：淘汰最久未使用的任意 key（**纯缓存系统常用**）；
  - `allkeys-lfu`：淘汰访问频率最低的（Redis 4.0+，更符合热点数据分布）；
  - `volatile-lru/lfu/ttl`：只淘汰设置了过期时间的 key；
  - `allkeys-random` / `volatile-random`：随机淘汰；
- 配置示例：`maxmemory 512mb` + `maxmemory-policy allkeys-lfu`。

## 3. 启动 Redis 与 Spring Boot 接入

**Docker 启动**：

```bash
docker run -d --name redis-for-java \
  -p 6379:6379 \
  -v redis-milktea-data:/data \
  redis:7.0 redis-server --appendonly yes --maxmemory 512mb --maxmemory-policy allkeys-lfu
```

- `--appendonly yes` 开启 AOF 持久化（可选）；
- 验证：`docker exec -it redis-for-java redis-cli ping` → `PONG`；
- 实践命令：`SET menu:1 '{"id":1}' EX 1800`、`GET menu:1`、`TTL menu:1`、`DEL menu:1`、`ZINCRBY hot:drinks 1 波霸奶茶`、`ZREVRANGE hot:drinks 0 2 WITHSCORES`。

**Maven 依赖**：

```xml
<dependency>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-data-redis</artifactId>
</dependency>
<!-- Lettuce 是 Boot 默认 Redis 客户端（基于 Netty，线程安全，可共享一个连接），无需单独配置 -->
```

**配置（Spring Boot 3：`spring.data.redis.*`；Boot 2 是 `spring.redis.*`）**：

```yaml
spring:
  data:
    redis:
      host: localhost
      port: 6379
      # password:            # 未设置密码就不写
      database: 0            # 默认 0 号库
      timeout: 3s            # 命令超时
      lettuce:
        pool:
          max-active: 16
          max-idle: 8
          min-idle: 2
```

**`StringRedisTemplate` vs `RedisTemplate`**：

| 模板 | 序列化方式 | 特点 |
| :--- | :--- | :--- |
| `RedisTemplate<Object,Object>`（默认） | JDK 序列化（JdkSerializationRedisSerializer） | 存进去的是二进制字节（`\xac\xed...`），`redis-cli` 看不懂，跨语言不可读，不推荐直接用 |
| **`StringRedisTemplate`** | Key 和 Value 都用 String 序列化 | 存 JSON 字符串，**可读、跨语言（Python AI 服务也能读）**，推荐配合 Jackson 手动序列化对象 |
| 自定义 `RedisTemplate<String,Object>` | `GenericJackson2JsonRedisSerializer` | 自动 JSON 序列化，但会在 JSON 里写 `@class` 类型信息，**开启默认类型机制有反序列化安全风险**（不要反序列化不可信数据），需谨慎 |

**项目采用"`StringRedisTemplate` + Jackson `ObjectMapper` 显式转换"**（最透明可控）：

```java
@Configuration
public class RedisConfig {
    @Bean
    public StringRedisTemplate stringRedisTemplate(RedisConnectionFactory factory) {
        return new StringRedisTemplate(factory);   // Boot 其实已自动配置，可省略；这里显式声明便于理解
    }
}
```

## 4. 缓存模式：Cache-Aside（旁路缓存）

**读流程（读时懒加载）**：

```text
        ┌──────────────┐ 命中 ──▶ 返回缓存数据（反序列化）
请求 ──▶ │  Redis 查缓存 │
        └──────┬───────┘
               │ 未命中
               ▼
        ┌──────────────┐
        │  MySQL 查库  │
        └──────┬───────┘
               ├─ 不存在 ──▶ 缓存空值（短 TTL，防穿透）──▶ 返回 404
               └─ 存在 ──▶ 写回 Redis（设置 TTL）──▶ 返回数据
```

**写流程（更新时删缓存）**：

```text
修改饮品价格：
  UPDATE MySQL drinks SET price_cents = ? WHERE id = ?   （先更新数据库）
  DEL Redis 缓存 key                                       （再删除缓存）
下次读请求 -> 缓存未命中 -> 从数据库加载最新数据 -> 回填缓存
```

**为什么是"更新数据库 + 删除缓存"，而不是"更新数据库 + 更新缓存"？**

- 更新缓存需要额外计算（复杂查询/聚合结果），可能白算（写多读少）；
- **并发更新时可能乱序**：请求 A 把缓存更新成 10 元，请求 B 晚一点更新成 12 元，但网络顺序导致缓存最终是 10 元，与数据库 12 元不一致；
- 删除缓存是惰性的：下次读才回填最新值，天然避免并发更新覆盖问题（仍有极小窗口，下面分析）。

**"先删缓存再更新数据库"为什么不好？** 经典反例：

```text
初始缓存 = 15 元，数据库 = 15 元
线程 A（写）：删缓存
线程 B（读）：缓存未命中 -> 查到数据库旧值 15 元 -> （还没写回缓存）
线程 A（写）：更新数据库 = 12 元
线程 B（读）：把旧值 15 元写回缓存  ← 缓存与数据库长期不一致！
```

所以采用**先更新数据库、再删缓存**：

```text
初始缓存 = 15 元，数据库 = 15 元
线程 A（写）：更新数据库 = 12 元
线程 B（读）：缓存命中旧值 15 元（短暂不一致，可接受）
线程 A（写）：删除缓存
线程 B（读）：缓存未命中 -> 读数据库 12 元 -> 回填 12 元
```

仍然存在的**极小不一致窗口**：读线程在缓存失效后读到旧库值（A 更新前），A 更新数据库并删缓存后，读线程才把旧值写回缓存。概率极低（要求读比写慢很多且恰好错位），缓解手段：

1. **给缓存设置合理 TTL**（最终一致兜底，本项目采用）；
2. **延迟双删**：更新数据库后删一次缓存，延迟几百毫秒再删一次（异步）；
3. **订阅 MySQL binlog（Canal/Debezium）异步删缓存**（大厂常用，解耦且可靠）；
4. 强一致场景（如库存、余额）**不要依赖普通缓存**，直接用数据库条件更新/分布式锁/Redis 原子脚本 + 对账。

## 5. 项目代码实战：`DrinkCacheService`（Cache-Aside + 防穿透 + 防击穿 + 防雪崩）

**先定义 VO**（返回给前端，避免暴露内部字段）：

```java
package com.milktea.planet.dto;

public record DrinkVO(
        Long id,
        String name,
        String category,
        Long priceCents,
        Integer stock,
        boolean onSale
) {}
```

**缓存 Key 规范**：`业务名:对象:标识`，如 `milktea:drink:1`、`milktea:menu:list`、`milktea:lock:drink:1`。

```java
package com.milktea.planet.service.impl;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.milktea.planet.dto.DrinkVO;
import com.milktea.planet.entity.Drink;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.mapper.DrinkMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ThreadLocalRandom;

@Service
public class DrinkCacheService {

    private static final Logger log = LoggerFactory.getLogger(DrinkCacheService.class);

    private static final String DRINK_KEY_PREFIX = "milktea:drink:";
    private static final String LOCK_KEY_PREFIX = "milktea:lock:drink:";
    private static final String EMPTY_VALUE = "";               // 空值标记（防穿透）
    private static final Duration NORMAL_TTL = Duration.ofMinutes(30);
    private static final Duration EMPTY_TTL = Duration.ofSeconds(60);

    private final StringRedisTemplate redis;
    private final ObjectMapper objectMapper;
    private final DrinkMapper drinkMapper;

    public DrinkCacheService(StringRedisTemplate redis, ObjectMapper objectMapper, DrinkMapper drinkMapper) {
        this.redis = redis;
        this.objectMapper = objectMapper;
        this.drinkMapper = drinkMapper;
    }

    /** 先更新数据库，再删除缓存（Cache-Aside 写路径） */
    public void updatePrice(Long drinkId, long newPriceCents) {
        int rows = drinkMapper.updatePrice(drinkId, newPriceCents);   // 1. 更新数据库
        if (rows == 0) throw new BusinessException(404, "饮品不存在：" + drinkId);
        redis.delete(DRINK_KEY_PREFIX + drinkId);                      // 2. 删除缓存
        redis.delete(DRINK_KEY_PREFIX + "list");                       // 列表缓存一并失效
        log.info("饮品 {} 价格更新为 {} 分，缓存已删除", drinkId, newPriceCents);
    }

    /** 查询饮品详情：Cache-Aside 读路径 + 防穿透 + 防击穿 + TTL 随机化(防雪崩) */
    public DrinkVO getDrink(Long drinkId) {
        if (drinkId == null || drinkId <= 0) {
            throw new BusinessException(400, "饮品 ID 不合法");
        }
        String key = DRINK_KEY_PREFIX + drinkId;

        // 1. 查缓存
        String cached = redis.opsForValue().get(key);
        if (cached != null) {
            if (cached.isEmpty()) {
                // 之前缓存过“空值”（数据库也没有），直接返回不存在，避免穿透到 DB
                throw new BusinessException(404, "饮品不存在：" + drinkId);
            }
            return deserialize(cached, DrinkVO.class);
        }

        // 2. 缓存未命中：加互斥锁防止大量请求同时击穿到数据库（只让一个线程去查库回填）
        String lockKey = LOCK_KEY_PREFIX + drinkId;
        String lockValue = UUID.randomUUID().toString();
        Boolean locked = redis.opsForValue().setIfAbsent(lockKey, lockValue, Duration.ofSeconds(10));

        if (Boolean.TRUE.equals(locked)) {
            try {
                // 双重检查：拿到锁后再看一眼缓存，可能别的线程刚回填完
                String again = redis.opsForValue().get(key);
                if (again != null) {
                    if (again.isEmpty()) throw new BusinessException(404, "饮品不存在：" + drinkId);
                    return deserialize(again, DrinkVO.class);
                }

                // 3. 查数据库
                Drink drink = drinkMapper.selectById(drinkId);

                // 4a. 数据库也没有：缓存空值一小段时间（防缓存穿透）+ 随机 TTL 防集中过期
                if (drink == null) {
                    redis.opsForValue().set(key, EMPTY_VALUE,
                            EMPTY_TTL.plusSeconds(ThreadLocalRandom.current().nextInt(30)));
                    throw new BusinessException(404, "饮品不存在：" + drinkId);
                }

                // 4b. 数据库有：序列化后写入缓存，TTL + 随机抖动（防雪崩）
                DrinkVO vo = toVO(drink);
                Duration ttl = NORMAL_TTL.plusSeconds(ThreadLocalRandom.current().nextInt(300));
                redis.opsForValue().set(key, serialize(vo), ttl);
                return vo;
            } finally {
                releaseLock(lockKey, lockValue);      // 只释放自己加的锁
            }
        } else {
            // 没抢到锁：短暂等待后重试读缓存（最多等 200ms）
            sleepQuietly(30);
            String retry = redis.opsForValue().get(key);
            if (retry != null) {
                if (retry.isEmpty()) throw new BusinessException(404, "饮品不存在：" + drinkId);
                return deserialize(retry, DrinkVO.class);
            }
            // 重试仍没有缓存（锁持有者可能还在查库）：短暂降级返回“稍后重试”，避免线程全部阻塞
            throw new BusinessException(5030, "查询人数较多，请稍后再试");
        }
    }

    private void releaseLock(String lockKey, String lockValue) {
        // 用 Lua 保证“判断锁值是自己 + 删除”是原子操作，防止锁过期后误删别人的锁
        String lua = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end";
        try {
            redis.execute(new org.springframework.data.redis.core.script.DefaultRedisScript<>(lua, Long.class),
                    List.of(lockKey), lockValue);
        } catch (Exception e) {
            log.warn("释放锁失败：{}", lockKey, e);
        }
    }

    private void sleepQuietly(long millis) {
        try { Thread.sleep(millis); }
        catch (InterruptedException e) { Thread.currentThread().interrupt(); }
    }

    private DrinkVO toVO(Drink d) {
        return new DrinkVO(d.getId(), d.getName(), d.getCategory(), d.getPriceCents(),
                d.getStock(), Integer.valueOf(1).equals(d.getOnSale()));
    }

    private String serialize(Object obj) {
        try { return objectMapper.writeValueAsString(obj); }
        catch (Exception e) { throw new IllegalStateException("JSON 序列化失败", e); }
    }

    private <T> T deserialize(String json, Class<T> type) {
        try { return objectMapper.readValue(json, type); }
        catch (Exception e) {
            // 缓存内容损坏：删除后当作未命中处理 / 这里选择直接抛业务异常提示重试
            throw new IllegalStateException("缓存反序列化失败", e);
        }
    }
}
```

> **代码可以简化**：教学版展示了完整的三个防护手段；真实项目里"防击穿"通常直接用 Redisson 的 `RLock`，会简单很多。但面试问原理时，上面这段代码就是标准答案的具象化。

**为什么用 `setIfAbsent` 加锁时要设置过期时间、释放时校验 value？**

- 不加过期时间：拿到锁的线程如果宕机，锁永远不释放，所有请求永久失效；
- 不校验 value 直接 `DEL`：锁 10 秒过期后，线程 A 还在慢查询，线程 B 拿到新锁，A 回来后把 B 的锁删了，导致 C 又能同时进来；用随机 value + Lua 原子判断解决；
- 还有更极简的方案：**逻辑过期**（缓存里带过期时间字段，不设 Redis TTL，逻辑过期后由一个线程异步重建，其他线程先返回旧数据）—— 一致性弱一点但可用性高。

## 6. 缓存三大经典问题（面试必背）

| 问题 | 一句话 | 触发场景 | 解决方案（按推荐排序） |
| :--- | :--- | :--- | :--- |
| **缓存穿透** | 查**根本不存在**的数据，缓存和数据库都没有，每次都打到 DB | 黑客用不存在的 ID/手机号刷接口 | ① 参数合法性校验；② **缓存空值（短 TTL）**；③ 布隆过滤器（Bloom Filter）前置判断"一定不存在"（有误判率、删除麻烦）；④ 接口限流/黑名单 |
| **缓存击穿** | **单个热点 Key 过期瞬间**，海量请求同时打到 DB | 爆款饮品详情缓存到期 | ① **互斥锁/分布式锁重建**（只放一个请求查库，其余等待/降级）；② **逻辑过期** + 异步重建；③ 热点数据不设过期 + 后台定时刷新 |
| **缓存雪崩** | **大量 Key 同时过期** 或 **Redis 整个宕机**，请求全部打到 DB | 批量预热缓存同一时刻设相同 TTL；Redis 故障 | ① TTL 加随机值；② 多级缓存（Caffeine 本地 + Redis）；③ Redis 高可用（主从 + 哨兵/集群）；④ 熔断/限流保护 DB；⑤ 缓存预热 + 降级（DB 限流） |

**布隆过滤器原理一句话**：一个超大的位数组 + k 个哈希函数，把所有存在的 key 映射到位数组置 1；查询时如果 k 个位置有任意一个是 0，则**一定不存在**（可以拦截穿透），全是 1 则"可能存在"（可能误判，不会漏判）。Guava 提供 `BloomFilter`（单机），Redis 用 `RedisBloom` 模块 / Redisson。

## 7. 扩展：注解式缓存与业务补充

**Spring Cache 注解（知道即可，小项目很方便）**：

```java
@EnableCaching    // 启动类开启
```

```java
@Service
public class DrinkQueryService {
    @Cacheable(cacheNames = "drink", key = "#id", unless = "#result == null", sync = true)
    public DrinkVO getById(Long id) { ... }

    @CacheEvict(cacheNames = "drink", key = "#drink.id")
    public void update(Drink drink) { ... }
}
```

- `@Cacheable` 加缓存、`@CachePut` 更新缓存、`@CacheEvict` 删缓存；`sync=true` 防击穿（本地互斥）；
- 默认 key 生成和序列化（JDK 序列化）需要配置 `RedisCacheManager` 改成 JSON + TTL（在 Spring Boot 3 + Redis 里配置稍繁琐，这是为什么项目选手动 Cache-Aside）；
- 同样有 **AOP 自调用失效** 的坑（第 21 课详述）。

**项目中其他 Redis 用途（后续课程会用到）**：

| 用途 | Key 设计 | 课程 |
| :--- | :--- | :--- |
| 热销排行 | `ZSet`: `milktea:hot:drinks`，下单成功 `ZINCRBY +1` | 本课了解 |
| JWT 黑名单（登出） | `milktea:jwt:blacklist:{jti}`，TTL = Token 剩余有效期 | 第 20 课 |
| 接口限流 | `milktea:ratelimit:{userId}:{method}:{window}`，`INCR` + 首次 `EXPIRE` | 第 25 课 |
| 分布式锁 | `milktea:lock:*`（SET NX EX / Redisson） | 第 22 课集群定时任务 |
| 秒杀库存 | `SETNX`/Lua 脚本预先扣减 + MQ 落库 | 模块六扩展 |

**特别注意：普通缓存不能用来做库存扣减！** 因为删缓存/更新缓存不是原子操作，并发扣减会超卖。库存必须在数据库用 `UPDATE ... WHERE stock >= ?` 或 Redis Lua 脚本原子扣减。缓存只"加速读"，不负责"写一致性"。

## 8. 部署与踩坑速查

| 现象 / 坑 | 原因 | 解决 |
| :--- | :--- | :--- |
| 启动报 `Unable to connect to Redis` | Redis 没启动 / host 端口配错 / 容器未暴露端口 | `docker ps`、`redis-cli ping`；检查 `spring.data.redis.host/port` |
| 用 Boot 2 配置 `spring.redis.host` 在 Boot 3 不生效 | Boot 3 改前缀为 `spring.data.redis` | 改配置前缀 |
| Redis 里存的值是乱码 `\xac\xed\x00\x05t...` | 用了默认 JDK 序列化的 `RedisTemplate` | 改用 `StringRedisTemplate` + Jackson JSON |
| 反序列化失败 | 缓存了旧格式（字段改了） | 缓存 key 带版本（`v2:`）或捕获异常后删 key 当未命中；加 TTL |
| `DDD` / `ClassCastException` 序列化异常 | 缓存的是 `List<Drink>` 反序列化成了 `LinkedHashMap` | 用 `objectMapper.getTypeFactory().constructCollectionType(...)` 或封装成对象 |
| 缓存与数据库不一致 | 先删缓存再改库 / 删缓存失败 / 并发回填 | 先更新库再删缓存；TTL 兜底；延迟双删/binlog；删除失败记录重试 |
| 缓存穿透把 DB 打挂 | 恶意查不存在 ID | 空值缓存 + 参数校验 + 布隆过滤器 + 限流 |
| 热点 key 过期瞬间 DB 雪崩 | 缓存击穿 | 互斥锁重建 / 逻辑过期 / 热点不过期 |
| 凌晨整点 DB 抖动 | 批量缓存同一时间过期（雪崩） | TTL 加随机抖动；多级缓存 |
| 锁过期释放了别人的锁 | 没校验 value | Lua 比较 value 后删除；或用 Redisson |
| `KEYS *` 导致 Redis 卡顿 | 命令 O(N) 阻塞单线程 | 用 `SCAN` 游标分批 |
| 缓存一致性要求高的数据（库存/余额）出错 | 用了普通缓存读写 | 写路径走 DB（或 Lua 原子扣减），缓存只读 |
| 机器内存被打满 OOM | 没配 `maxmemory` / 使用 `noeviction` | 配 `maxmemory` 和合理的淘汰策略；监控大 Key |
| 用 `RedisTemplate` 的 `execute` 做 Lua 时报错序列化 | Script 类型不匹配 | `DefaultRedisScript<>(lua, Long.class)` + `StringRedisSerializer` 的模板 |

## 9. 本课小结与思考

- Redis = 内存 KV + 单线程执行命令 + 高效数据结构 + 多路复用 IO；数据类型 String/Hash/List/Set/ZSet 各有场景；必须设置 `maxmemory` + 淘汰策略。
- 项目集成用 `StringRedisTemplate` + Jackson 手动序列化（可读、跨语言）；Boot 3 配置前缀 `spring.data.redis`。
- Cache-Aside：读——缓存命中返回，未命中查库回填（带 TTL）；写——**先更新数据库，再删除缓存**。
- 三大问题：穿透（缓存空值/布隆 + 参数校验）、击穿（互斥锁/逻辑过期）、雪崩（TTL 抖动/多级缓存/高可用/限流降级）。
- 缓存只负责加速读；强一致写操作（库存）必须靠数据库条件更新/原子操作，不能靠缓存。

**课后思考题**：

1. 缓存空值时，为什么 TTL 要设得短（如 60 秒）？→ 如果某个饮品现在确实不存在、马上要上架，空值缓存太久会导致上架后仍返回"不存在"；短 TTL 在"防穿透"和"数据新鲜度"之间折中；上架时也可以直接删除该 key（主动失效）。
2. 更新数据库后删除缓存失败怎么办？→ 记录日志/重试（消息队列重试）；依赖 TTL 到期后自动修正；数据一致性要求极高时用 binlog 订阅补偿或延迟双删。
3. 用互斥锁防击穿时，没抢到锁的线程为什么不能原地 `sleep` 很久等到锁释放？→ 大量等待线程占满 Tomcat 工作线程会导致整个服务不可用（线程池耗尽）；应该短暂等待重试或直接降级返回。
4. 如果 Redis 整个挂了，但你的接口不能挂，读取流程该怎么设计？→ `try-catch` Redis 异常，降级直接查数据库（配合数据库限流/缓存击穿保护），并记录日志和告警；调用层设置短超时（如 200ms）避免线程长时间阻塞。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
