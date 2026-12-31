package com.milktea.planet.service;

import com.milktea.planet.mapper.CouponMapper;
import com.milktea.planet.mapper.MemberMapper;
import com.milktea.planet.mapper.PointsLogMapper;
import com.milktea.planet.mq.OrderPaidMessage;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;

/**
 * 支付成功后的奖励发放（积分 / 优惠券）：
 * - 幂等兜底完全依赖数据库唯一索引（INSERT IGNORE），不把 Redis 去重放在关键路径；
 * - 积分流水插入与会员加分在同一个数据库事务内，任一失败整体回滚，避免「记了流水没加分」；
 * - 由 Consumer 调用（跨 Bean，Spring 事务代理生效），Consumer 只负责 ack/nack。
 */
@Service
public class OrderPaidRewardService {

    private static final Logger log = LoggerFactory.getLogger(OrderPaidRewardService.class);

    private final PointsLogMapper pointsLogMapper;
    private final MemberMapper memberMapper;
    private final CouponMapper couponMapper;

    public OrderPaidRewardService(PointsLogMapper pointsLogMapper,
                                  MemberMapper memberMapper,
                                  CouponMapper couponMapper) {
        this.pointsLogMapper = pointsLogMapper;
        this.memberMapper = memberMapper;
        this.couponMapper = couponMapper;
    }

    /**
     * 加积分：流水 insertIgnore 与会员加分同事务提交/回滚。
     * 重复消息 insertIgnore 返回 0，不重复加分。
     *
     * @return true 表示本次新增了积分流水并加分；false 表示重复消息或无需处理
     */
    @Transactional(rollbackFor = Exception.class)
    public boolean grantPoints(OrderPaidMessage msg) {
        int delta = msg.getTotalCents() == null ? 0 : (int) (msg.getTotalCents() / 100);
        if (delta <= 0) {
            log.info("订单金额不足 1 元，跳过加积分：orderNo={}, memberId={}", msg.getOrderNo(), msg.getMemberId());
            return false;
        }
        // 流水表唯一索引 uk_points_message 兜底幂等；只有真正插入流水成功才给会员加分
        int inserted = pointsLogMapper.insertIgnore(msg.getMemberId(), msg.getOrderId(),
                msg.getMessageId(), delta, "订单支付奖励");
        if (inserted <= 0) {
            log.info("积分消息重复，忽略：messageId={}, orderNo={}", msg.getMessageId(), msg.getOrderNo());
            return false;
        }
        memberMapper.addPoints(msg.getMemberId(), delta);
        log.info("支付成功加积分：orderNo={}, memberId={}, delta={}",
                msg.getOrderNo(), msg.getMemberId(), delta);
        return true;
    }

    /**
     * 发券：优惠券唯一索引兜底幂等，重复消息 insertIgnore 返回 0，视为已处理。
     *
     * @return true 表示本次新发券；false 表示重复消息
     */
    @Transactional(rollbackFor = Exception.class)
    public boolean issueCoupon(OrderPaidMessage msg) {
        long amountCents = (msg.getTotalCents() != null && msg.getTotalCents() >= 3000) ? 500L : 300L;
        int inserted = couponMapper.insertIgnore(msg.getMemberId(), msg.getOrderId(), "PAID_GIFT", amountCents,
                LocalDateTime.now().plusDays(30));
        if (inserted <= 0) {
            log.info("优惠券消息重复，忽略：messageId={}, orderNo={}", msg.getMessageId(), msg.getOrderNo());
            return false;
        }
        log.info("支付成功发券：orderNo={}, memberId={}, amountCents={}",
                msg.getOrderNo(), msg.getMemberId(), amountCents);
        return true;
    }
}
