# 📎 附录 A：项目完整数据库脚本（最终版）

> 🧭 [总目录](../README.md) · [附录导读](README.md) · ⬅️ 上一份：[模块六：AI 全栈进阶路线](../06-模块六-AI全栈进阶路线/README.md) · ➡️ 下一份：[📎 附录 B：核心依赖一览（Spring Boot 3.x）](B-核心依赖一览.md)

```sql
SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS milktea_planet DEFAULT CHARSET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE milktea_planet;

CREATE TABLE IF NOT EXISTS members (
    id            BIGINT       PRIMARY KEY AUTO_INCREMENT,
    phone         VARCHAR(20)  NOT NULL,
    name          VARCHAR(50)  NOT NULL,
    password_hash VARCHAR(100) NOT NULL,
    points        INT          NOT NULL DEFAULT 0,
    role          VARCHAR(20)  NOT NULL DEFAULT 'MEMBER',
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uk_members_phone (phone)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS drinks (
    id          BIGINT       PRIMARY KEY AUTO_INCREMENT,
    name        VARCHAR(50)  NOT NULL,
    category    VARCHAR(20)  NOT NULL,
    price_cents INT          NOT NULL,
    stock       INT          NOT NULL DEFAULT 0,
    on_sale     TINYINT(1)   NOT NULL DEFAULT 1,
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_drinks_category (category),
    KEY idx_drinks_on_sale (on_sale, stock)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS orders (
    id          BIGINT      PRIMARY KEY AUTO_INCREMENT,
    order_no    VARCHAR(32) NOT NULL,
    member_id   BIGINT      NOT NULL,
    status      VARCHAR(20) NOT NULL DEFAULT 'UNPAID',
    total_cents INT         NOT NULL DEFAULT 0,
    created_at  DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    paid_at     DATETIME    NULL,
    UNIQUE KEY uk_orders_no (order_no),
    KEY idx_orders_member (member_id, created_at),
    KEY idx_orders_status_created (status, created_at),
    CONSTRAINT fk_orders_member FOREIGN KEY (member_id) REFERENCES members(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS order_items (
    id               BIGINT      PRIMARY KEY AUTO_INCREMENT,
    order_id         BIGINT      NOT NULL,
    drink_id         BIGINT      NOT NULL,
    drink_name       VARCHAR(50) NOT NULL,
    unit_price_cents INT         NOT NULL,
    quantity         INT         NOT NULL,
    KEY idx_items_order (order_id),
    KEY idx_items_drink (drink_id),
    CONSTRAINT fk_items_order FOREIGN KEY (order_id) REFERENCES orders(id),
    CONSTRAINT fk_items_drink FOREIGN KEY (drink_id) REFERENCES drinks(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 优惠券表：唯一索引是“支付成功 MQ 重复消费”的幂等兜底
CREATE TABLE IF NOT EXISTS coupons (
    id         BIGINT      PRIMARY KEY AUTO_INCREMENT,
    member_id  BIGINT      NOT NULL,
    order_id   BIGINT      NULL COMMENT '发券来源订单；新人券可为 NULL',
    type       VARCHAR(30) NOT NULL COMMENT 'PAID_GIFT / NEW_MEMBER ...',
    amount_cents INT       NOT NULL,
    status     VARCHAR(20) NOT NULL DEFAULT 'UNUSED' COMMENT 'UNUSED/USED/EXPIRED',
    expires_at DATETIME    NOT NULL,
    created_at DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uk_coupon_member_order_type (member_id, order_id, type),
    KEY idx_coupon_member (member_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 积分流水表：message_id 唯一，消费幂等兜底
CREATE TABLE IF NOT EXISTS points_log (
    id          BIGINT      PRIMARY KEY AUTO_INCREMENT,
    member_id   BIGINT      NOT NULL,
    order_id    BIGINT      NULL,
    message_id  VARCHAR(64) NULL,
    delta       INT         NOT NULL COMMENT '正数增加，负数扣减',
    reason      VARCHAR(100) NOT NULL,
    created_at  DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uk_points_message (message_id),
    KEY idx_points_member (member_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- AI 客服聊天历史
CREATE TABLE IF NOT EXISTS chat_history (
    id          BIGINT       PRIMARY KEY AUTO_INCREMENT,
    member_id   BIGINT       NOT NULL,
    question    VARCHAR(500) NOT NULL,
    answer      TEXT         NOT NULL,
    hit         TINYINT(1)   NOT NULL DEFAULT 1,
    degraded    TINYINT(1)   NOT NULL DEFAULT 0,
    latency_ms  INT          NOT NULL DEFAULT 0,
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_chat_member_time (member_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- AI 客服用户反馈（第 30 课反馈闭环）：同一会员对同一条回答只保留最新一次评价
CREATE TABLE IF NOT EXISTS ai_feedback (
    id              BIGINT       PRIMARY KEY AUTO_INCREMENT,
    chat_history_id BIGINT       NOT NULL COMMENT '关联 chat_history.id',
    member_id       BIGINT       NOT NULL,
    rating          TINYINT      NOT NULL COMMENT '1 赞 / -1 踩',
    comment         VARCHAR(500) NULL,
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_feedback_member (member_id, created_at),
    UNIQUE KEY uk_feedback_history_member (chat_history_id, member_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 可选：本地消息表（Outbox）用于保证“业务提交成功则消息一定发出”
CREATE TABLE IF NOT EXISTS outbox_message (
    id           BIGINT       PRIMARY KEY AUTO_INCREMENT,
    message_id   VARCHAR(64)  NOT NULL,
    exchange     VARCHAR(100) NOT NULL,
    routing_key  VARCHAR(100) NOT NULL,
    payload      TEXT         NOT NULL,
    status       VARCHAR(20)  NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/SENT/FAILED',
    retry_count  INT          NOT NULL DEFAULT 0,
    next_retry_at DATETIME    NULL,
    created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uk_outbox_message_id (message_id),
    KEY idx_outbox_status (status, next_retry_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 初始数据（种子账号密码均为 123456，已使用 BCrypt 哈希存储）
INSERT INTO drinks (name, category, price_cents, stock) VALUES
  ('波霸奶茶', 'MILK_TEA', 1550, 100),
  ('满杯柠檬茶', 'FRUIT_TEA', 1200, 80),
  ('生椰拿铁', 'COFFEE', 1800, 60);

INSERT INTO members (phone, name, password_hash, role) VALUES
  ('13800000001', '小甜', '$2a$10$iMPxUPd/AdE3r9N2vZuKsOJuFzZurs.MyfZvcwFVFZxh1Xj/vsEXO', 'MEMBER'),
  ('13800000002', '店长', '$2a$10$x.N0ABAaYTlCHg0yaXpICO1O/GUx42cF.q7Z4kIe7n/wnI5MtxWlC', 'ADMIN');
```

> MySQL 初始化脚本里 `INSERT` 的 BCrypt 哈希必须是真实生成的（用 `new BCryptPasswordEncoder().encode("123456")` 打印一个替换）；否则登录会失败。`milktea-planet/sql/init.sql` 已内置上述种子哈希。<br>
> 已有数据库升级（`init.sql` 仅对空卷生效）：执行 `docker compose exec -T mysql mysql -uroot -p123456 milktea_planet < sql/migrations/V2__ai_feedback.sql` 补建 `ai_feedback` 表。

---

> 🧭 [返回总目录](../README.md) · [返回附录导读](README.md)
