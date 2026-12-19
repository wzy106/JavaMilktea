package com.milktea.planet.mapper;

import com.milktea.planet.entity.Drink;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.List;

@Mapper
public interface DrinkMapper {

    List<Drink> selectOnSale(@Param("keyword") String keyword, @Param("category") String category);

    Drink selectById(@Param("id") Long id);

    int insert(Drink drink);

    int updateStockSet(@Param("id") Long id, @Param("stock") int stock);

    int deductStock(@Param("drinkId") Long drinkId, @Param("quantity") int quantity);

    int updateStockAdd(@Param("drinkId") Long drinkId, @Param("quantity") int quantity);
}
