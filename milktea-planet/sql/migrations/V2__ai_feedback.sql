-- 已有数据库升级脚本（init.sql 仅对新库/空卷生效；已有卷请执行本文件）
-- 用法：docker compose exec -T mysql mysql -uroot -p123456 milktea_planet < sql/migrations/V2__ai_feedback.sql
SET NAMES utf8mb4;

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
