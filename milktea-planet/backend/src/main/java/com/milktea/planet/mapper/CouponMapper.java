package com.milktea.planet.mapper;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.time.LocalDateTime;

@Mapper
public interface CouponMapper {

    int insertIgnore(@Param("memberId") Long memberId,
                     @Param("orderId") Long orderId,
                     @Param("type") String type,
                     @Param("amountCents") long amountCents,
                     @Param("expiresAt") LocalDateTime expiresAt);
}
