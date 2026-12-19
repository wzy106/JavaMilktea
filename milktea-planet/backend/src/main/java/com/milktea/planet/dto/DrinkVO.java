package com.milktea.planet.dto;

import com.milktea.planet.entity.Drink;

public record DrinkVO(
        Long id,
        String name,
        String category,
        Long priceCents,
        Integer stock,
        boolean onSale
) {

    public static DrinkVO from(Drink drink) {
        return new DrinkVO(
                drink.getId(),
                drink.getName(),
                drink.getCategory(),
                drink.getPriceCents(),
                drink.getStock(),
                Integer.valueOf(1).equals(drink.getOnSale())
        );
    }
}
