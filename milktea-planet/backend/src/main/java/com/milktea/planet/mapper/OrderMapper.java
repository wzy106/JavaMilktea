package com.milktea.planet.mapper;

import com.milktea.planet.entity.Order;
import com.milktea.planet.entity.OrderItem;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.time.LocalDateTime;
import java.util.List;

@Mapper
public interface OrderMapper {

    int insertOrder(Order order);

    int insertOrderItem(OrderItem item);

    Order selectOrderById(@Param("id") Long id);

    List<OrderItem> selectItemsByOrderId(@Param("orderId") Long orderId);

    List<Order> selectOrdersByMemberId(@Param("memberId") Long memberId);

    int updateStatusPaid(@Param("id") Long id);

    int cancelOrder(@Param("orderId") Long orderId, @Param("memberId") Long memberId);

    int cancelTimeoutOrder(@Param("orderId") Long orderId);

    List<Order> selectUnpaidBefore(@Param("deadline") LocalDateTime deadline, @Param("limit") int limit);
}
